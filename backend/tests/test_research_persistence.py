import io
import unittest
import zipfile

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.core.security import get_current_user
from app.llm.interfaces.base_provider import LLMProvider
from app.llm.manager import LLMManager
from app.llm.types import LLMCapability, LLMRequest, LLMResponse
from app.main import create_app
from app.models import ResearchSessionRecord, User  # noqa: F401  (registers tables)
from app.repositories.research_session_repository import SqlResearchStore
from app.research import (
    ResearchSession,
    ResearchSessionNotFoundError,
    ResearchStatus,
    build_brief,
    build_research_service,
)
from app.research.extraction import (
    MAX_UPLOAD_BYTES,
    DocumentExtractionError,
    UnsupportedDocumentError,
    extract_document,
)
from app.research.store import INTERRUPTED_MESSAGE, InMemoryResearchStore
from app.routers.v1.research import get_research_service


def _minimal_pdf(text: str) -> bytes:
    """Build a one-page PDF with a real text layer (correct xref offsets)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, xref,
    )
    return bytes(out)


def _minimal_docx(paragraphs: list[str]) -> bytes:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = f'<?xml version="1.0"?><w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


class ExtractionTests(unittest.TestCase):
    def test_pdf_text_is_extracted_with_page_markers(self):
        result = extract_document("Vector DB report.pdf", _minimal_pdf("pgvector latency is low"))
        self.assertEqual(result.title, "Vector DB report")
        self.assertEqual(result.file_type, "pdf")
        self.assertEqual(result.pages, 1)
        self.assertIn("[Page 1]", result.content)
        self.assertIn("pgvector latency is low", result.content)

    def test_docx_paragraphs_are_extracted(self):
        result = extract_document("notes.docx", _minimal_docx(["First point.", "Second point."]))
        self.assertEqual(result.content, "First point.\nSecond point.")

    def test_html_drops_scripts_and_keeps_text(self):
        html = (
            b"<html><head><title>T</title><script>evil()</script></head>"
            b"<body><p>Body text</p></body></html>"
        )
        result = extract_document("page.html", html)
        self.assertIn("Body text", result.content)
        self.assertNotIn("evil", result.content)

    def test_plain_text_formats_and_encodings(self):
        self.assertEqual(extract_document("a.md", b"# Title\n\n\n\nBody").content,
                         "# Title\n\nBody")
        self.assertEqual(extract_document("a.csv", b"\xef\xbb\xbfx,y\n1,2").content, "x,y\n1,2")
        self.assertEqual(extract_document("a.txt", "caf\xe9".encode("cp1252")).content, "café")

    def test_rejections(self):
        with self.assertRaises(UnsupportedDocumentError):
            extract_document("virus.exe", b"MZ")
        with self.assertRaises(DocumentExtractionError):
            extract_document("empty.txt", b"")
        with self.assertRaises(DocumentExtractionError):
            extract_document("big.txt", b"x" * (MAX_UPLOAD_BYTES + 1))
        with self.assertRaises(DocumentExtractionError):
            extract_document("broken.pdf", b"%PDF-1.4 not really a pdf")
        with self.assertRaises(DocumentExtractionError):
            extract_document("broken.docx", b"not a zip")
        with self.assertRaises(DocumentExtractionError):
            extract_document("blank.txt", b"   \n\n  ")


def _session(owner_id: int | None, question: str = "What is RAG?") -> ResearchSession:
    return ResearchSession(brief=build_brief(question), owner_id=owner_id)


class _StoreContract:
    """Behaviour every ResearchStore implementation must share."""

    def make_store(self):  # pragma: no cover - overridden
        raise NotImplementedError

    def test_round_trip_and_owner_filtering(self):
        store = self.make_store()
        mine = store.create(_session(1, "Mine?"))
        store.create(_session(2, "Theirs?"))
        self.assertEqual(store.get(mine.session_id).brief.question, "Mine?")
        self.assertEqual([s.session_id for s in store.list(1)], [mine.session_id])
        self.assertEqual(len(store.list()), 2)
        summaries = store.summaries(1)
        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0].question, "Mine?")

    def test_save_updates_and_delete_removes(self):
        store = self.make_store()
        session = store.create(_session(1))
        session.status = ResearchStatus.COMPLETED
        store.save(session)
        self.assertIs(store.get(session.session_id).status, ResearchStatus.COMPLETED)
        self.assertIs(store.summaries(1)[0].status, ResearchStatus.COMPLETED)
        store.delete(session.session_id)
        with self.assertRaises(ResearchSessionNotFoundError):
            store.get(session.session_id)

    def test_running_sessions_are_failed_after_restart(self):
        store = self.make_store()
        running = _session(1)
        running.status = ResearchStatus.ANALYZING
        store.create(running)
        done = _session(1)
        done.status = ResearchStatus.COMPLETED
        store.create(done)
        self.assertEqual(store.fail_interrupted(), 1)
        recovered = store.get(running.session_id)
        self.assertIs(recovered.status, ResearchStatus.FAILED)
        self.assertEqual(recovered.error, INTERRUPTED_MESSAGE)
        self.assertIs(store.get(done.session_id).status, ResearchStatus.COMPLETED)


class InMemoryStoreTests(_StoreContract, unittest.TestCase):
    def make_store(self):
        return InMemoryResearchStore()


class SqlStoreTests(_StoreContract, unittest.TestCase):
    def make_store(self):
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        Base.metadata.create_all(engine)
        self.addCleanup(engine.dispose)
        factory = sessionmaker(bind=engine)
        with factory() as db:
            db.add_all([
                User(id=1, email="a@example.com", hashed_password="x", full_name="A"),
                User(id=2, email="b@example.com", hashed_password="x", full_name="B"),
            ])
            db.commit()
        return SqlResearchStore(factory)

    def test_session_survives_a_new_store_instance(self):
        store = self.make_store()
        session = store.create(_session(1))
        reopened = SqlResearchStore(store._session_factory)
        self.assertEqual(reopened.get(session.session_id).session_id, session.session_id)


class _EchoProvider(LLMProvider):
    @property
    def provider_name(self) -> str:
        return "fake"

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(content="Finding [1].", provider="fake", model=request.model)

    @property
    def capabilities(self) -> frozenset[LLMCapability]:
        return frozenset()


class ResearchApiTests(unittest.TestCase):
    def setUp(self):
        self.alice = User(id=1, email="alice@example.com", full_name="A", is_admin=False)
        self.bob = User(id=2, email="bob@example.com", full_name="B", is_admin=False)
        self.admin = User(id=3, email="root@example.com", full_name="R", is_admin=True)
        self.current = self.alice
        self.service = build_research_service(
            llm_manager=LLMManager(provider=_EchoProvider())
        )
        self.addCleanup(self.service.shutdown)
        app = create_app(
            initialize_resources=lambda url: None,
            cleanup_resources=lambda: None,
            readiness_check=lambda: True,
        )
        app.dependency_overrides[get_current_user] = lambda: self.current
        app.dependency_overrides[get_research_service] = lambda: self.service
        self.client = TestClient(app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def _start(self) -> str:
        response = self.client.post(
            "/api/v1/research",
            json={"query": "What is RAG?", "wait": True,
                  "documents": [{"title": "d", "content": "RAG retrieves documents."}]},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["session_id"]

    def test_history_lists_only_own_sessions(self):
        mine = self._start()
        self.current = self.bob
        self._start()
        self.current = self.alice
        listed = self.client.get("/api/v1/research").json()
        self.assertEqual([item["session_id"] for item in listed], [mine])

    def test_other_users_cannot_read_cancel_or_delete(self):
        session_id = self._start()
        self.current = self.bob
        for method, path in (
            ("get", f"/api/v1/research/{session_id}"),
            ("get", f"/api/v1/research/{session_id}/report"),
            ("get", f"/api/v1/research/{session_id}/sources"),
            ("post", f"/api/v1/research/{session_id}/cancel"),
            ("delete", f"/api/v1/research/{session_id}"),
        ):
            with self.subTest(path=path, method=method):
                self.assertEqual(getattr(self.client, method)(path).status_code, 404)
        self.current = self.admin
        self.assertEqual(self.client.get(f"/api/v1/research/{session_id}").status_code, 200)

    def test_owner_can_delete(self):
        session_id = self._start()
        self.assertEqual(self.client.delete(f"/api/v1/research/{session_id}").status_code, 204)
        self.assertEqual(self.client.get(f"/api/v1/research/{session_id}").status_code, 404)

    def test_ui_is_revalidated_on_every_load(self):
        for path in ("/", "/static/app.js"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).headers.get("cache-control"), "no-cache")
        self.assertIsNone(self.client.get("/health/live").headers.get("cache-control"))

    def test_progress_is_visible_while_the_first_step_runs(self):
        seen: list[str] = []
        service = self.service

        class _Spy(_EchoProvider):
            def generate(inner, request: LLMRequest) -> LLMResponse:
                if not seen:  # first LLM call: the coordinator step
                    session = service.list_sessions()[0]
                    seen.append(session.status.value)
                    seen.extend(f"{e.stage}:{e.status}" for e in session.progress)
                return super().generate(request)

        self.service = build_research_service(llm_manager=LLMManager(provider=_Spy()))
        self.addCleanup(self.service.shutdown)
        service = self.service
        self._start()
        self.assertEqual(seen[0], "planning")
        self.assertIn("understand:started", seen)

    def test_upload_extracts_text_and_rejects_bad_files(self):
        ok = self.client.post(
            "/api/v1/research/extract",
            files={"file": ("paper.pdf", _minimal_pdf("hello pdf"), "application/pdf")},
        )
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertIn("hello pdf", ok.json()["content"])
        self.assertEqual(ok.json()["pages"], 1)

        bad_type = self.client.post(
            "/api/v1/research/extract", files={"file": ("x.exe", b"MZ", "application/octet-stream")}
        )
        self.assertEqual(bad_type.status_code, 415)
        corrupt = self.client.post(
            "/api/v1/research/extract", files={"file": ("x.pdf", b"junk", "application/pdf")}
        )
        self.assertEqual(corrupt.status_code, 422)


if __name__ == "__main__":
    unittest.main()

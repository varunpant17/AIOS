import unittest

from app.observability.redaction import REDACTED, redact, redact_metadata, redact_text
from app.observability.service import ObservabilityService
from app.observability.sinks import InMemoryEventSink
from app.observability.types import EventType
from app.research.modes import profile_for
from app.research.reliability import score_source, with_reliability
from app.research.rendering import render
from app.research.types import (
    Citation,
    OutputFormat,
    ReportSection,
    ResearchMode,
    Source,
    SourceType,
)


class ModeProfileTests(unittest.TestCase):
    def test_modes_have_genuinely_different_profiles(self):
        quick = profile_for(ResearchMode.QUICK)
        deep = profile_for(ResearchMode.DEEP)
        self.assertLess(quick.top_k, deep.top_k)
        self.assertLess(quick.max_sub_questions, deep.max_sub_questions)
        self.assertFalse(quick.allow_rerun)
        self.assertTrue(deep.allow_rerun)

    def test_every_mode_resolves_to_a_profile(self):
        for mode in ResearchMode:
            profile = profile_for(mode)
            self.assertGreaterEqual(profile.top_k, 1)
            self.assertTrue(profile.guidance)

    def test_profiles_are_immutable(self):
        with self.assertRaises(Exception):
            profile_for(ResearchMode.QUICK).top_k = 99


class RenderingTests(unittest.TestCase):
    def _citations(self) -> list[Citation]:
        return [Citation(marker="[1]", source_id="s1", title="Paper", url="https://x.test/a")]

    def test_markdown_includes_references(self):
        out = render(
            OutputFormat.MARKDOWN,
            title="T",
            body="Body text.",
            citations=self._citations(),
            sections=[],
        )
        self.assertIn("## References", out)
        self.assertIn("Paper", out)

    def test_html_is_real_html_not_markdown(self):
        out = render(
            OutputFormat.HTML,
            title="T",
            body="Body text.",
            citations=self._citations(),
            sections=[],
        )
        self.assertTrue(out.startswith("<!DOCTYPE html>"))
        self.assertIn("<h1>T</h1>", out)
        self.assertIn("<p>Body text.</p>", out)

    def test_html_escapes_injected_markup(self):
        out = render(
            OutputFormat.HTML,
            title="<script>alert(1)</script>",
            body="<img src=x onerror=alert(1)>",
            citations=[],
            sections=[],
        )
        self.assertNotIn("<script>alert", out)
        self.assertNotIn("<img src=x", out)
        self.assertIn("&lt;script&gt;", out)

    def test_html_rejects_javascript_urls(self):
        out = render(
            OutputFormat.HTML,
            title="T",
            body="b",
            citations=[
                Citation(marker="[1]", source_id="s", title="Bad", url="javascript:alert(1)")
            ],
            sections=[],
        )
        self.assertNotIn("href=\"javascript:", out)

    def test_json_is_parseable(self):
        import json

        out = render(
            OutputFormat.JSON,
            title="T",
            body="Body.",
            citations=self._citations(),
            sections=[ReportSection(heading="H", body="B")],
        )
        payload = json.loads(out)
        self.assertEqual(payload["title"], "T")
        self.assertEqual(payload["sections"][0]["heading"], "H")
        self.assertEqual(len(payload["references"]), 1)

    def test_references_can_be_suppressed(self):
        out = render(
            OutputFormat.MARKDOWN,
            title="T",
            body="B",
            citations=self._citations(),
            sections=[],
            include_references=False,
        )
        self.assertNotIn("References", out)


class ReliabilityTests(unittest.TestCase):
    def test_paper_outranks_generic_web(self):
        paper = Source(title="Study", source_type=SourceType.PAPER)
        web = Source(title="Blog", source_type=SourceType.WEB)
        self.assertGreater(score_source(paper), score_source(web))

    def test_institutional_domain_boosts_score(self):
        plain = Source(title="X", source_type=SourceType.WEB, url="https://blog.test/x")
        edu = Source(title="X", source_type=SourceType.WEB, url="https://mit.edu/x")
        self.assertGreater(score_source(edu), score_source(plain))

    def test_attribution_improves_score(self):
        bare = Source(title="X", source_type=SourceType.DOCUMENT)
        full = Source(
            title="X", source_type=SourceType.DOCUMENT, author="A. Author",
            published_at="2026-01-01",
        )
        self.assertGreater(score_source(full), score_source(bare))

    def test_untitled_document_is_penalised(self):
        titled = Source(title="Real Title", source_type=SourceType.DOCUMENT)
        untitled = Source(title="Untitled document", source_type=SourceType.DOCUMENT)
        self.assertGreater(score_source(titled), score_source(untitled))

    def test_score_is_bounded_and_populated(self):
        for source_type in SourceType:
            source = with_reliability(Source(title="T", source_type=source_type))
            self.assertIsNotNone(source.reliability)
            self.assertGreaterEqual(source.reliability, 0.0)
            self.assertLessEqual(source.reliability, 1.0)


class RedactionTests(unittest.TestCase):
    def test_redacts_email(self):
        self.assertIn("[EMAIL]", redact_text("contact me at user@example.com please"))

    def test_redacts_jwt_and_bearer(self):
        jwt = "eyJhbGciOi.eyJzdWIiOjEyMw.SflKxwRJSM"
        self.assertIn("[JWT]", redact_text(f"token={jwt}"))
        self.assertIn("Bearer [REDACTED]", redact_text("Authorization: Bearer abcdef123456"))

    def test_redacts_vendor_api_keys(self):
        self.assertIn("[API_KEY]", redact_text("sk-abcdefghijklmnopqrstuvwxyz"))
        self.assertIn("[API_KEY]", redact_text("AIzaSyA1234567890abcdefghijklmnop"))

    def test_redacts_connection_string_credentials(self):
        out = redact_text("postgresql://user:hunter2@db.internal/app")
        self.assertNotIn("hunter2", out)

    def test_sensitive_keys_are_replaced_entirely(self):
        out = redact({"password": "hunter2", "api_key": "xyz", "safe": "ok"})
        self.assertEqual(out["password"], REDACTED)
        self.assertEqual(out["api_key"], REDACTED)
        self.assertEqual(out["safe"], "ok")

    def test_nested_structures_are_redacted(self):
        out = redact({"outer": {"token": "abc", "list": ["a@b.com"]}})
        self.assertEqual(out["outer"]["token"], REDACTED)
        self.assertIn("[EMAIL]", out["outer"]["list"][0])

    def test_redaction_never_raises(self):
        class Boom:
            def __str__(self):
                raise RuntimeError("nope")

        self.assertEqual(redact(Boom()), REDACTED)

    def test_depth_is_bounded(self):
        deep = current = {}
        for _ in range(30):
            current["next"] = {}
            current = current["next"]
        self.assertIsNotNone(redact(deep))

    def test_metadata_helper_preserves_shape(self):
        self.assertIsNone(redact_metadata(None))
        self.assertIsInstance(redact_metadata({"a": 1}), dict)


class ObservabilityRedactionTests(unittest.TestCase):
    def test_emitted_events_do_not_leak_secrets(self):
        sink = InMemoryEventSink()
        service = ObservabilityService(sink)
        run = service.start_run({"api_key": "super-secret-value"})
        service.emit(
            EventType.LLM_REQUEST,
            "llm",
            run_id=run.run_id,
            metadata={"password": "hunter2", "note": "mail me at a@b.com"},
        )
        events = sink.events
        self.assertEqual(events[0].metadata["password"], REDACTED)
        self.assertIn("[EMAIL]", events[0].metadata["note"])
        self.assertEqual(run.metadata["api_key"], REDACTED)


if __name__ == "__main__":
    unittest.main()

import unittest

from app.llm.interfaces.base_provider import LLMProvider
from app.llm.manager import LLMManager
from app.llm.types import LLMCapability, LLMRequest, LLMResponse
from app.research import (
    InvalidResearchRequestError,
    ResearchSessionNotFoundError,
    ResearchStatus,
    build_brief,
    build_research_service,
)
from app.research.service import InputDocument
from app.research.store import InMemoryResearchStore
from app.research.tools import (
    UnconfiguredSearchBackend,
    WebFetchTool,
    WebSearchTool,
)
from app.research.types import ResearchBrief, ResearchMode, ResearchSession
from app.tools.exceptions import ToolInputValidationError, ToolInvocationError


class _FakeProvider(LLMProvider):
    """Deterministic provider that echoes a canned response."""

    @property
    def provider_name(self) -> str:
        return "fake"

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(
            content="Key finding: the evidence supports the conclusion [1].",
            provider="fake",
            model=request.model,
        )

    @property
    def capabilities(self) -> frozenset[LLMCapability]:
        return frozenset()


def _service() -> object:
    manager = LLMManager(provider=_FakeProvider())
    return build_research_service(llm_manager=manager)


class BriefBuildingTests(unittest.TestCase):
    def test_build_brief_derives_topic(self):
        brief = build_brief("Compare vector databases for production RAG?")
        self.assertEqual(brief.question, "Compare vector databases for production RAG?")
        self.assertTrue(brief.topic)
        self.assertEqual(brief.mode, ResearchMode.QUICK)

    def test_build_brief_rejects_empty(self):
        with self.assertRaises(InvalidResearchRequestError):
            build_brief("   ")


class StoreTests(unittest.TestCase):
    def test_missing_session_raises(self):
        store = InMemoryResearchStore()
        with self.assertRaises(ResearchSessionNotFoundError):
            store.get("does-not-exist")


class ToolTests(unittest.TestCase):
    def test_unconfigured_search_backend_reports_clearly(self):
        with self.assertRaises(ToolInvocationError):
            UnconfiguredSearchBackend().search("anything", 3)

    def test_web_search_validates_input(self):
        tool = WebSearchTool()
        with self.assertRaises(ToolInputValidationError):
            tool.validate_arguments({"query": ""})

    def test_web_fetch_rejects_non_http_scheme(self):
        tool = WebFetchTool()
        args = tool.validate_arguments({"url": "ftp://example.com/file"})
        context = self._context()
        with self.assertRaises(ToolInvocationError):
            tool.execute(args, context)

    @staticmethod
    def _context():
        from app.tools.types import ToolExecutionContext

        return ToolExecutionContext(agent_id="research.researcher", execution_id="exec-1")


class PipelineTests(unittest.TestCase):
    def test_document_research_completes_with_report(self):
        service = _service()
        brief = build_brief("What does the document say about latency?")
        documents = [
            InputDocument(
                title="Latency notes",
                content=(
                    "The system reduces p99 latency by batching requests. "
                    "Hybrid retrieval improves recall at a small latency cost."
                ),
            )
        ]
        session = service.submit(brief, documents=documents, wait=True)

        self.assertEqual(session.status, ResearchStatus.COMPLETED)
        self.assertIsNotNone(session.report)
        self.assertTrue(session.report.content)
        self.assertEqual(len(session.sources), 1)
        self.assertGreaterEqual(len(session.evidence), 1)
        self.assertTrue(any(event.stage == "synthesize" for event in session.progress))

    def test_all_agent_roles_participate(self):
        """Coordinator, researcher, analyst, reviewer and synthesizer all run."""
        service = _service()
        brief = build_brief("How does batching affect latency?")
        documents = [
            InputDocument(title="Batching", content="Batching raises throughput and p99 latency.")
        ]
        session = service.submit(brief, documents=documents, wait=True)

        stages = {event.stage for event in session.progress}
        self.assertTrue({"understand", "extract", "analyze", "review", "synthesize"} <= stages)
        self.assertTrue(session.sub_questions)
        self.assertTrue(session.findings)
        self.assertTrue(session.review_notes)

    def test_cancel_after_completion_is_noop(self):
        service = _service()
        brief = build_brief("Explain caching trade-offs.")
        documents = [InputDocument(title="Cache", content="Caching trades freshness for speed.")]
        session = service.submit(brief, documents=documents, wait=True)
        cancelled = service.cancel(session.session_id)
        self.assertEqual(cancelled.status, ResearchStatus.COMPLETED)

    def test_sessions_do_not_share_retrieved_evidence(self):
        """Regression: one session's documents must not leak into another."""
        service = _service()
        first = service.submit(
            build_brief("What is zebrafish telemetry?"),
            documents=[
                InputDocument(
                    title="Secret A",
                    content="Zebrafish telemetry uses acoustic tags for tracking.",
                )
            ],
            wait=True,
        )
        second = service.submit(
            build_brief("What is zebrafish telemetry?"),
            documents=[InputDocument(title="Public B", content="Unrelated content about soil pH.")],
            wait=True,
        )

        first_sources = {source.source_id for source in first.sources}
        second_sources = {source.source_id for source in second.sources}
        self.assertFalse(first_sources & second_sources)
        # Every evidence span must belong to its own session's sources.
        self.assertTrue(all(item.source_id in second_sources for item in second.evidence))
        self.assertTrue(all(item.source_id in first_sources for item in first.evidence))

    def test_cancellation_is_not_overwritten_by_pipeline(self):
        """Regression: a concurrent cancel must not be lost by a later save."""
        from app.research.service import _SessionCancelled

        service = _service()
        session = ResearchSession(brief=build_brief("Anything at all."))
        service._store.create(session)
        service.cancel(session.session_id)

        # A stale in-flight pipeline object attempting to persist must abort.
        with self.assertRaises(_SessionCancelled):
            service._save(session)
        self.assertEqual(service.get(session.session_id).status, ResearchStatus.CANCELLED)


class BriefModelTests(unittest.TestCase):
    def test_brief_requires_question(self):
        with self.assertRaises(ValueError):
            ResearchBrief(topic="x", question="   ")


if __name__ == "__main__":
    unittest.main()


class AgentFailureDetailTests(unittest.TestCase):
    def test_llm_failure_reason_reaches_the_research_layer(self):
        from app.agents import AgentRuntime
        from app.llm.exceptions import LLMProviderUnavailableError
        from app.llm.resilience import RetryPolicy
        from app.research.agents import analyst_agent, run_agent

        class _Overloaded(_FakeProvider):
            def generate(self, request: LLMRequest) -> LLMResponse:
                raise LLMProviderUnavailableError("Gemini is overloaded (HTTP 503).")

        manager = LLMManager(
            provider=_Overloaded(), retry_policy=RetryPolicy(max_attempts=1)
        )
        with self.assertRaises(RuntimeError) as caught:
            run_agent(AgentRuntime(), manager, analyst_agent("m"), "question")
        message = str(caught.exception)
        self.assertIn("LLMProviderUnavailableError", message)
        self.assertIn("HTTP 503", message)


class ShutdownTests(unittest.TestCase):
    def test_running_pipeline_stops_at_next_step_after_shutdown(self):
        from app.research.factory import build_research_service

        holder: dict = {}

        class _ShutdownOnFirstCall(_FakeProvider):
            def generate(self, request: LLMRequest) -> LLMResponse:
                holder["service"].shutdown()
                return super().generate(request)

        service = build_research_service(
            llm_manager=LLMManager(provider=_ShutdownOnFirstCall())
        )
        holder["service"] = service
        session = service.submit(
            build_brief("What does the document say?"),
            documents=[InputDocument(title="d", content="Some content.")],
            wait=True,
        )
        self.assertFalse(session.is_terminal)  # stopped, left for startup recovery
        self.assertNotIn("finalize", [event.stage for event in session.progress])

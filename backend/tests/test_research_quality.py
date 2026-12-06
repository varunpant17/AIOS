import unittest

from app.research.quality import (
    ConflictKind,
    detect_conflicts,
    score_research,
)
from app.research.types import (
    Citation,
    Claim,
    Evidence,
    ResearchReport,
    Source,
)


def _evidence(source_id: str, snippet: str) -> Evidence:
    return Evidence(source_id=source_id, snippet=snippet)


def _source(source_id: str, title: str = "T") -> Source:
    return Source(source_id=source_id, title=title)


class ConflictDetectionTests(unittest.TestCase):
    def test_detects_polarity_conflict_across_sources(self):
        evidence = [
            _evidence("s1", "Batching increases throughput for vector database queries."),
            _evidence("s2", "Batching decreases throughput for vector database queries."),
        ]
        conflicts = detect_conflicts(evidence)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0].kind, ConflictKind.POLARITY)
        self.assertEqual(
            {conflicts[0].left_source_id, conflicts[0].right_source_id}, {"s1", "s2"}
        )

    def test_ignores_conflict_within_the_same_source(self):
        evidence = [
            _evidence("s1", "Batching increases throughput for vector database queries."),
            _evidence("s1", "Batching decreases throughput for vector database queries."),
        ]
        self.assertEqual(detect_conflicts(evidence), [])

    def test_unrelated_statements_are_not_conflicts(self):
        evidence = [
            _evidence("s1", "Batching increases throughput for database queries."),
            _evidence("s2", "Soil acidity decreases crop yield in northern regions."),
        ]
        self.assertEqual(detect_conflicts(evidence), [])

    def test_detects_negation_conflict(self):
        evidence = [
            _evidence("s1", "The indexing engine supports hybrid retrieval filtering natively."),
            _evidence(
                "s2",
                "The indexing engine does not support hybrid retrieval filtering natively.",
            ),
        ]
        conflicts = detect_conflicts(evidence)
        self.assertTrue(conflicts)
        self.assertIn(
            conflicts[0].kind, {ConflictKind.NEGATION, ConflictKind.POLARITY}
        )

    def test_empty_evidence_yields_no_conflicts(self):
        self.assertEqual(detect_conflicts([]), [])


class QualityScoringTests(unittest.TestCase):
    def _report(self, *, content: str, citations: list[Citation]) -> ResearchReport:
        return ResearchReport(title="T", content=content, citations=citations)

    def test_well_grounded_research_scores_highly(self):
        sources = [_source("s1")]
        evidence = [_evidence("s1", "Latency improved after batching was enabled.")]
        claims = [Claim(text="Batching improves latency.", supported=True)]
        report = self._report(
            content="Batching improves latency for the system under load.",
            citations=[Citation(marker="[1]", source_id="s1")],
        )
        quality = score_research(
            sources=sources,
            evidence=evidence,
            claims=claims,
            report=report,
            sub_questions=["Does batching improve latency?"],
        )
        self.assertEqual(quality.citation_accuracy, 1.0)
        self.assertEqual(quality.supported_claim_ratio, 1.0)
        self.assertGreater(quality.overall, 0.8)

    def test_no_evidence_scores_poorly(self):
        quality = score_research(
            sources=[], evidence=[], claims=[], report=None, sub_questions=["q?"]
        )
        self.assertEqual(quality.evidence_count, 0)
        self.assertEqual(quality.overall, 0.0)

    def test_dangling_citation_reduces_accuracy(self):
        report = self._report(
            content="Some finding.",
            citations=[Citation(marker="[1]", source_id="missing-source")],
        )
        quality = score_research(
            sources=[_source("s1")],
            evidence=[_evidence("s1", "text")],
            claims=[],
            report=report,
            sub_questions=[],
        )
        self.assertEqual(quality.citation_accuracy, 0.0)

    def test_conflicts_cap_overall_confidence(self):
        sources = [_source("s1"), _source("s2")]
        evidence = [
            _evidence("s1", "Batching increases throughput for database queries."),
            _evidence("s2", "Batching decreases throughput for database queries."),
        ]
        claims = [Claim(text="Batching helps.", supported=True)]
        report = self._report(
            content="Batching increases throughput for database queries.",
            citations=[
                Citation(marker="[1]", source_id="s1"),
                Citation(marker="[2]", source_id="s2"),
            ],
        )
        quality = score_research(
            sources=sources,
            evidence=evidence,
            claims=claims,
            report=report,
            sub_questions=[],
        )
        self.assertGreater(quality.conflict_count, 0)
        self.assertLessEqual(quality.overall, 0.75)

    def test_coverage_reflects_unanswered_sub_questions(self):
        report = self._report(
            content="This report only discusses latency batching behaviour.",
            citations=[Citation(marker="[1]", source_id="s1")],
        )
        quality = score_research(
            sources=[_source("s1")],
            evidence=[_evidence("s1", "latency batching")],
            claims=[],
            report=report,
            sub_questions=[
                "What is latency batching behaviour?",
                "What are the regulatory compliance implications for healthcare?",
            ],
        )
        self.assertLess(quality.coverage, 1.0)


class PipelineQualityIntegrationTests(unittest.TestCase):
    def test_session_records_quality_and_reflection(self):
        from tests.test_research_foundation import _service

        from app.research import build_brief
        from app.research.service import InputDocument

        service = _service()
        session = service.submit(
            build_brief("How does batching affect latency?"),
            documents=[
                InputDocument(
                    title="Notes", content="Batching raises throughput and p99 latency."
                )
            ],
            wait=True,
        )
        self.assertIsNotNone(session.quality)
        self.assertIn("overall", session.quality)
        self.assertIsNotNone(session.reflection)
        self.assertIn("quality", session.metrics)
        self.assertTrue(any(event.stage == "assess" for event in session.progress))

    def test_assessment_failure_does_not_discard_a_good_report(self):
        """Regression: scoring is advisory and must not fail the session."""
        from unittest.mock import patch

        from tests.test_research_foundation import _service

        from app.research import build_brief
        from app.research.service import InputDocument
        from app.research.types import ResearchStatus

        service = _service()
        with patch(
            "app.research.service.score_research",
            side_effect=RuntimeError("scoring blew up"),
        ):
            session = service.submit(
                build_brief("How does batching affect latency?"),
                documents=[InputDocument(title="N", content="Batching raises latency.")],
                wait=True,
            )
        self.assertEqual(session.status, ResearchStatus.COMPLETED)
        self.assertIsNotNone(session.report)
        self.assertTrue(session.report.content)


class ThreadSafetyTests(unittest.TestCase):
    def test_hybrid_store_query_text_is_thread_local(self):
        import threading as th

        from app.rag.hybrid import HybridVectorStore
        from app.rag.vector_store import InMemoryVectorStore

        store = HybridVectorStore(InMemoryVectorStore())
        store.set_query_text("main-thread-query")
        observed: list[str | None] = []

        def worker() -> None:
            observed.append(store._last_query)
            store.set_query_text("worker-query")

        thread = th.Thread(target=worker)
        thread.start()
        thread.join()

        self.assertEqual(observed, [None], "worker must not see the main query")
        self.assertEqual(store._last_query, "main-thread-query")


if __name__ == "__main__":
    unittest.main()

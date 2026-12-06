"""Research orchestration service (ROADMAP §3, §18).

Coordinates the end-to-end research pipeline over the existing AIOS subsystems:
planning → source gathering → RAG retrieval → analysis → review → synthesis.
Execution runs in a bounded in-process thread pool; ROADMAP milestone M-P3
replaces this with a durable async engine (Temporal/ARQ) with checkpointing.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Event

from pydantic import BaseModel

from app.agents import AgentRuntime
from app.llm.manager import LLMManager
from app.memory import Memory, MemoryQuery, MemoryScope, MemoryService, MemoryType
from app.planning.simple import SimplePlanner
from app.planning.types import PlanStepSpec
from app.rag.ingestion import IngestionService
from app.rag.retrieval import Retriever
from app.rag.types import Document
from app.reflection.simple import SimpleReflector
from app.reflection.types import ReflectionOutcome
from app.research.agents import (
    analyst_agent,
    coordinator_agent,
    researcher_agent,
    reviewer_agent,
    run_agent,
    synthesizer_agent,
)
from app.research.errors import ResearchSessionNotFoundError
from app.research.modes import ModeProfile, profile_for
from app.research.quality import detect_conflicts, score_research
from app.research.reliability import with_reliability
from app.research.rendering import render
from app.research.store import ResearchStore
from app.research.types import (
    Citation,
    Claim,
    Evidence,
    ReportSection,
    ResearchBrief,
    ResearchReport,
    ResearchSession,
    ResearchSessionSummary,
    ResearchStatus,
    Source,
    SourceType,
)

logger = logging.getLogger(__name__)

_LIST_MARKER = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s*")

_RESEARCH_STEPS: tuple[tuple[str, str], ...] = (
    ("Understand the request", "understand"),
    ("Gather candidate sources", "gather"),
    ("Retrieve relevant evidence", "retrieve"),
    ("Extract supporting facts", "extract"),
    ("Analyze and compare evidence", "analyze"),
    ("Review for gaps and support", "review"),
    ("Synthesize the final report", "synthesize"),
)


def _parse_lines(text: str, *, limit: int) -> list[str]:
    """Extract non-empty lines, stripping common list/bullet markers."""
    items: list[str] = []
    for raw in text.splitlines():
        line = _LIST_MARKER.sub("", raw).strip()
        if line:
            items.append(line)
        if len(items) >= limit:
            break
    return items


class InputDocument(BaseModel):
    title: str
    content: str
    url: str | None = None


class _SessionCancelled(Exception):
    """Raised internally when a session is cancelled mid-pipeline."""


class ResearchService:
    """Application service that runs research sessions to completion."""

    def __init__(
        self,
        store: ResearchStore,
        runtime: AgentRuntime,
        llm_manager: LLMManager,
        planner: SimplePlanner,
        index_factory: Callable[[], tuple[IngestionService, Retriever]],
        *,
        reflector: SimpleReflector | None = None,
        memory_service: MemoryService | None = None,
        max_workers: int = 4,
    ) -> None:
        self._store = store
        self._runtime = runtime
        self._llm = llm_manager
        self._planner = planner
        self._index_factory = index_factory
        self._reflector = reflector or SimpleReflector()
        self._memory = memory_service
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="research"
        )
        self._stopping = Event()

    # -- public API ---------------------------------------------------------

    def submit(
        self,
        brief: ResearchBrief,
        *,
        documents: Sequence[InputDocument] | None = None,
        wait: bool = False,
        owner_id: int | None = None,
    ) -> ResearchSession:
        session = ResearchSession(brief=brief, owner_id=owner_id)
        self._store.create(session)
        docs = list(documents or [])
        future: Future[None] = self._executor.submit(self._execute, session.session_id, docs)
        if wait:
            future.result()
        return self._store.get(session.session_id)

    def get(self, session_id: str) -> ResearchSession:
        return self._store.get(session_id)

    def list_sessions(self, owner_id: int | None = None) -> list[ResearchSession]:
        return self._store.list(owner_id)

    def list_summaries(
        self, owner_id: int | None = None, *, limit: int = 100
    ) -> list[ResearchSessionSummary]:
        return self._store.summaries(owner_id, limit)

    def delete(self, session_id: str) -> None:
        """Delete a session; a running session is cancelled first."""
        session = self._store.get(session_id)
        if not session.is_terminal:
            self.cancel(session_id)
        self._store.delete(session_id)

    def recover_interrupted(self) -> int:
        """Fail sessions a previous process left running (call once at startup)."""
        return self._store.fail_interrupted()

    def cancel(self, session_id: str) -> ResearchSession:
        session = self._store.get(session_id)
        if not session.is_terminal:
            session.status = ResearchStatus.CANCELLED
            session.completed_at = datetime.now(UTC)
            session.record("cancel", "cancelled")
            self._store.save(session)
        return self._store.get(session_id)

    def shutdown(self) -> None:
        """Stop accepting work and make running pipelines stop at their next step.

        Worker threads cannot be killed, and Python waits for them before the
        process exits, so a running pipeline must notice the stop itself.
        Interrupted sessions are marked failed at the next startup.
        """
        self._stopping.set()
        self._executor.shutdown(wait=False, cancel_futures=True)

    # -- pipeline -----------------------------------------------------------

    def _execute(self, session_id: str, documents: list[InputDocument]) -> None:
        try:
            try:
                session = self._store.get(session_id)
            except ResearchSessionNotFoundError:  # deleted before it started
                return
            if session.status is ResearchStatus.CANCELLED:
                return
            session.started_at = datetime.now(UTC)
            profile = profile_for(session.brief.mode)
            ingestion, retriever = self._index_factory()

            self._understand(session, profile)
            self._plan(session)
            sources = self._gather(session, documents, ingestion)
            evidence, citation_block = self._retrieve(session, sources, retriever, profile)
            findings = self._extract(session, citation_block, profile)
            analysis = self._analyze(session, evidence, citation_block, findings, profile)
            review = self._review(session, analysis, citation_block)
            self._synthesize(session, sources, analysis, review, citation_block, profile)
            self._assess(session)

            # Quality-gated second pass: deeper modes retry once when the first
            # attempt is weak, instead of only flagging it.
            if self._should_rerun(session, profile):
                session.record("rerun", "started", "quality below threshold")
                self._save(session)
                evidence, citation_block = self._retrieve(
                    session, sources, retriever, profile, widen=True
                )
                findings = self._extract(session, citation_block, profile)
                analysis = self._analyze(
                    session, evidence, citation_block, findings, profile
                )
                review = self._review(session, analysis, citation_block)
                self._synthesize(
                    session, sources, analysis, review, citation_block, profile
                )
                self._assess(session)
                session.record("rerun", "completed")

            session.status = ResearchStatus.COMPLETED
            session.completed_at = datetime.now(UTC)
            session.metrics.update(
                {
                    "source_count": len(session.sources),
                    "evidence_count": len(session.evidence),
                    "claim_count": len(session.claims),
                }
            )
            session.record("finalize", "completed")
            self._save(session)
            self._remember(session)
        except _SessionCancelled:
            logger.info("Research session %s was cancelled.", session_id)
        except Exception as exc:  # pipeline boundary: record and stop
            logger.exception("Research session %s failed.", session_id)
            self._fail(session_id, exc)

    def _save(self, session: ResearchSession) -> None:
        """Persist progress, honouring a concurrent cancellation.

        The pipeline holds a long-lived session object while ``cancel()`` writes
        independently, so re-check the stored status before every write to avoid
        overwriting a cancellation (lost update).
        """
        if self._stopping.is_set():  # server shutting down: stop at this step
            raise _SessionCancelled(session.session_id)
        try:
            current = self._store.get(session.session_id)
        except ResearchSessionNotFoundError:  # deleted mid-run: stop quietly
            raise _SessionCancelled(session.session_id) from None
        if current.status is ResearchStatus.CANCELLED:
            raise _SessionCancelled(session.session_id)
        self._store.save(session)

    def _should_rerun(self, session: ResearchSession, profile: ModeProfile) -> bool:
        """Retry once when the mode allows it and quality is below threshold."""
        if not profile.allow_rerun or session.metrics.get("rerun_done"):
            return False
        if not session.evidence:
            return False  # a second pass cannot help without any sources
        quality = (session.quality or {}).get("overall")
        if quality is None:
            return False
        if quality >= profile.quality_threshold:
            return False
        session.metrics["rerun_done"] = True
        return True

    def _understand(self, session: ResearchSession, profile: ModeProfile) -> None:
        """Coordinator: interpret the request into concrete sub-questions."""
        session.status = ResearchStatus.PLANNING
        session.record("understand", "started")
        self._save(session)
        prompt = (
            f"Research request: {session.brief.question}\n"
            f"Topic: {session.brief.topic}\n"
            f"Depth: {session.brief.mode.value}\n"
            + (f"Goals: {'; '.join(session.brief.goals)}\n" if session.brief.goals else "")
            + (
                f"Constraints: {'; '.join(session.brief.constraints)}\n"
                if session.brief.constraints
                else ""
            )
            + f"\n{profile.guidance}\n"
            + f"\nBreak this request into up to {profile.max_sub_questions} specific "
            "sub-questions that must be answered. Return one sub-question per "
            "line, with no extra commentary."
        )
        try:
            output = run_agent(
                self._runtime,
                self._llm,
                coordinator_agent(session.brief.model),
                prompt,
                goal=session.brief.question,
            )
            session.sub_questions = _parse_lines(output, limit=profile.max_sub_questions)
        except Exception as exc:  # coordination is advisory; fall back to the question
            logger.warning(
                "Coordinator step failed for %s: %s", session.session_id, exc
            )
            session.sub_questions = [session.brief.question]
        session.record("understand", "completed", f"{len(session.sub_questions)} sub-questions")
        self._save(session)

    def _plan(self, session: ResearchSession) -> None:
        session.record("plan", "started")
        self._save(session)
        specs = [
            PlanStepSpec(description=description, action=action)
            for description, action in _RESEARCH_STEPS
        ]
        plan = self._planner.plan(goal=session.brief.question, steps=specs)
        session.plan_id = plan.plan_id
        session.record("plan", "completed", f"{len(plan.steps)} steps")
        self._save(session)

    def _gather(
        self,
        session: ResearchSession,
        documents: list[InputDocument],
        ingestion: IngestionService,
    ) -> list[Source]:
        session.status = ResearchStatus.RESEARCHING
        session.record("gather", "started")
        self._save(session)
        sources: list[Source] = []
        for doc in documents:
            if not doc.content.strip():
                continue
            source = Source(
                title=doc.title.strip() or "Untitled document",
                url=doc.url,
                source_type=SourceType.WEB if doc.url else SourceType.DOCUMENT,
                content_excerpt=doc.content.strip()[:500],
            )
            source = with_reliability(source)
            sources.append(source)
            session.sources.append(source)
            self._ingest(source, doc.content, ingestion)
        session.record("gather", "completed", f"{len(sources)} sources")
        self._save(session)
        return sources

    @staticmethod
    def _ingest(source: Source, content: str, ingestion: IngestionService) -> None:
        try:
            document = Document(
                content=content,
                source=source.source_id,
                metadata={"title": source.title, "source_id": source.source_id},
            )
            ingestion.ingest(document)
        except Exception:  # ingestion is best-effort
            logger.warning("Failed to ingest source %s.", source.source_id)

    def _retrieve(
        self,
        session: ResearchSession,
        sources: list[Source],
        retriever: Retriever,
        profile: ModeProfile,
        *,
        widen: bool = False,
    ) -> tuple[list[Evidence], str]:
        session.status = ResearchStatus.ANALYZING
        session.record("retrieve", "started")
        self._save(session)
        source_by_id = {source.source_id: source for source in session.sources}
        top_k = min(profile.top_k, max(1, session.brief.max_sources))
        if widen:
            top_k = min(top_k * 2, 25)  # second pass casts a wider net
        evidence: list[Evidence] = []
        if sources:
            session.evidence = []  # replace prior evidence on a rerun
            context = retriever.retrieve(session.brief.question, top_k=top_k)
            for retrieved in context.retrieved_chunks:
                # The index is per session, but stay defensive: never admit
                # evidence that does not belong to this session's sources.
                if retrieved.source not in source_by_id:
                    logger.warning(
                        "Discarding foreign chunk %s in session %s.",
                        retrieved.chunk.chunk_id,
                        session.session_id,
                    )
                    continue
                item = Evidence(
                    source_id=retrieved.source,
                    snippet=retrieved.chunk.text.strip()[:500],
                    locator=retrieved.chunk.chunk_id,
                    score=retrieved.score,
                )
                evidence.append(item)
                session.evidence.append(item)
        session.record("retrieve", "completed", f"{len(evidence)} evidence spans")
        self._save(session)

        lines: list[str] = []
        markers: dict[str, int] = {}
        for source in session.sources:
            markers[source.source_id] = len(markers) + 1
        for item in evidence:
            source = source_by_id.get(item.source_id)
            marker = markers.get(item.source_id)
            title = source.title if source else "unknown source"
            lines.append(f"[{marker}] ({title}) {item.snippet}")
        citation_block = "\n".join(lines) if lines else "(no sources retrieved)"
        return evidence, citation_block

    def _extract(
        self, session: ResearchSession, citation_block: str, profile: ModeProfile
    ) -> str:
        """Researcher: pull the relevant facts out of the gathered evidence."""
        session.record("extract", "started")
        self._save(session)
        if not session.evidence:
            session.record("extract", "skipped", "no evidence")
            return ""
        questions = "\n".join(f"- {item}" for item in session.sub_questions) or (
            f"- {session.brief.question}"
        )
        prompt = (
            f"Research question: {session.brief.question}\n\n"
            f"Sub-questions:\n{questions}\n\n"
            f"Source material:\n{citation_block}\n\n"
            f"{profile.guidance}\n\n"
            "Extract the facts from the source material that help answer these "
            "questions. Attribute each fact to its citation marker. Do not add "
            "information that is not present in the material."
        )
        try:
            findings = run_agent(
                self._runtime,
                self._llm,
                researcher_agent(session.brief.model),
                prompt,
                goal=session.brief.question,
            )
        except Exception as exc:  # extraction is advisory; analysis can use raw evidence
            logger.warning(
                "Researcher step failed for %s: %s", session.session_id, exc
            )
            session.record("extract", "failed")
            return ""
        session.findings = findings
        session.record("extract", "completed")
        self._save(session)
        return findings

    def _analyze(
        self,
        session: ResearchSession,
        evidence: list[Evidence],
        citation_block: str,
        findings: str = "",
        profile: ModeProfile | None = None,
    ) -> str:
        guidance = profile.guidance if profile is not None else ""
        sub_questions = "\n".join(f"- {item}" for item in session.sub_questions)
        prompt = (
            f"Research question: {session.brief.question}\n\n"
            + (f"Sub-questions:\n{sub_questions}\n\n" if sub_questions else "")
            + (f"Extracted findings:\n{findings}\n\n" if findings.strip() else "")
            + f"Evidence:\n{citation_block}\n\n"
            + (f"{guidance}\n\n" if guidance else "")
            + "Analyze the evidence and answer the question. Compare approaches, "
            "note trade-offs and contradictions, and flag low confidence where "
            "evidence is missing."
        )
        analysis = run_agent(
            self._runtime,
            self._llm,
            analyst_agent(session.brief.model),
            prompt,
            goal=session.brief.question,
        )
        claim = Claim(
            text=analysis.strip().splitlines()[0][:280] if analysis.strip() else "No analysis produced.",
            evidence_ids=[item.evidence_id for item in evidence],
            supported=bool(evidence),
        )
        session.claims.append(claim)
        session.record("analyze", "completed")
        self._save(session)
        return analysis

    def _review(self, session: ResearchSession, analysis: str, citation_block: str) -> str:
        session.status = ResearchStatus.REVIEWING
        session.record("review", "started")
        self._save(session)
        prompt = (
            f"Research question: {session.brief.question}\n\n"
            f"Evidence:\n{citation_block}\n\n"
            f"Proposed analysis:\n{analysis}\n\n"
            "Review the analysis for factual support, coverage, contradictions, "
            "and unsupported claims. List concrete gaps."
        )
        review = run_agent(
            self._runtime,
            self._llm,
            reviewer_agent(session.brief.model),
            prompt,
            goal=session.brief.question,
        )
        session.review_notes.append(review)
        session.record("review", "completed")
        self._save(session)
        return review

    def _synthesize(
        self,
        session: ResearchSession,
        sources: list[Source],
        analysis: str,
        review: str,
        citation_block: str,
        profile: ModeProfile | None = None,
    ) -> None:
        session.status = ResearchStatus.SYNTHESIZING
        session.record("synthesize", "started")
        self._save(session)
        guidance = profile.guidance if profile is not None else ""
        prompt = (
            f"Research question: {session.brief.question}\n\n"
            f"Evidence (cite with these markers):\n{citation_block}\n\n"
            f"Analysis:\n{analysis}\n\n"
            f"Reviewer notes:\n{review}\n\n"
            + (f"{guidance}\n\n" if guidance else "")
            + "Write the final research report with an executive summary, key "
            "findings, analysis, limitations, and a conclusion."
        )
        body = run_agent(
            self._runtime,
            self._llm,
            synthesizer_agent(session.brief.model),
            prompt,
            goal=session.brief.question,
        )
        citations = [
            Citation(
                marker=f"[{index}]",
                source_id=source.source_id,
                title=source.title,
                url=source.url,
            )
            for index, source in enumerate(session.sources, start=1)
        ]
        summary = body.strip().split("\n\n", 1)[0] if body.strip() else ""
        sections = [ReportSection(heading="Report", body=body.strip())]
        content = render(
            session.brief.output_format,
            title=session.brief.topic,
            body=body,
            citations=citations,
            sections=sections,
            include_references=session.brief.citation_required,
        )
        session.report = ResearchReport(
            title=session.brief.topic,
            summary=summary,
            sections=sections,
            citations=citations,
            output_format=session.brief.output_format,
            content=content,
        )
        session.record("synthesize", "completed")
        self._save(session)

    def _assess(self, session: ResearchSession) -> None:
        """Score quality, surface source conflicts, and record a reflection.

        Assessment is advisory: a scoring failure must never discard an
        otherwise-successful report, so every step here is non-fatal.
        """
        session.record("assess", "started")
        self._save(session)
        try:
            conflicts = detect_conflicts(session.evidence)
            session.conflicts = [c.model_dump(mode="json") for c in conflicts]
            quality = score_research(
                sources=session.sources,
                evidence=session.evidence,
                claims=session.claims,
                report=session.report,
                sub_questions=session.sub_questions,
                conflicts=conflicts,
            )
            session.quality = quality.model_dump(mode="json")
        except Exception:  # assessment must not fail a successful session
            logger.warning("Quality assessment failed for %s.", session.session_id)
            session.record("assess", "failed")
            self._save(session)
            return

        observations: list[str] = []
        recommendations: list[str] = []
        if not session.evidence:
            observations.append("No evidence was retrieved for this question.")
            recommendations.append("Supply source documents or enable a search backend.")
        if quality.citation_accuracy < 1.0:
            observations.append("Some citations do not resolve to a tracked source.")
            recommendations.append("Re-check citation markers against the source list.")
        if quality.coverage < 1.0:
            observations.append("Not every sub-question is clearly addressed.")
            recommendations.append("Run additional research on the uncovered sub-questions.")
        if conflicts:
            observations.append(f"{len(conflicts)} conflicting evidence pair(s) detected.")
            recommendations.append("Report the disagreement rather than choosing a side.")

        outcome = ReflectionOutcome.SUCCEEDED
        if not session.evidence or quality.overall < 0.5:
            outcome = ReflectionOutcome.FAILED
        elif observations:
            outcome = ReflectionOutcome.PARTIAL

        try:
            result = self._reflector.reflect(
                assessment=(
                    f"Research quality {quality.overall:.2f} across "
                    f"{quality.source_count} source(s) and {quality.evidence_count} "
                    "evidence span(s)."
                ),
                outcome=outcome,
                observations=observations,
                recommendations=recommendations,
            )
            session.reflection = result.assessment
        except Exception as exc:  # reflection is advisory
            logger.warning(
                "Reflection step failed for %s: %s", session.session_id, exc
            )

        session.metrics["quality"] = quality.overall
        session.metrics["conflict_count"] = quality.conflict_count
        session.metrics["needs_more_research"] = outcome is not ReflectionOutcome.SUCCEEDED
        session.record("assess", "completed", f"quality={quality.overall:.2f}")
        self._save(session)

    def _remember(self, session: ResearchSession) -> None:
        """Persist the finished session as episodic memory (ROADMAP §12).

        Episodic memory is what lets a later request answer "what did we already
        research, and what did we conclude?".
        """
        if self._memory is None:
            return
        summary = session.report.summary if session.report else session.brief.question
        quality = (session.quality or {}).get("overall")
        try:
            self._memory.remember(
                Memory(
                    content=(
                        f"Research on '{session.brief.topic}': {summary}"
                        f" (sources={len(session.sources)}, quality={quality})"
                    )[:2000],
                    memory_type=MemoryType.EPISODIC,
                    scope=MemoryScope.SESSION,
                    scope_id=session.session_id,
                    source="research",
                    metadata={
                        "topic": session.brief.topic,
                        "question": session.brief.question,
                        "mode": session.brief.mode.value,
                    },
                )
            )
        except Exception:  # memory is best-effort
            logger.warning("Failed to store episodic memory for %s.", session.session_id)

    def recall_prior_research(self, text: str, *, limit: int = 5) -> list[str]:
        """Recall summaries of previous research sessions matching ``text``."""
        if self._memory is None:
            return []
        try:
            result = self._memory.search(
                MemoryQuery(text=text, memory_type=MemoryType.EPISODIC, limit=limit)
            )
        except Exception:  # recall is advisory
            logger.warning("Episodic recall failed.")
            return []
        return [memory.content for memory in result.memories]

    def _fail(self, session_id: str, exc: Exception) -> None:
        try:
            session = self._store.get(session_id)
            if session.is_terminal:
                return
            session.status = ResearchStatus.FAILED
            session.completed_at = datetime.now(UTC)
            session.error = f"{type(exc).__name__}: {exc}"[:500]
            session.record("error", "failed", type(exc).__name__)
            self._store.save(session)
        except Exception:  # failure recording is best-effort
            logger.exception("Could not record failure for session %s.", session_id)

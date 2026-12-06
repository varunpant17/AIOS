"""Domain model for the Research Assistant application.

These are provider-neutral, in-memory domain objects. Persistence adapters
(see ROADMAP milestone M-P1) can later back the same shapes with a database.
"""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _utcnow() -> datetime:
    return datetime.now(UTC)


class ResearchMode(StrEnum):
    """Breadth/depth profile for a research run (see ROADMAP §28)."""

    QUICK = "quick"
    DEEP = "deep"
    ACADEMIC = "academic"
    TECHNICAL = "technical"
    COMPETITIVE = "competitive"
    INTERNAL = "internal"


class ResearchStatus(StrEnum):
    """Lifecycle of a research session."""

    PENDING = "pending"
    PLANNING = "planning"
    RESEARCHING = "researching"
    ANALYZING = "analyzing"
    REVIEWING = "reviewing"
    SYNTHESIZING = "synthesizing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATUSES: frozenset[ResearchStatus] = frozenset(
    {ResearchStatus.COMPLETED, ResearchStatus.FAILED, ResearchStatus.CANCELLED}
)


class SourceType(StrEnum):
    WEB = "web"
    DOCUMENT = "document"
    PAPER = "paper"
    REPORT = "report"
    DATASET = "dataset"
    REPOSITORY = "repository"
    INTERNAL = "internal"
    OTHER = "other"


class OutputFormat(StrEnum):
    MARKDOWN = "markdown"
    HTML = "html"
    JSON = "json"


class ResearchBrief(BaseModel):
    """Normalized, structured understanding of a research request (ROADMAP §2)."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=1)
    question: str = Field(min_length=1)
    mode: ResearchMode = ResearchMode.QUICK
    model: str | None = None
    goals: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    output_format: OutputFormat = OutputFormat.MARKDOWN
    domain: str | None = None
    time_range: str | None = None
    max_sources: int = Field(default=10, ge=1, le=100)
    citation_required: bool = True

    @field_validator("topic", "question")
    @classmethod
    def reject_whitespace_only(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value must contain non-whitespace text")
        return value


class Source(BaseModel):
    """An explicit, tracked source object (ROADMAP §8)."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1)
    title: str = Field(min_length=1)
    url: str | None = None
    author: str | None = None
    published_at: str | None = None
    source_type: SourceType = SourceType.OTHER
    retrieved_at: datetime = Field(default_factory=_utcnow)
    content_excerpt: str | None = None
    reliability: float | None = Field(default=None, ge=0.0, le=1.0)
    metadata: dict[str, Any] = Field(default_factory=dict)


class Evidence(BaseModel):
    """A snippet extracted from a source that supports a claim (ROADMAP §9)."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1)
    source_id: str = Field(min_length=1)
    snippet: str = Field(min_length=1)
    locator: str | None = None
    score: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class Claim(BaseModel):
    """An assertion linked to supporting evidence (ROADMAP §9, §26, §33)."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1)
    text: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    supported: bool = False
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class ReportSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    heading: str = Field(min_length=1)
    body: str = ""


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    marker: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    title: str = ""
    url: str | None = None


class ResearchReport(BaseModel):
    """Structured final output with citations (ROADMAP §26, §27)."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)
    summary: str = ""
    sections: list[ReportSection] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    output_format: OutputFormat = OutputFormat.MARKDOWN
    content: str = ""
    generated_at: datetime = Field(default_factory=_utcnow)


class ProgressEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: str = Field(min_length=1)
    status: str = Field(min_length=1)
    detail: str | None = None
    timestamp: datetime = Field(default_factory=_utcnow)


class ResearchSession(BaseModel):
    """The stateful record of one research request end to end (ROADMAP §13)."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(default_factory=lambda: str(uuid4()), min_length=1)
    #: The user who started the session; ``None`` only for system-run sessions.
    owner_id: int | None = None
    brief: ResearchBrief
    status: ResearchStatus = ResearchStatus.PENDING
    plan_id: str | None = None
    sub_questions: list[str] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    findings: str | None = None
    claims: list[Claim] = Field(default_factory=list)
    conflicts: list[dict[str, Any]] = Field(default_factory=list)
    quality: dict[str, Any] | None = None
    reflection: str | None = None
    review_notes: list[str] = Field(default_factory=list)
    report: ResearchReport | None = None
    progress: list[ProgressEvent] = Field(default_factory=list)
    error: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)
    started_at: datetime | None = None
    completed_at: datetime | None = None

    def record(self, stage: str, status: str, detail: str | None = None) -> None:
        self.progress.append(ProgressEvent(stage=stage, status=status, detail=detail))
        self.updated_at = _utcnow()

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES


class ResearchSessionSummary(BaseModel):
    """Lightweight view of a session for history lists."""

    model_config = ConfigDict(extra="forbid")

    session_id: str
    question: str
    status: ResearchStatus
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, session: "ResearchSession") -> "ResearchSessionSummary":
        return cls(
            session_id=session.session_id,
            question=session.brief.question,
            status=session.status,
            created_at=session.created_at,
            updated_at=session.updated_at,
        )

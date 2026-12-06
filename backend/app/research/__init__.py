"""Research Assistant application built on the AIOS platform."""

from app.research.brief import build_brief
from app.research.errors import (
    InvalidResearchRequestError,
    ResearchError,
    ResearchExecutionError,
    ResearchSessionNotFoundError,
    ResearchStoreError,
)
from app.research.factory import build_research_service
from app.research.service import InputDocument, ResearchService
from app.research.store import InMemoryResearchStore, ResearchStore
from app.research.types import (
    Citation,
    Claim,
    Evidence,
    OutputFormat,
    ReportSection,
    ResearchBrief,
    ResearchMode,
    ResearchReport,
    ResearchSession,
    ResearchSessionSummary,
    ResearchStatus,
    Source,
    SourceType,
)

__all__ = [
    "Citation",
    "Claim",
    "Evidence",
    "InMemoryResearchStore",
    "InputDocument",
    "InvalidResearchRequestError",
    "OutputFormat",
    "ReportSection",
    "ResearchBrief",
    "ResearchError",
    "ResearchExecutionError",
    "ResearchMode",
    "ResearchReport",
    "ResearchService",
    "ResearchSession",
    "ResearchSessionNotFoundError",
    "ResearchSessionSummary",
    "ResearchStatus",
    "ResearchStore",
    "ResearchStoreError",
    "Source",
    "SourceType",
    "build_brief",
    "build_research_service",
]

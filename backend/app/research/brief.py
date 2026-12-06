"""Deterministic research-request understanding (ROADMAP §2).

Turns a raw user request plus optional structured overrides into a normalized
``ResearchBrief``. This is intentionally deterministic and dependency-free; an
LLM-assisted enrichment pass can be layered on later without changing callers.
"""

from __future__ import annotations

from app.research.errors import InvalidResearchRequestError
from app.research.types import OutputFormat, ResearchBrief, ResearchMode


def _derive_topic(question: str) -> str:
    """Derive a short topic label from the question text."""
    cleaned = question.strip().rstrip("?.").strip()
    words = cleaned.split()
    if not words:
        return cleaned
    return " ".join(words[:8])


def build_brief(
    query: str,
    *,
    mode: ResearchMode | str = ResearchMode.QUICK,
    output_format: OutputFormat | str = OutputFormat.MARKDOWN,
    goals: list[str] | None = None,
    constraints: list[str] | None = None,
    domain: str | None = None,
    time_range: str | None = None,
    max_sources: int = 10,
    citation_required: bool = True,
    topic: str | None = None,
) -> ResearchBrief:
    if not isinstance(query, str) or not query.strip():
        raise InvalidResearchRequestError("A non-empty research query is required.")
    try:
        return ResearchBrief(
            topic=topic.strip() if topic and topic.strip() else _derive_topic(query),
            question=query.strip(),
            mode=ResearchMode(mode),
            output_format=OutputFormat(output_format),
            goals=[goal.strip() for goal in (goals or []) if goal.strip()],
            constraints=[c.strip() for c in (constraints or []) if c.strip()],
            domain=domain.strip() if domain and domain.strip() else None,
            time_range=time_range.strip() if time_range and time_range.strip() else None,
            max_sources=max_sources,
            citation_required=citation_required,
        )
    except (ValueError, TypeError) as exc:
        raise InvalidResearchRequestError(str(exc)) from exc

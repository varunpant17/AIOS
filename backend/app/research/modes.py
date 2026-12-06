"""Depth profiles that make :class:`ResearchMode` behave differently (ROADMAP §28).

Previously the mode was recorded on the brief but never changed execution, so
"quick" and "deep" produced identical work. Each mode now maps to concrete
retrieval breadth, evidence budget, and quality expectations.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.research.types import ResearchMode


class ModeProfile(BaseModel):
    """Execution parameters derived from the requested research depth."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    top_k: int = Field(ge=1, le=50)
    max_sub_questions: int = Field(ge=1, le=20)
    #: Quality below this triggers one additional research pass.
    quality_threshold: float = Field(ge=0.0, le=1.0)
    #: Whether a second pass is permitted at all.
    allow_rerun: bool = False
    #: Extra guidance appended to agent prompts.
    guidance: str = ""


_PROFILES: dict[ResearchMode, ModeProfile] = {
    ResearchMode.QUICK: ModeProfile(
        top_k=4,
        max_sub_questions=3,
        quality_threshold=0.0,
        allow_rerun=False,
        guidance="Be concise. Prioritise the most directly relevant evidence.",
    ),
    ResearchMode.DEEP: ModeProfile(
        top_k=12,
        max_sub_questions=8,
        quality_threshold=0.7,
        allow_rerun=True,
        guidance=(
            "Be thorough. Examine multiple angles, surface trade-offs, and "
            "explicitly note gaps and disagreement between sources."
        ),
    ),
    ResearchMode.ACADEMIC: ModeProfile(
        top_k=10,
        max_sub_questions=6,
        quality_threshold=0.75,
        allow_rerun=True,
        guidance=(
            "Prioritise primary sources and methodology. Attribute every claim "
            "precisely and distinguish established findings from preliminary ones."
        ),
    ),
    ResearchMode.TECHNICAL: ModeProfile(
        top_k=8,
        max_sub_questions=6,
        quality_threshold=0.65,
        allow_rerun=True,
        guidance=(
            "Focus on technical specifics: architecture, configuration, limits, "
            "and measured behaviour. Prefer documentation and source material."
        ),
    ),
    ResearchMode.COMPETITIVE: ModeProfile(
        top_k=10,
        max_sub_questions=6,
        quality_threshold=0.65,
        allow_rerun=True,
        guidance=(
            "Compare offerings side by side. Keep positioning claims separate "
            "from verified capability."
        ),
    ),
    ResearchMode.INTERNAL: ModeProfile(
        top_k=8,
        max_sub_questions=5,
        quality_threshold=0.6,
        allow_rerun=False,
        guidance=(
            "Use only the supplied internal material. Do not speculate beyond it."
        ),
    ),
}


def profile_for(mode: ResearchMode) -> ModeProfile:
    """Return the execution profile for a research mode."""
    return _PROFILES.get(mode, _PROFILES[ResearchMode.QUICK])

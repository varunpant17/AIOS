"""Heuristic source reliability scoring (ROADMAP §8).

``Source.reliability`` existed but was never populated. This assigns a
transparent, explainable score from observable signals only — never from the
content's persuasiveness. It is a triage aid, not a verdict: a low score means
"verify this", not "this is false".
"""

from __future__ import annotations

from urllib.parse import urlparse

from app.research.types import Source, SourceType

# Base credibility by source category.
_TYPE_BASELINE: dict[SourceType, float] = {
    SourceType.PAPER: 0.85,
    SourceType.DOCUMENT: 0.7,
    SourceType.REPORT: 0.7,
    SourceType.DATASET: 0.75,
    SourceType.REPOSITORY: 0.65,
    SourceType.INTERNAL: 0.7,
    SourceType.WEB: 0.5,
    SourceType.OTHER: 0.5,
}

# Domain suffixes that generally indicate institutional publishing.
_TRUSTED_SUFFIXES = (".edu", ".gov", ".ac.uk", ".int")
_PREPRINT_HOSTS = ("arxiv.org", "biorxiv.org", "medrxiv.org", "ssrn.com")


def score_source(source: Source) -> float:
    """Return a 0..1 reliability estimate for a source."""
    score = _TYPE_BASELINE.get(source.source_type, 0.5)

    if source.url:
        host = (urlparse(source.url).hostname or "").casefold()
        if host.endswith(_TRUSTED_SUFFIXES):
            score += 0.15
        elif any(host.endswith(preprint) for preprint in _PREPRINT_HOSTS):
            # Preprints are valuable but not peer reviewed.
            score += 0.05
        if urlparse(source.url).scheme == "http":
            score -= 0.05  # unencrypted transport is a weak negative signal
    # Attribution and dating are basic markers of a citable source.
    if source.author:
        score += 0.05
    if source.published_at:
        score += 0.05
    if not source.title.strip() or source.title.strip().casefold() in {
        "untitled",
        "untitled document",
    }:
        score -= 0.1

    return round(min(max(score, 0.0), 1.0), 3)


def with_reliability(source: Source) -> Source:
    """Return a copy of the source with its reliability populated."""
    return source.model_copy(update={"reliability": score_source(source)})

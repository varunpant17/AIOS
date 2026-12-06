"""Research quality analysis: conflict detection and quality metrics.

Deterministic, LLM-free analysis over gathered evidence and the produced
report. Keeping this dependency-free means quality signals are reproducible and
cheap, and can gate the pipeline before spending tokens on synthesis.

Covers ROADMAP §16 (reviewer checks), §17 (evaluation metrics) and §32
(conflict detection).
"""

from __future__ import annotations

import re
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.research.types import Claim, Evidence, ResearchReport, Source

# Terms whose presence on one side and negation on the other suggests a
# contradiction. Deliberately small and explicit rather than a fuzzy model.
_POLARITY_PAIRS: tuple[tuple[str, str], ...] = (
    ("increase", "decrease"),
    ("increases", "decreases"),
    ("improve", "worsen"),
    ("improves", "worsens"),
    ("faster", "slower"),
    ("higher", "lower"),
    ("reduce", "raise"),
    ("reduces", "raises"),
    ("supports", "lacks"),
    ("better", "worse"),
)

_NEGATION = re.compile(r"\b(?:not|never|no|cannot|can't|doesn't|does not)\b", re.I)
_STOPWORDS = frozenset(
    """a an the of to in on for and or is are was were be been being with by as at from
    it its this that these those than then so such but if into over under more most less
    least very can could may might will would should must do does did has have had""".split()
)


class ConflictKind(StrEnum):
    POLARITY = "polarity"
    NEGATION = "negation"


class EvidenceConflict(BaseModel):
    """Two evidence spans that appear to disagree."""

    model_config = ConfigDict(extra="forbid")

    kind: ConflictKind
    left_evidence_id: str
    right_evidence_id: str
    left_source_id: str
    right_source_id: str
    shared_terms: list[str] = Field(default_factory=list)
    detail: str = ""


class ResearchQuality(BaseModel):
    """Quantified quality signals for one research session."""

    model_config = ConfigDict(extra="forbid")

    source_count: int = Field(ge=0)
    evidence_count: int = Field(ge=0)
    claim_count: int = Field(ge=0)
    supported_claim_ratio: float = Field(ge=0.0, le=1.0)
    citation_accuracy: float = Field(ge=0.0, le=1.0)
    coverage: float = Field(ge=0.0, le=1.0)
    conflict_count: int = Field(ge=0)
    overall: float = Field(ge=0.0, le=1.0)


def _content_terms(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.casefold())
    return {word for word in words if word not in _STOPWORDS and len(word) > 2}


def detect_conflicts(evidence: list[Evidence]) -> list[EvidenceConflict]:
    """Flag evidence pairs that discuss the same subject but disagree.

    Conservative by design: a pair is only reported when the two spans share
    meaningful subject terms *and* differ in polarity or negation. The goal is
    to surface disagreement for a human or the reviewer agent, never to decide
    which source is correct.
    """
    conflicts: list[EvidenceConflict] = []
    for i, left in enumerate(evidence):
        left_terms = _content_terms(left.snippet)
        left_negated = bool(_NEGATION.search(left.snippet))
        for right in evidence[i + 1 :]:
            if left.source_id == right.source_id:
                continue  # disagreement within one source is not cross-source conflict
            right_terms = _content_terms(right.snippet)
            shared = left_terms & right_terms
            if len(shared) < 2:
                continue

            polarity_hit = next(
                (
                    (positive, negative)
                    for positive, negative in _POLARITY_PAIRS
                    if (positive in left_terms and negative in right_terms)
                    or (negative in left_terms and positive in right_terms)
                ),
                None,
            )
            if polarity_hit is not None:
                conflicts.append(
                    EvidenceConflict(
                        kind=ConflictKind.POLARITY,
                        left_evidence_id=left.evidence_id,
                        right_evidence_id=right.evidence_id,
                        left_source_id=left.source_id,
                        right_source_id=right.source_id,
                        shared_terms=sorted(shared)[:5],
                        detail=(
                            f"Sources differ on '{polarity_hit[0]}' vs "
                            f"'{polarity_hit[1]}' for a shared subject."
                        ),
                    )
                )
                continue

            right_negated = bool(_NEGATION.search(right.snippet))
            if left_negated != right_negated and len(shared) >= 3:
                conflicts.append(
                    EvidenceConflict(
                        kind=ConflictKind.NEGATION,
                        left_evidence_id=left.evidence_id,
                        right_evidence_id=right.evidence_id,
                        left_source_id=left.source_id,
                        right_source_id=right.source_id,
                        shared_terms=sorted(shared)[:5],
                        detail="One source negates a statement the other asserts.",
                    )
                )
    return conflicts


def _citation_accuracy(report: ResearchReport | None, sources: list[Source]) -> float:
    """Fraction of citation markers in the report that resolve to a real source."""
    if report is None or not report.citations:
        return 0.0
    valid_ids = {source.source_id for source in sources}
    resolved = sum(1 for citation in report.citations if citation.source_id in valid_ids)
    return resolved / len(report.citations)


def _coverage(report: ResearchReport | None, sub_questions: list[str]) -> float:
    """Fraction of sub-questions whose key terms appear in the report body."""
    if not sub_questions:
        return 1.0 if report is not None else 0.0
    if report is None or not report.content.strip():
        return 0.0
    body = _content_terms(report.content)
    answered = 0
    for question in sub_questions:
        terms = _content_terms(question)
        if not terms:
            continue
        overlap = len(terms & body) / len(terms)
        if overlap >= 0.5:
            answered += 1
    return answered / len(sub_questions)


def score_research(
    *,
    sources: list[Source],
    evidence: list[Evidence],
    claims: list[Claim],
    report: ResearchReport | None,
    sub_questions: list[str],
    conflicts: list[EvidenceConflict] | None = None,
) -> ResearchQuality:
    """Compute deterministic quality signals for a completed research session."""
    detected = conflicts if conflicts is not None else detect_conflicts(evidence)
    supported_ratio = (
        sum(1 for claim in claims if claim.supported) / len(claims) if claims else 0.0
    )
    accuracy = _citation_accuracy(report, sources)
    coverage = _coverage(report, sub_questions)
    grounded = 1.0 if evidence else 0.0

    # Weighted blend; grounding and citation correctness matter most because an
    # ungrounded or miscited report is unusable regardless of how complete it reads.
    overall = (
        0.30 * grounded
        + 0.25 * accuracy
        + 0.25 * coverage
        + 0.20 * supported_ratio
    )
    if detected:
        # Unresolved contradictions cap confidence.
        overall = min(overall, 0.75)

    return ResearchQuality(
        source_count=len(sources),
        evidence_count=len(evidence),
        claim_count=len(claims),
        supported_claim_ratio=round(supported_ratio, 4),
        citation_accuracy=round(accuracy, 4),
        coverage=round(coverage, 4),
        conflict_count=len(detected),
        overall=round(min(max(overall, 0.0), 1.0), 4),
    )

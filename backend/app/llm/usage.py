"""Token usage and cost accounting for LLM calls (ROADMAP §40).

Pricing is expressed in cost per 1000 tokens and is entirely caller-supplied,
so no provider prices are hard-coded or assumed. Unknown models simply record
token counts with zero cost rather than guessing.
"""

from __future__ import annotations

from threading import RLock

from pydantic import BaseModel, Field

from app.llm.types import LLMResponse


class ModelPrice(BaseModel):
    """Cost per 1000 prompt/completion tokens for one model."""

    prompt_per_1k: float = Field(ge=0)
    completion_per_1k: float = Field(ge=0)


class UsageRecord(BaseModel):
    model: str
    provider: str | None = None
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    cost: float = Field(default=0.0, ge=0)


class UsageTotals(BaseModel):
    calls: int = Field(default=0, ge=0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    cost: float = Field(default=0.0, ge=0)


class UsageTracker:
    """Thread-safe aggregation of token usage and estimated spend."""

    def __init__(self, pricing: dict[str, ModelPrice] | None = None) -> None:
        self._pricing = dict(pricing or {})
        self._records: list[UsageRecord] = []
        self._lock = RLock()

    def price_for(self, model: str) -> ModelPrice | None:
        return self._pricing.get(model)

    def record(self, response: LLMResponse, *, model: str | None = None) -> UsageRecord:
        """Record one LLM response; missing token counts are treated as zero."""
        resolved = response.model or model or "unknown"
        prompt = response.prompt_tokens or 0
        completion = response.completion_tokens or 0
        total = response.total_tokens or (prompt + completion)
        price = self._pricing.get(resolved)
        cost = 0.0
        if price is not None:
            cost = (prompt / 1000) * price.prompt_per_1k + (
                completion / 1000
            ) * price.completion_per_1k
        entry = UsageRecord(
            model=resolved,
            provider=response.provider,
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=total,
            cost=round(cost, 6),
        )
        with self._lock:
            self._records.append(entry)
        return entry

    def records(self) -> list[UsageRecord]:
        with self._lock:
            return list(self._records)

    def totals(self) -> UsageTotals:
        with self._lock:
            records = list(self._records)
        return UsageTotals(
            calls=len(records),
            prompt_tokens=sum(item.prompt_tokens for item in records),
            completion_tokens=sum(item.completion_tokens for item in records),
            total_tokens=sum(item.total_tokens for item in records),
            cost=round(sum(item.cost for item in records), 6),
        )

    def reset(self) -> None:
        with self._lock:
            self._records.clear()


class BudgetExceededError(Exception):
    """Raised when a configured token or cost budget is exhausted."""


class UsageBudget:
    """Optional hard limits enforced against a :class:`UsageTracker`."""

    def __init__(
        self,
        tracker: UsageTracker,
        *,
        max_total_tokens: int | None = None,
        max_cost: float | None = None,
        max_calls: int | None = None,
    ) -> None:
        self._tracker = tracker
        self._max_total_tokens = max_total_tokens
        self._max_cost = max_cost
        self._max_calls = max_calls

    def check(self) -> None:
        """Raise if any configured budget has been exceeded."""
        totals = self._tracker.totals()
        if self._max_calls is not None and totals.calls >= self._max_calls:
            raise BudgetExceededError(f"Call budget of {self._max_calls} exhausted.")
        if self._max_total_tokens is not None and totals.total_tokens >= self._max_total_tokens:
            raise BudgetExceededError(
                f"Token budget of {self._max_total_tokens} exhausted."
            )
        if self._max_cost is not None and totals.cost >= self._max_cost:
            raise BudgetExceededError(f"Cost budget of {self._max_cost} exhausted.")

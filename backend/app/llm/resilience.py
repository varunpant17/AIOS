"""Retry, backoff, and fallback policy for the LLM boundary.

Implemented with the standard library so it adds no runtime dependency.
Only transient failures (``LLMProviderUnavailableError`` and its subclasses,
which cover timeouts and rate limits) are retried; configuration, auth, and
invalid-request errors fail fast because retrying them cannot help.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass

from app.llm.exceptions import LLMError, LLMProviderUnavailableError


@dataclass(frozen=True)
class RetryPolicy:
    """Bounded exponential backoff with optional jitter."""

    max_attempts: int = 3
    initial_backoff_seconds: float = 0.5
    max_backoff_seconds: float = 8.0
    multiplier: float = 2.0
    jitter: bool = True

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if self.initial_backoff_seconds < 0:
            raise ValueError("initial_backoff_seconds cannot be negative")
        if self.max_backoff_seconds < self.initial_backoff_seconds:
            raise ValueError("max_backoff_seconds must be >= initial_backoff_seconds")
        if self.multiplier < 1:
            raise ValueError("multiplier must be at least 1")

    def backoff_for(self, attempt: int) -> float:
        """Delay before the given 1-based retry attempt."""
        if attempt < 1:
            raise ValueError("attempt must be at least 1")
        delay = self.initial_backoff_seconds * (self.multiplier ** (attempt - 1))
        delay = min(delay, self.max_backoff_seconds)
        if self.jitter and delay > 0:
            # Full jitter avoids synchronized retry storms across callers.
            delay = random.uniform(0, delay)  # noqa: S311 - not security sensitive
        return delay


def is_retryable(error: BaseException) -> bool:
    """Only transient provider-side failures are worth retrying."""
    return isinstance(error, LLMProviderUnavailableError)


def sleep(seconds: float) -> None:
    """Indirection point so tests can run without real delays."""
    if seconds > 0:
        time.sleep(seconds)


__all__ = ["RetryPolicy", "is_retryable", "sleep", "LLMError"]

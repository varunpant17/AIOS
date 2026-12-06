"""Redaction of secrets and PII before telemetry leaves the process.

The observability layer accepts arbitrary JSON metadata and previously emitted
it verbatim, so anything a caller attached — an API key, a bearer token, an
email address — would land in logs and sinks. This module scrubs values before
emission.

Redaction is deliberately conservative: it never raises, and on any unexpected
input it returns a safe placeholder rather than risking a leak.
"""

from __future__ import annotations

import re
from typing import Any

REDACTED = "[REDACTED]"

#: Key names whose values are always replaced, regardless of content.
_SENSITIVE_KEYS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "auth",
    "credential",
    "private_key",
    "access_key",
    "session_id",
    "cookie",
)

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Email addresses
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"), "[EMAIL]"),
    # JWTs (three base64url segments)
    (re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\b"), "[JWT]"),
    # Bearer tokens
    (re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}", re.I), "Bearer [REDACTED]"),
    # Common vendor API key shapes
    (re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9]{16,}\b"), "[API_KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"), "[API_KEY]"),
    (re.compile(r"\bAKIA[0-9A-Z]{12,}\b"), "[AWS_KEY]"),
    # Credit-card-like digit runs (13-19 digits, optional separators)
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[CARD]"),
    # Connection strings with inline credentials
    (re.compile(r"\b(\w+)://[^:\s]+:[^@\s]+@"), r"\1://[REDACTED]@"),
)

_MAX_DEPTH = 6
_MAX_STRING = 2000


def redact_text(value: str) -> str:
    """Replace secret-looking substrings in free text."""
    result = value if len(value) <= _MAX_STRING else value[:_MAX_STRING] + "…"
    for pattern, replacement in _PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def _is_sensitive_key(key: str) -> bool:
    lowered = key.casefold()
    return any(marker in lowered for marker in _SENSITIVE_KEYS)


def redact(value: Any, *, _depth: int = 0) -> Any:
    """Recursively redact secrets from a JSON-like value.

    Never raises: unknown types are coerced to a safe string representation.
    """
    try:
        if _depth > _MAX_DEPTH:
            return REDACTED
        if value is None or isinstance(value, bool | int | float):
            return value
        if isinstance(value, str):
            return redact_text(value)
        if isinstance(value, dict):
            return {
                str(key): (
                    REDACTED
                    if _is_sensitive_key(str(key))
                    else redact(item, _depth=_depth + 1)
                )
                for key, item in value.items()
            }
        if isinstance(value, list | tuple | set):
            return [redact(item, _depth=_depth + 1) for item in value]
        return redact_text(str(value))
    except Exception:  # redaction must never break telemetry
        return REDACTED


def redact_metadata(metadata: dict[str, Any] | None) -> dict[str, Any] | None:
    """Redact an observability metadata mapping, preserving its shape."""
    if metadata is None:
        return None
    redacted = redact(metadata)
    return redacted if isinstance(redacted, dict) else {"value": REDACTED}

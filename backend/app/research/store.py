"""Research session stores.

``ResearchStore`` is the port the service depends on. ``InMemoryResearchStore``
is the process-local adapter used by tests and library callers; the durable
PostgreSQL adapter lives in ``app.repositories.research_session_repository``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from threading import RLock
from typing import Protocol

from app.research.errors import ResearchSessionNotFoundError, ResearchStoreError
from app.research.types import (
    ResearchSession,
    ResearchSessionSummary,
    ResearchStatus,
)

# Aliases: inside the store classes the method name ``list`` shadows the builtin.
SessionList = list[ResearchSession]
SummaryList = list[ResearchSessionSummary]

INTERRUPTED_MESSAGE = "Interrupted: the server restarted before this research finished."


class ResearchStore(Protocol):
    """Persistence port for research sessions."""

    def create(self, session: ResearchSession) -> ResearchSession: ...

    def get(self, session_id: str) -> ResearchSession: ...

    def save(self, session: ResearchSession) -> ResearchSession: ...

    def list(self, owner_id: int | None = None) -> SessionList: ...

    def summaries(
        self, owner_id: int | None = None, limit: int = 100
    ) -> SummaryList: ...

    def delete(self, session_id: str) -> None: ...

    def fail_interrupted(self) -> int: ...


def mark_interrupted(session: ResearchSession) -> ResearchSession:
    """Mark a session left running by a previous process as failed."""
    session.status = ResearchStatus.FAILED
    session.error = INTERRUPTED_MESSAGE
    session.completed_at = datetime.now(UTC)
    session.record("error", "failed", "interrupted by restart")
    return session


class InMemoryResearchStore:
    """Thread-safe in-process store for research sessions."""

    def __init__(self) -> None:
        self._sessions: dict[str, ResearchSession] = {}
        self._lock = RLock()

    def create(self, session: ResearchSession) -> ResearchSession:
        if not isinstance(session, ResearchSession):
            raise ResearchStoreError("Store accepts validated ResearchSession objects.")
        with self._lock:
            if session.session_id in self._sessions:
                raise ResearchStoreError(
                    f"Research session '{session.session_id}' already exists."
                )
            stored = session.model_copy(deep=True)
            self._sessions[session.session_id] = stored
            return stored.model_copy(deep=True)

    def get(self, session_id: str) -> ResearchSession:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                raise ResearchSessionNotFoundError(
                    f"Research session '{session_id}' was not found."
                )
            return session.model_copy(deep=True)

    def save(self, session: ResearchSession) -> ResearchSession:
        if not isinstance(session, ResearchSession):
            raise ResearchStoreError("Store accepts validated ResearchSession objects.")
        with self._lock:
            if session.session_id not in self._sessions:
                raise ResearchSessionNotFoundError(
                    f"Research session '{session.session_id}' was not found."
                )
            stored = session.model_copy(deep=True)
            self._sessions[session.session_id] = stored
            return stored.model_copy(deep=True)

    def list(self, owner_id: int | None = None) -> SessionList:
        """Return sessions newest first, optionally only those of one owner."""
        with self._lock:
            sessions = [
                session.model_copy(deep=True)
                for session in self._sessions.values()
                if owner_id is None or session.owner_id == owner_id
            ]
        sessions.sort(key=lambda session: session.created_at, reverse=True)
        return sessions

    def summaries(
        self, owner_id: int | None = None, limit: int = 100
    ) -> SummaryList:
        return [ResearchSessionSummary.of(s) for s in self.list(owner_id)[:limit]]

    def delete(self, session_id: str) -> None:
        with self._lock:
            if session_id not in self._sessions:
                raise ResearchSessionNotFoundError(
                    f"Research session '{session_id}' was not found."
                )
            del self._sessions[session_id]

    def fail_interrupted(self) -> int:
        """Fail sessions that are not terminal; returns how many were changed."""
        with self._lock:
            stale = [s for s in self._sessions.values() if not s.is_terminal]
            for session in stale:
                mark_interrupted(session)
            return len(stale)

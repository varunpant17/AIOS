"""PostgreSQL-backed research session store.

Implements the ``ResearchStore`` port. Each call opens its own short-lived
database session, so the store is safe to share between the request threads and
the research worker threads.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.research_session import ResearchSessionRecord
from app.research.errors import ResearchSessionNotFoundError, ResearchStoreError
from app.research.store import mark_interrupted
from app.research.types import (
    TERMINAL_STATUSES,
    ResearchSession,
    ResearchSessionSummary,
    ResearchStatus,
)

# Aliases: inside the store classes the method name ``list`` shadows the builtin.
SessionList = list[ResearchSession]
SummaryList = list[ResearchSessionSummary]


def _naive_utc(value: datetime) -> datetime:
    """Store timestamps as naive UTC, matching the users table convention."""
    if value.tzinfo is not None:
        value = value.astimezone(UTC).replace(tzinfo=None)
    return value


def _apply(record: ResearchSessionRecord, session: ResearchSession) -> None:
    record.owner_id = session.owner_id
    record.question = session.brief.question
    record.status = session.status.value
    record.created_at = _naive_utc(session.created_at)
    record.updated_at = _naive_utc(session.updated_at)
    record.data = session.model_dump(mode="json")


def _to_domain(record: ResearchSessionRecord) -> ResearchSession:
    return ResearchSession.model_validate(record.data)


class SqlResearchStore:
    """Durable research session store backed by the ``research_sessions`` table."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        self._session_factory = session_factory

    def create(self, session: ResearchSession) -> ResearchSession:
        if not isinstance(session, ResearchSession):
            raise ResearchStoreError("Store accepts validated ResearchSession objects.")
        with self._session_factory() as db:
            if db.get(ResearchSessionRecord, session.session_id) is not None:
                raise ResearchStoreError(
                    f"Research session '{session.session_id}' already exists."
                )
            record = ResearchSessionRecord(id=session.session_id)
            _apply(record, session)
            db.add(record)
            db.commit()
        return session.model_copy(deep=True)

    def get(self, session_id: str) -> ResearchSession:
        with self._session_factory() as db:
            record = db.get(ResearchSessionRecord, session_id)
            if record is None:
                raise ResearchSessionNotFoundError(
                    f"Research session '{session_id}' was not found."
                )
            return _to_domain(record)

    def save(self, session: ResearchSession) -> ResearchSession:
        if not isinstance(session, ResearchSession):
            raise ResearchStoreError("Store accepts validated ResearchSession objects.")
        with self._session_factory() as db:
            record = db.get(ResearchSessionRecord, session.session_id)
            if record is None:
                raise ResearchSessionNotFoundError(
                    f"Research session '{session.session_id}' was not found."
                )
            _apply(record, session)
            db.commit()
        return session.model_copy(deep=True)

    def list(self, owner_id: int | None = None) -> SessionList:
        statement = select(ResearchSessionRecord).order_by(
            ResearchSessionRecord.created_at.desc()
        )
        if owner_id is not None:
            statement = statement.where(ResearchSessionRecord.owner_id == owner_id)
        with self._session_factory() as db:
            return [_to_domain(record) for record in db.scalars(statement)]

    def summaries(
        self, owner_id: int | None = None, limit: int = 100
    ) -> SummaryList:
        # Read only the indexed columns, not the (potentially large) JSON body.
        statement = (
            select(
                ResearchSessionRecord.id,
                ResearchSessionRecord.question,
                ResearchSessionRecord.status,
                ResearchSessionRecord.created_at,
                ResearchSessionRecord.updated_at,
            )
            .order_by(ResearchSessionRecord.created_at.desc())
            .limit(limit)
        )
        if owner_id is not None:
            statement = statement.where(ResearchSessionRecord.owner_id == owner_id)
        with self._session_factory() as db:
            return [
                ResearchSessionSummary(
                    session_id=row.id,
                    question=row.question,
                    status=ResearchStatus(row.status),
                    created_at=row.created_at.replace(tzinfo=UTC),
                    updated_at=row.updated_at.replace(tzinfo=UTC),
                )
                for row in db.execute(statement)
            ]

    def delete(self, session_id: str) -> None:
        with self._session_factory() as db:
            record = db.get(ResearchSessionRecord, session_id)
            if record is None:
                raise ResearchSessionNotFoundError(
                    f"Research session '{session_id}' was not found."
                )
            db.delete(record)
            db.commit()

    def fail_interrupted(self) -> int:
        """Fail sessions a previous process left running; returns the count."""
        terminal = [status.value for status in TERMINAL_STATUSES]
        statement = select(ResearchSessionRecord).where(
            ResearchSessionRecord.status.not_in(terminal)
        )
        with self._session_factory() as db:
            records = list(db.scalars(statement))
            for record in records:
                _apply(record, mark_interrupted(_to_domain(record)))
            db.commit()
            return len(records)

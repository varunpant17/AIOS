from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ResearchSessionRecord(Base):
    """Durable storage for a research session.

    The full ``ResearchSession`` domain object lives in ``data``; the other
    columns duplicate the fields needed to list and filter sessions cheaply.
    """

    __tablename__ = "research_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)

    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    question: Mapped[str] = mapped_column(Text, nullable=False)

    status: Mapped[str] = mapped_column(String(20), nullable=False, index=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)

    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    data: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
    )

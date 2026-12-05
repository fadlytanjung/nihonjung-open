"""Activity session ORM — speaking / translator / tutor sessions (doc 33).

A row here marks a day as "active" for the streak (the dashboard unions `review_logs` + `sessions`)
and records audio spent. The translator writes one per conversation that produced ≥1 turn.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PKMixin


class ActivitySession(Base, PKMixin):
    __tablename__ = "sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    mode: Mapped[str] = mapped_column(String, nullable=False)  # speaking | translator | tutor
    scenario_id: Mapped[str | None] = mapped_column(String, nullable=True)
    lesson: Mapped[int | None] = mapped_column(Integer, nullable=True)
    audio_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ended_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    transcript: Mapped[list | None] = mapped_column(JSONB, nullable=True)  # tutor: saved conversation
    recap: Mapped[dict | None] = mapped_column(JSONB, nullable=True)  # tutor: end-of-session evaluation
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

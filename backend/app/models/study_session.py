"""Study-session ORM — a frozen, server-owned daily set of cards (doc 32 / 24).

The personalized due queue is recomputed from live data, so without a freeze the set + order
shifts on every call and a reload restarts the learner at card 1. A `StudySession` pins the
chosen `card_ids` (and their order) for the day: reloads resume the same set, and a *new* set is
only minted when the current one is finished or the learner's local day rolls over.
"""
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PKMixin


class StudySession(Base, PKMixin):
    __tablename__ = "study_sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String, nullable=False, default="kanji")
    # Frozen card ids in presentation order — the session's whole identity. For kind='lesson' these
    # are the exercise ids of one chapter PART (doc 42); chapter_id + part_index scope the freeze so
    # a lesson resumes the same part and the completed row is the durable "did this lesson" history.
    card_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    chapter_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("chapters.id", ondelete="CASCADE"), nullable=True
    )
    part_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The learner's *local* calendar date at creation — a day rollover invalidates the session.
    local_day: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

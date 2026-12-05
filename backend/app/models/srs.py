"""SRS ORM — cards + review logs (schema §6)."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, SmallInteger, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, PKMixin, TimestampMixin, uuid7
from app.models.enums import ReviewMode


class Card(Base, PKMixin, TimestampMixin):
    __tablename__ = "cards"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    card_type: Mapped[str] = mapped_column(String, nullable=False)
    ref_kanji: Mapped[str | None] = mapped_column(
        String, ForeignKey("kanji.char", ondelete="CASCADE"), nullable=True
    )
    origin: Mapped[str | None] = mapped_column(String, nullable=True)
    fsrs_state: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    due: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # NULL = never reviewed (a "new"/unseen card). Drives coverage-first ordering: unseen cards
    # lead, then due reviews longest-unseen first (doc 36).
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    suspended: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class ReviewLog(Base, PKMixin):
    __tablename__ = "review_logs"

    card_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    mode: Mapped[str] = mapped_column(String, nullable=False, default=ReviewMode.recognition)
    spoken_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    spoken_correct: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    client_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    state_before: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    state_after: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    @staticmethod
    def new_id() -> uuid.UUID:
        return uuid7()

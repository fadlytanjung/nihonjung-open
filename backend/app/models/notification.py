"""Notification ORM — persisted user notifications + sync events (doc 35).

One row per emitted notification. User-facing types (e.g. `streak.earned`) render a popup/toast;
`sync` priority types (e.g. `user.preferences_changed`) carry no UI of their own — they tell a
connected device to re-read the server truth (the language switch case). Persisted so a device
that was offline when the event fired catches up via `GET /notifications` on next connect.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid7


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(String, nullable=False)  # streak.earned | user.preferences_changed …
    # Idempotency anchor (e.g. "streak.earned:{uid}:{local_date}"). NULL for sync events that may
    # legitimately repeat (Postgres treats NULLs as distinct in a unique index).
    dedupe_key: Mapped[str | None] = mapped_column(String, nullable=True)
    title_key: Mapped[str | None] = mapped_column(String, nullable=True)  # i18n key, not text
    body_key: Mapped[str | None] = mapped_column(String, nullable=True)
    data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    priority: Mapped[str] = mapped_column(String, nullable=False, server_default="info")  # celebrate|info|nudge|sync
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

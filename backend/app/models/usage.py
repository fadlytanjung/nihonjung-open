"""Transactional usage ledger — one row per metered provider call (doc 29).

`usage_daily` (in `user.py`) is the fast per-day rollup used for quota checks; `usage_events`
is the append-only detail behind it: every LLM invoke and every TTS/STT call writes a row
with model, token in/out/total (or audio chars), est cost, and correlation metadata — so cost
can be audited per request without LangSmith / the Cloud Console.
"""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, uuid7


class UsageEvent(Base):
    __tablename__ = "usage_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid7)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String, nullable=False)  # gemini | google (speech)
    kind: Mapped[str] = mapped_column(String, nullable=False)      # llm | embedding | tts
    operation: Mapped[str] = mapped_column(String, nullable=False)  # kanji_explain | tts_speak …
    model: Mapped[str | None] = mapped_column(String, nullable=True)

    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    audio_chars: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    audio_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    est_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), nullable=False, default=0, server_default="0"
    )
    cache_hit: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    meta: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

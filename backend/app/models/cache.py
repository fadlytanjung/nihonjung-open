"""Per-user, TTL'd cache of LLM results (doc 31 kanji explain; reusable for other ops).

A row is the stored output of one expensive LLM invoke for one user; a hit before `expires_at`
replays `payload` and skips both the model call and the token quota. Keyed (user_id, cache_key).
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LlmCache(Base):
    __tablename__ = "llm_cache"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    cache_key: Mapped[str] = mapped_column(Text, primary_key=True)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

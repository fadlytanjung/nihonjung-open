"""TTL'd per-user LLM result cache (doc 31 kanji explain).

A hit before `expires_at` replays the stored payload so the LLM invoke + token quota are both
skipped. Keyed (user_id, cache_key); `put` upserts so a re-run (e.g. a bumped prompt version key)
naturally replaces the entry and refreshes its expiry.
"""
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import LlmCache


class LlmCacheRepo:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def get(self, user_id: uuid.UUID, key: str) -> dict | None:
        row = await self.s.get(LlmCache, {"user_id": user_id, "cache_key": key})
        if row is None or row.expires_at < datetime.now(UTC):
            return None  # miss or expired → treat as cold (a fresh put will overwrite it)
        return row.payload

    async def put(
        self, user_id: uuid.UUID, key: str, payload: dict, ttl_seconds: int
    ) -> None:
        ins = pg_insert(LlmCache).values(
            user_id=user_id,
            cache_key=key,
            payload=payload,
            expires_at=datetime.now(UTC) + timedelta(seconds=ttl_seconds),
        )
        await self.s.execute(
            ins.on_conflict_do_update(
                index_elements=["user_id", "cache_key"],
                set_={"payload": ins.excluded.payload, "expires_at": ins.excluded.expires_at},
            )
        )

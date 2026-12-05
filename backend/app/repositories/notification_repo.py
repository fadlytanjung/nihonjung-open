"""Notification persistence (doc 35 §4.1).

Append-only writes with an idempotent `dedupe_key` upsert; newest-first reads for catch-up. The
realtime delivery (WebSocket fan-out) lives in `app/realtime/bus.py` — this repo only owns the
durable row that survives reloads / offline.
"""
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import uuid7
from app.models import Notification


class NotificationRepo:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        type: str,
        data: dict | None = None,
        dedupe_key: str | None = None,
        title_key: str | None = None,
        body_key: str | None = None,
        priority: str = "info",
    ) -> Notification | None:
        """Insert a notification. With a `dedupe_key`, a same-key row is a no-op (returns None) so
        at-least-once event delivery can't double-notify. Without one, always inserts."""
        nid = uuid7()
        values = dict(
            id=nid, user_id=user_id, type=type, data=data, dedupe_key=dedupe_key,
            title_key=title_key, body_key=body_key, priority=priority,
        )
        if dedupe_key is None:
            self.s.add(Notification(**values))
            await self.s.flush()
            return await self.s.get(Notification, nid)
        stmt = (
            pg_insert(Notification)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["dedupe_key"])
            .returning(Notification.id)
        )
        inserted_id = (await self.s.execute(stmt)).scalar_one_or_none()
        if inserted_id is None:
            return None  # dedupe hit — already notified
        return await self.s.get(Notification, inserted_id)

    async def dedupe_exists(self, dedupe_key: str) -> bool:
        """True if a notification with this dedupe key already exists — lets a producer skip the
        expensive 'is it earned?' recompute once today's notification was already sent."""
        found = await self.s.scalar(
            select(Notification.id).where(Notification.dedupe_key == dedupe_key).limit(1)
        )
        return found is not None

    async def list_for_user(
        self, user_id: uuid.UUID, *, unread_only: bool, limit: int
    ) -> list[Notification]:
        q = select(Notification).where(Notification.user_id == user_id)
        if unread_only:
            q = q.where(Notification.read_at.is_(None))
        q = q.order_by(Notification.created_at.desc()).limit(limit)
        return list((await self.s.execute(q)).scalars().all())

    async def mark_read(self, user_id: uuid.UUID, notification_id: uuid.UUID) -> None:
        await self.s.execute(
            update(Notification)
            .where(Notification.id == notification_id, Notification.user_id == user_id)
            .values(read_at=func.now())
        )

    async def mark_all_read(self, user_id: uuid.UUID) -> None:
        await self.s.execute(
            update(Notification)
            .where(Notification.user_id == user_id, Notification.read_at.is_(None))
            .values(read_at=func.now())
        )

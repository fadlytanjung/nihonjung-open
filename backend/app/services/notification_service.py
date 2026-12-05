"""Notification orchestration (doc 35).

`emit` is the one entry point producers call: it persists the durable row (idempotent on
`dedupe_key`) and pushes the realtime frame onto the bus for every connected device. The wire
shape of the realtime frame == the persisted notification == what `GET /notifications` returns, so
the client renders one type the same way whether it arrived live or via catch-up.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from app.models import Notification
from app.realtime.bus import NotificationBus, get_bus
from app.repositories.notification_repo import NotificationRepo


def to_wire(n: Notification) -> dict:
    """snake_case, JSON-serializable frame (doc 10) — used for both WS frames and REST."""
    return {
        "type": n.type,  # kept top-level so the client can switch on it without nesting
        "user_id": str(n.user_id),  # top-level routing key for the bus fan-out (doc 35)
        "notification": {
            "notification_id": str(n.id),
            "user_id": str(n.user_id),
            "type": n.type,
            "dedupe_key": n.dedupe_key,
            "title_key": n.title_key,
            "body_key": n.body_key,
            "data": n.data,
            "priority": n.priority,
            "created_at": n.created_at.isoformat() if isinstance(n.created_at, datetime) else None,
            "read_at": n.read_at.isoformat() if isinstance(n.read_at, datetime) else None,
        },
    }


class NotificationService:
    def __init__(self, session, bus: NotificationBus | None = None):
        self.repo = NotificationRepo(session)
        self.session = session
        self.bus = bus or get_bus()

    async def emit(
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
        """Persist + push. Returns the row (None if a dedupe hit meant no new notification — in
        which case nothing is pushed either, so duplicate events stay silent)."""
        row = await self.repo.create(
            user_id=user_id, type=type, data=data, dedupe_key=dedupe_key,
            title_key=title_key, body_key=body_key, priority=priority,
        )
        if row is None:
            return None
        await self.session.commit()  # commit before pushing so a catch-up GET can't miss it
        await self.bus.publish(to_wire(row))
        return row

    async def list(self, user_id: uuid.UUID, *, unread_only: bool, limit: int) -> list[dict]:
        rows = await self.repo.list_for_user(user_id, unread_only=unread_only, limit=limit)
        return [to_wire(r)["notification"] for r in rows]

    async def mark_read(self, user_id: uuid.UUID, notification_id: uuid.UUID) -> None:
        await self.repo.mark_read(user_id, notification_id)
        await self.session.commit()

    async def mark_all_read(self, user_id: uuid.UUID) -> None:
        await self.repo.mark_all_read(user_id)
        await self.session.commit()

"""Admin console realtime events via the notification bus (doc 35).

Reuses `NotificationService` + `WS /notifications/stream` — no separate admin socket. The admin
user's connected tabs invalidate React Query caches when a material source changes status.
"""
from __future__ import annotations

import logging

from app.db.session import session_scope
from app.models import Source
from app.services.notification_service import NotificationService

log = logging.getLogger(__name__)

ADMIN_SOURCE_STATUS = "admin.source.status_changed"


async def emit_source_status(src: Source) -> None:
    """Push ingest status to every WS connected as `src.owner_id` (best-effort)."""
    if not src.owner_id:
        return
    try:
        async with session_scope() as session:
            await NotificationService(session).emit(
                user_id=src.owner_id,
                type=ADMIN_SOURCE_STATUS,
                data={
                    "source_id": str(src.id),
                    "status": src.status,
                    "chunk_count": src.chunk_count or 0,
                    "lesson": src.lesson,
                    "page_start": src.page_start,
                    "page_end": src.page_end,
                    "error": (src.error or "")[:200] or None,
                },
                priority="sync",
            )
    except Exception:  # noqa: BLE001 — never fail ingest/reingest
        log.warning("admin source status notify failed for %s", src.id, exc_info=True)

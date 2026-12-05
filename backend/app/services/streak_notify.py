"""Emit the daily 🔥 `streak.earned` notification the moment it's freshly earned (doc 35 §4).

This is the inline notification "worker" for Phase 1: a producer (kanji review, translator turn)
calls `notify_streak_if_earned` after committing its activity; we recompute the authoritative
streak (same logic the dashboard renders) and, if today just became a streak day, emit a
**once-per-day** `streak.earned` (deduped on `streak.earned:{uid}:{local_date}`). Delivery rides
the realtime bus → the WebSocket → the popup, with REST catch-up for offline devices.

Recompute-from-source (not from the triggering event) keeps it idempotent: duplicate/again events
just hit the dedupe and do nothing.
"""
from __future__ import annotations

import logging
import uuid

from app.core.config import Settings
from app.repositories.dashboard_repo import DashboardRepo
from app.repositories.notification_repo import NotificationRepo
from app.repositories.user_repo import UserRepo
from app.services.dashboard_service import DashboardService
from app.services.notification_service import NotificationService
from app.utils.time import local_today, resolve_tz

log = logging.getLogger(__name__)


async def notify_streak_if_earned(session, settings: Settings, user_id: uuid.UUID, *, source: str) -> None:
    """Best-effort: never raise into the caller's request/teardown (a missed popup is recoverable;
    a broken review/translator turn is not)."""
    try:
        users = UserRepo(session)
        user = await users.get_by_id(user_id)
        if user is None:
            return
        tz = resolve_tz(user.timezone, settings.default_timezone)
        local_date = local_today(tz).isoformat()
        dedupe = f"streak.earned:{user_id}:{local_date}"

        repo = NotificationRepo(session)
        if await repo.dedupe_exists(dedupe):
            return  # already celebrated today → skip the streak recompute entirely

        dash = await DashboardService(DashboardRepo(session), users, settings).dashboard(user_id)
        if dash.streak_state != "active" or dash.streak < 1:
            return  # threshold not met yet (e.g. partial kanji round, <2 translator turns)

        await NotificationService(session).emit(
            user_id=user_id,
            type="streak.earned",
            data={"streak": dash.streak, "streak_state": dash.streak_state, "source": source},
            dedupe_key=dedupe,
            title_key="streak.celebrate.title",
            body_key="streak.celebrate.subtitle",
            priority="celebrate",
        )
    except Exception:  # noqa: BLE001 — notification is best-effort
        log.warning("streak notify failed for user %s", user_id, exc_info=True)

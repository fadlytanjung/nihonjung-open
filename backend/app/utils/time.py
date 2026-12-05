"""Local-day helpers for per-user timezone boundaries.

Cloud Run runs in UTC, so `date.today()` rolls a UTC+8 user's day over 8h late — the daily quota
never resets at their local midnight. Every daily-rollup read/write and the streak computation
key on a *user-local* calendar date instead, resolved from `users.timezone` (falling back to
`settings.default_timezone`).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_DEFAULT = "Asia/Singapore"


def resolve_tz(tz_name: str | None, default: str = _DEFAULT) -> ZoneInfo:
    """First valid IANA zone among (user tz, project default, UTC). Never raises."""
    for name in (tz_name, default, "UTC"):
        if not name:
            continue
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            continue
    return ZoneInfo("UTC")


def local_today(tz: ZoneInfo) -> date:
    """The calendar date *now* in `tz` — the key for today's usage rollup / streak day."""
    return datetime.now(tz).date()


def local_day_bounds(today: date, tz_name: str | None, *, default: str = _DEFAULT) -> tuple[datetime, datetime]:
    """Inclusive start, exclusive end for `today` in the user's IANA zone (timezone-aware)."""
    tz = resolve_tz(tz_name, default)
    start = datetime.combine(today, datetime.min.time(), tzinfo=tz)
    end = start + timedelta(days=1)
    return start, end

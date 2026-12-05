"""Reset usage counters and realign quota limits to the current config defaults.

Why: `usage_daily` was the only record (one rollup row/day) and limits drifted from the seeds.
This (1) clears the daily rollup + the new transactional `usage_events` ledger, and (2) sets
every quota row to the current `settings.default_*` (e.g. 50k tokens/day, 300s audio/day) — new
config defaults only apply to *new* users, so existing testers need this realign.

Idempotent. Run:  uv run python -m scripts.reset_usage  [--email you@example.com]
"""
import argparse
import asyncio

from sqlalchemy import delete, select, update

from app.core.config import get_settings
from app.db.session import dispose_engine, init_engine, session_scope
from app.models import Quota, UsageDaily, UsageEvent, User


async def _run(email: str | None) -> None:
    settings = get_settings()
    init_engine()
    try:
        async with session_scope() as s:
            uid = None
            if email:
                uid = await s.scalar(select(User.id).where(User.email == email))
                if uid is None:
                    print(f"no user with email {email!r}")
                    return

            def scope(stmt, col):
                return stmt.where(col == uid) if uid else stmt

            del_daily = await s.execute(scope(delete(UsageDaily), UsageDaily.user_id))
            del_events = await s.execute(scope(delete(UsageEvent), UsageEvent.user_id))
            await s.execute(
                scope(
                    update(Quota).values(
                        daily_token_limit=settings.default_daily_token_limit,
                        daily_audio_limit_seconds=settings.default_daily_audio_limit_seconds,
                        monthly_audio_limit_seconds=settings.default_monthly_audio_limit_seconds,
                    ),
                    Quota.user_id,
                )
            )
            await s.commit()
            who = email or "ALL users"
            print(
                f"reset {who}: cleared {del_daily.rowcount} usage_daily + "
                f"{del_events.rowcount} usage_events rows; "
                f"quota → {settings.default_daily_token_limit} tokens/day, "
                f"{settings.default_daily_audio_limit_seconds}s audio/day"
            )
    finally:
        await dispose_engine()


def main() -> None:
    ap = argparse.ArgumentParser(description="Reset usage + realign quotas to config defaults")
    ap.add_argument("--email", default=None, help="limit to one user (default: all users)")
    args = ap.parse_args()
    asyncio.run(_run(args.email))


if __name__ == "__main__":
    main()

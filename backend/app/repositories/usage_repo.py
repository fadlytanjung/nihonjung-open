"""Postgres data access for daily usage counters (quota metering)."""
import uuid
from datetime import date
from decimal import Decimal
from typing import Any, TypedDict

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import uuid7
from app.models import UsageDaily, UsageEvent, User
from app.utils.time import local_day_bounds


class AdminUsageRow(TypedDict):
    user_id: uuid.UUID
    display_name: str | None
    email: str
    audio_seconds: int
    tokens_in: int
    tokens_out: int
    est_cost_usd: float


class AdminUsageTotals(TypedDict):
    audio_seconds: int
    tokens_in: int
    tokens_out: int
    est_cost_usd: float


class UsageRepo:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def add_event(self, event: UsageEvent) -> UsageEvent:
        """Append one transactional usage row (per LLM/TTS call)."""
        if event.id is None:
            event.id = uuid7()
        self.s.add(event)
        await self.s.flush()
        return event

    async def get_today(self, user_id: uuid.UUID, today: date) -> UsageDaily | None:
        """`today` is the user-LOCAL calendar date (not server UTC) — the daily reset boundary."""
        return await self.s.get(UsageDaily, {"user_id": user_id, "day": today})

    async def month_audio_seconds(self, user_id: uuid.UUID, today: date) -> int:
        first = today.replace(day=1)
        total = await self.s.scalar(
            select(func.coalesce(func.sum(UsageDaily.audio_seconds_used), 0)).where(
                UsageDaily.user_id == user_id, UsageDaily.day >= first
            )
        )
        return int(total or 0)

    async def increment(
        self,
        user_id: uuid.UUID,
        today: date,
        *,
        audio_seconds: int = 0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        est_cost: Decimal | float = 0,
    ) -> UsageDaily:
        """Atomic upsert: creates the user-local day's row on first use, increments safely."""
        ins = pg_insert(UsageDaily).values(
            user_id=user_id,
            day=today,
            audio_seconds_used=audio_seconds,
            input_tokens_used=input_tokens,
            output_tokens_used=output_tokens,
            est_cost_usd=est_cost,
        )
        upsert = ins.on_conflict_do_update(
            index_elements=["user_id", "day"],
            set_={
                "audio_seconds_used": UsageDaily.audio_seconds_used
                + ins.excluded.audio_seconds_used,
                "input_tokens_used": UsageDaily.input_tokens_used + ins.excluded.input_tokens_used,
                "output_tokens_used": UsageDaily.output_tokens_used
                + ins.excluded.output_tokens_used,
                "est_cost_usd": UsageDaily.est_cost_usd + ins.excluded.est_cost_usd,
                "updated_at": func.now(),
            },
        ).returning(UsageDaily)
        row = await self.s.scalar(upsert)
        assert row is not None
        return row

    async def daily_breakdown(
        self, user_id: uuid.UUID, today: date, tz_name: str | None
    ) -> list[dict[str, Any]]:
        """Per-operation totals for the user's local calendar day (from usage_events)."""
        start, end = local_day_bounds(today, tz_name)
        rows = (
            await self.s.execute(
                select(
                    UsageEvent.operation,
                    func.coalesce(func.sum(UsageEvent.total_tokens), 0).label("tokens"),
                    func.coalesce(func.sum(UsageEvent.audio_seconds), 0).label("audio_seconds"),
                )
                .where(
                    UsageEvent.user_id == user_id,
                    UsageEvent.created_at >= start,
                    UsageEvent.created_at < end,
                )
                .group_by(UsageEvent.operation)
                .order_by(func.coalesce(func.sum(UsageEvent.total_tokens), 0).desc())
            )
        ).all()
        return [
            {
                "operation": r.operation,
                "tokens": int(r.tokens),
                "audio_seconds": int(r.audio_seconds),
            }
            for r in rows
        ]

    async def admin_usage_page(
        self,
        *,
        start: date,
        end: date,
        user_id: uuid.UUID | None = None,
        q: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[AdminUsageRow], int, AdminUsageTotals]:
        """Per-user rollup over usage_daily for the admin cost panel (doc 15 §2)."""
        filters = [
            UsageDaily.day >= start,
            UsageDaily.day <= end,
        ]
        if user_id is not None:
            filters.append(User.id == user_id)
        if q:
            like = f"%{q.strip()}%"
            filters.append(
                (User.email.ilike(like))
                | (User.display_name.ilike(like))
            )

        grouped = (
            select(
                User.id.label("user_id"),
                User.display_name,
                User.email,
                func.coalesce(func.sum(UsageDaily.audio_seconds_used), 0).label("audio_seconds"),
                func.coalesce(func.sum(UsageDaily.input_tokens_used), 0).label("tokens_in"),
                func.coalesce(func.sum(UsageDaily.output_tokens_used), 0).label("tokens_out"),
                func.round(func.coalesce(func.sum(UsageDaily.est_cost_usd), 0), 4).label(
                    "est_cost_usd"
                ),
            )
            .select_from(UsageDaily)
            .join(User, User.id == UsageDaily.user_id)
            .where(*filters)
            .group_by(User.id, User.display_name, User.email)
        )
        subq = grouped.subquery()

        total = int(await self.s.scalar(select(func.count()).select_from(subq)) or 0)

        rows = (
            await self.s.execute(
                select(subq)
                .order_by(subq.c.est_cost_usd.desc(), subq.c.email.asc())
                .limit(limit)
                .offset(offset)
            )
        ).all()

        trow = (
            await self.s.execute(
                select(
                    func.coalesce(func.sum(subq.c.audio_seconds), 0),
                    func.coalesce(func.sum(subq.c.tokens_in), 0),
                    func.coalesce(func.sum(subq.c.tokens_out), 0),
                    func.round(func.coalesce(func.sum(subq.c.est_cost_usd), 0), 4),
                ).select_from(subq)
            )
        ).one()

        totals: AdminUsageTotals = {
            "audio_seconds": int(trow[0]),
            "tokens_in": int(trow[1]),
            "tokens_out": int(trow[2]),
            "est_cost_usd": float(trow[3] or 0),
        }

        items: list[AdminUsageRow] = [
            {
                "user_id": r.user_id,
                "display_name": r.display_name,
                "email": r.email,
                "audio_seconds": int(r.audio_seconds),
                "tokens_in": int(r.tokens_in),
                "tokens_out": int(r.tokens_out),
                "est_cost_usd": float(r.est_cost_usd or 0),
            }
            for r in rows
        ]
        return items, total, totals

"""Admin orchestration: usage aggregates, quota patches (doc 15 §2)."""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError
from app.repositories.exam_access_repo import MIGRATION as EXAM_MIGRATION
from app.repositories.exam_access_repo import ExamAccessRepo
from app.repositories.usage_repo import UsageRepo
from app.repositories.tutor_access_repo import TutorAccessRepo
from app.schemas.admin import (
    AdminUsageOut,
    ExamAccessOut,
    ExamAccessPatch,
    ExamAccessRow,
    TutorAccessOut,
    TutorAccessPatch,
    TutorAccessRow,
    UsageRowOut,
    UsageTotalsOut,
)
from app.services.tutor_access import validate_patch


class AdminService:
    def __init__(self, session: AsyncSession, settings: Settings):
        self.s = session
        self.settings = settings
        self.usage = UsageRepo(session)

    async def usage_report(
        self,
        *,
        from_: date | None,
        to: date | None,
        user_id: uuid.UUID | None,
        q: str | None,
        limit: int,
        offset: int,
    ) -> AdminUsageOut:
        today = date.today()
        start = from_ or today.replace(day=1)
        end = to or today
        if start > end:
            raise AppError("invalid_request", 422, "`from` must be on or before `to`")

        items, total, totals = await self.usage.admin_usage_page(
            start=start,
            end=end,
            user_id=user_id,
            q=q,
            limit=limit,
            offset=offset,
        )
        return AdminUsageOut(
            ceiling_usd=self.settings.monthly_cost_ceiling_usd,
            from_date=start,
            to_date=end,
            items=[UsageRowOut(**row) for row in items],
            total=total,
            totals=UsageTotalsOut(**totals),
        )

    # ── tutor access (spec 004c) ─────────────────────────────────────────────────────────────
    async def tutor_access(self, *, q: str | None, limit: int, offset: int) -> TutorAccessOut:
        repo = TutorAccessRepo(self.s)
        rows = await repo.list(q=q, limit=limit, offset=offset)
        return TutorAccessOut(
            live_enabled=self.settings.tutor_live_enabled,
            migrated=await repo.migrated(),
            default_session_secs=self.settings.tutor_session_secs,
            items=[TutorAccessRow(**r) for r in rows],
        )

    async def set_tutor_access(self, user_id: uuid.UUID, patch: TutorAccessPatch) -> TutorAccessRow:
        problems = validate_patch(patch.tutor_engine, patch.tutor_session_secs)
        if problems:
            raise AppError("validation_error", 400, "; ".join(problems))
        repo = TutorAccessRepo(self.s)
        if not await repo.migrated():
            raise AppError(
                "conflict", 409,
                "The database has not been migrated yet (0061_quotas_tutor_engine). Run `make migrate` first.",
            )
        found = await repo.set(
            user_id, engine=patch.tutor_engine, secs=patch.tutor_session_secs,
            clear_secs=patch.clear_session_secs,
        )
        if not found:
            raise AppError("not_found", 404, "User has no quota row")
        engine, secs = await repo.get(user_id)
        row = next((r for r in await repo.list(q=None, limit=1000, offset=0) if r["user_id"] == user_id), None)
        return TutorAccessRow(
            user_id=user_id, email=row["email"] if row else "", display_name=row["display_name"] if row else None,
            tutor_engine=engine, tutor_session_secs=secs,
        )

    # ── exam access (spec 005) ───────────────────────────────────────────────────────────────
    async def exam_access(self, *, q: str | None, limit: int, offset: int) -> ExamAccessOut:
        repo = ExamAccessRepo(self.s)
        rows = await repo.list(q=q, limit=limit, offset=offset)
        return ExamAccessOut(migrated=await repo.migrated(), items=[ExamAccessRow(**r) for r in rows])

    async def set_exam_access(self, user_id: uuid.UUID, patch: ExamAccessPatch) -> ExamAccessRow:
        repo = ExamAccessRepo(self.s)
        if not await repo.migrated():
            raise AppError(
                "conflict", 409,
                f"The database has not been migrated yet ({EXAM_MIGRATION}). Run `make migrate` first.",
            )
        if not await repo.set(user_id, patch.exam_access):
            raise AppError("not_found", 404, "User has no quota row")
        row = next((r for r in await repo.list(q=None, limit=1000, offset=0) if r["user_id"] == user_id), None)
        return ExamAccessRow(**row) if row else ExamAccessRow(
            user_id=user_id, email="", exam_access=patch.exam_access
        )

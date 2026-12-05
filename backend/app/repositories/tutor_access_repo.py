"""Per-user tutor settings on `quotas` (spec 004c).

The two columns are deferred on the model and read here with explicit queries. If the database
has not run migration 0061 yet, every read answers "classic, default length" instead of failing
— so the code can be deployed before the migration, and a missing column can never take the
tutor (or `/me`) down.
"""
import logging
import uuid

from sqlalchemy import or_, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Quota, User

log = logging.getLogger(__name__)


class TutorAccessRepo:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def get(self, user_id: uuid.UUID) -> tuple[str, int | None]:
        """(tutor_engine, tutor_session_secs) for a user; ('classic', None) when unknown."""
        try:
            async with self.s.begin_nested():  # a failed read must not poison the caller's transaction
                row = (
                    await self.s.execute(
                        select(Quota.tutor_engine, Quota.tutor_session_secs).where(Quota.user_id == user_id)
                    )
                ).first()
        except DBAPIError:
            log.warning("quotas.tutor_engine unreadable — is migration 0061 applied? treating as classic")
            return "classic", None
        return (row[0] or "classic", row[1]) if row else ("classic", None)

    async def migrated(self) -> bool:
        """Whether migration 0061 has run (the two columns exist)."""
        try:
            async with self.s.begin_nested():
                await self.s.execute(select(Quota.tutor_engine).limit(1))
        except DBAPIError:
            return False
        return True

    async def list(self, *, q: str | None, limit: int, offset: int) -> list[dict]:
        """Users with their tutor settings. On a database without the columns, every user is
        listed as classic — the admin page must still open and say what is missing."""
        has_columns = await self.migrated()
        cols = (Quota.tutor_engine, Quota.tutor_session_secs) if has_columns else ()
        stmt = select(User.id, User.email, User.display_name, *cols).order_by(User.email).limit(limit).offset(offset)
        if has_columns:
            stmt = stmt.join(Quota, Quota.user_id == User.id, isouter=True)
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.where(or_(User.email.ilike(like), User.display_name.ilike(like)))
        rows = (await self.s.execute(stmt)).all()
        return [
            {"user_id": r[0], "email": r[1], "display_name": r[2],
             "tutor_engine": (r[3] if has_columns else None) or "classic",
             "tutor_session_secs": r[4] if has_columns else None}
            for r in rows
        ]

    async def set(self, user_id: uuid.UUID, *, engine: str | None, secs: int | None, clear_secs: bool) -> bool:
        """Apply an admin's change. Returns False when the user has no quota row."""
        values: dict = {}
        if engine is not None:
            values["tutor_engine"] = engine
        if secs is not None or clear_secs:
            values["tutor_session_secs"] = secs
        if not values:
            return (await self.s.scalar(select(Quota.user_id).where(Quota.user_id == user_id))) is not None
        res = await self.s.execute(update(Quota).where(Quota.user_id == user_id).values(**values))
        return bool(getattr(res, "rowcount", 0))

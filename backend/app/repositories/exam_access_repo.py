"""Per-user exam-practice switch on `quotas` (spec 005).

The column is deferred on the model and read here with explicit queries. If the database has not
run the migration yet, every read answers "no access" instead of failing, so the code can be
deployed before the migration and a missing column can never take `/me` down (same pattern as
`TutorAccessRepo`, spec 004c).
"""
import logging
import uuid

from sqlalchemy import or_, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Quota, User

log = logging.getLogger(__name__)

MIGRATION = "0062_quotas_exam_access"


class ExamAccessRepo:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def get(self, user_id: uuid.UUID) -> bool:
        """The user's flag; False when there is no row or no column."""
        try:
            async with self.s.begin_nested():  # a failed read must not poison the caller's transaction
                row = (await self.s.execute(select(Quota.exam_access).where(Quota.user_id == user_id))).first()
        except DBAPIError:
            log.warning("quotas.exam_access unreadable — is migration %s applied? treating as off", MIGRATION)
            return False
        return bool(row[0]) if row else False

    async def migrated(self) -> bool:
        """Whether the exam_access column exists."""
        try:
            async with self.s.begin_nested():
                await self.s.execute(select(Quota.exam_access).limit(1))
        except DBAPIError:
            return False
        return True

    async def list(self, *, q: str | None, limit: int, offset: int) -> list[dict]:
        """Users with their flag. Without the column every user is listed as off, so the admin
        page still opens and can say what is missing."""
        has_column = await self.migrated()
        cols = (Quota.exam_access,) if has_column else ()
        stmt = select(User.id, User.email, User.display_name, User.role, *cols).order_by(User.email)
        stmt = stmt.limit(limit).offset(offset)
        if has_column:
            stmt = stmt.join(Quota, Quota.user_id == User.id, isouter=True)
        if q:
            like = f"%{q.strip()}%"
            stmt = stmt.where(or_(User.email.ilike(like), User.display_name.ilike(like)))
        rows = (await self.s.execute(stmt)).all()
        return [
            {"user_id": r[0], "email": r[1], "display_name": r[2], "role": r[3],
             "exam_access": bool(r[4]) if has_column else False}
            for r in rows
        ]

    async def set(self, user_id: uuid.UUID, enabled: bool) -> bool:
        """Apply an admin's change. Returns False when the user has no quota row."""
        res = await self.s.execute(update(Quota).where(Quota.user_id == user_id).values(exam_access=enabled))
        return bool(getattr(res, "rowcount", 0))

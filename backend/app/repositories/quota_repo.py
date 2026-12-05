"""Postgres data access for per-user quotas."""
import uuid

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Quota


class QuotaRepo:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def get(self, user_id: uuid.UUID) -> Quota | None:
        return await self.s.get(Quota, user_id)

    async def add(self, quota: Quota) -> Quota:
        self.s.add(quota)
        await self.s.flush()
        return quota

    async def update(self, user_id: uuid.UUID, **fields) -> None:
        if not fields:
            return
        await self.s.execute(update(Quota).where(Quota.user_id == user_id).values(**fields))

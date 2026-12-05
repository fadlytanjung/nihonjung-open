"""Postgres data access for users + the allowlist gate."""
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AllowedEmail, User


class UserRepo:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return await self.s.get(User, user_id)

    async def get_by_email(self, email: str) -> User | None:
        return await self.s.scalar(select(User).where(User.email == email.lower()))

    async def get_by_google_sub(self, sub: str) -> User | None:
        return await self.s.scalar(select(User).where(User.google_sub == sub))

    async def add(self, user: User) -> User:
        self.s.add(user)
        await self.s.flush()
        return user

    async def touch_last_login(self, user_id: uuid.UUID) -> None:
        await self.s.execute(
            update(User).where(User.id == user_id).values(last_login_at=datetime.now(UTC))
        )

    async def update_profile(self, user_id: uuid.UUID, **fields: object) -> None:
        """Apply only the provided (non-None) profile columns (display_name/ui_lang/timezone)."""
        values = {k: v for k, v in fields.items() if v is not None}
        if values:
            await self.s.execute(update(User).where(User.id == user_id).values(**values))

    async def merge_onboarding(self, user_id: uuid.UUID, patch: dict[str, object]) -> None:
        """Shallow-merge `patch` into the user's `onboarding` JSON (read-modify-write; per-user
        writes are single-author so no contention). New keys overwrite; existing keys are kept."""
        if not patch:
            return
        user = await self.get_by_id(user_id)
        if user is None:
            return
        merged = {**(user.onboarding or {}), **patch}
        await self.s.execute(
            update(User).where(User.id == user_id).values(onboarding=merged)
        )

    async def merge_preferences(self, user_id: uuid.UUID, patch: dict[str, object]) -> None:
        """Shallow-merge `patch` into the user's `preferences` JSON."""
        if not patch:
            return
        user = await self.get_by_id(user_id)
        if user is None:
            return
        merged = {**(user.preferences or {}), **patch}
        await self.s.execute(
            update(User).where(User.id == user_id).values(preferences=merged)
        )

    async def allowed_email_get(self, email: str) -> AllowedEmail | None:
        return await self.s.get(AllowedEmail, email.lower())

    async def allowed_email_add(self, email: str, role: str) -> AllowedEmail:
        row = AllowedEmail(email=email.lower(), role=role)
        self.s.add(row)
        await self.s.flush()
        return row

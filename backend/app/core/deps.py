"""FastAPI dependency seams (tests override these with fakes)."""
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_session
from app.schemas.auth import CurrentUser

SettingsDep = Annotated[Settings, Depends(get_settings)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def current_user(request: Request) -> CurrentUser:
    """The authenticated principal; 401 if AuthMiddleware found no valid bearer."""
    user = getattr(request.state, "user", None)
    if user is None:
        raise AppError("unauthenticated", 401, "Authentication required")
    return user


CurrentUserDep = Annotated[CurrentUser, Depends(current_user)]


def require_role(*roles: str) -> Callable:
    async def _guard(user: CurrentUserDep) -> CurrentUser:
        if user.role not in roles:
            raise AppError("forbidden_role", 403, "Insufficient role")
        return user

    return _guard

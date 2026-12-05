"""The exam-practice gate (spec 005, AC-005-1/2): every `/exam/*` route depends on it."""
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.repositories.exam_access_repo import ExamAccessRepo
from app.schemas.auth import CurrentUser
from app.services.exam_access import has_exam_access


async def ensure_exam_access(session: AsyncSession, user: CurrentUser) -> None:
    """Raise 403 `exam_not_enabled` unless the user is an admin or has been enabled."""
    flag = None if user.role == "admin" else await ExamAccessRepo(session).get(user.id)
    if not has_exam_access(role=user.role, flag=flag):
        raise AppError("exam_not_enabled", 403, "Exam practice is not enabled for this account")

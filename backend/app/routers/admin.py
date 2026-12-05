"""Admin: usage aggregates + quota (doc 15 §2)."""
import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query

from app.core.config import get_settings
from app.core.deps import SessionDep, require_role
from app.schemas.admin import (
    AdminUsageOut,
    ExamAccessOut,
    ExamAccessPatch,
    ExamAccessRow,
    TutorAccessOut,
    TutorAccessPatch,
    TutorAccessRow,
)
from app.services.admin_service import AdminService

router = APIRouter(tags=["admin"], dependencies=[Depends(require_role("admin"))])


@router.get("/admin/usage", response_model=AdminUsageOut)
async def admin_usage(
    session: SessionDep,
    from_: date | None = Query(None, alias="from"),
    to: date | None = None,
    user_id: uuid.UUID | None = None,
    q: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> AdminUsageOut:
    """Per-user usage + spend for a date range (defaults: month-to-date, all users)."""
    return await AdminService(session, get_settings()).usage_report(
        from_=from_,
        to=to,
        user_id=user_id,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get("/admin/tutor-access", response_model=TutorAccessOut)
async def tutor_access(
    session: SessionDep,
    q: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> TutorAccessOut:
    """Every user's tutor engine and session length (spec 004c)."""
    return await AdminService(session, get_settings()).tutor_access(q=q, limit=limit, offset=offset)


@router.patch("/admin/users/{user_id}/tutor-access", response_model=TutorAccessRow)
async def set_tutor_access(user_id: uuid.UUID, body: TutorAccessPatch, session: SessionDep) -> TutorAccessRow:
    """Activate or deactivate the live tutor for one user, and/or set their session length."""
    out = await AdminService(session, get_settings()).set_tutor_access(user_id, body)
    await session.commit()
    return out


@router.get("/admin/exam-access", response_model=ExamAccessOut)
async def exam_access(
    session: SessionDep,
    q: str | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> ExamAccessOut:
    """Every user's exam-practice switch (spec 005)."""
    return await AdminService(session, get_settings()).exam_access(q=q, limit=limit, offset=offset)


@router.patch("/admin/users/{user_id}/exam-access", response_model=ExamAccessRow)
async def set_exam_access(user_id: uuid.UUID, body: ExamAccessPatch, session: SessionDep) -> ExamAccessRow:
    """Turn exam practice on or off for one user."""
    out = await AdminService(session, get_settings()).set_exam_access(user_id, body)
    await session.commit()
    return out

"""Exam practice (spec 005, backend/docs/10 §8c): gated N5 mock exam, results, score prediction.

Every route sits behind `require_exam_access` (AC-005-1): a learner without access gets 403
`exam_not_enabled`; admins always pass. Routes are thin: parse, one service call, commit.
"""
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response

from app.core.config import get_settings
from app.core.deps import CurrentUserDep, SessionDep
from app.providers.google_tts import MODEL_ID as TTS_MODEL_ID
from app.providers.google_tts import get_google_tts
from app.schemas.exam import (
    AnswerIn,
    AnswerOut,
    ExamSessionOut,
    HistoryOut,
    Prediction,
    ReviewOut,
    StartIn,
)
from app.services.exam_bank_service import get_bank
from app.services.exam_gate import ensure_exam_access
from app.services.exam_service import ExamService
from app.services.quota_service import QuotaService
from app.repositories.exam_repo import ExamSessionRepo


async def require_exam_access(user: CurrentUserDep, session: SessionDep) -> None:
    await ensure_exam_access(session, user)


router = APIRouter(tags=["exam"], dependencies=[Depends(require_exam_access)])


class _QuotaMeter:
    """Exam audio is metered like lesson audio (≈0.12 s per character)."""

    def __init__(self, quota: QuotaService):
        self.quota = quota

    async def pre_check(self, user_id: uuid.UUID) -> None:
        await self.quota.pre_check(user_id, "audio")

    async def record(self, user_id: uuid.UUID, chars: int, *, cache_hit: bool, meta: dict[str, Any]) -> None:
        await self.quota.record_audio(user_id, max(1, round(chars * 0.12)), chars=chars, model=TTS_MODEL_ID,
                                      cache_hit=cache_hit, meta=meta)


def exam_service(session: SessionDep) -> ExamService:
    s = get_settings()

    async def bank():  # noqa: ANN202
        return await get_bank(session)

    return ExamService(
        ExamSessionRepo(session), bank=bank, now=lambda: datetime.now(UTC), tts=get_google_tts(),
        meter=_QuotaMeter(QuotaService(session, s)),
    )


ServiceDep = Annotated[ExamService, Depends(exam_service)]


@router.get("/exam/sessions", response_model=HistoryOut)
async def history(user: CurrentUserDep, svc: ServiceDep, limit: int = Query(10, ge=1, le=50)) -> HistoryOut:
    return await svc.history(user.id, limit)


@router.post("/exam/sessions", response_model=ExamSessionOut, status_code=201)
async def start(body: StartIn, user: CurrentUserDep, svc: ServiceDep, session: SessionDep) -> ExamSessionOut:
    out = await svc.start(user.id, body.mode, body.scope)
    await session.commit()
    return out


@router.get("/exam/sessions/{session_id}", response_model=ExamSessionOut)
async def get_session_(session_id: uuid.UUID, user: CurrentUserDep, svc: ServiceDep, session: SessionDep) -> ExamSessionOut:
    out = await svc.get(user.id, session_id)
    await session.commit()  # deadlines may have closed a section
    return out


@router.put("/exam/sessions/{session_id}/answers", response_model=AnswerOut)
async def answer(session_id: uuid.UUID, body: AnswerIn, user: CurrentUserDep, svc: ServiceDep,
                 session: SessionDep) -> AnswerOut:
    out = await svc.answer(user.id, session_id, body.index, body.choice)
    await session.commit()
    return out


@router.post("/exam/sessions/{session_id}/sections/{n}/close", response_model=ExamSessionOut)
async def close_section(session_id: uuid.UUID, n: int, user: CurrentUserDep, svc: ServiceDep,
                        session: SessionDep) -> ExamSessionOut:
    out = await svc.close_section(user.id, session_id, n)
    await session.commit()
    return out


@router.post("/exam/sessions/{session_id}/sections/{n}/open", response_model=ExamSessionOut)
async def open_section(session_id: uuid.UUID, n: int, user: CurrentUserDep, svc: ServiceDep,
                       session: SessionDep) -> ExamSessionOut:
    out = await svc.open_section(user.id, session_id, n)
    await session.commit()
    return out


@router.post("/exam/sessions/{session_id}/submit", response_model=ExamSessionOut)
async def submit(session_id: uuid.UUID, user: CurrentUserDep, svc: ServiceDep, session: SessionDep) -> ExamSessionOut:
    out = await svc.submit(user.id, session_id)
    await session.commit()
    return out


@router.get("/exam/sessions/{session_id}/items/{index}/audio/{line}")
async def item_audio(session_id: uuid.UUID, index: int, line: int, user: CurrentUserDep, svc: ServiceDep,
                     session: SessionDep) -> Response:
    data = await svc.audio(user.id, session_id, index, line)
    await session.commit()
    return Response(content=data, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/exam/prediction", response_model=Prediction)
async def prediction(user: CurrentUserDep, svc: ServiceDep) -> Prediction:
    return await svc.prediction(user.id)


@router.get("/exam/review", response_model=ReviewOut)
async def review(user: CurrentUserDep, svc: ServiceDep) -> ReviewOut:
    return await svc.review(user.id)

"""SRS handlers — due queue, review, sync, bootstrap (doc 14)."""
from typing import Literal

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.core.config import get_settings
from app.core.deps import CurrentUserDep, SessionDep
from app.repositories.content_repo import ContentRepo
from app.repositories.srs_repo import SrsRepo
from app.schemas.srs import (
    BootstrapOut,
    CheckIn,
    CheckOut,
    DueOut,
    RecallHistoryOut,
    RecallSkipIn,
    ReviewIn,
    ReviewOut,
    SyncIn,
    SyncOut,
)
from app.services.kanji_due_rank import KanjiDueRanker
from app.services.quota_service import QuotaService
from app.services.srs_service import SrsService
from app.services.streak_notify import notify_streak_if_earned

router = APIRouter(tags=["srs"])


def _svc(session, *, due_ranker=None) -> SrsService:
    return SrsService(SrsRepo(session), ContentRepo(session), due_ranker=due_ranker)


@router.get("/srs/due", response_model=DueOut)
async def due(
    user: CurrentUserDep,
    session: SessionDep,
    limit: int | None = Query(None, ge=1, le=100),
) -> DueOut:
    # Omitted limit → the configured session size (SESSION_CARD_COUNT; dev 3 / prod 15).
    limit = limit if limit is not None else get_settings().session_card_count
    return await _svc(session).due(user.id, limit=limit)


@router.get("/srs/due/personalized", response_model=DueOut)
async def due_personalized(
    user: CurrentUserDep,
    session: SessionDep,
    response: Response,
    limit: int | None = Query(None, ge=1, le=50),
    session_goal: str | None = None,
    smart: Literal["v1", "llm"] = "v1",
    renew: bool = Query(False),
) -> DueOut:
    """Stable daily session over recall-history-weighted ordering (doc 32). Reuses today's frozen
    session until finished or the day rolls over; `renew=true` forces a new set. LLM refinement
    when smart=llm; always degrades to v1 then FSRS, never failing the study loop."""
    # Omitted limit → the configured session size (SESSION_CARD_COUNT; dev 3 / prod 15), capped 50.
    limit = limit if limit is not None else min(get_settings().session_card_count, 50)
    ranker = None
    if smart == "llm":
        ranker = KanjiDueRanker(user.id, QuotaService(session, get_settings()))
    out, strategy = await _svc(session, due_ranker=ranker).due_personalized(
        user.id, limit=limit, session_goal=session_goal, smart=smart, renew=renew
    )
    await session.commit()  # persist the minted/closed StudySession row
    response.headers["X-Due-Strategy"] = strategy
    return out


@router.post("/srs/bootstrap", response_model=BootstrapOut)
async def bootstrap(
    user: CurrentUserDep,
    session: SessionDep,
    limit: int = Query(50, ge=1, le=200),
) -> BootstrapOut:
    """Mint kanji cards from the content library for this user (idempotent)."""
    out = await _svc(session).bootstrap_kanji(user.id, limit=limit)
    await session.commit()
    return out


@router.post("/srs/check", response_model=CheckOut)
async def check(body: CheckIn, user: CurrentUserDep, session: SessionDep) -> CheckOut:
    out = await _svc(session).check_production(
        user.id, card_id=body.card_id, answer=body.answer, mode=body.mode
    )
    await session.commit()
    return out


@router.post("/srs/recall/skip", status_code=204)
async def recall_skip(
    body: RecallSkipIn, user: CurrentUserDep, session: SessionDep
) -> None:
    await _svc(session).recall_skip(
        user.id, card_id=body.card_id, reviewed_at=body.reviewed_at
    )
    await session.commit()


@router.get("/srs/recall/history", response_model=RecallHistoryOut)
async def recall_history(
    user: CurrentUserDep,
    session: SessionDep,
    char: str | None = None,
    limit: int = Query(50, ge=1, le=200),
) -> RecallHistoryOut:
    return await _svc(session).recall_history(user.id, char=char, limit=limit)


@router.post("/srs/review", response_model=ReviewOut)
async def review(body: ReviewIn, user: CurrentUserDep, session: SessionDep) -> ReviewOut:
    out = await _svc(session).review(
        user.id,
        card_id=body.card_id,
        rating=body.rating,
        reviewed_at=body.reviewed_at,
        mode=body.mode,
        spoken_reading=body.spoken_reading,
        production_answer=body.production_answer,
        production_correct=body.production_correct,
    )
    await session.commit()
    # Completing a full kanji round (15/15) flips the streak — fire the once-per-day 🔥 popup.
    await notify_streak_if_earned(session, get_settings(), user.id, source="kanji")
    return out


@router.post("/srs/sync", response_model=SyncOut)
async def sync(body: SyncIn, user: CurrentUserDep, session: SessionDep) -> SyncOut:
    out = await _svc(session).sync(user.id, body.reviews)
    await session.commit()
    await notify_streak_if_earned(session, get_settings(), user.id, source="kanji")
    return out

"""Typing-bar candidates (spec 003): kanji/katakana words for the kana just typed. DB-only."""
from fastapi import APIRouter, Query

from app.core.deps import CurrentUserDep, SessionDep
from app.repositories.content_repo import ContentRepo
from app.schemas.ime import ImeCandidatesOut
from app.services.ime_service import MAX_QUERY, ImeService

router = APIRouter(tags=["ime"])


@router.get("/ime/candidates", response_model=ImeCandidatesOut)
async def ime_candidates(
    user: CurrentUserDep,
    session: SessionDep,
    q: str = Query(..., min_length=1, max_length=MAX_QUERY),
) -> ImeCandidatesOut:
    _ = user  # auth gate — the vocab/kanji library is shared reference content
    return await ImeService(ContentRepo(session)).candidates(q)

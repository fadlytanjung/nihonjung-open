"""Kanji handlers — detail, study sheet, strokes, explain, enrich, TTS (doc 14, 31)."""
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.core.config import get_settings
from app.core.deps import CurrentUserDep, SessionDep, require_role
from app.core.errors import AppError
from app.schemas.auth import CurrentUser
from app.providers.google_tts import get_google_tts
from app.repositories.content_repo import ContentRepo
from app.repositories.kanji_stroke_repo import KanjiStrokeRepo
from app.repositories.llm_cache_repo import LlmCacheRepo
from app.repositories.srs_repo import SrsRepo
from app.schemas.kanji import (
    ExplainIn,
    KanjiExplainOut,
    KanjiOut,
    KanjiStrokesOut,
    KanjiStudyOut,
)
from app.services.kanji_enrich_service import KanjiEnrichService
from app.services.kanji_explain_service import KanjiExplainService
from app.services.kanji_stroke_service import KanjiStrokeService
from app.services.quota_service import QuotaService
from app.services.srs_service import SrsService
from app.utils.japanese import speakable_reading

router = APIRouter(tags=["kanji"])


def _explain_svc(session) -> KanjiExplainService:
    settings = get_settings()
    return KanjiExplainService(
        ContentRepo(session),
        QuotaService(session, settings),
        LlmCacheRepo(session),
        settings,
    )


@router.get("/kanji/{char}/study", response_model=KanjiStudyOut)
async def kanji_study(char: str, user: CurrentUserDep, session: SessionDep) -> KanjiStudyOut:
    _ = user
    return await _explain_svc(session).study(char)


@router.get("/kanji/{char}/strokes", response_model=KanjiStrokesOut)
async def kanji_strokes(char: str, user: CurrentUserDep, session: SessionDep) -> KanjiStrokesOut:
    """Stroke-order data for the PWA writer (doc 45) — served from our owned catalog, lazily
    cached from the hanzi-writer CDN on first miss. 404 when no source has the glyph."""
    _ = user  # auth gate — stroke data is shared reference content
    out, fetched = await KanjiStrokeService(KanjiStrokeRepo(session)).get_or_fetch(char)
    if out is None:
        raise AppError("not_found", 404, "No stroke data for this glyph")
    if fetched:
        await session.commit()  # persist the freshly-cached CDN row
    return out


@router.post("/kanji/{char}/explain", response_model=KanjiExplainOut)
async def kanji_explain(
    char: str,
    body: ExplainIn,
    user: CurrentUserDep,
    session: SessionDep,
) -> KanjiExplainOut:
    out = await _explain_svc(session).explain(user.id, char, ui_lang=body.ui_lang)
    await session.commit()
    return out


@router.get("/kanji/{char}", response_model=KanjiOut)
async def kanji(char: str, user: CurrentUserDep, session: SessionDep) -> KanjiOut:
    _ = user  # auth gate — content is shared ref data
    return await SrsService(SrsRepo(session), ContentRepo(session)).kanji_detail(char)


@router.post("/kanji/{char}/enrich", response_model=KanjiOut)
async def kanji_enrich(
    char: str,
    session: SessionDep,
    _admin: CurrentUser = Depends(require_role("admin")),
    force: bool = False,
) -> KanjiOut:
    """Fill missing reading/meaning/stroke/example data for a glyph via LLM (+ optional Tavily web
    grounding), merged into shared content (doc 37). Admin-only — it writes the shared `kanji`
    table. `force=true` re-enriches even a complete glyph."""
    row = await KanjiEnrichService(session).enrich(char, force=force)
    if row is None:
        raise AppError("not_found", 404, "Kanji not found")
    return await SrsService(SrsRepo(session), ContentRepo(session)).kanji_detail(char)


@router.get("/kanji/{char}/speak")
async def kanji_speak(
    char: str,
    user: CurrentUserDep,
    session: SessionDep,
    text: str = Query(..., min_length=1, max_length=80),
) -> Response:
    """Synthesize `text` (a reading, not the kanji glyph) via Google TTS (Chirp 3 HD).

    The reading is normalised first (`まる.い` → `まるい`) and rejected with 400 when it holds
    nothing Japanese — before the quota check, so a bad request is never synthesized or metered
    (spec 001, AC-001-14)."""
    text = speakable_reading(text)
    if not text:
        raise AppError("validation_error", 400, "Nothing to pronounce")
    tts = get_google_tts()
    if tts is None:
        raise AppError("service_unavailable", 503, "TTS not configured")
    settings = get_settings()
    quota = QuotaService(session, settings)
    await quota.pre_check(user.id, "audio")  # 429 if over the daily/monthly audio cap
    audio, cache_hit, _ = await tts.synthesize(text)
    # Each synth is one ledger row (cache hit → free, logged at cost 0).
    await quota.record_audio(
        user.id,
        max(1, round(len(text) * 0.12)),  # rough seconds for the quota rollup
        chars=len(text),
        model=tts.model_id,  # the TTS model, not the voice
        cache_hit=cache_hit,
        meta={"char": char, "text": text, "voice": tts.voice_for("ja")},
    )
    headers = {
        "Cache-Control": "public, max-age=86400",
        "X-Cache-Hit": "1" if cache_hit else "0",
    }
    return Response(content=audio, media_type="audio/mpeg", headers=headers)

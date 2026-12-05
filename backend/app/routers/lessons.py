"""Lessons delivery handlers (doc 42) — learner-facing, auth-required. Thin: validate → one service
call → commit. Grading is DB/STT only (no LLM); explanations are pre-generated on the exercise row.

Path/session reads are server-authoritative for unlock state; `start_lesson` enforces the gate
(403 on a locked chapter/part) — the UI hiding it is not the security boundary."""
import uuid

from fastapi import APIRouter, Query
from fastapi.responses import RedirectResponse, Response

from app.core.config import get_settings
from app.core.deps import CurrentUserDep, SessionDep
from app.core.errors import AppError
from app.providers.google_tts import get_google_tts
from app.providers.storage import GcsStorage
from app.services.quota_service import QuotaService
from app.schemas.lesson import (
    AnswerIn,
    AnswerResult,
    FeedbackIn,
    FeedbackOut,
    LessonPathOut,
    LessonSessionOut,
)
from app.services.lesson_service import LessonService
from app.services.streak_notify import notify_streak_if_earned

router = APIRouter(tags=["lessons"])


def _svc(session) -> LessonService:
    return LessonService(session, get_settings())


@router.get("/lessons/path", response_model=LessonPathOut)
async def lessons_path(
    user: CurrentUserDep, session: SessionDep, lang: str = Query("id")
) -> LessonPathOut:
    return await _svc(session).path(user.id, lang=lang)


@router.get("/lessons/chapters/{chapter_id}", response_model=LessonSessionOut)
async def start_lesson(
    chapter_id: uuid.UUID,
    user: CurrentUserDep,
    session: SessionDep,
    lang: str = Query("id"),
    part: int | None = Query(None, ge=0),
) -> LessonSessionOut:
    out = await _svc(session).start_lesson(user.id, chapter_id, part=part)
    await session.commit()  # persist a freshly-minted frozen session row
    return out


@router.post("/lessons/exercises/{exercise_id}/answer", response_model=AnswerResult)
async def answer_exercise(
    exercise_id: uuid.UUID, body: AnswerIn, user: CurrentUserDep, session: SessionDep
) -> AnswerResult:
    result = await _svc(session).answer(user.id, exercise_id, body)
    await session.commit()
    # Completing a lesson PART is a finished unit of work → light the daily 🔥 (doc 33).
    if result.part_done:
        await notify_streak_if_earned(session, get_settings(), user.id, source="lesson")
    return result


@router.post(
    "/lessons/exercises/{exercise_id}/feedback", response_model=FeedbackOut, status_code=202
)
async def feedback_exercise(
    exercise_id: uuid.UUID, body: FeedbackIn, user: CurrentUserDep, session: SessionDep
) -> FeedbackOut:
    out = await _svc(session).feedback(user.id, exercise_id, body)
    await session.commit()
    return out


@router.get("/lessons/tts")
async def lesson_tts(
    user: CurrentUserDep,
    session: SessionDep,
    text: str = Query(..., min_length=1, max_length=120),
) -> Response:
    """On-demand TTS for a lesson JA sentence/token, in the app voice
    (`settings.google_tts_voice_ja`). Cached by content hash + audio-metered, same as kanji speak —
    so a learner can hear any phrase without pre-generated assets."""
    tts = get_google_tts()
    if tts is None:
        raise AppError("service_unavailable", 503, "TTS not configured")
    settings = get_settings()
    quota = QuotaService(session, settings)
    await quota.pre_check(user.id, "audio")
    audio, cache_hit, _ = await tts.synthesize(text)
    await quota.record_audio(
        user.id, max(1, round(len(text) * 0.12)), chars=len(text),
        model=tts.model_id, cache_hit=cache_hit,
        meta={"text": text, "voice": tts.voice_for("ja"), "source": "lesson"},
    )
    await session.commit()
    return Response(
        content=audio,
        media_type="audio/mpeg",
        headers={"Cache-Control": "public, max-age=86400", "X-Cache-Hit": "1" if cache_hit else "0"},
    )


@router.get("/lessons/exercises/{exercise_id}/audio")
async def exercise_audio(
    exercise_id: uuid.UUID, user: CurrentUserDep, session: SessionDep
) -> Response:
    """TTS for an exercise's full sentence in reading order (app voice). For `listen_choose` the
    client only holds the shuffled tile bank — the server rebuilds the real sentence from the answer
    key so the audio is correct without leaking the order. Cached + audio-metered like `/lessons/tts`."""
    tts = get_google_tts()
    if tts is None:
        raise AppError("service_unavailable", 503, "TTS not configured")
    text = await _svc(session).sentence_for_audio(exercise_id)
    settings = get_settings()
    quota = QuotaService(session, settings)
    await quota.pre_check(user.id, "audio")
    audio, cache_hit, _ = await tts.synthesize(text)
    await quota.record_audio(
        user.id, max(1, round(len(text) * 0.12)), chars=len(text),
        model=tts.model_id, cache_hit=cache_hit,
        meta={"exercise_id": str(exercise_id), "voice": tts.voice_for("ja"), "source": "lesson"},
    )
    await session.commit()
    return Response(
        content=audio,
        media_type="audio/mpeg",
        headers={"Cache-Control": "private, max-age=86400", "X-Cache-Hit": "1" if cache_hit else "0"},
    )


@router.get("/lessons/audio/{asset_id}")
async def lesson_audio(asset_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> Response:
    """Redirect to a short-lived signed GCS URL for a cached TTS clip. Synthesis is deferred (v1),
    so most exercises have no asset yet — the player degrades gracefully on 404."""
    asset = await _svc(session).repo.get_audio(asset_id)
    if asset is None or not asset.gcs_path:
        raise AppError("not_found", 404, "Audio not available")
    # gcs_path is `gs://{bucket}/{key}`; signed_url wants the object key.
    key = asset.gcs_path.split("/", 3)[-1] if asset.gcs_path.startswith("gs://") else asset.gcs_path
    url = await GcsStorage().signed_url(key)
    resp = RedirectResponse(url, status_code=302)
    resp.headers["X-Tts-Cache"] = "hit"
    return resp

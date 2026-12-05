"""AI Tutor WebSocket — realtime, interruptible conversation (F1, doc 48).

Continuous open-mic: the client streams base64 PCM mic frames and JSON control frames; we run
Google STT -> our agent graph (doc 47) -> Google TTS and stream captions + spoken audio
back, with barge-in. Keys never reach the browser (ADR-004); auth rides in the `start` frame.

`scenario_id` is optional — null or "free_talk" opens a free conversation (materials not required).
"""
from __future__ import annotations

import contextlib
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.config import get_settings
from app.core.deps import CurrentUserDep, SessionDep
from app.core.errors import AppError
from app.core.security import decode_access
from app.services.quota_service import QuotaService
from app.services.tutor_service import TutorService
from app.repositories.tutor_access_repo import TutorAccessRepo
from app.services.tutor_access import effective_engine, session_secs
from app.services.tutor_live_service import TutorLiveService

log = logging.getLogger(__name__)

router = APIRouter(tags=["tutor"])

_SCENARIOS = [
    {"id": "jibun_shoukai", "title_id": "Perkenalan diri", "title_en": "Self-introduction", "lesson": None},
    {"id": "combini", "title_id": "Di konbini", "title_en": "At the convenience store", "lesson": None},
    {"id": "restaurant", "title_id": "Di restoran", "title_en": "At a restaurant", "lesson": None},
    {"id": "directions", "title_id": "Menanyakan arah", "title_en": "Asking for directions", "lesson": None},
    {"id": "hobbies", "title_id": "Hobi & kesukaan", "title_en": "Hobbies & favorites", "lesson": None},
]


@router.get("/tutor/scenarios")
async def tutor_scenarios(user: CurrentUserDep) -> dict:
    """Roleplay options for the entry sheet (FE 35 §1.1). Free talk needs no entry here."""
    return {"items": _SCENARIOS}


@router.get("/tutor/sessions/{session_id}")
async def tutor_history(session_id: str, user: CurrentUserDep, session: SessionDep) -> dict:
    """Replay a saved tutor conversation: its transcript + how long it lasted (doc 48 §8)."""
    import uuid

    from app.models import ActivitySession

    try:
        sid = uuid.UUID(session_id)
    except (ValueError, TypeError):
        return {"session_id": session_id, "turns": [], "duration_secs": 0}
    row = await session.get(ActivitySession, sid)
    if row is None or row.user_id != user.id or row.mode != "tutor":
        return {"session_id": session_id, "turns": [], "duration_secs": 0}
    duration = int((row.ended_at - row.started_at).total_seconds()) if row.ended_at and row.started_at else 0
    return {
        "session_id": session_id,
        "scenario_id": row.scenario_id,
        "turns": row.transcript or [],
        "duration_secs": max(0, duration),
        "started_at": row.started_at.isoformat() if row.started_at else None,
    }


@router.websocket("/tutor/session")
async def tutor_session(websocket: WebSocket, session: SessionDep) -> None:
    await websocket.accept()
    settings = get_settings()

    try:
        start = await websocket.receive_json()
    except WebSocketDisconnect:
        return
    if start.get("type") != "start" or not start.get("access_token"):
        await _fail(websocket, "bad_request", "Expected a start frame with access_token", 1008)
        return

    try:
        user = decode_access(start["access_token"], settings)
    except AppError:
        await _fail(websocket, "unauthenticated", "Invalid or expired token", 1008)
        return

    quota = QuotaService(session, settings)
    try:
        await quota.pre_check(user.id, "audio")
        await quota.pre_check(user.id, "tokens")
    except AppError as e:
        await _fail(websocket, e.code, e.message, 1008)
        return

    # Which engine, and for how long (spec 004c): decided here, never by the client. The client may
    # only *decline* the live engine (`engine: "classic"`, e.g. after `live_unavailable`).
    user_engine, user_secs = await TutorAccessRepo(session).get(user.id)
    engine = effective_engine(
        live_enabled=settings.tutor_live_enabled, user_engine=user_engine, requested=start.get("engine")
    )
    secs = session_secs(default_secs=settings.tutor_session_secs, user_secs=user_secs)

    try:
        if engine == "live":
            await TutorLiveService(session, quota, settings).run(
                websocket,
                user=user,
                scenario_id=start.get("scenario_id"),
                lesson=start.get("lesson"),
                ui_lang=start.get("ui_lang", "id"),
                self_report=start.get("self_report"),
                session_secs=secs,
                save_transcript=bool(start.get("save_transcript", False)),
            )
            return
        classic_settings = (
            settings if secs == settings.tutor_session_secs
            else settings.model_copy(update={"tutor_session_secs": secs})
        )
        await TutorService(session, quota, classic_settings).run(
            websocket,
            user=user,
            scenario_id=start.get("scenario_id"),
            lesson=start.get("lesson"),
            ui_lang=start.get("ui_lang", "id"),
            mode=start.get("mode", "open_mic"),
            self_report=start.get("self_report"),
            save_transcript=bool(start.get("save_transcript", False)),
        )
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001 — never leak internals to the client
        log.warning("tutor session failed", exc_info=True)
        with contextlib.suppress(Exception):
            await websocket.send_json({"type": "error", "code": "upstream_unavailable"})
    finally:
        with contextlib.suppress(Exception):
            await websocket.close()


async def _fail(websocket: WebSocket, code: str, message: str, close_code: int) -> None:
    with contextlib.suppress(Exception):
        await websocket.send_json({"type": "error", "code": code, "message": message})
        await websocket.close(close_code)

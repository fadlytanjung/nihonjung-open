"""Voice translator WebSocket — two-way live interpreter (F14, doc 34).

Turn-based: the client declares each turn's language (tap-to-talk, two-sided), we run
Google STT → LangGraph translate → Google TTS and stream captions + spoken audio back.
Keys never reach the browser (ADR-004); auth rides in the `start` frame.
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
from app.services.translator_service import (
    HISTORY_MAX_TURNS,
    TranslatorService,
    attach_audio_urls,
    get_translator_graph,
)

log = logging.getLogger(__name__)

router = APIRouter(tags=["translator"])


@router.get("/translator/sessions/{session_id}")
async def translator_history(session_id: str, user: CurrentUserDep) -> dict:
    """Replay a saved conversation thread (its persisted transcript) so the page can show history
    on load — independent of the live WS. Threads are keyed by an unguessable UUIDv7."""
    graph = await get_translator_graph()
    try:
        snap = await graph.aget_state({"configurable": {"thread_id": session_id}})
        turns = (snap.values.get("transcript", []) if snap else []) or []
    except Exception:  # noqa: BLE001 — unknown/empty thread → empty history
        turns = []
    turns = await attach_audio_urls(turns[-HISTORY_MAX_TURNS:])
    return {"session_id": session_id, "turns": turns}


@router.websocket("/translator/session")
async def translator_session(websocket: WebSocket, session: SessionDep) -> None:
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
    except AppError as e:
        await _fail(websocket, e.code, e.message, 1008)
        return

    try:
        await TranslatorService(session, quota, settings).run(
            websocket,
            user=user,
            ui_lang=start.get("ui_lang", "id"),
            speak_target=bool(start.get("speak_target", True)),
            save_transcript=bool(start.get("save_transcript", False)),
            domain=start.get("domain"),
            resume_session_id=start.get("session_id"),
        )
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001 — never leak internals to the client
        log.warning("translator session failed", exc_info=True)
        with contextlib.suppress(Exception):
            await websocket.send_json({"type": "error", "code": "upstream_unavailable"})
    finally:
        with contextlib.suppress(Exception):
            await websocket.close()


async def _fail(websocket: WebSocket, code: str, message: str, close_code: int) -> None:
    with contextlib.suppress(Exception):
        await websocket.send_json({"type": "error", "code": code, "message": message})
        await websocket.close(close_code)

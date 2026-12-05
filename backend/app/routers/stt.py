"""Speech-to-Text handlers — standalone transcription (Google Speech-to-Text v2, ADR-019).

Deliberately feature-agnostic: this only turns audio into text. Callers (kanji recall, the
speaking translator, AI speaking) decide what to do with the transcript — e.g. the kanji loop
POSTs it to `/srs/check`. Two shapes:

  POST /stt/transcribe   one-shot: a whole clip in, full transcript out.
  WS   /stt/stream       realtime: PCM frames in, partial + VAD-committed transcripts out.

Keys never reach the browser (ADR-004); the client streams PCM to us and we relay to Google.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging

from fastapi import APIRouter, File, Form, UploadFile, WebSocket, WebSocketDisconnect

from app.core.config import get_settings
from app.core.deps import CurrentUserDep, SessionDep
from app.core.errors import AppError
from app.core.security import decode_access
from app.providers.google_stt import LanguageCode, get_google_stt, get_google_stt_realtime
from app.schemas.stt import SttOut
from app.services.quota_service import QuotaService

log = logging.getLogger(__name__)

router = APIRouter(tags=["stt"])


@router.post("/stt/transcribe", response_model=SttOut)
async def transcribe(
    user: CurrentUserDep,
    session: SessionDep,
    audio: UploadFile = File(..., description="Audio clip to transcribe (webm/mp4/wav)"),
    language: LanguageCode = Form("ja", description="Language code (ja, en, id)"),
) -> SttOut:
    """One-shot transcription of a complete audio clip. Counts against the audio quota."""
    stt = get_google_stt()
    if stt is None:
        raise AppError("not_configured", 503, "STT not configured")

    settings = get_settings()
    quota = QuotaService(session, settings)
    await quota.pre_check(user.id, "audio")

    audio_bytes = await audio.read()
    content_type = audio.content_type or "audio/webm"
    text, metadata = await stt.transcribe(audio_bytes, content_type, language)

    seconds = int(metadata.get("duration") or 1)
    await quota.record_stt(
        user.id,
        seconds=seconds,
        chars=len(text),
        model=stt.model_id,
        meta={"language": language, "content_type": content_type},
    )
    return SttOut(text=text, language=language, model=stt.model_id)


@router.websocket("/stt/stream")
async def stt_stream(websocket: WebSocket, session: SessionDep) -> None:
    """Realtime VAD transcription. Pure STT — no feature coupling.

    Client → server frames:
        {"type": "start", "access_token": "...", "language": "ja", "max_duration_secs": 30}
        {"type": "audio", "audio_base64": "<PCM16 mono 16kHz>", "duration_ms": 256}
        {"type": "stop"}    flush + commit whatever's buffered (manual stop)

    Server → client frames:
        {"type": "ready"}
        {"type": "partial", "text": "..."}    interim, may change
        {"type": "final",   "text": "..."}    committed segment (VAD or manual) — terminal
        {"type": "error",   "code": "...", "message": "..."}

    Auth rides in the `start` frame (not the URL), mirroring the speaking WS (doc 16).
    """
    await websocket.accept()
    settings = get_settings()

    # 1. Handshake: first frame must be `start` carrying the access token.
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

    # 2. Quota gate before opening any upstream socket (cost defense, doc 12).
    quota = QuotaService(session, settings)
    try:
        await quota.pre_check(user.id, "audio")
    except AppError as e:
        await _fail(websocket, e.code, e.message, 1008)
        return

    provider = get_google_stt_realtime()
    if provider is None:
        await _fail(websocket, "not_configured", "STT not configured", 1011)
        return

    language: LanguageCode = start.get("language", "ja")
    max_secs = min(int(start.get("max_duration_secs", settings.stt_max_stream_secs)), settings.stt_max_stream_secs)
    # Optional recognition bias (e.g. a kanji's candidate readings). Generic to STT — the route
    # doesn't care what the terms mean; the caller decides.
    keyterms = start.get("keyterms")
    if not isinstance(keyterms, list):
        keyterms = None

    stt_session = await provider.connect(language=language, keyterms=keyterms)
    await websocket.send_json({"type": "ready"})

    final_text = ""
    audio_ms = 0
    stop = asyncio.Event()

    async def pump_client() -> None:
        """Browser → Google STT: relay PCM, honour manual stop."""
        nonlocal audio_ms
        try:
            while not stop.is_set():
                data = await websocket.receive_json()
                kind = data.get("type")
                if kind == "audio":
                    b64 = data.get("audio_base64")
                    if b64:
                        await stt_session.send_audio(b64)
                        audio_ms += int(data.get("duration_ms", 0))
                elif kind == "stop":
                    # Flush the buffer; the committed `final` arrives via pump_events.
                    with contextlib.suppress(Exception):
                        await stt_session.commit()
        except WebSocketDisconnect:
            stop.set()

    async def pump_events() -> None:
        """Google STT → browser: forward partials; a `final` (or error) ends the turn."""
        nonlocal final_text
        while not stop.is_set():
            event = await stt_session.events.get()
            if event["type"] == "partial":
                await websocket.send_json(event)
            elif event["type"] == "final":
                final_text = event["text"]
                await websocket.send_json(event)
                stop.set()
            elif event["type"] == "error":
                await websocket.send_json(
                    {"type": "error", "code": "stt_error", "message": event["message"]}
                )
                stop.set()

    async def max_timer() -> None:
        """Hard cap: force a commit so a long talker still gets a transcript, then end."""
        await asyncio.sleep(max_secs)
        with contextlib.suppress(Exception):
            await stt_session.commit()

    client_task = asyncio.create_task(pump_client())
    events_task = asyncio.create_task(pump_events())
    timer_task = asyncio.create_task(max_timer())
    try:
        await asyncio.wait(
            {client_task, events_task},
            timeout=max_secs + 5,
            return_when=asyncio.FIRST_COMPLETED,
        )
    finally:
        stop.set()
        for task in (client_task, events_task, timer_task):
            task.cancel()
        await asyncio.gather(client_task, events_task, timer_task, return_exceptions=True)
        await stt_session.close()
        # Meter the audio the client actually streamed (round up to ≥1s when any was sent).
        seconds = max(1, round(audio_ms / 1000)) if audio_ms else 0
        if seconds:
            try:
                await quota.record_stt(
                    user.id,
                    seconds=seconds,
                    chars=len(final_text),
                    model=provider.model_id,
                    operation="stt_stream",
                    meta={"language": language},
                )
            except Exception:  # noqa: BLE001 — never let metering break teardown
                log.warning("STT stream metering failed", exc_info=True)
        with contextlib.suppress(Exception):
            await websocket.close()


async def _fail(websocket: WebSocket, code: str, message: str, close_code: int) -> None:
    with contextlib.suppress(Exception):
        await websocket.send_json({"type": "error", "code": code, "message": message})
        await websocket.close(close_code)

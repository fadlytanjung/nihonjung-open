"""Notifications — REST catch-up + read state, and the realtime WebSocket stream (doc 35 §5).

The WS authenticates exactly like the translator socket: the browser can't set headers, so auth
rides in the first `start` frame (never the URL — tokens in query strings get logged). On connect
the client receives any unread notifications (catch-up for events fired while it was disconnected),
then live frames as they happen. Internal Pub/Sub push routes are NOT here — this is the
user-facing surface only.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.config import get_settings
from app.core.deps import CurrentUserDep, SessionDep, SettingsDep
from app.core.errors import AppError
from app.core.security import decode_access
from app.realtime.bus import get_bus
from app.services.notification_service import NotificationService

log = logging.getLogger(__name__)

router = APIRouter(tags=["notifications"])


@router.get("/notifications")
async def list_notifications(
    user: CurrentUserDep,
    session: SessionDep,
    settings: SettingsDep,
    unread: bool = False,
) -> dict:
    items = await NotificationService(session).list(
        user.id, unread_only=unread, limit=settings.notifications_history_limit
    )
    return {"notifications": items}


@router.post("/notifications/{notification_id}/read", status_code=204)
async def mark_read(notification_id: uuid.UUID, user: CurrentUserDep, session: SessionDep) -> None:
    await NotificationService(session).mark_read(user.id, notification_id)


@router.post("/notifications/read_all", status_code=204)
async def mark_all_read(user: CurrentUserDep, session: SessionDep) -> None:
    await NotificationService(session).mark_all_read(user.id)


@router.websocket("/notifications/stream")
async def notifications_stream(websocket: WebSocket, session: SessionDep) -> None:
    await websocket.accept()
    settings = get_settings()

    try:
        start = await websocket.receive_json()
    except WebSocketDisconnect:
        return
    if start.get("type") != "start" or not start.get("access_token"):
        await _fail(websocket, "bad_request", "Expected a start frame with access_token")
        return
    try:
        user = decode_access(start["access_token"], settings)
    except AppError:
        await _fail(websocket, "unauthenticated", "Invalid or expired token")
        return

    bus = get_bus()
    queue = bus.register(user.id)
    try:
        # Catch-up: anything emitted while this device was disconnected (e.g. a language change on
        # another device). The client reconciles server truth (re-reads /me) from these.
        unread = await NotificationService(session).list(
            user.id, unread_only=True, limit=settings.notifications_history_limit
        )
        await websocket.send_json({"type": "connected", "unread": unread})

        await _pump(websocket, queue)
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001 — never leak internals
        log.warning("notifications stream failed", exc_info=True)
    finally:
        bus.unregister(user.id, queue)
        with contextlib.suppress(Exception):
            await websocket.close()


async def _pump(websocket: WebSocket, queue: asyncio.Queue[dict]) -> None:
    """Forward bus frames to the socket until the client goes away. A reader task surfaces the
    disconnect (and drains client pings) so a quiet connection doesn't block on `queue.get()`."""
    stop = asyncio.Event()

    async def reader() -> None:
        try:
            while not stop.is_set():
                await websocket.receive_text()  # we don't expect client messages; detect close
        except WebSocketDisconnect:
            stop.set()

    async def writer() -> None:
        while not stop.is_set():
            try:
                event = await asyncio.wait_for(queue.get(), timeout=30.0)
            except TimeoutError:
                with contextlib.suppress(Exception):
                    await websocket.send_json({"type": "ping"})  # keep-alive
                continue
            await websocket.send_json(event)

    rt = asyncio.create_task(reader())
    wt = asyncio.create_task(writer())
    try:
        await asyncio.wait({rt, wt}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        stop.set()
        for tsk in (rt, wt):
            tsk.cancel()
        await asyncio.gather(rt, wt, return_exceptions=True)


async def _fail(websocket: WebSocket, code: str, message: str) -> None:
    with contextlib.suppress(Exception):
        await websocket.send_json({"type": "error", "code": code, "message": message})
        await websocket.close(1008)

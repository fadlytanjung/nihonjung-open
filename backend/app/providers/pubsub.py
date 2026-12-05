"""Cross-instance event transport for realtime notifications (doc 35 §2).

The notification bus needs an event published on one process to reach WebSocket connections held
by **any** process — on Cloud Run two devices of the same user can land on different instances.
This module abstracts that transport:

  • `InProcessPubSub` (default) — a no-op "transport" for a single process: `publish` hands the
    event straight to the local handler. Correct for local dev, the e2e harness, and a
    single-instance deployment. No GCP, no network.
  • `GcpPubSub` (opt-in via `PUBSUB_ENABLED`) — publishes to a Pub/Sub **topic**; every instance
    creates its **own** short-lived pull subscription (fan-out to all instances, not competing
    consumers) and re-injects received events into its local handler.

The bus (`app/realtime/bus.py`) owns the local fan-out to WebSockets; this provider only moves
event dicts between processes. Keep keys snake_case + JSON-serializable (doc 10).
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import socket
from collections.abc import Callable, Coroutine
from typing import Any, Protocol

from app.core.config import Settings, get_settings

log = logging.getLogger(__name__)

Handler = Callable[[dict], Coroutine[Any, Any, None]]


class PubSubProvider(Protocol):
    async def publish(self, event: dict) -> None: ...
    async def start(self, handler: Handler) -> None: ...
    async def close(self) -> None: ...


class InProcessPubSub:
    """Single-process transport: publish → deliver to the local handler directly."""

    def __init__(self) -> None:
        self._handler: Handler | None = None

    def attach(self, handler: Handler) -> None:
        """Wire the local handler synchronously (no event loop needed)."""
        self._handler = handler

    async def start(self, handler: Handler) -> None:
        self.attach(handler)

    async def publish(self, event: dict) -> None:
        if self._handler is not None:
            await self._handler(event)

    async def close(self) -> None:
        self._handler = None


class GcpPubSub:
    """Fan-out transport over GCP Pub/Sub. Publishes to one topic; each instance subscribes with
    its **own** auto-expiring subscription so every instance (hence every device) receives a copy.

    Implemented with the async-friendly threaded client wrapped via `asyncio.to_thread` /
    `run_coroutine_threadsafe`. Only constructed when `PUBSUB_ENABLED` is true; the import of the
    GCP SDK is lazy so the dependency is optional for local/dev."""

    def __init__(self, settings: Settings) -> None:
        self.project = settings.gcs_project
        self.topic_id = settings.pubsub_notifications_topic
        # SDK clients are an optional dependency → typed Any so mypy doesn't require the stubs.
        self._publisher: Any = None
        self._subscriber: Any = None
        self._sub_path: str | None = None
        self._future: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._handler: Handler | None = None

    def _instance_suffix(self) -> str:
        # K_REVISION is set on Cloud Run; fall back to hostname + pid for uniqueness.
        rev = os.getenv("K_REVISION") or socket.gethostname()
        return f"{rev}-{os.getpid()}".replace("/", "-")[:80]

    async def start(self, handler: Handler) -> None:
        from google.cloud import pubsub_v1  # type: ignore[import-untyped,attr-defined,unused-ignore]

        self._handler = handler
        self._loop = asyncio.get_running_loop()
        self._publisher = pubsub_v1.PublisherClient()
        self._subscriber = pubsub_v1.SubscriberClient()
        topic_path = self._publisher.topic_path(self.project, self.topic_id)
        sub_id = f"{self.topic_id}-{self._instance_suffix()}"
        self._sub_path = self._subscriber.subscription_path(self.project, sub_id)

        def _ensure() -> None:
            from google.api_core.exceptions import AlreadyExists

            try:
                # Auto-expire abandoned per-instance subscriptions (1 day idle).
                self._subscriber.create_subscription(
                    request={
                        "name": self._sub_path,
                        "topic": topic_path,
                        "expiration_policy": {"ttl": {"seconds": 86400}},
                    }
                )
            except AlreadyExists:
                pass

        await asyncio.to_thread(_ensure)

        def _on_message(message) -> None:  # runs on the SDK's thread
            try:
                event = json.loads(message.data.decode("utf-8"))
            except Exception:  # noqa: BLE001
                message.ack()
                return
            if self._loop and self._handler:
                asyncio.run_coroutine_threadsafe(self._handler(event), self._loop)
            message.ack()

        # streaming pull (non-blocking; returns a future managed by the SDK thread pool)
        self._future = await asyncio.to_thread(
            self._subscriber.subscribe, self._sub_path, _on_message
        )
        log.info("GcpPubSub subscribed on %s", self._sub_path)

    async def publish(self, event: dict) -> None:
        if self._publisher is None:
            return
        topic_path = self._publisher.topic_path(self.project, self.topic_id)
        data = json.dumps(event).encode("utf-8")
        await asyncio.to_thread(lambda: self._publisher.publish(topic_path, data).result(timeout=10))

    async def close(self) -> None:
        if self._future is not None:
            with contextlib.suppress(Exception):
                self._future.cancel()
        if self._subscriber is not None and self._sub_path is not None:
            try:
                await asyncio.to_thread(
                    self._subscriber.delete_subscription, request={"subscription": self._sub_path}
                )
                log.info("GcpPubSub deleted subscription %s", self._sub_path)
            except Exception:  # noqa: BLE001 — abandoned sub self-expires via its TTL (doc 35)
                log.warning("GcpPubSub could not delete %s (TTL will reap it)", self._sub_path, exc_info=True)


def build_pubsub(settings: Settings | None = None) -> PubSubProvider:
    """Pick the transport from settings: GCP when explicitly enabled, else single-process."""
    s = settings or get_settings()
    if s.pubsub_enabled:
        return GcpPubSub(s)
    return InProcessPubSub()

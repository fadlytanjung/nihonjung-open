"""In-process WebSocket fan-out for realtime notifications (doc 35 §1).

The bus is a process singleton. WebSocket connections `register()` a per-connection queue keyed by
`user_id`; an emitted event is `publish()`ed through the pub/sub transport
(`app/providers/pubsub.py`) which echoes it back to `_deliver_local` — on this instance and (with
GCP) every other instance — so it reaches every device of that user exactly once per process.

Publishing always goes through the transport (never straight to the local queues) so single- and
multi-instance delivery share one path: the originating instance receives its own event back via
the transport handler, not a separate local shortcut.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from collections import defaultdict

from app.providers.pubsub import InProcessPubSub, PubSubProvider, build_pubsub

log = logging.getLogger(__name__)

_QUEUE_MAX = 100  # drop the oldest if a dead-slow client backs up, never block the publisher


class NotificationBus:
    def __init__(self, provider: PubSubProvider) -> None:
        self._subs: dict[uuid.UUID, set[asyncio.Queue[dict]]] = defaultdict(set)
        self._provider = provider
        self._started = False
        # The single-process transport needs no event loop, so wire it synchronously — this makes
        # publish/deliver work in unit tests and the e2e harness without a lifespan startup.
        if isinstance(provider, InProcessPubSub):
            provider.attach(self._deliver_local)
            self._started = True

    async def start(self) -> None:
        """Start the cross-instance transport (GCP pull loop). No-op for the in-process transport."""
        if self._started:
            return
        await self._provider.start(self._deliver_local)
        self._started = True

    async def close(self) -> None:
        await self._provider.close()

    def register(self, user_id: uuid.UUID) -> asyncio.Queue[dict]:
        q: asyncio.Queue[dict] = asyncio.Queue(maxsize=_QUEUE_MAX)
        self._subs[user_id].add(q)
        return q

    def unregister(self, user_id: uuid.UUID, q: asyncio.Queue[dict]) -> None:
        conns = self._subs.get(user_id)
        if not conns:
            return
        conns.discard(q)
        if not conns:
            self._subs.pop(user_id, None)

    def connection_count(self, user_id: uuid.UUID) -> int:
        return len(self._subs.get(user_id, ()))

    async def publish(self, event: dict) -> None:
        """Emit an event to every connected device of `event['user_id']` (this + other instances)."""
        await self._provider.publish(event)

    async def _deliver_local(self, event: dict) -> None:
        try:
            uid = uuid.UUID(str(event["user_id"]))
        except (KeyError, ValueError):
            return
        for q in tuple(self._subs.get(uid, ())):
            if q.full():
                with contextlib.suppress(asyncio.QueueEmpty):
                    q.get_nowait()  # shed the oldest frame
            with contextlib.suppress(asyncio.QueueFull):
                q.put_nowait(event)


_BUS: NotificationBus | None = None


def get_bus() -> NotificationBus:
    """Process-wide bus singleton (transport chosen from settings)."""
    global _BUS
    if _BUS is None:
        _BUS = NotificationBus(build_pubsub())
    return _BUS

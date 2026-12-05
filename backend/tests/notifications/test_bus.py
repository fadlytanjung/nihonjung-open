"""Realtime notification bus fan-out (doc 35).

Pure, no-DB: validates the in-process transport routing that the language-sync feature rides on.
The regression these lock down: a frame must carry a TOP-LEVEL `user_id` so `_deliver_local` can
route it (it once nested user_id only inside `notification`, silently dropping every live frame).
"""
import asyncio
import uuid

import pytest

from app.providers.pubsub import InProcessPubSub
from app.realtime.bus import NotificationBus
from app.services.notification_service import to_wire


def _frame(user_id: uuid.UUID, ui_lang: str = "en") -> dict:
    return {
        "type": "user.preferences_changed",
        "user_id": str(user_id),
        "notification": {"user_id": str(user_id), "type": "user.preferences_changed",
                         "data": {"ui_lang": ui_lang}, "priority": "sync"},
    }


@pytest.mark.asyncio
async def test_publish_delivers_to_registered_user():
    bus = NotificationBus(InProcessPubSub())
    uid = uuid.uuid4()
    q = bus.register(uid)

    await bus.publish(_frame(uid, "en"))

    got = await asyncio.wait_for(q.get(), timeout=1.0)
    assert got["type"] == "user.preferences_changed"
    assert got["notification"]["data"]["ui_lang"] == "en"


@pytest.mark.asyncio
async def test_publish_isolated_per_user():
    bus = NotificationBus(InProcessPubSub())
    alice, bob = uuid.uuid4(), uuid.uuid4()
    qa, qb = bus.register(alice), bus.register(bob)

    await bus.publish(_frame(alice, "id"))

    assert (await asyncio.wait_for(qa.get(), timeout=1.0))["user_id"] == str(alice)
    assert qb.empty()  # bob must not receive alice's event


@pytest.mark.asyncio
async def test_all_devices_of_a_user_receive_event():
    bus = NotificationBus(InProcessPubSub())
    uid = uuid.uuid4()
    devices = [bus.register(uid) for _ in range(3)]

    await bus.publish(_frame(uid, "en"))

    for q in devices:
        assert (await asyncio.wait_for(q.get(), timeout=1.0))["notification"]["data"]["ui_lang"] == "en"


@pytest.mark.asyncio
async def test_unregister_stops_delivery():
    bus = NotificationBus(InProcessPubSub())
    uid = uuid.uuid4()
    q = bus.register(uid)
    bus.unregister(uid, q)

    await bus.publish(_frame(uid))
    assert q.empty()
    assert bus.connection_count(uid) == 0


def test_to_wire_has_top_level_routing_key():
    """The bug-class guard: `to_wire` must expose `user_id` at the top level for bus routing."""
    from types import SimpleNamespace
    from datetime import UTC, datetime

    uid = uuid.uuid4()
    nid = uuid.uuid4()
    row = SimpleNamespace(
        id=nid, user_id=uid, type="user.preferences_changed", dedupe_key=None,
        title_key=None, body_key=None, data={"ui_lang": "en"}, priority="sync",
        created_at=datetime.now(UTC), read_at=None,
    )
    wire = to_wire(row)
    assert wire["user_id"] == str(uid)
    assert wire["notification"]["notification_id"] == str(nid)

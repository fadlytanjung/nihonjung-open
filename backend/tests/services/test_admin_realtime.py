"""Admin ingest status events ride the same notification bus as language sync."""
import uuid

from app.services.notification_service import to_wire


def test_to_wire_admin_source_status_routing():
    from datetime import UTC, datetime
    from types import SimpleNamespace

    uid, sid = uuid.uuid4(), uuid.uuid4()
    row = SimpleNamespace(
        id=uuid.uuid4(),
        user_id=uid,
        type="admin.source.status_changed",
        dedupe_key=None,
        title_key=None,
        body_key=None,
        data={"source_id": str(sid), "status": "parsing", "chunk_count": 0},
        priority="sync",
        created_at=datetime.now(UTC),
        read_at=None,
    )
    wire = to_wire(row)
    assert wire["type"] == "admin.source.status_changed"
    assert wire["user_id"] == str(uid)
    assert wire["notification"]["data"]["source_id"] == str(sid)
    assert wire["notification"]["data"]["status"] == "parsing"

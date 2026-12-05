"""Admin tutor-access endpoints through the app — spec 004c, AC-004c-2. Repo faked, no database."""
import uuid
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.core.security import mint_access
from app.db.session import get_session
from app.main import create_app
from app.repositories.tutor_access_repo import TutorAccessRepo

UID = uuid.uuid4()


class _Session:
    async def commit(self):
        return None


@pytest.fixture
async def client(monkeypatch):
    store = {"engine": "classic", "secs": None, "sets": []}

    async def fake_list(self, *, q, limit, offset):
        return [{"user_id": UID, "email": "a@example.com", "display_name": "A",
                 "tutor_engine": store["engine"], "tutor_session_secs": store["secs"]}]

    async def fake_set(self, user_id, *, engine, secs, clear_secs):
        store["sets"].append((engine, secs, clear_secs))
        if user_id != UID:
            return False
        if engine:
            store["engine"] = engine
        if secs is not None or clear_secs:
            store["secs"] = secs
        return True

    async def fake_get(self, user_id):
        return store["engine"], store["secs"]

    async def fake_migrated(self):
        return store.get("migrated", True)

    monkeypatch.setattr(TutorAccessRepo, "migrated", fake_migrated)
    monkeypatch.setattr(TutorAccessRepo, "list", fake_list)
    monkeypatch.setattr(TutorAccessRepo, "set", fake_set)
    monkeypatch.setattr(TutorAccessRepo, "get", fake_get)
    app = create_app()

    async def session():
        yield _Session()

    app.dependency_overrides[get_session] = session

    def token(role):
        user = SimpleNamespace(id=uuid.uuid4(), role=role, ui_lang="en")
        return {"Authorization": f"Bearer {mint_access(user, get_settings())}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c, token, store


async def test_ac004c_2_admin_lists_and_activates(client):
    c, token, store = client
    r = await c.get("/api/v1/admin/tutor-access", headers=token("admin"))
    assert r.status_code == 200
    assert r.json()["items"][0]["tutor_engine"] == "classic"
    assert "live_enabled" in r.json() and r.json()["default_session_secs"] > 0

    r = await c.patch(f"/api/v1/admin/users/{UID}/tutor-access", headers=token("admin"),
                      json={"tutor_engine": "live", "tutor_session_secs": 300})
    assert r.status_code == 200
    assert r.json()["tutor_engine"] == "live" and r.json()["tutor_session_secs"] == 300

    r = await c.patch(f"/api/v1/admin/users/{UID}/tutor-access", headers=token("admin"),
                      json={"clear_session_secs": True})
    assert r.json()["tutor_session_secs"] is None


async def test_ac004c_2_invalid_values_are_rejected_before_any_write(client):
    c, token, store = client
    for body in ({"tutor_engine": "turbo"}, {"tutor_session_secs": 30}, {"tutor_session_secs": 900}):
        r = await c.patch(f"/api/v1/admin/users/{UID}/tutor-access", headers=token("admin"), json=body)
        assert r.status_code == 400
    assert store["sets"] == []


async def test_ac004c_2_unknown_user_is_404_and_a_learner_is_403(client):
    c, token, _ = client
    r = await c.patch(f"/api/v1/admin/users/{uuid.uuid4()}/tutor-access", headers=token("admin"),
                      json={"tutor_engine": "live"})
    assert r.status_code == 404
    r = await c.get("/api/v1/admin/tutor-access", headers=token("learner"))
    assert r.status_code == 403


async def test_ac004c_1_before_the_migration_the_page_opens_and_saving_says_what_is_missing(client):
    c, token, store = client
    store["migrated"] = False
    r = await c.get("/api/v1/admin/tutor-access", headers=token("admin"))
    assert r.status_code == 200 and r.json()["migrated"] is False
    r = await c.patch(f"/api/v1/admin/users/{UID}/tutor-access", headers=token("admin"),
                      json={"tutor_engine": "live"})
    assert r.status_code == 409 and "make migrate" in r.json()["error"]["message"]
    assert store["sets"] == []

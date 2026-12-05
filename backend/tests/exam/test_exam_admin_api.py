"""Exam access through `/me` and the admin page — spec 005, AC-005-2/3. Repo faked, no database."""
import uuid
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.core.security import mint_access
from app.db.session import get_session
from app.main import create_app
from app.repositories.exam_access_repo import ExamAccessRepo
from tests.conftest import FakeVerifier, build_service, make_settings

UID = uuid.uuid4()
CLAIMS = {"sub": "g-1", "email": "learner@example.com", "name": "L", "picture": None}


class _Session:
    async def commit(self):
        return None


@pytest.fixture
def store(monkeypatch):
    st = {"flag": False, "migrated": True, "sets": []}

    async def fake_get(self, user_id):
        return st["flag"]

    async def fake_migrated(self):
        return st["migrated"]

    async def fake_list(self, *, q, limit, offset):
        return [{"user_id": UID, "email": "a@example.com", "display_name": "A", "role": "learner",
                 "exam_access": st["flag"]}]

    async def fake_set(self, user_id, enabled):
        st["sets"].append(enabled)
        if user_id != UID:
            return False
        st["flag"] = enabled
        return True

    monkeypatch.setattr(ExamAccessRepo, "get", fake_get)
    monkeypatch.setattr(ExamAccessRepo, "migrated", fake_migrated)
    monkeypatch.setattr(ExamAccessRepo, "list", fake_list)
    monkeypatch.setattr(ExamAccessRepo, "set", fake_set)
    return st


@pytest.fixture
async def client(store):
    app = create_app()

    async def session():
        yield _Session()

    app.dependency_overrides[get_session] = session

    def token(role):
        user = SimpleNamespace(id=uuid.uuid4(), role=role, ui_lang="id")
        return {"Authorization": f"Bearer {mint_access(user, get_settings())}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c, token


async def test_ac005_3_me_reports_exam_access_from_the_flag(store):
    svc = build_service(make_settings(), verifier=FakeVerifier(CLAIMS))
    login = await svc.google_login("cred")
    assert (await svc.get_me(login.user.id)).exam_access is False
    store["flag"] = True
    assert (await svc.get_me(login.user.id)).exam_access is True


async def test_ac005_2_me_reports_exam_access_for_an_admin_without_the_flag(store):
    svc = build_service(make_settings(), verifier=FakeVerifier(CLAIMS))
    login = await svc.google_login("cred")
    (await svc.users.get_by_id(login.user.id)).role = "admin"
    assert (await svc.get_me(login.user.id)).exam_access is True


async def test_ac005_3_admin_lists_and_toggles_a_user(client, store):
    c, token = client
    r = await c.get("/api/v1/admin/exam-access", headers=token("admin"))
    assert r.status_code == 200 and r.json()["migrated"] is True
    assert r.json()["items"][0]["exam_access"] is False

    r = await c.patch(f"/api/v1/admin/users/{UID}/exam-access", headers=token("admin"), json={"exam_access": True})
    assert r.status_code == 200 and r.json()["exam_access"] is True
    assert store["flag"] is True


async def test_ac005_3_unknown_user_404_learner_403_unmigrated_409(client, store):
    c, token = client
    r = await c.patch(f"/api/v1/admin/users/{uuid.uuid4()}/exam-access", headers=token("admin"),
                      json={"exam_access": True})
    assert r.status_code == 404
    r = await c.get("/api/v1/admin/exam-access", headers=token("learner"))
    assert r.status_code == 403
    store["migrated"] = False
    store["sets"].clear()
    r = await c.patch(f"/api/v1/admin/users/{UID}/exam-access", headers=token("admin"), json={"exam_access": True})
    assert r.status_code == 409 and "0062" in r.json()["error"]["message"]
    assert store["sets"] == []

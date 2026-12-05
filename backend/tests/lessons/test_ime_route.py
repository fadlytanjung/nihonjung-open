"""`GET /ime/candidates` through the app — spec 003, AC-003-7. No database: the session
dependency is overridden and the repository is a fake."""
import uuid
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.core.security import mint_access
from app.db.session import get_session
from app.main import create_app
from app.repositories.content_repo import ContentRepo


@pytest.fixture
async def client(monkeypatch):
    calls: list[tuple] = []

    async def fake_rows(self, readings, prefixes, *, limit=40):
        calls.append((readings, prefixes))
        return [("学生", "がくせい"), ("生", "せい")], [("学生証", "がくせいしょう")]

    monkeypatch.setattr(ContentRepo, "ime_rows", fake_rows)
    app = create_app()

    async def no_session():
        yield None

    app.dependency_overrides[get_session] = no_session
    user = SimpleNamespace(id=uuid.uuid4(), role="learner", ui_lang="en")
    auth = {"Authorization": f"Bearer {mint_access(user, get_settings())}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c, auth, calls


async def test_ac003_7_candidates_for_an_authenticated_user(client):
    c, auth, calls = client
    r = await c.get("/api/v1/ime/candidates", params={"q": "わたしはがくせい"}, headers=auth)
    assert r.status_code == 200
    assert r.json()["items"] == [
        {"surface": "学生", "reading": "がくせい", "replace": 4},
        {"surface": "生", "reading": "せい", "replace": 2},
        {"surface": "学生証", "reading": "がくせいしょう", "replace": 4},
    ]
    readings, prefixes = calls[0]
    assert "がくせい" in readings and "ガクセイ" in readings
    assert "がくせい" in prefixes and "い" not in prefixes


async def test_ac003_7_requires_authentication(client):
    c, _, calls = client
    r = await c.get("/api/v1/ime/candidates", params={"q": "がく"})
    assert r.status_code == 401 and calls == []


@pytest.mark.parametrize("q", ["", "あ" * 25])
async def test_ac003_7_query_length_is_bounded(client, q):
    c, auth, calls = client
    r = await c.get("/api/v1/ime/candidates", params={"q": q}, headers=auth)
    assert r.status_code == 400 and calls == []

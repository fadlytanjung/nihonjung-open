"""Exam session API — spec 005, AC-005-1/4/5/7/9/10/13. Through the app, with an in-memory store,
the curated bank and an injected clock. No database, no network."""
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import get_settings
from app.core.security import mint_access
from app.db.session import get_session
from app.main import create_app
from app.models import ExamAnswer, ExamSession
from app.repositories.exam_access_repo import ExamAccessRepo
from app.routers.exam import exam_service
from app.services.exam_bank import build_bank
from app.services.exam_bank_service import load_curated
from app.services.exam_layout import MONDAI
from app.services.exam_service import ExamService

T0 = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
BANK = build_bank(load_curated(), [], [])


class FakeStore:
    """In-memory `ExamStore`: the same contract as `ExamSessionRepo`, user-scoped on every read."""

    def __init__(self):
        self.sessions: dict[uuid.UUID, ExamSession] = {}
        self.answers: dict[tuple[uuid.UUID, int], ExamAnswer] = {}
        self.saves = 0

    async def add_session(self, s):
        self.sessions[s.id] = s

    async def save_session(self, s):
        self.saves += 1

    async def get_session(self, user_id, session_id):
        s = self.sessions.get(session_id)
        return s if s is not None and s.user_id == user_id else None

    async def list_sessions(self, user_id, limit):
        mine = [s for s in self.sessions.values() if s.user_id == user_id]
        return sorted(mine, key=lambda s: s.created_at, reverse=True)[:limit]

    async def sessions_by_ids(self, user_id, ids):
        return [s for i in ids if (s := await self.get_session(user_id, i)) is not None]

    async def session_answers(self, session_id):
        return [a for (sid, _), a in self.answers.items() if sid == session_id]

    async def put_answer(self, a):
        self.answers[(a.session_id, a.item_index)] = a

    async def delete_answer(self, session_id, item_index):
        self.answers.pop((session_id, item_index), None)

    def _graded(self, user_id):
        return [a for a in self.answers.values() if a.user_id == user_id
                and (a.mode == "practice" or self.sessions[a.session_id].status == "submitted")]

    async def graded_answers(self, user_id, limit):
        return sorted(self._graded(user_id), key=lambda a: a.answered_at, reverse=True)[:limit]

    async def latest_per_item(self, user_id):
        latest: dict[str, ExamAnswer] = {}
        for a in sorted(self._graded(user_id), key=lambda a: a.answered_at):
            latest[a.item_id] = a
        return list(latest.values())


class FakeTts:
    async def synthesize(self, text, *, language="ja", gcs_key=None, use_cache=True, voice=None):
        return b"ID3-mp3", False, gcs_key


class FakeMeter:
    def __init__(self):
        self.recorded: list[int] = []

    async def pre_check(self, user_id):
        return None

    async def record(self, user_id, chars, *, cache_hit, meta):
        self.recorded.append(chars)


@pytest.fixture
def world(monkeypatch):
    w = SimpleNamespace(now=T0, store=FakeStore(), meter=FakeMeter(), access={"flag": True})

    async def fake_get(self, user_id):
        return w.access["flag"]

    monkeypatch.setattr(ExamAccessRepo, "get", fake_get)
    return w


@pytest.fixture
async def client(world):
    app = create_app()

    class _Session:
        async def commit(self):
            return None

    async def session():
        yield _Session()

    async def bank():
        return BANK

    def service():
        return ExamService(world.store, bank=bank, now=lambda: world.now, tts=FakeTts(), meter=world.meter)

    app.dependency_overrides[get_session] = session
    app.dependency_overrides[exam_service] = service
    users = {"me": uuid.uuid4(), "other": uuid.uuid4()}

    def auth(who="me", role="learner"):
        user = SimpleNamespace(id=users[who], role=role, ui_lang="id")
        return {"Authorization": f"Bearer {mint_access(user, get_settings())}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c, auth, app


def keys_of(world, session_id):
    return [it["answer"] for it in world.store.sessions[uuid.UUID(session_id)].items]


async def start(c, auth, **body):
    r = await c.post("/api/v1/exam/sessions", headers=auth(), json=body)
    assert r.status_code == 201, r.text
    return r.json()


# ── AC-005-1: every route is gated ───────────────────────────────────────────────────────────
async def test_ac005_1_every_exam_route_is_403_for_a_learner_without_access(client, world):
    c, auth, app = client
    world.access["flag"] = False
    routes = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v1/exam")]
    assert len(routes) >= 10
    for r in routes:
        path = re.sub(r"\{[^}]+\}", lambda m: "1" if m.group(0) in ("{n}", "{index}", "{line}") else str(uuid.uuid4()), r.path)
        for method in r.methods:
            resp = await c.request(method, path, headers=auth(), json={})
            assert resp.status_code == 403, (method, path)
            assert resp.json()["error"]["code"] == "exam_not_enabled"


# ── AC-005-4: a simulation in the real layout, without keys ──────────────────────────────────
async def test_ac005_4_simulation_has_three_timed_sections_and_no_keys(client, world):
    c, auth, _ = client
    s = await start(c, auth, mode="simulation")
    assert [(x["id"], x["minutes"], x["state"]) for x in s["sections"]] == [
        ("moji", 20, "open"), ("bunpou", 40, "pending"), ("choukai", 30, "pending")]
    assert datetime.fromisoformat(s["sections"][0]["deadline"]) == T0 + timedelta(minutes=20)
    assert [i["section"] for i in s["items"]] == sorted(i["section"] for i in s["items"])
    assert {m.id: sum(i["mondai"] == m.id for i in s["items"]) for m in MONDAI} == {m.id: m.count for m in MONDAI}
    text = json.dumps(s, ensure_ascii=False)
    assert '"answer"' not in text and '"explanation"' not in text
    for item in world.store.sessions[uuid.UUID(s["id"])].items:
        assert item["explanation"] not in text


# ── AC-005-5: answers are stored, sections close by hand or by deadline ──────────────────────
async def test_ac005_5_answers_resume_and_close_with_the_section(client, world):
    c, auth, _ = client
    s = await start(c, auth, mode="simulation")
    sid, items = s["id"], s["items"]
    first2 = next(i["index"] for i in items if i["section"] == 2)
    r = await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": 0, "choice": 1})
    assert r.status_code == 200 and r.json() == {"saved": True, "feedback": None}
    assert (await c.get(f"/api/v1/exam/sessions/{sid}", headers=auth())).json()["items"][0]["choice"] == 1

    r = await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": first2, "choice": 0})
    assert r.status_code == 409 and r.json()["error"]["code"] == "section_closed"   # section 2 not open yet

    r = await c.post(f"/api/v1/exam/sessions/{sid}/sections/2/open", headers=auth())
    assert r.status_code == 409                                                       # section 1 still open
    world.now = T0 + timedelta(minutes=5)
    r = await c.post(f"/api/v1/exam/sessions/{sid}/sections/1/close", headers=auth())
    sec = r.json()["sections"]
    assert sec[0]["state"] == "closed" and sec[1]["state"] == "pending"              # a break costs no time
    world.now = T0 + timedelta(minutes=15)
    r = await c.post(f"/api/v1/exam/sessions/{sid}/sections/2/open", headers=auth())
    sec = r.json()["sections"]
    assert sec[1]["state"] == "open"
    assert datetime.fromisoformat(sec[1]["deadline"]) == world.now + timedelta(minutes=40)
    r = await c.post(f"/api/v1/exam/sessions/{sid}/sections/1/open", headers=auth())
    assert r.status_code == 409                                                       # no reopening
    r = await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": 0, "choice": 2})
    assert r.status_code == 409                                                       # section 1 is closed
    r = await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": first2, "choice": 0})
    assert r.status_code == 200


@pytest.mark.parametrize(("late", "accepted"), [(29, True), (30, True), (31, False)])
async def test_ac005_5_the_deadline_has_a_thirty_second_grace(client, world, late, accepted):
    c, auth, _ = client
    s = await start(c, auth, mode="simulation")
    world.now = T0 + timedelta(minutes=20, seconds=late)
    r = await c.put(f"/api/v1/exam/sessions/{s['id']}/answers", headers=auth(), json={"index": 0, "choice": 0})
    assert (r.status_code == 200) is accepted
    if not accepted:
        sec = (await c.get(f"/api/v1/exam/sessions/{s['id']}", headers=auth())).json()["sections"]
        assert sec[0]["state"] == "closed" and sec[0]["closed_at"] == sec[0]["deadline"]
        assert sec[1]["state"] == "pending"


async def test_ac005_5_bad_index_or_choice_is_400_and_a_foreign_session_is_404(client, world):
    c, auth, _ = client
    s = await start(c, auth, mode="simulation")
    for body in ({"index": 999, "choice": 0}, {"index": 0, "choice": 7}):
        r = await c.put(f"/api/v1/exam/sessions/{s['id']}/answers", headers=auth(), json=body)
        assert r.status_code == 400
    r = await c.get(f"/api/v1/exam/sessions/{s['id']}", headers=auth("other"))
    assert r.status_code == 404


# ── AC-005-7: submit grades, blanks count wrong, keys appear only now ────────────────────────
async def test_ac005_7_submit_grades_with_keys_and_blanks_wrong(client, world):
    c, auth, _ = client
    s = await start(c, auth, mode="simulation")
    sid = s["id"]
    keys = keys_of(world, sid)
    moji = [i["index"] for i in s["items"] if i["section"] == 1]
    for n in moji:
        await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": n, "choice": keys[n]})
    r = await c.post(f"/api/v1/exam/sessions/{sid}/submit", headers=auth())
    out = r.json()
    assert out["status"] == "submitted"
    res = out["result"]
    assert res["scores"]["language"]["max"] == 120 and res["scores"]["listening"]["score"] == 0
    assert res["passed"] is False
    assert sum(i["correct"] for i in res["items"]) == len(moji)
    assert all(i["explanation"] and i["answer"] == keys[i["index"]] for i in res["items"])
    assert {b["mondai"] for b in res["by_mondai"]} == {m.id for m in MONDAI}
    blanks = [a for a in world.store.answers.values() if a.choice is None]
    assert len(blanks) == len(s["items"]) - len(moji)

    r = await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": 0, "choice": 0})
    assert r.status_code == 409 and r.json()["error"]["code"] == "session_submitted"
    assert world.store.saves >= 1
    again = (await c.post(f"/api/v1/exam/sessions/{sid}/submit", headers=auth())).json()
    assert again["result"]["scores"] == res["scores"]


async def test_ac005_5_closing_the_last_section_submits(client, world):
    c, auth, _ = client
    sid = (await start(c, auth, mode="simulation"))["id"]
    for n in (1, 2, 3):
        if n > 1:
            await c.post(f"/api/v1/exam/sessions/{sid}/sections/{n}/open", headers=auth())
        out = (await c.post(f"/api/v1/exam/sessions/{sid}/sections/{n}/close", headers=auth())).json()
    assert out["status"] == "submitted" and out["result"] is not None


# ── AC-005-13: practice shows the key right after each answer ────────────────────────────────
async def test_ac005_13_practice_answers_come_back_with_key_and_explanation(client, world):
    c, auth, _ = client
    s = await start(c, auth, mode="practice", scope="moji_3")
    assert {i["mondai"] for i in s["items"]} == {"moji_3"} and s["sections"][0]["deadline"] is None
    sid = s["id"]
    key = keys_of(world, sid)[0]
    wrong = (key + 1) % s["items"][0]["option_count"]
    r = (await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": 0, "choice": wrong})).json()
    assert r["feedback"]["correct"] is False and r["feedback"]["answer"] == key and r["feedback"]["explanation"]
    r = (await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": 0, "choice": key})).json()
    assert r["feedback"]["correct"] is False          # the first answer stands
    world.now = T0 + timedelta(days=2)                 # no deadline in practice
    r = await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": 1, "choice": 0})
    assert r.status_code == 200


async def test_ac005_4_unknown_practice_scope_is_400(client, world):
    c, auth, _ = client
    r = await c.post("/api/v1/exam/sessions", headers=auth(), json={"mode": "practice", "scope": "kanji_9"})
    assert r.status_code == 400


# ── AC-005-9: wrong and blank items are reviewed until a correct retry ──────────────────────
async def test_ac005_9_review_lists_misses_and_a_correct_retry_removes_them(client, world):
    c, auth, _ = client
    r = await c.post("/api/v1/exam/sessions", headers=auth(), json={"mode": "practice", "scope": "review"})
    assert r.status_code == 409                       # nothing to review yet
    s = await start(c, auth, mode="practice", scope="moji_4")
    sid, keys = s["id"], keys_of(world, s["id"])
    await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": 0, "choice": (keys[0] + 1) % 4})
    await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": 1, "choice": keys[1]})
    review = (await c.get("/api/v1/exam/review", headers=auth())).json()["items"]
    missed_id = world.store.sessions[uuid.UUID(sid)].items[0]["id"]
    assert [i["item_id"] for i in review] == [missed_id]
    assert review[0]["explanation"] and review[0]["answer"] == keys[0]

    world.now = T0 + timedelta(minutes=1)
    retry = await start(c, auth, mode="practice", scope="review")
    assert [world.store.sessions[uuid.UUID(retry["id"])].items[0]["id"]] == [missed_id]
    key = keys_of(world, retry["id"])[0]
    await c.put(f"/api/v1/exam/sessions/{retry['id']}/answers", headers=auth(), json={"index": 0, "choice": key})
    assert (await c.get("/api/v1/exam/review", headers=auth())).json()["items"] == []


# ── AC-005-10: prediction and history ────────────────────────────────────────────────────────
async def test_ac005_10_prediction_needs_data_then_reports_an_estimate(client, world):
    c, auth, _ = client
    p = (await c.get("/api/v1/exam/prediction", headers=auth())).json()
    assert p["language"] is None and p["pass_likelihood"] is None and p["min_items"] == 15
    s = await start(c, auth, mode="simulation")
    sid, keys = s["id"], keys_of(world, s["id"])
    for item in s["items"]:
        n = item["index"]
        if item["section"] > 1 and s["sections"][item["section"] - 1]["state"] != "open":
            await c.post(f"/api/v1/exam/sessions/{sid}/sections/{item['section'] - 1}/close", headers=auth())
            s = (await c.post(f"/api/v1/exam/sessions/{sid}/sections/{item['section']}/open", headers=auth())).json()
        await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": n, "choice": keys[n]})
    await c.post(f"/api/v1/exam/sessions/{sid}/submit", headers=auth())
    p = (await c.get("/api/v1/exam/prediction", headers=auth())).json()
    assert p["language"]["estimate"] >= 110 and p["listening"]["estimate"] >= 55 and p["pass_likelihood"] > 0.9
    hist = (await c.get("/api/v1/exam/sessions", headers=auth())).json()["items"]
    assert hist[0]["id"] == sid and hist[0]["scores"]["total"]["score"] == 180
    assert (await c.get("/api/v1/exam/sessions", headers=auth("other"))).json()["items"] == []


# ── AC-005-6: choukai audio is served per line and metered ───────────────────────────────────
async def test_ac005_6_choukai_line_audio_is_served_and_metered(client, world):
    c, auth, _ = client
    s = await start(c, auth, mode="practice", scope="choukai_3")
    item = s["items"][0]
    assert item["options"] is None and item["audio"]["lines"] > item["option_count"]
    r = await c.get(f"/api/v1/exam/sessions/{s['id']}/items/0/audio/0", headers=auth())
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and r.content == b"ID3-mp3"
    assert world.meter.recorded and world.meter.recorded[0] > 0
    r = await c.get(f"/api/v1/exam/sessions/{s['id']}/items/0/audio/{item['audio']['lines']}", headers=auth())
    assert r.status_code == 404


# ── AC-005-14/15/16: a review a beginner can read ────────────────────────────────────────────
_RUBY = re.compile(r"\{([^{}|]+)\|([^{}|]+)\}")


async def test_ac005_15_an_unanswered_item_carries_no_reading(client, world):
    c, auth, _ = client
    s = await start(c, auth, mode="simulation")
    text = json.dumps(s, ensure_ascii=False)
    assert '"reading"' not in text and '"explanation_en"' not in text and not _RUBY.search(text)


async def test_ac005_15_practice_feedback_reads_the_item_in_both_languages(client, world):
    c, auth, _ = client
    s = await start(c, auth, mode="practice", scope="moji_1")
    sid, key = s["id"], keys_of(world, s["id"])[0]
    fb = (await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": 0, "choice": key})).json()["feedback"]
    assert fb["explanation_en"] and fb["explanation_en"] != fb["explanation"]
    target = re.search(r"\[\[(.*?)\]\]", fb["reading"]["prompt"]["ruby"])
    assert target is not None
    assert "".join(r for _, r in _RUBY.findall(target.group(1))) in fb["options"][fb["answer"]]
    assert fb["reading"]["prompt"]["romaji"]
    assert len(fb["reading"]["options"]) == len(fb["options"])
    view = (await c.get(f"/api/v1/exam/sessions/{sid}", headers=auth())).json()
    assert view["items"][0]["feedback"]["reading"] == fb["reading"]
    assert view["items"][1]["feedback"] is None and "reading" not in json.dumps(view["items"][1])


async def test_ac005_14_results_carry_both_explanations_and_readings(client, world):
    c, auth, _ = client
    sid = (await start(c, auth, mode="simulation"))["id"]
    out = (await c.post(f"/api/v1/exam/sessions/{sid}/submit", headers=auth())).json()
    assert all(i["explanation_en"] for i in out["result"]["items"])
    assert all(i["feedback"]["reading"] is not None and i["feedback"]["explanation_en"] for i in out["items"])


async def test_ac005_16_a_session_stored_before_readings_is_completed_from_the_bank(client, world):
    c, auth, _ = client
    s = await start(c, auth, mode="practice", scope="moji_1")
    sid, keys = s["id"], keys_of(world, s["id"])
    rec = world.store.sessions[uuid.UUID(sid)]
    old = [dict(it) for it in rec.items]
    for it in old:                                   # copies as stored before AC-005-14/15
        it.pop("reading", None)
        it.pop("explanation_en", None)
        it["explanation"] = "penjelasan lama"
    old[0]["options"] = list(reversed(old[0]["options"]))   # stored in another order: readings follow the text
    old[0]["answer"] = len(old[0]["options"]) - 1 - old[0]["answer"]
    old[1]["prompt"] = old[1]["prompt"] + " "                # its text changed since: left as stored
    rec.items = old
    fb0 = (await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(),
                       json={"index": 0, "choice": old[0]["answer"]})).json()["feedback"]
    assert fb0["reading"] is not None and fb0["explanation_en"] and fb0["explanation"] != "penjelasan lama"
    for opt, r in zip(fb0["options"], fb0["reading"]["options"], strict=True):
        assert r is not None and _RUBY.sub(r"\1", r["ruby"]) == opt
    fb1 = (await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(),
                       json={"index": 1, "choice": keys[1]})).json()["feedback"]
    assert fb1["reading"] is None and fb1["explanation_en"] is None and fb1["explanation"] == "penjelasan lama"


async def test_ac005_15_the_review_list_carries_readings(client, world):
    c, auth, _ = client
    s = await start(c, auth, mode="practice", scope="moji_4")
    sid, keys = s["id"], keys_of(world, s["id"])
    await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(), json={"index": 0, "choice": (keys[0] + 1) % 4})
    (item,) = (await c.get("/api/v1/exam/review", headers=auth())).json()["items"]
    assert item["explanation_en"] and item["reading"]["prompt"]["ruby"] and item["reading"]["options"]


async def test_ac005_18_a_stored_copy_with_older_readings_follows_the_bank(client, world):
    c, auth, _ = client
    s = await start(c, auth, mode="practice", scope="moji_1")
    sid, keys = s["id"], keys_of(world, s["id"])
    rec = world.store.sessions[uuid.UUID(sid)]
    items = [json.loads(json.dumps(it)) for it in rec.items]
    current = items[0]["reading"]["prompt"]["romaji"]
    items[0]["reading"]["prompt"]["romaji"] = "old"       # stored with readings, before a later fix
    items[0]["explanation_en"] = "old"
    rec.items = items
    fb = (await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(),
                      json={"index": 0, "choice": keys[0]})).json()["feedback"]
    assert fb["reading"]["prompt"]["romaji"] == current and fb["explanation_en"] != "old"


async def test_ac005_20_a_copy_with_a_corrected_items_earlier_text_still_reads(client, world):
    c, auth, _ = client
    s = await start(c, auth, mode="practice", scope="bunpou_1")
    sid = s["id"]
    rec = world.store.sessions[uuid.UUID(sid)]
    items = [json.loads(json.dumps(it)) for it in rec.items]
    n = next(k for k, it in enumerate(items) if it["id"] == "a-bunpou_1-04")
    old = "あの はしを（　　）わたって ください。"          # as shown before the fix of 2026-12-01
    items[n]["prompt"] = old
    for f in ("reading", "explanation_en", "previous_prompts"):
        items[n].pop(f, None)
    rec.items = items
    fb = (await c.put(f"/api/v1/exam/sessions/{sid}/answers", headers=auth(),
                      json={"index": n, "choice": items[n]["answer"]})).json()["feedback"]
    assert fb["reading"] is not None and fb["explanation_en"]
    assert fb["reading"]["prompt"]["ruby"] == old                # the question line stays as the learner saw it
    assert fb["reading"]["sentence"]["meaning_id"]
    view = (await c.get(f"/api/v1/exam/sessions/{sid}", headers=auth())).json()
    assert view["items"][n]["prompt"] == old

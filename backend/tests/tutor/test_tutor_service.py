"""Deterministic, no-network tests for the TutorService turn orchestration (doc 48).

These exercise the REAL service logic (frame protocol, side-channel emission, barge-in truncation,
capability adaptation, the STT-unavailable guard) with in-memory fakes — the closest thing to an
end-to-end run without the FE or any provider keys. The live STT/TTS round-trip lives in
`test_tutor_live.py`.
"""
import asyncio
import contextlib
from types import SimpleNamespace

import pytest
from fastapi import WebSocketDisconnect

from app.core.errors import AppError
from app.db.base import uuid7
from app.services import tutor_capability as cap
from app.services import tutor_service as ts


# ── fakes ────────────────────────────────────────────────────────────────────────────────────
class FakeWS:
    def __init__(self, script=None):
        self.sent: list[dict] = []
        self.audio: list[bytes] = []
        self._script = list(script or [])

    async def send_json(self, d):
        self.sent.append(d)

    async def send_bytes(self, b):
        self.audio.append(b)

    async def receive_json(self):
        if self._script:
            return self._script.pop(0)
        raise WebSocketDisconnect()

    def types(self):
        return [m.get("type") for m in self.sent]


class FakeTTS:
    model_id = "tts_test"

    async def synthesize(self, text, *, language="ja", gcs_key=None, use_cache=True):
        return b"MP3:" + text.encode(), False, None


class FakeQuota:
    def __init__(self, remaining=500):
        self._r = remaining

    async def pre_check(self, uid, kind):
        if self._r <= 0:
            raise AppError("quota_exceeded", 429, "Audio limit reached", {"remaining_audio_seconds": 0})
        return {"remaining_audio_seconds": self._r}

    async def record_stt(self, *a, **k):
        return 0

    async def record_audio(self, *a, **k):
        return 0

    async def record_tokens(self, *a, **k):
        return None


class FakeSession:
    async def commit(self):
        return None

    def add(self, *a, **k):
        return None


class FakeGraph:
    """astream yields (mode, chunk) like LangGraph's multi-mode stream."""

    def __init__(self, clauses, side):
        self._clauses = clauses
        self._side = side

    async def astream(self, inp, stream_mode=None):
        for c in self._clauses:
            yield "custom", {"kind": "clause", "text": c}
        yield "custom", {"kind": "side", **self._side, "usage": [10, 5]}
        yield "values", {}


def _make_service(graph, quota=None):
    svc = ts.TutorService(session=FakeSession(), quota=quota or FakeQuota())
    svc.graph = graph
    from datetime import UTC, datetime

    svc._started_at = datetime.now(UTC)
    svc._had_activity = False
    svc._session_audio = 0
    svc._audio_ms_in = 1000
    svc._paused = False
    svc._busy = False
    svc._quota_blocked = None
    svc._session_id = uuid7()
    svc._streak_logged = False
    svc._activity = None
    svc._streak_task = None
    svc._disconnected = False
    svc._cap_hit = False
    svc._end_reason = "user"
    svc._stop = asyncio.Event()
    svc._finals = asyncio.Queue()
    svc._turn_task = None
    svc._spoken_through = []
    svc._history = []
    svc._corrections = []
    svc._pending = {"cand": None, "n": 0}
    svc._acc = {"turns": 0, "len_total": 0, "ja_total": 0.0, "corr_total": 0, "stall_total": 0}
    svc._ui_lang = "en"
    svc._scenario = "combini"
    svc._lesson = None
    svc._warm_vocab = []
    svc._warm_grammar = []
    svc._warm_examples = []
    svc._warmup_task = None
    svc._weak = []
    svc._profile = cap.Profile(kanji_known=300, is_new=False)
    svc._placement = {"source": "profile", "self_report": None}
    svc._level = "confident"
    svc._plan = cap.plan_for("combini", None)
    svc._plan_idx = 0
    svc._stt_model = "scribe_test"
    return svc


_SIDE = {
    "corrections": [{"original": "行く です", "fixed": "行きます", "note": "drop です", "tag": "verb_form"}],
    "scaffold": {"want": "good morning", "say_ja": "おはようございます", "romaji": "ohayō gozaimasu"},
    "new_vocab": ["元気"],
    "goal_met": False,
    "too_hard": False,
}


# ── positive: a full turn emits the expected frame sequence + audio ────────────────────────────
async def test_run_turn_positive_frames():
    svc = _make_service(FakeGraph(["おはよう！", "元気？"], _SIDE))
    ws = FakeWS()
    user = SimpleNamespace(id=uuid7())

    await svc._run_turn(ws, FakeTTS(), user, "おはよう、行く です")

    types = ws.types()
    assert "learner_final" in types
    assert "audio_start" in types and "audio_end" in types
    assert types.count("tutor_caption") >= 3        # initial empty + per-clause deltas + final
    assert "correction" in types and "scaffold" in types
    assert "quota" in types
    assert len(ws.audio) == 2                         # one TTS clip per clause

    # the side-channel NEVER leaks into the spoken captions (doc 47 §6)
    deltas = "".join(m.get("delta", "") for m in ws.sent if m.get("type") == "tutor_caption")
    assert "ohayō gozaimasu" not in deltas and "drop です" not in deltas

    # history records learner then the full spoken tutor line
    assert [h["role"] for h in svc._history] == ["learner", "tutor"]
    assert svc._history[1]["text"] == "おはよう！元気？"


# ── negative/realtime: barge-in cancels mid-reply and truncates the tutor's memory ─────────────
async def test_barge_in_truncates_tutor_memory():
    class SlowGraph:
        async def astream(self, inp, stream_mode=None):
            yield "custom", {"kind": "clause", "text": "おはよう。"}
            await asyncio.sleep(0.3)                  # learner barges in during this gap
            yield "custom", {"kind": "clause", "text": "今日はいい天気ですね。"}
            yield "custom", {"kind": "side", **_SIDE, "usage": [1, 1]}

    svc = _make_service(SlowGraph())
    ws = FakeWS()
    user = SimpleNamespace(id=uuid7())

    task = asyncio.create_task(svc._run_turn(ws, FakeTTS(), user, "text"))
    await asyncio.sleep(0.05)                          # after clause 1, before clause 2
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    # the tutor turn is recorded truncated to what was actually spoken, and never "completed"
    assert svc._history[-1]["role"] == "tutor"
    assert svc._history[-1]["text"] == "おはよう。"
    assert "audio_end" not in ws.types()


# ── capability: goal advances the plan; sustained struggle eases the level + emits a pace cue ──
async def test_goal_met_advances_plan():
    svc = _make_service(FakeGraph([], _SIDE))
    svc._plan = ["greet the clerk", "ask the price"]
    svc._plan_idx = 0
    await svc._apply_capability(FakeWS(), {"goal_met": True, "corrections": []}, "はい、おはよう")
    assert svc._plan_idx == 1


async def test_sustained_struggle_eases_level_and_sends_pace():
    svc = _make_service(FakeGraph([], _SIDE))
    ws = FakeWS()
    struggle = {
        "corrections": [{"tag": "particle", "original": "a", "fixed": "b", "note": "n"}],
        "scaffold": {"want": "w", "say_ja": "s", "romaji": "r"},
        "too_hard": True,
        "goal_met": False,
    }
    for _ in range(5):                                # latin text → low ja_ratio; scaffold every turn
        await svc._apply_capability(ws, struggle, "umm hello")
    assert svc._level in ("developing", "beginner")   # eased down from confident
    assert "pace" in ws.types()
    assert all(m.get("direction") in ("slower", "faster") for m in ws.sent if m.get("type") == "pace")
    assert not any("confident" in str(m.values()) or "beginner" in str(m.get("direction", "")) for m in ws.sent if m.get("type") == "pace")


# ── tap-to-talk: a real final is always queued (even mid-turn); a 1-char noise blip is dropped ──
class _FakeStt:
    def __init__(self):
        self.events: asyncio.Queue = asyncio.Queue()


async def _drain_one_event(svc, stt):
    task = asyncio.create_task(svc._pump_events(FakeWS(), stt))
    await asyncio.sleep(0.05)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


async def test_finals_queue_real_utterances_drop_noise():
    svc = _make_service(FakeGraph([], _SIDE))
    stt = _FakeStt()

    # A real utterance is queued even while `_busy` — tap-to-talk only sends audio when the learner
    # deliberately records, so dropping it (the old "stuck listening" bug) would lose their turn.
    svc._busy = True
    await stt.events.put({"type": "final", "text": "こんにちは"})  # real
    await stt.events.put({"type": "final", "text": "あ"})         # 1-char noise → dropped
    await _drain_one_event(svc, stt)
    assert svc._finals.qsize() == 1
    assert svc._finals.get_nowait() == "こんにちは"


# ── streak: a tutor session counts toward the daily streak only past the ~30s threshold ─────────
async def test_tutor_streak_logs_only_past_threshold():
    user = SimpleNamespace(id=uuid7())
    svc = _make_service(FakeGraph([], _SIDE))

    svc._session_audio = 10  # < tutor_streak_min_secs → no qualifying activity
    await svc._maybe_log_streak(user)
    assert svc._streak_logged is False and svc._activity is None

    svc._session_audio = 35  # ≥ threshold → log the activity row (+ fire the popup, best-effort)
    await svc._maybe_log_streak(user)
    assert svc._streak_logged is True
    assert svc._activity is not None and svc._activity.mode == "tutor"

    prev = svc._activity  # idempotent — never relogs the same session
    svc._session_audio = 99
    await svc._maybe_log_streak(user)
    assert svc._activity is prev

    if svc._streak_task is not None:  # let the fire-and-forget popup settle (no pending-task warning)
        await asyncio.gather(svc._streak_task, return_exceptions=True)


async def test_streak_notify_runs_off_the_turn_path(monkeypatch):
    """The 🔥 popup must NOT block the turn: `_maybe_log_streak` returns immediately even while the
    notify work is still in flight (the fix for the conversation hanging after the streak modal)."""
    svc = _make_service(FakeGraph([], _SIDE))
    user = SimpleNamespace(id=uuid7())
    started, release = asyncio.Event(), asyncio.Event()

    async def slow_bg(_uid):
        started.set()
        await release.wait()  # simulate a slow dashboard recompute / pub/sub publish

    monkeypatch.setattr(svc, "_notify_streak_bg", slow_bg)
    svc._session_audio = 99

    await asyncio.wait_for(svc._maybe_log_streak(user), timeout=1)  # returns despite the slow notify
    assert svc._streak_logged is True and svc._streak_task is not None
    await asyncio.wait_for(started.wait(), timeout=1)  # the popup work runs in the background…
    assert not svc._streak_task.done()                  # …still going, off the conversation path

    release.set()
    await svc._streak_task


# ── negative: STT not configured aborts cleanly (no upstream cost, no hang) ─────────────────────
async def test_run_aborts_when_stt_unavailable(monkeypatch):
    monkeypatch.setattr(ts, "get_google_stt_realtime", lambda: None)
    ws = FakeWS()
    svc = ts.TutorService(FakeSession(), FakeQuota())
    user = SimpleNamespace(id=uuid7())

    await svc.run(
        ws, user=user, scenario_id=None, lesson=None, ui_lang="en",
        mode="open_mic", self_report=None,
    )
    assert any(
        m.get("type") == "error" and m.get("code") == "upstream_unavailable" for m in ws.sent
    )

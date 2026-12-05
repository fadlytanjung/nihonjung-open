"""Deterministic end-to-end flow for the AI Tutor — the whole `TutorService.run()` loop with
in-memory fakes for STT / TTS / graph / LLM (no network, no keys, in the normal gate).

This replays the exact shape of the reported bug session (greet -> learner introduces themselves
-> tutor replies) and asserts the conversation actually FLOWS: the tutor greets first, the learner
turn is transcribed and answered, the reply keeps the conversation going, free talk has a topic
plan (no dead end), the tutor NEVER speaks on its own while the learner is quiet, and the session
closes with a recap. It's the closest thing to the FE driving the socket, end to end.

The live voice round-trip (real Google STT/TTS + Gemini, to eyeball quality) lives in
`test_tutor_live.py`.
"""
import asyncio
from types import SimpleNamespace

import pytest

from app.db.base import uuid7
from app.schemas.tutor import TutorSide
from app.services import tutor_capability as cap
from app.services import tutor_service as ts

GREETING_CLAUSES = ["こんばんは。", "おなまえは？"]
REPLY_CLAUSES = ["はい、いいですね。", "どこからきましたか？"]  # a reply that ENDS WITH A QUESTION
LEARNER_UTTERANCE = "わたしはブディです。"


# ── fakes ──────────────────────────────────────────────────────────────────────────────────────
class ScriptWS:
    """A WebSocket double: client->server frames arrive via `inbox`, server->client are recorded."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.audio: list[bytes] = []
        self.inbox: asyncio.Queue[dict] = asyncio.Queue()

    async def send_json(self, d: dict) -> None:
        self.sent.append(d)

    async def send_bytes(self, b: bytes) -> None:
        self.audio.append(b)

    async def receive_json(self) -> dict:
        return await self.inbox.get()

    def types(self) -> list[str]:
        return [m.get("type") for m in self.sent]


class FakeSttSession:
    def __init__(self) -> None:
        self.events: asyncio.Queue[dict] = asyncio.Queue()
        self.audio_in: list[str] = []
        self.commits = 0
        self.closed = False
        self.connect_kwargs: dict = {}

    async def send_audio(self, b64: str) -> None:
        self.audio_in.append(b64)

    async def commit(self) -> None:
        self.commits += 1

    async def close(self) -> None:
        self.closed = True


class FakeSttProvider:
    model_id = "stt_test"

    def __init__(self, session: FakeSttSession) -> None:
        self._session = session
        self.connect_kwargs: dict = {}

    async def connect(self, language=None, keyterms=None, *, vad_silence_secs=None, min_speech_ms=50):
        self._session.connect_kwargs = {
            "language": language, "keyterms": keyterms,
            "vad_silence_secs": vad_silence_secs, "min_speech_ms": min_speech_ms,
        }
        return self._session


class FakeTTS:
    model_id = "tts_test"

    def __init__(self) -> None:
        self.spoken: list[str] = []

    async def synthesize(self, text, *, language="ja", gcs_key=None, use_cache=True):
        self.spoken.append(text)
        assert use_cache is False, "tutor must call TTS with use_cache=False (latency fix)"
        return b"MP3:" + text.encode(), False, None


class FakeGraph:
    """astream yields (mode, chunk) like LangGraph multi-mode. Greeting vs. conversation differ so
    we can assert the flow; the conversation reply ends with a question."""

    def __init__(self) -> None:
        self.inputs: list[dict] = []

    async def astream(self, inp, stream_mode=None):
        self.inputs.append(inp)
        if inp.get("_skip_side"):  # greeting turn
            clauses, side = GREETING_CLAUSES, {"kind": "side", **TutorSide().model_dump(), "usage": [4, 2]}
        else:
            clauses = REPLY_CLAUSES
            side = {
                "kind": "side", "corrections": [], "scaffold": None, "new_vocab": [],
                "goal_met": False, "too_hard": False,
                "reply_romaji": "hai, ii desu ne. doko kara kimashita ka?",
                "reply_en": "Nice! Where are you from?",
                "learner_romaji": "watashi wa fadori desu", "learner_en": "I am Fadori",
                "usage": [10, 5],
            }
        for c in clauses:
            yield "custom", {"kind": "clause", "text": c}
        yield "custom", side
        yield "values", {}


class FakeQuota:
    async def pre_check(self, uid, kind):
        return {"remaining_audio_seconds": 500}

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


class _FakeRecapModel:
    async def ainvoke(self, _prompt):
        return {"parsed": ts.RecapOut(wins=["Introduced yourself"], improve=[], tip=""), "raw": None}


def _wire(monkeypatch) -> tuple[ScriptWS, FakeSttSession, FakeTTS, FakeGraph]:
    ws, stt, tts, graph = ScriptWS(), FakeSttSession(), FakeTTS(), FakeGraph()
    monkeypatch.setattr(ts, "get_google_stt_realtime", lambda: FakeSttProvider(stt))
    monkeypatch.setattr(ts, "get_google_tts", lambda: tts)
    monkeypatch.setattr(ts, "get_tutor_graph", lambda: graph)
    monkeypatch.setattr(ts.LLMProvider, "structured", staticmethod(lambda *a, **k: _FakeRecapModel()))
    return ws, stt, tts, graph


# ── the flow ─────────────────────────────────────────────────────────────────────────────────────
async def test_e2e_free_talk_greets_converses_and_recaps(monkeypatch):
    ws, stt, tts, graph = _wire(monkeypatch)
    svc = ts.TutorService(session=FakeSession(), quota=FakeQuota())
    user = SimpleNamespace(id=uuid7())

    run_task = asyncio.create_task(
        svc.run(ws, user=user, scenario_id=None, lesson=None, ui_lang="en",
                mode="open_mic", self_report=None)
    )
    try:
        await asyncio.sleep(0.5)  # greeting turn + its post-greeting cooldown complete

        # The learner taps, speaks, and STT commits a final (the "introduce yourself" turn).
        await ws.inbox.put({"type": "audio", "audio_base64": "QUJD", "duration_ms": 2000})
        await asyncio.sleep(0.05)
        await stt.events.put({"type": "final", "text": LEARNER_UTTERANCE})
        await asyncio.sleep(0.7)  # let the turn run + the 0.4s cooldown clear

        await ws.inbox.put({"type": "end"})  # learner ends the session
        await asyncio.wait_for(run_task, timeout=10)
    finally:
        if not run_task.done():
            run_task.cancel()

    types = ws.types()

    # 1) session opened with the 3-min countdown cap and the STT was pinned to Japanese
    started = next(m for m in ws.sent if m["type"] == "session_started")
    assert started["session_secs"] == svc.settings.tutor_session_secs
    assert stt.connect_kwargs["language"] == "ja"  # pinned — Safari iOS auto-detect mis-reads JA as EN

    # 2) the TUTOR greets FIRST — audio goes out before the learner's first transcribed turn
    assert "audio_start" in types and "learner_final" in types
    assert types.index("audio_start") < types.index("learner_final")

    # 3) the learner turn was transcribed, answered, and backfilled with romaji/English
    lf = next(m for m in ws.sent if m["type"] == "learner_final")
    assert lf["text"] == LEARNER_UTTERANCE
    assert any(m["type"] == "learner_meta" and m.get("en") for m in ws.sent)
    assert stt.audio_in == ["QUJD"]  # tapped mic audio was forwarded to STT

    # 4) the reply KEEPS THE CONVERSATION GOING (ends with a question) — no dead end after はじめまして
    reply_final = [m for m in ws.sent if m["type"] == "tutor_caption" and m.get("is_final")][-1]
    assert "？" in reply_final["text"]

    # 5) free talk is NOT a blank slate — there is always a next topic to pursue (the topics fix)
    assert svc._plan == cap.FREE_TALK_PLAN
    assert svc._goal() is not None

    # 6) the tutor NEVER spoke on its own while the learner was quiet: exactly two tutor turns
    #    (the greeting + the one reply) and one learner turn — no autonomous nudge.
    roles = [h["role"] for h in svc._history]
    assert roles == ["tutor", "learner", "tutor"]
    assert sum(r == "tutor" for r in roles) == 2

    # 7) TTS was driven for every spoken clause, and the session closed cleanly with a recap
    assert tts.spoken, "no clauses were synthesized"
    recap = next(m for m in ws.sent if m["type"] == "recap")
    assert {"wins", "improve", "tip", "minutes", "duration_secs"} <= set(recap)
    assert next(m for m in ws.sent if m["type"] == "session_end")["reason"] == "user"
    assert stt.closed is True


async def test_e2e_coalesces_fragmented_finals_into_one_turn(monkeypatch):
    """VAD can split one breath into several finals; the learner must still get ONE reply, not three."""
    ws, stt, tts, graph = _wire(monkeypatch)
    svc = ts.TutorService(session=FakeSession(), quota=FakeQuota())
    user = SimpleNamespace(id=uuid7())

    run_task = asyncio.create_task(
        svc.run(ws, user=user, scenario_id="combini", lesson=None, ui_lang="en",
                mode="open_mic", self_report=None)
    )
    try:
        await asyncio.sleep(0.5)
        # three finals land almost together (one fragmented utterance)
        for piece in ("すみません、", "みずは", "どこですか？"):
            await stt.events.put({"type": "final", "text": piece})
        await asyncio.sleep(0.7)
        await ws.inbox.put({"type": "end"})
        await asyncio.wait_for(run_task, timeout=10)
    finally:
        if not run_task.done():
            run_task.cancel()

    learner_turns = [h for h in svc._history if h["role"] == "learner"]
    assert len(learner_turns) == 1, "fragmented finals should coalesce into a single learner turn"
    assert learner_turns[0]["text"] == "すみません、 みずは どこですか？"
    # exactly one learner final reached the FE too (not three)
    assert sum(t == "learner_final" for t in ws.types()) == 1


class _SlowReplyGraph:
    """Greeting is instant; the conversation reply STREAMS slowly so the countdown fires mid-reply."""

    async def astream(self, inp, stream_mode=None):
        if inp.get("_skip_side"):  # greeting — fast
            yield "custom", {"kind": "clause", "text": "こんにちは。"}
            yield "custom", {"kind": "side", **TutorSide().model_dump(), "usage": [1, 1]}
            yield "values", {}
            return
        yield "custom", {"kind": "clause", "text": "いいですね。"}
        await asyncio.sleep(1.2)  # the 3-min countdown will elapse while we're here, mid-reply
        yield "custom", {"kind": "clause", "text": "どこからですか。"}
        yield "custom", {
            "kind": "side", "corrections": [], "scaffold": None, "new_vocab": [],
            "goal_met": False, "too_hard": False, "reply_romaji": "", "reply_en": "",
            "learner_romaji": "", "learner_en": "", "usage": [1, 1],
        }
        yield "values", {}


async def test_e2e_countdown_waits_for_inflight_reply(monkeypatch):
    """When the 3-min countdown elapses MID-REPLY, the in-flight reply must FINISH before we end —
    otherwise the turn and the recap raced two writers on the one WebSocket and the UI froze on a
    half-streamed caption (regression). The reply completes, then recap, then session_end:time."""
    ws, stt, tts, _graph = _wire(monkeypatch)
    monkeypatch.setattr(ts, "get_tutor_graph", lambda: _SlowReplyGraph())
    settings = SimpleNamespace(
        tutor_session_secs=0.5, tutor_streak_min_secs=30, default_timezone="UTC", gemini_model="x",
    )
    svc = ts.TutorService(session=FakeSession(), quota=FakeQuota(), settings=settings)
    user = SimpleNamespace(id=uuid7())

    run_task = asyncio.create_task(
        svc.run(ws, user=user, scenario_id=None, lesson=None, ui_lang="en",
                mode="open_mic", self_report=None)
    )
    try:
        await asyncio.sleep(0.45)  # greeting + cooldown done; the 0.5s countdown is now ticking
        await stt.events.put({"type": "final", "text": "こんにちは。"})  # start the SLOW reply
        await asyncio.wait_for(run_task, timeout=10)  # must not hang
    finally:
        if not run_task.done():
            run_task.cancel()

    types = ws.types()
    # the in-flight reply FINISHED (both clauses + audio_end + final caption) despite the countdown
    assert "audio_end" in types
    finals = [m for m in ws.sent if m["type"] == "tutor_caption" and m.get("is_final")]
    assert any("どこからですか" in (m.get("text") or "") for m in finals), "reply was cut off mid-stream"
    # ...and only THEN the recap + session_end(time), in that order (no concurrent-write freeze)
    end = next(m for m in ws.sent if m["type"] == "session_end")
    assert end["reason"] == "time"
    assert "recap" in types and types.index("recap") < types.index("session_end")


@pytest.mark.parametrize("quiet_seconds", [1.0])
async def test_e2e_tutor_stays_silent_when_learner_is_quiet(monkeypatch, quiet_seconds):
    """No autonomous nudge: if the learner says nothing, the tutor greets once and then waits —
    it must not generate any further turn on its own."""
    ws, stt, tts, graph = _wire(monkeypatch)
    svc = ts.TutorService(session=FakeSession(), quota=FakeQuota())
    user = SimpleNamespace(id=uuid7())

    run_task = asyncio.create_task(
        svc.run(ws, user=user, scenario_id=None, lesson=None, ui_lang="en",
                mode="open_mic", self_report=None)
    )
    try:
        await asyncio.sleep(0.5 + quiet_seconds)  # greet, then a stretch of silence
        await ws.inbox.put({"type": "end"})
        await asyncio.wait_for(run_task, timeout=10)
    finally:
        if not run_task.done():
            run_task.cancel()

    # only the greeting turn ran through the graph; no extra invocations while quiet
    assert len(graph.inputs) == 1 and graph.inputs[0].get("_skip_side") is True
    assert [h["role"] for h in svc._history] == ["tutor"]

"""The live tutor relay against a fake model session and a scripted socket — spec 004c.
No network, no database, no model: the fake `LiveSession` replays events we push."""
import asyncio
import json
import uuid
from array import array
from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.providers import gemini_live as gl
from app.schemas.tutor import Correction, TutorSide
from app.services import tutor_instruction as ti
from app.services import tutor_live_service as tls
from app.services.tutor_service import TutorService

USER = SimpleNamespace(id=uuid.uuid4(), role="learner", ui_lang="en")
LOUD = array("h", [8000] * 640).tobytes()   # 40 ms of voice, about -12 dBFS
QUIET = bytes(1280)                          # 40 ms of silence


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class FakeLive:
    def __init__(self):
        self.q: asyncio.Queue = asyncio.Queue()
        self.audio: list[bytes] = []
        self.cues: list[str] = []
        self.notes: list[str] = []
        self.activity: list[str] = []
        self.closed = False

    async def send_audio(self, pcm):
        self.audio.append(pcm)

    async def send_cue(self, text):
        self.cues.append(text)

    async def send_note(self, text):
        self.notes.append(text)

    async def activity_start(self):
        self.activity.append("start")

    async def activity_end(self):
        self.activity.append("end")

    async def events(self):
        while True:
            ev = await self.q.get()
            if ev is None:
                return
            yield ev

    async def close(self):
        self.closed = True

    def emit(self, *events):
        for e in events:
            self.q.put_nowait(e)


class FakeWs:
    def __init__(self):
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.out: list = []

    async def receive(self):
        return await self.inbox.get()

    async def send_json(self, m):
        self.out.append(m)

    async def send_bytes(self, b):
        self.out.append(b)

    def mic(self, data: bytes):
        self.inbox.put_nowait({"type": "websocket.receive", "bytes": data})

    def frame(self, **m):
        self.inbox.put_nowait({"type": "websocket.receive", "text": json.dumps(m)})

    def types(self):
        return [m["type"] if isinstance(m, dict) else "audio" for m in self.out]

    def of(self, kind):
        return [m for m in self.out if isinstance(m, dict) and m["type"] == kind]


class FakeQuota:
    def __init__(self, cap_after: int | None = None):
        self.audio: list[tuple] = []
        self.tokens: list[tuple] = []
        self.checks = 0
        self.cap_after = cap_after

    async def pre_check(self, uid, kind):
        self.checks += 1
        if self.cap_after is not None and self.checks > self.cap_after:
            raise AppError("quota_exceeded", 429, "cap")
        return {"remaining_audio_seconds": 100} if kind == "audio" else {}

    async def record_audio(self, uid, seconds, **kw):
        self.audio.append((seconds, kw.get("operation")))

    async def record_tokens(self, uid, i, o, **kw):
        self.tokens.append((i, o, kw.get("operation")))


def settings(**over):
    base = dict(tutor_live_model="live-model", gemini_model="text-model", default_timezone="Asia/Singapore",
                tutor_live_checkin_secs=50.0, tutor_live_idle_end_secs=50.0, tutor_live_wrapup_secs=0.0,
                tutor_live_meter_secs=50.0, tutor_streak_min_secs=30)
    base.update(over)
    return SimpleNamespace(**base)


@pytest.fixture
def rig(monkeypatch):
    """Start a session; returns handles. Helpers that touch the DB or a model are stubbed."""
    calls = {"activity": [], "side": []}

    async def none(self, *a, **k):
        return []

    async def recap(self, ws, user, session_id):
        await ws.send_json({"type": "recap", "session_id": str(session_id), "wins": [], "improve": [],
                            "tip": "", "corrections": list(self._corrections), "minutes": 1})

    async def activity(self, user, reason):
        calls["activity"].append((reason, [dict(t) for t in self._history]))

    async def streak(self, user):
        return None

    async def side(state, reply):
        calls["side"].append((state["pending_text"], reply))
        return TutorSide(
            corrections=[Correction(original="こんにちは", fixed="こんばんは", note="n", tag="greeting"),
                         Correction(original="fadori", fixed="furansu-jin", note="n", tag="name")],
            reply_romaji="hai", reply_en="yes", learner_romaji="konnichiwa", learner_en="hello",
        ), [7, 3]

    monkeypatch.setattr(TutorService, "_warm_vocab_for", none)
    monkeypatch.setattr(TutorService, "_recent_weak_points", none)
    monkeypatch.setattr(TutorService, "_send_recap", recap)
    monkeypatch.setattr(TutorService, "_record_activity", activity)
    monkeypatch.setattr(TutorService, "_maybe_log_streak", streak)
    monkeypatch.setattr(tls, "_side_channel", side)
    monkeypatch.setattr(tls, "_TICK", 0.01)

    def start(*, session_secs=60, quota=None, connect_error=False, clock=None, **over):
        live, ws, q = FakeLive(), FakeWs(), quota or FakeQuota()

        async def connect(**kw):
            if connect_error:
                raise RuntimeError("no route to model")
            live.config = kw
            return live

        kw = {"clock": clock} if clock else {}
        svc = tls.TutorLiveService(None, q, settings(**over), connect=connect, **kw)
        task = asyncio.create_task(svc.run(ws, user=USER, scenario_id=None, lesson=None, ui_lang="en",
                                           self_report=None, session_secs=session_secs))
        return SimpleNamespace(live=live, ws=ws, quota=q, task=task, calls=calls, svc=svc)

    return start


async def settle(n=6):
    for _ in range(n):
        await asyncio.sleep(0.01)


async def finish(r):
    r.ws.frame(type="end")
    await asyncio.wait_for(r.task, 3)


async def test_ac004c_4_the_tutor_greets_first(rig):
    r = rig()
    await settle()
    assert r.ws.out[0]["type"] == "session_started" and r.ws.out[0]["engine"] == "live"
    assert r.ws.out[0]["session_secs"] == 60
    assert len(r.live.cues) == 1 and r.live.cues[0].startswith(ti.SYSTEM)
    assert "English" in r.live.config["instruction"]
    assert r.live.config["manual_turns"] is True  # the relay decides when the learner is done
    await finish(r)


async def test_ac004c_5_8_with_the_models_turn_taking_all_mic_audio_is_relayed_unless_muted(rig):
    r = rig(tutor_live_turns="model")
    r.ws.mic(b"\x01\x02")
    r.ws.frame(type="mute", on=True)
    r.ws.mic(b"\x03\x04")
    r.ws.frame(type="mute", on=False)
    r.ws.mic(b"\x05\x06")
    await settle()
    assert r.live.audio == [b"\x01\x02", b"\x05\x06"]
    await finish(r)


async def test_ac004c_5_7_an_exchange_produces_captions_audio_and_helpers(rig):
    r = rig()
    r.live.emit(gl.LearnerText("こんに"), gl.LearnerText("ちは"), gl.AudioOut(b"\x00" * 4800),
                gl.TutorText("はい。"), gl.Usage(100, 20), gl.TurnComplete())
    await settle(10)
    kinds = r.ws.types()
    assert kinds.index("stt_partial") < kinds.index("learner_final") < kinds.index("audio_start")
    assert kinds.index("audio_start") < kinds.index("audio") < kinds.index("audio_end")
    assert r.ws.of("stt_partial")[-1]["text"] == "こんにちは"
    assert r.ws.of("learner_final")[0]["text"] == "こんにちは"
    final = [c for c in r.ws.of("tutor_caption") if c["is_final"]][0]
    assert final["text"] == "はい。" and final["turn_id"] == r.ws.of("audio_start")[0]["turn_id"]
    # helpers arrive beside the conversation, from the side analysis
    assert r.ws.of("tutor_meta")[0]["reply_romaji"] == "hai"
    assert r.ws.of("learner_meta")[0]["en"] == "hello"
    assert [c["fixed"] for c in r.ws.of("correction")] == ["こんばんは"]  # the name "correction" is dropped
    assert r.calls["side"] == [("こんにちは", "はい。")]
    await finish(r)
    reason, history = r.calls["activity"][0]
    assert [(t["role"], t["text"]) for t in history] == [("learner", "こんにちは"), ("tutor", "はい。")]
    assert (100, 20, "tutor_live") in r.quota.tokens and (7, 3, "tutor_side") in r.quota.tokens


async def test_ac004c_6_barge_in_cuts_the_transcript_where_playback_stopped(rig):
    r = rig()
    r.live.emit(gl.AudioOut(b"\x00" * gl.OUT_RATE * 2 * 4), gl.TutorText("そうですか。いいですね。しゅみは なんですか。"),
                gl.Interrupted())
    await settle()
    assert "interrupted" in r.ws.types()
    turn_id = r.ws.of("audio_start")[0]["turn_id"]
    r.ws.frame(type="playback", turn_id=turn_id, played_ms=1300, ended=False)
    await settle()
    assert r.live.notes and "«そうですか。»" in r.live.notes[0]
    assert r.calls["side"] == []  # no chips for a line the learner cut off
    await finish(r)
    _, history = r.calls["activity"][0]
    assert history == [{**history[0], "role": "tutor", "text": "そうですか。", "interrupted": True}]


async def test_ac004c_9_silence_gets_one_check_in_then_the_session_ends(rig):
    r = rig(tutor_live_checkin_secs=0.08, tutor_live_idle_end_secs=0.08)
    r.live.emit(gl.AudioOut(b"\x00" * 480), gl.TutorText("おなまえは？"), gl.TurnComplete())
    await settle()
    first = r.ws.of("audio_start")[0]["turn_id"]
    r.ws.frame(type="playback", turn_id=first, played_ms=10, ended=True)
    await asyncio.sleep(0.2)
    assert len(r.live.cues) == 2 and "quiet" in r.live.cues[1]  # greeting, then ONE check-in
    r.live.emit(gl.AudioOut(b"\x00" * 480), gl.TutorText("Are you there?"), gl.TurnComplete())
    await settle()
    second = r.ws.of("audio_start")[1]["turn_id"]
    r.ws.frame(type="playback", turn_id=second, played_ms=10, ended=True)
    await asyncio.wait_for(r.task, 3)
    assert len(r.live.cues) == 2
    assert r.ws.types()[-2:] == ["recap", "session_end"] and r.ws.out[-1]["reason"] == "idle"


async def test_ac004c_9_speaking_resets_the_silence_timer(rig):
    r = rig(tutor_live_checkin_secs=0.1, tutor_live_idle_end_secs=0.1)
    r.live.emit(gl.AudioOut(b"\x00" * 480), gl.TutorText("おなまえは？"), gl.TurnComplete())
    await settle()
    r.ws.frame(type="playback", turn_id=r.ws.of("audio_start")[0]["turn_id"], played_ms=10, ended=True)
    await asyncio.sleep(0.05)
    r.live.emit(gl.LearnerText("ブディです"))
    await asyncio.sleep(0.2)
    assert len(r.live.cues) == 1  # no check-in while the learner is talking
    await finish(r)


async def test_ac004c_10_countdown_cues_a_wrap_up_then_ends(rig):
    r = rig(session_secs=0.3, tutor_live_wrapup_secs=0.2)
    await asyncio.wait_for(r.task, 3)
    assert any("ends in a few seconds" in c for c in r.live.cues)
    assert r.ws.out[-1] == {"type": "session_end", "reason": "time"}
    assert r.live.closed


async def test_ac004c_11_usage_is_metered_and_a_cap_ends_the_session(rig):
    r = rig(quota=FakeQuota(cap_after=2), tutor_live_meter_secs=0.05)
    await asyncio.wait_for(r.task, 3)
    assert r.ws.of("quota_exceeded") and r.ws.out[-1]["reason"] == "quota"
    assert "recap" in r.ws.types()
    assert all(op == "tutor_live" for _, op in r.quota.audio)
    r.ws.mic(b"\x01")  # nothing is relayed after the end
    await settle()
    assert r.live.audio == []


async def test_ac004c_12_end_writes_recap_activity_and_closes_the_model(rig):
    r = rig()
    await settle()
    await finish(r)
    assert r.ws.types()[-2:] == ["recap", "session_end"] and r.ws.out[-1]["reason"] == "user"
    assert r.calls["activity"][0][0] == "user" and r.live.closed


async def test_browser_disconnect_closes_the_model_without_sending_more(rig):
    r = rig()
    await settle()
    r.ws.inbox.put_nowait({"type": "websocket.disconnect"})
    await asyncio.wait_for(r.task, 3)
    assert r.live.closed and r.calls["activity"][0][0] == "disconnect"
    assert "recap" not in r.ws.types()


async def test_ac004c_13_model_unreachable_reports_live_unavailable(rig):
    r = rig(connect_error=True)
    await asyncio.wait_for(r.task, 3)
    assert r.ws.out == [{"type": "error", "code": "live_unavailable",
                         "message": "The live tutor is unavailable right now."}]


async def test_hint_is_a_spoken_cue(rig):
    r = rig()
    r.ws.frame(type="hint")
    await settle()
    assert len(r.live.cues) == 2 and "don't know what to say" in r.live.cues[1]
    await finish(r)


async def test_noise_is_not_a_learner_turn(rig):
    r = rig()
    r.live.emit(gl.LearnerText("あ"), gl.AudioOut(b"\x00" * 480), gl.TutorText("はい。"), gl.TurnComplete())
    await settle()
    assert r.ws.of("learner_final") == []
    await finish(r)



# ── our own turn-taking (owner feedback 2026-11-17: "when I stop to think, the AI carries on") ──
async def frames(r, clock, secs, frame):
    for _ in range(round(secs / 0.04)):
        clock.t += 0.04
        r.ws.mic(frame)
        await asyncio.sleep(0)
        await asyncio.sleep(0)


async def test_owner_case_a_thinking_pause_stays_one_turn(rig):
    clock = Clock()
    r = rig(clock=clock)
    await settle()
    await frames(r, clock, 0.5, QUIET)
    await frames(r, clock, 0.5, LOUD)       # 「はい……」
    await frames(r, clock, 2.2, QUIET)      # thinking
    await frames(r, clock, 1.5, LOUD)       # 「……わたしは がくせいです」
    assert r.live.activity == ["start"]     # still the learner's turn
    await frames(r, clock, 2.0, QUIET)
    assert r.live.activity == ["start", "end"]
    states = [m["state"] for m in r.ws.of("turn_state")]
    assert "pausing" in states and states[-1] == "thinking"
    # only the turn's audio reached the model: 400 ms of pre-roll + voice + the in-turn silence
    assert LOUD in r.live.audio and len(r.live.audio) < round((0.5 + 0.5 + 2.2 + 1.5 + 2.0) / 0.04)
    await finish(r)


async def test_a_listening_sound_over_the_tutor_does_not_interrupt_it(rig):
    clock = Clock()
    r = rig(clock=clock)
    await settle()
    r.live.emit(gl.AudioOut(b"\x00" * 48000), gl.TutorText("きょうは"))
    await settle()
    await frames(r, clock, 0.3, LOUD)       # 「はい」 while the tutor talks
    await frames(r, clock, 0.3, QUIET)
    assert r.live.activity == []
    await frames(r, clock, 0.6, LOUD)       # actually talking over it
    assert r.live.activity == ["start"]     # → the model is interrupted by the provider
    await finish(r)


async def test_a_late_transcript_is_recorded_before_the_reply(rig):
    clock = Clock()
    r = rig(clock=clock)
    await settle()
    await frames(r, clock, 1.5, LOUD)
    await frames(r, clock, 2.0, QUIET)
    assert r.live.activity == ["start", "end"]
    r.live.emit(gl.AudioOut(b"\x00" * 480), gl.TutorText("はい。"), gl.LearnerText("わたしは"),
                gl.LearnerText("がくせいです"), gl.TurnComplete())
    await settle(10)
    assert r.ws.of("learner_final")[0]["text"] == "わたしはがくせいです"
    assert r.calls["side"] == [("わたしはがくせいです", "はい。")]
    await finish(r)
    _, history = r.calls["activity"][0]
    assert [t["role"] for t in history] == ["learner", "tutor"]


async def test_muting_mid_sentence_ends_the_turn(rig):
    clock = Clock()
    r = rig(clock=clock)
    await settle()
    await frames(r, clock, 1.0, LOUD)
    r.ws.frame(type="mute", on=True)
    await settle()
    assert r.live.activity == ["start", "end"]
    await finish(r)

"""AI Tutor, live engine (spec 004c, ADR-020): a relay between the learner's browser and a
Gemini Live session.

The model hears and speaks; this service is everything around it. It is the only place that
authenticates (the route did), meters, enforces time and quota, steers the tutor, and records
what was said. Design: docs/specs/004-tutor-duplex-voice/design-option-b.md.

Three rules shape the code:

* **One writer.** Every frame to the browser goes through one queue and one task. (The classic
  engine once froze because two coroutines wrote to the same socket.)
* **One task touches the database.** The ticker meters usage and checks caps; teardown writes
  the rest. Side analysis runs beside the conversation and never touches the session.
* **The browser is the clock for what was heard.** The model sends audio about ten times faster
  than real time, so after an interruption the transcript is cut at the played position the
  browser reports, and the model is told where it was cut off.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, cast

from fastapi import WebSocket, WebSocketDisconnect

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.base import uuid7
from app.providers import gemini_live as gl
from app.schemas.tutor import Level
from app.services import tutor_instruction as ti
from app.services.quota_service import QuotaService
from app.services.tutor_capability import plan_for
from app.services.tutor_graph import _side_channel
from app.services.tutor_service import TutorService, _greeting_word
from app.services.tutor_turns import TurnTaker, frame_db
from app.utils.time import resolve_tz

log = logging.getLogger(__name__)

Connect = Callable[..., Awaitable[gl.LiveSession]]
_TICK = 0.25  # seconds between checks of the countdown and the silence timers
_MIN_LEARNER_CHARS = 2  # shorter than this is noise, not a turn


def _iso() -> str:
    return datetime.now(UTC).isoformat()


class _Out:
    """The single outbound path. Also quacks like a WebSocket for the helpers we reuse."""

    def __init__(self) -> None:
        self.q: asyncio.Queue[dict | bytes | None] = asyncio.Queue()

    async def send_json(self, msg: dict) -> None:
        self.q.put_nowait(msg)

    def json(self, **msg: Any) -> None:
        self.q.put_nowait(msg)

    def audio(self, data: bytes) -> None:
        self.q.put_nowait(data)

    def close(self) -> None:
        self.q.put_nowait(None)


class TutorLiveService:
    def __init__(self, session, quota: QuotaService, settings: Settings | None = None,
                 connect: Connect = gl.connect_live, clock: Callable[[], float] = time.monotonic):
        self.session = session
        self.quota = quota
        self.settings = settings or get_settings()
        self._connect = connect
        self._now = clock

    async def run(self, ws: WebSocket, *, user, scenario_id: str | None, lesson: int | None,
                  ui_lang: str, self_report: str | None, session_secs: int,
                  save_transcript: bool = False) -> None:
        s = self.settings
        self._ui_lang = ui_lang if ui_lang in ("id", "en") else "en"
        self._level: Level = (
            cast(Level, self_report) if self_report in ("beginner", "developing", "confident") else "beginner"
        )
        self._session_secs = session_secs
        # Who ends the learner's turn: the relay (waits through thinking pauses) or the model.
        self._ours = getattr(s, "tutor_live_turns", "ours") != "model"
        self._turns = TurnTaker(self._level)
        self._preroll: deque[bytes] = deque(maxlen=10)  # 400 ms kept so a turn starts with its first syllable
        self._late_learner = ""  # the learner's words that arrive after the tutor began answering
        self._started = self._now()
        self._stop = asyncio.Event()
        self._reason = "user"
        self._muted = False
        self._out = _Out()

        # The classic service's helpers (warm vocabulary, weak points, recap, activity row, streak)
        # are reused by composition; they read these attributes. Lifting them into their own
        # module is follow-up work (plan, risk 4).
        h = self._h = TutorService(self.session, self.quota, s)
        h._started_at = datetime.now(UTC)
        h._ui_lang, h._scenario, h._lesson, h._level = self._ui_lang, scenario_id, lesson, self._level
        h._history, h._corrections = [], []
        h._session_audio, h._streak_logged, h._activity, h._streak_task = 0, False, None, None
        h._session_id = uuid7()
        h._warm_grammar = []
        h._plan, h._plan_idx = plan_for(scenario_id, []), 0
        vocab = await h._warm_vocab_for(lesson)
        weak = await h._recent_weak_points(user.id)
        tz_name = None
        with contextlib.suppress(Exception):
            from app.repositories.user_repo import UserRepo

            row = await UserRepo(self.session).get_by_id(user.id)
            tz_name = row.timezone if row else None

        try:
            live = await self._connect(
                instruction=ti.build_instruction(
                    ui_lang=self._ui_lang, level=self._level, goals=list(h._plan), weak=weak, vocab=vocab
                ),
                silence_ms=ti.silence_ms(self._level),
                manual_turns=self._ours,
            )
        except Exception:  # noqa: BLE001 — the learner can fall back to the classic engine
            log.warning("live tutor unavailable", exc_info=True)
            await ws.send_json({"type": "error", "code": "live_unavailable",
                                "message": "The live tutor is unavailable right now."})
            return
        self._live = live

        # ── conversation state ──
        self._learner_buf = ""            # transcript of the learner's current line
        self._tutor_buf = ""              # transcript of the tutor's current line
        self._turn_id: str | None = None  # the tutor line being sent, if any
        self._turn_ms = 0.0               # audio sent for that line
        self._lines: dict[str, dict] = {}  # tutor turn_id → {"text", "ms", "cut"} until playback ends
        self._last_learner = ""           # the learner line the current tutor line answers
        self._usage = (0, 0)              # latest (prompt, response) tokens reported this turn
        self._ledger: list[tuple[int, int, str]] = []  # token records waiting for the ticker
        self._side_tasks: set[asyncio.Task] = set()
        self._quiet_since: float | None = None  # tutor finished playing and nobody is speaking
        self._checked_in = False
        self._wrapped = False
        self._metered = 0                 # whole seconds of this session already recorded

        self._out.json(type="session_started", session_id=str(h._session_id), engine="live",
                       level=self._level, session_secs=session_secs, transcript=[])
        self._state("speaking")
        hour = datetime.now(resolve_tz(tz_name, s.default_timezone)).hour
        await live.send_cue(ti.greeting_cue(_greeting_word(hour)))

        tasks = [
            asyncio.create_task(self._writer(ws)),
            asyncio.create_task(self._pump_client(ws)),
            asyncio.create_task(self._pump_live()),
            asyncio.create_task(self._ticker(user)),
        ]
        try:
            await self._stop.wait()
        finally:
            for t in tasks[1:]:
                t.cancel()
            await asyncio.gather(*tasks[1:], return_exceptions=True)
            await self._teardown(user)
            self._out.close()
            with contextlib.suppress(Exception):
                await asyncio.wait_for(tasks[0], 5)

    # ── plumbing ─────────────────────────────────────────────────────────────────────────────
    def _end(self, reason: str) -> None:
        if not self._stop.is_set():
            self._reason = reason
            self._stop.set()

    def _state(self, state: str) -> None:
        self._out.json(type="turn_state", state=state)

    async def _writer(self, ws: WebSocket) -> None:
        while True:
            item = await self._out.q.get()
            if item is None:
                return
            try:
                if isinstance(item, bytes):
                    await ws.send_bytes(item)
                else:
                    await ws.send_json(item)
            except Exception:  # noqa: BLE001 — the browser went away
                self._end("disconnect")
                return

    async def _pump_client(self, ws: WebSocket) -> None:
        try:
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                data = msg.get("bytes")
                if data is not None:
                    if not self._muted:
                        await self._on_mic(data)
                    continue
                text = msg.get("text")
                if not text:
                    continue
                try:
                    frame = json.loads(text)
                except ValueError:
                    continue
                await self._on_client(frame)
        except WebSocketDisconnect:
            pass
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.warning("live tutor client pump failed", exc_info=True)
        self._end("disconnect")

    def _tutor_audible(self) -> bool:
        """The model is sending a line, or the browser has not finished playing one."""
        return self._turn_id is not None or any(not line["cut"] for line in self._lines.values())

    async def _on_mic(self, data: bytes) -> None:
        """One mic frame. With our own turn-taking, audio reaches the model only inside a
        learner turn (which also means no room noise or echo is billed or heard between turns)."""
        if not self._ours:
            await self._live.send_audio(data)
            return
        was_open = self._turns.open
        if not was_open:
            self._preroll.append(data)
        for action in self._turns.frame(frame_db(data), self._now(), tutor_audible=self._tutor_audible()):
            await self._turn_action(action)
        if was_open and self._turns.open:
            await self._live.send_audio(data)
        elif was_open:  # this frame closed the turn; it was silence, nothing to send
            pass

    async def _turn_action(self, action: str) -> None:
        if action == "open":
            await self._live.activity_start()
            for frame in self._preroll:  # includes the frame that opened the turn
                await self._live.send_audio(frame)
            self._preroll.clear()
            self._quiet_since, self._checked_in = None, False
            self._state("learner_speaking")
        elif action == "pause":
            self._state("pausing")  # the UI says "take your time"
        elif action == "resume":
            self._state("learner_speaking")
        elif action == "close":
            await self._live.activity_end()
            self._state("thinking")

    async def _on_client(self, f: dict) -> None:
        kind = f.get("type")
        if kind == "end":
            self._end("user")
        elif kind == "mute":
            self._muted = bool(f.get("on"))
            if self._muted and self._ours and self._turns.close_now():
                await self._turn_action("close")  # muting ends what they were saying
        elif kind == "hint":
            self._quiet_since = None
            await self._live.send_cue(ti.hint_cue(self._ui_lang))
        elif kind == "playback":
            await self._on_playback(str(f.get("turn_id") or ""), float(f.get("played_ms") or 0),
                                    bool(f.get("ended")))

    async def _on_playback(self, turn_id: str, played_ms: float, ended: bool) -> None:
        """The browser reports how much of a tutor line it actually played."""
        line = self._lines.get(turn_id)
        if line and line.get("cut"):
            heard = ti.truncate_heard(line["text"], played_ms, line["ms"])
            for turn in self._h._history:
                if turn.get("turn_id") == turn_id:
                    turn["text"], turn["interrupted"] = heard, True
            with contextlib.suppress(Exception):
                await self._live.send_note(ti.cut_off_note(heard))
            self._lines.pop(turn_id, None)
            return
        if ended:
            self._lines.pop(turn_id, None)
            if not self._learner_buf and self._turn_id is None:
                self._quiet_since = self._now()  # the tutor finished and nobody is speaking
                self._state("listening")

    # ── the model's side ─────────────────────────────────────────────────────────────────────
    async def _pump_live(self) -> None:
        try:
            async for ev in self._live.events():
                if isinstance(ev, gl.AudioOut):
                    self._begin_tutor_line()
                    self._turn_ms += len(ev.data) / 2 / gl.OUT_RATE * 1000
                    self._out.audio(ev.data)
                elif isinstance(ev, gl.TutorText):
                    self._begin_tutor_line()
                    self._tutor_buf += ev.text
                    self._out.json(type="tutor_caption", turn_id=self._turn_id, delta=ev.text, is_final=False)
                elif isinstance(ev, gl.LearnerText):
                    if self._ours and self._turn_id is not None and not self._turns.open:
                        # With our own turn-taking the transcript arrives after the turn closed,
                        # sometimes after the reply began: it belongs to that reply.
                        self._late_learner += ev.text
                        continue
                    if not self._learner_buf and not self._ours:
                        self._state("learner_speaking")
                    self._learner_buf += ev.text
                    self._quiet_since, self._checked_in = None, False
                    self._out.json(type="stt_partial", text=ti.clean_transcript(self._learner_buf))
                elif isinstance(ev, gl.Interrupted):
                    self._finish_tutor_line(cut=True)
                    self._out.json(type="interrupted")
                elif isinstance(ev, gl.TurnComplete):
                    self._finish_tutor_line(cut=False)
                elif isinstance(ev, gl.Usage):
                    self._usage = (ev.prompt_tokens, ev.response_tokens)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.warning("live tutor model stream failed", exc_info=True)
        self._end("error")

    def _begin_tutor_line(self) -> None:
        if self._turn_id is not None:
            return
        learner = ti.clean_transcript(self._learner_buf)
        self._learner_buf = ""
        self._last_learner = ""
        if len(learner) >= _MIN_LEARNER_CHARS:
            lid = str(uuid7())
            self._h._history.append({"turn_id": lid, "role": "learner", "text": learner, "ts": _iso()})
            self._out.json(type="learner_final", turn_id=lid, text=learner, furigana=learner)
            self._last_learner, self._last_learner_id = learner, lid
        self._turn_id, self._tutor_buf, self._turn_ms = str(uuid7()), "", 0.0
        self._quiet_since = None
        self._out.json(type="audio_start", turn_id=self._turn_id)
        self._state("speaking")

    def _finish_tutor_line(self, *, cut: bool) -> None:
        turn_id = self._turn_id
        if turn_id is None:
            return
        text = ti.clean_transcript(self._tutor_buf)
        self._turn_id = None
        late = ti.clean_transcript(self._late_learner)
        self._late_learner = ""
        if late and not self._last_learner and len(late) >= _MIN_LEARNER_CHARS:
            lid = str(uuid7())
            self._h._history.append({"turn_id": lid, "role": "learner", "text": late, "ts": _iso()})
            self._out.json(type="learner_final", turn_id=lid, text=late, furigana=late)
            self._last_learner, self._last_learner_id = late, lid
        self._out.json(type="audio_end", turn_id=turn_id)
        self._out.json(type="tutor_caption", turn_id=turn_id, delta="", text=text, is_final=True)
        if text:
            self._h._history.append({"turn_id": turn_id, "role": "tutor", "text": text, "ts": _iso()})
        # Kept until the browser says how much it played (see _on_playback).
        self._lines[turn_id] = {"text": text, "ms": self._turn_ms, "cut": cut}
        if any(self._usage):
            self._ledger.append((self._usage[0], self._usage[1], "tutor_live"))
            self._usage = (0, 0)
        if not cut and text:
            task = asyncio.create_task(self._side(turn_id, self._last_learner, text,
                                                  getattr(self, "_last_learner_id", None)))
            self._side_tasks.add(task)
            task.add_done_callback(self._side_tasks.discard)

    async def _side(self, turn_id: str, learner: str, reply: str, learner_id: str | None) -> None:
        """Chips and helpers for one exchange — beside the conversation, never on its path."""
        # The exchange before this one, so the chips read in context; no lesson goal — the live
        # tutor follows the learner, and a goal here produced off-topic "you can say…" hints.
        before = [t for t in self._h._history if t.get("turn_id") not in (turn_id, learner_id)]
        state = {"ui_lang": self._ui_lang, "pending_text": learner or "(the tutor spoke first)",
                 "_goal": None, "history": before}
        side, usage = await _side_channel(state, reply)  # type: ignore[arg-type]
        if any(usage):
            self._ledger.append((usage[0], usage[1], "tutor_side"))
        self._out.json(type="tutor_meta", turn_id=turn_id, reply_romaji=side.reply_romaji or None,
                       reply_en=side.reply_en or None)
        if not learner:
            return
        if learner_id:
            self._out.json(type="learner_meta", turn_id=learner_id, romaji=side.learner_romaji or None,
                           en=side.learner_en or None)
        d = side.model_dump()
        # Only corrections about Japanese the learner really said reach the screen and the recap.
        d["corrections"] = ti.usable_corrections(d.get("corrections") or [], learner)
        for c in d["corrections"]:
            self._h._corrections.append(c)
        await self._h._emit_side(self._out, d)
        if side.goal_met and self._h._plan_idx < len(self._h._plan):
            self._h._plan_idx += 1

    # ── time, silence, money ─────────────────────────────────────────────────────────────────
    async def _ticker(self, user) -> None:
        s = self.settings
        next_meter = self._started + s.tutor_live_meter_secs
        try:
            while not self._stop.is_set():
                await asyncio.sleep(_TICK)
                now = self._now()
                if self._ours and not self._muted:
                    for action in self._turns.tick(now):  # frames stopped arriving mid-turn
                        await self._turn_action(action)
                left = self._session_secs - (now - self._started)
                if left <= 0:
                    return self._end("time")
                if not self._wrapped and left <= s.tutor_live_wrapup_secs:
                    self._wrapped = True
                    self._quiet_since = None
                    with contextlib.suppress(Exception):
                        await self._live.send_cue(ti.wrapup_cue(self._ui_lang))
                elif self._quiet_since is not None and not self._wrapped:
                    quiet = now - self._quiet_since
                    if not self._checked_in and quiet >= s.tutor_live_checkin_secs:
                        self._checked_in, self._quiet_since = True, None
                        self._state("check_in")
                        await self._live.send_cue(ti.checkin_cue(self._ui_lang))
                    elif self._checked_in and quiet >= s.tutor_live_idle_end_secs:
                        return self._end("idle")
                if now >= next_meter:
                    next_meter = now + s.tutor_live_meter_secs
                    if not await self._meter(user):
                        return self._end("quota")
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            log.warning("live tutor ticker failed", exc_info=True)
            self._end("error")

    async def _meter(self, user) -> bool:
        """Record usage since the last call and check the caps. False → a cap was reached."""
        s = self.settings
        elapsed = int(self._now() - self._started)
        secs, self._metered = elapsed - self._metered, elapsed
        if secs > 0:
            self._h._session_audio += secs
            with contextlib.suppress(Exception):
                await self.quota.record_audio(user.id, secs, operation="tutor_live",
                                              model=s.tutor_live_model, meta={"engine": "live"})
        ledger, self._ledger = self._ledger, []
        for tin, tout, op in ledger:
            model = s.tutor_live_model if op == "tutor_live" else s.gemini_model
            with contextlib.suppress(Exception):
                await self.quota.record_tokens(user.id, tin, tout, operation=op, model=model)
        with contextlib.suppress(Exception):
            await self._h._maybe_log_streak(user)
        for kind in ("audio", "tokens"):
            try:
                res = await self.quota.pre_check(user.id, kind)
            except AppError:
                self._out.json(type="quota_exceeded", kind=kind)
                return False
            if kind == "audio" and res.get("remaining_audio_seconds") is not None:
                self._out.json(type="quota", remaining_audio_seconds=res["remaining_audio_seconds"])
        return True

    async def _teardown(self, user) -> None:
        with contextlib.suppress(Exception):
            await self._live.close()
        for t in list(self._side_tasks):
            t.cancel()
        with contextlib.suppress(Exception):
            await self._meter(user)  # usage up to this second
        reason = self._reason
        if reason != "disconnect":
            with contextlib.suppress(Exception):
                await self._h._send_recap(self._out, user, self._h._session_id)
        with contextlib.suppress(Exception):
            await self._h._record_activity(user, reason)
        task = self._h._streak_task
        if task is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(task, 5)
        if reason != "disconnect":
            self._out.json(type="session_end", reason=reason)

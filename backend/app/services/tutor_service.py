"""AI Tutor orchestration (F1, doc 48).

Full-duplex realtime loop: ONE continuous Google STT session feeds silence-committed learner
utterances to our agent graph (doc 47); each clause it streams is synthesized and sent as it
emerges, so the learner hears a talking tutor, not a request/response box. The learner can cut the
tutor off mid-sentence (barge-in) by voice or a client hint; the in-flight turn is cancelled and
the tutor's memory is truncated to what was actually spoken. Audio + tokens are metered; a recap
closes the session. Keys never reach the browser (ADR-004); Google Cloud is STT/TTS only (ADR-019).

The agent graph is pure-per-turn — THIS service owns the evolving session state (level with
hysteresis, director plan, in-memory history, live capability signals) so barge-in truncation and
adaptation stay simple.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import UTC, datetime
from typing import Any, cast

from fastapi import WebSocket, WebSocketDisconnect

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.base import uuid7
from app.models import ActivitySession
from app.providers.google_stt import get_google_stt_realtime
from app.providers.google_tts import get_google_tts
from app.providers.llm import LLMProvider, usage_from_raw
from app.prompts import render
from app.schemas.tutor import Level, LiveSignal, RecapOut
from app.services.quota_service import QuotaService
from app.services.tutor_capability import (
    _LEVELS,
    Profile,
    commit_level,
    ja_ratio,
    placement_from,
    plan_for,
    resolve_level,
)
from app.services.tutor_graph import get_tutor_graph
from app.utils.japanese import to_spoken
from app.utils.time import resolve_tz

log = logging.getLogger(__name__)

# End-of-turn silence window by level (doc 48 §5.1). Generous on purpose: the tutor is HALF-DUPLEX
# (mic is muted while it speaks, §_busy), so there is no rush — give the learner plenty of room to
# finish a thought (and to think mid-sentence) without being cut off or split into many turns.
_VAD_BY_LEVEL: dict[Level, float] = {"beginner": 3.0, "developing": 2.4, "confident": 1.8}
# Speech-onset gate for conversation: ignore breaths/clicks/short noises so they don't break a turn
# (kanji recall keeps the provider default of 50ms; a flowing conversation wants it much higher).
_MIN_SPEECH_MS = 350
# A "final" this short is almost always noise/an "あ"/a click — don't start a turn on it.
_MIN_FINAL_CHARS = 2
# The tutor NEVER prompts on its own when the learner is quiet (no auto-nudge) — it only replies to
# what the learner says. The one exception is learner-initiated: tapping "don't know what to say?".
_HINT = "\x00hint"
# A Japanese instruction in the learner slot to make the tutor open the conversation — VERY simply,
# with a greeting that matches the learner's LOCAL time of day ({greeting}).
_GREET_SEED = "（レッスンの最初です。とても簡単な日本語で、ゆっくり挨拶してください。今の時間に合う挨拶「{greeting}」で始めてください。それから、やさしい質問を一つだけしてください。）"


def _greeting_word(hour: int) -> str:
    """Time-of-day greeting for the learner's local hour."""
    if 4 <= hour < 11:
        return "おはようございます"
    if 11 <= hour < 18:
        return "こんにちは"
    return "こんばんは"  # evening / night


# Learner tapped "don't know what to say?" — give one easy phrase they could say next (context-aware,
# never re-asking something already answered). This is the ONLY tutor-initiated turn, and only on tap.
_HINT_SEED = "（学習者が「何と言えばいいか分からない」と助けを求めています。これまでの会話を見て、すでに答えたことは聞き直さず、今の話題で言える短い一文を一つ、日本語でやさしく教えてあげてください。）"


def _iso() -> str:
    return datetime.now(UTC).isoformat()


class TutorService:
    def __init__(self, session, quota: QuotaService, settings: Settings | None = None):
        self.session = session
        self.quota = quota
        self.settings = settings or get_settings()
        self.graph: Any = None

    # ── lifecycle ────────────────────────────────────────────────────────────────────────────
    async def run(
        self,
        ws: WebSocket,
        *,
        user,
        scenario_id: str | None,
        lesson: int | None,
        ui_lang: str,
        mode: str,
        self_report: str | None,
        save_transcript: bool = False,
    ) -> None:
        self.graph = get_tutor_graph()
        self._started_at = datetime.now(UTC)
        self._had_activity = False
        self._session_audio = 0          # STT + TTS seconds spent this session
        self._audio_ms_in = 0            # mic ms since the last committed turn (STT metering)
        self._paused = False
        self._busy = False               # a turn is thinking/speaking → mic muted (half-duplex)
        self._quota_blocked: str | None = None  # "audio"|"tokens" once a daily cap is hit mid-session
        self._disconnected = False
        self._cap_hit = False
        self._end_reason = "user"
        self._stop = asyncio.Event()
        self._finals: asyncio.Queue[str] = asyncio.Queue()
        self._turn_task: asyncio.Task | None = None
        self._spoken_through: list[str] = []
        self._history: list[dict] = []
        self._corrections: list[dict] = []
        self._pending = {"cand": None, "n": 0}
        self._acc = {"turns": 0, "len_total": 0, "ja_total": 0.0, "corr_total": 0, "stall_total": 0}
        self._ui_lang = ui_lang if ui_lang in ("id", "en") else "en"
        self._scenario = scenario_id
        self._lesson = lesson
        self._warm_grammar: list[str] = []
        self._warm_examples: list[str] = []
        self._weak: list[str] = []
        self._warmup_task: asyncio.Task | None = None  # bg LLM curation of personalized vocab
        self._streak_logged = False  # logged the qualifying ≥30s activity row + fired the popup
        self._activity: ActivitySession | None = None
        self._streak_task: asyncio.Task | None = None  # fire-and-forget 🔥 popup (off the turn path)

        # Profile + cold-start placement (doc 47 §4.1). kanji-card count is our kanji_known proxy.
        kanji_known = 0
        tz_name: str | None = None
        with contextlib.suppress(Exception):
            from app.repositories.srs_repo import SrsRepo
            from app.repositories.user_repo import UserRepo

            kanji_known = await SrsRepo(self.session).deck_size(user.id, card_type="kanji")
            user_row = await UserRepo(self.session).get_by_id(user.id)
            tz_name = user_row.timezone if user_row else None
        self._profile = Profile(kanji_known=kanji_known, is_new=(kanji_known == 0))
        self._warm_vocab = await self._warm_vocab_for(lesson)
        # Cross-session improvement: target the themes the learner got wrong recently (doc 47 §4).
        self._weak = await self._recent_weak_points(user.id)
        sr: Level | None = cast(Level, self_report) if self_report in ("beginner", "developing", "confident") else None
        self._placement = placement_from(self._profile, sr)
        # OPEN BASIC for everyone. This is a companion for non-Japanese learners — start at square
        # one (around N5) regardless of how many kanji they can read; reading ≠ speaking. Only an
        # explicit self-report opens higher, and the register stays capped at N4 either way (§4.3).
        # Live signals (resolve_level in _apply_capability) still nudge the level up slowly.
        self._level = sr or "beginner"
        self._plan = plan_for(scenario_id, self._warm_grammar)
        self._plan_idx = 0
        # Personalize the session vocab/examples via one cheap LLM call IN THE BACKGROUND (own
        # session) — the heuristic warm vocab above carries the first turn(s); later turns pick up
        # the curated set, so a fluent learner gets fresh material without slowing the greeting.
        self._warmup_task = asyncio.create_task(self._personalize_warm_bg(user.id, lesson))

        session_id = uuid7()
        self._session_id = session_id  # reused as the sessions-row id so history is retrievable
        provider = get_google_stt_realtime()
        if provider is None:
            await self._err(ws, "upstream_unavailable", "STT not configured")
            return
        self._stt_model = provider.model_id
        tts = get_google_tts()
        vad = _VAD_BY_LEVEL.get(self._level, 1.8)
        stt = await provider.connect(
            language="ja",  # fixed to Japanese — short EN/ID code-switch phrases still come through
            # correctly with a language hint; language=None (auto-detect) failed on Safari iOS where
            # the browser audio pipeline fools the detector → romaji ("Konnichiwa. Good morning.") or
            # nonsense ("Damian") for Japanese speech. Confirmed in prod DB.
            keyterms=(self._warm_vocab or [])[:30],
            vad_silence_secs=vad, min_speech_ms=_MIN_SPEECH_MS,
        )
        await ws.send_json(
            {
                "type": "session_started",
                "session_id": str(session_id),
                "level": self._level,
                "session_secs": self.settings.tutor_session_secs,  # 3-min countdown cap
                "transcript": [],
            }
        )

        # Start the pumps, then let the tutor speak first (director step 0). `_busy` stays True
        # through the greeting + a short cooldown so any of the greeting the client mic echoed back
        # is dropped instead of being transcribed as a phantom learner turn.
        self._busy = True
        ct = asyncio.create_task(self._pump_client(ws, stt))
        et = asyncio.create_task(self._pump_events(ws, stt))
        proc = asyncio.create_task(self._process_finals(ws, tts, user))
        local_hour = datetime.now(resolve_tz(tz_name, self.settings.default_timezone)).hour
        greet_seed = _GREET_SEED.format(greeting=_greeting_word(local_hour))
        with contextlib.suppress(Exception):
            await self._run_turn(ws, tts, user, greet_seed, greeting=True)
        await asyncio.sleep(0.4)
        self._busy = False
        try:
            # 3-minute wall-clock cap: end even if the learner is silent so an idle WS can't linger.
            await asyncio.wait_for(self._stop.wait(), timeout=self.settings.tutor_session_secs)
        except asyncio.TimeoutError:
            self._end_reason = "time"
            self._stop.set()  # wind the loops down — no NEW turns get started
            # Let any in-flight reply FINISH before we tear down. Cutting it off mid-sentence and
            # then sending the recap raced two writers on the one WebSocket → the recap/session_end
            # never landed and the UI froze on a half-streamed caption. Bounded; if it overruns we
            # proceed anyway (the finally cancels it). The turn owns the socket until it's done.
            inflight = self._turn_task
            if inflight is not None and not inflight.done():
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(asyncio.shield(inflight), timeout=12)
        finally:
            tasks = [ct, et, proc]
            if self._turn_task is not None:
                tasks.append(self._turn_task)
            for tsk in tasks:
                tsk.cancel()
            # AWAIT the in-flight turn too (not just cancel it) so it has fully stopped writing to
            # the WebSocket before `_send_recap`/`session_end` write — no concurrent sends.
            await asyncio.gather(*tasks, return_exceptions=True)
            with contextlib.suppress(Exception):
                await stt.close()

        reason = "quota" if self._cap_hit else self._end_reason
        if not self._disconnected:
            if self._had_activity:
                await self._send_recap(ws, user, session_id)
            with contextlib.suppress(Exception):
                await ws.send_json({"type": "session_end", "reason": reason})
        await self._record_activity(user, reason)
        # Let the fire-and-forget background tasks finish (bounded) instead of orphaning them.
        for bg_task in (self._streak_task, self._warmup_task):
            if bg_task is not None:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(bg_task, timeout=5)

    # ── pumps ────────────────────────────────────────────────────────────────────────────────
    async def _pump_client(self, ws, stt) -> None:
        """Forward tap-to-talk mic audio to STT and handle control frames. The FE only streams audio
        while the learner is holding a recording turn (tap-to-talk), so the tutor never hears its
        own voice; `commit` ends a turn instantly (tap-again), `hint` asks for help."""
        try:
            while not self._stop.is_set():
                data = await ws.receive_json()
                k = data.get("type")
                # Once a daily cap is hit, refuse further metered input — the FE shows an end modal,
                # but block on the server too so a stray frame can't run up cost past the limit.
                if self._quota_blocked and k in ("audio", "commit", "hint"):
                    continue
                if k == "audio":
                    if self._paused:
                        continue
                    b64 = data.get("audio_base64")
                    if b64:
                        # The FE only streams while the learner is recording (tap-to-talk), so always
                        # forward it — never drop tapped audio (the "stuck listening" fix).
                        with contextlib.suppress(Exception):
                            await stt.send_audio(b64)
                        self._audio_ms_in += int(data.get("duration_ms", 0) or 0)
                elif k == "commit":  # tap-again-to-stop → commit the segment now (don't wait for VAD)
                    with contextlib.suppress(Exception):
                        await stt.commit()
                elif k == "hint":  # "Don't know what to say? Tap here." → an un-capped encouragement
                    if not self._busy:
                        await self._finals.put(_HINT)
                elif k == "barge_in":
                    await self._interrupt(ws)
                elif k == "pause":
                    self._paused = True
                elif k == "resume":
                    self._paused = False
                elif k == "end":
                    self._end_reason = "user"
                    self._stop.set()
        except WebSocketDisconnect:
            self._disconnected = True
            self._stop.set()

    async def _pump_events(self, ws, stt) -> None:
        """Drain STT events; a committed final (while it's the learner's turn) queues a turn."""
        while not self._stop.is_set():
            ev = await stt.events.get()
            t = ev.get("type")
            if t == "partial":
                with contextlib.suppress(Exception):
                    await ws.send_json({"type": "stt_partial", "text": ev.get("text", "")})
            elif t == "final":
                if self._quota_blocked:
                    continue  # daily cap hit → no more turns (the FE is showing the end modal)
                text = (ev.get("text") or "").strip()
                if not text or len(text) < _MIN_FINAL_CHARS:
                    continue  # ignore a 1-char noise blip
                # Queue it regardless of `_busy`: tap-to-talk only sends audio when the learner
                # deliberately records, so a final is always a real utterance. `_process_finals`
                # serializes turns, so a final that lands during a tutor turn is handled right after.
                await self._finals.put(text)
            elif t == "error":
                with contextlib.suppress(Exception):
                    await self._err(ws, "stt_error", ev.get("message", "STT error"))

    async def _process_finals(self, ws, tts, user) -> None:
        while not self._stop.is_set():
            try:
                text = await asyncio.wait_for(self._finals.get(), timeout=0.5)
            except asyncio.TimeoutError:
                continue

            is_hint = text == _HINT  # learner tapped "don't know what to say?" (only tutor-initiated turn)
            if is_hint:
                seed = _HINT_SEED
            else:
                # Coalesce a fragmented utterance: VAD can split one breath into several finals, so
                # fold queued pieces into ONE learner turn — the tutor replies once, not 2-3 times.
                parts = [text]
                while True:
                    try:
                        nxt = self._finals.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                    if nxt != _HINT:
                        parts.append(nxt)
                seed = " ".join(p for p in parts if p).strip()
                if not seed:
                    continue

            self._busy = True  # mute mic for the whole turn (think + speak)
            # A hint is tutor-initiated: render it greeting-style (no learner bubble, no correction
            # side-channel, not metered as the learner's speech).
            self._turn_task = asyncio.create_task(
                self._run_turn(ws, tts, user, seed, greeting=is_hint)
            )
            try:
                await self._turn_task
            except asyncio.CancelledError:
                pass  # explicit barge-in cancelled this turn (truncation already recorded)
            except WebSocketDisconnect:
                self._disconnected = True
                self._stop.set()
            except Exception:  # noqa: BLE001 — one bad turn must not kill the session
                log.warning("tutor turn failed", exc_info=True)
            finally:
                self._turn_task = None
                await asyncio.sleep(0.4)  # cooldown: let the TTS tail's echo settle before re-opening the mic
                self._busy = False

    async def _interrupt(self, ws) -> None:
        t = self._turn_task
        if t is None or t.done():
            return
        t.cancel()
        with contextlib.suppress(Exception):
            await ws.send_json({"type": "barge_in", "at": 0})

    # ── one turn ─────────────────────────────────────────────────────────────────────────────
    async def _run_turn(self, ws, tts, user, text: str, *, greeting: bool = False) -> None:
        turn_id = str(uuid7())  # the TUTOR turn (caption/audio frames keyed by this)
        self._spoken_through = []
        if not greeting:
            # The learner turn gets its OWN id — sharing the tutor's id duplicated React keys in the
            # chat (a learner bubble and a tutor bubble with the same key).
            learner_id = str(uuid7())
            self._history.append({"turn_id": learner_id, "role": "learner", "text": text, "ts": _iso()})
            secs = round(self._audio_ms_in / 1000)
            self._audio_ms_in = 0
            if secs:
                self._session_audio += secs
                with contextlib.suppress(Exception):
                    await self.quota.record_stt(
                        user.id, secs, chars=len(text), model=self._stt_model,
                        operation="tutor_stt", meta={"lang": "ja"},
                    )
            await ws.send_json(
                {"type": "learner_final", "turn_id": learner_id, "text": text, "furigana": text}
            )

        await ws.send_json({"type": "tutor_caption", "turn_id": turn_id, "delta": "", "is_final": False})
        await ws.send_json({"type": "audio_start", "turn_id": turn_id})

        inp = {
            "pending_text": text,
            "history": self._history if greeting else self._history[:-1],
            "level": self._level,
            "ui_lang": self._ui_lang,
            "scenario_id": self._scenario,
            "lesson": self._lesson,
            "warm_vocab": self._warm_vocab,
            "warm_grammar": self._warm_grammar,
            "warm_examples": self._warm_examples,
            "weak_points": self._weak,
            "_goal": self._goal(),
            "_skip_side": greeting,
        }
        side_payload: dict | None = None
        try:
            async for stream_mode, chunk in self.graph.astream(inp, stream_mode=["custom", "values"]):
                if stream_mode != "custom":
                    continue
                if chunk.get("kind") == "clause":
                    clause = chunk.get("text", "")
                    if not clause:
                        continue
                    await ws.send_json(
                        {"type": "tutor_caption", "turn_id": turn_id, "delta": clause, "is_final": False}
                    )
                    self._spoken_through.append(clause)
                    await self._speak(ws, tts, user, clause)
                elif chunk.get("kind") == "side":
                    side_payload = chunk

            # normal completion (not barged-in)
            await ws.send_json({"type": "audio_end", "turn_id": turn_id})
            await ws.send_json(
                {
                    "type": "tutor_caption", "turn_id": turn_id, "delta": "",
                    "text": "".join(self._spoken_through), "is_final": True,
                    "reply_romaji": (side_payload or {}).get("reply_romaji") or None,  # kana-reader helper
                    "reply_en": (side_payload or {}).get("reply_en") or None,  # comprehension helper
                }
            )
            if side_payload is not None:
                await self._meter_tokens(user, side_payload)
                if not greeting:
                    await self._emit_side(ws, side_payload)
                    await self._apply_capability(ws, side_payload, text)
                    # Backfill the learner's bubble with server-authored romaji + English ("Did you
                    # mean") — wanakana on the client can't read kanji, so the server does it.
                    lr, le = side_payload.get("learner_romaji"), side_payload.get("learner_en")
                    if lr or le:
                        with contextlib.suppress(Exception):
                            await ws.send_json(
                                {"type": "learner_meta", "turn_id": learner_id,
                                 "romaji": lr or None, "en": le or None}
                            )
            if not greeting:
                self._had_activity = True
                await self._emit_quota_or_cap(ws, user)
                await self._maybe_log_streak(user)  # ≥30s of talk → counts toward the daily streak
        finally:
            spoken = "".join(self._spoken_through)
            if spoken:
                self._history.append(
                    {"turn_id": turn_id, "role": "tutor", "text": spoken, "ts": _iso()}
                )

    async def _speak(self, ws, tts, user, clause: str) -> None:
        if tts is None or not clause.strip():
            return
        try:
            # The CAPTION keeps proper は (display); TTS gets the phonetic form so a topic particle
            # reads "wa", not "ha" (おなまえは → onamae WA). See app/utils/japanese.to_spoken.
            # use_cache=False: conversational clauses are unique + ephemeral, so the GCS round-trip
            # is pure latency (always a 404 miss); synthesis is async (grpc aio) so it never blocks
            # the loop. Chirp 3 HD keeps one consistent voice across the clauses of a reply.
            mp3, cache_hit, _ = await tts.synthesize(to_spoken(clause), use_cache=False)
            await ws.send_bytes(mp3)
            tts_secs = max(1, len(clause) // 15)
            if not cache_hit:
                self._session_audio += tts_secs
            with contextlib.suppress(Exception):
                await self.quota.record_audio(
                    user.id, tts_secs, chars=len(clause), operation="tutor_tts",
                    model=tts.model_id, cache_hit=cache_hit, meta={"lang": "ja"},
                )
        except Exception:  # noqa: BLE001 — TTS failure keeps the caption (text still teaches)
            log.warning("tutor TTS failed", exc_info=True)

    # ── side-channel + capability ──────────────────────────────────────────────────────────────
    async def _emit_side(self, ws, side: dict) -> None:
        for c in (side.get("corrections") or [])[:2]:
            await ws.send_json(
                {
                    "type": "correction",
                    "original": c.get("original"), "fixed": c.get("fixed"),
                    "note": c.get("note"), "tag": c.get("tag"),
                }
            )
        sc = side.get("scaffold")
        if sc:
            await ws.send_json(
                {"type": "scaffold", "want": sc.get("want"), "say_ja": sc.get("say_ja"),
                 "romaji": sc.get("romaji")}
            )

    async def _apply_capability(self, ws, side: dict, learner_text: str) -> None:
        """Update live signals, re-resolve level with hysteresis, emit a pace cue, advance the plan."""
        self._acc["turns"] += 1
        self._acc["len_total"] += len(learner_text)
        self._acc["ja_total"] += ja_ratio(learner_text)
        self._acc["corr_total"] += len(side.get("corrections") or [])
        stalled = bool(side.get("scaffold")) or bool(side.get("too_hard"))
        self._acc["stall_total"] += 1 if stalled else 0
        n = self._acc["turns"]
        live: LiveSignal = {
            "turns": int(n),
            "ja_ratio": self._acc["ja_total"] / n,
            "error_rate": self._acc["corr_total"] / n,
            "mean_len": self._acc["len_total"] / n,
            "stall_rate": self._acc["stall_total"] / n,
        }
        target = resolve_level(self._profile, live, self._placement)
        new_level, self._pending = commit_level(self._level, target, self._pending)
        # Stay a GENTLE companion. Reading kanji ≠ speaking, and the owner found auto-promotion too
        # hard — so inference NEVER ramps the register UP on its own. It only ever EASES DOWN when the
        # learner struggles. A higher band opens only from an explicit self-report at session start
        # (and is still N4-capped). Net effect: the session stays at its opening level or gets easier.
        if _LEVELS.index(new_level) > _LEVELS.index(self._level):
            new_level = self._level
        if new_level != self._level:  # only ever a step DOWN now → a calming "slower" cue
            self._level = new_level
            with contextlib.suppress(Exception):
                await ws.send_json({"type": "pace", "direction": "slower"})

        if side.get("goal_met") and self._plan and self._plan_idx < len(self._plan):
            self._plan_idx += 1
        for c in (side.get("corrections") or []):
            if c.get("tag"):
                self._corrections.append(c)

    async def _meter_tokens(self, user, side: dict) -> None:
        usage = side.get("usage") or [0, 0]
        if usage[0] or usage[1]:
            with contextlib.suppress(Exception):
                await self.quota.record_tokens(
                    user.id, int(usage[0]), int(usage[1]), operation="tutor_turn",
                    model=self.settings.gemini_model,
                    meta={"scenario": self._scenario or "free_talk"},
                )

    async def _emit_quota_or_cap(self, ws, user) -> None:
        """After a turn, refresh the audio meter and check BOTH daily caps (voice seconds + agent
        tokens). On either cap, don't yank the session — signal `quota_exceeded` so the FE shows a
        modal with one 'End session' button, and stop accepting further (metered) turns. The session
        stays open until the learner ends it (or the countdown does); the end reason is `quota`."""
        if self._quota_blocked:
            return
        for kind in ("audio", "tokens"):
            try:
                res = await self.quota.pre_check(user.id, kind)
            except AppError:
                self._quota_blocked = kind
                self._cap_hit = True  # → session_end reason "quota" whenever it ends
                with contextlib.suppress(Exception):
                    await ws.send_json({"type": "quota_exceeded", "kind": kind})
                return
            if kind == "audio":
                remaining = res.get("remaining_audio_seconds")
                if remaining is not None:
                    await ws.send_json({"type": "quota", "remaining_audio_seconds": remaining})

    # ── recap + teardown ─────────────────────────────────────────────────────────────────────
    async def _send_recap(self, ws, user, session_id) -> None:
        secs = int((datetime.now(UTC) - self._started_at).total_seconds())
        minutes = max(1, round(secs / 60))
        goals_done = self._plan[: self._plan_idx] if self._plan else []
        themes = sorted({str(c.get("tag")) for c in self._corrections if c.get("tag")})
        wins: list[str] = []
        improve: list[str] = []
        tip = ""
        try:
            prompt = render(
                "tutor_recap",
                ui_lang=self._ui_lang,
                goals_done=", ".join(goals_done) or "(free chat)",
                corrections_json=", ".join(themes) or "(none)",
                minutes=minutes,
                # The recap used to see only goals and themes, and invented wins ("asked about my
                # hometown" in a session where the learner never did). It now reads the conversation.
                transcript="\n".join(
                    f"{'L' if t.get('role') == 'learner' else 'T'}: {t.get('text', '')}"
                    for t in self._history[-40:]
                ) or "(nothing was said)",
            )
            model = LLMProvider.structured(RecapOut, include_raw=True)
            result = await model.ainvoke(prompt)
            parsed = result.get("parsed")
            if parsed:
                wins, improve, tip = parsed.wins, parsed.improve, parsed.tip
            in_t, out_t = usage_from_raw(result.get("raw"))
            if in_t or out_t:
                with contextlib.suppress(Exception):
                    await self.quota.record_tokens(
                        user.id, in_t, out_t, operation="tutor_recap", model=self.settings.gemini_model
                    )
        except Exception:  # noqa: BLE001 — a missing recap must not break teardown
            log.warning("tutor recap failed", exc_info=True)
        recap = {
            "wins": wins, "improve": improve, "tip": tip, "themes": themes,
            "corrections": self._corrections[-8:], "duration_secs": secs, "level_end": self._level,
        }
        # Persist on the session row (if one was logged) so it's reviewable + feeds future weak_points.
        if self._activity is not None:
            self._activity.recap = recap
        with contextlib.suppress(Exception):
            await ws.send_json({"type": "recap", "session_id": str(session_id), "minutes": minutes, **recap})

    async def _warm_vocab_for(self, lesson: int | None) -> list[str]:
        """Words the learner has studied, so the tutor prefers known vocabulary (grounding in the
        ingested modul). For a lesson, that lesson's vocab; for free talk, the earliest lessons."""
        try:
            from app.repositories.content_repo import ContentRepo

            repo = ContentRepo(self.session)
            if lesson is not None:
                rows = await repo.vocab_for_lesson(lesson, limit=80)
                return [v.surface for v in rows if v.surface][:60]
            out: list[str] = []
            seen: set[str] = set()
            for ln in (1, 2, 3):  # free talk → ground in the foundational lessons
                rows = await repo.vocab_for_lesson(ln, limit=25)
                for v in rows:
                    if v.surface and v.surface not in seen:
                        seen.add(v.surface)
                        out.append(v.surface)
            return out[:50]
        except Exception:  # noqa: BLE001
            return []

    async def _recent_weak_points(self, user_id) -> list[str]:
        """The learner's top recurring correction themes across recent tutor sessions, so the tutor
        reinforces what they keep getting wrong (cross-session improvement, doc 47 §4)."""
        from collections import Counter

        try:
            from sqlalchemy import desc, select

            from app.models import ActivitySession

            rows = (
                await self.session.execute(
                    select(ActivitySession.recap)
                    .where(
                        ActivitySession.user_id == user_id,
                        ActivitySession.mode == "tutor",
                        ActivitySession.recap.isnot(None),
                    )
                    .order_by(desc(ActivitySession.started_at))
                    .limit(5)
                )
            ).scalars().all()
        except Exception:  # noqa: BLE001 — grounding is best-effort
            return []
        tally: Counter[str] = Counter()
        for r in rows:
            for tag in (r or {}).get("themes", []):
                if tag and tag != "None":
                    tally[tag] += 1
        return [tag for tag, _ in tally.most_common(3)]

    async def _recent_learner_lines(self, session, user_id) -> list[str]:
        """Recent learner utterances from the last couple of tutor sessions, so the warm-up can
        avoid re-teaching words they already used (a freshness signal for personalization)."""
        try:
            from sqlalchemy import desc, select

            from app.models import ActivitySession

            rows = (
                await session.execute(
                    select(ActivitySession.transcript)
                    .where(
                        ActivitySession.user_id == user_id,
                        ActivitySession.mode == "tutor",
                        ActivitySession.transcript.isnot(None),
                    )
                    .order_by(desc(ActivitySession.started_at))
                    .limit(2)
                )
            ).scalars().all()
        except Exception:  # noqa: BLE001 — best-effort
            return []
        lines: list[str] = []
        for tr in rows:
            for m in tr or []:
                if m.get("role") == "learner" and m.get("text"):
                    lines.append(str(m["text"]))
        return lines[:15]

    async def _personalize_warm_bg(self, user_id, lesson: int | None) -> None:
        """Curate fresh, level-appropriate vocab/examples/grammar for THIS session via one cheap LLM
        call, on a BACKGROUND session so it adds no latency to the greeting. Later turns read the
        updated `warm_*` (the service owns them); on any failure we silently keep the heuristic warm
        vocab (doc 47 §3). Uses its own session — never the live one — so it can't corrupt it."""
        from app.db.session import session_scope
        from app.services.quota_service import QuotaService
        from app.services.tutor_warmup import build_warm_context

        try:
            async with session_scope() as bg:
                recent = await self._recent_learner_lines(bg, user_id)
                warm, usage = await build_warm_context(
                    bg, self.settings, level=self._level, ui_lang=self._ui_lang,
                    lesson=lesson, recent_lines=recent, weak=self._weak,
                )
                if warm is None:
                    return
                if warm.target_vocab:
                    self._warm_vocab = warm.target_vocab[:40]
                if warm.grammar_focus:
                    self._warm_grammar = warm.grammar_focus[:4]
                self._warm_examples = warm.examples[:3]
                if usage[0] or usage[1]:
                    with contextlib.suppress(Exception):
                        await QuotaService(bg, self.settings).record_tokens(
                            user_id, int(usage[0]), int(usage[1]),
                            operation="tutor_warmup", model=self.settings.gemini_model,
                        )
        except Exception:  # noqa: BLE001 — personalization is best-effort
            log.warning("tutor warm-up bg failed", exc_info=True)

    def _goal(self) -> str | None:
        if self._plan and self._plan_idx < len(self._plan):
            return self._plan[self._plan_idx]
        return None

    async def _maybe_log_streak(self, user) -> None:
        """Once cumulative conversation audio clears the daily threshold (~30s, `tutor_streak_min_secs`),
        write the activity row and fire the 🔥 streak popup — the same loop the translator uses (a
        `sessions` row with mode='tutor' counts as a streak day; the dashboard recompute is
        authoritative + deduped per local day)."""
        if self._streak_logged or self._session_audio < self.settings.tutor_streak_min_secs:
            return
        self._streak_logged = True
        self._activity = ActivitySession(
            id=self._session_id,  # same id we sent the FE → history is retrievable by it
            user_id=user.id, mode="tutor", scenario_id=self._scenario, lesson=self._lesson,
            audio_seconds=self._session_audio, started_at=self._started_at,
            ended_at=datetime.now(UTC), ended_reason="active",
        )
        self.session.add(self._activity)
        with contextlib.suppress(Exception):
            await self.session.commit()
        # Fire the 🔥 popup OFF the turn's critical path, on its OWN session — fire-and-forget.
        # It used to be awaited inline on the SHARED session while `_busy=True`, so its work (a
        # dashboard recompute + a bus publish that can block on GCP pub/sub) STALLED the next turn:
        # the learner spoke, sent `commit`, and the reply hung on "thinking" until the publish
        # returned. A missed/late popup is harmless; a stalled conversation is not (doc 48 §7).
        self._streak_task = asyncio.create_task(self._notify_streak_bg(user.id))

    async def _notify_streak_bg(self, user_id) -> None:
        """Recompute + emit the streak popup on a fresh session so it never touches the live
        conversation's session (concurrent AsyncSession use would corrupt it) or block its loop."""
        from app.db.session import session_scope
        from app.services.streak_notify import notify_streak_if_earned

        try:
            async with session_scope() as bg:
                await notify_streak_if_earned(bg, self.settings, user_id, source="tutor")
        except Exception:  # noqa: BLE001 — best-effort; a missed popup is recoverable
            log.warning("tutor streak notify failed", exc_info=True)

    async def _record_activity(self, user, reason: str) -> None:
        """Finalize the activity row at teardown. A session under the threshold never logged a row,
        so it does NOT count toward the streak (avoids a 5-second accidental open earning a day)."""
        await self._maybe_log_streak(user)  # in case 30s was crossed exactly on the last turn
        if self._activity is None:
            return
        self._activity.audio_seconds = self._session_audio
        self._activity.ended_at = datetime.now(UTC)
        self._activity.ended_reason = reason
        self._activity.transcript = self._history  # capture the conversation for later review
        with contextlib.suppress(Exception):
            await self.session.commit()

    async def _err(self, ws, code: str, message: str) -> None:
        with contextlib.suppress(Exception):
            await ws.send_json({"type": "error", "code": code, "message": message})

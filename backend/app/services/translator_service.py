"""Voice translator orchestration (doc 34).

Pipeline per turn: Google realtime STT (language fixed to the turn's source) → LangGraph
translate (faithful interpreter, optional light RAG hints) → Google TTS (Chirp 3 HD, in the
target language's voice). The running
transcript is owned by the LangGraph checkpointer (MemorySaver), keyed by `thread_id = session_id`
— a meeting-style accumulation that gives the translate node prior-turn context.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect
from langgraph.graph import END, StateGraph

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.base import uuid7
from app.db.checkpointer import get_checkpointer
from app.models import ActivitySession
from app.providers.google_stt import get_google_stt_realtime
from app.providers.google_tts import get_google_tts
from app.providers.llm import LLMProvider, usage_from_raw
from app.prompts import render
from app.schemas.translator import ConvState, TranslationOut, TurnLangs, TurnRecord, resolve_turn
from app.services.quota_service import QuotaService
from app.services.translator_rules import check_translation, clean_romaji

log = logging.getLogger(__name__)

HISTORY_MAX_TURNS = 20  # cap replayed history (newest) so a long thread can't flood the UI


def _utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()


async def attach_audio_urls(turns: list[dict]) -> list[dict]:
    """Return copies of `turns` with a short-lived signed `audio_url` for any turn whose spoken
    translation is stored in GCS (`audio_key`). Best-effort: with no bucket configured or a signing
    failure the turn just carries no `audio_url`, and the UI's play button is a no-op. Signing is
    local (the SA key signs the V4 URL — no network round-trip), so doing it per turn is cheap."""
    if not turns or not get_settings().gcs_bucket:
        return turns
    from app.providers.storage import GcsStorage

    storage = GcsStorage()

    async def _sign(turn: dict) -> dict:
        key = turn.get("audio_key")
        if not key:
            return turn
        try:
            return {**turn, "audio_url": await storage.signed_url(key, expiration=3600)}
        except Exception:  # noqa: BLE001 — a turn without a URL just isn't replayable
            return turn

    return list(await asyncio.gather(*(_sign(t) for t in turns)))


def _context_json(recent: list[TurnRecord]) -> str:
    """Compact prior-turn context for the prompt — speaker + source + translation only."""
    if not recent:
        return "(none yet)"
    return json.dumps(
        [
            {"speaker": r["speaker"], "said": r["source_text"], "meant": r["translated_text"]}
            for r in recent
        ],
        ensure_ascii=False,
    )


# ── LangGraph translate graph (per session thread) ───────────────────────────────────────────
async def _node_hints(state: ConvState) -> ConvState:
    """OPTIONAL light grounding (doc 34 §9): pull a few short phrasings from the learner's own
    materials (our pgvector store) so the translation can echo the Japanese style/vocabulary they're
    studying. Faithful-first — low-k, OFF unless TRANSLATOR_RAG is enabled, and any failure or empty
    result degrades to no hints (a pure-LLM natural translation)."""
    settings = get_settings()
    text = (state.get("pending_text") or "").strip()
    if not settings.translator_rag_enabled or not text or state.get("source") == state.get("target"):
        return {"hints": []}
    try:
        from app.services.retrieval_service import search

        hits = await search(text, limit=settings.translator_hint_k, lang=state.get("target"))
    except Exception:  # noqa: BLE001 — grounding is best-effort; never block or fail a turn
        log.warning("translator hint retrieval failed; continuing faithful", exc_info=True)
        return {"hints": []}

    hints: list[str] = []
    seen: set[str] = set()
    for h in hits:
        snippet = " ".join((h.get("payload", {}).get("text") or "").split())[:80]
        if snippet and snippet not in seen:
            seen.add(snippet)
            hints.append(snippet)
    return {"hints": hints[: settings.translator_hint_k]}


MAX_TRANSLATE_ATTEMPTS = 2  # the first try + one corrective retry (spec 002)


def translator_model_name() -> str:
    """The model the interpreter actually runs on — also what the usage ledger must say."""
    s = get_settings()
    return s.translator_model or s.gemini_model


def _correction(problems: list[str]) -> str:
    if not problems:
        return ""
    listed = "\n".join(f"- {p}" for p in problems)
    return f"\n## Your previous reply was rejected\nTranslate the utterance again and fix:\n{listed}\n"


async def _node_translate(state: ConvState) -> ConvState:
    """Translate, then let code decide whether the result may be spoken (`translator_rules`).
    An unusable result gets one corrective retry; a second one fails the turn, so nothing wrong
    is recorded in the transcript or sent to TTS."""
    recent = state.get("transcript", [])[-get_settings().translator_context_turns :]
    text, source, target = state["pending_text"], state["source"], state["target"]
    # The interpreter may run on a stronger model than the cheap generation default — nuance/register
    # matter more here than per-call cost (empty `translator_model` → reuse `gemini_model`).
    model = LLMProvider.structured(
        TranslationOut, include_raw=True, model=get_settings().translator_model or None
    )
    in_total = out_total = 0
    problems: list[str] = []
    for attempt in range(1, MAX_TRANSLATE_ATTEMPTS + 1):
        prompt = render(
            "translator",
            source=source,
            target=target,
            text=text,
            hints="\n".join(state.get("hints", [])) or "(none)",
            context_json=_context_json(recent),
            correction=_correction(problems),
        )
        result = await model.ainvoke(prompt)
        in_tok, out_tok = usage_from_raw(result.get("raw"))
        if in_tok == 0 and out_tok == 0:
            in_tok, out_tok = max(1, len(prompt) // 4), 60
        in_total, out_total = in_total + in_tok, out_total + out_tok
        out: TranslationOut | None = result.get("parsed")
        translated = (out.translated_text if out else "").strip()
        problems = check_translation(text, translated, source=source, target=target)
        if not problems and out is not None:
            return {
                "translated_text": translated,
                "romaji": clean_romaji(out.romaji, target),
                "usage": [in_total, out_total],
                "attempts": attempt,
            }
        log.warning("translator %s->%s attempt %d rejected: %s", source, target, attempt, "; ".join(problems))
    raise TranslationFailed(problems, usage=(in_total, out_total))


class TranslationFailed(AppError):
    """The model produced nothing usable twice. Carries the spent tokens so they are still metered."""

    def __init__(self, problems: list[str], *, usage: tuple[int, int]):
        super().__init__("upstream_unavailable", 502, "Translation failed")
        self.problems = problems
        self.usage = usage


def _node_record(state: ConvState) -> ConvState:
    rec: TurnRecord = {
        # Reuse the service-minted turn id so the persisted record matches the `interpretation`
        # frame the client already saw (falls back to a fresh id for safety).
        "turn_id": state.get("turn_id") or str(uuid7()),
        "speaker": state["speaker"],
        "source_lang": state["source"],
        "source_text": state["pending_text"],
        "target_lang": state["target"],
        "translated_text": state.get("translated_text", ""),
        "romaji": state.get("romaji"),
        "audio_key": state.get("audio_key"),
        "ts": _utcnow_iso(),
    }
    return {"transcript": [rec]}  # reducer appends to the persisted transcript


def build_translator_graph(checkpointer):
    g = StateGraph(ConvState)
    g.add_node("hints", _node_hints)
    g.add_node("translate", _node_translate)
    g.add_node("record", _node_record)
    g.set_entry_point("hints")
    g.add_edge("hints", "translate")
    g.add_edge("translate", "record")
    g.add_edge("record", END)
    return g.compile(checkpointer=checkpointer)


# Process-wide compiled graph bound to the durable Postgres checkpointer (built once).
_GRAPH = None


async def get_translator_graph():
    """The shared translate graph backed by the durable Postgres checkpointer. Falls back to an
    in-memory checkpointer (uncached, so it retries Postgres next time) if the DB is unreachable —
    the study/translate loop must never hard-fail on persistence."""
    global _GRAPH
    if _GRAPH is not None:
        return _GRAPH
    try:
        checkpointer = await get_checkpointer()
    except Exception:  # noqa: BLE001 — degrade, don't crash the session
        log.warning("Postgres checkpointer unavailable; using in-memory for this session", exc_info=True)
        from langgraph.checkpoint.memory import MemorySaver

        return build_translator_graph(MemorySaver())
    _GRAPH = build_translator_graph(checkpointer)
    return _GRAPH


class TranslatorService:
    def __init__(self, session, quota: QuotaService, settings: Settings | None = None):
        self.session = session
        self.quota = quota
        self.settings = settings or get_settings()
        self.graph: Any = None  # the shared durable-checkpointer graph, fetched in run()

    @staticmethod
    def _coerce_uuid(value: str | None) -> uuid.UUID | None:
        if not value:
            return None
        try:
            return uuid.UUID(str(value))
        except (ValueError, TypeError):
            return None

    async def run(
        self,
        ws: WebSocket,
        *,
        user,
        ui_lang: str,
        speak_target: bool,
        save_transcript: bool,
        domain: str | None,
        resume_session_id: str | None = None,
    ) -> None:
        self.graph = await get_translator_graph()
        self._started_at = datetime.now(UTC)
        self._had_activity = False  # ≥1 produced turn → counts as a daily activity (streak)
        self._session_audio = 0  # STT + TTS seconds spent this session
        # Resume a prior conversation if the client passed a valid thread id, replaying its
        # persisted transcript so the user can skim the past chat (doc 34). Otherwise mint a new one.
        session_id = self._coerce_uuid(resume_session_id) or uuid7()
        transcript: list = []
        if resume_session_id:
            try:
                snap = await self.graph.aget_state(
                    {"configurable": {"thread_id": str(session_id)}}
                )
                transcript = (snap.values.get("transcript", []) if snap else []) or []
                transcript = transcript[-HISTORY_MAX_TURNS:]
            except Exception:  # noqa: BLE001 — a bad/empty thread just starts fresh
                transcript = []
        await ws.send_json(
            {
                "type": "session_started",
                "session_id": str(session_id),
                "transcript": await attach_audio_urls(transcript),
            }
        )
        provider = get_google_stt_realtime()
        if provider is None:
            await self._err(ws, "upstream_unavailable", "STT not configured")
            return
        tts = get_google_tts() if speak_target else None

        pending: dict | None = None
        while True:
            if pending is not None:
                msg, pending = pending, None
            else:
                try:
                    msg = await ws.receive_json()
                except WebSocketDisconnect:
                    break
            kind = msg.get("type")
            if kind == "turn_start":
                try:
                    pending = await self._run_turn(
                        ws, provider, tts, user, session_id, msg, ui_lang, domain
                    )
                except WebSocketDisconnect:
                    break
            elif kind == "end":
                await ws.send_json({"type": "session_end", "reason": "user"})
                break
            # stray audio/turn_stop outside a turn → ignore

        await self._record_activity(user)

    async def _record_activity(self, user) -> None:
        """Log a `sessions` row when the conversation produced at least one turn, so translator
        time counts toward the daily streak + audio (doc 33)."""
        if not self._had_activity:
            return
        self.session.add(
            ActivitySession(
                user_id=user.id,
                mode="translator",
                audio_seconds=self._session_audio,
                started_at=self._started_at,
                ended_at=datetime.now(UTC),
                ended_reason="user",
            )
        )
        with contextlib.suppress(Exception):  # never let metering break teardown
            await self.session.commit()
        # (Streak notification fires per-turn in _handle_final, not here — session teardown is too
        # late/fragile and a single conversation's end may see <2 turns.)

    async def _run_turn(
        self, ws, provider, tts, user, session_id, msg, ui_lang, domain
    ) -> dict | None:
        """Drive one turn end-to-end. Returns a trailing control frame (the next `turn_start` or
        `end` that interrupted us), or None. Raises WebSocketDisconnect if the socket dropped."""
        source_lang = msg.get("source_lang", "ja")
        if source_lang not in ("ja", "id", "en"):
            source_lang = "ja"
        # The user's language config is re-sent on every turn_start, so a mid-session switch takes
        # effect immediately (esp. the ja→user direction). Fall back to the session default.
        turn_ui_lang = msg.get("ui_lang")
        if turn_ui_lang not in ("id", "en"):
            turn_ui_lang = ui_lang
        langs = resolve_turn(source_lang, turn_ui_lang)
        speaker = "counterpart" if source_lang == "ja" else "user"

        stt = await provider.connect(
            language=source_lang,
            keyterms=None,
            vad_silence_secs=self.settings.translator_vad_silence_secs,
        )
        await ws.send_json({"type": "ready"})

        final_text = ""
        audio_ms = 0
        stop = asyncio.Event()
        trailing: dict = {"frame": None, "disconnected": False}

        async def pump_client() -> None:
            nonlocal audio_ms
            try:
                while not stop.is_set():
                    data = await ws.receive_json()
                    k = data.get("type")
                    if k == "audio":
                        b64 = data.get("audio_base64")
                        if b64:
                            with contextlib.suppress(Exception):
                                await stt.send_audio(b64)
                            audio_ms += int(data.get("duration_ms", 0))
                    elif k == "turn_stop":
                        with contextlib.suppress(Exception):
                            await stt.commit()
                    elif k in ("end", "turn_start"):
                        trailing["frame"] = data  # barge-in / end — process after this turn
                        stop.set()
            except WebSocketDisconnect:
                trailing["disconnected"] = True
                stop.set()

        async def pump_events() -> None:
            nonlocal final_text
            while not stop.is_set():
                ev = await stt.events.get()
                if ev["type"] == "partial":
                    with contextlib.suppress(Exception):
                        await ws.send_json({"type": "partial", "source_text": ev["text"]})
                elif ev["type"] == "final":
                    final_text = ev["text"]
                    stop.set()
                elif ev["type"] == "error":
                    with contextlib.suppress(Exception):
                        await self._err(ws, "stt_error", ev.get("message", "STT error"))
                    stop.set()

        ct = asyncio.create_task(pump_client())
        et = asyncio.create_task(pump_events())
        try:
            await asyncio.wait({ct, et}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stop.set()
            for tsk in (ct, et):
                tsk.cancel()
            await asyncio.gather(ct, et, return_exceptions=True)
            with contextlib.suppress(Exception):
                await stt.close()

        # Meter the STT audio the client streamed (≥1s when any was sent).
        secs = max(1, round(audio_ms / 1000)) if audio_ms else 0
        if secs:
            self._session_audio += secs
            with contextlib.suppress(Exception):
                await self.quota.record_stt(
                    user.id, secs, chars=len(final_text),
                    model=provider.model_id, operation="translator_stt",
                    meta={"lang": langs.source},
                )

        if final_text.strip():
            await self._handle_final(ws, tts, user, session_id, final_text, langs, speaker, domain)
            await self._send_quota_or_cap(ws, user)
        elif not trailing["disconnected"]:
            # No usable transcript (silence / unrecognized) — tell the client so it doesn't
            # hang in "listening" forever.
            with contextlib.suppress(Exception):
                await ws.send_json({"type": "turn_end", "reason": "empty"})

        if trailing["disconnected"]:
            raise WebSocketDisconnect()
        return trailing["frame"]

    async def _handle_final(
        self, ws, tts, user, session_id, text: str, langs: TurnLangs, speaker: str,
        domain: str | None,
    ) -> None:
        turn_id = str(uuid7())
        if langs.source == langs.target:  # mixed-language no-op (not persisted → no stored audio)
            translated, romaji, audio_key = text, None, None
        else:
            # Stable, turn-scoped GCS key (date-independent) so this clip stays fetchable for
            # history replay; persisted in the turn record via the graph before we synthesize.
            audio_key = f"tts/translator/{session_id}/{turn_id}.mp3" if tts is not None else None
            try:
                state = await self.graph.ainvoke(
                    {
                        "pending_text": text, "speaker": speaker,
                        "source": langs.source, "target": langs.target, "domain": domain,
                        "turn_id": turn_id, "audio_key": audio_key,
                    },
                    config={"configurable": {"thread_id": str(session_id)}},
                )
            except Exception as exc:  # noqa: BLE001 — a failed turn is dropped; the session survives
                # Nothing was recorded (the graph stops before `record`) and nothing is spoken
                # (doc 34 §7, spec 002 AC-002-5). Tokens that were spent are still metered.
                log.warning("translator turn dropped: %s", exc, exc_info=not isinstance(exc, AppError))
                await self._record_tokens(user, getattr(exc, "usage", (0, 0)), langs)
                await self._err(ws, "translate_failed", "Couldn't translate that — please try again.")
                return
            rec = state["transcript"][-1]
            translated, romaji = rec["translated_text"], rec["romaji"]
            await self._record_tokens(user, state.get("usage", [0, 0]), langs)

        self._had_activity = True  # a real turn → this session counts toward the daily streak
        await ws.send_json({
            "type": "interpretation", "turn_id": turn_id,
            "source_lang": langs.source, "source_text": text,
            "target_lang": langs.target, "translated_text": translated,
            "romaji": romaji, "is_final": True,
        })

        if tts is not None and translated.strip():
            try:
                mp3, cache_hit, _ = await tts.synthesize(
                    translated, language=langs.target, gcs_key=audio_key
                )
                await ws.send_json({"type": "audio_start", "turn_id": turn_id})
                await ws.send_bytes(mp3)
                await ws.send_json({"type": "audio_end", "turn_id": turn_id})
                tts_secs = max(1, len(translated) // 15)
                if not cache_hit:
                    self._session_audio += tts_secs
                with contextlib.suppress(Exception):
                    await self.quota.record_audio(
                        user.id, tts_secs, chars=len(translated),
                        operation="translator_tts", model=tts.model_id, cache_hit=cache_hit,
                        meta={"lang": langs.target},
                    )
            except Exception:  # noqa: BLE001 — TTS failure must not break the turn
                log.warning("translator TTS failed", exc_info=True)

        # Check the streak after EVERY turn (not at session end): the 2nd turn flips the day to
        # earned, and this fires the 🔥 popup immediately — no dependency on the WS closing cleanly.
        # Deduped per day, so later turns just hit the cheap exists-check.
        from app.services.streak_notify import notify_streak_if_earned

        await notify_streak_if_earned(self.session, self.settings, user.id, source="translator")

    async def _record_tokens(self, user, usage, langs: TurnLangs) -> None:
        in_tok, out_tok = usage[0], usage[1]
        if in_tok or out_tok:
            with contextlib.suppress(Exception):
                await self.quota.record_tokens(
                    user.id, in_tok, out_tok, operation="translator",
                    model=translator_model_name(), meta={"dir": f"{langs.source}_{langs.target}"},
                )

    async def _send_quota_or_cap(self, ws, user) -> None:
        try:
            remaining = (await self.quota.pre_check(user.id, "audio")).get("remaining_audio_seconds")
        except AppError:
            await ws.send_json({"type": "session_end", "reason": "quota"})
            with contextlib.suppress(Exception):
                await ws.close()
            return
        if remaining is not None:
            await ws.send_json({"type": "quota", "remaining_audio_seconds": remaining})

    async def _err(self, ws, code: str, message: str) -> None:
        with contextlib.suppress(Exception):
            await ws.send_json({"type": "error", "code": code, "message": message})

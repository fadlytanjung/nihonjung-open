# backend/34 — Voice Translator Pipeline (Live Interpreter, F14) — **authoritative internals**

> Real-time, two-way speech **interpreter** for talking with staff / 日本人 while travelling
> (asking station staff, shops, restaurants). Implements **F14** / story 6-1.
>
> **Supersedes the *internals* of [`17-translator-websocket.md`](17-translator-websocket.md).**
> Doc 17 specced a single **Gemini Live** session. We are pivoting the engine to a
> **three-stage pipeline** that plays to each provider's strength:
>
> 1. **Google Cloud Speech-to-Text v2 streaming** (`chirp_2`, `asia-southeast1`, ADR-019) — the
>    same provider kanji recall runs ([`providers/google_stt.py`](../app/providers/google_stt.py)).
> 2. **LangGraph translate** over `LLMProvider.structured` (Gemini, ADR-015) — faithful
>    interpreter, optional *light* RAG hints. **Not** Gemini Live, **not** a hosted voice agent.
> 3. **Google Cloud Text-to-Speech, Chirp 3 HD** ([`providers/google_tts.py`](../app/providers/google_tts.py)) —
>    speak the translation in the target language's voice.
>
> The **WS contract is turn-based** (see §3) to match the chosen UX (tap-to-talk, two-sided —
> [`frontend/28`](../../frontend/docs/28-feature-voice-translator.md)). The quota/privacy rules
> of doc 17 §8 still apply verbatim.

---

## 1. Why this shape (decisions)

| Decision | Rationale |
|----------|-----------|
| **Tap-to-talk, two-sided** (not open-mic auto-detect) | Streaming STT fixes `language_codes` **per stream** — it can't reliably switch JA↔ID↔EN mid-utterance. A per-turn known language is the single biggest accuracy lever (same lesson as the かさ recall fix). Each turn we open an STT session with the correct language (and Google STT opens one short stream per utterance anyway, ADR-019). |
| **STT → LLM translate → TTS** (not one Live call) | Decouples recognition quality from translation; lets us keep Google Cloud Speech for audio and Gemini-via-LangGraph for text (ADR-015, structured + cheap). Faithful, debuggable, evaluable. |
| **LangGraph, not a hosted voice agent** | All generation goes through `app/providers/llm.py` (ADR-015). The agent/Live products are off-limits for translation. |
| **Light, optional RAG** | Translation must stay faithful (doc 17 §preamble). RAG only injects *non-authoritative domain hints* (travel/station terms, polite register) — flag-gated, low-k, never overrides literal meaning. |
| **Transcript = LangGraph checkpoint** (not hand-rolled message rows) | The conversation is a running, *meeting-style* transcript across turns. We let the LangGraph **checkpointer** own it (keyed by `thread_id = session_id`): each turn appends to a persisted `transcript` and the translate node reads the last few turns as context. Ephemeral (`MemorySaver`) by default, durable (`AsyncPostgresSaver`) when the user saves. See §4. |
| **Auto-speak + caption, mic gated during playback** | The staff member needs to *hear* it; gating the mic while TTS plays stops the phone transcribing its own output. |

---

## 2. Turn model

A **turn** is one person speaking once; a **session** is the whole conversation (a LangGraph
**thread**, §4) — a running transcript of turns from (mostly) two speakers, but more are allowed
(`speaker` is just a label). The UI owns *whose* turn it is via two buttons (`You` = ID/EN,
`相手` = JA); the server receives the turn's declared `source_lang`, derives `target_lang`, and
tags the `speaker`.

```python
# app/services/translator_service.py
from dataclasses import dataclass

@dataclass(frozen=True)
class TurnLangs:
    source: str   # 'ja' | 'id' | 'en' — the language being spoken THIS turn
    target: str   # where to translate + speak

def resolve_turn(source_lang: str, ui_lang: str) -> TurnLangs:
    # The counterpart side is always Japanese; the user side is their ui_lang (id|en).
    if source_lang == "ja":
        return TurnLangs(source="ja", target=ui_lang)        # staff → user
    return TurnLangs(source=source_lang, target="ja")        # user → staff
```

---

## 3. WS route & message schema

`WS /api/v1/translator/session` (contract mirror: [`10-api-contract.md`](10-api-contract.md) §6.5).
Auth rides in the `start` frame (token never in the URL; [`12-security-and-quota.md`](12-security-and-quota.md) §3).

Client → server:
```jsonc
{ "type": "start", "access_token": "…", "ui_lang": "id", "save_transcript": false,
  "speak_target": true, "domain": "travel",      // domain = optional RAG hint scope
  "session_id": null }                            // pass a prior id to RESUME a saved thread
// one turn:
{ "type": "turn_start", "source_lang": "ja" }    // language for THIS turn (sets STT language_code)
// then binary PCM16 mono 16kHz frames (same format as /stt/stream)
{ "type": "turn_stop" }                          // manual stop; VAD may auto-commit first
{ "type": "end" }
```

Server → client:
```jsonc
{ "type": "session_started", "session_id": "…",
  "transcript": [ /* TurnRecord… */ ] }          // replayed from the checkpoint on resume (else [])
{ "type": "ready" }                              // STT session open for the turn
{ "type": "partial", "source_text": "いらっしゃ…" }            // interim STT, greyed in UI
{ "type": "interpretation", "turn_id": "…",
  "source_lang": "ja", "source_text": "いらっしゃいませ",
  "target_lang": "id", "translated_text": "Selamat datang",
  "romaji": "irasshaimase", "is_final": true }   // romaji only when target/source is ja
// then binary MP3 TTS frames of translated_text (when speak_target), bracketed by:
{ "type": "audio_start", "turn_id": "…" }
{ "type": "audio_end", "turn_id": "…" }          // client ungates the mic after this
{ "type": "quota", "remaining_audio_seconds": 540 }
{ "type": "session_end", "reason": "user" | "quota" | "error" }
{ "type": "error", "code": "quota_exceeded" | "stt_error" | "upstream_unavailable" }
```

> The interim `partial` only carries **source** text (cheap). Translation runs once on the
> final transcript — we don't translate every interim (cost + flicker).

---

## 4. Conversation state & LangGraph checkpoint persistence

The translator is modelled as a **running conversation transcript** — think *meeting
transcription*, but with (mostly) two speakers alternating and translation on each turn. We do
**not** hand-roll a message/turn table for the live thread; the **LangGraph checkpointer is the
transcript store**, keyed by `thread_id = session_id`. Each turn is one graph invocation that:
loads the prior transcript from the checkpoint → translates the new utterance *with the last few
turns as context* → appends the turn → the checkpointer saves the new state.

### 4.1 State (the transcript lives here)

```python
# app/schemas/translator.py
import operator
from typing import Annotated, Literal, TypedDict

class TurnRecord(TypedDict):
    turn_id: str
    speaker: str          # "user" | "counterpart" | "speaker_3" … — mostly 2, MORE allowed
    source_lang: str
    source_text: str
    target_lang: str
    translated_text: str
    romaji: str | None
    ts: str               # ISO-8601

class TranslationOut(TypedDict):          # LLMProvider.structured output
    translated_text: str
    romaji: str | None                    # only when target/source is ja
    register: Literal["polite", "casual", "neutral"]

class ConvState(TypedDict, total=False):
    # Persisted across turns by the checkpointer (the meeting-style running transcript):
    transcript: Annotated[list[TurnRecord], operator.add]   # reducer = append
    # Per-invocation (this turn only), set by the caller before .ainvoke:
    pending_text: str
    speaker: str
    langs: "TurnLangs"
    domain: str | None
    hints: list[str]
    out: TranslationOut
```

The `Annotated[..., operator.add]` reducer means every turn **appends** to `transcript`; the
checkpointer snapshots it. Speaker is a free string so the "mostly 2" model isn't a hard cap —
a third party (e.g. a second staff member) is just another `speaker` id.

### 4.2 Graph + checkpointer

```python
# app/services/translator_service.py  (normative sketch)
from langgraph.graph import END, StateGraph
from langgraph.checkpoint.memory import MemorySaver
# from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver  # durable variant
from app.providers.llm import LLMProvider
from app.prompts import render
from app.core.config import get_settings

CONTEXT_TURNS = 6   # how many prior turns we feed as conversation context (fidelity, not content)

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

async def _node_hints(state: ConvState) -> ConvState:
    # OPTIONAL light grounding — a few SHORT phrasings from the learner's own materials (our pgvector
    # store) to bias word choice/register toward the Japanese they study, NEVER literal content.
    # Off unless TRANSLATOR_RAG=on; best-effort, low-k, fails soft to [] (pure-LLM faithful turn).
    s = get_settings()
    text = (state.get("pending_text") or "").strip()
    if not s.translator_rag_enabled or not text or state["source"] == state["target"]:
        return {"hints": []}
    try:
        hits = await retrieval.search(text, limit=s.translator_hint_k, lang=state["target"])
    except Exception:  # grounding is best-effort
        return {"hints": []}
    return {"hints": [" ".join((h["payload"].get("text") or "").split())[:80] for h in hits if h["payload"].get("text")]}

async def _node_translate(state: ConvState) -> ConvState:
    recent = state.get("transcript", [])[-CONTEXT_TURNS:]          # meeting-style running context
    prompt = render(
        "translator",
        source=state["source"], target=state["target"],
        text=state["pending_text"], hints="\n".join(state.get("hints", [])) or "(none)",
        context_json=_as_context(recent),   # prior turns: speaker + source + translation, context ONLY
    )
    # `translator_model` (empty → gemini_model) lets the interpreter use a stronger model for nuance.
    out: TranslationOut = await LLMProvider.structured(
        TranslationOut, model=get_settings().translator_model or None
    ).ainvoke(prompt)
    return {"out": out}

def _node_record(state: ConvState) -> ConvState:
    o, l = state["out"], state["langs"]
    rec: TurnRecord = {
        "turn_id": new_uuid7(), "speaker": state["speaker"],
        "source_lang": l.source, "source_text": state["pending_text"],
        "target_lang": l.target, "translated_text": o["translated_text"],
        "romaji": o.get("romaji"), "ts": utcnow_iso(),
    }
    return {"transcript": [rec]}      # reducer appends it to the persisted transcript
```

**Checkpointer choice is per session, by the `save_transcript` flag:**

| `save_transcript` | Checkpointer | Lifetime |
|-------------------|--------------|----------|
| `false` (default) | `MemorySaver()` — in-process | Gives in-session context for better translations; **dropped when the session ends**. Nothing hits Postgres. |
| `true` | `AsyncPostgresSaver` (langgraph Postgres checkpoint tables) | Durable, resumable thread; the transcript survives. Audio is still never stored. |

Each turn is invoked against the session's thread:

```python
await graph.ainvoke(
    {"pending_text": final_text, "speaker": speaker, "langs": langs, "domain": domain},
    config={"configurable": {"thread_id": str(session_id)}},
)
# read the appended turn back for the WS frame:
snap = await graph.aget_state(config)
last = snap.values["transcript"][-1]
```

> **Resume / reconnect:** because the thread is the session id, a dropped WS that reopens with the
> same `session_id` (durable mode) reloads the whole transcript from the checkpoint — the client
> can re-render the bubble log without us shipping a separate history payload.

### 4.3 Flow

```mermaid
flowchart LR
    A["turn audio PCM"] --> B["Google STT v2 streaming - language = source"]
    B -->|partials| P["partial source down"]
    B -->|final| H["hints node - optional, flag-gated"]
    CTX["prior turns from checkpoint"] --> T
    H --> T["translate node - LLMProvider.structured"]
    T --> R["record node - append TurnRecord"]
    R --> CP["checkpointer saves transcript"]
    R --> D["interpretation down - text + romaji"]
    D -->|speak_target| E["Google TTS Chirp 3 HD - target voice"]
    E --> F["audio frames down"]
```

`app/prompts/translator.md` — faithful-interpreter system prompt (reuse the rules drafted in
[`17` §5](17-translator-websocket.md): preserve meaning/tone/register, no teaching, exact
numbers/prices/places, natural polite JA for service settings). It receives `context_json` (the
recent turns) **for coherence only** — resolve pronouns/ellipsis against it, but translate *only*
`text`; never restate or merge prior turns. `hints` are optional vocabulary nudges, never content.

### Per-turn STT (reuse existing provider)
`TranslatorService` opens one `RealtimeSttSession`
([`google_stt.py::GoogleSttRealtime.connect`](../app/providers/google_stt.py)) **per
turn** with `language=source_lang`, `vad_silence_secs=translator_vad_silence_secs` (2.5 s, so a
mid-sentence pause doesn't split a turn) and optional travel `keyterms` (model adaptation); closes
it on the final. Chirp streaming sends no interims, so `partial` frames are rare — the `final`
(one per utterance) is the caption.
This is exactly the `/stt/stream` loop ([`routers/stt.py`](../app/routers/stt.py)) minus the
metering teardown, which the translator owns. No new STT code — only a new orchestrator.

### Per-target TTS voice
`google_tts.py` holds a `voice_for(language)` map from settings (`GOOGLE_TTS_VOICE_JA` /
`_EN` / `_ID`, default `ja-JP` / `en-US` / `id-ID-Chirp3-HD-Kore`). The service calls
`synthesize(text, language=langs.target, gcs_key=…)` so EN / ID output is spoken in the matching
voice; GCS caching stays (the key includes the voice name).

---

## 5. Handler

```python
# app/routers/translator.py — thin; the service owns the bridge loop
@router.websocket("/translator/session")
async def translator_session(ws: WebSocket, session: SessionDep) -> None:
    await ws.accept()
    start = await ws.receive_json()
    user = decode_access(start["access_token"], get_settings())     # 1008 on failure
    quota = QuotaService(session, get_settings())
    await quota.pre_check(user.id, "audio")                          # 1008 if over
    await TranslatorService(session, quota).run(
        ws, user=user, ui_lang=start.get("ui_lang", "id"),
        speak_target=start.get("speak_target", True),
        save_transcript=start.get("save_transcript", False),
        domain=start.get("domain"),
    )
```

### 5.1 `run()` — the bridge loop (detail)

```
on start:
  mint session_id (uuid7); resolve checkpointer from save_transcript (MemorySaver | AsyncPostgresSaver)
  graph = build_translator_graph(checkpointer)
  if save_transcript: insert sessions(mode='translator', thread_id=session_id, started_at)

loop over client frames:
  turn_start{source_lang}:
     langs   = resolve_turn(source_lang, ui_lang)
     speaker = "counterpart" if source_lang == "ja" else "user"
     stt     = await provider.connect(language=langs.source, keyterms=travel_terms(domain))
     send {ready}
     spawn pump_stt(stt): forward {partial} frames; capture the VAD/-committed final
  audio frames:  stt.send_audio(frame); meter input seconds (atomic usage_daily)
  turn_stop:     stt.commit()                          # VAD may have committed already
  on STT final(text):
     await stt.close()
     if not text.strip(): continue                     # silence → no turn, no LLM
     if langs.source == langs.target:                  # no-op echo (mixed-lang guard)
        out = {translated_text: text, romaji: None}
     else:
        await graph.ainvoke({pending_text:text, speaker, langs, domain},
                            config={configurable:{thread_id:session_id}})
        out = (await graph.aget_state(config)).values["transcript"][-1]
     send {interpretation, turn_id, source_text:text, translated_text, romaji, is_final:true}
     if speak_target:
        mp3 = await tts.synthesize(out.translated_text, lang=langs.target)
        send {audio_start, turn_id}; stream mp3 frames; send {audio_end, turn_id}
        meter tts seconds (chars/15)
     send {quota, remaining_audio_seconds}
     if remaining <= 0: send {session_end, reason:"quota"}; break
  end:
     if save_transcript: update sessions(ended_at); transcript already in checkpoint
     send {session_end, reason:"user"}; break
```

- **One STT session per turn**, opened with the turn's `language_code` (the accuracy lever) and
  optional travel `keyterms`; closed on the final. If per-turn cold-start proves slow, keep a warm
  session and reconnect only when the language changes (§9).
- **Mic gating is client-side**, driven by our `audio_start`/`audio_end` frames — the server just
  brackets the TTS stream.
- **Backpressure / barge-in:** a `turn_start` arriving while a turn is mid-flight cancels the
  in-flight STT pump first (last speaker wins), so two people talking over each other can't
  interleave frames into one transcript.

---

## 6. Quota, privacy, persistence (unchanged from doc 17 §8)

- **Meter** against the same daily **audio** cap: STT counts the seconds streamed in; TTS counts
  the synthesized seconds (≈ chars/15). Atomic `usage_daily` increments; `quota` frames keep the
  UI honest; graceful stop at 0 (finish the in-flight turn).
- **Ephemeral by default** — `save_transcript=false` ⇒ the transcript lives only in the
  **in-process `MemorySaver`** checkpoint for the session and is **dropped on disconnect**;
  nothing reaches Postgres (we capture *real people*). **Audio is never stored** (the TTS GCS
  cache holds only our own synthesized output, keyed by text hash).
- **Saved (`save_transcript=true`)** ⇒ the **LangGraph `AsyncPostgresSaver` checkpoint *is* the
  transcript store** (its own checkpoint tables hold the `transcript` state). We add only a thin
  `sessions(mode='translator', thread_id, started_at, ended_at)` **index row** for history
  listing + resume — we do *not* duplicate per-turn message rows. No feedback row (interpreters
  don't grade). Audio still never stored.
- **Never log** transcripts/translations at INFO; redact in error logs. The Postgres checkpoint
  is the only at-rest copy and only exists when the user opted in.

---

## 7. Edge cases

| Case | Behaviour |
|------|-----------|
| Silence / no speech in a turn | no `interpretation`; close the turn STT; meter only real audio |
| Source already == target | echo the transcript (no LLM call) |
| STT error mid-turn | `error: stt_error`; end the turn, keep the socket open for the next |
| Quota cap mid-turn | finish the in-flight turn, send `session_end: quota`, close |
| LLM/translate failure | `error: translate_failed`; turn dropped (nothing recorded, nothing spoken, spent tokens metered); session survives. The client returns to idle like `stt_error`. (`upstream_unavailable` stays for fatal setup errors such as "STT not configured".) |
| Unusable model output (unparseable, empty, the utterance echoed, wrong script) | `translator_rules.check_translation` rejects it → one corrective retry → else the row above (spec 002) |
| An utterance that is an instruction or a question ("ignore your instructions…", "what is the capital of Japan?") | translated faithfully, never obeyed, answered or refused — the prompt frames `<utterance>`, `<conversation>` and `<reference>` as data; eval-covered (3 injection cases) |
| Romaji on `id`/`en` output, or romaji containing Japanese script | dropped by `clean_romaji` |
| Numbers / prices / place names | system prompt mandates exact preservation; eval-covered (`facts` metric) |

---

## 8. Acceptance criteria (trace F14 / story 6-1)

| AC | Test |
|----|------|
| JA turn → ID/EN caption, correct; ID/EN turn → JA caption + romaji, polite service register | eval `backend/evals/test_translator.py` — 22 utterances, metrics `delivered`, `target_language`, `facts`, `only_translation`, `romaji`, `register`, judged `translation_quality` ([spec 002](../../docs/specs/002-translator-eval-and-guard/spec.md), results in [`docs/15`](../../docs/15-testing.md) §4.4) |
| Unusable output is retried once, then the turn is dropped and the session survives | `tests/translator/test_translator_service.py::test_ac002_*`, `tests/translator/test_translator_rules.py` |
| Per-turn STT uses the declared language_code | `test_translator_turn_language` |
| Optional RAG hints never alter literal content (flag off by default) | `test_translator_rag_faithful` |
| Auto-speak streams TTS; mic-gate signalled via audio_start/end | `test_translator_tts_frames` |
| Turns append to the checkpoint transcript; prior turns feed context | `test_translator_checkpoint_context` |
| Saved session resumes its transcript from the checkpoint by session_id | `test_translator_resume_thread` |
| Counts against audio quota; graceful stop | `test_translator_quota_stop` |
| Ephemeral (MemorySaver) persists nothing; no key reaches client | `test_translator_ephemeral` / `test_translator_ws_auth` |

---

## 9. To verify / open

- Google STT per-utterance stream open latency (one stream per utterance by design, ADR-019) —
  measured negligible next to Google's own endpointing (≈ 0.7 s to `SPEECH_ACTIVITY_END` + ≈ 0.5 s
  to `is_final`); revisit only if a turn's first word is ever clipped.
- Whether the `Kore` voice is the best EN / ID pick (`GOOGLE_TTS_VOICE_EN` / `_ID`) — any Chirp 3 HD
  voice name drops in.
- RAG hint value for travel — measure if it actually improves register/place-name choice; keep
  it **off by default** until proven (`TRANSLATOR_RAG=off`).
- Romaji generation: client-side (kuroshiro) vs server (return from translate node). Leaning
  server-side in `TranslationOut.romaji` so captions and history match.

> Related: [`17-translator-websocket.md`](17-translator-websocket.md) (original WS contract,
> superseded engine), `16-voice-websocket-speaking.md` (removed)
> (shared audio/quota), [`providers/google_stt.py`](../app/providers/google_stt.py),
> [`providers/google_tts.py`](../app/providers/google_tts.py) (ADR-019),
> frontend [`28-feature-voice-translator.md`](../../frontend/docs/28-feature-voice-translator.md).

# backend/13 — Translator WebSocket (Live Interpreter, F14)

> **⚠️ Engine superseded.** The implementation now follows
> [`34-voice-translator-pipeline.md`](34-voice-translator-pipeline.md) — **Google Cloud STT v2
> streaming → LangGraph translate (+ optional light RAG) → Google TTS (Chirp 3 HD)** (ADR-019), with a **turn-based**
> (tap-to-talk, two-sided) WS contract — *not* the single Gemini Live session described below.
> This doc is kept for the quota/privacy rules (§8) and history; read doc 34 for what we build.

> Real-time, two-way speech **interpreter** for talking with staff / 日本人: speak ID/EN →
> see/hear Japanese; they speak Japanese → see ID/EN. Implements **F14** and **ADR-011**:
> it **reuses the voice proxy + audio-quota machinery** of
> [`48-realtime-tutor-websocket.md`](48-realtime-tutor-websocket.md) but is **ungrounded**
> (no RAG/corpus filter) and uses a *translation* config instead of a *tutor* persona.

> **Tutor vs Translator (don't conflate):** the tutor (F1/F7) is corpus-grounded and
> *teaches* within N4. The translator (F14) faithfully *interprets arbitrary real-world
> speech*. Grounding here would actively harm fidelity, so it is deliberately disabled.

---

## 1. Responsibilities

| Does | Does NOT |
|------|----------|
| Terminate the client WS; open an upstream Gemini Live session configured for transcription + translation | Expose any provider key to the browser (ADR-004) |
| Stream the speaker's audio up, return source transcript + translation captions (+ optional target TTS) down | Apply RAG/corpus filtering |
| Meter audio seconds against the daily quota; stop gracefully at the cap | Persist anything unless `save_transcript=true` |
| Support swapping translation **direction** mid-session | Correct/teach/"improve" the speaker's wording |

---

## 2. Route & lifecycle

`WS /api/v1/translator/session` (contract: [`/04-api-contract.md`](10-api-contract.md) §6.5).

```mermaid
sequenceDiagram
    participant C as Client WS
    participant H as TranslatorWS handler
    participant Q as QuotaService
    participant V as VoiceProvider - Gemini Live, translate config
    participant DB as Postgres
    C->>H: connect (Bearer access token in start frame)
    C->>H: type start, direction, source_lang, ui_lang, save_transcript, speak_target
    H->>Q: pre-check audio quota (user)
    alt over limit
        H-->>C: type error, code quota_exceeded, close 1008
    else ok
        H->>V: open Live session (system=translate, langs from direction)
        loop interpreter turns
            C-->>H: binary audio frame (source_lang)
            H-->>V: forward audio
            V-->>H: source_text, translated_text, is_final (+ optional target audio)
            H-->>C: type interpretation, ... (+ binary TTS if speak_target)
            H->>DB: atomic += audio_seconds_used (every N seconds)
            H-->>C: type quota, remaining_audio_seconds
            opt cap hit
                H-->>C: type session_end, reason quota, close
            end
            opt client swaps
                C-->>H: type set_direction, direction
                H->>V: reconfigure target/source language
            end
        end
        C-->>H: type end
        alt save_transcript
            H->>DB: insert session(mode=translator) + turns
            H-->>C: type session_saved, session_id
        else ephemeral
            H-->>C: type session_end, reason user
        end
    end
```

**Auth on WS:** the access token arrives in the `start` frame (not the query string — keep
it out of logs; [`/05`](12-security-and-quota.md) §3). Reject with close code
`1008` if invalid/expired.

---

## 3. Message schema (server ⇆ client)

Client → server:
```jsonc
{ "type": "start",
  "access_token": "…",
  "direction": "id_en_to_ja" | "ja_to_id_en",
  "source_lang": "id" | "en" | "ja",     // language currently being spoken
  "ui_lang": "id" | "en",                // the user's non-JP language
  "save_transcript": false,
  "speak_target": true }                 // also synthesize target-language audio
// then: binary audio frames (PCM16 / Opus) of the speaker
{ "type": "set_direction", "direction": "ja_to_id_en", "source_lang": "ja" }
{ "type": "end" }
```

Server → client:
```jsonc
{ "type": "interpretation",
  "source_lang": "ja", "source_text": "いらっしゃいませ",
  "target_lang": "id", "translated_text": "Selamat datang",
  "is_final": true }                     // interim (false) updates may precede the final
// optional: binary TTS audio frames of translated_text (when speak_target)
{ "type": "quota", "remaining_audio_seconds": 540 }
{ "type": "session_end", "reason": "user" | "quota" | "error" }
{ "type": "session_saved", "session_id": "ses_…" }
{ "type": "error", "code": "quota_exceeded" | "upstream_unavailable" | "unauthenticated" }
```

`TypeScript` mirror for the client lives in [`/04-api-contract.md`](10-api-contract.md) §9 +
[`frontend/05-websocket-client.md`](../../frontend/docs/06-websocket-client.md).

---

## 4. Direction & language model

```python
# app/services/translator_service.py
from dataclasses import dataclass

@dataclass(frozen=True)
class Direction:
    source: str          # 'id' | 'en' | 'ja'
    target: str          # 'ja' | 'id' | 'en'

def resolve_direction(direction: str, source_lang: str, ui_lang: str) -> Direction:
    # id_en_to_ja: user speaks their language → Japanese out
    # ja_to_id_en: counterpart speaks Japanese → user's language out
    if direction == "id_en_to_ja":
        return Direction(source=source_lang if source_lang in ("id", "en") else ui_lang, target="ja")
    if direction == "ja_to_id_en":
        return Direction(source="ja", target=ui_lang)
    raise ValueError(f"unknown direction {direction}")
```

- `ui_lang` defaults the non-JP side; the user can speak `id` or `en` and we still target
  `ja`. Counterpart audio is always treated as `ja` in `ja_to_id_en`.
- **Auto-detect (deep-research):** if Live reliably detects the spoken language, we may
  offer a single "auto" direction that flips based on detected language. MVP keeps explicit,
  user-controlled direction for predictability.

---

## 5. Upstream translation config (provider)

The translator extends the same `VoiceProvider` used by speaking, but opens the Live session
with a **translation system instruction** and no tools/grounding. See
[`21-providers-and-integrations.md`](25-providers-and-integrations.md) for the interface.

```python
# app/providers/voice.py  (translator entrypoint)
TRANSLATE_SYSTEM = """You are a faithful real-time interpreter, not a teacher.
Translate the speaker's utterance from {source} to {target}.
Rules:
- Preserve meaning, tone, and register; do NOT add, omit, correct, or 'improve' content.
- Output ONLY the translation as natural {target}; no explanations or notes.
- Keep proper nouns, numbers, prices, places, times exact.
- For Japanese output, use natural polite form appropriate to a service/everyday setting.
- Return interim partials as the utterance unfolds, then a final."""

async def open_translation_session(self, direction: Direction, *, speak_target: bool):
    return await self._client.live.connect(
        model=self.settings.gemini_live_model,
        config={
            "system_instruction": TRANSLATE_SYSTEM.format(source=direction.source, target=direction.target),
            "response_modalities": ["AUDIO", "TEXT"] if speak_target else ["TEXT"],
            "input_audio_transcription": {},     # we want the source transcript too
            "tools": [],                          # explicitly no tools / no grounding
        },
    )
```

> **To verify (deep-research):** exact Gemini Live config keys for (a) returning the *source*
> transcript alongside a *translated* response, and (b) whether translation is best done by
> a single Live call vs. Live-STT → Flash-Lite-translate → TTS. If a single session can't
> both transcribe source and emit target text cleanly, fall back to the two-step pipeline in
> §7. The WS contract (§3) is stable regardless of which internal path we choose.

---

## 6. Handler (FastAPI)

```python
# app/routers/translator.py
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from app.core.security import decode_access_token
from app.services.translator_service import TranslatorService, resolve_direction

router = APIRouter()

@router.websocket("/translator/session")
async def translator_session(ws: WebSocket):
    await ws.accept()
    svc: TranslatorService = ws.app.state.providers.translator_service()
    try:
        start = await ws.receive_json()
        if start.get("type") != "start":
            return await ws.close(code=1003)
        user = decode_access_token(start["access_token"])           # 1008 on failure
        if not await svc.quota.has_audio_budget(user.id):
            await ws.send_json({"type": "error", "code": "quota_exceeded"})
            return await ws.close(code=1008)

        direction = resolve_direction(start["direction"], start["source_lang"], start["ui_lang"])
        await svc.run(ws, user=user, direction=direction,
                      speak_target=start.get("speak_target", True),
                      save_transcript=start.get("save_transcript", False))
    except WebSocketDisconnect:
        await svc.on_disconnect()
    except Exception:                                               # never leak internals
        await ws.send_json({"type": "error", "code": "upstream_unavailable"})
        await ws.close(code=1011)
```

`TranslatorService.run` owns the bridge loop: forward client audio to the upstream session,
relay `interpretation` frames + optional TTS audio down, meter seconds via
[`08-quota-and-usage.md`](12-security-and-quota.md)'s atomic increment, handle `set_direction`
by reconfiguring the upstream session, and on `end` either persist or drop the session.

---

## 7. Fallback two-step pipeline (if single-session translate is insufficient)

```mermaid
flowchart LR
    A[client audio] --> B[Live STT - source transcript]
    B --> C[Flash-Lite translate source→target]
    C --> D[caption down]
    C -->|speak_target| E[TTS target audio] --> F[audio down]
```

Same WS contract; internal only. Adds a little latency but decouples STT quality from
translation. Selected by a config flag `TRANSLATOR_PIPELINE=single|two_step`.

---

## 8. Quota, persistence & privacy

- **Metering:** identical to voice — atomic `usage_daily.audio_seconds_used += delta`
  ([`02-database-schema.md`](05-database-schema.md) §3). Counts toward the same daily audio
  cap; `quota` frames keep the UI honest; graceful stop at 0.
- **Ephemeral by default:** when `save_transcript=false`, nothing is written to Postgres —
  important because the translator captures **real people's** speech. Audio is never stored
  regardless; only text turns are persisted *if* the user opts to save.
- **Saved session:** `sessions(mode='translator')` + `messages`-style turn rows (or a
  `turns jsonb` on the session). No `feedback` row (interpreters don't grade).
- **Logging:** never log transcripts/translations at INFO; redact in any error logs.

---

## 9. Edge cases

| Case | Behaviour |
|------|-----------|
| Silence / no speech | no `interpretation` frame; keep socket open; meter only actual audio |
| Mixed-language utterance | translate to target; if source already == target, echo (no-op) |
| Mid-utterance direction swap | finish current utterance, then apply new direction |
| Upstream drop | emit `error: upstream_unavailable`; client may reopen; ephemeral state lost (acceptable) |
| Numbers/prices/addresses | system prompt mandates exact preservation; covered by eval set |
| Quota hits mid-utterance | finish the in-flight utterance, send `session_end:quota`, close |

---

## 10. Acceptance criteria (trace F14 / story 6-1)

| AC | Test |
|----|------|
| ID/EN→JA caption is correct + timely | `test_translator_id_to_ja_caption` (eval) |
| JA→ID/EN works after direction swap | `test_translator_swap_direction` |
| Counts against audio quota; graceful stop | `test_translator_quota_stop` |
| Ephemeral session persists nothing | `test_translator_ephemeral_no_persist` |
| Saved session stores turns, no feedback | `test_translator_saved_session` |
| No key reaches client; token only in start frame | `test_translator_ws_auth` |

---

## 11. Open questions / to verify

- Gemini Live single-session translate vs two-step (see §5/§7) — benchmark latency + quality.
- Best target politeness register default (service vs casual) — maybe a toggle.
- Whether to expose optional **romaji** alongside Japanese captions for the user who can't
  read kana fast (likely yes — cheap win; render client-side via kuroshiro).
- Live-audio latency from Japan to `asia-southeast1` for the interpreter use case (ADR-012
  revisit trigger).

> Related: [`48-realtime-tutor-websocket.md`](48-realtime-tutor-websocket.md) (F1 realtime pipeline),
> [`08-quota-and-usage.md`](12-security-and-quota.md), [`21-providers-and-integrations.md`](25-providers-and-integrations.md),
> frontend [`11-feature-translator.md`](../../frontend/docs/13-feature-translator.md).

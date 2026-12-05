# backend/48 — Realtime AI Tutor: WebSocket + duplex pipeline (F1)

> The **plumbing** of the realtime **AI Tutor**: the api terminates the client WebSocket, runs a
> continuous **Google STT v2 → our agent ([`47`](47-realtime-tutor-agent.md)) → Google TTS (Chirp 3 HD)**
> loop, streams captions + audio back, handles **barge-in** (the learner can cut the tutor off
> mid-sentence, Jarvis-style), meters audio + tokens, and persists the transcript. Google Cloud
> Speech is **STT/TTS only** (ADR-019); the conversation is ours (ADR-004, ADR-011, ADR-015).
>
> Sibling: the agent itself ([`47`](47-realtime-tutor-agent.md)). Contract mirror:
> [`10-api-contract.md`](10-api-contract.md) §6.7. This **supersedes** the Gemini-Live engine in
> `16-voice-websocket-speaking.md` (removed) as the F1 implementation
> (same pivot the translator made: [`17`](17-translator-websocket.md) → [`34`](34-voice-translator-pipeline.md)).

---

> **Two engines since spec 004c (2026-11-16).** This document describes the **classic** engine
> (speech-to-text → our graph → text-to-speech, tap-to-talk), the default for every user. A
> second, **live** engine — open microphone, interruptible, a Gemini Live session relayed by
> `app/services/tutor_live_service.py` — runs for users an admin has activated. Its design is
> [`docs/specs/004-tutor-duplex-voice/design-option-b.md`](../../docs/specs/004-tutor-duplex-voice/design-option-b.md),
> its spec [`004c`](../../docs/specs/004c-tutor-live-engine/spec.md), its frames
> [`10`](10-api-contract.md). Known stale statements below (the 900 ms latency target, `barge_in`
> from a client voice-activity hint, `mode: open_mic`) are listed in the analysis §2.4.

## 1. Responsibilities

| Does | Does NOT |
|------|----------|
| Terminate the client WS; auth in the `start` frame (never URL) | Expose GCP/Gemini credentials to the browser (ADR-004) |
| Run a **half-duplex, turn-taking** STT→agent→TTS loop (one voice at a time, §5) | Use Gemini Live or a hosted voice agent |
| Stream `tutor_caption` deltas + binary TTS as the agent generates | Wait for a full reply before speaking (it pipelines, §6) |
| **Mute the mic + drop STT finals while the tutor speaks** (no self-hearing, §5) | Transcribe its own voice, or feel like 2–3 people talking |
| Meter audio seconds (STT in + TTS out) **and** agent tokens; graceful stop at cap | Store raw audio |
| Persist transcript + session recap (if enabled) | Mint SRS cards (retired F2) |

---

## 2. Route, transport, lifecycle

`WS /api/v1/tutor/session` — handler `app/routers/tutor.py`, orchestrator
`app/services/tutor_service.py`. (The retired F7 `/tutor/ask` REST is gone; the `/tutor`
namespace is the learner's realtime tutor.)

- **Up:** one JSON `start` frame, then **continuous binary PCM16 mono 16 kHz** mic frames
  (browser AudioWorklet, FE [`06`](../../frontend/docs/06-websocket-client.md)), plus occasional
  JSON control frames (`barge_in`, `pause`, `resume`, `end`).
- **Down:** JSON control/caption frames **and** binary MP3 TTS frames, bracketed by
  `audio_start`/`audio_end`.
- **Mode: tap-to-talk** (revised 2026-06-15). The FE streams mic audio **only while the learner is
  holding a recording turn** (tap to start; the server VAD auto-stops on a pause, §5.1, or the FE
  sends `commit` on tap-again). The mic is closed the rest of the time, so the tutor can never
  record its own voice — the real root cause of the "2–3 people" bug. (Continuous open-mic + the
  `_busy` gate is kept as defence in depth.)

```mermaid
sequenceDiagram
    participant C as Client WS
    participant H as Tutor service
    participant Q as QuotaService
    participant S as Google STT
    participant G as Tutor agent graph
    participant T as Google TTS
    C->>H: start, access_token, scenario_id, lesson, ui_lang, mode
    H->>Q: pre-check audio + tokens
    alt over limit
        H-->>C: error, code quota_exceeded, close 1008
    else ok
        H->>H: load profile, warm lesson context, seed director plan
        H->>G: open thread, greet
        H-->>C: session_started, then greeting caption + audio
        loop conversation
            C-->>H: binary mic PCM
            H->>S: forward audio
            S-->>H: partial transcript
            H-->>C: stt_partial, text
            S-->>H: final transcript on VAD pause
            H-->>C: learner_final, text, furigana
            H->>G: astream turn, pending_text
            G-->>H: clause chunks, then side channel
            H->>T: synthesize each clause
            H-->>C: tutor_caption deltas, audio_start, binary mp3, audio_end
            H-->>C: scaffold and correction chips, quota
            opt learner speaks during TTS
                H->>H: barge-in, cancel agent and TTS, truncate
                H-->>C: barge_in, at
            end
        end
        C->>H: end
        H->>G: request session recap
        H-->>C: recap, then session_end, reason user
    end
```

Auth: `decode_access(start["access_token"])` → `1008` on failure (mirrors doc 16/34). Furigana on
captions is server-side (kuroshiro/JmdictFurigana, doc 19, or Flash-Lite for live text).

---

## 3. Session open — warm the context once

The cold-start work happens **before** the first learner turn so steady-state turns are fast:

```python
# app/services/tutor_service.py  (open)
async def open(self, ws, *, user, scenario_id, lesson, ui_lang, mode, self_report=None):
    await self.quota.pre_check(user.id, "audio")            # refuse before any upstream cost
    await self.quota.pre_check(user.id, "tokens")
    profile = await self.profiles.load(user.id)             # rank/XP, kanji known, lesson progress
    warm = await asyncio.gather(                            # parallel cold-start fetches
        self.content.lesson_vocab(lesson),                  # free_talk → ground in lessons 1-3 vocab (foundational), deduped[:50]
        self.content.lesson_grammar(lesson),
        self._recent_weak_points(user.id),                  # cross-session: top themes from this learner's last 5 tutor recaps (§8)
    )
    placement = placement_from(profile, self_report)        # cold-start origin (doc 47 §4.1)
    state0 = seed_state(scenario_id, lesson, ui_lang,
                        level=resolve_level(profile, LiveSignal.empty(), placement),
                        placement=placement, warm=warm,
                        plan=plan_for(scenario_id, warm.grammar))  # [] when scenario_id is None/free_talk
    self.session_id = uuid7()
    self.graph = await get_tutor_graph()                    # shared, checkpointed (doc 47 §2)
    await self.graph.aupdate_state(self._cfg(), state0)     # session-constant + director plan
    self.stt = await self.providers.stt.connect(language=None, keyterms=(warm.vocab or [])[:30],
                                                vad_silence_secs=vad, min_speech_ms=_MIN_SPEECH_MS)
    await self._greet(ws, state0)                           # tutor speaks first (director step 0)
    await ws.send_json({"type": "session_started",
                        "session_id": str(self.session_id), "level": state0["level"],
                        "session_secs": self.settings.tutor_session_secs})  # 3-min countdown cap (§5.2)
```

`keyterms` from the lesson vocab measurably improves STT on the very words the learner is meant
to practice. STT runs **language-auto-detect** (`language=None`, §5.1) so an English code-switch
("how do you say…") transcribes instead of freezing; `keyterms` still bias Japanese recognition. The **greeting matches the learner's local time of day** — `_greeting_word(hour)` from
their timezone (`users.timezone`, fallback `default_timezone`) seeds おはようございます / こんにちは /
こんばんは into the greet prompt. One STT session stays **open for the whole conversation**; the
**mic is tap-to-talk** (§2) so audio only flows while the learner is recording. A **background**
warm-up (`_personalize_warm_bg`, own session) then LLM-curates fresh, level-appropriate vocab for
the session and swaps it into `warm_*` (doc 47 §3.1) — no added latency to this greeting.

---

## 4. The turn loop

```python
# app/services/tutor_service.py  (steady state, outline)
async for frame in self._frames(ws):
    if frame.is_audio:
        await self.stt.send_audio(frame.bytes)
        self._meter_audio_in(frame)                         # atomic usage_daily (doc 12)
    elif frame.json["type"] == "barge_in":                  # client-side VAD hint (belt + braces)
        await self._interrupt()
    elif frame.json["type"] == "end":
        break

# STT callbacks (pump task)
async def _on_partial(self, text):  await self.ws.send_json({"type": "stt_partial", "text": text})
async def _on_final(self, text):
    if not text.strip(): return                             # silence → no turn
    await self.ws.send_json({"type": "learner_final", "text": text,
                             "furigana": await self._furigana(text)})
    await self._run_turn(text)
```

`_run_turn` consumes the agent's **dual stream** (`custom` = clause/side chunks, `values` =
final state) and hands clauses to TTS as they arrive:

```python
async def _run_turn(self, text):
    self._turn = asyncio.current_task()                     # cancelable for barge-in (§5)
    turn_id = uuid7()
    spoken_through = []
    cfg = self._cfg()
    await self.ws.send_json({"type": "tutor_caption", "turn_id": str(turn_id),
                             "delta": "", "is_final": False})
    await self.ws.send_json({"type": "audio_start", "turn_id": str(turn_id)})
    async for mode, chunk in self.graph.astream(
            {"pending_text": text, "history": self._recent()}, cfg,
            stream_mode=["custom", "values"]):
        if mode == "custom" and chunk["kind"] == "clause":
            await self.ws.send_json({"type": "tutor_caption", "turn_id": str(turn_id),
                                     "delta": chunk["text"], "is_final": False})
            mp3 = await self.providers.tts.synthesize(chunk["text"], lang="ja")  # cached, doc 34
            await self._send_audio(mp3)                     # binary frames; meter TTS seconds
            spoken_through.append(chunk["text"])
        elif mode == "custom" and chunk["kind"] == "side":
            await self._emit_side(chunk)                    # scaffold + correction chips
    await self.ws.send_json({"type": "audio_end", "turn_id": str(turn_id)})
    await self.ws.send_json({"type": "tutor_caption", "turn_id": str(turn_id),
                             "delta": "", "text": "".join(spoken_through), "is_final": True})
    await self._emit_quota()
    self._turn = None
```

> **Pipelining is the whole point.** Clause 1's audio is already playing in the browser while the
> Flash model is still writing clause 2 and TTS is synthesizing it. The learner perceives a
> talking tutor, not a request/response box. TTS clauses are sent in order; the FE schedules them
> gaplessly (FE [`06`](../../frontend/docs/06-websocket-client.md) playback).

After the turn's final `values`, the service compares the committed `level` to the previous one
(hysteresis lives in the agent, doc 47 §4.1); on a change it emits `{ "type":"pace","direction":… }`
so the FE can show a wordless "adjusting to you" cue — **never** a band name.

---

## 5. Half-duplex turn-taking — one voice at a time

> **Refactor (2026-06-15, after live testing).** The original full-duplex "Jarvis barge-in" design
> made the tutor **talk to itself**: with the mic open during TTS, the tutor's own voice (even with
> browser echo-cancellation) leaked back into STT, committed a `final`, and fired *another* turn —
> so it felt like **2–3 people talking over each other, too fast**. A learning tutor is a patient,
> turn-taking teacher, not a barge-in voice assistant. So the loop is now **half-duplex**.

The rule: **the mic is muted while the tutor is thinking or speaking.** A single `self._busy`
gate, held for the whole turn (LLM + every TTS clause) plus a short cooldown for the audio tail:

```python
# app/services/tutor_service.py
# _pump_client:  if k == "audio" and (self._paused or self._busy): continue   # don't forward mic
# _pump_events:  if t == "final"  and self._busy: continue                    # drop echo / over-talk
# _process_finals:
#     self._busy = True
#     try:    await self._run_turn(...)         # think + speak the whole reply
#     finally:
#         await asyncio.sleep(0.4)              # cooldown: let the TTS tail's echo settle
#         self._busy = False                   # mic re-opens → learner's turn
```

Consequences:

- **No self-hearing.** STT receives no audio while the tutor talks, so it can't transcribe the
  tutor and spawn phantom turns. This is the single fix for "2–3 people".
- **One reply per utterance (coalescing).** VAD can split one breath into several `final` events;
  `_process_finals` drains all queued finals and folds them into **one** learner turn, so the tutor
  answers once, not three times.
- **Calm, not racing.** The learner speaks → tutor listens → tutor answers + asks one question →
  learner speaks. The greeting also runs under `_busy` (+ cooldown) so its echo is dropped.

**Optional explicit interrupt.** A client `{ "type":"barge_in" }` frame (e.g. a "stop" button)
still cancels the in-flight turn via `_interrupt`, which truncates the tutor's memory to the
clauses actually spoken (doc 47 §7) and emits `{ "type":"barge_in" }` so the FE flushes playback.
This is **opt-in** and never auto-triggered from VAD — the default UI does not send it. Browser
`echoCancellation` + `noiseSuppression` (FE `getUserMedia`) remain on as defence in depth.

### 5.1 Turn detection & endpointing — don't cut off a thinking beginner

We drive **Google STT only** (STT v2 `chirp_2`, one short stream per utterance — ADR-019), so
end-of-turn is **our** decision, not a hosted agent's and not Google's voice-activity *timeouts*
(which close the stream). Google reports `SPEECH_ACTIVITY_BEGIN` / `SPEECH_ACTIVITY_END`; the
silence window below is counted from the **speech-end offset** it reports (audio time), a new
`BEGIN` cancels it, and when it fires the stream is half-closed → Google flushes → **one** `final`.
Chirp sends **no interim results**, so `stt_partial` is rare — the `final` is the caption. Silence-only VAD is the classic failure mode for learners: a beginner groping for a
word pauses 1–2 s, and a naive 500–800 ms timeout **cuts them off mid-thought** (prior art, doc 47
§10). Our endpointing is therefore **level-adaptive** and **semantically aware**:

Because the loop is half-duplex (§5) there is **no rush** — the learner is never racing the tutor —
so the windows are generous:

| Signal | Rule |
|--------|------|
| **Speech-onset gate** (`min_speech_ms` ~350) | breaths / clicks / short noises don't register as speech, so they can't start a turn or break the flow (kanji recall keeps 50 ms for short words; conversation raises it) |
| **Adaptive silence window** (`_VAD_BY_LEVEL`) | end-of-turn silence scales with `level`: **beginner ~3.0 s**, developing ~2.4 s, confident ~1.8 s — generous, so a learner thinking mid-sentence isn't cut off |
| **Noise-final filter** | a committed `final` shorter than `_MIN_FINAL_CHARS` (≈ a 1-char "あ" / blip) is dropped, never a turn |
| **Final coalescing** | if VAD still splits one breath into several finals, `_process_finals` folds all queued finals into ONE learner turn (§5) — a pause never becomes two replies |
| **No autonomous nudge** (reply, never prompt) | the tutor **only ever responds to something the learner said** — it never queues an unprompted turn when the mic is quiet. A shy learner moves the conversation with the explicit **Hint** control (the `\x00hint` sentinel, §5), which makes the *next* learner-initiated turn a tutor encouragement + one easy phrase. Quiet ≠ a turn; the session simply waits (until the countdown, §5.2). |
| **Language auto-detect** (code-switch) | we `connect(language=None, …)` so STT auto-detects per utterance — an English aside ("iee, how to say…") transcribes cleanly instead of being forced through `ja` and freezing. `keyterms` still bias Japanese recognition |
| **Semantic completeness gate** (future) | a "finished thought?" check (trailing 〜て/〜が/〜けど) could extend the window; not needed yet given the gates above |

```python
# app/services/tutor_service.py  (the patience gates — VAD does the commit; we tune + filter it)
_VAD_BY_LEVEL = {"beginner": 3.0, "developing": 2.4, "confident": 1.8}   # silence → commit (our gate on Google's activity events)
_MIN_SPEECH_MS   = 350    # connect(..., min_speech_ms=…) — onset gate: ignore breaths/clicks
_MIN_FINAL_CHARS = 2      # drop a 1-char noise "final" instead of starting a turn
_HINT = "\x00hint"        # the ONLY tutor-initiated turn — and only on an explicit Hint tap
```

> The "feels polite" lever for non-Japanese beginners: a high onset gate + a generous silence
> window + a noise filter mean the tutor **waits like a patient human** and isn't tripped by a cough
> or a thinking pause. It **never talks over a quiet learner and never nags** — silence just waits.
> The FE shows a calm "take your time" affordance plus the session countdown (§5.2); see FE
> [`35`](../../frontend/docs/35-feature-ai-tutor-realtime.md) §5.

### 5.2 Session countdown — bound the connection, separate from progress

Each session runs a fixed **wall-clock countdown** (`tutor_session_secs`, default **180 s = 3 min**),
enforced server-side via `asyncio.wait_for(self._stop.wait(), timeout=…)`. When it elapses the
service sets `_end_reason = "time"`, delivers the recap, and closes — so a learner who goes quiet (or
walks away) never holds an idle, metered WebSocket open indefinitely.

> **Graceful end mid-reply (don't freeze the UI).** If the countdown elapses while a reply is
> in-flight, the service does NOT cut it off and immediately send the recap — that raced two writers
> on the one WebSocket (the streaming turn + the recap), the recap/`session_end` never landed, and
> the FE froze on a half-streamed caption. Instead it sets `_stop` (no new turns), **awaits the
> in-flight turn to finish** (`asyncio.shield`, bounded ~12 s), and only then sends recap +
> `session_end:time`. The in-flight turn must be fully awaited before any teardown send, so there is
> never a concurrent write to the socket.

This is **not** the progress/streak meter. **Progress** is driven by actual STT/TTS audio seconds
(§7 — the daily-streak threshold); the **countdown** is purely a connection bound. A session can hit
0:00 having logged little audio (mostly silence ⇒ no streak), or earn the streak well before the
countdown ends. The cap rides to the FE in the `session_started` frame (`session_secs`) so the
header clock counts down in lock-step; the FE never invents the duration.

---

## 6. Latency budget (Singapore, steady state)

| Stage | Target | How |
|-------|--------|-----|
| Learner stops → STT `final` | ≈ gate value, **min ≈ 2 s*** | Google STT v2 `chirp_2`: ≈ 0.7 s to `SPEECH_ACTIVITY_END` + ≈ 0.5 s to `is_final` + flush, even at a 0 s gate; *the level-adaptive patience window (§5.1) sits on top — beginners are waited on, by design |
| `final` → agent first clause | 300–500 ms | Flash streaming; `understand`/`retrieve` skipped on the fast path (doc 47 §2.1); warm context |
| First clause → first TTS audio out | ~150 ms | per-clause synth over the async grpc client (see below); cache skipped for conversational clauses |
| **Felt: end-of-speech → first tutor audio** | **< ~900 ms** | the three above pipeline, not sum-then-send |
| Barge-in → playback stops | < 120 ms | client VAD hint + immediate FE flush on `barge_in` |

Tactics: warm context (§3), fast-path skip (doc 47 §2.1), clause-level streaming (§4), and one
`RealtimeSttSession` for the whole conversation (it opens a short Google stream per utterance
internally, ADR-019).

> **No STT idle socket, no keepalive.** With one Google stream per utterance there is nothing to keep
> warm between turns: a long pause (the learner reading / scrolling) simply has no stream open, and
> the next mic frame opens a fresh one. The former silence-trickle keepalive (every 8 s) is
> **removed**; nothing is billed between turns.

> **TTS must never block the event loop (the "thinking too long" stall).** A synchronous TTS call
> inside a coroutine freezes the *entire* asyncio loop for the whole synthesis — stalling
> `_pump_client` (mic/`commit`/`end`), `_pump_events` (STT), and the countdown timer — and a reply
> streams **many** clauses. `GoogleTts` uses the **async grpc client**
> (`TextToSpeechAsyncClient.synthesize_speech`), so the loop keeps servicing STT/WS while a clause
> synthesizes; no thread hop needed. Second, the tutor passes `use_cache=False`: conversational
> clauses are unique + ephemeral, so the GCS cache always misses — the lookup (signed-url + GET 404)
> and the upload were pure latency on the critical path. The kanji-reading / translator paths keep
> the cache (repeated, replayable audio).

> **TTS naturalness — don't let one reply sound stitched from different takes.** Chirp 3 HD keeps
> **one consistent voice** across clauses (there are no `previous_text` / `stability` knobs to tune);
> we still chunk on **sentence enders only** (`。！？!?.` — doc 47 `_BOUNDARY`), not commas, so each
> synth is a whole sentence with continuous intonation. (Bilingual replies still shift accent at the
> JA↔`{ui_lang}` boundary; that's inherent to teaching in two languages.)

---

## 7. Metering + quota

Same daily **audio** cap as speaking/translator, plus the agent's **tokens**:

| Metered | Operation (usage_events) | Counted |
|---------|--------------------------|---------|
| STT streamed mic seconds | `tutor_stt` | elapsed audio in (not wall-clock; silence not charged) |
| TTS synthesized seconds | `tutor_tts` | ≈ chars / 15 per clause |
| Agent turn tokens | `tutor_turn` | `usage_from_raw` from `respond` (+ side-channel) |

- **Pre-check** audio **and** tokens at open (§3); refuse with `quota_exceeded` before any
  upstream socket (no cost on a blocked session).
- **Atomic** `usage_daily` increments mid-stream (doc 08 §3); `{ "type":"quota",
  "remaining_audio_seconds":N }` after each turn keeps the FE honest.
- **Daily streak:** once a session's cumulative conversation audio (STT + TTS) clears
  `tutor_streak_min_secs` (≈30 s), the service logs a `sessions(mode='tutor')` row and fires the
  once-per-day 🔥 `streak.earned` popup via the global notification bus (`notify_streak_if_earned`,
  `source="tutor"`) — the same loop the translator uses; a `mode <> 'translator'` sessions row is a
  streak day (doc 33). Sessions under the threshold log nothing, so an accidental open doesn't count.
  The popup is **fired off the turn's critical path on its OWN session** (`_notify_streak_bg`,
  fire-and-forget via `session_scope()`): the recompute + bus publish can take a beat (GCP pub/sub),
  and inlining it on the shared session under `_busy=True` used to **stall the next turn** ("thinking"
  hangs after the streak modal). A missed/late popup is recoverable; a stalled conversation is not.
- **Cap hit mid-session → one-button end (not an auto-kill).** After each turn `_emit_quota_or_cap`
  re-checks **both** caps (audio seconds AND agent tokens). On either, the service does NOT yank the
  session — it sends `{ "type":"quota_exceeded", "kind":"audio"|"tokens" }` and **refuses further
  metered input** (`_pump_client`/`_pump_events` drop audio/commit/hint/finals while
  `_quota_blocked`), so cost can't run past the limit. The FE shows a modal with one **"End session"**
  button → the learner ends it → recap + `session_end` (reason `quota`, since `_cap_hit` is set). The
  countdown still bounds an unattended modal. (The tutor has no degraded mode — unlike kanji, which
  falls back to typing / cached glosses — so the clean UX is acknowledge-and-wrap-up.)
- **Refuse-at-open** is unchanged: if a cap is already exhausted when the socket opens, the route
  closes with `{ "type":"error","code":"quota_exceeded" }` (no session, FE shows the blocked card).
- Global soft token ceiling (doc 12 §5) still applies to the agent's Flash calls.

---

## 8. Persistence + recap

- **Transcript capture (as built):** the service owns the in-memory transcript per turn; at teardown
  (`_record_activity`) it writes it to **`sessions.transcript`** (JSONB) on the `mode='tutor'` row,
  whose `id` is the `session_id` the FE saw — so `GET /tutor/sessions/:id` returns the saved
  conversation + how long it lasted (`ended_at − started_at`). The structured recap is persisted
  alongside it in **`sessions.recap`** (JSONB, migration `0058`). Only sessions that cleared the
  streak threshold (≈30s, §7) get a row, so trivial opens aren't stored. **Audio is never stored.**
- **Recap is an evaluation, not a scoreboard.** On `end`/quota-stop/time-out, one structured call
  (`tutor_recap.md`, Flash) reads the session's `corrections` (themes), cleared director goals, and
  conversation, and returns an **encouraging coaching summary** — what went well, what to work on,
  and one concrete takeaway to practice (`RecapOut` = `wins` + `improve` + `tip`) →

```jsonc
{ "type":"recap", "session_id":"…",
  "wins":    ["完了した自己紹介","使えた:〜たいです"],       // localized to ui_lang
  "improve": ["は と が の使い分けを練習","文を短く区切る"], // concrete, grounded in correction themes
  "tip":     "「〜が好きです」を使ってみよう",               // one phrase/pattern to try next time (ja)
  "corrections": [ {"original":"…","fixed":"…","note":"…","tag":"particle_wa"} ],
  "minutes": 4, "duration_secs": 215, "level_end": "developing" }
```

The recap's correction **themes** are the cross-session retention loop: `_recent_weak_points` tallies
them across the learner's last 5 tutor recaps and seeds `weak_points` into the **next** session's
persona (§3, doc 47 §3) — so the tutor keeps coaching the same rough edges until they improve. No
auto-mint cards (retired F2).

---

## 9. Frame protocol (full)

**Client → server**
```jsonc
{ "type":"start", "access_token":"…",
  "scenario_id":"jibun_shoukai",            // null OR "free_talk" → open conversation (materials optional, doc 47 §5.1)
  "lesson":46,                              // null → no grounding (free talk / no chapter)
  "ui_lang":"en", "mode":"open_mic",
  "self_report":null,                       // optional onboarding placement: "beginner"|"developing"|"confident" (doc 47 §4.1)
  "save_transcript":false,
  "session_id":null }                       // pass prior id to RESUME
// then, ONLY while the learner is recording (tap-to-talk): base64 `audio` frames
{ "type":"audio", "audio_base64":"…", "duration_ms":256 }
{ "type":"commit" }                         // tap-again-to-stop → commit the segment now (don't wait for VAD)
{ "type":"hint" }                           // "Don't know what to say?" → un-capped encouragement turn
{ "type":"barge_in" }                       // optional explicit interrupt (default UI doesn't send it, §5)
{ "type":"pause" }                          // stop forwarding mic (mute), keep socket
{ "type":"resume" }
{ "type":"end" }
```

**Server → client**
```jsonc
{ "type":"session_started", "session_id":"…", "level":"beginner",
  "session_secs":180,                       // 3-min countdown cap (§5.2) — FE header counts down from this
  "transcript":[ /* TurnMsg… on resume, else [] */ ] }
{ "type":"stt_partial", "text":"おはよ…" }                 // interim, greyed in UI
{ "type":"learner_final", "turn_id":"…", "text":"おはようございます", "furigana":"おはようございます" }
{ "type":"learner_meta", "turn_id":"…", "romaji":"watashi wa fadori desu", "en":"I am Fadli" }  // backfills the learner bubble ("Did you mean"); romaji is server-authored (handles kanji)
{ "type":"tutor_caption", "turn_id":"…", "delta":"おはよう！", "is_final":false }   // typed-out subtitle
{ "type":"tutor_caption", "turn_id":"…", "delta":"", "text":"おはよう！元気？", "is_final":true,
  "reply_romaji":"ohayō! genki?", "reply_en":"Good morning! How are you?" }   // comprehension helpers (romaji + EN)
{ "type":"audio_start", "turn_id":"…" }
// then: binary MP3 TTS frames of the clauses, in order
{ "type":"audio_end", "turn_id":"…" }
{ "type":"scaffold", "want":"good morning", "say_ja":"おはようございます", "romaji":"ohayō gozaimasu" }
{ "type":"correction", "original":"わたしは行く です", "fixed":"わたしは行きます",
  "note":"drop です after a verb", "tag":"verb_form" }
{ "type":"barge_in", "at":1840 }            // server cut TTS at 1840ms; FE flush playback
{ "type":"pace", "direction":"slower" }     // "slower"|"faster" — committed level change; FELT cue only, NEVER a band name (doc 47 §4)
{ "type":"quota", "remaining_audio_seconds":540 }
{ "type":"quota_exceeded", "kind":"audio" }  // "audio"|"tokens" — daily cap hit MID-session → FE end modal (§7); no more metered turns
{ "type":"recap", "session_id":"…", "wins":[…], "improve":[…], "tip":"…", "corrections":[…],
  "minutes":4, "duration_secs":215, "level_end":"developing" }   // evaluation (§8)
{ "type":"session_end", "reason":"user" }   // "user" | "time" (3-min countdown, §5.2) | "quota" | "error"
{ "type":"error", "code":"quota_exceeded" } // | "stt_error" | "tts_error" | "upstream_unavailable"
```

> All wire JSON is `snake_case`; ids UUIDv7; times RFC-3339 UTC. The `scaffold` chip carries the
> product owner's "if you wanna say X, say Y" moment as structured data, so the FE renders it as a
> distinct hint (FE [`35`](../../frontend/docs/35-feature-ai-tutor-realtime.md) §4) — it is **not**
> read aloud.

---

## 10. Edge cases

| Case | Behaviour |
|------|-----------|
| Quota 0 at open | refuse before opening STT/agent (no upstream cost) |
| STT drop mid-session | notify `stt_error`; reconnect STT, keep agent thread; resume on next audio |
| TTS failure on a clause | skip audio for that clause, keep the caption (text still teaches); `tts_error` once |
| Agent/LLM 502 | finish gracefully; `upstream_unavailable`; transcript preserved in checkpoint |
| Long silence | meter only real audio; keep session open and **quiet** (tutor never auto-prompts, §5.1); the countdown still runs |
| Countdown elapsed (3 min) | `_end_reason="time"`; deliver recap, then `session_end:time` + close (§5.2) — bounds an idle metered socket |
| Cap hit mid-turn | finish the current clause, then `session_end:quota` + recap |
| Client disconnect | flush metered seconds; best-effort recap from partial transcript |
| Cloud Run WS max duration | resumable via `session_id` (checkpoint thread) — same concern as doc 16 §9 |

---

## 11. Acceptance criteria (trace F1 stories 1-1..1-4, F10)

| AC | Test |
|----|------|
| Token only in `start` frame; no provider key client-side | `test_tutor_ws_auth` |
| First tutor audio < budget after learner stops (eval) | `test_tutor_latency_first_audio` |
| Clauses stream + play in order while reply still generating | `test_tutor_clause_pipeline` |
| Learner speech during TTS cancels agent + TTS, FE flushes | `test_tutor_barge_in_cancels` |
| Barge-in truncates persisted tutor turn to spoken clauses | `test_tutor_barge_in_truncates` |
| Endpointing waits longer for a beginner; an unfinished utterance extends the window | `test_tutor_endpointing_adaptive` |
| Start with no scenario/lesson opens a free-talk session (no error) | `test_tutor_free_talk_start` |
| Audio (STT+TTS) + tokens metered; cap → graceful stop + recap | `test_tutor_meter_graceful_stop` |
| Ephemeral by default; nothing persisted unless save_transcript | `test_tutor_ephemeral` |
| Resume replays transcript from checkpoint | `test_tutor_resume` |

---

## 12. References (the research behind F1)

Engineering + pedagogy sources that shaped the agent (doc 47 §10) and this pipeline:

- **Turn detection / barge-in** — LiveKit, *Turn Detection for Voice Agents: VAD, Endpointing, and Model-Based Detection* — https://livekit.com/blog/turn-detection-voice-agents-vad-endpointing-model-based-detection
- **Endpointing + latency for conversational voice** — ElevenLabs, *Conversation flow* (take-turn-after-silence) — https://elevenlabs.io/docs/eleven-agents/customization/conversation-flow · *Optimizing latency* — https://elevenlabs.io/blog/how-do-you-optimize-latency-for-conversational-ai (prior-art reading; the engine is Google Cloud Speech since ADR-019)
- **Google Speech-to-Text v2 streaming** — voice-activity events, 5-min stream limit, Chirp model availability — https://cloud.google.com/speech-to-text/v2/docs/streaming-recognize · *Chirp 3 HD voices* — https://cloud.google.com/text-to-speech/docs/chirp3-hd
- **Level adherence over long chats** — *Alignment Drift in CEFR-prompted LLMs for Interactive Spanish Tutoring*, BEA 2025 — https://arxiv.org/abs/2505.08351
- **Adaptive conversational tutor product design** — Duolingo, *Video Call / Lily & Max* — https://blog.duolingo.com/duolingo-max ; product comparison (Langua/Speak/TalkPal) — https://languatalk.com/blog/whats-the-best-ai-for-language-learning/
- **Corrective feedback (recast vs explicit/metalinguistic)** — Ellis et al., *Implicit and Explicit Corrective Feedback and the Acquisition of L2 Grammar*, SSLA (Cambridge) — https://www.cambridge.org/core/journals/studies-in-second-language-acquisition/article/implicit-and-explicit-corrective-feedback-and-the-acquisition-of-l2-grammar/CDE67D4A4E286921DA4BE9C40BAD9FE6
- **Affective filter + translanguaging (anxiety, strategic L1)** — *The Role of Translanguaging in Reducing Anxiety Among Learners*, J. Language Research — https://dergipark.org.tr/en/pub/jlr/article/1715970 ; Krashen (comprehensible input / affective filter), Vygotsky (ZPD) — foundational.

---

> Agent internals (graph, tools, prompts, director, level): [`47-realtime-tutor-agent.md`](47-realtime-tutor-agent.md).
> Contract: [`10-api-contract.md`](10-api-contract.md) §6.7. FE:
> [`../../frontend/docs/35-feature-ai-tutor-realtime.md`](../../frontend/docs/35-feature-ai-tutor-realtime.md).
> Providers: [`25-providers-and-integrations.md`](25-providers-and-integrations.md) (Google STT/TTS, ADR-019).
> Superseded engine (history): `16-voice-websocket-speaking.md` (removed).

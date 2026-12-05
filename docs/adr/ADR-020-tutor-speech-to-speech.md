# ADR-020 — The AI Tutor's voice loop runs on a speech-to-speech model, relayed through our server

**Status:** Accepted in principle by the owner on 2026-11-15, **conditional on spikes S1 and S2**.
S2 passed on 2026-11-16 with four design changes ([report](../specs/004-tutor-duplex-voice/spike-s2-report.md)); S1 (echo on loudspeaker) is still to run
([design](../specs/004-tutor-duplex-voice/design-option-b.md) §14). If a spike fails, this ADR is
revised before any build. · **Deciders:** project owner · **Supersedes:** ADR-011's rule for the tutor
("the voice provider is STT/TTS only; the conversation is ours") · **Amends:** ADR-015, constitution P2

## Context
The tutor is tap-to-talk because an open microphone made it hear and answer itself (June 2026),
and because the speech-to-text model returns a transcript about 2 seconds after speech ends.
The owner wants a two-way conversation that can be interrupted, on a laptop or phone
loudspeaker. Analysis: [`analysis.md`](../specs/004-tutor-duplex-voice/analysis.md).

## Options considered
| Option | What it costs | What it gives |
|---|---|---|
| A — keep STT → model → TTS, make it duplex | We write turn detection and barge-in; needs a new STT model; realistic result is push-to-interrupt | Every sentence can still be checked before it is spoken; stays in Singapore |
| **B — Gemini Live, relayed (chosen)** | The model's words cannot be checked before they are spoken; audio leaves Singapore for the model; about 2–3× the per-session cost; a second way of calling a model | Barge-in, turn-taking and about one-second responses from the provider; live captions; native code-switching |
| C — WebRTC voice-agent framework | A media server we do not run | Echo handled as in a call |
| D — another provider's realtime model | A second provider and bill | Equivalent to B; kept as the fallback |

## Decision
1. The tutor's hearing, turn-taking and speaking run in a Gemini Live session.
2. The browser never talks to the provider. Our server relays the audio and remains the only
   place that authenticates, meters, enforces quotas and time limits, and records (ADR-004, P10).
3. **Amendment to ADR-015:** realtime speech sessions are opened only through
   `app/providers/gemini_live.py`. All other model calls still go through `app/providers/llm.py`.
4. **Exception to P2 ("words are checked by code before use"):** for the tutor's *spoken* line
   only, the check happens after the fact, on the transcript, and results in a correction to the
   model and a recorded count — not in blocking the sentence. Everything shown as text
   (corrections, helpers, recap) is still produced by schema-checked calls.
5. Tap-to-talk remains as a mode on the same session, for devices where echo cannot be controlled.
6. The teaching policy stays ours: it is a system instruction built by code, steered by code
   during the session, and measured by evals before and after the change.
7. **Opt-in per user (owner, 2026-11-16).** The live engine runs only for users an admin has
   activated (`quotas.tutor_engine = 'live'`) and only while `TUTOR_LIVE_ENABLED` is on. Everyone
   else keeps the existing tutor (STT → our graph → TTS, tap-to-talk), which is not retired. The
   reason is cost: about two to three times more per session.

## Consequences
- Good: the three hard problems of the analysis (end of turn, barge-in, latency) are the
  provider's; the 2-second transcription floor disappears; the live engine needs none of
  the classic engine's turn-loop gates and watchdogs (they stay, for the classic engine).
- Bad: two tutor engines are maintained indefinitely, with two wire protocols and two client
  audio layers; a spoken mistake cannot be prevented, only noticed; cost per session rises; the tutor now
  depends on one provider's realtime model and its preview-to-GA churn; echo is still ours.
- Unchanged: no key in the browser, quotas, region of our runtime, the kanji and translator
  voice paths (they keep Google STT/TTS, ADR-019).

## How to revisit
After S1/S2 (go or no-go). After the first month of use, from the per-session metrics: if
off-policy speech, false barge-ins or cost are worse than the targets in the design §13, return
to option A for the affected part or try option D.

# Spec 004c — Live tutor engine, first version (open mic, interruptible)

| | |
|---|---|
| **Status** | Ready — the owner asked on 2026-11-16 to build the feature so it can be tested end to end after deployment, with local testing and a manual test guide |
| **Priority** | P0 |
| **Owner** | project owner |
| **Depends on** | [design](../004-tutor-duplex-voice/design-option-b.md), [ADR-020](../../adr/ADR-020-tutor-speech-to-speech.md), spikes S1 (Mac) and S2 |
| **Scope note** | This one spec delivers a usable first version of what the design split into `004b`–`004e`. What it leaves out is listed under Out of scope and stays in the design |

## Summary

An activated learner opens the tutor and talks, hands-free: the microphone stays open, the tutor
answers in about a second, and the learner can talk over it. Everyone else gets today's tutor,
unchanged. The server relays audio between the browser and a Gemini Live session and remains
the only place that authenticates, meters, limits and records.

## User stories

### US-004c-1: Only activated learners get the live engine
- **AC-004c-1** Given `TUTOR_LIVE_ENABLED` is off, or my `quotas.tutor_engine` is not `live`, or
  the database does not have that column yet, when I open the tutor, then I get the existing
  engine and protocol exactly as before.
- **AC-004c-2** Given an admin, then they can list users with their tutor engine and session
  length, and set them per user: engine `classic` or `live`; session length empty (default) or
  60–540 seconds. A non-admin gets 403.
- **AC-004c-3** Given `/me`, then it reports the engine I will get (`tutor_engine`) and my
  session length, so the app loads the matching audio layer before connecting. The browser
  cannot obtain the live engine by asking: the server decides at session open.

### US-004c-2: A hands-free conversation
- **AC-004c-4** Given a live session opens, then the tutor greets first, without my speaking.
- **AC-004c-5** Given I speak with the mic open, then my audio reaches the model continuously,
  the tutor's audio comes back and plays, and I see my words and the tutor's words as captions.
- **AC-004c-6** Given I start talking while the tutor is speaking, then the tutor's audio stops,
  the session's transcript keeps only the part of the tutor's line that had been played, and the
  model is told where it was cut off.
- **AC-004c-7** Given each exchange, then I get the same helpers as today: romaji and
  translation for the tutor's line, and a correction or "you can say…" chip for mine when the
  side analysis finds one.
- **AC-004c-8** Given I mute, then no audio leaves my device until I unmute.
- **AC-004c-14** Given I stop to think mid-answer — a short word (「はい」, 「えーと」) then up to about
  2.5 s of silence, then the rest — then the tutor waits, says nothing, shows that it is waiting,
  and treats what I said as one turn. A short listening sound while the tutor speaks does not
  interrupt it. (Added 2026-11-17 from owner feedback.)

### US-004c-3: Time, silence and money stay bounded
- **AC-004c-9** Given I am silent for 12 seconds after the tutor finishes, then the tutor asks
  once whether I am there or offers something easy to say; given I stay silent 12 seconds after
  that, then the session ends with reason `idle` and I get the recap.
- **AC-004c-10** Given my session length (per-user value, else the default 180 s), then the
  countdown I see matches it, the tutor is cued to wrap up about 20 seconds before the end, and
  at zero the session ends with reason `time` and the recap.
- **AC-004c-11** Given a live session, then its wall-clock seconds are recorded as audio usage
  (`tutor_live`) and the model's tokens as token usage, at least every 5 seconds; given a daily
  cap is reached, then the session ends with `quota_exceeded` and the recap, and no more audio
  is relayed.
- **AC-004c-12** Given the session ends for any reason, then the transcript, recap, activity row
  and streak are written as for the existing engine.
- **AC-004c-13** Given the Live API cannot be reached at open, then I get error
  `live_unavailable` and can start a session on the existing engine instead.

## Out of scope (stays in the design)

- Tap-to-talk *on the live session*, and automatic fallback when echo is detected. In this
  version the fallback is the existing engine, chosen by the admin or by the learner after
  `live_unavailable`.
- Grounding tools; sessions longer than 9 minutes.
- The eval baseline (`004a`) — approved, built next.

## Edge cases

- The browser disconnects mid-session: the model session is closed and usage is recorded up to
  that second.
- The model sends audio faster than real time: the browser's player is the only clock for "what
  was heard".
- Side analysis fails or is slow: the conversation continues; that exchange has no chips.
- The learner's transcript is empty or noise: no learner turn is recorded.
- New code on a database without the two columns (deploy order): everyone is classic; nothing fails.

## Change log
| Date | Change | Why |
|---|---|---|
| 2026-11-16 | Created | Owner asked for a testable end-to-end feature instead of more device spikes |
| 2026-11-16 | **Conversation quality pass** after the owner's first real session ("like the classic one without the tap, not smooth, loses the thread"). See `session-review-2026-11-16.md` | Instruction v2 (a conversation, not an interview; keep your own question open through detours; recast small slips instead of drilling), shorter wait before replying (1.0 s for a beginner, was 1.5 s), less eager interruption detection, transcript tidied, nonsense corrections dropped, recap reads the conversation |
| 2026-11-17 | Local duck on barge-in (moved in from Out of scope) | The tutor gets quieter about 120 ms after the learner starts talking instead of about 250 ms+ |
| 2026-11-17 | **Our own turn-taking (AC-004c-14)**: the model's detector is off; the relay opens and closes the learner's turn from mic levels (`tutor_turns.py`) — 1.6 s after a beginner's full sentence, 2.6 s after something short; 400 ms of voice needed to interrupt the tutor. Side analysis gets the conversation and no lesson goal | Owner: "when I stop to think, the AI carries on"; trace showed chips for 「はい」 and an off-topic "ask where someone lives" scaffold. Spike: manual turns answer ~0.9 s after close, stay silent through a 3 s pause, interrupt in 0.07 s |

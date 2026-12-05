# Plan 004c — Live tutor engine, first version

## Slice 1 — Activation (AC-004c-1…3)
| # | Change | File(s) |
|---|---|---|
| 1 | `quotas.tutor_engine` (server default `classic`), `quotas.tutor_session_secs` (nullable). Mapped as **deferred** columns and read through `TutorAccessRepo`, which answers "classic, default length" if the columns do not exist — so the code can be deployed before the migration | `backend/migrations/versions/2026_11_16_1000_quotas_tutor_engine.py`, `app/models/user.py`, `app/repositories/tutor_access_repo.py` |
| 2 | Settings: `tutor_live_enabled`, `tutor_live_model`, `tutor_live_voice`, silence and wrap-up timings | `app/core/config.py`, `.env.example` |
| 3 | Pure `tutor_access` rules; `/me` exposes `tutor_engine`, `tutor_session_secs` | `app/services/tutor_access.py`, `app/schemas/user.py`, `app/services/auth_service.py` |
| 4 | Admin list + patch | `app/routers/admin.py`, `app/services/admin_service.py`, `app/schemas/admin.py` |
| 5 | Admin page "Tutor access" | `frontend/src/features/admin/TutorAccessPage.tsx`, router, shell nav |

## Slice 2 — Provider and relay (AC-004c-4…13)
| # | Change | File(s) |
|---|---|---|
| 1 | `gemini_live.py`: `LiveSession` interface + our event types; the only Live SDK import | `app/providers/gemini_live.py` |
| 2 | `tutor_instruction.py`: system instruction, cues and notes, transcript truncation — pure | `app/services/tutor_instruction.py`, `app/prompts/tutor_live.md` |
| 3 | `tutor_live_service.py`: one outbound queue, pumps, transcript, barge-in truncation, silence policy, countdown, metering from one task, side analysis beside the conversation, recap and persistence through the existing helpers | `app/services/tutor_live_service.py` |
| 4 | Route chooses the engine at open | `app/routers/tutor.py` |

## Slice 3 — Client (AC-004c-5, 6, 8)
| # | Change | File(s) |
|---|---|---|
| 1 | Continuous capture (16 kHz PCM16, 40 ms) and PCM player through an audio element (S1's path P2), with instant clear and played position | `frontend/src/shared/audio/duplex.ts` |
| 2 | Live WS client; pure session reducer; hook | `shared/api/tutorLiveWs.ts`, `features/tutor/model/liveState.ts`, `features/tutor/hooks/useTutorLiveSession.ts` |
| 3 | Live page; `TutorPage` picks by `/me` | `features/tutor/TutorLivePage.tsx`, `features/tutor/TutorPage.tsx`, i18n |

## Slice 4 — Proof
Unit and service tests with a fake `LiveSession`; a scripted end-to-end smoke against a local
server with synthesised learner speech (`scripts/tutor_live_smoke.py`); a browser run with a
synthetic microphone; and `manual-test.md` for the owner.

## Contract and data changes
- `backend/docs/10`: `/me` gains `tutor_engine`, `tutor_session_secs`; admin endpoints; the live
  frame set (below) under `WS /tutor/session` when the engine is live.
- One migration, two columns on `quotas`. **Not applied to production by the agent** (blocked);
  it is a deploy step. The code runs correctly before and after it.
- Live frames. Up: `start` (unchanged; optional `engine:"classic"` to decline live), binary PCM16
  16 kHz, `playback {turn_id, played_ms, ended}`, `mute {on}`, `hint`, `end`. Down:
  `session_started {engine:"live", …}`, `stt_partial`, `learner_final`, `learner_meta`,
  `tutor_caption`, `audio_start`, binary PCM16 24 kHz, `audio_end`, `interrupted`, `tutor_meta`,
  `turn_state`, `correction`, `scaffold`, `quota`, `quota_exceeded`, `recap`, `session_end`
  (adds `idle`), `error` (adds `live_unavailable`).

## Dependencies
None new: `google-genai` 2.7 already has the Live client.

## Constitution check
| Principle | ✔ / note |
|---|---|
| P2 | Exception recorded in ADR-020: the spoken line is checked after, not before |
| P4 | Instruction guardrail for spoken instructions; no tools, so nothing a learner says is executed |
| P10 | Pre-check at open, metering and cap check every 5 s from one task, hard countdown |
| ADR-004 | No key in the browser; relay only |
| ADR-015 as amended | Live SDK only in `providers/gemini_live.py` |

## Risks
1. Phone loudspeaker echo is untested (owner chose to test end to end instead). If the tutor
   hears itself there, the admin switches that user back to classic; the design's echo filter is
   the follow-up.
2. `gemini-3.1-flash-live-preview` is a preview model; the model id is a setting.
3. Automatic turn detection will sometimes cut in on a thinking beginner (S2). Known, accepted
   for this version, measured by use.
4. The relay reuses `TutorService` helper methods (recap, activity, weak points) by composition;
   a later refactor should lift them into their own module.

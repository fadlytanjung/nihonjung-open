# Tasks 004c — Live tutor engine, first version

## Slice 1 — Activation
- [x] **T004c-01** Migration + deferred model columns + tolerant repo. (AC-004c-1)
- [x] **T004c-02** **TDD** `tutor_access` rules; settings; `/me` fields. (AC-004c-1, 3)
- [x] **T004c-03** **TDD** Admin list + patch with validation. (AC-004c-2)
- [x] **T004c-04** Admin "Tutor access" page. (AC-004c-2)

## Slice 2 — Provider and relay
- [x] **T004c-05** `gemini_live.py` provider. (AC-004c-5)
- [x] **T004c-06** **TDD** Instruction, cues, notes, transcript truncation. (AC-004c-4, 6, 9, 10)
- [x] **T004c-07** **TDD** Relay against a fake session: greeting, relay both ways, captions, barge-in, silence, countdown, quota, metering, teardown. (AC-004c-4…12)
- [x] **T004c-08** Route engine choice and `live_unavailable`. (AC-004c-1, 13)

## Slice 3 — Client
- [x] **T004c-09** Duplex audio module. (AC-004c-5, 6, 8)
- [x] **T004c-10** **TDD** Session reducer; WS client; hook. (AC-004c-5…10)
- [x] **T004c-11** Live page and engine switch; i18n. (AC-004c-3)

## Slice 4 — Proof
- [x] **T004c-12** Scripted smoke against a local server with synthesised speech.
- [x] **T004c-13** Browser run with a synthetic microphone.
- [x] **T004c-14** `manual-test.md`; contract and design docs; deploy notes.
- [x] **T004c-99** Update `docs/20-implementation-status.md`.

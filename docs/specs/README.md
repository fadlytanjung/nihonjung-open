# Specs

Each folder is one change, written spec-first: **`spec.md`** (what and why, with acceptance
criteria) → **`plan.md`** (how, which files) → **`tasks.md`** (ordered, test-first checklist).

The product was built before this folder existed, from the design docs in `backend/docs/` and
`frontend/docs/`. Those remain the design reference; from 2026-11-15 every *change* gets a spec
here that links to the design sections it alters, and the design docs are updated in the same
change.

## Index and build order

| # | Spec | Priority | Depends on | Status |
|---|---|---|---|---|
| [001](001-kanji-card-reliability/spec.md) | Kanji card reliability: explanation, language and audio | P0 | — | Implemented, owner-approved 2026-11-15; deployed 2026-12-01 from branch, not merged |
| [002](002-translator-eval-and-guard/spec.md) | Translator: eval, spoken-instruction safety and output guard | P0 | 001 | Implemented on branch; deployed 2026-12-01, not merged |
| [003](003-ime-candidate-bar/spec.md) | Candidate bar: katakana and kanji while typing | P1 | — | Implemented on branch; deployed 2026-12-01, not merged |
| [004](004-tutor-duplex-voice/design-option-b.md) | AI Tutor: two-way, interruptible voice on Gemini Live — [analysis](004-tutor-duplex-voice/analysis.md), **[design for review](004-tutor-duplex-voice/design-option-b.md)**, [ADR-020](../adr/ADR-020-tutor-speech-to-speech.md); specs `004a`–`004f` not written yet | P0 | 001 (evals) | Design agreed 2026-11-16 (live engine is opt-in per user); spikes: S2 done ([report](004-tutor-duplex-voice/spike-s2-report.md): go, four design changes); S1 passes on the owner's Mac, phone still to test |
| [004a](004a-tutor-evals-baseline/spec.md) | Tutor evals and voice timings: the baseline (current engine, no behaviour change) | P0 | 001, 002 | Approved 2026-11-16, not built yet |
| [004c](004c-tutor-live-engine/spec.md) | Live tutor engine, first version: open mic, interruptible, opt-in per user | P0 | 004 design, ADR-020 | Deployed 2026-12-01 (switched off until `TUTOR_LIVE_ENABLED=true`); [deploy + manual test guide](004c-tutor-live-engine/manual-test.md) |
| [005](005-exam-practice/spec.md) | Exam practice: a gated N5 mock exam with results and a score prediction | P0 | — (branch stacked on 004c) | Deployed 2026-12-01 (readable review and translations 2026-12-02), not merged; [deploy + manual test guide](005-exam-practice/manual-test.md) |

Proposed next specs are listed in [`../20-implementation-status.md`](../20-implementation-status.md).

## How a coding agent works a spec

1. Read `AGENTS.md`, then the spec's `spec.md`, `plan.md` and every doc they link.
2. Take the first unchecked task in `tasks.md`. For **TDD** tasks, write the failing test first.
3. Implement the smallest change that makes it pass; run `make check`.
4. Tick the task, commit `feat(NNN): …` with `Tasks: TNNN-nn` in the body.
5. If the spec is wrong or unclear, stop and propose a spec change. Do not silently diverge.
6. If the change touches a prompt or a schema a model fills, run its eval and record the report
   (`docs/15` §4.6).
7. When the spec's tasks are done, update `docs/20-implementation-status.md`.

The `/crew-spec`, `/crew-implement` and `/crew-verify` skills encode this loop.

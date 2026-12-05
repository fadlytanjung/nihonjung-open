# Plan 004a — Tutor evals and voice timings

## Approach
Reuse the shape of specs 001–002: dataset in YAML, a harness that calls the real code with the
real model and fakes for everything else, deterministic metrics doing most of the work, one
judged rubric. The harness hides the engine behind one function so `004d` can point the same
cases at the live engine.

## Slice 1 — Suite (AC-004a-1…8, 12)
| # | Change | File(s) |
|---|---|---|
| 1 | Dataset: single-turn cases (kind, `ui_lang`, level, history, learner line, expectations) and multi-turn scripts per scenario | `backend/evals/datasets/tutor.yaml` |
| 2 | Loader + validity test | `backend/evals/tutor_cases.py`, `backend/tests/evals/test_dataset_valid.py` |
| 3 | Harness: `reply_to(case) -> TutorTrace(reply, sentences, side, tokens, latency)` by running the existing graph (`get_tutor_graph().astream`) with the case's state; a `script(case)` runner that feeds each reply back as history | `backend/evals/tutor_harness.py` |
| 4 | Deterministic metrics: `shape` (ceiling, one question), `correction` (fix present, note in `ui_lang`, retry, no new question, chip matches), `help_language`, `in_role`, `memory`, `presentation` (no JLPT) — using `lang_detect`, `ja_ratio`, the level's `constraints_for` numbers | `backend/evals/tutor_metrics.py` |
| 5 | Judged: `tutoring_quality` on multi-turn scripts (GEval; conversational metrics if they run on the Gemini judge) | same |
| 6 | Recap check: run `tutor_recap` on a scripted transcript; every win/improvement must share a content word with the transcript | same |
| 7 | Test module; report per suite | `backend/evals/test_tutor.py` |
| 8 | Baseline run recorded; table in `docs/15` §4.4 | `backend/evals/reports/`, `docs/15-testing.md` |

**Done when:** `make evals` reports the tutor suite and the baseline is in the docs.

## Slice 2 — Timings (AC-004a-9…11)
| # | Change | File(s) |
|---|---|---|
| 1 | Pure `TurnTimer` (marks → durations), unit-tested | `backend/app/services/tutor_metrics.py`, `backend/tests/tutor/test_tutor_metrics.py` |
| 2 | `TutorService._run_turn` marks: learner final received, first sentence from the graph, first audio sent, done; writes them in the turn's token-usage `meta` | `backend/app/services/tutor_service.py` |
| 3 | Session medians + turn count into `sessions` (existing JSONB `recap` is the wrong home — use the usage event for the session close, operation `tutor_session`) | same |
| 4 | The query, documented | `backend/docs/29-observability-and-cost.md` |

No schema change: `usage_events.meta` is JSONB.

## Contract and data changes
None on the wire. New keys inside `usage_events.meta` for tutor operations.

## Dependencies
None new.

## Constitution check
| Principle | ✔ |
|---|---|
| P1 spec before code | ✔ this file, reviewed before implementation |
| P8 tests gate, evals inform | ✔ the suite is not in `make check`; the dataset validity test and `TurnTimer` are |
| P10 quotas | ✔ unchanged; timings ride on events already written |

## Risks
1. The deterministic "note is in `ui_lang`" check depends on `lang_detect`, which abstains on
   short text. Abstentions are counted separately, not as passes.
2. The current engine's reply is non-deterministic (temperature 0.6); one run is a sample. The
   baseline runs each single-turn case three times and reports the pass rate.
3. Cost of a baseline run: about 60 single-turn cases × 3 + scripts ≈ 250 model calls on
   Flash-Lite plus the judge — small, but not free.

# Tasks 004a — Tutor evals and voice timings

## Slice 1 — Suite
- [ ] **T004a-01** Dataset `tutor.yaml` + loader + validity test in the gated suite. (AC-004a-1)
- [ ] **T004a-02** Harness over the existing graph: single turn and multi-turn script. (AC-004a-2…7)
- [ ] **T004a-03** **TDD** Deterministic metrics with hand-written traces as fixtures: `tests/evals/test_tutor_metrics.py`. (AC-004a-2…6)
- [ ] **T004a-04** Judged `tutoring_quality`; recap grounding check. (AC-004a-7, 8)
- [ ] **T004a-05** `test_tutor.py`; three runs per single-turn case; per-suite report.
- [ ] **T004a-06** Baseline run; results and findings in `docs/15` §4.4. (AC-004a-12)

## Slice 2 — Timings
- [ ] **T004a-07** **TDD** `TurnTimer`: `tests/tutor/test_tutor_metrics.py`. (AC-004a-9)
- [ ] **T004a-08** Marks in `_run_turn`, written to usage `meta`; e2e harness asserts they are present and ordered. (AC-004a-9)
- [ ] **T004a-09** Session-close event with medians and turn count. (AC-004a-10)
- [ ] **T004a-10** Query documented in `backend/docs/29`. (AC-004a-11)

## Close
- [ ] **T004a-99** Update `docs/20-implementation-status.md`, `docs/06-agent-design.md` (tutor row gains its eval).

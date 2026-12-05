# Tasks 002 — Translator eval, spoken-instruction safety and output guard

## Slice 1 — Eval
- [x] **T002-01** Shared eval plumbing for more than one suite (`evals/base.py`, per-suite reports).
- [x] **T002-02** Translator dataset, harness, metrics, test module; record the baseline. (AC-002-8)
- [x] **T002-03** Dataset validity in the gated suite. (AC-002-8)

## Slice 2 — Guard and prompt
- [x] **T002-04** **TDD** `check_translation` / `clean_romaji`: `tests/translator/test_translator_rules.py`. (AC-002-2, 4, 6)
- [x] **T002-05** Prompt v2 with data boundaries and front matter. (AC-002-1)
- [x] **T002-06** **TDD** `_node_translate` retry and failure with a scripted model. (AC-002-4, 7)

## Slice 3 — Session survives
- [x] **T002-07** **TDD** `_handle_final` on a failed turn: error frame, no TTS, no transcript row, right model in the ledger. (AC-002-5, 7)

## Close
- [x] **T002-08** Re-run the eval; record the after report.
- [x] **T002-09** `backend/docs/34` §4/§7/§8, `docs/06`, `docs/15`.
- [x] **T002-99** Update `docs/20-implementation-status.md`.

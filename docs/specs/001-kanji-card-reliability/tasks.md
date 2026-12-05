# Tasks 001 — Kanji card reliability

## Slice 1 — Evals

- [x] **T001-01** Eval harness: DeepEval group, `evals/` dataset, harness, metrics, judge, report writer. (AC-001-1…7)
- [x] **T001-02** **TDD** Language detector: `tests/utils/test_lang_detect.py`, then `app/utils/lang_detect.py`. (AC-001-3)
- [x] **T001-03** Dataset validity in the gated suite: `tests/evals/test_dataset_valid.py`.
- [x] **T001-04** Record the baseline report under `backend/evals/reports/`.

## Slice 2 — Explain

- [x] **T001-05** **TDD** `reading_hint` and `speak_text` from the kanji row: `tests/kanji/test_explain_rules.py`, then `app/services/kanji_explain_rules.py`. (AC-001-5, AC-001-6)
- [x] **T001-06** **TDD** `compounds_for_prompt` gives one gloss in `ui_lang` or marks it for translation. (AC-001-4)
- [x] **T001-07** **TDD** `check_draft` / `repair_draft`: completeness, language, sample-word rules, library readings. (AC-001-2, 3, 4, 7)
- [x] **T001-08** **TDD** Service flow with a scripted model: pass, retry-then-pass, fail-twice → 503 and nothing cached, unparseable output. `tests/kanji/test_explain_service.py`. (AC-001-1)
- [x] **T001-09** Prompt v5 with front matter; `prompts.render` strips front matter; `PROMPT_VERSION` matches it. (AC-001-3, 4)
- [x] **T001-10** **TDD** `ExplainIn.ui_lang` rejects other values. (AC-001-8)
- [x] **T001-11** Re-run the evals; record the after report.

## Slice 3 — Audio

- [x] **T001-12** Add Vitest to the frontend; `pnpm test` runs it.
- [x] **T001-13** **TDD** `createClipPlayer`: latest wins, cache, error, no tone. `clipPlayer.test.ts`. (AC-001-10, 11, 12)
- [x] **T001-14** `useKanjiAudio` wraps it; study sheet speaks the primary reading, disables on empty, shows the error. (AC-001-12, 13)
- [x] **T001-15** **TDD** `/speak` text normalisation and 400: `tests/kanji/test_speak_text.py`. (AC-001-14)

## Slice 4 — Error states

- [x] **T001-16** Explain tab error + Retry; i18n keys. (AC-001-9)
- [x] **T001-17** Reveal card hides the Indonesian material mnemonic for `en`. (AC-001-15)

## Close

- [x] **T001-18** Contract and design docs: `backend/docs/10` §7.1, `backend/docs/31` §6–7, `frontend/docs/27`.
- [x] **T001-99** Update `docs/20-implementation-status.md` (name the suite that covers each AC).

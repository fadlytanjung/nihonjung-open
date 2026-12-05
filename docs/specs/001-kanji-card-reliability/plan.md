# Plan 001 — Kanji card reliability

## Approach

Measure first, then fix, then lock. The eval harness came first so the defects are numbers
(`language 12/16`, `readings 8/16`) and the fix can be shown to move them. Then the rule from
the constitution is applied to the explain call — **numbers and readings come from code, words
come from the model** — and the model's words are checked by code before anyone sees them.
The audio fix is a small pure module with tests, because the defect is an ordering bug and
ordering is testable without a browser.

> **Gate:** this spec was written and implemented in one session at the owner's request
> ("analyze and cook"). The owner reviews the spec, the diff and the eval report before merge;
> nothing here is deployed.

## Slice 1 — Evals exist and show the defect (proves: we can measure it)
| # | Change | File(s) |
|---|---|---|
| 1 | DeepEval group, dataset, harness, deterministic + judged metrics, report writer | `backend/pyproject.toml`, `backend/evals/**` |
| 2 | Language detector shared by evals and the service | `backend/app/utils/lang_detect.py` |
| 3 | Dataset validity checked in the gated suite, no key needed | `backend/tests/evals/test_dataset_valid.py` |

**Done when:** `uv run pytest evals` writes a report and the baseline shows the defects.

## Slice 2 — Explain: code owns facts, and checks the model (AC-001-1…8)
| # | Change | File(s) |
|---|---|---|
| 1 | Split the model's schema (`KanjiExplainDraft`) from the API DTO (`KanjiExplainOut`); `ui_lang` becomes `Literal["id","en"]` | `backend/app/schemas/kanji.py` |
| 2 | Pure helpers: `reading_hint`, `speak_text`, `compounds_for_prompt`, `check_draft`, `repair_draft` | `backend/app/services/kanji_explain_rules.py` |
| 3 | Service: generate → check → one corrective retry → repair or `503`; never cache a failed lesson | `backend/app/services/kanji_explain_service.py` |
| 4 | Prompt v5: one `gloss` per compound in `ui_lang`, mnemonic as source material, no reading fields; front matter | `backend/app/prompts/kanji_explain.md`, `backend/app/prompts/__init__.py` |

**Done when:** unit tests for every AC pass with a scripted model, and the eval's `language`
and `readings` rows are 16/16.

## Slice 3 — Audio (AC-001-10…14)
| # | Change | File(s) |
|---|---|---|
| 1 | `createClipPlayer`: latest request wins, per-text cache, error surfaced | `frontend/src/features/kanji/lib/clipPlayer.ts` |
| 2 | `useKanjiAudio` becomes a thin wrapper; study sheet speaks the primary reading and shows the error | `useKanjiAudio.ts`, `KanjiStudyModal.tsx` |
| 3 | `/kanji/{char}/speak` normalises the reading and rejects non-Japanese text (400) | `backend/app/routers/kanji.py`, `backend/app/utils/japanese.py` |
| 4 | Vitest for the frontend (first frontend tests) | `frontend/package.json`, `frontend/vitest.config.ts` |

## Slice 4 — Error states and the reveal mnemonic (AC-001-9, 15)
`KanjiExplainTab.tsx`, `RevealPanel.tsx`, `shared/i18n/index.ts`.

## Contract and data changes
- `backend/docs/10-api-contract.md` §7.1: `ExplainIn.ui_lang` is `"id" | "en"`; `/explain` may
  answer `503 service_unavailable`; `/speak` may answer `400 validation_error`. No field added or removed from
  `KanjiExplainOut`.
- Cache key moves to `kanji_explain_v5`, so every v4 lesson (including the leaked ones) is
  ignored and expires on its own. No migration.
- Rows already polluted in `vocab.gloss_en` are **not** cleaned here — see Risks.

## Dependencies
| Package | Version | Why |
|---|---|---|
| `deepeval` (group `evals`) | `>=4.1,<5` | eval runner, metric protocol, GEval |
| `pyyaml` (group `evals`) | `>=6` | dataset file |
| `vitest` (frontend dev) | `^3` | first frontend tests |

## Constitution check
| Principle | ✔ / conflict and how resolved |
|---|---|
| P1 Spec before code | ✔ spec and tasks precede the change; owner approval is after the fact for this first spec — recorded in the gate above |
| P2 Numbers from code, words from models | ✔ this is the fix: readings, hint, speak text and strokes are code |
| P3 Every claim has evidence | ✔ numbers cite `backend/evals/reports/` |
| P4 Input is adversarial | ✔ model output is validated before use; `ui_lang` and speak `text` validated at the boundary |
| P8 Test what matters, evaluate what is fuzzy | ✔ unit tests gate; evals are on demand |
| P9–P12 project rules | ✔ LLM via `providers/llm.py`; quota metered on every attempt; no JLPT in output (checked) |

## Risks and open questions
1. **Polluted `vocab.gloss_en` in production.** Lessons generated under v4 wrote Indonesian
   glosses into the English column. The v5 prompt no longer trusts either column blindly for
   the other language, but the rows remain. **Done 2026-11-15:** audited and repaired on production
   with `scripts/repair_explain_glosses.py` (65 of 274 candidate rows).
2. **The stopword detector is coarse.** It cannot judge a one-word gloss. The exact-match leak
   check and the judged rubric cover that gap; the deterministic check errs towards "unknown",
   never towards a false alarm.
3. **A retry doubles the cost of a bad lesson.** Bounded at one retry; measured in the report.
4. **Invented readings inside prose** (`ゲキ` mentioned in `reading_guide`) are only caught by
   the judged metric. A deterministic check needs a kana tokenizer over prose; deferred.

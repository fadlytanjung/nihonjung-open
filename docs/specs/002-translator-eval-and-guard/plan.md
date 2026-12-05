# Plan 002 — Translator eval, spoken-instruction safety and output guard

## Approach
Same shape as spec 001: the eval exists first and shows the defect; the prompt gets a data
boundary; a small pure rules module checks the output before it is recorded or spoken; one
retry, then an honest failure the session survives.

## Slice 1 — Eval (done before this plan; proves: we can measure it)
`backend/evals/base.py` (shared metric base), `conftest.py` (per-suite reports),
`datasets/translator.yaml`, `translator_cases.py`, `translator_harness.py`,
`translator_metrics.py`, `test_translator.py`; `tests/evals/test_dataset_valid.py`.

## Slice 2 — Guard and prompt (AC-002-1…4, 6, 7)
| # | Change | File(s) |
|---|---|---|
| 1 | `check_translation`, `clean_romaji` — pure | `backend/app/services/translator_rules.py` |
| 2 | Prompt v2: `<utterance>`, `<conversation>`, `<reference>` as data; front matter | `backend/app/prompts/translator.md` |
| 3 | `_node_translate`: check → one retry → `AppError("upstream_unavailable")`; usage summed; `attempts` | `backend/app/services/translator_service.py`, `backend/app/schemas/translator.py` |

## Slice 3 — The session survives a failed turn (AC-002-5, 7)
`_handle_final` catches a failed graph call, sends `error: translate_failed`, skips TTS; the client treats it like `stt_error` (back to idle, try again);
records tokens against `translator_model or gemini_model`.

## Contract and data changes
One WebSocket error code is added: `translate_failed` (a dropped turn; the session continues).
`backend/docs/34` §7 named `upstream_unavailable` for this, but the client treats that code as
fatal ("STT not configured"), so a dropped turn gets its own code and the client returns to
idle. The checkpointed transcript gains no field.

## Constitution check
| Principle | ✔ |
|---|---|
| P2 words from models, checked by code | ✔ script and echo checks are code |
| P4 input is adversarial | ✔ this is the fix: speech is data |
| P8 tests gate, evals inform | ✔ |
| P10 quotas | ✔ every attempt metered, against the right model |

## Risks
1. A retry adds about one second to a bad turn (baseline latency 1.1 s average). It only runs
   when the first result is unusable.
2. The data boundary is a prompt instruction, not a guarantee. The eval keeps three injection
   cases; more adversarial cases (counterpart-side, context-borne) should be added over time.
3. Frontend change is one branch in `useTranslatorSession.ts`; it has no test (the hook is
   not unit-testable without a DOM yet — gap 2 in `docs/20`).

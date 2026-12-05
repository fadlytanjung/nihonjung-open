# Evals

Model-quality measurements for the model-backed features. **Not tests**: they call the real
model, cost money, are statistical, and never gate a merge. Design and rules:
[`docs/15-testing.md`](../../docs/15-testing.md) §4.

```bash
make evals-facts        # deterministic metrics only — no judge calls
make evals              # + the judged rubric
cd backend && NJ_EVAL_LABEL=my-change uv run --group evals pytest evals -k "右"   # one kanji
```

| File | What |
|---|---|
| `base.py` | `DeterministicMetric` — the base of every fact-checking metric |
| `datasets/kanji_explain.yaml`, `goldens.py`, `harness.py`, `metrics.py`, `test_kanji_explain.py` | Kanji explain suite: kanji facts × `ui_lang` through the real `KanjiExplainService` with fake repo/quota/cache |
| `datasets/translator.yaml`, `translator_cases.py`, `translator_harness.py`, `translator_metrics.py`, `test_translator.py` | Translator suite: utterances through the real translate node (`_node_translate`) |
| `judge.py` | Gemini judge through `LLMProvider` (ADR-015) |
| `conftest.py` | Key check, preflight, one trace per case per session, one report per suite |
| `reports/` | One JSON per run: summary, every metric's reason, every output. Cite these in docs |

Knobs: `GEMINI_MODEL` (model under test — defaults to the shipped setting),
`NJ_EVAL_JUDGE_MODEL` (judge), `NJ_EVAL_LABEL` (report file suffix).

Reading a failure: a deterministic failure is a fact — look at the output in the report. A
judged failure is an opinion — read the reason, check it against the output, and only then
decide whether the lesson or the rubric is wrong. Every production defect becomes a case here
before it is fixed.

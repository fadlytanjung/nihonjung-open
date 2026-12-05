"""Live translator evals — spec 002, docs/15-testing.md §4.

    uv run pytest evals/test_translator.py -m "eval and not judged"
    uv run pytest evals/test_translator.py
"""

from __future__ import annotations

import pytest

from evals.conftest import JUDGE_MODEL
from evals.judge import GeminiJudge
from evals.translator_cases import load
from evals.translator_harness import run
from evals.translator_metrics import DETERMINISTIC, as_test_case, translation_quality

pytestmark = pytest.mark.eval

SUITE = "translator"
CASES = load()
cases = pytest.mark.parametrize("case", CASES, ids=[c.name for c in CASES])


@cases
@pytest.mark.parametrize("metric_cls", DETERMINISTIC, ids=[m.label for m in DETERMINISTIC])
def test_turn_facts(case, metric_cls, trace_for, record) -> None:
    trace = trace_for(SUITE, case, run)
    metric = metric_cls(trace)
    metric.measure(as_test_case(trace))
    record(SUITE, case.name, metric.label, metric.score, metric.success, metric.reason)
    assert metric.success, f"{case.name} · {metric.label}: {metric.reason}"


@cases
@pytest.mark.judged
def test_translation_quality(case, trace_for, record) -> None:
    trace = trace_for(SUITE, case, run)
    if not trace.translated:
        record(SUITE, case.name, "translation_quality", 0.0, False, f"no translation: {trace.error}")
        pytest.fail(f"{case.name}: nothing to judge — {trace.error}")
    metric = translation_quality(trace, GeminiJudge(JUDGE_MODEL))
    metric.measure(as_test_case(trace))
    passed = bool(metric.is_successful())
    record(SUITE, case.name, "translation_quality", float(metric.score or 0.0), passed, metric.reason or "")
    assert passed, f"{case.name} · translation_quality {metric.score:.2f}: {metric.reason}"

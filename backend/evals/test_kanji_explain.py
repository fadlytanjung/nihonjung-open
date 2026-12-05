"""Kanji explain evals — spec 001, docs/15-testing.md §4.

    uv run pytest evals -m "eval and not judged"   # facts only, no judge calls
    uv run pytest evals -m judged                  # the rubric
    uv run pytest evals                            # both

Each case is one kanji from the content library taught in one interface language by the real
service and the shipped model. A failure here means either the lesson got worse or the
expectation is wrong — read the reason and the recorded output before deciding which.
"""

from __future__ import annotations

import pytest

from evals.conftest import JUDGE_MODEL
from evals.goldens import load
from evals.harness import run
from evals.judge import GeminiJudge
from evals.metrics import DETERMINISTIC, as_test_case, lesson_quality

pytestmark = pytest.mark.eval

SUITE = "kanji-explain"
GOLDENS = load()
golden_cases = pytest.mark.parametrize("golden", GOLDENS, ids=[g.name for g in GOLDENS])


@golden_cases
@pytest.mark.parametrize("metric_cls", DETERMINISTIC, ids=[m.label for m in DETERMINISTIC])
def test_lesson_facts(golden, metric_cls, trace_for, record) -> None:
    trace = trace_for(SUITE, golden, run)
    metric = metric_cls(trace)
    metric.measure(as_test_case(trace))
    record(SUITE, golden.name, metric.label, metric.score, metric.success, metric.reason)
    assert metric.success, f"{golden.name} · {metric.label}: {metric.reason}"


@golden_cases
@pytest.mark.judged
def test_lesson_quality(golden, trace_for, record) -> None:
    trace = trace_for(SUITE, golden, run)
    if trace.output is None:
        record(SUITE, golden.name, "lesson_quality", 0.0, False, f"no lesson: {trace.error}")
        pytest.fail(f"{golden.name}: no lesson to judge — {trace.error}")
    metric = lesson_quality(trace, GeminiJudge(JUDGE_MODEL))
    metric.measure(as_test_case(trace))
    passed = bool(metric.is_successful())
    record(SUITE, golden.name, "lesson_quality", float(metric.score or 0.0), passed, metric.reason or "")
    assert passed, f"{golden.name} · lesson_quality {metric.score:.2f}: {metric.reason}"

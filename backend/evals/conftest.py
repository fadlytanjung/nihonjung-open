"""Eval fixtures — docs/15-testing.md §4.

Evals need what tests refuse: a real model, a real key and the network. They are a separate
suite (`pytest evals`, never collected by `make check`), and they skip rather than fail when no
key is configured.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# DeepEval posts usage telemetry by default; this project keeps third-party egress opt-in.
# Set before any deepeval import.
os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")
os.environ.setdefault("ERROR_REPORTING", "NO")

import pytest  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.providers.llm import LLMProvider, is_rate_limited  # noqa: E402

REPORTS = Path(__file__).parent / "reports"

#: The model that scores. It is not under test, and it is called once per case, so a cheap one
#: is a straight saving. The model *under test* is whatever `GEMINI_MODEL` resolves to — the
#: shipped setting — so a pass is evidence about what deploys.
JUDGE_MODEL = os.environ.get("NJ_EVAL_JUDGE_MODEL") or get_settings().gemini_model

#: The model each suite puts under test, for the report header.
MODELS = {
    "kanji-explain": get_settings().gemini_model,
    "translator": get_settings().translator_model or get_settings().gemini_model,
}


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "eval: a model evaluation — needs a real Gemini key")
    config.addinivalue_line("markers", "judged: uses an LLM judge, so it costs a call")


@pytest.fixture(scope="session")
def gemini_key() -> str:
    key = get_settings().gemini_api_key
    if not key:
        pytest.skip("no Gemini API key: set GEMINI_API_KEY or put it in backend/.env")
    return key


@pytest.fixture(scope="session", autouse=True)
def _preflight(gemini_key: str) -> None:
    """One cheap call first, so an exhausted quota reads as a billing problem and not as
    sixteen missing lessons."""
    try:
        _loop.run_until_complete(
            LLMProvider.chat(temperature=0.0).ainvoke("Reply with the single word: ok")
        )
    except Exception as exc:  # noqa: BLE001
        kind = "quota exhausted" if is_rate_limited(exc) else "model unreachable"
        pytest.skip(f"preflight failed ({kind}) — not an eval result: {str(exc)[:300]}")


# One loop for the whole session: the provider caches its async client, and a client created
# on one loop cannot be awaited on another.
_loop = asyncio.new_event_loop()
_traces: dict[str, dict[str, Any]] = {}  # suite -> case name -> trace
_results: dict[str, list[dict]] = {}  # suite -> metric rows


@pytest.fixture(scope="session")
def trace_for():
    """Run each case once per session; deterministic and judged checks score the same trace.
    `runner` is the suite's async `run(case)`; a trace has `.tokens`, `.latency_s`, `.dump()`."""

    def get(suite: str, case: Any, runner: Callable[[Any], Awaitable[Any]]) -> Any:
        traces = _traces.setdefault(suite, {})
        if case.name not in traces:
            traces[case.name] = _loop.run_until_complete(runner(case))
        return traces[case.name]

    return get


@pytest.fixture(scope="session")
def record():
    def add(suite: str, case: str, metric: str, score: float, passed: bool, reason: str) -> None:
        _results.setdefault(suite, []).append(
            {"case": case, "metric": metric, "score": round(score, 3), "passed": passed, "reason": reason}
        )

    return add


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Write one report per suite to `evals/reports/`, so a number in a doc can cite evidence."""
    s = get_settings()
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H%M%SZ")
    label = os.environ.get("NJ_EVAL_LABEL", "run")
    tr = session.config.pluginmanager.get_plugin("terminalreporter")
    for suite, rows in _results.items():
        traces = _traces.get(suite, {})
        by_metric: dict[str, list[bool]] = {}
        for r in rows:
            by_metric.setdefault(r["metric"], []).append(r["passed"])
        summary = {m: f"{sum(v)}/{len(v)}" for m, v in sorted(by_metric.items())}
        payload = {
            "suite": suite,
            "label": label,
            "at": stamp,
            "model": MODELS.get(suite) or s.gemini_model,
            "judge": JUDGE_MODEL,
            "cases": len(traces),
            "summary": summary,
            "tokens": {
                "input": sum(t.tokens[0] for t in traces.values()),
                "output": sum(t.tokens[1] for t in traces.values()),
            },
            "latency_s": {n: round(t.latency_s, 2) for n, t in traces.items()},
            "results": rows,
            "outputs": {n: t.dump() for n, t in traces.items()},
        }
        REPORTS.mkdir(exist_ok=True)
        out = REPORTS / f"{stamp}-{suite}-{label}.json"
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        if tr:
            tr.write_line(f"\neval summary · {suite} ({payload['model']}): {summary}")
            tr.write_line(f"report: {out}")

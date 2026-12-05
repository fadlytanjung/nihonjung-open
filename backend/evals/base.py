"""Shared eval plumbing — docs/15-testing.md §4.2.

`DeterministicMetric` is the base of every fact-checking metric in every suite: a pure
function of a trace that names what is wrong, scored 1.0 or 0.0 against a threshold of 1.0.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from deepeval.metrics import BaseMetric
from deepeval.test_case import LLMTestCase


class DeterministicMetric(BaseMetric):
    label = "deterministic"

    def __init__(self, trace: Any) -> None:
        self.trace = trace
        self.threshold = 1.0
        self.async_mode = False
        self.include_reason = True
        self.strict_mode = True
        self.score = 0.0
        self.success = False
        self.reason = ""
        self.error: str | None = None
        self.evaluation_cost = 0.0

    @property
    def __name__(self) -> str:  # DeepEval labels the metric with this
        return self.label

    def failures(self) -> Iterator[str]:
        raise NotImplementedError

    def measure(self, test_case: LLMTestCase, *args: object, **kwargs: object) -> float:
        problems = list(self.failures())
        self.score = 0.0 if problems else 1.0
        self.success = not problems
        self.reason = "; ".join(problems) if problems else "ok"
        return self.score

    async def a_measure(self, test_case: LLMTestCase, *args: object, **kwargs: object) -> float:
        return self.measure(test_case, *args, **kwargs)

    def is_successful(self) -> bool:
        return self.success

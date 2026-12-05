"""The LLM that scores judged metrics — docs/15-testing.md §4.3.

Built on `LLMProvider.chat`, so the judge obeys the same rule as the product: every model
call goes through `app/providers/llm.py` (ADR-015).

It deliberately does not accept a `schema` keyword. DeepEval's native Gemini path sends a
response schema the Gemini API rejects for some metrics (`additional_properties`); given a
custom model without schema support, DeepEval parses JSON out of plain text instead. The
cost: a malformed judge reply becomes a metric error rather than being impossible.
"""

from __future__ import annotations

from typing import Any

from deepeval.models import DeepEvalBaseLLM

from app.providers.llm import LLMProvider


def _text(message: Any) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, list):  # Gemini may return a list of content blocks
        return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content)
    return str(content)


class GeminiJudge(DeepEvalBaseLLM):
    def __init__(self, model: str) -> None:
        self._model_name = model
        super().__init__(model=model)

    def load_model(self, *args: Any, **kwargs: Any):
        # Temperature 0 so re-scoring the same lesson gives the same verdict.
        return LLMProvider.chat(temperature=0.0, model=self._model_name)

    def generate(self, prompt: str, *args: Any, **kwargs: Any) -> str:
        return _text(self.model.invoke(prompt))

    async def a_generate(self, prompt: str, *args: Any, **kwargs: Any) -> str:
        return _text(await self.model.ainvoke(prompt))

    def get_model_name(self, *args: Any, **kwargs: Any) -> str:
        return f"{self._model_name} (judge)"

    def supports_structured_outputs(self) -> bool:
        return False

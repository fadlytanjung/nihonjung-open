"""personalized_v2 ranker — LLM refinement of the recall-weighted due order (doc 32).

Thin, defensive wrapper around `LLMProvider.structured`: it only *reorders* the candidate
card ids the deterministic v1 pass already chose. Any failure raises, and `SrsService`
falls back to v1 — the study loop never depends on this.
"""
from __future__ import annotations

import json
import uuid

from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.prompts import render
from app.providers.llm import LLMProvider, usage_from_raw
from app.services.quota_service import QuotaService


class DueRankOut(BaseModel):
    card_ids: list[uuid.UUID] = Field(default_factory=list)  # subset of candidates, reordered
    rationale: str = ""  # logged for admin tuning, not shown in UI v1


class KanjiDueRanker:
    """Callable matching `SrsService.DueRanker`. Token-metered per call."""

    def __init__(self, uid: uuid.UUID, quota: QuotaService):
        self.uid = uid
        self.quota = quota

    async def __call__(
        self, persona: dict, candidates: list[dict]
    ) -> list[uuid.UUID]:
        await self.quota.pre_check(self.uid, "tokens")
        prompt = render(
            "kanji_due_rank",
            persona_json=json.dumps(persona, ensure_ascii=False),
            candidates_json=json.dumps(candidates, ensure_ascii=False),
        )
        model = LLMProvider.structured(DueRankOut, include_raw=True)
        result = await model.ainvoke(prompt)
        out: DueRankOut = result["parsed"]
        in_tok, out_tok = usage_from_raw(result.get("raw"))
        if in_tok == 0 and out_tok == 0:
            in_tok, out_tok = max(1, len(prompt) // 4), 200
        await self.quota.record_tokens(
            self.uid,
            in_tok,
            out_tok,
            operation="kanji_due_rank",
            model=get_settings().gemini_model,
        )
        return out.card_ids

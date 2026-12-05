"""Best-effort English chapter titles (slice / register). Never blocks ingestion."""
from __future__ import annotations

from pydantic import BaseModel, Field

from app.providers.llm import LLMProvider


class _TitleEnOut(BaseModel):
    title_en: str = Field(description="Concise natural English chapter title")


async def title_en_from_title_id(title_id: str) -> str | None:
    """ID/EN lesson title → English display title via LLM (ADR-015 structured output)."""
    title = (title_id or "").strip()
    if not title:
        return None
    prompt = (
        "Localize this lesson/chapter title for a Japanese-learning app audience. "
        "The input may be Indonesian or already English — return one concise, natural English title.\n\n"
        f"Title: {title}"
    )
    try:
        chain = LLMProvider.structured(_TitleEnOut)
        raw = await chain.ainvoke(prompt)
        parsed = raw.get("parsed") if isinstance(raw, dict) else raw
        if isinstance(parsed, _TitleEnOut):
            text = parsed.title_en.strip()
            return text or None
        if isinstance(parsed, dict):
            text = str(parsed.get("title_en", "")).strip()
            return text or None
    except Exception:  # noqa: BLE001 — best-effort; callers decide whether to block
        return None
    return None

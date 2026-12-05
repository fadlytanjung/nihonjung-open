"""Tavily web search — optional grounding for kanji enrichment (doc 37).

A thin async wrapper over Tavily's REST search. Used only to give the LLM a few authoritative web
snippets (readings, meanings, example words) when our DB row is incomplete — the LLM still produces
the structured result (ADR-015: structured output via `providers/llm.py`); Tavily only supplies
context. No key configured → returns no context (LLM-only enrichment).
"""
from __future__ import annotations

import logging

import httpx

from app.core.config import get_settings

log = logging.getLogger(__name__)

_TAVILY_URL = "https://api.tavily.com/search"


async def search_snippets(query: str, *, max_results: int = 5) -> list[str]:
    """Return up to `max_results` short web snippets for `query`. Best-effort: any failure (no key,
    network, rate limit) yields an empty list so enrichment degrades to LLM-only."""
    key = (get_settings().tavily_api_key or "").strip()
    if not key:
        return []
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                _TAVILY_URL,
                json={
                    "api_key": key,
                    "query": query,
                    "max_results": max_results,
                    "search_depth": "basic",
                    "include_answer": False,
                },
            )
            resp.raise_for_status()
            data = resp.json()
    except Exception:  # noqa: BLE001 — web grounding is optional
        log.warning("tavily search failed for %r", query, exc_info=True)
        return []
    out: list[str] = []
    for r in data.get("results", []):
        title = (r.get("title") or "").strip()
        content = (r.get("content") or "").strip()
        if content:
            out.append(f"{title}: {content}" if title else content)
    return out[:max_results]

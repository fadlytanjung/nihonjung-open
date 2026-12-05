"""Personalized session warm-up (doc 47 §3).

One cheap structured LLM call at session open that curates fresh, level-appropriate vocab +
example sentences + a grammar focus from the learner's OWN ingested corpus — so the conversation
varies by capability + history instead of reusing the same starter vocab every time. We have far
more vocab/examples ingested (chapters 1-10) than any one session needs; the LLM picks the useful,
unused, level-fitting slice. Pure heuristics can't judge "useful + fresh + speakable" as well.

Best-effort: any failure (thin corpus, LLM hiccup) returns `None` and the caller keeps the
heuristic warm vocab. Runs on a background session so it never blocks the conversation loop.
"""
from __future__ import annotations

import logging

from app.providers.llm import LLMProvider, usage_from_raw
from app.prompts import render
from app.repositories.content_repo import ContentRepo
from app.schemas.tutor import Level, WarmupOut

log = logging.getLogger(__name__)

_MIN_CANDIDATES = 8  # below this the corpus is too thin to bother personalizing
_POOL_CAP = 120      # keep the prompt bounded + cheap


async def _candidate_pool(session, lesson: int | None, *, ui_lang: str) -> list[str]:
    """A broad, deduped pool of vocab the tutor could draw on, as `surface — reading — meaning`.
    For a specific lesson: that lesson and its neighbours; for free talk: a wide span of chapters."""
    repo = ContentRepo(session)
    lessons = [lesson - 1, lesson, lesson + 1] if lesson else list(range(1, 11))
    seen: set[str] = set()
    pool: list[str] = []
    for ln in lessons:
        if ln < 1:
            continue
        for v in await repo.vocab_for_lesson(ln, limit=30):
            if v.surface and v.surface not in seen:
                seen.add(v.surface)
                gloss = (v.gloss_en if ui_lang == "en" else v.gloss_id) or v.gloss_id or v.gloss_en or ""
                pool.append(f"{v.surface} — {v.reading} — {gloss}".strip(" —"))
    return pool[:_POOL_CAP]


async def build_warm_context(
    session,
    settings,
    *,
    level: Level,
    ui_lang: str,
    lesson: int | None,
    recent_lines: list[str],
    weak: list[str],
) -> tuple[WarmupOut | None, list[int]]:
    """Curate today's vocab/examples/grammar. Returns (WarmupOut | None, [in_tokens, out_tokens])."""
    try:
        candidates = await _candidate_pool(session, lesson, ui_lang=ui_lang)
        if len(candidates) < _MIN_CANDIDATES:
            return None, [0, 0]  # not enough material to personalize → caller keeps the heuristic
        prompt = render(
            "tutor_warmup",
            ui_lang=ui_lang,
            level=level,
            weak=", ".join(weak) or "(none)",
            recent=", ".join(recent_lines[:15]) or "(none)",
            candidates="\n".join(candidates),
        )
        model = LLMProvider.structured(WarmupOut, include_raw=True)
        result = await model.ainvoke(prompt)
        parsed = result.get("parsed")
        if not isinstance(parsed, WarmupOut) or not parsed.target_vocab:
            return None, [0, 0]
        in_t, out_t = usage_from_raw(result.get("raw"))
        return parsed, [in_t, out_t]
    except Exception:  # noqa: BLE001 — personalization is best-effort
        log.warning("tutor warm-up personalization failed", exc_info=True)
        return None, [0, 0]

"""Grounding tools for the AI Tutor (doc 47 §3).

Grounding is **soft**: these return short snippets/hints that bias the tutor's word choice and let
it explain "from the learner's own book" — they are context, never quoted verbatim, and an empty
result just yields a natural reply from the model's own competence.

`rag_materials` is self-contained (it builds its own VectorRepo via `retrieval_service.search`,
which already carries the owner/visibility filter — ADR-009), so the graph can call it without a DB
session. `lookup_vocab` / `kanji_reading` need a session and are used by the service when it wants
to enrich warm context.
"""
from __future__ import annotations

import logging

from app.repositories.content_repo import ContentRepo

log = logging.getLogger(__name__)


async def rag_materials(text: str, *, lesson: int | None, lang: str, limit: int = 3) -> list[str]:
    """A few short phrasings from the learner's own ingested materials (filtered pgvector search)."""
    text = (text or "").strip()
    if not text:
        return []
    try:
        from app.services.retrieval_service import search

        hits = await search(text, limit=limit, lesson=lesson, lang=lang)
    except Exception:  # noqa: BLE001 — grounding is best-effort; never block a turn
        log.warning("tutor rag_materials failed; continuing ungrounded", exc_info=True)
        return []
    out: list[str] = []
    seen: set[str] = set()
    for h in hits:
        snippet = " ".join((h.get("payload", {}).get("text") or "").split())[:120]
        if snippet and snippet not in seen:
            seen.add(snippet)
            out.append(snippet)
    return out[:limit]


async def lookup_vocab(session, surfaces: list[str], ui_lang: str, *, lesson: int | None = None) -> list[str]:
    """gloss + reading for words in play (best-effort, from the learner's own vocab)."""
    if not surfaces or lesson is None:
        return []
    try:
        repo = ContentRepo(session)
        rows = await repo.vocab_for_lesson(lesson, limit=200)
    except Exception:  # noqa: BLE001
        return []
    wanted = {s.strip() for s in surfaces if s.strip()}
    out: list[str] = []
    for v in rows:
        if v.surface in wanted:
            gloss = (v.gloss_en if ui_lang == "en" else v.gloss_id) or v.gloss_id or ""
            out.append(f"{v.surface}（{v.reading}）{gloss}".strip("（）"))
    return out[:6]


async def kanji_reading(session, chars: list[str], ui_lang: str) -> list[str]:
    """on/kun + meaning for a kanji the learner stumbled on (best-effort)."""
    out: list[str] = []
    try:
        repo = ContentRepo(session)
        for ch in [c for c in chars if c][:4]:
            k = await repo.get_kanji(ch)
            if not k:
                continue
            readings = "・".join((k.on_yomi or []) + (k.kun_yomi or []))
            meaning = (k.meaning_en if ui_lang == "en" else k.meaning_id) or k.meaning_id or ""
            out.append(f"{ch}（{readings}）{meaning}".strip())
    except Exception:  # noqa: BLE001
        return out
    return out

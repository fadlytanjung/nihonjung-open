"""Kanji data enrichment (doc 37).

Fills missing reference data for a glyph (`on_yomi`/`kun_yomi`/meanings/strokes/example words) with
a structured LLM call (ADR-015 — via `providers/llm.py`, never raw Gemini REST), optionally grounded
by a few Tavily web snippets. The result is MERGED (fill-empty-only / union / never overwrite an
edited mnemonic) so enrichment can only ADD to a glyph, never clobber owner or material data.

Idempotent + cheap on the happy path: a glyph that already has readings + a meaning is returned
untouched (no LLM) unless `force=True`.
"""
from __future__ import annotations

import json
import logging

from app.core.config import Settings, get_settings
from app.models.content import Kanji
from app.prompts import render
from app.providers import tavily
from app.providers.llm import LLMProvider
from app.repositories.content_repo import ContentRepo
from app.schemas.content import ExtractedKanji

log = logging.getLogger(__name__)


class KanjiEnrichService:
    def __init__(self, session, settings: Settings | None = None):
        self.session = session
        self.content = ContentRepo(session)
        self.settings = settings or get_settings()

    @staticmethod
    def is_incomplete(row: Kanji | None) -> bool:
        """A glyph needs enrichment if we can't quiz it: no readings, or no meaning at all."""
        if row is None:
            return True
        has_readings = bool(row.on_yomi or row.kun_yomi)
        has_meaning = bool(row.meaning_en or row.meaning_id)
        return not (has_readings and has_meaning)

    async def enrich(self, char: str, *, force: bool = False) -> Kanji | None:
        """Enrich one glyph and persist. Returns the (possibly updated) row. No-op when disabled,
        or when the glyph is already complete and `force` is false."""
        char = (char or "").strip()
        if not char:
            return None
        row = await self.content.get_kanji(char)
        if not self.settings.kanji_enrich_enabled:
            return row
        if row is not None and not force and not self.is_incomplete(row):
            return row  # already quizzable → don't spend tokens

        known = {
            "on_yomi": list(row.on_yomi) if row else [],
            "kun_yomi": list(row.kun_yomi) if row else [],
            "meaning_en": row.meaning_en if row else None,
            "meaning_id": row.meaning_id if row else None,
            "strokes": row.strokes if row else None,
        }
        web = await tavily.search_snippets(
            f"{char} kanji meaning on'yomi kun'yomi reading common example words"
        )
        prompt = render(
            "kanji_enrich",
            char=char,
            known_json=json.dumps(known, ensure_ascii=False),
            web_context="\n".join(f"- {s}" for s in web) or "(none)",
        )
        try:
            out: ExtractedKanji = await LLMProvider.structured(ExtractedKanji).ainvoke(prompt)
        except Exception:  # noqa: BLE001 — enrichment must never 500 the caller
            log.warning("kanji enrich LLM failed for %r", char, exc_info=True)
            return row
        out.char = char  # never trust the model to echo the key
        await self.content.merge_enrichment(out)
        await self.session.commit()
        return await self.content.get_kanji(char)

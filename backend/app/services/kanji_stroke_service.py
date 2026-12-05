"""Kanji stroke-order catalog — serve from our DB, lazily fill from the hanzi-writer CDN (doc 45).

The PWA stroke writer reads stroke data from us, not the public CDN. On a cache miss we fetch the
CDN once, persist it (`source='hanzi-writer'`), and serve it; thereafter it's a pure DB read. Glyphs
the CDN lacks (kokuji) are pre-seeded from KanjiVG (`source='kanjivg'`) by
`scripts/import_kanjivg_strokes`. A glyph available nowhere returns None → the router 404s and the
client falls back to the static glyph.

The caller commits when `get_or_fetch` reports a freshly-cached row (`fetched=True`).
"""
from __future__ import annotations

from app.providers import hanzi_writer
from app.repositories.kanji_stroke_repo import KanjiStrokeRepo
from app.schemas.kanji import KanjiStrokesOut


class KanjiStrokeService:
    def __init__(self, repo: KanjiStrokeRepo):
        self.repo = repo

    async def get_or_fetch(self, char: str) -> tuple[KanjiStrokesOut | None, bool]:
        """Return `(stroke_data, fetched)` where `fetched` is True when this call cached a new
        CDN row (so the caller should commit). `stroke_data` is None when no source has the glyph."""
        row = await self.repo.get(char)
        if row is not None:
            return (
                KanjiStrokesOut(
                    char=row.char,
                    strokes=row.strokes,
                    medians=row.medians,
                    rad_strokes=row.rad_strokes,
                    source=row.source,
                ),
                False,
            )
        data = await hanzi_writer.fetch_stroke_data(char)
        if data is None:
            return None, False
        await self.repo.upsert(char, data, source="hanzi-writer")
        return (
            KanjiStrokesOut(
                char=char,
                strokes=data["strokes"],
                medians=data["medians"],
                rad_strokes=data.get("radStrokes"),
                source="hanzi-writer",
            ),
            True,
        )

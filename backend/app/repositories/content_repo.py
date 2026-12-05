"""Postgres data access for structured learning content (kanji + vocab).

Two write paths, both idempotent:
- `record_kanji` — detection-only (Unicode scan of ingested text). Records that a glyph exists
  and appeared in a source/lesson; never fills readings/meaning (`ON CONFLICT DO NOTHING`), so
  it can't clobber an enriched row.
- `upsert_kanji_from_card` — multimodal card extraction (doc 21 §1.4). MERGES the card's
  readings/meaning/mnemonic into the glyph row (unions readings, fills empty scalars, respects
  the `mnemonic_edited` flag) and upserts the card's compound table into `vocab`.
"""
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Example, Kanji, KanjiSource, Vocab
from app.schemas.content import ExtractedKanji


def _union(existing: list[str], extra: list[str]) -> list[str]:
    """Append new values to `existing`, preserving order and dropping blanks/dupes."""
    out = list(existing or [])
    for v in extra or []:
        v = (v or "").strip()
        if v and v not in out:
            out.append(v)
    return out


class ContentRepo:
    def __init__(self, session: AsyncSession):
        self.s = session

    async def record_kanji(
        self, chars: set[str], *, source_id: uuid.UUID, lesson: int | None
    ) -> int:
        """Insert any new kanji glyphs + link them to this source/lesson. Idempotent.

        Returns the number of distinct kanji linked to the source.
        """
        if not chars:
            return 0
        ordered = sorted(chars)
        # 1) canonical glyph rows — keep existing (possibly enriched) rows untouched
        await self.s.execute(
            insert(Kanji).values([{"char": c} for c in ordered]).on_conflict_do_nothing(
                index_elements=["char"])
        )
        # 2) appearance links (char, source_id) — idempotent on re-ingest
        await self.s.execute(
            insert(KanjiSource)
            .values([{"char": c, "source_id": source_id, "lesson": lesson} for c in ordered])
            .on_conflict_do_nothing(index_elements=["char", "source_id"])
        )
        return len(ordered)

    async def upsert_kanji_from_card(
        self, items: list[ExtractedKanji], *, source_id: uuid.UUID, lesson: int | None
    ) -> int:
        """Merge card-extracted kanji (+ compounds) into `kanji`/`vocab`. Idempotent.

        Returns the number of kanji glyphs touched.
        """
        for it in items:
            char = it.char.strip()
            # ensure the glyph row exists (may already be there from detection), then merge
            await self.s.execute(
                insert(Kanji).values(char=char).on_conflict_do_nothing(index_elements=["char"]))
            row = await self.s.get(Kanji, char)
            if row is None:  # pragma: no cover — just-inserted, but stay defensive
                continue
            row.on_yomi = _union(row.on_yomi, it.on_yomi)
            row.kun_yomi = _union(row.kun_yomi, it.kun_yomi)
            if it.meaning_id and not row.meaning_id:
                row.meaning_id = it.meaning_id
            if it.meaning_en and not row.meaning_en:   # generated EN; KANJIDIC2 may refine later
                row.meaning_en = it.meaning_en
            if it.strokes and not row.strokes:
                row.strokes = it.strokes
            # never overwrite a mnemonic the owner has edited (F4)
            if it.mnemonic and not row.mnemonic and not row.mnemonic_edited:
                row.mnemonic = it.mnemonic
            row.updated_at = func.now()

            await self.s.execute(
                insert(KanjiSource)
                .values(char=char, source_id=source_id, lesson=lesson)
                .on_conflict_do_nothing(index_elements=["char", "source_id"]))

            for cp in it.compounds:
                await self._upsert_vocab(
                    surface=cp.surface.strip(), reading=cp.reading.strip(),
                    gloss_id=cp.gloss_id.strip() or None, gloss_en=cp.gloss_en.strip() or None,
                    lesson=lesson, source_id=source_id)
        return len(items)

    async def merge_enrichment(self, item: ExtractedKanji) -> None:
        """Merge LLM/web-sourced enrichment into `kanji` (+ example `vocab`), doc 37. Same
        fill-empty-only / union / never-overwrite-edited rules as card extraction — so enrichment
        can only ADD to a glyph, never clobber owner/material data. No source link (not ingested)."""
        char = item.char.strip()
        if not char:
            return
        await self.s.execute(
            insert(Kanji).values(char=char).on_conflict_do_nothing(index_elements=["char"])
        )
        row = await self.s.get(Kanji, char)
        if row is None:  # pragma: no cover
            return
        row.on_yomi = _union(row.on_yomi, item.on_yomi)
        row.kun_yomi = _union(row.kun_yomi, item.kun_yomi)
        if item.meaning_id and not row.meaning_id:
            row.meaning_id = item.meaning_id
        if item.meaning_en and not row.meaning_en:
            row.meaning_en = item.meaning_en
        if item.strokes and not row.strokes:
            row.strokes = item.strokes
        if item.mnemonic and not row.mnemonic and not row.mnemonic_edited:
            row.mnemonic = item.mnemonic
        row.updated_at = func.now()
        for cp in item.compounds:
            surface = cp.surface.strip()
            if not surface or char not in surface:  # the word must actually contain the glyph
                continue
            await self._upsert_vocab(
                surface=surface, reading=cp.reading.strip(),
                gloss_id=cp.gloss_id.strip() or None, gloss_en=cp.gloss_en.strip() or None,
                lesson=None, source_id=None,
            )

    async def fill_kanji_reference(
        self,
        char: str,
        *,
        on_yomi: list[str],
        kun_yomi: list[str],
        meaning_en: str | None,
        strokes: int | None,
    ) -> bool:
        """Fill a glyph's authoritative reference fields from KANJIDIC2 (doc 21 §4), EMPTY-only.

        Unlike `merge_enrichment` (which unions LLM/web readings), this never appends to a glyph
        that already has data — it only populates blanks, so curated material readings are left
        exactly as taught. Returns True if anything changed."""
        char = char.strip()
        if not char:
            return False
        row = await self.s.get(Kanji, char)
        if row is None:
            return False
        changed = False
        if on_yomi and not row.on_yomi:
            row.on_yomi = on_yomi
            changed = True
        if kun_yomi and not row.kun_yomi:
            row.kun_yomi = kun_yomi
            changed = True
        if meaning_en and not row.meaning_en:
            row.meaning_en = meaning_en
            changed = True
        if strokes and not row.strokes:
            row.strokes = strokes
            changed = True
        if changed:
            row.updated_at = func.now()
        return changed

    async def fill_kanji_meaning_id(self, char: str, meaning_id: str) -> bool:
        """Set the Indonesian gloss only when empty (LLM-translated from `meaning_en`, doc 21 §4)."""
        row = await self.s.get(Kanji, char.strip())
        if row is None or not meaning_id.strip() or row.meaning_id:
            return False
        row.meaning_id = meaning_id.strip()
        row.updated_at = func.now()
        return True

    async def _upsert_vocab(
        self, *, surface: str, reading: str, gloss_id: str | None, gloss_en: str | None,
        lesson: int | None, source_id: uuid.UUID | None,
    ) -> None:
        """Insert or fill a vocab row, keyed on (surface, reading, lesson) per the unique index."""
        if not surface:
            return
        stmt = select(Vocab).where(Vocab.surface == surface, Vocab.reading == reading)
        stmt = stmt.where(Vocab.lesson == lesson) if lesson is not None else stmt.where(
            Vocab.lesson.is_(None))
        existing = (await self.s.execute(stmt)).scalar_one_or_none()
        if existing is None:
            self.s.add(Vocab(
                id=uuid.uuid4(), surface=surface, reading=reading, gloss_id=gloss_id,
                gloss_en=gloss_en, lesson=lesson, source_id=source_id))
            # flush now so a duplicate later in the SAME card (autoflush is off) is seen as
            # existing on its next lookup instead of violating uq_vocab_surface_reading_lesson
            await self.s.flush()
            return
        if gloss_id and not existing.gloss_id:
            existing.gloss_id = gloss_id
        if gloss_en and not existing.gloss_en:
            existing.gloss_en = gloss_en
        existing.source_id = existing.source_id or source_id
        existing.updated_at = func.now()

    async def add_explain_examples(
        self,
        char: str,
        *,
        sample_words: list,
        sample_sentences: list,
        ui_lang: str,
    ) -> None:
        """Persist an LLM explain's sample words/sentences so this kanji gains examples (doc 31).

        Lazy enrichment: words become `vocab` rows (only those that actually contain the kanji,
        so they link back via `examples_for_kanji`) and sentences become `examples` keyed on
        `kanji_char`. Idempotent — dedupes on the vocab unique index / (kanji_char, ja)."""
        gloss_id_lang = ui_lang == "id"
        for w in sample_words:
            surface = (getattr(w, "surface", "") or "").strip()
            reading = (getattr(w, "reading", "") or "").strip()
            gloss = (getattr(w, "gloss", "") or "").strip() or None
            if not surface or not reading or char not in surface:
                continue
            await self._upsert_vocab(
                surface=surface,
                reading=reading,
                gloss_id=gloss if gloss_id_lang else None,
                gloss_en=None if gloss_id_lang else gloss,
                lesson=None,
                source_id=None,
            )
        for snt in sample_sentences:
            ja = (getattr(snt, "ja", "") or "").strip()
            if not ja:
                continue
            exists = await self.s.scalar(
                select(Example.id).where(Example.kanji_char == char, Example.ja == ja).limit(1)
            )
            if exists is not None:
                continue
            gloss = (getattr(snt, "gloss", "") or "").strip() or None
            self.s.add(
                Example(
                    id=uuid.uuid4(),
                    ja=ja,
                    furigana=getattr(snt, "furigana", None),
                    gloss_id=gloss if gloss_id_lang else None,
                    gloss_en=None if gloss_id_lang else gloss,
                    kanji_char=char,
                )
            )
            await self.s.flush()

    async def get_kanji(self, char: str) -> Kanji | None:
        return await self.s.get(Kanji, char)

    async def vocab_for_lesson(self, lesson: int, *, limit: int = 80) -> list[Vocab]:
        q = (
            select(Vocab)
            .where(Vocab.lesson == lesson)
            .order_by(Vocab.surface, Vocab.reading)
            .limit(limit)
        )
        return list((await self.s.scalars(q)).all())

    async def examples_for_lesson(self, lesson: int, *, limit: int = 40) -> list[Example]:
        """Example sentences tied to kanji that appear in this lesson's vocab bank."""
        vocab = await self.vocab_for_lesson(lesson, limit=60)
        chars = {ch for v in vocab for ch in v.surface if ord(ch) > 0x2E7F}
        if not chars:
            return []
        q = (
            select(Example)
            .where(Example.kanji_char.in_(list(chars)))
            .order_by(Example.created_at)
            .limit(limit)
        )
        return list((await self.s.scalars(q)).all())

    async def vocab_for_kanji(self, char: str, *, limit: int = 5) -> list[Vocab]:
        """Compounds/words from the vocab library that contain this kanji."""
        q = (
            select(Vocab)
            .where(Vocab.surface.contains(char))
            .order_by(Vocab.lesson.nulls_last(), Vocab.surface, Vocab.reading)
            .limit(limit)
        )
        return list((await self.s.scalars(q)).all())

    async def ime_rows(
        self, readings: list[str], prefixes: list[str], *, limit: int = 40
    ) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
        """(surface, reading) pairs for the typing bar (spec 003): library words and single kanji
        whose reading is one of `readings`, and words whose reading starts with one of `prefixes`."""
        exact: list[tuple[str, str]] = []
        q = select(Vocab.surface, Vocab.reading).where(Vocab.reading.in_(readings)).limit(limit)
        exact += [(s, r) for s, r in (await self.s.execute(q)).all()]
        for col in (Kanji.kun_yomi, Kanji.on_yomi):
            kq = select(Kanji.char, col).where(col.overlap(readings)).limit(limit)
            for char, yomi in (await self.s.execute(kq)).all():
                exact += [(char, r) for r in yomi or [] if r in readings]
        completions: list[tuple[str, str]] = []
        if prefixes:
            pq = (
                select(Vocab.surface, Vocab.reading)
                .where(or_(*(Vocab.reading.startswith(p, autoescape=True) for p in prefixes)))
                .order_by(func.length(Vocab.reading), Vocab.surface)
                .limit(limit)
            )
            completions = [(s, r) for s, r in (await self.s.execute(pq)).all()]
        return exact, completions

    async def examples_for_kanji(self, char: str, *, limit: int = 3) -> list[Example | Vocab]:
        from app.models import Example

        ex_q = (
            select(Example)
            .where(Example.kanji_char == char)
            .order_by(Example.created_at)
            .limit(limit)
        )
        rows: list[Example | Vocab] = list((await self.s.scalars(ex_q)).all())
        if len(rows) >= limit:
            return rows
        vocab_q = (
            select(Vocab)
            .where(Vocab.surface.contains(char))
            .order_by(Vocab.lesson.nulls_last(), Vocab.surface)
            .limit(limit - len(rows))
        )
        rows.extend(list((await self.s.scalars(vocab_q)).all()))
        return rows[:limit]

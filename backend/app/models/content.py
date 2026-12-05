"""ORM for structured learning content derived from materials.

Only the tables the current slice writes are mapped: `kanji` (canonical glyph rows) and
`kanji_sources` (which source/lesson a kanji appeared in). Kanji are first recorded by detection
(Unicode scan of ingested chunks); readings/strokes/meanings are filled later by the KANJIDIC2
loader + per-material glosses (doc 21). Vocab/grammar models are added when those features land.
"""
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Kanji(Base):
    """Canonical glyph row, shared across users. Enriched from KANJIDIC2/JMdict + materials."""

    __tablename__ = "kanji"

    char: Mapped[str] = mapped_column(String, primary_key=True)
    on_yomi: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    kun_yomi: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    meaning_id: Mapped[str | None] = mapped_column(String)   # Indonesian gloss (from materials)
    meaning_en: Mapped[str | None] = mapped_column(String)   # English (generated, cached)
    strokes: Mapped[int | None] = mapped_column(Integer)
    mnemonic: Mapped[str | None] = mapped_column(Text)
    mnemonic_edited: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class KanjiStroke(Base):
    """Owned stroke-order catalog for a glyph, in hanzi-writer's data shape (doc 45).

    One row per character. `strokes` are filled SVG outline paths and `medians` are the centerline
    sample points that drive the writer's animation/reveal — both in hanzi-writer's ~1024 y-up box.
    The PWA stroke writer loads from here instead of fetching the public CDN at runtime. Rows fill
    two ways: lazily cached from the hanzi-writer CDN on first request (`source='hanzi-writer'`),
    or pre-seeded from KanjiVG for glyphs the CDN lacks — kokuji like 働/峠/込 (`source='kanjivg'`).
    """

    __tablename__ = "kanji_strokes"

    char: Mapped[str] = mapped_column(String, primary_key=True)
    strokes: Mapped[list] = mapped_column(JSONB, nullable=False)        # list[str]: SVG outline paths
    medians: Mapped[list] = mapped_column(JSONB, nullable=False)        # list[list[[x, y]]] centerlines
    rad_strokes: Mapped[list | None] = mapped_column(JSONB)             # list[int]: radical stroke indexes
    source: Mapped[str] = mapped_column(String, default="hanzi-writer")  # hanzi-writer | kanjivg | manual
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class KanjiSource(Base):
    """Many-to-many: a kanji's appearance in a given source (and lesson, if known)."""

    __tablename__ = "kanji_sources"

    char: Mapped[str] = mapped_column(
        String, ForeignKey("kanji.char", ondelete="CASCADE"), primary_key=True)
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sources.id", ondelete="CASCADE"), primary_key=True)
    lesson: Mapped[int | None] = mapped_column(Integer)


class Vocab(Base):
    """A word/compound learned from materials (e.g. the 右手/左右 compounds on a kanji card).

    Canonical per (surface, reading, lesson) — see `uq_vocab_surface_reading_lesson`. `gloss_id`
    is the materials' own Indonesian gloss; `gloss_en` is filled later from JMdict/LLM (doc 21).
    The kanji a compound contains are linked implicitly: they are recorded by the same Unicode
    scan that runs over the card's OCR text (`extract_kanji` in `run_ingestion`).
    """

    __tablename__ = "vocab"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    surface: Mapped[str] = mapped_column(String, nullable=False)
    reading: Mapped[str] = mapped_column(String, nullable=False)
    gloss_id: Mapped[str | None] = mapped_column(String)   # Indonesian (from materials)
    gloss_en: Mapped[str | None] = mapped_column(String)   # English (generated, cached)
    lesson: Mapped[int | None] = mapped_column(Integer)
    source_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Example(Base):
    """Example sentences linked to kanji/vocab/grammar (schema §5)."""

    __tablename__ = "examples"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    ja: Mapped[str] = mapped_column(Text, nullable=False)
    furigana: Mapped[str | None] = mapped_column(Text)
    gloss_id: Mapped[str | None] = mapped_column(String)
    gloss_en: Mapped[str | None] = mapped_column(String)
    kanji_char: Mapped[str | None] = mapped_column(String)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

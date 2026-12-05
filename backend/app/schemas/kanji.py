"""Kanji DTOs — detail, study sheet, strokes, explain (api-contract §7)."""
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.srs import KanjiExampleOut

# Cache key + provenance. Must equal `kanji_explain_v<version>` of the prompt file's front matter
# (tests/kanji/test_explain_service.py checks it), so a prompt change always busts the cache.
PROMPT_VERSION = "kanji_explain_v5"

UiLang = Literal["id", "en"]


class ExplainIn(BaseModel):
    ui_lang: UiLang = "en"


class VocabStudyRow(BaseModel):
    surface: str
    reading: str
    furigana: str | None = None
    gloss_id: str | None = None
    gloss_en: str | None = None
    lesson: int | None = None
    section_label: str | None = None
    locked: bool = False
    from_library: bool = True


class KanjiStudyOut(BaseModel):
    char: str
    on_yomi: list[str] = Field(default_factory=list)
    kun_yomi: list[str] = Field(default_factory=list)
    primary_reading: str | None = None
    meaning_id: str | None = None
    meaning_en: str | None = None
    strokes: int | None = None
    rows: list[VocabStudyRow] = Field(default_factory=list)


class KanjiStrokesOut(BaseModel):
    """hanzi-writer-shaped stroke data for the PWA writer (doc 45). `strokes`/`medians` are in
    hanzi-writer's ~1024 y-up box; `source` records where the row came from."""

    char: str
    strokes: list[str]
    medians: list[list[list[int]]]
    rad_strokes: list[int] | None = None
    source: str = "hanzi-writer"  # hanzi-writer | kanjivg | manual


class SourceChipOut(BaseModel):
    label: str
    source_id: str | None = None


class SampleWordOut(BaseModel):
    surface: str
    reading: str
    romaji: str = ""  # spaced, word-by-word (doc 31 §7.5) — client renders verbatim
    gloss: str
    icon: str = "📘"


class SampleSentenceOut(BaseModel):
    ja: str
    furigana: str | None = None
    romaji: str = ""  # spaced + sentence-cased (doc 31 §7.5) — client renders verbatim
    gloss: str
    icon: str = "💬"


class KanjiExplainDraft(BaseModel):
    """What the **model** writes (spec 001): words only. Readings, the 訓/音 hint, the text to
    speak and the stroke count are facts and are added by code (`kanji_explain_rules.py`), so
    they are deliberately absent here. Every field defaults to empty so an incomplete lesson is
    reported by `check_draft` as a named problem instead of failing to parse."""

    headline: str = ""
    meaning_summary: str = ""
    mnemonic: str = ""
    reading_guide: str = ""
    usage_notes: str | None = None
    sample_words: list[SampleWordOut] = Field(default_factory=list)
    sample_sentences: list[SampleSentenceOut] = Field(default_factory=list)


class KanjiExplainOut(BaseModel):
    char: str
    reading_hint: str
    speak_text: str
    speak_label: str | None = None
    headline: str
    meaning_summary: str
    mnemonic: str
    reading_guide: str
    strokes: int | None = None  # injected from the kanji row (DB), not the LLM
    sample_words: list[SampleWordOut] = Field(default_factory=list)
    sample_sentences: list[SampleSentenceOut] = Field(default_factory=list)
    explanation: str = ""
    usage_notes: str | None = None
    examples: list[KanjiExampleOut] = Field(default_factory=list)
    grounded: bool = True
    sources: list[SourceChipOut] = Field(default_factory=list)
    prompt_version: str = PROMPT_VERSION
    cached: bool = False


class KanjiOut(BaseModel):
    char: str
    on_yomi: list[str] = Field(default_factory=list)
    kun_yomi: list[str] = Field(default_factory=list)
    meaning_id: str | None = None
    meaning_en: str | None = None
    strokes: int | None = None
    mnemonic: str | None = None
    examples: list[KanjiExampleOut] = Field(default_factory=list)

"""DTOs for structured content extracted from materials (kanji cards, doc 21 §1.4).

Shared by the multimodal extractor (`jobs/pipeline/kanji_card.py`) and the repo that merges the
result into `kanji`/`vocab` (`repositories/content_repo.py`).
"""
from pydantic import BaseModel, Field


class ExtractedCompound(BaseModel):
    surface: str                              # the word with kanji, e.g. 右手
    reading: str = ""                         # full reading in hiragana, e.g. みぎて
    gloss_id: str = ""                        # Indonesian gloss, e.g. "Tangan kanan"
    gloss_en: str = ""                        # English equivalent of gloss_id, e.g. "right hand"


class ExtractedKanji(BaseModel):
    char: str                                 # the single glyph, e.g. 右
    kun_yomi: list[str] = Field(default_factory=list)
    on_yomi: list[str] = Field(default_factory=list)
    meaning_id: str = ""                      # Indonesian meaning shown on the card, e.g. "Kanan"
    meaning_en: str = ""                      # faithful English equivalent, e.g. "right"
    strokes: int | None = None
    mnemonic: str = ""                        # 1-sentence description of the card's mnemonic art
    compounds: list[ExtractedCompound] = Field(default_factory=list)


class KanjiCardExtraction(BaseModel):
    kanji: list[ExtractedKanji] = Field(default_factory=list)

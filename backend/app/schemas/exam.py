"""Exam practice DTOs (spec 005, backend/docs/10 §8c).

`ExamItem` is the server-side item **with** its key; it is stored in `exam_sessions.items` and
never sent as is. `ItemOut` is the safe projection the client gets before an item is answered.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.services.exam_layout import AUDIO_ONLY_OPTIONS, MONDAI_BY_ID


class ScriptLine(BaseModel):
    speaker: Literal["N", "F", "M"]  # narrator, female, male
    text: str = Field(min_length=1)


class Build(BaseModel):
    """文の組み立て: four slots between `pre` and `post`; ★ is slot `star`."""

    pre: str = ""
    post: str = ""
    star: int = Field(ge=0, le=3)


class Table(BaseModel):
    headers: list[str]
    rows: list[list[str]]


class JaText(BaseModel):
    """Japanese text for review (AC-005-15). `ruby` is the text with `{漢字|かんじ}` readings over
    kanji runs (`[[…]]` underlines kept); `romaji` is the line shown under it. `meaning_id` and
    `meaning_en` translate it, one line per line of `ruby` (AC-005-17)."""

    ruby: str = Field(min_length=1)
    romaji: str | None = None
    meaning_id: str | None = None
    meaning_en: str | None = None

    @model_validator(mode="after")
    def _lines(self) -> JaText:
        lines = self.ruby.count("\n")
        for meaning in (self.meaning_id, self.meaning_en):
            if meaning is not None and meaning.count("\n") != lines:
                raise ValueError("a translation has one line per line of the Japanese text")
        return self


class ItemReading(BaseModel):
    """Readings of an item's Japanese text, sent only once the item is answered (AC-005-15).
    `sentence` is the complete correct sentence of a grammar item. `options[k]` is None for a
    choice that is not a real word (a 表記 look-alike)."""

    prompt: JaText | None = None
    sentence: JaText | None = None
    passage: JaText | None = None
    ask: JaText | None = None
    options: list[JaText | None] | None = None
    script: list[JaText] | None = None


class ExamItem(BaseModel):
    """One question with its key. `options[answer]` is correct. `explanation` is Indonesian,
    `explanation_en` English (None only in session copies stored before AC-005-14)."""

    id: str = Field(min_length=1)
    mondai: str
    source: Literal["curated", "vocab", "exercise"] = "curated"
    prompt: str | None = None
    passage: str | None = None
    group: str | None = None
    table: Table | None = None
    build: Build | None = None
    script: list[ScriptLine] | None = None
    ask: str | None = None
    audio_options: bool = False
    options: list[str]
    answer: int
    explanation: str = Field(min_length=1)
    explanation_en: str | None = None
    reading: ItemReading | None = None
    # earlier texts of a corrected curated item, so copies stored before the fix still read (AC-005-20)
    previous_prompts: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self) -> ExamItem:
        if self.mondai not in MONDAI_BY_ID:
            raise ValueError(f"unknown mondai {self.mondai}")
        if not 3 <= len(self.options) <= 4:
            raise ValueError("an item has 3 or 4 options")
        if any(not o.strip() for o in self.options) or len(set(self.options)) != len(self.options):
            raise ValueError("options must be non-empty and unique")
        if not 0 <= self.answer < len(self.options):
            raise ValueError("answer must index an option")
        if self.build is not None and len(self.options) != 4:
            raise ValueError("a 文の組み立て item has exactly four pieces")
        is_choukai = self.mondai.startswith("choukai_")
        if is_choukai != (self.script is not None):
            raise ValueError("choukai items, and only they, carry a script")
        if self.audio_options != (self.mondai in AUDIO_ONLY_OPTIONS):
            raise ValueError("audio-only options exactly for choukai_3 and choukai_4")
        if self.prompt is None and self.build is None and self.script is None:
            raise ValueError("an item needs a prompt, a build or a script")
        r = self.reading
        if r is not None and r.options is not None and len(r.options) != len(self.options):
            raise ValueError("one reading per option")
        if r is not None and r.script is not None and self.script is not None and len(r.script) != len(self.script):
            raise ValueError("one reading per script line")
        return self


class CuratedSet(BaseModel):
    set_version: str
    origin: str
    items: list[ExamItem]

    @model_validator(mode="after")
    def _unique_ids(self) -> CuratedSet:
        ids = [i.id for i in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("item ids must be unique")
        return self



# ── wire DTOs (backend/docs/10 §8c) ──────────────────────────────────────────────────────────
class AudioOut(BaseModel):
    lines: int
    transcript: list[ScriptLine]


class ItemFeedback(BaseModel):
    """Sent once an item is answered (practice) or its session is submitted. `reading` is None
    only for a session copy the bank can no longer complete (AC-005-16)."""

    correct: bool
    answer: int
    explanation: str
    explanation_en: str | None = None
    options: list[str]
    reading: ItemReading | None = None


class ItemOut(BaseModel):
    """An item as the client sees it before it is answered: no key, no explanation."""

    index: int
    section: int
    mondai: str
    mondai_title: str
    kind: str
    instruction: str
    prompt: str | None = None
    passage: str | None = None
    group: str | None = None
    table: Table | None = None
    build: Build | None = None
    options: list[str] | None  # None when the options are audio-only (choukai_3, choukai_4)
    option_count: int
    audio: AudioOut | None = None
    choice: int | None = None
    feedback: ItemFeedback | None = None



class SectionScore(BaseModel):
    score: int
    max: int
    pass_mark: int
    passed: bool


class Scores(BaseModel):
    language: SectionScore | None = None   # 言語知識・読解 0–120; None when not every group was served
    listening: SectionScore | None = None  # 聴解 0–60
    total: SectionScore | None = None      # 0–180; None unless both are present


class MondaiStat(BaseModel):
    mondai: str
    title: str
    correct: int
    total: int


class Grade(BaseModel):
    scores: Scores
    passed: bool | None
    by_mondai: list[MondaiStat]
    weakest: list[str]


class ItemResult(BaseModel):
    index: int
    choice: int | None
    answer: int
    correct: bool
    explanation: str
    explanation_en: str | None = None
    options: list[str]


class ExamResult(Grade):
    items: list[ItemResult]


class PredictedSection(BaseModel):
    estimate: int
    low: int
    high: int
    max: int
    pass_mark: int


class Prediction(BaseModel):
    """GET /exam/prediction — an estimate from the learner's own answers, never an official score."""

    min_items: int
    answered: dict[str, int]
    language: PredictedSection | None = None
    listening: PredictedSection | None = None
    total: PredictedSection | None = None
    pass_likelihood: float | None = None


class StartIn(BaseModel):
    mode: Literal["simulation", "practice"]
    scope: str | None = None  # practice: moji | bunpou | choukai | <mondai id> | review


class AnswerIn(BaseModel):
    index: int
    choice: int | None = None  # None clears the answer (simulation)


class AnswerOut(BaseModel):
    saved: bool
    feedback: ItemFeedback | None = None


class SectionOut(BaseModel):
    n: int
    id: str
    title: str
    minutes: int | None = None
    state: Literal["pending", "open", "closed"]
    deadline: datetime | None = None
    closed_at: datetime | None = None


class ShortfallOut(BaseModel):
    mondai: str
    wanted: int
    served: int


class ExamSessionOut(BaseModel):
    id: uuid.UUID
    mode: str
    scope: str | None = None
    status: str
    set_version: str
    created_at: datetime
    submitted_at: datetime | None = None
    server_now: datetime
    sections: list[SectionOut]
    shortfall: list[ShortfallOut]
    items: list[ItemOut]
    result: ExamResult | None = None


class HistoryItem(BaseModel):
    id: uuid.UUID
    mode: str
    scope: str | None = None
    status: str
    created_at: datetime
    submitted_at: datetime | None = None
    scores: Scores | None = None
    answered: int
    total: int


class HistoryOut(BaseModel):
    items: list[HistoryItem]


class ReviewItem(BaseModel):
    item_id: str
    mondai: str
    kind: str
    prompt: str | None = None
    build: Build | None = None
    passage: str | None = None
    table: Table | None = None
    audio: AudioOut | None = None
    options: list[str]
    answer: int
    explanation: str
    explanation_en: str | None = None
    reading: ItemReading | None = None
    last_choice: int | None = None
    missed_at: datetime


class ReviewOut(BaseModel):
    items: list[ReviewItem]

# ── rows the repository hands to the bank builder ────────────────────────────────────────────
@dataclass(frozen=True)
class VocabRow:
    id: uuid.UUID
    surface: str
    reading: str
    gloss_id: str | None = None
    gloss_en: str | None = None


@dataclass(frozen=True)
class KanjiRow:
    """A kanji's readings and meanings from the kanji table, for look-alike notes (AC-005-19)."""
    char: str
    on_yomi: tuple[str, ...] = ()
    kun_yomi: tuple[str, ...] = ()
    meaning_id: str | None = None
    meaning_en: str | None = None


class GlossEntry(BaseModel):
    """A particle or grammar form explained in both languages (AC-005-19). `reading` is the kana
    of an entry written with kanji."""

    reading: str | None = None
    id: str = Field(min_length=1)
    en: str = Field(min_length=1)


@dataclass(frozen=True)
class ExerciseRow:
    id: uuid.UUID
    type: str
    skill: str
    content: dict[str, Any]
    grading: dict[str, Any]
    explanation_en: str | None = None  # the row's own English explanation

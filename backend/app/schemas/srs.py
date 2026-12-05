"""SRS + reader wire DTOs (api-contract §7)."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


Rating = Literal[1, 2, 3, 4]
ReviewMode = Literal["recognition", "production", "spoken"]


class KanjiExampleOut(BaseModel):
    ja: str
    furigana: str | None = None
    gloss_id: str | None = None
    gloss_en: str | None = None


class KanjiFront(BaseModel):
    char: str
    prompt: str = "reading + meaning?"


class KanjiBack(BaseModel):
    char: str
    on_yomi: list[str] = Field(default_factory=list)
    kun_yomi: list[str] = Field(default_factory=list)
    primary_reading: str | None = None
    meaning_id: str | None = None
    meaning_en: str | None = None
    mnemonic: str | None = None
    strokes: int | None = None
    examples: list[KanjiExampleOut] = Field(default_factory=list)


class DueItem(BaseModel):
    id: UUID
    card_type: str
    ref_id: str
    due: datetime
    front: KanjiFront
    back: KanjiBack
    fsrs_state: dict = Field(default_factory=dict)


class SessionMeta(BaseModel):
    """Frozen daily-session pointer — lets the client resume the same set at the right card."""

    id: UUID
    completed: int  # frozen cards already reviewed this session (the resume index)
    total: int  # number of cards in the frozen set


class DueOut(BaseModel):
    items: list[DueItem]
    total_due: int
    deck_size: int
    session: SessionMeta | None = None  # only set by /due/personalized


class CheckIn(BaseModel):
    card_id: UUID
    answer: str
    mode: ReviewMode = "production"


class CheckOut(BaseModel):
    correct: bool
    normalized_answer: str
    expected: list[str]
    primary_reading: str | None = None


class RecallSkipIn(BaseModel):
    card_id: UUID
    reviewed_at: datetime


class RecallEventOut(BaseModel):
    id: UUID
    card_id: UUID
    kanji_char: str
    outcome: str
    answer_text: str | None
    reviewed_at: datetime


class RecallHistoryOut(BaseModel):
    items: list[RecallEventOut]


class ReviewIn(BaseModel):
    card_id: UUID
    rating: Rating
    reviewed_at: datetime
    mode: ReviewMode = "production"
    spoken_reading: str | None = None
    production_answer: str | None = None
    production_correct: bool | None = None


class ReviewOut(BaseModel):
    card_id: UUID
    next_due: datetime
    fsrs_state: dict
    spoken_correct: bool | None = None


class SyncReviewItem(BaseModel):
    client_id: UUID
    card_id: UUID
    rating: Rating
    reviewed_at: datetime
    mode: ReviewMode = "recognition"


class SyncIn(BaseModel):
    reviews: list[SyncReviewItem] = Field(max_length=500)


class SyncApplied(BaseModel):
    client_id: UUID
    card_id: UUID
    next_due: datetime
    fsrs_state: dict


class SyncConflict(BaseModel):
    client_id: UUID
    reason: str


class SyncOut(BaseModel):
    applied: list[SyncApplied]
    conflicts: list[SyncConflict] = Field(default_factory=list)


class BootstrapOut(BaseModel):
    created: int
    deck_size: int

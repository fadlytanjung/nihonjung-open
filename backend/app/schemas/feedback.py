"""Admin DTOs for learner exercise reports (doc 41 §1)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class FeedbackExerciseSummary(BaseModel):
    id: uuid.UUID
    chapter_id: uuid.UUID
    chapter_no: int | None = None
    chapter_title: str | None = None
    type: str
    position: int
    content: dict[str, Any]
    grading: dict[str, Any]
    explanation_id: str | None = None
    explanation_en: str | None = None
    explanation_romaji: str | None = None
    evidence_chunk_ids: list[str] = Field(default_factory=list)
    source_id: uuid.UUID | None = None
    page: int | None = None
    status: str
    edited: bool = False


class FeedbackAdminOut(BaseModel):
    id: uuid.UUID
    exercise_id: uuid.UUID
    user_id: uuid.UUID
    user_email: str | None = None
    vote: str | None = None
    reason: str | None = None
    comment: str | None = None
    lang: str
    status: str
    created_at: datetime | None = None
    exercise: FeedbackExerciseSummary


class FeedbackPage(BaseModel):
    items: list[FeedbackAdminOut] = Field(default_factory=list)
    total: int = 0


class ValidateFeedbackIn(BaseModel):
    valid: bool
    note: str | None = None


class EvidenceChunkOut(BaseModel):
    id: str
    page: int | None = None
    section_path: list[str] = Field(default_factory=list)
    md: str = ""


class ExerciseEvidenceOut(BaseModel):
    exercise_id: uuid.UUID
    chunks: list[EvidenceChunkOut] = Field(default_factory=list)
    markdown: str = ""

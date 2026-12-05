"""DTOs for per-item LLM improvement with an approve/reject gate (doc 41 §3/§4)."""
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ImproveIn(BaseModel):
    """Ask the LLM to fix one item; the result is a *proposal* (approve/reject before it applies)."""

    instruction: str = Field(min_length=1)
    regenerate: list[str] = Field(default_factory=lambda: ["content", "grading", "explanation"])


class ProposedPatch(BaseModel):
    """The LLM's proposed change — only provided fields are applied on approval."""

    content: dict[str, Any] | None = None
    grading: dict[str, Any] | None = None
    explanation_id: str | None = None
    explanation_en: str | None = None
    explanation_romaji: str | None = None


class RejectIn(BaseModel):
    note: str | None = None


class RevisionOut(BaseModel):
    id: uuid.UUID
    exercise_id: uuid.UUID
    version: int
    status: str                 # proposed | applied | rejected | history
    change_kind: str
    snapshot: dict[str, Any] = Field(default_factory=dict)
    instruction: str | None = None
    note: str | None = None
    created_at: datetime | None = None
    resolved_at: datetime | None = None

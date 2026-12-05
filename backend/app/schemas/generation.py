"""Generation + chapter DTOs (doc 39)."""
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ChapterIn(BaseModel):
    """Register/link a chapter (Bab). `level` is internal grounding metadata."""

    level: str = "N5"
    chapter_no: int = Field(ge=1)
    title_id: str | None = None
    title_en: str | None = None
    order_index: int | None = None     # defaults to chapter_no when omitted


class ChapterOut(BaseModel):
    id: uuid.UUID
    level: str
    chapter_no: int
    title_id: str | None = None
    title_en: str | None = None
    order_index: int
    status: str


class ChapterAdminOut(ChapterOut):
    exercise_count: int = 0
    material_source_count: int = 0


class MaterialSource(BaseModel):
    source_id: str
    file_name: str | None = None
    lesson: int | None = None
    chunk_count: int


class ChapterMaterialOut(BaseModel):
    """What generation will ground on for a chapter (doc 40) — sources + a markdown preview."""

    chapter_no: int
    chunk_count: int
    sources: list[MaterialSource] = Field(default_factory=list)
    markdown_preview: str = ""


class GenerateParams(BaseModel):
    """Per-chapter generation budget + options (doc 39 §3)."""

    counts_by_type: dict[str, int] = Field(default_factory=dict)
    # None → both ["id","en"] (mirror); a list → exactly those (default UI sends ["id"]).
    langs: list[str] | None = None
    audio: bool = False                 # deferred in this slice; text-first
    level: str = "N5"
    mode: Literal["topup", "rebuild"] = "topup"


class GenerationRunOut(BaseModel):
    id: uuid.UUID
    chapter_id: uuid.UUID
    status: str
    params: dict[str, Any] = Field(default_factory=dict)
    model: str | None = None
    totals: dict[str, Any] | None = None
    error: str | None = None
    created_at: datetime | None = None
    finished_at: datetime | None = None


class BackfillEvidenceOut(BaseModel):
    """POST /admin/chapters/{id}/backfill-evidence — legacy page refs → chunk ids."""

    scanned: int
    updated: int
    skipped: int
    failed: int

"""DTOs for upload-once + slice-into-chapters (doc 18 §7)."""
import uuid

from pydantic import BaseModel, Field


class StagedUploadOut(BaseModel):
    upload_id: uuid.UUID
    file_name: str
    page_count: int | None = None
    status: str


class StagedSliceOut(BaseModel):
    """One slice already cut from an original — what's covered (doc 18 §7)."""

    source_id: uuid.UUID
    chapter_no: int | None = None       # = the slice's lesson
    page_start: int | None = None
    page_end: int | None = None
    status: str
    chunk_count: int = 0


class StagedOriginalOut(BaseModel):
    """A re-sliceable staged upload + the slices already produced from it."""

    upload_id: uuid.UUID
    file_name: str
    mime_type: str | None = None
    page_count: int | None = None
    status: str
    slices: list[StagedSliceOut] = Field(default_factory=list)


class StagedOriginalPage(BaseModel):
    """Paginated + searchable staged originals for the admin "continue slicing" list."""

    items: list[StagedOriginalOut] = Field(default_factory=list)
    total: int


class SliceSpec(BaseModel):
    page_from: int = Field(ge=1)
    page_to: int = Field(ge=1)
    chapter_no: int = Field(ge=1)
    title_id: str | None = None
    title_en: str | None = None


class ProcessIn(BaseModel):
    """Slice the staged file into chapters, or ingest it whole as reference-only material."""

    slices: list[SliceSpec] = Field(default_factory=list)
    reference: bool = False          # True or empty slices → ingest whole file, no chapter
    level: str = "N5"
    source_lang: str | None = None
    translate_to: list[str] = Field(default_factory=list)


class ProcessResultItem(BaseModel):
    source_id: uuid.UUID
    chapter_id: uuid.UUID | None = None
    chapter_no: int | None = None
    status: str                      # "ingesting" | "duplicate"


class ProcessOut(BaseModel):
    upload_id: uuid.UUID
    items: list[ProcessResultItem]


class SourcePayloadIn(BaseModel):
    """Backfill chunk payload (+ Postgres source) for a source ingested with missing metadata."""

    lesson: int | None = None
    jlpt: str | None = None


class SourcePayloadOut(BaseModel):
    source_id: uuid.UUID
    updated_points: int
    payload: dict[str, object]


class SourceAdminOut(BaseModel):
    id: uuid.UUID
    file_name: str
    original_name: str | None = None
    mime_type: str | None = None
    lesson: int | None = None
    jlpt: str | None = None
    status: str
    chunk_count: int = 0
    page_count: int | None = None
    page_start: int | None = None
    page_end: int | None = None
    has_file: bool = False
    is_image: bool = False


class SourcePage(BaseModel):
    items: list[SourceAdminOut]
    total: int


class SignedUrlOut(BaseModel):
    url: str
    mime_type: str | None = None
    is_image: bool = False

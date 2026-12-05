"""DTOs for merge-back: reconstructing full page/chapter markdown from the chunk store (doc 40)."""
from pydantic import BaseModel, Field


class MergeBlock(BaseModel):
    """One reconstructed block, in document order — structural view for the reader/generator."""

    chunk_index: int | None = None
    page: int | None = None
    section_path: list[str] = Field(default_factory=list)
    content_type: str | None = None
    md: str = ""
    table_html: str | None = None


class MergedMarkdownOut(BaseModel):
    """A stitched source/chapter document: one markdown string + the ordered blocks behind it."""

    source_id: str | None = None
    lesson: int | None = None
    file_name: str | None = None
    lang: str | None = None
    page_from: int | None = None
    page_to: int | None = None
    chunk_count: int
    markdown: str
    blocks: list[MergeBlock]

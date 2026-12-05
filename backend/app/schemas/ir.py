"""Normalized intermediate representation (IR) — our parser-agnostic document model.

Every parser adapter ([`providers/parser.py`]) maps its native output into these types. The
chunker ([`jobs/pipeline/chunk.py`]) and everything downstream consume **only** the IR — never
a parser's raw payload. This is what makes swapping parsers cheap (ADR-013).
"""
from pydantic import BaseModel, Field

# normalized block kinds (parser-specific types are mapped onto these)
BlockType = str  # "heading" | "paragraph" | "list" | "table" | "image" | "header" | "footer"


class BBox(BaseModel):
    page: int | None = None
    x: float | None = None
    y: float | None = None
    w: float | None = None
    h: float | None = None
    label: str | None = None
    confidence: float | None = None


class Block(BaseModel):
    order: int                      # global order within the document
    page: int | None = None         # original document page number
    type: BlockType = "paragraph"
    text: str = ""                  # plain text
    md: str = ""                    # rich markdown (tables etc.)
    level: int | None = None        # heading level (1..n)
    section_path: list[str] = Field(default_factory=list)  # ancestor headings, root→leaf
    bbox: list[BBox] = Field(default_factory=list)
    table_html: str | None = None
    table_csv: str | None = None


class ParsedDocument(BaseModel):
    source_id: str
    parser: str                     # provider name (provenance)
    parser_version: str | None = None
    page_count: int = 0
    blocks: list[Block] = Field(default_factory=list)

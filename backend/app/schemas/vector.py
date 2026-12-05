"""Our **own** vector-store payload schema (parser-independent, stable).

This is the contract for what lives in the vector store (pgvector `chunks`, ADR-018). It is built by the chunker from the IR
([`schemas/ir.py`]), NOT copied from any parser's payload. Changing the parser must never
change this schema — only the IR mapping in the parser adapter changes (ADR-013/014).

Bump `PAYLOAD_SCHEMA_VERSION` when fields change; that is the trigger to re-ingest.
"""
from pydantic import BaseModel, Field

PAYLOAD_SCHEMA_VERSION = 1


class ChunkPayload(BaseModel):
    # ── identity / tenancy / filtering ──
    source_id: str
    owner_id: str
    visibility: str = "shared"
    file_name: str
    original_name: str | None = None
    lesson: int | None = None
    jlpt: str | None = None                 # internal-only grounding metadata (never shown in UI)

    # ── content (self-contained for grounding + reconstruction) ──
    content_type: str = "text"              # text | heading | table
    block_types: list[str] = Field(default_factory=list)
    lang: str = "ja"                        # ja | mixed | other
    text: str                               # plain text (embedded + grounding)
    md: str = ""                            # rich markdown
    table_html: str | None = None
    table_csv: str | None = None

    # ── location / order / linkage (mergeable, ADR-014) ──
    page: int | None = None
    section_path: list[str] = Field(default_factory=list)
    chunk_index: int = 0
    prev_chunk_id: str | None = None
    next_chunk_id: str | None = None
    char_start: int | None = None
    char_end: int | None = None
    bbox: list[dict] = Field(default_factory=list)

    # ── provenance ──
    parser: str = "unknown"
    schema_version: int = PAYLOAD_SCHEMA_VERSION

"""ORM models for the ingestion slice (sources + the parser cache + the pgvector `chunks` store).

The full schema is created by the per-table Alembic migrations; these map only the tables the
ingestion/retrieval code reads/writes. Add more model modules (user, content, srs…) as those
features are built — one domain per file.
"""
import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import Computed, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RawParse(Base):
    """Dev cache of a parser result, content-addressed by file_hash + params hash.

    `cache_key` is a human-readable display label only (filenames can collide across folders);
    the cache lookup keys on `file_hash` so identical bytes hit and different bytes miss.
    """

    __tablename__ = "raw_parses"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cache_key: Mapped[str] = mapped_column(String)               # display label, e.g. Ame.png
    file_hash: Mapped[str | None] = mapped_column(String)        # sha256 of the artifact (dedup key)
    file_name: Mapped[str] = mapped_column(String)
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    params_hash: Mapped[str] = mapped_column(String)
    llama_job_id: Mapped[str | None] = mapped_column(String)
    page_count: Mapped[int | None] = mapped_column(Integer)
    raw_json: Mapped[dict] = mapped_column(JSONB)               # the full, native parser response
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Source(Base):
    """One source file.

    `kind` distinguishes an ingestible content source from a staged parent:
      - "material" (default): the standalone upload, a per-chapter slice, or a reference file —
        this is what gets parsed/chunked/embedded into the vector store.
      - "original": a file uploaded once and kept in GCS only so it can be re-sliced later
        (upload-once + slice-into-chapters, doc 18 §7). Never ingested itself; each produced
        slice is a child `Source` (`parent_source_id`) of "material" kind.
    """

    __tablename__ = "sources"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String, default="material")  # material | original
    parent_source_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sources.id", ondelete="SET NULL")
    )
    file_name: Mapped[str] = mapped_column(String)             # cache-key-style display name
    original_name: Mapped[str] = mapped_column(String)
    mime_type: Mapped[str] = mapped_column(String)
    file_hash: Mapped[str | None] = mapped_column(String)
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    cache_key: Mapped[str | None] = mapped_column(String)
    lesson: Mapped[int | None] = mapped_column(Integer)
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    visibility: Mapped[str] = mapped_column(String, default="shared")
    jlpt: Mapped[str | None] = mapped_column(String)          # internal grounding metadata only
    source_lang: Mapped[str] = mapped_column(String, default="id")   # language of the materials
    translate_to: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)  # extra langs to store
    gcs_path: Mapped[str | None] = mapped_column(String)      # gs:// URI of the stored (sliced/full) file
    status: Mapped[str] = mapped_column(String, default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    page_count: Mapped[int | None] = mapped_column(Integer)
    raw_parse_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("raw_parses.id"))
    cache_hit: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ingested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Chunk(Base):
    """One embedded chunk of a source in one language — the vector store (ADR-018, doc 09).

    `payload` is the full ChunkPayload (ADR-013/014). The filter columns are GENERATED from it, so
    patching the payload (`VectorRepo.set_source_payload`) updates them too. `id` is the
    content-stable uuid5 `chunk_point_id`, not a uuid7 (ADR-018).
    """
    __tablename__ = "chunks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sources.id", ondelete="CASCADE"), nullable=False
    )
    embedding: Mapped[list[float]] = mapped_column(Vector(1536), nullable=False)  # = VECTOR_DIM
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    owner_id: Mapped[str | None] = mapped_column(Text, Computed("payload->>'owner_id'", persisted=True))
    visibility: Mapped[str | None] = mapped_column(Text, Computed("payload->>'visibility'", persisted=True))
    lang: Mapped[str | None] = mapped_column(Text, Computed("payload->>'lang'", persisted=True))
    content_type: Mapped[str | None] = mapped_column(
        Text, Computed("payload->>'content_type'", persisted=True)
    )
    lesson: Mapped[int | None] = mapped_column(
        Integer, Computed("(payload->>'lesson')::integer", persisted=True)
    )
    page: Mapped[int | None] = mapped_column(Integer, Computed("(payload->>'page')::integer", persisted=True))
    chunk_index: Mapped[int | None] = mapped_column(
        Integer, Computed("(payload->>'chunk_index')::integer", persisted=True)
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

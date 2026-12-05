"""chunks

The vector store as a table (ADR-018, doc 09 §1). `payload` is the full ChunkPayload (ADR-013/014);
the filter columns are GENERATED from it so `payload || patch` (set_source_payload) can never leave a
stale filter. No ANN index on `embedding`: exact KNN at this scale always fills top-k under filters.

Revision ID: 0060_chunks
Revises: 0059_vector_extension
"""
import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0060_chunks"
down_revision = "0059_vector_extension"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def generated(name: str, type_, expr: str) -> sa.Column:
    return sa.Column(name, type_, sa.Computed(expr, persisted=True))


def upgrade() -> None:
    op.create_table(
        "chunks",
        sa.Column("id", UID, primary_key=True),  # chunk_point_id (uuid5), not uuid7 — ADR-018
        sa.Column(
            "source_id", UID, sa.ForeignKey("sources.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("embedding", Vector(1536), nullable=False),
        sa.Column("payload", JSONB, nullable=False),
        generated("owner_id", sa.Text, "payload->>'owner_id'"),
        generated("visibility", sa.Text, "payload->>'visibility'"),
        generated("lang", sa.Text, "payload->>'lang'"),
        generated("content_type", sa.Text, "payload->>'content_type'"),
        generated("lesson", sa.Integer, "(payload->>'lesson')::integer"),
        generated("page", sa.Integer, "(payload->>'page')::integer"),
        generated("chunk_index", sa.Integer, "(payload->>'chunk_index')::integer"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_chunks_source_id", "chunks", ["source_id", "lang", "page", "chunk_index"]
    )
    op.create_index("ix_chunks_lesson", "chunks", ["lesson", "lang"])


def downgrade() -> None:
    op.drop_table("chunks")

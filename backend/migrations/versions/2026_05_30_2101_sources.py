"""sources

Revision ID: 0002_sources
Revises: 0001_raw_parses
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0002_sources"
down_revision = '0001_raw_parses'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "sources",
        sa.Column("id", UID, primary_key=True),
        sa.Column("file_name", sa.String, nullable=False),
        sa.Column("original_name", sa.String, nullable=False),
        sa.Column("mime_type", sa.String, nullable=False),
        sa.Column("file_hash", sa.String),
        sa.Column("page_start", sa.Integer),
        sa.Column("page_end", sa.Integer),
        sa.Column("cache_key", sa.String),
        sa.Column("lesson", sa.Integer),
        sa.Column("owner_id", UID, nullable=False),
        sa.Column("visibility", sa.String, nullable=False, server_default="shared"),
        sa.Column("jlpt", sa.String),
        sa.Column("status", sa.String, nullable=False, server_default="pending"),
        sa.Column("error", sa.Text),
        sa.Column("chunk_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("page_count", sa.Integer),
        sa.Column("raw_parse_id", UID, sa.ForeignKey("raw_parses.id")),
        sa.Column("cache_hit", sa.Boolean, nullable=False, server_default=sa.false()),
        ts(), sa.Column("ingested_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_sources_status", "sources", ["status"])
    op.create_index("ix_sources_lesson", "sources", ["lesson"])


def downgrade() -> None:
    op.drop_table("sources")

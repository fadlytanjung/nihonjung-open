"""raw_parses

Revision ID: 0001_raw_parses
Revises: (base)
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0001_raw_parses"
down_revision = None
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "raw_parses",
        sa.Column("id", UID, primary_key=True),
        sa.Column("cache_key", sa.String, nullable=False, unique=True),
        sa.Column("file_name", sa.String, nullable=False),
        sa.Column("page_start", sa.Integer),
        sa.Column("page_end", sa.Integer),
        sa.Column("params_hash", sa.String, nullable=False),
        sa.Column("llama_job_id", sa.String),
        sa.Column("page_count", sa.Integer),
        sa.Column("raw_json", JSONB, nullable=False),
        ts(),
    )


def downgrade() -> None:
    op.drop_table("raw_parses")

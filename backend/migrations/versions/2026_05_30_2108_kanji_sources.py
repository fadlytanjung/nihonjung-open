"""kanji_sources

Revision ID: 0009_kanji_sources
Revises: 0008_kanji
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0009_kanji_sources"
down_revision = '0008_kanji'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "kanji_sources",
        sa.Column("char", sa.String, primary_key=True),
        sa.Column("source_id", UID, primary_key=True),
        sa.Column("lesson", sa.Integer),
    )


def downgrade() -> None:
    op.drop_table("kanji_sources")

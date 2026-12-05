"""vocab

Revision ID: 0010_vocab
Revises: 0009_kanji_sources
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0010_vocab"
down_revision = '0009_kanji_sources'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "vocab",
        sa.Column("id", UID, primary_key=True),
        sa.Column("surface", sa.String, nullable=False), sa.Column("reading", sa.String, nullable=False),
        sa.Column("gloss_id", sa.String), sa.Column("gloss_en", sa.String), sa.Column("pos", sa.String),
        sa.Column("lesson", sa.Integer), sa.Column("source_id", UID), sa.Column("evidence_chunk_id", UID),
        ts(), ts("updated_at"),
    )


def downgrade() -> None:
    op.drop_table("vocab")

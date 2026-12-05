"""examples

Revision ID: 0012_examples
Revises: 0011_grammar_points
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0012_examples"
down_revision = '0011_grammar_points'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "examples",
        sa.Column("id", UID, primary_key=True), sa.Column("ja", sa.Text, nullable=False),
        sa.Column("furigana", sa.Text), sa.Column("gloss_id", sa.String), sa.Column("gloss_en", sa.String),
        sa.Column("lesson", sa.Integer), sa.Column("source_id", UID), sa.Column("evidence_chunk_id", UID),
        sa.Column("grammar_point_id", UID), sa.Column("vocab_id", UID), sa.Column("kanji_char", sa.String),
        ts(),
    )


def downgrade() -> None:
    op.drop_table("examples")

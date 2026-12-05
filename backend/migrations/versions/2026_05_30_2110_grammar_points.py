"""grammar_points

Revision ID: 0011_grammar_points
Revises: 0010_vocab
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0011_grammar_points"
down_revision = '0010_vocab'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "grammar_points",
        sa.Column("id", UID, primary_key=True), sa.Column("name", sa.String, nullable=False),
        sa.Column("lesson", sa.Integer), sa.Column("jlpt", sa.String),
        sa.Column("explanation_id", sa.Text), sa.Column("explanation_en", sa.Text),
        sa.Column("structure", sa.Text), sa.Column("source_id", UID), sa.Column("evidence_chunk_id", UID),
        ts(), ts("updated_at"),
    )


def downgrade() -> None:
    op.drop_table("grammar_points")

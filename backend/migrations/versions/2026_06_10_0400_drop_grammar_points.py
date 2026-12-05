"""drop grammar_points (orphan table — never modelled or used)

The `grammar_points` table was created early (0011) but no ORM model, repo, or query ever
referenced it — grammar lands via the lessons/exercise models (F15), not this table. It is empty
in every environment, so dropping it is a no-op data-wise. Downgrade recreates the original shape.

Revision ID: 0055_drop_grammar_points
Revises: 0054_drop_kanji_radicals
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0055_drop_grammar_points"
down_revision = "0054_drop_kanji_radicals"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.drop_table("grammar_points")


def downgrade() -> None:
    op.create_table(
        "grammar_points",
        sa.Column("id", UID, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("lesson", sa.Integer),
        sa.Column("jlpt", sa.String),
        sa.Column("explanation_id", sa.Text),
        sa.Column("explanation_en", sa.Text),
        sa.Column("structure", sa.Text),
        sa.Column("source_id", UID),
        sa.Column("evidence_chunk_id", UID),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

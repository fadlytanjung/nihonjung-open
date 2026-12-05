"""exercises

Revision ID: 0013_exercises
Revises: 0012_examples
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0013_exercises"
down_revision = '0012_examples'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "exercises",
        sa.Column("id", UID, primary_key=True), sa.Column("source_id", UID, nullable=False),
        sa.Column("grammar_point_id", UID), sa.Column("lesson", sa.Integer),
        sa.Column("prompt", sa.Text, nullable=False), sa.Column("answer", sa.Text),
        sa.Column("style", sa.String), sa.Column("raw", JSONB), ts(),
    )


def downgrade() -> None:
    op.drop_table("exercises")

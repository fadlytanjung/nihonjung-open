"""drop exercise_explain_cache (ask-why follow-up retired)

Revision ID: 0052_drop_exercise_explain_cache
Revises: 0051_users_preferences
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0052_drop_exercise_explain_cache"
down_revision = "0051_users_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("exercise_explain_cache")


def downgrade() -> None:
    op.create_table(
        "exercise_explain_cache",
        sa.Column("exercise_id", UUID(as_uuid=True), sa.ForeignKey("exercises.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("lang", sa.Text(), primary_key=True),
        sa.Column("question_hash", sa.Text(), primary_key=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("body_romaji", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

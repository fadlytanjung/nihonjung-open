"""exercise_explain_cache (cached "ask why" follow-up)

One row per (exercise, lang, normalized question) (doc 38 §4.7). A hit returns free; a miss costs
one grounded LLM call, then stores here so the same question is never re-billed.

Revision ID: 0048_exercise_explain_cache
Revises: 0047_exercise_feedback
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0048_exercise_explain_cache"
down_revision = "0047_exercise_feedback"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "exercise_explain_cache",
        sa.Column("exercise_id", UID, nullable=False),
        sa.Column("lang", sa.Text, nullable=False),
        sa.Column("question_hash", sa.Text, nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("body_romaji", sa.Text, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["exercise_id"], ["exercises.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("exercise_id", "lang", "question_hash"),
    )


def downgrade() -> None:
    op.drop_table("exercise_explain_cache")

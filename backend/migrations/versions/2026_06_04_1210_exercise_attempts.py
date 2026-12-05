"""exercise_attempts (per-user runtime; one row per answer)

The granular learner-answer log (doc 38 §4.5) feeding XP, lesson progress, and future
personalization. Shared bank, per-user state.

Revision ID: 0046_exercise_attempts
Revises: 0045_audio_assets
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0046_exercise_attempts"
down_revision = "0045_audio_assets"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "exercise_attempts",
        sa.Column("id", UID, nullable=False),
        sa.Column("user_id", UID, nullable=False),
        sa.Column("exercise_id", UID, nullable=False),
        sa.Column("lang", sa.Text, nullable=False, server_default="id"),
        sa.Column("answer", JSONB, nullable=True),
        sa.Column("correct", sa.Boolean, nullable=False),
        sa.Column("elapsed_ms", sa.Integer, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["exercise_id"], ["exercises.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_attempts_user_time", "exercise_attempts", ["user_id", sa.text("created_at DESC")]
    )
    op.create_index("ix_attempts_exercise", "exercise_attempts", ["exercise_id"])


def downgrade() -> None:
    op.drop_index("ix_attempts_exercise", table_name="exercise_attempts")
    op.drop_index("ix_attempts_user_time", table_name="exercise_attempts")
    op.drop_table("exercise_attempts")

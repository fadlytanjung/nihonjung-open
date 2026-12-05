"""exercise_feedback (the improvement signal, validated before it acts)

A 👍/👎 learner report (doc 38 §4.6). A 'down' is a SIGNAL, not an edit: it lands `pending` and an
admin must validate it before it flags the item or enables AI-improve (doc 41). One row per
(user, exercise).

Revision ID: 0047_exercise_feedback
Revises: 0046_exercise_attempts
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0047_exercise_feedback"
down_revision = "0046_exercise_attempts"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "exercise_feedback",
        sa.Column("id", UID, nullable=False),
        sa.Column("user_id", UID, nullable=False),
        sa.Column("exercise_id", UID, nullable=False),
        sa.Column("vote", sa.Text, nullable=True),
        sa.Column("reason", sa.Text, nullable=True),
        sa.Column("comment", sa.Text, nullable=True),
        sa.Column("lang", sa.Text, nullable=False, server_default="id"),
        sa.Column("status", sa.Text, nullable=False, server_default="pending"),
        sa.Column("validated_by", UID, nullable=True),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution", sa.Text, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["exercise_id"], ["exercises.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["validated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "exercise_id", name="uq_exercise_feedback_user_exercise"
        ),
    )
    op.create_index("ix_feedback_status", "exercise_feedback", ["status", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_feedback_status", table_name="exercise_feedback")
    op.drop_table("exercise_feedback")

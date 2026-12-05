"""exam_answers (spec 005)

One row per answered (or, at submit, blank) item of an exam session. `user_id`, `mondai` and
`mode` are copied from the session so prediction and review read one table, always filtered by
user.

Revision ID: 0064_exam_answers
Revises: 0063_exam_sessions
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0064_exam_answers"
down_revision = "0063_exam_sessions"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "exam_answers",
        sa.Column("id", UID, nullable=False),
        sa.Column("session_id", UID, nullable=False),
        sa.Column("user_id", UID, nullable=False),
        sa.Column("item_index", sa.Integer, nullable=False),
        sa.Column("item_id", sa.Text, nullable=False),
        sa.Column("mondai", sa.Text, nullable=False),
        sa.Column("mode", sa.Text, nullable=False),
        sa.Column("choice", sa.Integer, nullable=True),            # null = left blank
        sa.Column("correct", sa.Boolean, nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["exam_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "item_index", name="uq_exam_answers_session_item"),
    )
    op.create_index("ix_exam_answers_user_time", "exam_answers", ["user_id", sa.text("answered_at DESC")])
    op.create_index("ix_exam_answers_user_item", "exam_answers", ["user_id", "item_id"])


def downgrade() -> None:
    op.drop_index("ix_exam_answers_user_item", table_name="exam_answers")
    op.drop_index("ix_exam_answers_user_time", table_name="exam_answers")
    op.drop_table("exam_answers")

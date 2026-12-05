"""lesson_progress (durable per-user part progress + unlock gate)

A chapter's active exercises are sliced into ordered PARTS the learner clears one at a time
(doc 42). This is the authoritative unlock gate + achievement record: a part flips `done` when its
frozen set is completed, which unlocks the next part / (when all parts done) the next chapter.
Gating is part/chapter completion — never XP. One row per (user, chapter, part).

Revision ID: 0049_lesson_progress
Revises: 0048_exercise_explain_cache
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0049_lesson_progress"
down_revision = "0048_exercise_explain_cache"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "lesson_progress",
        sa.Column("id", UID, nullable=False),
        sa.Column("user_id", UID, nullable=False),
        sa.Column("chapter_id", UID, nullable=False),
        sa.Column("part_index", sa.Integer, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="active"),
        sa.Column("total", sa.Integer, nullable=False, server_default="0"),
        sa.Column("best_accuracy", sa.Numeric(5, 2), nullable=True),
        sa.Column("perfect", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("stars", sa.SmallInteger, nullable=False, server_default="0"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapters.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "chapter_id", "part_index", name="uq_lesson_progress_user_chapter_part"
        ),
    )
    op.create_index("ix_lesson_progress_user_chapter", "lesson_progress", ["user_id", "chapter_id"])


def downgrade() -> None:
    op.drop_index("ix_lesson_progress_user_chapter", table_name="lesson_progress")
    op.drop_table("lesson_progress")

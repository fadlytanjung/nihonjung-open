"""study_sessions: add chapter_id + part_index (lesson sessions)

A lesson session (kind='lesson') freezes one chapter PART's exercise ids (doc 42). chapter_id +
part_index scope the freeze so a lesson resumes the same part and the completed row is the durable
"did this lesson" history. Both nullable — kanji sessions leave them null.

Revision ID: 0050_study_session_lesson_cols
Revises: 0049_lesson_progress
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0050_study_session_lesson_cols"
down_revision = "0049_lesson_progress"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.add_column("study_sessions", sa.Column("chapter_id", UID, nullable=True))
    op.add_column("study_sessions", sa.Column("part_index", sa.Integer, nullable=True))
    op.create_foreign_key(
        "fk_study_sessions_chapter_id",
        "study_sessions",
        "chapters",
        ["chapter_id"],
        ["id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint("fk_study_sessions_chapter_id", "study_sessions", type_="foreignkey")
    op.drop_column("study_sessions", "part_index")
    op.drop_column("study_sessions", "chapter_id")

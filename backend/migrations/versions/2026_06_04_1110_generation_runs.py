"""generation_runs

Audit + params + totals for each per-chapter content-generation run (doc 39). One row per
"Generate" click. See doc 38 §4.4.

Revision ID: 0038_generation_runs
Revises: 0037_chapters
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0038_generation_runs"
down_revision = "0037_chapters"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "generation_runs",
        sa.Column("id", UID, nullable=False),
        sa.Column("chapter_id", UID, nullable=False),
        sa.Column("params", JSONB, nullable=False, server_default="{}"),
        sa.Column("status", sa.Text, nullable=False, server_default="running"),
        sa.Column("requested_by", UID, nullable=True),
        sa.Column("model", sa.Text, nullable=True),
        sa.Column("totals", JSONB, nullable=True),
        sa.Column("error", sa.Text, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapters.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_generation_runs_chapter", "generation_runs", ["chapter_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_generation_runs_chapter", table_name="generation_runs")
    op.drop_table("generation_runs")

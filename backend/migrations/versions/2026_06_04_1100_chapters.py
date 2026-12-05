"""chapters

The learning-path registry: one row per Bab (chapter). Decouples the path from individual source
files. `level` is internal grounding metadata (never shown in UI). See doc 38 §4.1.

Revision ID: 0037_chapters
Revises: 0036_users_onboarding
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0037_chapters"
down_revision = "0036_users_onboarding"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "chapters",
        sa.Column("id", UID, nullable=False),
        sa.Column("level", sa.Text, nullable=False, server_default="N5"),
        sa.Column("chapter_no", sa.Integer, nullable=False),
        sa.Column("title_id", sa.Text, nullable=True),
        sa.Column("title_en", sa.Text, nullable=True),
        sa.Column("order_index", sa.Integer, nullable=False, server_default="0"),
        sa.Column("status", sa.Text, nullable=False, server_default="draft"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("uq_chapters_level_no", "chapters", ["level", "chapter_no"], unique=True)
    op.create_index("ix_chapters_order", "chapters", ["order_index"])


def downgrade() -> None:
    op.drop_index("ix_chapters_order", table_name="chapters")
    op.drop_index("uq_chapters_level_no", table_name="chapters")
    op.drop_table("chapters")

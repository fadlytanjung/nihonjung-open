"""exam_sessions (spec 005)

One mock exam or practice round. `items` holds the served items WITH their keys (server-only);
`sections` holds each section's state and deadline; `scores` the graded result.

Revision ID: 0063_exam_sessions
Revises: 0062_quotas_exam_access
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0063_exam_sessions"
down_revision = "0062_quotas_exam_access"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "exam_sessions",
        sa.Column("id", UID, nullable=False),
        sa.Column("user_id", UID, nullable=False),
        sa.Column("mode", sa.Text, nullable=False),               # simulation | practice
        sa.Column("scope", sa.Text, nullable=True),               # practice: section | mondai | review
        sa.Column("set_version", sa.Text, nullable=False),
        sa.Column("items", JSONB, nullable=False),
        sa.Column("sections", JSONB, nullable=False),
        sa.Column("shortfall", JSONB, nullable=False, server_default="[]"),
        sa.Column("status", sa.Text, nullable=False, server_default="open"),   # open | submitted
        sa.Column("scores", JSONB, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_exam_sessions_user_time", "exam_sessions", ["user_id", sa.text("created_at DESC")])


def downgrade() -> None:
    op.drop_index("ix_exam_sessions_user_time", table_name="exam_sessions")
    op.drop_table("exam_sessions")

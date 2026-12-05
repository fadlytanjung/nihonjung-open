"""drill_sets

Revision ID: 0020_drill_sets
Revises: 0019_feedback
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0020_drill_sets"
down_revision = '0019_feedback'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "drill_sets",
        sa.Column("id", UID, primary_key=True), sa.Column("user_id", UID, nullable=False),
        sa.Column("grammar_point_id", UID),
        sa.Column("style", sa.String, nullable=False, server_default="ujian"), ts(),
    )


def downgrade() -> None:
    op.drop_table("drill_sets")

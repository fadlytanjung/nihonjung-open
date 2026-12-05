"""drill_items

Revision ID: 0021_drill_items
Revises: 0020_drill_sets
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0021_drill_items"
down_revision = '0020_drill_sets'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "drill_items",
        sa.Column("id", UID, primary_key=True), sa.Column("drill_set_id", UID, nullable=False),
        sa.Column("type", sa.String, nullable=False), sa.Column("prompt", sa.Text, nullable=False),
        sa.Column("choices", JSONB), sa.Column("answer", sa.Text), sa.Column("lesson", sa.Integer), ts(),
    )


def downgrade() -> None:
    op.drop_table("drill_items")

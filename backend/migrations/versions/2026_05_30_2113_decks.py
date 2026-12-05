"""decks

Revision ID: 0014_decks
Revises: 0013_exercises
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0014_decks"
down_revision = '0013_exercises'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "decks",
        sa.Column("id", UID, primary_key=True), sa.Column("user_id", UID, nullable=False),
        sa.Column("name", sa.String, nullable=False), sa.Column("kind", sa.String, nullable=False), ts(),
    )


def downgrade() -> None:
    op.drop_table("decks")

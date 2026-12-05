"""review_logs

Revision ID: 0016_review_logs
Revises: 0015_cards
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0016_review_logs"
down_revision = '0015_cards'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "review_logs",
        sa.Column("id", UID, primary_key=True), sa.Column("card_id", UID, nullable=False),
        sa.Column("user_id", UID, nullable=False), sa.Column("rating", sa.SmallInteger, nullable=False),
        sa.Column("mode", sa.String, nullable=False, server_default="recognition"),
        sa.Column("spoken_text", sa.Text), sa.Column("spoken_correct", sa.Boolean),
        sa.Column("elapsed_ms", sa.Integer),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("client_id", UID), sa.Column("state_before", JSONB), sa.Column("state_after", JSONB), ts(),
    )


def downgrade() -> None:
    op.drop_table("review_logs")

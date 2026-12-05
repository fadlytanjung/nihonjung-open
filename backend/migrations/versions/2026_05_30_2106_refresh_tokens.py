"""refresh_tokens

Revision ID: 0007_refresh_tokens
Revises: 0006_usage_daily
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0007_refresh_tokens"
down_revision = '0006_usage_daily'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "refresh_tokens",
        sa.Column("id", UID, primary_key=True),
        sa.Column("user_id", UID, nullable=False),
        sa.Column("family_id", UID, nullable=False),
        sa.Column("token_hash", sa.String, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        ts(),
    )


def downgrade() -> None:
    op.drop_table("refresh_tokens")

"""quotas

Revision ID: 0005_quotas
Revises: 0004_allowed_emails
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0005_quotas"
down_revision = '0004_allowed_emails'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "quotas",
        sa.Column("user_id", UID, primary_key=True),
        sa.Column("daily_audio_limit_seconds", sa.Integer, nullable=False, server_default="600"),
        sa.Column("daily_token_limit", sa.BigInteger, nullable=False, server_default="200000"),
        sa.Column("monthly_audio_limit_seconds", sa.Integer, nullable=False, server_default="18000"),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        ts("updated_at"),
    )


def downgrade() -> None:
    op.drop_table("quotas")

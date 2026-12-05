"""usage_daily

Revision ID: 0006_usage_daily
Revises: 0005_quotas
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0006_usage_daily"
down_revision = '0005_quotas'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "usage_daily",
        sa.Column("user_id", UID, primary_key=True),
        sa.Column("day", sa.Date, primary_key=True),
        sa.Column("audio_seconds_used", sa.Integer, nullable=False, server_default="0"),
        sa.Column("input_tokens_used", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("output_tokens_used", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("est_cost_usd", sa.Numeric(10, 4), nullable=False, server_default="0"),
        ts("updated_at"),
    )


def downgrade() -> None:
    op.drop_table("usage_daily")

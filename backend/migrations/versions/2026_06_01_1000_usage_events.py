"""usage_events — transactional per-call usage ledger

Revision ID: 0028_usage_events
Revises: 0027_kanji_recall
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0028_usage_events"
down_revision = "0027_kanji_recall"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "usage_events",
        sa.Column("id", UID, primary_key=True),
        sa.Column(
            "user_id",
            UID,
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String, nullable=False),
        sa.Column("kind", sa.String, nullable=False),
        sa.Column("operation", sa.String, nullable=False),
        sa.Column("model", sa.String),
        sa.Column("input_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("total_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("audio_chars", sa.Integer, nullable=False, server_default="0"),
        sa.Column("audio_seconds", sa.Integer, nullable=False, server_default="0"),
        sa.Column("est_cost_usd", sa.Numeric(12, 6), nullable=False, server_default="0"),
        sa.Column("cache_hit", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("request_id", sa.String),
        sa.Column("meta", JSONB),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_usage_events_user_time",
        "usage_events",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_usage_events_user_provider_time",
        "usage_events",
        ["user_id", "provider", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("usage_events")

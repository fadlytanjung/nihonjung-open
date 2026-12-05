"""sessions

Revision ID: 0017_sessions
Revises: 0016_review_logs
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0017_sessions"
down_revision = '0016_review_logs'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "sessions",
        sa.Column("id", UID, primary_key=True), sa.Column("user_id", UID, nullable=False),
        sa.Column("mode", sa.String, nullable=False, server_default="conversation"),
        sa.Column("scenario_id", sa.String), sa.Column("lesson", sa.Integer),
        sa.Column("audio_seconds", sa.Integer, nullable=False, server_default="0"),
        sa.Column("ended_reason", sa.String),
        ts("started_at"), sa.Column("ended_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("sessions")

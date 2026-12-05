"""notifications

Persisted user notifications + sync events (doc 35). User-facing types render a popup/toast;
`sync`-priority types (e.g. `user.preferences_changed`) drive cross-device state sync — the
language switch becomes server-authoritative and pushes to other connected devices.

Revision ID: 0033_notifications
Revises: 0032_prune_unused_schema
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0033_notifications"
down_revision = "0032_prune_unused_schema"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("id", UID, nullable=False),
        sa.Column("user_id", UID, nullable=False),
        sa.Column("type", sa.String, nullable=False),
        sa.Column("dedupe_key", sa.String, nullable=True),
        sa.Column("title_key", sa.String, nullable=True),
        sa.Column("body_key", sa.String, nullable=True),
        sa.Column("data", JSONB, nullable=True),
        sa.Column("priority", sa.String, nullable=False, server_default="info"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    # At-most-once per dedupe_key (NULLs are distinct → sync events may repeat).
    op.create_index("ux_notifications_dedupe", "notifications", ["dedupe_key"], unique=True)
    # Unread catch-up + history reads: newest-first per user.
    op.create_index(
        "ix_notifications_user_read_created",
        "notifications",
        ["user_id", "read_at", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_notifications_user_read_created", table_name="notifications")
    op.drop_index("ux_notifications_dedupe", table_name="notifications")
    op.drop_table("notifications")

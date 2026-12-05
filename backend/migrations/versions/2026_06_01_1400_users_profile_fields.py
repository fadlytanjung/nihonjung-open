"""users_profile_fields

Add per-user `timezone` (IANA, drives the local day-boundary for quota reset + streak) and
`photo_path` (GCS object key of the avatar we copy from Google on first login).

Revision ID: 0029_users_profile_fields
Revises: 0028_usage_events
"""
import sqlalchemy as sa
from alembic import op

revision = "0029_users_profile_fields"
down_revision = "0028_usage_events"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("timezone", sa.String, nullable=True))
    op.add_column("users", sa.Column("photo_path", sa.String, nullable=True))


def downgrade() -> None:
    op.drop_column("users", "photo_path")
    op.drop_column("users", "timezone")

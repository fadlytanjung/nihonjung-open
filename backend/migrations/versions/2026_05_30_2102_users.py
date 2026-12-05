"""users

Revision ID: 0003_users
Revises: 0002_sources
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0003_users"
down_revision = '0002_sources'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", UID, primary_key=True),
        sa.Column("email", sa.String, nullable=False, unique=True),
        sa.Column("display_name", sa.String),
        sa.Column("role", sa.String, nullable=False, server_default="tester"),
        sa.Column("ui_lang", sa.String, nullable=False, server_default="id"),
        sa.Column("google_sub", sa.String, unique=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        ts(), ts("updated_at"), sa.Column("last_login_at", sa.DateTime(timezone=True)),
    )


def downgrade() -> None:
    op.drop_table("users")

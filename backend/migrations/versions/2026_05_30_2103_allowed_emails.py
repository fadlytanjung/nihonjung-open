"""allowed_emails

Revision ID: 0004_allowed_emails
Revises: 0003_users
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0004_allowed_emails"
down_revision = '0003_users'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "allowed_emails",
        sa.Column("email", sa.String, primary_key=True),
        sa.Column("role", sa.String, nullable=False, server_default="tester"),
        ts(),
    )


def downgrade() -> None:
    op.drop_table("allowed_emails")

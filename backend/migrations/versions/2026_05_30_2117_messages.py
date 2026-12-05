"""messages

Revision ID: 0018_messages
Revises: 0017_sessions
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0018_messages"
down_revision = '0017_sessions'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "messages",
        sa.Column("id", UID, primary_key=True), sa.Column("session_id", UID, nullable=False),
        sa.Column("role", sa.String, nullable=False), sa.Column("text", sa.Text),
        sa.Column("furigana", sa.Text), sa.Column("seq", sa.Integer, nullable=False), ts(),
    )


def downgrade() -> None:
    op.drop_table("messages")

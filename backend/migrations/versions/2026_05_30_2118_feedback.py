"""feedback

Revision ID: 0019_feedback
Revises: 0018_messages
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

revision = "0019_feedback"
down_revision = '0018_messages'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "feedback",
        sa.Column("id", UID, primary_key=True), sa.Column("session_id", UID, nullable=False),
        sa.Column("errors", JSONB, nullable=False, server_default="[]"),
        sa.Column("suggestions", JSONB, nullable=False, server_default="[]"),
        sa.Column("underused_words", JSONB, nullable=False, server_default="[]"),
        sa.Column("minted_card_ids", ARRAY(UID), nullable=False, server_default="{}"), ts(),
    )


def downgrade() -> None:
    op.drop_table("feedback")

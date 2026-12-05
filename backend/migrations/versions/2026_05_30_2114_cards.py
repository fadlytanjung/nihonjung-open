"""cards

Revision ID: 0015_cards
Revises: 0014_decks
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0015_cards"
down_revision = '0014_decks'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "cards",
        sa.Column("id", UID, primary_key=True), sa.Column("user_id", UID, nullable=False),
        sa.Column("deck_id", UID), sa.Column("card_type", sa.String, nullable=False),
        sa.Column("ref_kanji", sa.String), sa.Column("ref_vocab", UID), sa.Column("ref_grammar", UID),
        sa.Column("origin", sa.String), sa.Column("fsrs_state", JSONB, nullable=False, server_default="{}"),
        sa.Column("due", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("suspended", sa.Boolean, nullable=False, server_default=sa.false()),
        ts(), ts("updated_at"),
    )
    op.create_index("ix_cards_user_due", "cards", ["user_id", "due"], postgresql_where=sa.text("NOT suspended"))


def downgrade() -> None:
    op.drop_table("cards")

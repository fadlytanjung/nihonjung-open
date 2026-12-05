"""drop decks (orphan table — never modelled; cards.deck_id already pruned)

The `decks` table (0014) is no longer used: there is no ORM model, no repo/query references it, the
`cards.deck_id` column it paired with was already removed (0032 prune), and it carries no FK. Empty
in every environment, so dropping it is a no-op data-wise. Downgrade recreates the original shape.

Revision ID: 0056_drop_decks
Revises: 0055_drop_grammar_points
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0056_drop_decks"
down_revision = "0055_drop_grammar_points"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.drop_table("decks")


def downgrade() -> None:
    op.create_table(
        "decks",
        sa.Column("id", UID, primary_key=True),
        sa.Column("user_id", UID, nullable=False),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("kind", sa.String, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

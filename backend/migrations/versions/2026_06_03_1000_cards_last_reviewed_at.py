"""cards.last_reviewed_at

Adds a denormalized `last_reviewed_at` to `cards` for coverage-first session ordering (doc 36):
unseen cards (NULL) lead, then due reviews longest-unseen first. Backfilled from `review_logs`.

Revision ID: 0034_cards_last_reviewed
Revises: 0033_notifications
"""
import sqlalchemy as sa
from alembic import op

revision = "0034_cards_last_reviewed"
down_revision = "0033_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "cards",
        sa.Column("last_reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Backfill from the review history so existing decks order correctly from day one.
    op.execute(
        """
        UPDATE cards c
           SET last_reviewed_at = r.last_at
          FROM (
              SELECT card_id, max(reviewed_at) AS last_at FROM review_logs GROUP BY card_id
          ) r
         WHERE r.card_id = c.id
        """
    )
    # Session-build read: due, unseen-first then longest-unseen.
    op.create_index(
        "ix_cards_user_last_reviewed",
        "cards",
        ["user_id", "last_reviewed_at", "due"],
    )


def downgrade() -> None:
    op.drop_index("ix_cards_user_last_reviewed", table_name="cards")
    op.drop_column("cards", "last_reviewed_at")

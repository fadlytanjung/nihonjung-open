"""cards unique (user_id, ref_kanji)

Guards against double-minting the same kanji card for a user under a concurrency race (two
simultaneous session builds, doc 36). Lazy minting uses ON CONFLICT DO NOTHING against this index.
NULL ref_kanji (non-kanji cards) are distinct in Postgres, so multiple are still allowed.

Revision ID: 0035_cards_uniq_user_kanji
Revises: 0034_cards_last_reviewed
"""
from alembic import op

revision = "0035_cards_uniq_user_kanji"
down_revision = "0034_cards_last_reviewed"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "uq_cards_user_kanji", "cards", ["user_id", "ref_kanji"], unique=True
    )


def downgrade() -> None:
    op.drop_index("uq_cards_user_kanji", table_name="cards")

"""vocab indexes

Adds the indexes doc 05 specifies for `vocab` (the create_table in 0010 predated them). A
forward migration rather than editing 0010, so an already-migrated DB keeps its data + parser
cache (no db-reset). `vocab` is still empty, so the unique index applies cleanly.

Revision ID: 0024_vocab_indexes
Revises: 0023_kana
"""
import sqlalchemy as sa
from alembic import op

revision = "0024_vocab_indexes"
down_revision = "0023_kana"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # one canonical row per surface+reading+lesson -> idempotent compound upserts (doc 05)
    op.create_index(
        "uq_vocab_surface_reading_lesson", "vocab",
        ["surface", "reading", sa.text("COALESCE(lesson, -1)")], unique=True)
    op.create_index("ix_vocab_lesson", "vocab", ["lesson"])


def downgrade() -> None:
    op.drop_index("ix_vocab_lesson", table_name="vocab")
    op.drop_index("uq_vocab_surface_reading_lesson", table_name="vocab")

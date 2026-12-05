"""drop kanji.radicals (unused, always empty)

The `radicals` array was a placeholder for KANJIDIC2 radical data (doc 21 §4) that was never wired
up — every row is empty and nothing reads the column (the stroke writer paints one pen colour and
needs no radical data). Removed; re-add via downgrade if a radical feature ever lands.

Revision ID: 0054_drop_kanji_radicals
Revises: 0053_kanji_strokes
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "0054_drop_kanji_radicals"
down_revision = "0053_kanji_strokes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("kanji", "radicals")


def downgrade() -> None:
    op.add_column(
        "kanji",
        sa.Column("radicals", ARRAY(sa.String()), nullable=False, server_default="{}"),
    )

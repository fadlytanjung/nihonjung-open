"""kanji_sources foreign keys

Migration 0009 created `kanji_sources` without the FKs that docs/05 + the ORM both declare, so
deleting a kanji left orphaned appearance links instead of cascading. Add the two missing FKs
(char -> kanji, source_id -> sources), both ON DELETE CASCADE. Orphans are cleaned before this
runs, so the constraints validate.

Revision ID: 0026_kanji_sources_fks
Revises: 0025_raw_parse_file_hash
"""
from alembic import op

revision = "0026_kanji_sources_fks"
down_revision = "0025_raw_parse_file_hash"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_foreign_key(
        "fk_kanji_sources_char", "kanji_sources", "kanji",
        ["char"], ["char"], ondelete="CASCADE")
    op.create_foreign_key(
        "fk_kanji_sources_source_id", "kanji_sources", "sources",
        ["source_id"], ["id"], ondelete="CASCADE")


def downgrade() -> None:
    op.drop_constraint("fk_kanji_sources_source_id", "kanji_sources", type_="foreignkey")
    op.drop_constraint("fk_kanji_sources_char", "kanji_sources", type_="foreignkey")

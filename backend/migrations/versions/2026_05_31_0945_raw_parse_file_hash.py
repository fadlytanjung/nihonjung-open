"""raw_parse file_hash

Content-address the parser cache. The cache used to key on `cache_key` (filename-based), so two
different files that share a name (e.g. bab10/Ame.png vs bab11/Ame.png — different kanji) would
collide: the 2nd skipped the parser and reused the 1st's parse (wrong vectors). Switch the dedup
to the artifact's sha256 (`file_hash`) + params: identical bytes -> cache hit (saves parser
cost), different bytes -> miss (correct), regardless of filename.

Revision ID: 0025_raw_parse_file_hash
Revises: 0024_vocab_indexes
"""
import sqlalchemy as sa
from alembic import op

revision = "0025_raw_parse_file_hash"
down_revision = "0024_vocab_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("raw_parses", sa.Column("file_hash", sa.String, nullable=True))
    op.drop_constraint("uq_raw_parses_cache_key", "raw_parses", type_="unique")
    # the parse is unique per content + parse params (filename is now just a display label)
    op.create_index(
        "uq_raw_parses_file_hash", "raw_parses", ["file_hash", "params_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_raw_parses_file_hash", table_name="raw_parses")
    op.create_unique_constraint("uq_raw_parses_cache_key", "raw_parses", ["cache_key"])
    op.drop_column("raw_parses", "file_hash")

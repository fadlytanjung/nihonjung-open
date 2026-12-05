"""kana

Master table for the two Japanese syllabaries (hiragana + katakana). Canonical, finite, and
unchanging — populated by `scripts/seed_kana.py` (deterministic seed), never by the parser/LLM.

Revision ID: 0023_kana
Revises: 0022_sources_lang_gcs
"""
import sqlalchemy as sa
from alembic import op

revision = "0023_kana"
down_revision = "0022_sources_lang_gcs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "kana",
        sa.Column("char", sa.String, primary_key=True),          # あ / ア / きゃ / キャ
        sa.Column("kind", sa.String, nullable=False),            # 'hiragana' | 'katakana'
        sa.Column("romaji", sa.String, nullable=False),          # Hepburn: a, ka, shi, kya …
        sa.Column("row", sa.String, nullable=False),             # gojūon row: a,k,s,t,n,h,m,y,r,w,g,z,d,b,p,n
        sa.Column("type", sa.String, nullable=False),            # gojuon | dakuten | handakuten | yoon
        sa.Column("sort_order", sa.Integer, nullable=False),
    )
    op.create_index("ix_kana_kind_sort_order", "kana", ["kind", "sort_order"])


def downgrade() -> None:
    op.drop_index("ix_kana_kind_sort_order", table_name="kana")
    op.drop_table("kana")

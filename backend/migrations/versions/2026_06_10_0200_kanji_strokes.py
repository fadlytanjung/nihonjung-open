"""kanji_strokes (owned stroke-order catalog; hanzi-writer format)

Stroke-order data per glyph in hanzi-writer's shape (filled outline `strokes` + centerline
`medians`), so the PWA stroke writer loads from our API instead of fetching the public CDN at
runtime. Rows fill lazily from the hanzi-writer CDN on first request (source='hanzi-writer') and
are pre-seeded from KanjiVG for glyphs the CDN lacks — kokuji like 働/峠/込 (source='kanjivg').

Revision ID: 0053_kanji_strokes
Revises: 0052_drop_exercise_explain_cache
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0053_kanji_strokes"
down_revision = "0052_drop_exercise_explain_cache"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "kanji_strokes",
        sa.Column("char", sa.String(), nullable=False),
        sa.Column("strokes", JSONB, nullable=False),
        sa.Column("medians", JSONB, nullable=False),
        sa.Column("rad_strokes", JSONB, nullable=True),
        sa.Column("source", sa.String(), nullable=False, server_default="hanzi-writer"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("char", name="pk_kanji_strokes"),
    )


def downgrade() -> None:
    op.drop_table("kanji_strokes")

"""kanji

Revision ID: 0008_kanji
Revises: 0007_refresh_tokens
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, UUID

revision = "0008_kanji"
down_revision = '0007_refresh_tokens'
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "kanji",
        sa.Column("char", sa.String, primary_key=True),
        sa.Column("on_yomi", ARRAY(sa.String), nullable=False, server_default="{}"),
        sa.Column("kun_yomi", ARRAY(sa.String), nullable=False, server_default="{}"),
        sa.Column("meaning_id", sa.String), sa.Column("meaning_en", sa.String),
        sa.Column("strokes", sa.Integer), sa.Column("jlpt", sa.String), sa.Column("pitch", sa.String),
        sa.Column("radicals", ARRAY(sa.String), nullable=False, server_default="{}"),
        sa.Column("mnemonic", sa.Text),
        sa.Column("mnemonic_edited", sa.Boolean, nullable=False, server_default=sa.false()),
        ts(), ts("updated_at"),
    )


def downgrade() -> None:
    op.drop_table("kanji")

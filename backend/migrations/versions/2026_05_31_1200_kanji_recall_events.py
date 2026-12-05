"""kanji_recall_events

Revision ID: 0027_kanji_recall
Revises: 0026_kanji_sources_fks
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0027_kanji_recall"
down_revision = "0026_kanji_sources_fks"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def ts(name="created_at"):
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "kanji_recall_events",
        sa.Column("id", UID, primary_key=True),
        sa.Column("user_id", UID, nullable=False),
        sa.Column("card_id", UID, nullable=False),
        sa.Column("kanji_char", sa.String, nullable=False),
        sa.Column("outcome", sa.String, nullable=False),
        sa.Column("answer_text", sa.Text),
        sa.Column("expected_json", JSONB),
        sa.Column("mode", sa.String, nullable=False, server_default="production"),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        ts(),
    )
    op.create_index(
        "ix_kanji_recall_user_char",
        "kanji_recall_events",
        ["user_id", "kanji_char", "reviewed_at"],
    )
    op.create_index(
        "ix_kanji_recall_user_time",
        "kanji_recall_events",
        ["user_id", "reviewed_at"],
    )


def downgrade() -> None:
    op.drop_table("kanji_recall_events")

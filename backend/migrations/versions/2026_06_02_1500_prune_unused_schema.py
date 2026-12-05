"""prune_unused_schema

Drops schema that is never written and not needed by any current/near-term feature (DB audit):
- the orphaned `messages` table (no model, no writer; the translator persists via the LangGraph
  checkpoint, not this table),
- always-empty columns with no code path: usage_events.request_id, review_logs.elapsed_ms,
  cards.{deck_id,ref_vocab,ref_grammar}, vocab.{pos,evidence_chunk_id},
  examples.{lesson,source_id,evidence_chunk_id,grammar_point_id,vocab_id}, kanji.{jlpt,pitch}.

Kept deliberately (load-bearing or live): review_logs.client_id (offline sync idempotency),
examples.gloss_id (ID-user explain backfill), sources.jlpt (Qdrant payload).

Revision ID: 0032_prune_unused_schema
Revises: 0031_study_sessions
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0032_prune_unused_schema"
down_revision = "0031_study_sessions"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)

# (table, column) drops — all verified empty + unreferenced.
_COLUMNS = [
    ("usage_events", "request_id", sa.String()),
    ("review_logs", "elapsed_ms", sa.Integer()),
    ("cards", "deck_id", UID),
    ("cards", "ref_vocab", UID),
    ("cards", "ref_grammar", UID),
    ("vocab", "pos", sa.String()),
    ("vocab", "evidence_chunk_id", UID),
    ("examples", "lesson", sa.Integer()),
    ("examples", "source_id", UID),
    ("examples", "evidence_chunk_id", UID),
    ("examples", "grammar_point_id", UID),
    ("examples", "vocab_id", UID),
    ("kanji", "jlpt", sa.String()),
    ("kanji", "pitch", sa.String()),
]


def upgrade() -> None:
    op.drop_table("messages")
    for table, column, _type in _COLUMNS:
        op.drop_column(table, column)


def downgrade() -> None:
    for table, column, type_ in reversed(_COLUMNS):
        op.add_column(table, sa.Column(column, type_, nullable=True))
    op.create_table(
        "messages",
        sa.Column("id", UID, primary_key=True),
        sa.Column("session_id", UID, nullable=False),
        sa.Column("role", sa.String, nullable=False),
        sa.Column("text", sa.Text),
        sa.Column("furigana", sa.Text),
        sa.Column("seq", sa.Integer, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

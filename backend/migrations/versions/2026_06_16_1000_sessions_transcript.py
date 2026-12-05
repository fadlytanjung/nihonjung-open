"""sessions.transcript

Persist the AI Tutor conversation transcript on the `sessions` row so a finished session can be
reviewed later — "capture the history" (doc 48 §8). JSONB list of TurnMsg
({turn_id, role, text, ts}). Session length is derivable from started_at/ended_at.

Revision ID: 0057_sessions_transcript
Revises: 0056_drop_decks
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0057_sessions_transcript"
down_revision = "0056_drop_decks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("transcript", JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("sessions", "transcript")

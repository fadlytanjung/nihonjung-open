"""sessions.recap

Persist the AI Tutor end-of-session evaluation on the `sessions` row: wins, correction themes, and
a focused tip. Lets the recap be reviewed later AND lets the NEXT session target the learner's
recent weak themes (cross-session improvement, doc 47 §4).

Revision ID: 0058_sessions_recap
Revises: 0057_sessions_transcript
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0058_sessions_recap"
down_revision = "0057_sessions_transcript"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("recap", JSONB, nullable=True))


def downgrade() -> None:
    op.drop_column("sessions", "recap")

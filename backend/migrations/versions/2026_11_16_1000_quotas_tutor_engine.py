"""quotas.tutor_engine + quotas.tutor_session_secs

Per-user activation of the live tutor engine (spec 004c, ADR-020) and an optional per-user
session length. Both are safe for code that does not know them: `tutor_engine` defaults to the
existing engine and `tutor_session_secs` is nullable (NULL = the global default).

Revision ID: 0061_quotas_tutor_engine
Revises: 0060_chunks
"""
import sqlalchemy as sa
from alembic import op

revision = "0061_quotas_tutor_engine"
down_revision = "0060_chunks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "quotas",
        sa.Column("tutor_engine", sa.String(), nullable=False, server_default="classic"),
    )
    op.add_column("quotas", sa.Column("tutor_session_secs", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("quotas", "tutor_session_secs")
    op.drop_column("quotas", "tutor_engine")

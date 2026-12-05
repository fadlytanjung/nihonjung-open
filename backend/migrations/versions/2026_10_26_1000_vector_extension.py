"""vector extension (pgvector)

Vectors move from Qdrant Cloud into Postgres (ADR-018, doc 09). Alembic has no builder for
extensions, so this is the one sanctioned `op.execute` (ADR-018). Supabase ships pgvector on every
plan; local Homebrew Postgres needs `brew install pgvector`.

Revision ID: 0059_vector_extension
Revises: 0058_sessions_recap
"""
from alembic import op

revision = "0059_vector_extension"
down_revision = "0058_sessions_recap"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade() -> None:
    op.execute("DROP EXTENSION IF EXISTS vector")

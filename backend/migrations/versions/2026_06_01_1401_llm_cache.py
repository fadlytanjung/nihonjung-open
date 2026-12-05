"""llm_cache

Per-user, TTL'd cache of LLM results (first use: kanji explain, doc 31). A hit replays the
stored payload and skips both the LLM invoke and the token quota. Keyed (user_id, cache_key);
`expires_at` makes entries replaceable so a refreshed prompt/version naturally supersedes.

Revision ID: 0030_llm_cache
Revises: 0029_users_profile_fields
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0030_llm_cache"
down_revision = "0029_users_profile_fields"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "llm_cache",
        sa.Column("user_id", UID, nullable=False),
        sa.Column("cache_key", sa.Text, nullable=False),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("user_id", "cache_key"),
    )
    op.create_index("ix_llm_cache_expires_at", "llm_cache", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_llm_cache_expires_at", table_name="llm_cache")
    op.drop_table("llm_cache")

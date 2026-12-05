"""sources.kind + parent_source_id

Upload-once + slice-into-chapters (doc 18 §7) WITHOUT a separate staging table: a file is
uploaded once as a `kind='original'` source (stored in GCS, never ingested) and each declared
slice becomes a child `kind='material'` source (`parent_source_id`) that reuses the original's
GCS artifact.

Revision ID: 0044_source_parent_kind
Revises: 0043_drop_staged_uploads
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0044_source_parent_kind"
down_revision = "0043_drop_staged_uploads"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.add_column(
        "sources",
        sa.Column("kind", sa.String(), nullable=False, server_default="material"),
    )
    op.add_column("sources", sa.Column("parent_source_id", UID, nullable=True))
    op.create_foreign_key(
        "fk_sources_parent", "sources", "sources",
        ["parent_source_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index("ix_sources_parent", "sources", ["parent_source_id"])
    # one staged original per (owner, bytes); slices/material sources are unconstrained
    op.create_index(
        "uq_sources_owner_original", "sources", ["owner_id", "file_hash"],
        unique=True, postgresql_where=sa.text("kind = 'original'"),
    )


def downgrade() -> None:
    op.drop_index("uq_sources_owner_original", table_name="sources")
    op.drop_index("ix_sources_parent", table_name="sources")
    op.drop_constraint("fk_sources_parent", "sources", type_="foreignkey")
    op.drop_column("sources", "parent_source_id")
    op.drop_column("sources", "kind")

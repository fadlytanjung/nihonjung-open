"""sources: add gcs_path, source_lang, translate_to

Revision ID: 0022_sources_lang_gcs
Revises: 0021_drill_items
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision = "0022_sources_lang_gcs"
down_revision = "0021_drill_items"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sources", sa.Column("gcs_path", sa.String))
    op.add_column("sources", sa.Column("source_lang", sa.String, nullable=False, server_default="id"))
    op.add_column("sources", sa.Column("translate_to", ARRAY(sa.String), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("sources", "translate_to")
    op.drop_column("sources", "source_lang")
    op.drop_column("sources", "gcs_path")

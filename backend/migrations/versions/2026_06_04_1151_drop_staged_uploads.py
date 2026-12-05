"""drop staged_uploads

The once-uploaded file is now a `kind='original'` row in `sources` (stored in GCS, not raw bytes
in Postgres — see CLAUDE.md "Store the artifact in GCS"), so the dedicated `staged_uploads` table
(created in 0042) is removed. Forward-only evolution; downgrade recreates the table.

Revision ID: 0043_drop_staged_uploads
Revises: 0042_staged_uploads
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0043_drop_staged_uploads"
down_revision = "0042_staged_uploads"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.drop_index("uq_staged_owner_hash", table_name="staged_uploads")
    op.drop_table("staged_uploads")


def downgrade() -> None:
    op.create_table(
        "staged_uploads",
        sa.Column("id", UID, nullable=False),
        sa.Column("owner_id", UID, nullable=False),
        sa.Column("file_name", sa.Text, nullable=False),
        sa.Column("file_hash", sa.Text, nullable=False),
        sa.Column("mime_type", sa.Text, nullable=False),
        sa.Column("page_count", sa.Integer, nullable=True),
        sa.Column("raw", sa.LargeBinary, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="staged"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_staged_owner_hash", "staged_uploads", ["owner_id", "file_hash"], unique=True
    )

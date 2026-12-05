"""staged_uploads

NOTE: superseded by the parent-source design (doc 18 §7) — the once-uploaded file is now a
`kind='original'` row in `sources` (stored in GCS), not a dedicated table with raw bytes. This
revision is kept (append-only history) so DBs already stamped here can upgrade forward; the table
it creates is dropped again by `0043_drop_staged_uploads`.

Revision ID: 0042_staged_uploads
Revises: 0041_role_learner
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0042_staged_uploads"
down_revision = "0041_role_learner"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "staged_uploads",
        sa.Column("id", UID, nullable=False),
        sa.Column("owner_id", UID, nullable=False),
        sa.Column("file_name", sa.Text, nullable=False),
        sa.Column("file_hash", sa.Text, nullable=False),
        sa.Column("mime_type", sa.Text, nullable=False),
        sa.Column("page_count", sa.Integer, nullable=True),
        sa.Column("raw", sa.LargeBinary, nullable=False),     # the once-stored file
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


def downgrade() -> None:
    op.drop_index("uq_staged_owner_hash", table_name="staged_uploads")
    op.drop_table("staged_uploads")

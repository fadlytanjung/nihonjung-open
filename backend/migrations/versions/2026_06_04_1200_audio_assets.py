"""audio_assets (shared TTS clip library)

Pre-generated TTS clips deduped by content hash (doc 38 §4.3). Synthesis is deferred in v1; the
delivery layer streams existing rows via `gcs_path`. `type`-less plain columns, app-validated.

Revision ID: 0045_audio_assets
Revises: 0044_source_parent_kind
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0045_audio_assets"
down_revision = "0044_source_parent_kind"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "audio_assets",
        sa.Column("id", UID, nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("text_hash", sa.Text, nullable=False),
        sa.Column("lang", sa.Text, nullable=False, server_default="ja"),
        sa.Column("voice_id", sa.Text, nullable=False),
        sa.Column("model_id", sa.Text, nullable=False),
        sa.Column("speed", sa.Numeric(3, 2), nullable=False, server_default="1.0"),
        sa.Column("gcs_path", sa.Text, nullable=False),
        sa.Column("duration_ms", sa.Integer, nullable=True),
        sa.Column("words", JSONB, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("text_hash", name="uq_audio_assets_text_hash"),
    )


def downgrade() -> None:
    op.drop_table("audio_assets")

"""study_sessions

A frozen, server-owned daily set of cards (doc 32). Pins the personalized `card_ids` + order for
the learner's local day so reloads resume the same set; a new row is minted only on completion or
day rollover. Active session = the newest row with `completed_at IS NULL`.

Revision ID: 0031_study_sessions
Revises: 0030_llm_cache
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0031_study_sessions"
down_revision = "0030_llm_cache"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "study_sessions",
        sa.Column("id", UID, nullable=False),
        sa.Column("user_id", UID, nullable=False),
        sa.Column("kind", sa.String, nullable=False, server_default="kanji"),
        sa.Column("card_ids", JSONB, nullable=False),
        sa.Column("local_day", sa.Date, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_study_sessions_user_id_kind_completed_at",
        "study_sessions",
        ["user_id", "kind", "completed_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_study_sessions_user_id_kind_completed_at", table_name="study_sessions"
    )
    op.drop_table("study_sessions")

"""exercise_revisions

Versioned history + the approve/reject workflow for LLM-proposed item fixes (doc 41 §3/§4). An
`ai_improve` proposal lands as status='proposed' (the patch in `snapshot`); approving it snapshots
the prior state (status='history'), applies the patch, bumps the exercise version, and sets
`edited=true`. Rejecting closes it without touching content.

Revision ID: 0040_exercise_revisions
Revises: 0039_exercises
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0040_exercise_revisions"
down_revision = "0039_exercises"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "exercise_revisions",
        sa.Column("id", UID, nullable=False),
        sa.Column("exercise_id", UID, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="proposed"),
        sa.Column("change_kind", sa.Text, nullable=False),
        sa.Column("snapshot", JSONB, nullable=False, server_default="{}"),
        sa.Column("instruction", sa.Text, nullable=True),
        sa.Column("note", sa.Text, nullable=True),
        sa.Column("proposed_by", UID, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["exercise_id"], ["exercises.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["proposed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_exercise_revisions_exercise", "exercise_revisions", ["exercise_id", "created_at"]
    )
    op.create_index("ix_exercise_revisions_status", "exercise_revisions", ["status"])


def downgrade() -> None:
    op.drop_index("ix_exercise_revisions_status", table_name="exercise_revisions")
    op.drop_index("ix_exercise_revisions_exercise", table_name="exercise_revisions")
    op.drop_table("exercise_revisions")

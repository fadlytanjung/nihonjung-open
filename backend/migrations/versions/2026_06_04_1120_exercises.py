"""exercises (the shared exercise bank)

Replaces the legacy on-demand drill model. Typed, shared, bilingual exercises with a private
`grading` spec, romaji-mandatory explanations, provenance, and a content fingerprint for
dedup (doc 38 §4.2, doc 39). `type`/`skill`/`status` are plain text (app-validated, like the
existing role/ui_lang columns) — no PG enum.

NOTE: the legacy `exercises` table (exam-seed extracts) + `drill_sets`/`drill_items` are dropped
here since this redefines `exercises` with a different shape (doc 38 §7).

Revision ID: 0039_exercises
Revises: 0038_generation_runs
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID

revision = "0039_exercises"
down_revision = "0038_generation_runs"
branch_labels = None
depends_on = None

UID = UUID(as_uuid=True)


def upgrade() -> None:
    # Drop the superseded legacy drill model (if present) before redefining `exercises`.
    op.execute("DROP TABLE IF EXISTS drill_items CASCADE")
    op.execute("DROP TABLE IF EXISTS drill_sets CASCADE")
    op.execute("DROP TABLE IF EXISTS exercises CASCADE")

    op.create_table(
        "exercises",
        sa.Column("id", UID, nullable=False),
        sa.Column("chapter_id", UID, nullable=False),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("skill", sa.Text, nullable=False, server_default="vocab"),
        sa.Column("difficulty", sa.SmallInteger, nullable=False, server_default="2"),
        sa.Column("position", sa.Integer, nullable=False, server_default="0"),
        sa.Column("content", JSONB, nullable=False),
        sa.Column("grading", JSONB, nullable=False),
        sa.Column("fingerprint", sa.Text, nullable=False),  # dedup key (doc 39)
        sa.Column("explanation_id", sa.Text, nullable=True),
        sa.Column("explanation_en", sa.Text, nullable=True),
        sa.Column("explanation_romaji", sa.Text, nullable=True),
        sa.Column("source_id", UID, nullable=True),
        sa.Column(
            "evidence_chunk_ids", ARRAY(sa.Text), nullable=False, server_default="{}"
        ),
        sa.Column("page", sa.Integer, nullable=True),
        sa.Column("generation_run_id", UID, nullable=True),
        sa.Column("model", sa.Text, nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default="active"),
        sa.Column("edited", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("difficulty BETWEEN 1 AND 5", name="ck_exercises_difficulty"),
        sa.ForeignKeyConstraint(["chapter_id"], ["chapters.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_id"], ["sources.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["generation_run_id"], ["generation_runs.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_exercises_chapter_active",
        "exercises",
        ["chapter_id", "position"],
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index("ix_exercises_type", "exercises", ["type"])
    op.create_index("ix_exercises_status", "exercises", ["status"])
    # Fast exact-duplicate lookup within a chapter (doc 39 dedup).
    op.create_index("ix_exercises_chapter_fp", "exercises", ["chapter_id", "fingerprint"])


def downgrade() -> None:
    op.drop_index("ix_exercises_chapter_fp", table_name="exercises")
    op.drop_index("ix_exercises_status", table_name="exercises")
    op.drop_index("ix_exercises_type", table_name="exercises")
    op.drop_index("ix_exercises_chapter_active", table_name="exercises")
    op.drop_table("exercises")

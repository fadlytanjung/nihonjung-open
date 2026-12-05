"""role tester → learner (data migration)

`role` is plain text (not a PG enum), so the rename is a data UPDATE — no ALTER TYPE (doc 12 §4b.4).
Backfills existing `users` and `allowed_emails` rows.

Revision ID: 0041_role_learner
Revises: 0040_exercise_revisions
"""
from alembic import op

revision = "0041_role_learner"
down_revision = "0040_exercise_revisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE users SET role = 'learner' WHERE role = 'tester'")
    op.execute("UPDATE allowed_emails SET role = 'learner' WHERE role = 'tester'")


def downgrade() -> None:
    op.execute("UPDATE users SET role = 'tester' WHERE role = 'learner'")
    op.execute("UPDATE allowed_emails SET role = 'tester' WHERE role = 'learner'")

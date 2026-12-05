"""users.preferences

Cross-device learner prefs (e.g. kanji smart order). Separate from `onboarding` intro banners.

Revision ID: 0051_users_preferences
Revises: 0050_study_session_lesson_cols
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0051_users_preferences"
down_revision = "0050_study_session_lesson_cols"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("preferences", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )


def downgrade() -> None:
    op.drop_column("users", "preferences")

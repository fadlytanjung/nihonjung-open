"""users.onboarding

Adds a per-user `onboarding` JSONB map so first-run UI (the per-page intro banners, and a future
"next next next" onboarding tour) is remembered **server-side** instead of per-device localStorage.
Shape is an open map of `{step_key: <seen/state>}` — e.g. `{"profile": true, "kanji": true}` for
the intro banners; truthy = the user has dismissed/completed that step, so it no longer shows.
Empty `{}` (the default) = brand-new user → show everything.

Revision ID: 0036_users_onboarding
Revises: 0035_cards_uniq_user_kanji
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0036_users_onboarding"
down_revision = "0035_cards_uniq_user_kanji"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "onboarding",
            JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "onboarding")

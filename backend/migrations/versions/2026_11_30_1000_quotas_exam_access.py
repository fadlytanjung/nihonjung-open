"""quotas.exam_access

Per-user switch for exam practice (spec 005). Safe for code that does not know it: it defaults
to false, and the model column is deferred.

Revision ID: 0062_quotas_exam_access
Revises: 0061_quotas_tutor_engine
"""
import sqlalchemy as sa
from alembic import op

revision = "0062_quotas_exam_access"
down_revision = "0061_quotas_tutor_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "quotas",
        sa.Column("exam_access", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("quotas", "exam_access")

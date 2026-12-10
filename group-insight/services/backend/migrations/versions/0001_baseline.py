"""Baseline schema. Startup also calls create_schema, so this revision is idempotent."""

from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    from app.core.db import create_schema

    create_schema(op.get_bind())


def downgrade() -> None:
    pass

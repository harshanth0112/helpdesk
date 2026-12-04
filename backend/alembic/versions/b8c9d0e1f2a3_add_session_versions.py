"""Invalidate all generations of credentials issued before a password update."""

import sqlalchemy as sa
from alembic import op

revision = "b8c9d0e1f2a3"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("users", "refresh_tokens"):
        op.add_column(table, sa.Column("session_version", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    for table in ("refresh_tokens", "users"):
        op.drop_column(table, "session_version")

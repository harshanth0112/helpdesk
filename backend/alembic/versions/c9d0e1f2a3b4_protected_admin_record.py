"""Bind administrator protection to the provisioned account."""

import sqlalchemy as sa
from alembic import op

revision = "c9d0e1f2a3b4"
down_revision = "b8c9d0e1f2a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("is_protected_admin", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("""UPDATE users SET is_protected_admin = TRUE
                  WHERE lower(trim(email)) = 'h641191@gmail.com' AND role = 'admin'
                    AND approval_status = 'approved' AND is_active AND deleted_at IS NULL""")


def downgrade() -> None:
    op.drop_column("users", "is_protected_admin")

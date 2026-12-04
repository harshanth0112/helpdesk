"""add composite index for chat_conversations listing

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-02 18:25:00.000000
"""
from typing import Sequence, Union

from alembic import op

revision: str = "a7b8c9d0e1f2"
down_revision: Union[str, Sequence[str], None] = "f6a7b8c9d0e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "idx_chat_conv_user_expires_activity",
        "chat_conversations",
        ["user_id", "expires_at", "last_activity_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("idx_chat_conv_user_expires_activity", table_name="chat_conversations")

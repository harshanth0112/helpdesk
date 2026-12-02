# Imports the ORM models so relationships can resolve and SQLAlchemy metadata includes their tables
# when Alembic or tests build a schema.

from app.models.attachment import Attachment
from app.models.audit_log import AuditLog
from app.models.category import Category
from app.models.chat import ChatConversation, ChatMessage
from app.models.comment import Comment
from app.models.knowledge_chunk import KnowledgeChunk
from app.models.notification import Notification
from app.models.password_reset_token import PasswordResetToken
from app.models.refresh_token import RefreshToken
from app.models.ticket import Ticket
from app.models.user import User

__all__ = [
    "Attachment",
    "AuditLog",
    "Category",
    "ChatConversation",
    "ChatMessage",
    "Comment",
    "KnowledgeChunk",
    "Notification",
    "PasswordResetToken",
    "RefreshToken",
    "Ticket",
    "User",
]

# Shared persistence layer for chatbot routes and ChatbotService. It scopes conversation reads to the
# current user and manages retention and message writes.

import logging
from datetime import UTC, datetime, timedelta

from app.config import settings
from app.models.chat import ChatConversation, ChatMessage
from app.models.user import User
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


# Manages user-scoped ChatConversation and ChatMessage persistence and 7-day retention expiry.
class ConversationService:
    # Store the SQLAlchemy session and authenticated User for ownership-scoped queries.
    def __init__(self, db: Session, user: User):
        self.db = db
        self.user = user

    # Return all unexpired conversations owned by the current user, most recent first.
    def list_conversations(self) -> list[ChatConversation]:
        """
        Returns all active (non-expired) conversations belonging strictly to the user.
        """
        now = datetime.now(UTC)
        stmt = (
            select(ChatConversation)
            .where(
                and_(
                    ChatConversation.user_id == self.user.id,
                    ChatConversation.expires_at > now
                )
            )
            .order_by(ChatConversation.last_activity_at.desc())
        )
        return list(self.db.execute(stmt).scalars().all())

    # Fetch a single conversation only if owned by the current user and not yet expired.
    def get_conversation(self, conversation_id: int) -> ChatConversation | None:
        """
        Retrieves a single conversation with broken object-level authorization (BOLA) checks
        and expiration enforcement.
        """
        now = datetime.now(UTC)
        stmt = (
            select(ChatConversation)
            .where(
                and_(
                    ChatConversation.id == conversation_id,
                    ChatConversation.user_id == self.user.id,
                    ChatConversation.expires_at > now
                )
            )
        )
        return self.db.execute(stmt).scalars().first()

    # Create a new ChatConversation with expires_at set to CHATBOT_RETENTION_DAYS in the future.
    def create_conversation(self, initial_title: str = "New Conversation") -> ChatConversation:
        # Step 1: Compute the 7-day retention expiration timestamp
        now = datetime.now(UTC)
        retention_days = settings.CHATBOT_RETENTION_DAYS or 7
        expires_at = now + timedelta(days=retention_days)

        # Step 2: Save the new conversation owned strictly by self.user
        conv = ChatConversation(
            user_id=self.user.id,
            title=initial_title[:250],
            last_activity_at=now,
            expires_at=expires_at
        )
        self.db.add(conv)
        self.db.commit()
        self.db.refresh(conv)
        return conv

    # Delete an owned conversation (cascades to its ChatMessage rows).
    def delete_conversation(self, conversation_id: int) -> bool:
        """
        Manually deletes a conversation and its messages with ownership check.
        """
        conv = self.get_conversation(conversation_id)
        if not conv:
            return False

        self.db.delete(conv)
        self.db.commit()
        return True

    # Extend last_activity_at and expires_at whenever a user sends a new message.
    def touch_activity(self, conv: ChatConversation):
        """
        Resets the 7-day retention expiry ONLY upon an accepted user message.
        """
        now = datetime.now(UTC)
        retention_days = settings.CHATBOT_RETENTION_DAYS or 7
        conv.last_activity_at = now
        conv.expires_at = now + timedelta(days=retention_days)
        self.db.commit()

    # Append a user or assistant ChatMessage row to the conversation.
    def add_message(self, conversation_id: int, role: str, content: str, tool_calls: str | None = None) -> ChatMessage:
        msg = ChatMessage(
            conversation_id=conversation_id,
            role=role,
            content=content,
            tool_calls=tool_calls
        )
        self.db.add(msg)
        self.db.commit()
        self.db.refresh(msg)
        return msg

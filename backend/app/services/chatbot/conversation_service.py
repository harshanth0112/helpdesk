import logging
from datetime import datetime, timezone, timedelta
from typing import List, Optional
from sqlalchemy.orm import Session
from sqlalchemy import select, and_

from app.models.chat import ChatConversation, ChatMessage
from app.models.user import User
from app.config import settings

logger = logging.getLogger(__name__)


class ConversationService:
    def __init__(self, db: Session, user: User):
        self.db = db
        self.user = user

    def list_conversations(self) -> List[ChatConversation]:
        """
        Returns all active (non-expired) conversations belonging strictly to the user.
        """
        now = datetime.now(timezone.utc)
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

    def get_conversation(self, conversation_id: int) -> Optional[ChatConversation]:
        """
        Retrieves a single conversation with broken object-level authorization (BOLA) checks
        and expiration enforcement.
        """
        now = datetime.now(timezone.utc)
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

    def create_conversation(self, initial_title: str = "New Conversation") -> ChatConversation:
        now = datetime.now(timezone.utc)
        retention_days = settings.CHATBOT_RETENTION_DAYS or 7
        expires_at = now + timedelta(days=retention_days)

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

    def touch_activity(self, conv: ChatConversation):
        """
        Resets the 7-day retention expiry ONLY upon an accepted user message.
        """
        now = datetime.now(timezone.utc)
        retention_days = settings.CHATBOT_RETENTION_DAYS or 7
        conv.last_activity_at = now
        conv.expires_at = now + timedelta(days=retention_days)
        self.db.commit()

    def add_message(self, conversation_id: int, role: str, content: str, tool_calls: Optional[str] = None) -> ChatMessage:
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

# Shared persistence layer for chatbot routes and ChatbotService. It scopes conversation reads to the
# current user and manages retention, pagination, and batched message writes.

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

    # Return unexpired conversations owned by the current user, most recent first, bounded by limit/offset.
    def list_conversations(self, limit: int = 50, offset: int = 0) -> list[ChatConversation]:
        """
        Returns active (non-expired) conversations belonging strictly to the user.
        """
        safe_limit = max(1, min(int(limit), 100))
        safe_offset = max(0, int(offset))
        now = datetime.now(UTC)
        stmt = (
            select(ChatConversation)
            .where(
                and_(
                    ChatConversation.user_id == self.user.id,
                    ChatConversation.expires_at > now,
                )
            )
            .order_by(ChatConversation.last_activity_at.desc())
            .limit(safe_limit)
            .offset(safe_offset)
        )
        return list(self.db.execute(stmt).scalars().all())

    # Fetch a single conversation only if owned by the current user and not yet expired.
    def get_conversation(self, conversation_id: int) -> ChatConversation | None:
        """
        Retrieves a single conversation with broken object-level authorization (BOLA) checks
        and expiration enforcement.
        """
        now = datetime.now(UTC)
        stmt = select(ChatConversation).where(
            and_(
                ChatConversation.id == conversation_id,
                ChatConversation.user_id == self.user.id,
                ChatConversation.expires_at > now,
            )
        )
        return self.db.execute(stmt).scalars().first()

    # Fetch conversation metadata + a paginated tail of messages in two explicit queries (no lazy load).
    def get_conversation_with_messages(
        self, conversation_id: int, limit: int = 50, offset: int = 0
    ) -> tuple[ChatConversation, list[ChatMessage], bool] | None:
        conv = self.get_conversation(conversation_id)
        if not conv:
            return None

        safe_limit = max(1, min(int(limit), 200))
        safe_offset = max(0, int(offset))
        msg_stmt = (
            select(ChatMessage)
            .where(ChatMessage.conversation_id == conv.id)
            .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
            .limit(safe_limit + 1)
            .offset(safe_offset)
        )
        rows = list(self.db.execute(msg_stmt).scalars().all())
        has_more = len(rows) > safe_limit
        page_rows = rows[:safe_limit]
        page_rows.reverse()  # Chronological order (oldest -> newest)
        return conv, page_rows, has_more

    # Fetch only the most recent N messages for LLM context without loading full conversation history.
    def get_recent_messages(self, conversation_id: int, limit: int = 10) -> list[ChatMessage]:
        safe_limit = max(1, min(int(limit), 50))
        stmt = (
            select(ChatMessage)
            .where(ChatMessage.conversation_id == conversation_id)
            .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
            .limit(safe_limit)
        )
        rows = list(self.db.execute(stmt).scalars().all())
        rows.reverse()
        return rows

    # Create a new ChatConversation with expires_at set to CHATBOT_RETENTION_DAYS in the future.
    def create_conversation(self, initial_title: str = "New Conversation") -> ChatConversation:
        now = datetime.now(UTC)
        retention_days = settings.CHATBOT_RETENTION_DAYS or 7
        expires_at = now + timedelta(days=retention_days)

        conv = ChatConversation(
            user_id=self.user.id,
            title=initial_title[:250],
            last_activity_at=now,
            expires_at=expires_at,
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
    def touch_activity(self, conv: ChatConversation, *, commit: bool = True):
        """
        Resets the 7-day retention expiry ONLY upon an accepted user message.
        """
        now = datetime.now(UTC)
        retention_days = settings.CHATBOT_RETENTION_DAYS or 7
        conv.last_activity_at = now
        conv.expires_at = now + timedelta(days=retention_days)
        if commit:
            self.db.commit()

    # Batch activity touch, optional auto-titling, and user message insert into one DB commit.
    def record_user_turn(
        self, conv: ChatConversation, safe_content: str, raw_title_source: str
    ) -> ChatMessage:
        self.touch_activity(conv, commit=False)
        if conv.title == "New Conversation" and raw_title_source.strip():
            stripped = raw_title_source.strip()
            clean_title = stripped[:40]
            if len(stripped) > 40:
                clean_title += "..."
            conv.title = clean_title

        msg = ChatMessage(
            conversation_id=conv.id,
            role="user",
            content=safe_content,
            tool_calls=None,
        )
        self.db.add(msg)
        self.db.commit()
        return msg

    # Append a user or assistant ChatMessage row to the conversation.
    def add_message(
        self,
        conversation_id: int,
        role: str,
        content: str,
        tool_calls: str | None = None,
        *,
        refresh: bool = True,
    ) -> ChatMessage:
        msg = ChatMessage(
            conversation_id=conversation_id,
            role=role,
            content=content,
            tool_calls=tool_calls,
        )
        self.db.add(msg)
        self.db.commit()
        if refresh:
            self.db.refresh(msg)
        return msg

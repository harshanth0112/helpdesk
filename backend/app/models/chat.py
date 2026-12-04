# Maps owned chat conversations and their messages. conversation_service.py manages expiry and
# persistence, and the chatbot routes serialize the resulting rows.

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


# ORM model for 'chat_conversations' tracking user-owned chatbot sessions and 7-day expiry.
class ChatConversation(Base, TimestampMixin):
    # Stores one user's chat session with a 7-day inactivity expiry
    __tablename__ = "chat_conversations"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="New Conversation")
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True
    )

    # Relationships
    user = relationship("User", backref="chat_conversations")
    messages: Mapped[list["ChatMessage"]] = relationship(
        "ChatMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ChatMessage.created_at"
    )

    __table_args__ = (
        Index("idx_chat_conv_user_activity", "user_id", "last_activity_at"),
        Index("idx_chat_conv_user_expires_activity", "user_id", "expires_at", "last_activity_at"),
        Index("idx_chat_conv_expires", "expires_at"),
    )


# ORM model for 'chat_messages' storing individual user/assistant turns and serialized tool calls.
class ChatMessage(Base, TimestampMixin):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("chat_conversations.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
        index=True
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # 'user', 'assistant', 'system'
    content: Mapped[str] = mapped_column(Text, nullable=False)
    tool_calls: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON-encoded metadata if any

    conversation: Mapped["ChatConversation"] = relationship(
        "ChatConversation",
        back_populates="messages"
    )

    __table_args__ = (
        Index("idx_chat_msg_conv_created", "conversation_id", "created_at"),
    )

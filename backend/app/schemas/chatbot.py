# HTTP contracts for conversation history, live assistant replies and explicit ticket confirmation. The
# live reply adds retrieval and draft metadata to message fields.

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


# Serializes a persisted ChatMessage row for conversation history responses.
class ChatMessageResponse(BaseModel):
    id: int
    role: str
    content: str
    tool_calls: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Serializes a ChatConversation summary for the sidebar conversation list.
class ChatConversationResponse(BaseModel):
    id: int
    title: str
    last_activity_at: datetime
    expires_at: datetime
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Extends ChatConversationResponse with ordered ChatMessage history for GET /conversations/{id}.
class ChatConversationDetailResponse(ChatConversationResponse):
    messages: list[ChatMessageResponse] = Field(default_factory=list)
    has_more: bool = False


# Input contract for POST /api/v1/chatbot/conversations/{id}/messages.
class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000, description="User prompt or troubleshooting response")


# Output contract returning assistant text, optional ticket_draft, and RAG source citations.
class SendMessageResponse(BaseModel):
    id: int
    role: str = "assistant"
    content: str
    created_at: str | None = None
    ticket_draft: dict[str, Any] | None = None
    sources: list[dict[str, Any]] | None = None


# Input contract for POST /api/v1/chatbot/tickets/confirm when user confirms a draft.
class ConfirmTicketRequest(BaseModel):
    title: str = Field(..., min_length=5, max_length=255)
    description: str = Field(..., min_length=10, max_length=5000)
    category_id: int
    priority: str = Field("medium", pattern="^(low|medium|high|critical)$")
    troubleshooting_attempted: str | None = None


# Output contract returning the newly created ticket ID and ticket number.
class ConfirmTicketResponse(BaseModel):
    success: bool
    ticket_id: int
    ticket_number: str
    message: str

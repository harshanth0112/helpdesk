from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ChatMessageResponse(BaseModel):
    id: int
    role: str
    content: str
    tool_calls: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ChatConversationResponse(BaseModel):
    id: int
    title: str
    last_activity_at: datetime
    expires_at: datetime
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ChatConversationDetailResponse(ChatConversationResponse):
    messages: list[ChatMessageResponse] = Field(default_factory=list)


class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000, description="User prompt or troubleshooting response")


class SendMessageResponse(BaseModel):
    id: int
    role: str = "assistant"
    content: str
    created_at: str | None = None
    ticket_draft: dict[str, Any] | None = None
    sources: list[dict[str, Any]] | None = None


class ConfirmTicketRequest(BaseModel):
    title: str = Field(..., min_length=5, max_length=255)
    description: str = Field(..., min_length=10, max_length=5000)
    category_id: int
    priority: str = Field("medium", pattern="^(low|medium|high|critical)$")
    troubleshooting_attempted: str | None = None


class ConfirmTicketResponse(BaseModel):
    success: bool
    ticket_id: int
    ticket_number: str
    message: str

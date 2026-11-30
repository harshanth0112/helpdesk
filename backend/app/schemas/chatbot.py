from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field


class ChatMessageResponse(BaseModel):
    id: int
    role: str
    content: str
    tool_calls: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class ChatConversationResponse(BaseModel):
    id: int
    title: str
    last_activity_at: datetime
    expires_at: datetime
    created_at: datetime

    class Config:
        from_attributes = True


class ChatConversationDetailResponse(ChatConversationResponse):
    messages: List[ChatMessageResponse] = []


class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=2000, description="User prompt or troubleshooting response")


class SendMessageResponse(BaseModel):
    id: int
    role: str = "assistant"
    content: str
    created_at: Optional[str] = None
    ticket_draft: Optional[Dict[str, Any]] = None
    sources: Optional[List[Dict[str, Any]]] = None


class ConfirmTicketRequest(BaseModel):
    title: str = Field(..., min_length=5, max_length=255)
    description: str = Field(..., min_length=10, max_length=5000)
    category_id: int
    priority: str = Field("medium", pattern="^(low|medium|high|critical)$")
    troubleshooting_attempted: Optional[str] = None


class ConfirmTicketResponse(BaseModel):
    success: bool
    ticket_id: int
    ticket_number: str
    message: str

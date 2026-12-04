# Authenticated endpoints used by frontend/src/services/chatbotService.js. Conversation operations
# delegate to ConversationService, message generation to ChatbotService, and ticket confirmation to the
# shared ticket service.

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.exceptions import ResourceNotFoundError
from app.db.session import get_db
from app.models.category import Category
from app.models.user import User
from app.schemas.chatbot import (
    ChatConversationDetailResponse,
    ChatConversationResponse,
    ConfirmTicketRequest,
    ConfirmTicketResponse,
    SendMessageRequest,
    SendMessageResponse,
)
from app.schemas.ticket import TicketCreate
from app.services import ticket_service
from app.services.chatbot.chatbot_service import ChatbotService
from app.services.chatbot.conversation_service import ConversationService
from app.services.chatbot.gemini_key_manager import GeminiRateLimitError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/chatbot", tags=["Chatbot"])


# Return active, unexpired conversations owned by the authenticated user via ConversationService.
@router.get("/conversations", response_model=list[ChatConversationResponse])
def list_conversations(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    List active (unexpired) conversations for the authenticated user.
    Enforces cross-user isolation, pagination, and filters out expired items.
    """
    service = ConversationService(db, current_user)
    return service.list_conversations(limit=limit, offset=offset)


# Create a new chat conversation with a 7-day retention window via ConversationService.
@router.post("/conversations", response_model=ChatConversationResponse, status_code=status.HTTP_201_CREATED)
def create_conversation(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Start a new chat conversation with 7-day retention expiry window.
    """
    service = ConversationService(db, current_user)
    return service.create_conversation()


# Fetch conversation details and paginated message history after verifying ownership and expiry.
@router.get("/conversations/{conversation_id}", response_model=ChatConversationDetailResponse)
def get_conversation_details(
    conversation_id: int,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Retrieve paginated message history for a conversation owned by the authenticated user.
    Rejects expired or unauthorized conversations.
    """
    service = ConversationService(db, current_user)
    result = service.get_conversation_with_messages(conversation_id, limit=limit, offset=offset)
    if not result:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found or has expired."
        )
    conv, page_messages, has_more = result
    return ChatConversationDetailResponse(
        id=conv.id,
        title=conv.title,
        last_activity_at=conv.last_activity_at,
        expires_at=conv.expires_at,
        created_at=conv.created_at,
        messages=page_messages,
        has_more=has_more,
    )


# Delete an owned conversation and its messages; returns 404 if missing or unauthorized.
@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Manually delete a conversation and its messages.
    """
    service = ConversationService(db, current_user)
    success = service.delete_conversation(conversation_id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found or access denied."
        )


# Process a user chat turn through ChatbotService (Hybrid RAG + AI provider + tool calling).
@router.post("/conversations/{conversation_id}/messages", response_model=SendMessageResponse)
def send_message(
    conversation_id: int,
    payload: SendMessageRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Send a message to the IT Helpdesk Assistant.
    Enforces rate limits, bounds conversation history, validates tools,
    performs RAG grounding, and sanitizes output.
    """
    # Reject blank/whitespace-only messages before calling the AI
    if not payload.content.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message content cannot be empty."
        )

    try:
        # chatbot_service.py supplies reply text, sources and draft data for the browser.
        return ChatbotService(db, current_user).process_user_message(conversation_id, payload.content)
    except GeminiRateLimitError as exc:
        # Tell the frontend how many seconds to wait before retrying (HTTP 429)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(max(1, int(exc.retry_after)))},
        )
    except ResourceNotFoundError:
        raise
    except Exception as error:
        logger.error("Error processing chatbot message (%s)", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while processing your message."
        ) from None


# Stream a user chat turn as Server-Sent Events (SSE) for low Time-To-First-Token.
@router.post("/conversations/{conversation_id}/messages/stream")
def stream_message(
    conversation_id: int,
    payload: SendMessageRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Stream an IT Helpdesk Assistant reply over SSE while preserving ownership checks,
    Hybrid RAG grounding, tool validation, and output sanitization.
    """
    if not payload.content.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message content cannot be empty."
        )

    service = ChatbotService(db, current_user)

    def _event_stream():
        try:
            for event_name, data in service.stream_user_message(conversation_id, payload.content):
                yield f"event: {event_name}\ndata: {json.dumps(data)}\n\n"
        except GeminiRateLimitError as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc), 'status': 429})}\n\n"
        except ResourceNotFoundError as exc:
            yield f"event: error\ndata: {json.dumps({'detail': str(exc), 'status': 404})}\n\n"
        except Exception as error:
            logger.error("Error streaming chatbot message (%s)", type(error).__name__)
            yield f"event: error\ndata: {json.dumps({'detail': 'An unexpected error occurred while processing your message.', 'status': 500})}\n\n"

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# Persist an AI-prepared ticket draft into a real Ticket after explicit user confirmation.
@router.post("/tickets/confirm", response_model=ConfirmTicketResponse, status_code=status.HTTP_201_CREATED)
def confirm_ticket_creation(
    payload: ConfirmTicketRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Final authenticated confirmation endpoint for ticket creation.
    Validates ownership, category existence, priority, and reuses the existing
    `ticket_service.create_ticket` logic and audit workflows.
    """
    cat = db.query(Category).filter(
        Category.id == payload.category_id,
        Category.deleted_at.is_(None)
    ).first()
    if not cat:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid category ID selected."
        )

    full_description = payload.description
    if payload.troubleshooting_attempted:
        full_description += f"\n\n[Troubleshooting Steps Attempted with AI Assistant]:\n{payload.troubleshooting_attempted}"

    ticket_in = TicketCreate(
        title=payload.title,
        description=full_description,
        category_id=payload.category_id,
        priority=payload.priority
    )

    # ticket_service.py saves the confirmed draft and returns its ticket number.
    created_ticket = ticket_service.create_ticket(db, ticket_in, current_user)

    return ConfirmTicketResponse(
        success=True,
        ticket_id=created_ticket.id,
        ticket_number=created_ticket.ticket_number,
        message=f"Support ticket {created_ticket.ticket_number} was successfully created."
    )

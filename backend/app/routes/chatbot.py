import logging
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.user import User
from app.models.category import Category
from app.core.dependencies import get_current_user
from app.services.chatbot.conversation_service import ConversationService
from app.services.chatbot.chatbot_service import ChatbotService
from app.services.chatbot.gemini_key_manager import GeminiRateLimitError
from app.services import ticket_service
from app.schemas.ticket import TicketCreate
from app.schemas.chatbot import (
    ChatConversationResponse,
    ChatConversationDetailResponse,
    SendMessageRequest,
    SendMessageResponse,
    ConfirmTicketRequest,
    ConfirmTicketResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/chatbot", tags=["Chatbot"])


@router.get("/conversations", response_model=List[ChatConversationResponse])
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    List all active (unexpired) conversations for the authenticated user.
    Enforces cross-user isolation and filters out expired items.
    """
    service = ConversationService(db, current_user)
    return service.list_conversations()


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


@router.get("/conversations/{conversation_id}", response_model=ChatConversationDetailResponse)
def get_conversation_details(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Retrieve message history for a conversation owned by the authenticated user.
    Rejects expired or unauthorized conversations.
    """
    service = ConversationService(db, current_user)
    conv = service.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found or has expired."
        )
    return conv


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
    return None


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
    if not payload.content.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message content cannot be empty."
        )

    chatbot_service = ChatbotService(db, current_user)
    try:
        response_data = chatbot_service.process_user_message(conversation_id, payload.content)
        return response_data
    except GeminiRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(max(1, int(exc.retry_after)))},
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(ve))
    except Exception as e:
        logger.error(f"Error processing chatbot message: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while processing your message."
        )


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
    # 1. Validate category existence and active status
    cat = db.query(Category).filter(
        Category.id == payload.category_id,
        Category.deleted_at.is_(None)
    ).first()
    if not cat:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid category ID selected."
        )

    # 2. Append troubleshooting steps attempted to description if present
    full_description = payload.description
    if payload.troubleshooting_attempted:
        full_description += f"\n\n[Troubleshooting Steps Attempted with AI Assistant]:\n{payload.troubleshooting_attempted}"

    # 3. Create ticket using existing core ticket service
    ticket_in = TicketCreate(
        title=payload.title,
        description=full_description,
        category_id=payload.category_id,
        priority=payload.priority
    )

    created_ticket = ticket_service.create_ticket(db, ticket_in, current_user)

    return ConfirmTicketResponse(
        success=True,
        ticket_id=created_ticket.id,
        ticket_number=created_ticket.ticket_number,
        message=f"Support ticket {created_ticket.ticket_number} was successfully created."
    )

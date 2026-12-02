# Checks the chat message route error boundary using a replaced chatbot service. Resource errors retain
# their public meaning and unexpected failures are sanitized.

import pytest
from fastapi import HTTPException

from app.core.exceptions import ResourceNotFoundError
from app.routes import chatbot
from app.schemas.chatbot import SendMessageRequest


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (ResourceNotFoundError("Conversation not found or has expired."), 404,
         "Conversation not found or has expired."),
        (ValueError("private database details"), 500,
         "An unexpected error occurred while processing your message."),
    ],
)
# Exercise the HTTP error boundary with a replacement service so database indexing and live provider
# calls cannot influence the result.
def test_chatbot_errors_preserve_not_found_and_sanitize_unexpected_failures(
    monkeypatch, caplog, error, status, detail
):
    class ChatbotStub:
        def __init__(self, db, user):
            pass

        def process_user_message(self, conversation_id, content):
            raise error

    monkeypatch.setattr(chatbot, "ChatbotService", ChatbotStub)

    with pytest.raises(HTTPException) as exc:
        chatbot.send_message(1, SendMessageRequest(content="Help"), object(), object())

    assert exc.value.status_code == status
    assert exc.value.detail == detail
    assert "private database details" not in caplog.text

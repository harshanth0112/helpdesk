"""Tests for chatbot performance optimizations, streaming, pagination, CORS caching, and ownership isolation."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.main import app
from app.models.chat import ChatConversation, ChatMessage
from app.models.user import User
from app.services.chatbot.chatbot_service import ChatbotService
from app.services.chatbot.conversation_service import ConversationService
from app.services.chatbot.providers.groq_provider import GroqTextProvider
from app.services.chatbot.providers.provider_manager import ProviderManager
from fastapi.testclient import TestClient


def _make_user(user_id: int = 1, role: str = "employee") -> User:
    return User(
        id=user_id,
        first_name="User",
        last_name=str(user_id),
        email=f"user{user_id}@example.com",
        password_hash="hashed",
        role=role,
        is_active=True,
        approval_status="approved",
    )


def test_cors_preflight_max_age():
    client = TestClient(app)
    res = client.options(
        "/api/v1/chatbot/conversations",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )
    assert res.status_code == 200
    assert res.headers.get("access-control-max-age") == "3600"
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_groq_client_connection_reuse():
    p1 = GroqTextProvider(settings_obj=SimpleNamespace(GROQ_API_KEY="test-key-reuse", GROQ_MODEL="llama", GROQ_TIMEOUT_SECONDS=15))
    p2 = GroqTextProvider(settings_obj=SimpleNamespace(GROQ_API_KEY="test-key-reuse", GROQ_MODEL="llama", GROQ_TIMEOUT_SECONDS=15))
    c1 = p1._get_client()
    c2 = p2._get_client()
    assert c1 is c2


def test_provider_manager_streaming_tokens_and_done():
    class FakeStreamingProvider:
        name = "gemini"

        def is_configured(self):
            return True

        def stream_chat_response(self, system_instruction, messages, tools_declaration=None, *, raise_on_failure=True):
            yield {"type": "token", "text": "Hello "}
            yield {"type": "token", "text": "world!"}
            yield {"type": "done", "text": "Hello world!", "tool_calls": []}

    pm = ProviderManager(gemini_provider=FakeStreamingProvider(), groq_provider=MagicMock(is_configured=lambda: False))
    events = list(pm.stream_chat_response("sys", [{"role": "user", "content": "hi"}], []))
    assert [e["type"] for e in events] == ["token", "token", "done"]
    assert events[2]["text"] == "Hello world!"


def test_chatbot_service_stream_and_prefetched_rag_reuse(monkeypatch):
    user = _make_user(42)
    now = datetime.now(UTC)
    conv = ChatConversation(
        id=10,
        user_id=42,
        title="New Conversation",
        last_activity_at=now,
        expires_at=now + timedelta(days=7),
        created_at=now,
    )

    mock_db = MagicMock()
    # Execute calls: get_conversation -> conv; get_recent_messages -> []
    execute_conv = MagicMock()
    execute_conv.scalars.return_value.first.return_value = conv
    execute_msgs = MagicMock()
    execute_msgs.scalars.return_value.all.return_value = []
    mock_db.execute.side_effect = [execute_conv, execute_msgs]

    def _refresh(obj):
        if getattr(obj, "id", None) is None:
            obj.id = 99
        if getattr(obj, "created_at", None) is None:
            obj.created_at = now

    mock_db.refresh.side_effect = _refresh

    fake_knowledge = MagicMock()
    fake_knowledge.search.return_value = {
        "chunks": [
            {
                "section_title": "VPN Troubleshooting",
                "section_name": "Network",
                "pages": [4],
                "content": "Restart the VPN client.",
                "rrf_score": 0.032,
            }
        ],
        "retrieval_mode": "hybrid",
        "latency_ms": 12.0,
    }
    monkeypatch.setattr(
        "app.services.chatbot.chatbot_service.KnowledgeService.get_instance",
        lambda: fake_knowledge,
    )

    class FakeProvider:
        name = "gemini"

        def is_configured(self):
            return True

        def stream_chat_response(self, system_instruction, messages, tools_declaration=None, *, raise_on_failure=True):
            yield {"type": "token", "text": "Try "}
            yield {"type": "token", "text": "<script>alert(1)</script>restarting VPN."}
            yield {"type": "done", "text": "Try <script>alert(1)</script>restarting VPN.", "tool_calls": []}

    pm = ProviderManager(gemini_provider=FakeProvider(), groq_provider=MagicMock(is_configured=lambda: False))
    svc = ChatbotService(mock_db, user, provider_manager=pm)

    events = list(svc.stream_user_message(10, "VPN is not connecting"))
    event_names = [name for name, _ in events]
    assert event_names == ["meta", "token", "token", "done"]
    done_payload = events[-1][1]
    assert "<script>" not in done_payload["content"]
    assert "restarting VPN." in done_payload["content"]
    assert done_payload["sources"][0]["title"] == "VPN Troubleshooting"
    # Verify auto-title + touch_activity + user message were batched into 1 commit before assistant commit
    assert mock_db.commit.call_count == 2

    # Verify turn-scoped prefetched RAG reuse avoids duplicate knowledge_service.search call
    reused = svc.tool_registry.execute_tool("search_knowledge_base", {"query": "VPN is not connecting"})
    assert reused["found"] is True
    assert fake_knowledge.search.call_count == 1


def test_stream_route_enforces_ownership_isolation(monkeypatch):
    user = _make_user(7)
    mock_db = MagicMock()
    # get_conversation returns None (owned by another user or expired)
    mock_db.execute.return_value.scalars.return_value.first.return_value = None

    monkeypatch.setattr(
        "app.services.chatbot.chatbot_service.KnowledgeService.get_instance",
        lambda: MagicMock(),
    )

    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        res = client.post(
            "/api/v1/chatbot/conversations/999/messages/stream",
            json={"content": "hello"},
        )
        assert res.status_code == 200
        assert "event: error" in res.text
        assert "404" in res.text
    finally:
        app.dependency_overrides.pop(get_current_user, None)
        app.dependency_overrides.pop(get_db, None)


def test_conversation_pagination_has_more():
    user = _make_user(1)
    now = datetime.now(UTC)
    conv = ChatConversation(
        id=5,
        user_id=1,
        title="Test",
        last_activity_at=now,
        expires_at=now + timedelta(days=7),
        created_at=now,
    )
    msgs = [
        ChatMessage(id=i, conversation_id=5, role="user", content=f"msg {i}", created_at=now - timedelta(seconds=i))
        for i in range(1, 5)
    ]

    mock_db = MagicMock()
    exec1 = MagicMock()
    exec1.scalars.return_value.first.return_value = conv
    exec2 = MagicMock()
    exec2.scalars.return_value.all.return_value = msgs[:3]  # limit=2 -> fetched 3 rows
    mock_db.execute.side_effect = [exec1, exec2]

    svc = ConversationService(mock_db, user)
    res = svc.get_conversation_with_messages(5, limit=2, offset=0)
    assert res is not None
    got_conv, page_msgs, has_more = res
    assert got_conv.id == 5
    assert has_more is True
    assert len(page_msgs) == 2
    assert [m.id for m in page_msgs] == [2, 1]

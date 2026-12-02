# Drives Gemini and Groq doubles through provider and chatbot paths, including fallback behavior, tool
# validation and the independent embedding path.

"""
Comprehensive tests for multi-provider failover (Gemini 3-Key failover + Groq fallback).
Validates all 15 required scenarios:
1. Gemini KEY_1 succeeds.
2. Gemini KEY_1 fails and KEY_2 succeeds.
3. All Gemini keys fail and Groq succeeds.
4. Gemini project-level quota exhaustion switches directly to Groq when appropriate.
5. Groq succeeds after Gemini temporary errors.
6. Groq also fails (graceful temporary-unavailability response).
7. Both providers are unconfigured.
8. Invalid Gemini requests do not cause unnecessary provider switching.
9. Groq authentication failure.
10. Groq rate limiting and Retry-After.
11. Groq structured response validation.
12. Approved tool allowlist remains enforced.
13. Ticket creation still requires explicit confirmation.
14. Embedding service remains Gemini-only.
15. BM25-only fallback remains operational.
"""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from app.models.user import User
from app.services.chatbot import vector_service
from app.services.chatbot.gemini_key_manager import (
    GeminiKeyManager,
)
from app.services.chatbot.providers.base_provider import (
    REQUEST_REJECTED_MESSAGE,
    TEMPORARY_UNAVAILABLE_MESSAGE,
)
from app.services.chatbot.providers.gemini_provider import GeminiTextProvider
from app.services.chatbot.providers.groq_provider import (
    GroqConfigurationError,
    GroqTextProvider,
)
from app.services.chatbot.providers.provider_manager import ProviderManager
from app.services.chatbot.tool_registry import ToolRegistry
from google.genai import errors


class FakeSettings:
    GEMINI_API_KEY_1 = "test-gemini-key-1"
    GEMINI_API_KEY_2 = "test-gemini-key-2"
    GEMINI_API_KEY_3 = "test-gemini-key-3"
    GEMINI_API_KEY = ""
    GEMINI_MODEL = "gemini-2.5-flash"
    GEMINI_EMBEDDING_MODEL = "gemini-embedding-2"
    GEMINI_EMBEDDING_DIMENSIONS = 768
    GEMINI_TIMEOUT_SECONDS = 2
    GEMINI_MAX_RETRIES_PER_KEY = 0
    GEMINI_FAILOVER_ENABLED = True
    GEMINI_MAX_REQUESTS_PER_MINUTE = 120
    GEMINI_MAX_BACKOFF_SECONDS = 0.1

    GROQ_API_KEY = "test-groq-key"
    GROQ_MODEL = "llama-3.3-70b-versatile"
    GROQ_FALLBACK_ENABLED = True
    GROQ_TIMEOUT_SECONDS = 5

    AI_PROVIDER_PRIORITY = "gemini,groq"
    AI_MAX_RETRIES = 1
    AI_FAILOVER_ENABLED = True
    AI_MAX_BACKOFF_SECONDS = 0.1

    CHATBOT_RATE_LIMIT_USER = "20/minute"
    CHATBOT_MAX_OUTPUT_TOKENS = 512


# Helper completion objects
def make_gemini_response(text="gemini response", tool_calls=None):
    parts = []
    if text:
        parts.append(SimpleNamespace(text=text, function_call=None))
    if tool_calls:
        for tc in tool_calls:
            parts.append(SimpleNamespace(text=None, function_call=SimpleNamespace(name=tc["name"], args=tc.get("args", {}))))
    return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=parts))])


def make_groq_completion(text="groq response", tool_calls=None):
    tc_objects = []
    if tool_calls:
        import json
        for tc in tool_calls:
            tc_objects.append(SimpleNamespace(
                function=SimpleNamespace(
                    name=tc["name"],
                    arguments=json.dumps(tc.get("args", {}))
                )
            ))
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content=text,
        tool_calls=tc_objects,
    ))])


# ─────────────────────────────────────────────────────────────────────────────
# 1. Gemini KEY_1 succeeds
# ─────────────────────────────────────────────────────────────────────────────
def test_1_gemini_key1_succeeds():
    settings = FakeSettings()
    manager = GeminiKeyManager(
        settings_obj=settings,
        sleep_fn=lambda _: None,
        jitter_fn=lambda _a, _b: 0,
    )
    provider = GeminiTextProvider(key_manager=manager, settings_obj=settings)
    calls = []

    def mock_client(key):
        def generate(**_):
            calls.append(key.identifier)
            return make_gemini_response(text="Success from Key 1")
        return SimpleNamespace(models=SimpleNamespace(generate_content=generate))

    provider._client_for_key = mock_client

    pm = ProviderManager(gemini_provider=provider, settings_obj=settings)
    res = pm.generate_chat_response("sys", [{"role": "user", "content": "hi"}])
    assert res["text"] == "Success from Key 1"
    assert calls == ["KEY_1"]


# ─────────────────────────────────────────────────────────────────────────────
# 2. Gemini KEY_1 fails and KEY_2 succeeds
# ─────────────────────────────────────────────────────────────────────────────
def test_2_gemini_key1_fails_and_key2_succeeds():
    settings = FakeSettings()
    manager = GeminiKeyManager(
        settings_obj=settings,
        sleep_fn=lambda _: None,
        jitter_fn=lambda _a, _b: 0,
    )
    provider = GeminiTextProvider(key_manager=manager, settings_obj=settings)
    calls = []

    def mock_client(key):
        def generate(**_):
            calls.append(key.identifier)
            if key.identifier == "KEY_1":
                raise errors.ServerError(503, {"message": "temporary overload"})
            return make_gemini_response(text="Success from Key 2")
        return SimpleNamespace(models=SimpleNamespace(generate_content=generate))

    provider._client_for_key = mock_client

    pm = ProviderManager(gemini_provider=provider, settings_obj=settings)
    res = pm.generate_chat_response("sys", [{"role": "user", "content": "hi"}])
    assert res["text"] == "Success from Key 2"
    assert calls == ["KEY_1", "KEY_2"]


# ─────────────────────────────────────────────────────────────────────────────
# 3. All Gemini keys fail and Groq succeeds
# ─────────────────────────────────────────────────────────────────────────────
def test_3_all_gemini_keys_fail_and_groq_succeeds():
    settings = FakeSettings()
    manager = GeminiKeyManager(
        settings_obj=settings,
        sleep_fn=lambda _: None,
        jitter_fn=lambda _a, _b: 0,
    )
    gemini_provider = GeminiTextProvider(key_manager=manager, settings_obj=settings)

    def mock_gemini_client(key):
        def generate(**_):
            raise errors.ServerError(503, {"message": f"{key.identifier} temporary fail"})
        return SimpleNamespace(models=SimpleNamespace(generate_content=generate))

    gemini_provider._client_for_key = mock_gemini_client

    groq_calls = []
    def mock_groq_create(**kwargs):
        groq_calls.append(kwargs)
        return make_groq_completion(text="Groq fallback recovered")

    fake_groq_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=mock_groq_create)))
    groq_provider = GroqTextProvider(settings_obj=settings, client=fake_groq_client, sleep_fn=lambda _: None)

    pm = ProviderManager(gemini_provider=gemini_provider, groq_provider=groq_provider, settings_obj=settings)
    res = pm.generate_chat_response("sys", [{"role": "user", "content": "hi"}])
    assert res["text"] == "Groq fallback recovered"
    assert len(groq_calls) == 1


# ─────────────────────────────────────────────────────────────────────────────
# 4. Gemini project-level quota exhaustion switches directly to Groq
# ─────────────────────────────────────────────────────────────────────────────
def test_4_gemini_project_quota_exhaustion_switches_directly_to_groq():
    settings = FakeSettings()
    manager = GeminiKeyManager(
        settings_obj=settings,
        sleep_fn=lambda _: None,
        jitter_fn=lambda _a, _b: 0,
    )
    gemini_provider = GeminiTextProvider(key_manager=manager, settings_obj=settings)
    gemini_calls = []

    def mock_gemini_client(key):
        def generate(**_):
            gemini_calls.append(key.identifier)
            # 429 with RESOURCE_EXHAUSTED / quota project error
            raise errors.ClientError(429, {"message": "Quota exceeded for project: check quotas"})
        return SimpleNamespace(models=SimpleNamespace(generate_content=generate))

    gemini_provider._client_for_key = mock_gemini_client

    fake_groq_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **_: make_groq_completion(text="Groq responded after project quota exhaustion")
    )))
    groq_provider = GroqTextProvider(settings_obj=settings, client=fake_groq_client, sleep_fn=lambda _: None)

    pm = ProviderManager(gemini_provider=gemini_provider, groq_provider=groq_provider, settings_obj=settings)
    res = pm.generate_chat_response("sys", [{"role": "user", "content": "hi"}])
    assert res["text"] == "Groq responded after project quota exhaustion"
    # Project quota raises GeminiProjectQuotaError immediately, without wasting calls across KEY_2 or KEY_3
    assert gemini_calls == ["KEY_1"]


# ─────────────────────────────────────────────────────────────────────────────
# 5. Groq succeeds after Gemini temporary errors
# ─────────────────────────────────────────────────────────────────────────────
def test_5_groq_succeeds_after_gemini_temporary_errors():
    settings = FakeSettings()
    manager = GeminiKeyManager(
        settings_obj=settings,
        sleep_fn=lambda _: None,
        jitter_fn=lambda _a, _b: 0,
    )
    gemini_provider = GeminiTextProvider(key_manager=manager, settings_obj=settings)
    gemini_provider._client_for_key = lambda key: SimpleNamespace(
        models=SimpleNamespace(generate_content=MagicMock(side_effect=errors.ServerError(500, {"message": "internal error"})))
    )

    fake_groq_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **_: make_groq_completion(text="Recovered via Groq")
    )))
    groq_provider = GroqTextProvider(settings_obj=settings, client=fake_groq_client, sleep_fn=lambda _: None)

    pm = ProviderManager(gemini_provider=gemini_provider, groq_provider=groq_provider, settings_obj=settings)
    res = pm.generate_chat_response("sys", [{"role": "user", "content": "hi"}])
    assert res["text"] == "Recovered via Groq"


# ─────────────────────────────────────────────────────────────────────────────
# 6. Groq also fails (graceful temporary unavailability response)
# ─────────────────────────────────────────────────────────────────────────────
def test_6_groq_also_fails_returns_graceful_temporary_unavailability():
    settings = FakeSettings()
    manager = GeminiKeyManager(
        settings_obj=settings,
        sleep_fn=lambda _: None,
        jitter_fn=lambda _a, _b: 0,
    )
    gemini_provider = GeminiTextProvider(key_manager=manager, settings_obj=settings)
    gemini_provider._client_for_key = lambda key: SimpleNamespace(
        models=SimpleNamespace(generate_content=MagicMock(side_effect=errors.ServerError(503, {"message": "gemini down"})))
    )

    def groq_fail(**_):
        err = Exception("Groq 500 error")
        err.status_code = 500
        raise err

    fake_groq_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=groq_fail)))
    groq_provider = GroqTextProvider(settings_obj=settings, client=fake_groq_client, sleep_fn=lambda _: None)

    pm = ProviderManager(gemini_provider=gemini_provider, groq_provider=groq_provider, settings_obj=settings)
    res = pm.generate_chat_response("sys", [{"role": "user", "content": "hi"}])
    assert res["text"] == TEMPORARY_UNAVAILABLE_MESSAGE
    assert res["tool_calls"] == []


# ─────────────────────────────────────────────────────────────────────────────
# 7. Both providers are unconfigured
# ─────────────────────────────────────────────────────────────────────────────
def test_7_both_providers_are_unconfigured():
    unconfigured_settings = SimpleNamespace(
        GEMINI_API_KEY_1="",
        GEMINI_API_KEY_2="",
        GEMINI_API_KEY_3="",
        GEMINI_API_KEY="",
        GROQ_API_KEY="",
        GROQ_MODEL="",
        AI_PROVIDER_PRIORITY="gemini,groq",
        AI_FAILOVER_ENABLED=True,
        GROQ_FALLBACK_ENABLED=True,
    )
    manager = GeminiKeyManager(settings_obj=unconfigured_settings)
    gemini_provider = GeminiTextProvider(key_manager=manager, settings_obj=unconfigured_settings)
    groq_provider = GroqTextProvider(settings_obj=unconfigured_settings)

    pm = ProviderManager(gemini_provider=gemini_provider, groq_provider=groq_provider, settings_obj=unconfigured_settings)
    res = pm.generate_chat_response("sys", [{"role": "user", "content": "hi"}])
    assert res["text"] == TEMPORARY_UNAVAILABLE_MESSAGE
    assert res["tool_calls"] == []


# ─────────────────────────────────────────────────────────────────────────────
# 8. Invalid Gemini requests do not cause unnecessary provider switching
# ─────────────────────────────────────────────────────────────────────────────
def test_8_invalid_gemini_requests_do_not_switch_provider():
    settings = FakeSettings()
    manager = GeminiKeyManager(
        settings_obj=settings,
        sleep_fn=lambda _: None,
        jitter_fn=lambda _a, _b: 0,
    )
    gemini_provider = GeminiTextProvider(key_manager=manager, settings_obj=settings)
    # 400 Bad Request (client error / invalid argument)
    gemini_provider._client_for_key = lambda key: SimpleNamespace(
        models=SimpleNamespace(generate_content=MagicMock(side_effect=errors.ClientError(400, {"message": "Invalid argument"})))
    )

    groq_mock = MagicMock()
    fake_groq_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=groq_mock)))
    groq_provider = GroqTextProvider(settings_obj=settings, client=fake_groq_client, sleep_fn=lambda _: None)

    pm = ProviderManager(gemini_provider=gemini_provider, groq_provider=groq_provider, settings_obj=settings)
    res = pm.generate_chat_response("sys", [{"role": "user", "content": "bad"}])
    # Should return REQUEST_REJECTED_MESSAGE without switching to Groq
    assert res["text"] == REQUEST_REJECTED_MESSAGE
    assert groq_mock.call_count == 0


# ─────────────────────────────────────────────────────────────────────────────
# 9. Groq authentication failure
# ─────────────────────────────────────────────────────────────────────────────
def test_9_groq_authentication_failure():
    settings = FakeSettings()
    def groq_auth_fail(**_):
        err = Exception("Invalid API key")
        err.status_code = 401
        raise err

    fake_groq_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=groq_auth_fail)))
    groq_provider = GroqTextProvider(settings_obj=settings, client=fake_groq_client, sleep_fn=lambda _: None)

    with pytest.raises(GroqConfigurationError) as exc_info:
        groq_provider.generate_chat_response("sys", [{"role": "user", "content": "hi"}])
    assert "Invalid API key" not in str(exc_info.value)
    assert "Groq authentication failed" in str(exc_info.value)


# ─────────────────────────────────────────────────────────────────────────────
# 10. Groq rate limiting and Retry-After
# ─────────────────────────────────────────────────────────────────────────────
def test_10_groq_rate_limiting_and_retry_after():
    settings = FakeSettings()
    settings.AI_MAX_BACKOFF_SECONDS = 5.0
    delays = []
    attempts = 0

    def groq_rate_limited(**_):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            err = Exception("Rate limit hit")
            err.status_code = 429
            err.response = SimpleNamespace(status_code=429, headers={"Retry-After": "1.5"})
            raise err
        return make_groq_completion(text="Success on retry")

    fake_groq_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=groq_rate_limited)))
    groq_provider = GroqTextProvider(
        settings_obj=settings,
        client=fake_groq_client,
        sleep_fn=delays.append,
        jitter_fn=lambda _a, _b: 0,
    )

    res = groq_provider.generate_chat_response("sys", [{"role": "user", "content": "hi"}])
    assert res["text"] == "Success on retry"
    assert attempts == 2
    assert delays == [1.5]


# ─────────────────────────────────────────────────────────────────────────────
# 11. Groq structured response validation
# ─────────────────────────────────────────────────────────────────────────────
def test_11_groq_structured_response_validation():
    settings = FakeSettings()
    # Malformed arguments string that cannot parse as JSON
    bad_tc = SimpleNamespace(function=SimpleNamespace(name="lookup_tickets", arguments="INVALID_JSON{"))
    fake_groq_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **_: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content="",
            tool_calls=[bad_tc],
        ))])
    )))
    groq_provider = GroqTextProvider(settings_obj=settings, client=fake_groq_client, sleep_fn=lambda _: None)

    res = groq_provider.generate_chat_response("sys", [{"role": "user", "content": "hi"}], [{"name": "lookup_tickets"}])
    assert res["tool_calls"] == []
    assert res["text"] != ""


# ─────────────────────────────────────────────────────────────────────────────
# 12. Approved tool allowlist remains enforced
# ─────────────────────────────────────────────────────────────────────────────
def test_12_approved_tool_allowlist_remains_enforced():
    settings = FakeSettings()
    # Model attempts to call an unapproved or hallucinated tool name
    malicious_tc = SimpleNamespace(function=SimpleNamespace(name="delete_database", arguments='{"force": true}'))
    valid_tc = SimpleNamespace(function=SimpleNamespace(name="get_my_tickets", arguments='{"limit": 5}'))

    fake_groq_client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **_: SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content="",
            tool_calls=[malicious_tc, valid_tc],
        ))])
    )))
    groq_provider = GroqTextProvider(settings_obj=settings, client=fake_groq_client, sleep_fn=lambda _: None)

    # ProviderManager will validate against allowed declarations
    gemini_provider = MagicMock(spec=GeminiTextProvider)
    gemini_provider.is_configured.return_value = False
    pm = ProviderManager(gemini_provider=gemini_provider, groq_provider=groq_provider, settings_obj=settings)
    allowed_declaration = [{"name": "get_my_tickets", "parameters": {"type": "OBJECT"}}]

    res = pm.generate_chat_response("sys", [{"role": "user", "content": "hi"}], allowed_declaration)
    call_names = [c["name"] for c in res["tool_calls"]]
    assert "delete_database" not in call_names
    assert "get_my_tickets" in call_names


# ─────────────────────────────────────────────────────────────────────────────
# 13. Ticket creation still requires explicit confirmation
# ─────────────────────────────────────────────────────────────────────────────
def test_13_ticket_creation_still_requires_explicit_confirmation(monkeypatch):
    from app.services.chatbot.knowledge_service import KnowledgeService

    monkeypatch.setattr(KnowledgeService, "get_instance", lambda: MagicMock(spec=KnowledgeService))
    # Verify ToolRegistry prepare_ticket_draft only returns a draft and does not create rows in db
    mock_db = MagicMock()
    mock_user = MagicMock(spec=User)
    mock_user.id = 42
    mock_user.role = "employee"

    registry = ToolRegistry(db=mock_db, current_user=mock_user)
    result = registry.execute_tool(
        "prepare_ticket_draft",
        {
            "title": "Email access error",
            "description": "Outlook fails to log in",
            "category": "Software",
            "priority": "High",
        },
    )

    assert result["status"] == "draft_prepared"
    assert "ticket_draft" in result
    assert result["ticket_draft"]["title"] == "Email access error"
    # Ensure no database insert was executed during draft preparation
    assert mock_db.add.call_count == 0
    assert mock_db.commit.call_count == 0


# ─────────────────────────────────────────────────────────────────────────────
# 14. Embedding service remains Gemini-only
# ─────────────────────────────────────────────────────────────────────────────
def test_14_embedding_service_remains_gemini_only(monkeypatch):
    settings = FakeSettings()
    manager = GeminiKeyManager(
        settings_obj=settings,
        sleep_fn=lambda _: None,
        jitter_fn=lambda _a, _b: 0,
    )
    captured = []

    def mock_client_for_key(key, _mgr):
        def embed(**kwargs):
            captured.append((key.identifier, kwargs))
            return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.5] * 768)])
        return SimpleNamespace(models=SimpleNamespace(embed_content=embed))

    monkeypatch.setattr(vector_service, "gemini_key_manager", manager)
    monkeypatch.setattr(vector_service, "_client_for_key", mock_client_for_key)

    vec = vector_service.embed_query("Printer is offline")
    assert len(vec) == 768
    assert captured[0][0] == "KEY_1"
    assert captured[0][1]["model"] == "gemini-embedding-2"
    assert captured[0][1]["config"].output_dimensionality == 768


# ─────────────────────────────────────────────────────────────────────────────
# 15. BM25-only fallback remains operational
# ─────────────────────────────────────────────────────────────────────────────
def test_15_bm25_only_fallback_remains_operational(monkeypatch):
    from app.services.chatbot import hybrid_retrieval
    from app.services.chatbot.bm25_service import BM25Index

    # Create mock knowledge chunks
    mock_chunks = [
        {"db_id": 1, "chunk_index": 0, "title": "VPN Guide", "section_title": "VPN Guide", "content": "Reset your VPN credentials", "document_name": "KB.pdf"},
        {"db_id": 2, "chunk_index": 1, "title": "Printer Help", "section_title": "Printer Help", "content": "Clear paper jam", "document_name": "KB.pdf"},
    ]
    bm25 = BM25Index(mock_chunks)

    # When embedding fails completely, hybrid retrieval must fall back to BM25 only
    def failing_embed_query(_):
        return None

    monkeypatch.setattr(hybrid_retrieval, "embed_query", failing_embed_query)

    mock_db = MagicMock()

    result = hybrid_retrieval.hybrid_retrieve(query="VPN credentials", bm25_index=bm25, db=mock_db, final_top_k=2)
    assert result["retrieval_mode"] == "bm25_only"
    assert len(result["chunks"]) > 0
    assert result["chunks"][0]["db_id"] == 1


def test_knowledge_initialization_error_omits_details_from_log(monkeypatch, caplog):
    from app.services.chatbot import knowledge_service

    def fail_indexing(*, force):
        raise RuntimeError("private database details")

    monkeypatch.setattr(knowledge_service, "index_knowledge_base", fail_indexing)

    assert not knowledge_service.KnowledgeService().ready
    assert "RuntimeError" in caplog.text
    assert "private database details" not in caplog.text

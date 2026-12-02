# Connects fake Gemini SDK clients to the real embedding and generation adapters to verify request
# formatting and shared failover.

from types import SimpleNamespace

import pytest
from app.services.chatbot import vector_service
from app.services.chatbot.gemini_key_manager import (
    GeminiKeyManager,
    GeminiRateLimitError,
)
from app.services.chatbot.providers.gemini_provider import GeminiTextProvider
from google.genai import errors


class FakeModels:
    def __init__(self, generate=None, embed=None):
        self._generate = generate
        self._embed = embed

    def generate_content(self, **kwargs):
        return self._generate(**kwargs)

    def embed_content(self, **kwargs):
        return self._embed(**kwargs)


class FakeClient:
    def __init__(self, models):
        self.models = models


class FakeSettings:
    GEMINI_API_KEY_1 = "test-key-one"
    GEMINI_API_KEY_2 = "test-key-two"
    GEMINI_API_KEY_3 = ""
    GEMINI_API_KEY = ""
    GEMINI_MODEL = "gemini-2.5-flash"
    GEMINI_EMBEDDING_MODEL = "gemini-embedding-2"
    GEMINI_EMBEDDING_DIMENSIONS = 768
    GEMINI_TIMEOUT_SECONDS = 2
    GEMINI_MAX_RETRIES_PER_KEY = 0
    GEMINI_FAILOVER_ENABLED = True
    GEMINI_MAX_REQUESTS_PER_MINUTE = 100
    GEMINI_MAX_BACKOFF_SECONDS = 0
    CHATBOT_RATE_LIMIT_USER = "20/minute"
    CHATBOT_MAX_OUTPUT_TOKENS = 512


def test_embedding_uses_expected_format_model_dimensions_and_fails_over(monkeypatch):
    manager = GeminiKeyManager(
        settings_obj=FakeSettings(),
        sleep_fn=lambda _delay: None,
        jitter_fn=lambda _low, _high: 0,
    )
    calls = []

    def client_for_key(key, _manager):
        def embed(**kwargs):
            calls.append((key.identifier, kwargs))
            if key.identifier == "KEY_1":
                raise errors.ServerError(503, {"message": "temporary"})
            return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.125] * 768)])

        return FakeClient(FakeModels(embed=embed))

    monkeypatch.setattr(vector_service, "gemini_key_manager", manager)
    monkeypatch.setattr(vector_service, "_client_for_key", client_for_key)

    vector = vector_service.embed_query("  VPN stopped working  ")

    assert vector == [0.125] * 768
    assert [entry[0] for entry in calls] == ["KEY_1", "KEY_2"]
    request = calls[1][1]
    assert request["model"] == "gemini-embedding-2"
    assert request["contents"] == ["task: search result | query: VPN stopped working"]
    assert request["config"].output_dimensionality == 768
    assert request["config"].task_type is None


def test_document_embedding_preserves_title_and_content_input_format(monkeypatch):
    manager = GeminiKeyManager(
        settings_obj=FakeSettings(),
        sleep_fn=lambda _delay: None,
        jitter_fn=lambda _low, _high: 0,
    )
    captured = []

    def client_for_key(_key, _manager):
        def embed(**kwargs):
            captured.append(kwargs)
            return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.0] * 768)])

        return FakeClient(FakeModels(embed=embed))

    monkeypatch.setattr(vector_service, "gemini_key_manager", manager)
    monkeypatch.setattr(vector_service, "_client_for_key", client_for_key)

    assert vector_service.embed_documents([
        {"section_title": "Network access", "content": "Reset the VPN client."}
    ]) == [[0.0] * 768]
    assert captured[0]["contents"] == [
        "title: Network access | text: Reset the VPN client."
    ]


def test_generation_uses_shared_manager_and_fails_over(monkeypatch):
    manager = GeminiKeyManager(
        settings_obj=FakeSettings(),
        sleep_fn=lambda _delay: None,
        jitter_fn=lambda _low, _high: 0,
    )
    provider = GeminiTextProvider(key_manager=manager, settings_obj=FakeSettings())
    calls = []

    def client_for_key(key):
        def generate(**_kwargs):
            calls.append(key.identifier)
            if key.identifier == "KEY_1":
                raise errors.ServerError(503, {"message": "temporary"})
            return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(
                parts=[SimpleNamespace(text="Generated answer", function_call=None)]
            ))])

        return FakeClient(FakeModels(generate=generate))

    monkeypatch.setattr(provider, "_client_for_key", client_for_key)

    response = provider.generate_chat_response(
        system_instruction="Answer helpdesk questions.",
        messages=[{"role": "user", "content": "How do I reset VPN?"}],
    )

    assert response == {"text": "Generated answer", "tool_calls": []}
    assert calls == ["KEY_1", "KEY_2"]


def test_generation_surfaces_aggregate_budget_limit_to_api_route():
    settings = FakeSettings()
    settings.GEMINI_MAX_REQUESTS_PER_MINUTE = 1
    manager = GeminiKeyManager(
        settings_obj=settings,
        sleep_fn=lambda _delay: None,
        jitter_fn=lambda _low, _high: 0,
    )
    provider = GeminiTextProvider(key_manager=manager, settings_obj=settings)
    provider._client_for_key = lambda _key: FakeClient(FakeModels(generate=lambda **_kwargs: SimpleNamespace(
        candidates=[SimpleNamespace(content=SimpleNamespace(
            parts=[SimpleNamespace(text="ok", function_call=None)]
        ))]
    )))

    first = provider.generate_chat_response("system", [{"role": "user", "content": "hello"}])
    assert first["text"] == "ok"

    with pytest.raises(GeminiRateLimitError):
        provider.generate_chat_response("system", [{"role": "user", "content": "again"}])

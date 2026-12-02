# Injects fake Groq chat completions to verify normalized responses, retries and the tool-result
# message protocol.

from types import SimpleNamespace

import pytest
from app.services.chatbot.providers.groq_provider import (
    GroqConfigurationError,
    GroqTextProvider,
)


class FakeCompletions:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class FakeClient:
    def __init__(self, responses):
        self.chat = SimpleNamespace(completions=FakeCompletions(responses))


class FakeSettings:
    GROQ_API_KEY = "test-groq-key"
    GROQ_MODEL = "test-supported-model"
    GROQ_TIMEOUT_SECONDS = 7
    GROQ_FALLBACK_ENABLED = True
    AI_MAX_RETRIES = 1
    AI_MAX_BACKOFF_SECONDS = 4


class FakeProviderError(Exception):
    def __init__(self, status_code, message="provider error", headers=None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        if headers is not None:
            self.response = SimpleNamespace(headers=headers)


def completion(content="answer", tool_calls=None):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content=content,
        tool_calls=tool_calls or [],
    ))])


def function_call(name, arguments):
    return SimpleNamespace(function=SimpleNamespace(name=name, arguments=arguments))


def test_groq_generation_normalizes_text_and_tool_call():
    client = FakeClient([completion("", [function_call("get_my_tickets", '{"limit": 2}')])])
    provider = GroqTextProvider(settings_obj=FakeSettings(), client=client, sleep_fn=lambda _seconds: None)

    result = provider.generate_chat_response(
        "system instructions",
        [{"role": "user", "content": "show tickets"}],
        [{"name": "get_my_tickets", "description": "List mine", "parameters": {"type": "OBJECT"}}],
    )

    assert result == {"text": "", "tool_calls": [{"name": "get_my_tickets", "args": {"limit": 2}}]}
    request = client.chat.completions.calls[0]
    assert request["model"] == "test-supported-model"
    assert request["messages"][0] == {"role": "system", "content": "system instructions"}
    assert request["tools"][0]["function"]["name"] == "get_my_tickets"


def test_groq_invalid_tool_arguments_are_safely_rejected():
    client = FakeClient([completion("", [function_call("get_my_tickets", "not-json")])])
    provider = GroqTextProvider(settings_obj=FakeSettings(), client=client, sleep_fn=lambda _seconds: None)

    result = provider.generate_chat_response(
        "system", [], [{"name": "get_my_tickets", "parameters": {}}]
    )

    assert result["tool_calls"] == []
    assert result["text"]
    assert "not-json" not in result["text"]


def test_groq_rate_limit_respects_retry_after_and_retries_boundedly():
    delays = []
    client = FakeClient([
        FakeProviderError(429, headers={"Retry-After": "2"}),
        completion("recovered"),
    ])
    provider = GroqTextProvider(
        settings_obj=FakeSettings(),
        client=client,
        sleep_fn=delays.append,
        jitter_fn=lambda _low, _high: 0,
    )

    result = provider.generate_chat_response("system", [], [])

    assert result["text"] == "recovered"
    assert delays == [2.0]
    assert len(client.chat.completions.calls) == 2


def test_groq_authentication_failure_is_sanitized_and_not_retried():
    client = FakeClient([FakeProviderError(401, "secret provider response")])
    provider = GroqTextProvider(settings_obj=FakeSettings(), client=client, sleep_fn=lambda _seconds: None)

    with pytest.raises(GroqConfigurationError) as error:
        provider.generate_chat_response("system", [], [])

    assert "secret provider response" not in str(error.value)
    assert len(client.chat.completions.calls) == 1


def test_groq_requires_server_key_and_configured_model():
    missing_key = SimpleNamespace(**{
        **FakeSettings.__dict__,
        "GROQ_API_KEY": "",
    })
    provider = GroqTextProvider(settings_obj=missing_key, client=FakeClient([]))

    assert provider.is_configured() is False
    with pytest.raises(GroqConfigurationError):
        provider.generate_chat_response("system", [], [])


def test_groq_tool_followup_uses_protocol_tool_messages():
    client = FakeClient([completion("Here are your tickets.")])
    provider = GroqTextProvider(settings_obj=FakeSettings(), client=client, sleep_fn=lambda _seconds: None)

    text = provider.generate_with_tool_result(
        "system",
        [{"role": "user", "content": "show my tickets"}],
        "get_my_tickets",
        {"tickets": []},
        {"limit": 2},
    )

    assert text == "Here are your tickets."
    messages = client.chat.completions.calls[0]["messages"]
    assert any(message["role"] == "assistant" and "tool_calls" in message for message in messages)
    assert any(message["role"] == "tool" and message["content"] == '{"tickets": []}' for message in messages)


def test_groq_client_uses_configured_timeout_and_disables_sdk_retries():
    captured = {}

    def client_factory(**kwargs):
        captured.update(kwargs)
        return FakeClient([completion("ok")])

    provider = GroqTextProvider(settings_obj=FakeSettings(), client_factory=client_factory)
    assert provider.generate_chat_response("system", [], [])['text'] == "ok"

    assert captured["timeout"] == 7
    assert captured["max_retries"] == 0

# Uses provider doubles to verify generation failover and the context required for follow-up after an
# approved tool call.

from types import SimpleNamespace

from app.services.chatbot.gemini_key_manager import (
    GeminiProjectQuotaError,
    GeminiRequestError,
    GeminiUnavailableError,
)
from app.services.chatbot.providers.provider_manager import ProviderManager


class FakeProvider:
    def __init__(self, name, *, configured=True, response=None, error=None):
        self.name = name
        self.configured = configured
        self.response = response or {"text": f"{name} answer", "tool_calls": []}
        self.error = error
        self.calls = []

    def is_configured(self):
        return self.configured

    def generate_chat_response(self, **kwargs):
        self.calls.append(("generate", kwargs))
        if self.error:
            raise self.error
        return self.response

    def generate_with_tool_result(self, **kwargs):
        self.calls.append(("followup", kwargs))
        if self.error:
            raise self.error
        return f"{self.name} follow-up"


def config(**overrides):
    values = {
        "AI_PROVIDER_PRIORITY": "gemini,groq",
        "AI_FAILOVER_ENABLED": True,
        "GROQ_FALLBACK_ENABLED": True,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def make_manager(gemini, groq, settings=None):
    return ProviderManager(
        gemini_provider=gemini,
        groq_provider=groq,
        settings_obj=settings or config(),
    )


def test_gemini_success_does_not_call_groq():
    gemini = FakeProvider("gemini", response={"text": "Gemini answer", "tool_calls": []})
    groq = FakeProvider("groq")
    subject = make_manager(gemini, groq)

    assert subject.generate_chat_response("system", [], []) == {
        "text": "Gemini answer",
        "tool_calls": [],
    }
    assert len(gemini.calls) == 1
    assert groq.calls == []


def test_all_gemini_keys_exhausted_then_groq_succeeds():
    gemini = FakeProvider("gemini", error=GeminiUnavailableError("temporary"))
    groq = FakeProvider("groq", response={"text": "Groq answer", "tool_calls": []})
    subject = make_manager(gemini, groq)

    result = subject.generate_chat_response("system", [{"role": "user", "content": "help"}], [])

    assert result["text"] == "Groq answer"
    assert len(gemini.calls) == 1
    assert len(groq.calls) == 1


def test_project_quota_switches_directly_to_groq_without_other_gemini_retry():
    gemini = FakeProvider("gemini", error=GeminiProjectQuotaError("project quota"))
    groq = FakeProvider("groq")
    subject = make_manager(gemini, groq)

    result = subject.generate_chat_response("system", [], [])

    assert result["text"] == "groq answer"
    assert len(gemini.calls) == 1
    assert len(groq.calls) == 1


def test_permanent_gemini_request_error_does_not_switch_provider():
    gemini = FakeProvider("gemini", error=GeminiRequestError("bad request"))
    groq = FakeProvider("groq")
    subject = make_manager(gemini, groq)

    result = subject.generate_chat_response("system", [], [])

    assert result["text"]
    assert groq.calls == []


def test_unconfigured_providers_return_safe_unavailability():
    gemini = FakeProvider("gemini", configured=False)
    groq = FakeProvider("groq", configured=False)
    subject = make_manager(gemini, groq)

    result = subject.generate_chat_response("system", [], [])

    assert result["tool_calls"] == []
    assert "temporarily unavailable" in result["text"].lower()
    assert gemini.calls == []
    assert groq.calls == []


def test_groq_failure_returns_safe_unavailability():
    gemini = FakeProvider("gemini", error=GeminiUnavailableError("offline"))
    groq = FakeProvider("groq", error=RuntimeError("provider details must not leak"))
    subject = make_manager(gemini, groq)

    result = subject.generate_chat_response("system", [], [])

    assert result["tool_calls"] == []
    assert "temporarily unavailable" in result["text"].lower()
    assert "provider details must not leak" not in result["text"]


def test_failover_disabled_does_not_call_groq():
    gemini = FakeProvider("gemini", error=GeminiUnavailableError("offline"))
    groq = FakeProvider("groq")
    subject = make_manager(gemini, groq, config(AI_FAILOVER_ENABLED=False))

    result = subject.generate_chat_response("system", [], [])

    assert result["tool_calls"] == []
    assert groq.calls == []


def test_tool_followup_uses_the_provider_that_handled_initial_generation():
    gemini = FakeProvider("gemini", error=GeminiUnavailableError("offline"))
    groq = FakeProvider("groq", response={
        "text": "",
        "tool_calls": [{"name": "get_my_tickets", "args": {"limit": 2}}],
    })
    subject = make_manager(gemini, groq)

    initial = subject.generate_chat_response("system", [], [{"name": "get_my_tickets"}])
    followup = subject.generate_with_tool_result(
        "system", [], "get_my_tickets", {"tickets": []}, {"limit": 2}
    )

    assert initial["tool_calls"][0]["name"] == "get_my_tickets"
    assert followup == "groq follow-up"
    assert [kind for kind, _ in groq.calls] == ["generate", "followup"]


def test_signed_model_content_is_preserved_for_tool_followup():
    signed_content = object()
    gemini = FakeProvider("gemini", response={
        "text": "",
        "tool_calls": [{"name": "get_my_tickets", "args": {}}],
        "_model_content": signed_content,
    })
    groq = FakeProvider("groq")
    subject = make_manager(gemini, groq)

    initial = subject.generate_chat_response("system", [], [{"name": "get_my_tickets"}])
    subject.generate_with_tool_result(
        "system", [], "get_my_tickets", {"tickets": []},
        model_content=initial["_model_content"],
    )

    assert initial["_model_content"] is signed_content
    assert gemini.calls[-1][1]["model_content"] is signed_content

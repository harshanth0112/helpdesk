# Uses injectable timing and fake provider responses to test key selection, rate limits, bounded
# retries and safe diagnostics.

import logging
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from app.services.chatbot.gemini_key_manager import (
    GeminiConfigurationError,
    GeminiKeyManager,
    GeminiProjectQuotaError,
    GeminiRateLimitError,
    GeminiRequestError,
    GeminiUnavailableError,
)


def settings(**overrides):
    values = {
        "GEMINI_API_KEY_1": "key-one",
        "GEMINI_API_KEY_2": "key-two",
        "GEMINI_API_KEY_3": "",
        "GEMINI_API_KEY": "",
        "GEMINI_FAILOVER_ENABLED": True,
        "GEMINI_MAX_RETRIES_PER_KEY": 0,
        "GEMINI_MAX_REQUESTS_PER_MINUTE": 1000,
        "GEMINI_MAX_BACKOFF_SECONDS": 0,
        "CHATBOT_RATE_LIMIT_USER": "1000/minute",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def manager(config=None, **kwargs):
    return GeminiKeyManager(
        settings_obj=config or settings(),
        sleep_fn=kwargs.pop("sleep_fn", lambda _delay: None),
        jitter_fn=kwargs.pop("jitter_fn", lambda _low, _high: 0),
        **kwargs,
    )


class ProviderError(Exception):
    def __init__(self, status_code, message="provider failure", headers=None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        if headers is not None:
            self.response = SimpleNamespace(headers=headers)


class TimeoutErrorForTest(TimeoutError):
    pass


def test_single_key_success_returns_result_and_counts_usage():
    subject = manager(settings(GEMINI_API_KEY_2="", GEMINI_API_KEY_3=""))
    calls = []

    result = subject.execute("generation", lambda key: calls.append(key.identifier) or "answer")

    assert result == "answer"
    assert calls == ["KEY_1"]
    assert subject.metrics_snapshot()["KEY_1"]["successes"] == 1


def test_per_user_rate_limit_rejects_only_after_configured_budget():
    subject = manager(settings(CHATBOT_RATE_LIMIT_USER="1/minute"))

    subject.check_user_request("user-1")

    with pytest.raises(GeminiRateLimitError, match="request limit"):
        subject.check_user_request("user-1")

    subject.check_user_request("user-2")


def test_429_retries_key_then_fails_over_to_next_key():
    subject = manager(settings(GEMINI_MAX_RETRIES_PER_KEY=1))
    calls = []

    def request(key):
        calls.append(key.identifier)
        if key.identifier == "KEY_1":
            raise ProviderError(429)
        return "recovered"

    assert subject.execute("embedding", request) == "recovered"
    assert calls == ["KEY_1", "KEY_1", "KEY_2"]
    assert subject.metrics_snapshot()["KEY_1"]["retries"] == 1


def test_timeout_fails_over_to_next_key():
    subject = manager()
    calls = []

    def request(key):
        calls.append(key.identifier)
        if key.identifier == "KEY_1":
            raise TimeoutErrorForTest("timeout")
        return "ok"

    assert subject.execute("generation", request) == "ok"
    assert calls == ["KEY_1", "KEY_2"]


def test_all_keys_failing_raises_sanitized_temporary_error():
    subject = manager()

    with pytest.raises(GeminiUnavailableError, match="temporarily unavailable") as error:
        subject.execute("generation", lambda _key: (_ for _ in ()).throw(ProviderError(503, "secret-value")))

    assert "secret-value" not in str(error.value)


def test_invalid_request_does_not_retry_or_rotate_keys():
    subject = manager(settings(GEMINI_MAX_RETRIES_PER_KEY=3))
    calls = []

    def request(key):
        calls.append(key.identifier)
        raise ProviderError(400, "bad request")

    with pytest.raises(GeminiRequestError):
        subject.execute("embedding", request)

    assert calls == ["KEY_1"]


def test_invalid_credentials_raise_sanitized_configuration_error(caplog):
    secret = "sensitive-key-fragment"
    subject = manager(settings(GEMINI_API_KEY_1=secret))

    with caplog.at_level(logging.WARNING):
        with pytest.raises(GeminiConfigurationError) as error:
            subject.execute("generation", lambda _key: (_ for _ in ()).throw(ProviderError(401, secret)))

    assert secret not in str(error.value)
    assert secret not in repr(error.value)
    assert secret not in caplog.text
    assert secret not in repr(subject.metrics_snapshot())


def test_empty_key_configuration_fails_without_calling_provider():
    subject = manager(settings(GEMINI_API_KEY_1="", GEMINI_API_KEY_2="", GEMINI_API_KEY_3="", GEMINI_API_KEY=""))
    called = False

    def request(_key):
        nonlocal called
        called = True

    with pytest.raises(GeminiConfigurationError, match="not configured"):
        subject.execute("generation", request)

    assert called is False


def test_duplicate_keys_keep_first_identifier_in_deterministic_order():
    subject = manager(settings(GEMINI_API_KEY_2="key-one", GEMINI_API_KEY_3="key-three"))

    assert subject.key_identifiers == ("KEY_1", "KEY_3")


def test_retry_limit_is_bounded_per_key():
    subject = manager(settings(GEMINI_MAX_RETRIES_PER_KEY=2, GEMINI_API_KEY_2=""))
    attempts = 0

    def request(_key):
        nonlocal attempts
        attempts += 1
        raise ProviderError(503)

    with pytest.raises(GeminiUnavailableError):
        subject.execute("generation", request)

    assert attempts == 3


def test_concurrent_requests_complete_and_record_metrics_safely():
    subject = manager()

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda value: subject.execute("generation", lambda _key: value), range(40)))

    assert results == list(range(40))
    metrics = subject.metrics_snapshot()
    assert sum(item["successes"] for item in metrics.values()) == 40
    assert sum(item["requests"] for item in metrics.values()) == 40


def test_embedding_operation_uses_shared_failover_path():
    subject = manager()
    calls = []

    def embed(key):
        calls.append(key.identifier)
        if key.identifier == "KEY_1":
            raise ProviderError(502)
        return [[0.25] * 768]

    assert subject.execute("embedding_generation", embed) == [[0.25] * 768]
    assert calls == ["KEY_1", "KEY_2"]


def test_generation_operation_uses_shared_failover_path():
    subject = manager()
    calls = []

    def generate(key):
        calls.append(key.identifier)
        if key.identifier == "KEY_1":
            raise ProviderError(504)
        return {"text": "generated", "tool_calls": []}

    assert subject.execute("chat_generation", generate)["text"] == "generated"
    assert calls == ["KEY_1", "KEY_2"]


def test_authentication_failure_marks_key_unavailable_and_tries_next_key():
    subject = manager()
    calls = []

    def request(key):
        calls.append(key.identifier)
        if key.identifier == "KEY_1":
            raise ProviderError(401, "invalid credential")
        return "served by second key"

    assert subject.execute("chat_generation", request) == "served by second key"
    assert calls == ["KEY_1", "KEY_2"]
    assert subject.current_key_identifier == "KEY_2"


def test_retry_after_header_is_respected_within_backoff_cap():
    delays = []
    subject = manager(
        settings(GEMINI_MAX_RETRIES_PER_KEY=1, GEMINI_MAX_BACKOFF_SECONDS=3),
        sleep_fn=delays.append,
    )
    calls = 0

    def request(_key):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ProviderError(429, headers={"Retry-After": "2"})
        return "ok"

    assert subject.execute("generation", request) == "ok"
    assert delays == [2.0]


def test_project_scoped_quota_does_not_rotate_keys():
    subject = manager()
    calls = []

    def request(key):
        calls.append(key.identifier)
        raise ProviderError(429, "quota exceeded for quota_metric in project")

    with pytest.raises(GeminiProjectQuotaError, match="project quota"):
        subject.execute("generation", request)

    assert calls == ["KEY_1"]

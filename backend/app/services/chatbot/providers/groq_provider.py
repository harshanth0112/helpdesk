# Translates chat turns and allowlisted tool declarations to Groq chat completions. ProviderManager
# uses normalized responses and errors to keep provider-specific details out of the HTTP layer.

from __future__ import annotations

import json
import logging
import random
import threading
import time
from typing import Any, Callable, Iterator

from app.config import settings
from app.services.chatbot.providers.base_provider import (
    TEMPORARY_UNAVAILABLE_MESSAGE,
    TextGenerationProvider,
)

logger = logging.getLogger(__name__)


# Raised when GROQ_API_KEY or GROQ_MODEL is missing or rejected (401/403).
class GroqConfigurationError(RuntimeError):
    """Groq API key or model configuration is missing or invalid."""


# Raised when Groq returns 429, 5xx, or network timeouts after retries.
class GroqUnavailableError(RuntimeError):
    """Groq API is temporarily unavailable, rate limited, or encountered server errors."""


# Raised when Groq rejects the payload as malformed (400/422).
class GroqRequestError(RuntimeError):
    """Groq rejected the request due to malformed payload or client error."""


_GROQ_CLIENT_LOCK = threading.Lock()
_GROQ_SHARED_CLIENTS: dict[tuple[str, float], Any] = {}


# Groq SDK fallback adapter implementing TextGenerationProvider.
class GroqTextProvider(TextGenerationProvider):
    """
    Groq text-generation fallback provider using the official groq Python SDK.
    Features:
    - Configurable GROQ_MODEL, GROQ_TIMEOUT_SECONDS, AI_MAX_RETRIES.
    - Robust error classification (401/403 config error, 429 rate limit with Retry-After, 5xx server errors).
    - Normalization of Groq responses into the chatbot standard {"text": ..., "tool_calls": [...]}.
    - Safe parsing and validation of tool call arguments.
    - Zero leaks of API keys, auth headers, or raw sensitive payloads.
    """

    name = "groq"

    # Store settings and optional injected Groq client/timing hooks for testing.
    def __init__(
        self,
        settings_obj: Any = settings,
        client: Any | None = None,
        client_factory: Callable[..., Any] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        jitter_fn: Callable[[float, float], float] = random.uniform,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings_obj
        self._client = client
        self._client_factory = client_factory
        self._sleep = sleep_fn
        self._jitter = jitter_fn
        self._monotonic = monotonic_fn

    # Read configured GROQ_API_KEY from settings.
    @property
    def api_key(self) -> str:
        return str(getattr(self._settings, "GROQ_API_KEY", "") or "").strip()

    # Read configured GROQ_MODEL name from settings.
    @property
    def model(self) -> str:
        return str(getattr(self._settings, "GROQ_MODEL", "") or "").strip()

    # Read per-request HTTP timeout for Groq API calls.
    @property
    def timeout_seconds(self) -> float:
        return float(getattr(self._settings, "GROQ_TIMEOUT_SECONDS", 20))

    # Read bounded retry count for transient 429/5xx Groq errors.
    @property
    def max_retries(self) -> int:
        return max(0, int(getattr(self._settings, "AI_MAX_RETRIES", 2)))

    # Read maximum output tokens allowed per assistant turn.
    @property
    def max_tokens(self) -> int:
        return int(getattr(self._settings, "CHATBOT_MAX_OUTPUT_TOKENS", 1024))

    # Return True when both GROQ_API_KEY and GROQ_MODEL are configured.
    def is_configured(self) -> bool:
        return bool(self.api_key and self.model)

    # Return injected test client or reuse a cached Groq SDK client to preserve HTTP keep-alive connections.
    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if self._client_factory is not None:
            return self._client_factory(
                api_key=self.api_key,
                timeout=self.timeout_seconds,
                max_retries=0,
            )
        cache_key = (self.api_key, self.timeout_seconds)
        with _GROQ_CLIENT_LOCK:
            cached = _GROQ_SHARED_CLIENTS.get(cache_key)
            if cached is not None:
                return cached
            from groq import Groq

            client = Groq(
                api_key=self.api_key,
                timeout=self.timeout_seconds,
                max_retries=0,
            )
            _GROQ_SHARED_CLIENTS[cache_key] = client
            return client

    # Map application history and tool definitions to Groq chat-completion messages. Return normalized
    # text and parsed calls.
    def generate_chat_response(
        self,
        system_instruction: str,
        messages: list[dict[str, str]],
        tools_declaration: list[dict[str, Any]] | None = None,
        *,
        raise_on_failure: bool = True,
    ) -> dict[str, Any]:
        if not self.is_configured():
            if raise_on_failure:
                raise GroqConfigurationError("Groq provider is not configured with API key and model.")
            return {"text": TEMPORARY_UNAVAILABLE_MESSAGE, "tool_calls": []}

        # Build OpenAI-compatible message list: system prompt first, then user/assistant turns.
        groq_messages: list[dict[str, Any]] = []
        if system_instruction:
            groq_messages.append({"role": "system", "content": system_instruction})

        for msg in messages:
            role = "user" if msg.get("role") == "user" else "assistant"
            groq_messages.append({"role": role, "content": msg.get("content", "")})

        # Wrap ToolRegistry.TOOLS_DECLARATION schemas into Groq's function-tool structure.
        tools = None
        if tools_declaration:
            tools = []
            for tool in tools_declaration:
                tools.append(
                    {
                        "type": "function",
                        "function": {
                            "name": tool["name"],
                            "description": tool.get("description", ""),
                            "parameters": tool.get("parameters", {}),
                        },
                    }
                )

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": groq_messages,
            "max_tokens": self.max_tokens,
            "temperature": 0.2,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        try:
            raw_response = self._execute_with_retry(lambda client: client.chat.completions.create(**kwargs))
            return self._normalize_chat_response(raw_response)
        except Exception:
            if raise_on_failure:
                raise
            logger.warning("[AI] Groq chat generation returned a sanitized failure.")
            return {"text": TEMPORARY_UNAVAILABLE_MESSAGE, "tool_calls": []}

    # Represent the tool call and associated result as linked chat-completion messages so Groq can
    # answer from the backend result.
    def generate_with_tool_result(
        self,
        system_instruction: str,
        messages: list[dict[str, str]],
        tool_name: str,
        tool_result: dict[str, Any],
        tool_args: dict[str, Any] | None = None,
        *,
        model_content: Any | None = None,
        raise_on_failure: bool = True,
    ) -> str:
        if not self.is_configured():
            if raise_on_failure:
                raise GroqConfigurationError("Groq provider is not configured with API key and model.")
            return TEMPORARY_UNAVAILABLE_MESSAGE

        groq_messages: list[dict[str, Any]] = []
        if system_instruction:
            groq_messages.append({"role": "system", "content": system_instruction})

        for msg in messages:
            role = "user" if msg.get("role") == "user" else "assistant"
            groq_messages.append({"role": role, "content": msg.get("content", "")})

        # Replay the assistant's tool call and the backend's JSON result with a matching call_id
        # so Groq can synthesize a natural-language answer from the tool output.
        call_id = f"call_{tool_name}"
        groq_messages.append(
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {
                            "name": tool_name,
                            "arguments": json.dumps(tool_args or {}),
                        },
                    }
                ],
            }
        )

        groq_messages.append(
            {
                "role": "tool",
                "tool_call_id": call_id,
                "name": tool_name,
                "content": json.dumps(tool_result),
            }
        )

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": groq_messages,
            "max_tokens": self.max_tokens,
            "temperature": 0.2,
        }

        try:
            raw_response = self._execute_with_retry(lambda client: client.chat.completions.create(**kwargs))
            normalized = self._normalize_chat_response(raw_response)
            return normalized.get("text", "")
        except Exception:
            if raise_on_failure:
                raise
            logger.warning("[AI] Groq tool follow-up returned a sanitized failure.")
            return TEMPORARY_UNAVAILABLE_MESSAGE

    # Stream chat completion tokens, or yield a final tool_calls dict if the model requests tools.
    def stream_chat_response(
        self,
        system_instruction: str,
        messages: list[dict[str, str]],
        tools_declaration: list[dict[str, Any]] | None = None,
        *,
        raise_on_failure: bool = True,
    ) -> Iterator[dict[str, Any]]:
        if not self.is_configured():
            if raise_on_failure:
                raise GroqConfigurationError("Groq provider is not configured with API key and model.")
            yield {"type": "done", "text": TEMPORARY_UNAVAILABLE_MESSAGE, "tool_calls": []}
            return

        groq_messages: list[dict[str, Any]] = []
        if system_instruction:
            groq_messages.append({"role": "system", "content": system_instruction})
        for msg in messages:
            role = "user" if msg.get("role") == "user" else "assistant"
            groq_messages.append({"role": role, "content": msg.get("content", "")})

        tools = None
        if tools_declaration:
            tools = [
                {
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool.get("description", ""),
                        "parameters": tool.get("parameters", {}),
                    },
                }
                for tool in tools_declaration
            ]

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": groq_messages,
            "max_tokens": self.max_tokens,
            "temperature": 0.2,
            "stream": True,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        stream = self._execute_with_retry(lambda client: client.chat.completions.create(**kwargs))
        full_text = ""
        tool_call_buf: dict[int, dict[str, str]] = {}

        for chunk in stream:
            choices = getattr(chunk, "choices", [])
            if not choices:
                continue
            delta = getattr(choices[0], "delta", None)
            if not delta:
                continue
            text_delta = getattr(delta, "content", None)
            if text_delta:
                full_text += text_delta
                yield {"type": "token", "text": text_delta}

            tc_deltas = getattr(delta, "tool_calls", None) or []
            for tc in tc_deltas:
                idx = getattr(tc, "index", 0) or 0
                entry = tool_call_buf.setdefault(idx, {"name": "", "arguments": ""})
                func = getattr(tc, "function", None)
                if func:
                    if getattr(func, "name", None):
                        entry["name"] += func.name
                    if getattr(func, "arguments", None):
                        entry["arguments"] += func.arguments

        normalized_calls: list[dict[str, Any]] = []
        for idx in sorted(tool_call_buf.keys()):
            entry = tool_call_buf[idx]
            args = {}
            if entry["arguments"].strip():
                try:
                    parsed = json.loads(entry["arguments"])
                    if isinstance(parsed, dict):
                        args = parsed
                except Exception:
                    continue
            if entry["name"]:
                normalized_calls.append({"name": entry["name"], "args": args})

        yield {
            "type": "done",
            "text": full_text.strip(),
            "tool_calls": normalized_calls,
        }

    # Stream tool follow-up natural-language response from Groq.
    def stream_with_tool_result(
        self,
        system_instruction: str,
        messages: list[dict[str, str]],
        tool_name: str,
        tool_result: dict[str, Any],
        tool_args: dict[str, Any] | None = None,
        *,
        model_content: Any | None = None,
        raise_on_failure: bool = True,
    ) -> Iterator[dict[str, Any]]:
        if not self.is_configured():
            if raise_on_failure:
                raise GroqConfigurationError("Groq provider is not configured with API key and model.")
            yield {"type": "done", "text": TEMPORARY_UNAVAILABLE_MESSAGE}
            return

        groq_messages: list[dict[str, Any]] = []
        if system_instruction:
            groq_messages.append({"role": "system", "content": system_instruction})
        for msg in messages:
            role = "user" if msg.get("role") == "user" else "assistant"
            groq_messages.append({"role": role, "content": msg.get("content", "")})

        call_id = f"call_{tool_name}"
        groq_messages.append(
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {
                            "name": tool_name,
                            "arguments": json.dumps(tool_args or {}),
                        },
                    }
                ],
            }
        )
        groq_messages.append(
            {
                "role": "tool",
                "tool_call_id": call_id,
                "name": tool_name,
                "content": json.dumps(tool_result),
            }
        )

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": groq_messages,
            "max_tokens": self.max_tokens,
            "temperature": 0.2,
            "stream": True,
        }
        stream = self._execute_with_retry(lambda client: client.chat.completions.create(**kwargs))
        full_text = ""
        for chunk in stream:
            choices = getattr(chunk, "choices", [])
            if not choices:
                continue
            delta = getattr(choices[0], "delta", None)
            if not delta:
                continue
            text_delta = getattr(delta, "content", None)
            if text_delta:
                full_text += text_delta
                yield {"type": "token", "text": text_delta}

        yield {"type": "done", "text": full_text.strip()}

    # Run the SDK call with a bounded retry budget for recoverable failures and expose a normalized
    # provider error to ProviderManager.
    def _execute_with_retry(self, operation: Callable[[Any], Any]) -> Any:
        client = self._get_client()
        max_retries = self.max_retries
        max_backoff = float(getattr(self._settings, "AI_MAX_BACKOFF_SECONDS", 5.0))

        for attempt in range(max_retries + 1):
            try:
                return operation(client)
            except Exception as error:
                status, retry_after = self._extract_error_details(error)

                # 401 / 403 Authentication or authorization failure -> configuration error (non-retryable)
                if status in (401, 403):
                    logger.error("[AI] Groq authentication failed status=%s", status)
                    raise GroqConfigurationError("Groq authentication failed. Please verify API key.") from None

                # 400 / 422 / client request rejection (non-retryable)
                if status in (400, 422):
                    logger.warning("[AI] Groq rejected request status=%s", status)
                    raise GroqRequestError("Groq rejected the request format or parameters.") from None

                # 429 Rate limit or 5xx server errors (retryable)
                is_rate_limit = status == 429
                is_server_error = status in (500, 502, 503, 504) or (status is None)

                if (is_rate_limit or is_server_error) and attempt < max_retries:
                    delay = self._compute_retry_delay(attempt, retry_after, max_backoff)
                    logger.warning(
                        "[AI] Groq request temporary error status=%s retry_in=%.2fs attempt=%d/%d",
                        status,
                        delay,
                        attempt + 1,
                        max_retries,
                    )
                    self._sleep(delay)
                    continue

                logger.error("[AI] Groq request failed after %d attempts status=%s", attempt + 1, status)
                raise GroqUnavailableError("Groq service is temporarily unavailable.") from None

    # Compute capped exponential backoff with jitter, honoring Retry-After when present.
    def _compute_retry_delay(self, attempt: int, retry_after: float | None, max_backoff: float) -> float:
        if retry_after is not None and retry_after > 0:
            return min(retry_after, max_backoff)
        base = min(max_backoff, 0.5 * (2**attempt))
        jitter = self._jitter(0.0, base) if base > 0 else 0.0
        return max(jitter, 0.5)

    # Extract HTTP status code and Retry-After header seconds from a Groq SDK exception.
    @staticmethod
    def _extract_error_details(error: Exception) -> tuple[int | None, float | None]:
        status = getattr(error, "status_code", None)
        if status is None:
            response = getattr(error, "response", None)
            if response is not None:
                status = getattr(response, "status_code", None)

        retry_after: float | None = None
        response = getattr(error, "response", None)
        headers = getattr(response, "headers", None) if response is not None else None
        if headers:
            raw_ra = headers.get("Retry-After") or headers.get("retry-after")
            if raw_ra:
                try:
                    retry_after = float(raw_ra)
                except ValueError:
                    pass
        return status, retry_after

    # Convert Groq chat completion choices into {"text": str, "tool_calls": [...]} for ProviderManager.
    @staticmethod
    def _normalize_chat_response(raw_response: Any) -> dict[str, Any]:
        choices = getattr(raw_response, "choices", [])
        if not choices:
            return {"text": "", "tool_calls": []}

        message = getattr(choices[0], "message", None)
        if not message:
            return {"text": "", "tool_calls": []}

        text = getattr(message, "content", "") or ""
        raw_tool_calls = getattr(message, "tool_calls", []) or []

        normalized_calls: list[dict[str, Any]] = []
        for tc in raw_tool_calls:
            func = getattr(tc, "function", None)
            if not func:
                continue
            name = getattr(func, "name", "")
            args_str = getattr(func, "arguments", "")
            args = {}
            if isinstance(args_str, str) and args_str.strip():
                try:
                    args = json.loads(args_str)
                    if not isinstance(args, dict):
                        args = {}
                except Exception:
                    logger.warning("[AI] Failed to parse tool arguments from Groq as JSON")
                    args = None  # Flag invalid JSON

            if args is None:
                # Invalid arguments: omit tool call and provide graceful fallback text if empty
                continue

            normalized_calls.append({"name": name, "args": args})

        if not text and not normalized_calls and raw_tool_calls:
            text = "I encountered an issue interpreting the tool request parameters. Please try again."

        return {
            "text": text.strip(),
            "tool_calls": normalized_calls,
        }

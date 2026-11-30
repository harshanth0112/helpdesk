from __future__ import annotations

import json
import logging
import random
import time
from typing import Any, Callable, Dict, List, Optional

from app.config import settings
from app.services.chatbot.providers.base_provider import (
    REQUEST_REJECTED_MESSAGE,
    TEMPORARY_UNAVAILABLE_MESSAGE,
    TextGenerationProvider,
)

logger = logging.getLogger(__name__)


class GroqConfigurationError(RuntimeError):
    """Groq API key or model configuration is missing or invalid."""


class GroqUnavailableError(RuntimeError):
    """Groq API is temporarily unavailable, rate limited, or encountered server errors."""


class GroqRequestError(RuntimeError):
    """Groq rejected the request due to malformed payload or client error."""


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

    def __init__(
        self,
        settings_obj: Any = settings,
        client: Optional[Any] = None,
        client_factory: Optional[Callable[..., Any]] = None,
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

    @property
    def api_key(self) -> str:
        return str(getattr(self._settings, "GROQ_API_KEY", "") or "").strip()

    @property
    def model(self) -> str:
        return str(getattr(self._settings, "GROQ_MODEL", "") or "").strip()

    @property
    def timeout_seconds(self) -> float:
        return float(getattr(self._settings, "GROQ_TIMEOUT_SECONDS", 20))

    @property
    def max_retries(self) -> int:
        return max(0, int(getattr(self._settings, "AI_MAX_RETRIES", 2)))

    @property
    def max_tokens(self) -> int:
        return int(getattr(self._settings, "CHATBOT_MAX_OUTPUT_TOKENS", 1024))

    def is_configured(self) -> bool:
        return bool(self.api_key and self.model)

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if self._client_factory is not None:
            return self._client_factory(
                api_key=self.api_key,
                timeout=self.timeout_seconds,
                max_retries=0,
            )
        from groq import Groq

        return Groq(
            api_key=self.api_key,
            timeout=self.timeout_seconds,
            max_retries=0,
        )

    def generate_chat_response(
        self,
        system_instruction: str,
        messages: List[Dict[str, str]],
        tools_declaration: Optional[List[Dict[str, Any]]] = None,
        *,
        raise_on_failure: bool = True,
    ) -> Dict[str, Any]:
        if not self.is_configured():
            if raise_on_failure:
                raise GroqConfigurationError("Groq provider is not configured with API key and model.")
            return {"text": TEMPORARY_UNAVAILABLE_MESSAGE, "tool_calls": []}

        # Format messages for OpenAI/Groq compatible chat completions
        groq_messages: List[Dict[str, Any]] = []
        if system_instruction:
            groq_messages.append({"role": "system", "content": system_instruction})

        for msg in messages:
            role = "user" if msg.get("role") == "user" else "assistant"
            groq_messages.append({"role": role, "content": msg.get("content", "")})

        # Format tools if provided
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

        kwargs: Dict[str, Any] = {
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

    def generate_with_tool_result(
        self,
        system_instruction: str,
        messages: List[Dict[str, str]],
        tool_name: str,
        tool_result: Dict[str, Any],
        tool_args: Optional[Dict[str, Any]] = None,
        *,
        raise_on_failure: bool = True,
    ) -> str:
        if not self.is_configured():
            if raise_on_failure:
                raise GroqConfigurationError("Groq provider is not configured with API key and model.")
            return TEMPORARY_UNAVAILABLE_MESSAGE

        groq_messages: List[Dict[str, Any]] = []
        if system_instruction:
            groq_messages.append({"role": "system", "content": system_instruction})

        for msg in messages:
            role = "user" if msg.get("role") == "user" else "assistant"
            groq_messages.append({"role": role, "content": msg.get("content", "")})

        # Add assistant tool call step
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

        # Add tool response step
        groq_messages.append(
            {
                "role": "tool",
                "tool_call_id": call_id,
                "name": tool_name,
                "content": json.dumps(tool_result),
            }
        )

        kwargs: Dict[str, Any] = {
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

    def _execute_with_retry(self, operation: Callable[[Any], Any]) -> Any:
        client = self._get_client()
        started = self._monotonic()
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

    def _compute_retry_delay(self, attempt: int, retry_after: Optional[float], max_backoff: float) -> float:
        if retry_after is not None and retry_after > 0:
            return min(retry_after, max_backoff)
        base = min(max_backoff, 0.5 * (2**attempt))
        jitter = self._jitter(0.0, base) if base > 0 else 0.0
        return max(jitter, 0.5)

    @staticmethod
    def _extract_error_details(error: Exception) -> tuple[Optional[int], Optional[float]]:
        status = getattr(error, "status_code", None)
        if status is None:
            # Check for response status code
            response = getattr(error, "response", None)
            if response is not None:
                status = getattr(response, "status_code", None)

        retry_after: Optional[float] = None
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

    @staticmethod
    def _normalize_chat_response(raw_response: Any) -> Dict[str, Any]:
        choices = getattr(raw_response, "choices", [])
        if not choices:
            return {"text": "", "tool_calls": []}

        message = getattr(choices[0], "message", None)
        if not message:
            return {"text": "", "tool_calls": []}

        text = getattr(message, "content", "") or ""
        raw_tool_calls = getattr(message, "tool_calls", []) or []

        normalized_calls: List[Dict[str, Any]] = []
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

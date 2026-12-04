# Chooses a generation provider and handles eligible failover. ChatbotService passes instructions,
# history and optional tool data, then receives normalized text or tool requests.

from __future__ import annotations

import logging
import time
from typing import Any, Iterator

from app.config import settings
from app.services.chatbot.gemini_key_manager import (
    GeminiConfigurationError,
    GeminiProjectQuotaError,
    GeminiRateLimitError,
    GeminiRequestError,
    GeminiUnavailableError,
)
from app.services.chatbot.providers.base_provider import (
    REQUEST_REJECTED_MESSAGE,
    TEMPORARY_UNAVAILABLE_MESSAGE,
    TextGenerationProvider,
)

logger = logging.getLogger(__name__)


# Routes generation calls across configured AI providers (Gemini -> Groq failover).
class ProviderManager:
    """Route text generation through the configured provider order.

    Gemini key retry/failover remains inside GeminiKeyManager. This layer only
    switches providers after Gemini is exhausted and keeps one provider for the
    tool-result follow-up when possible.
    """

    # Initialize Gemini and Groq adapters (or injected test doubles) and active provider state.
    def __init__(
        self,
        gemini_provider: TextGenerationProvider | None = None,
        groq_provider: TextGenerationProvider | None = None,
        settings_obj: Any = settings,
    ) -> None:
        if gemini_provider is None:
            from app.services.chatbot.providers.gemini_provider import (
                GeminiTextProvider,
            )

            gemini_provider = GeminiTextProvider()
        if groq_provider is None:
            from app.services.chatbot.providers.groq_provider import GroqTextProvider

            groq_provider = GroqTextProvider(settings_obj=settings_obj)
        self._providers = {"gemini": gemini_provider, "groq": groq_provider}
        self._settings = settings_obj
        self._active_provider: str | None = None

    # Generate an initial reply/tool request and filter returned tool_calls against TOOLS_DECLARATION.
    def generate_chat_response(
        self,
        system_instruction: str,
        messages: list[dict[str, str]],
        tools_declaration: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        result = self._run(
            "generate_chat_response",
            {
                "system_instruction": system_instruction,
                "messages": messages,
                "tools_declaration": tools_declaration,
            },
            expected="mapping",
        )
        if isinstance(result, dict):
            return self._validate_generation_response(result, tools_declaration or [])
        return {"text": TEMPORARY_UNAVAILABLE_MESSAGE, "tool_calls": []}

    # Send tool output back to the active provider (when possible) for the final natural-language reply.
    def generate_with_tool_result(
        self,
        system_instruction: str,
        messages: list[dict[str, str]],
        tool_name: str,
        tool_result: dict[str, Any],
        tool_args: dict[str, Any] | None = None,
        model_content: Any | None = None,
    ) -> str:
        arguments = {
            "system_instruction": system_instruction,
            "messages": messages,
            "tool_name": tool_name,
            "tool_result": tool_result,
            "tool_args": tool_args or {},
        }
        if model_content is not None:
            arguments["model_content"] = model_content
        result = self._run(
            "generate_with_tool_result",
            arguments,
            expected="text",
            prefer_active=True,
        )
        return result if isinstance(result, str) else TEMPORARY_UNAVAILABLE_MESSAGE

    # Stream an initial reply/tool request with automatic failover if no tokens were emitted yet.
    def stream_chat_response(
        self,
        system_instruction: str,
        messages: list[dict[str, str]],
        tools_declaration: list[dict[str, Any]] | None = None,
    ) -> Iterator[dict[str, Any]]:
        arguments = {
            "system_instruction": system_instruction,
            "messages": messages,
            "tools_declaration": tools_declaration,
        }
        yield from self._run_stream(
            "stream_chat_response",
            "generate_chat_response",
            arguments,
            expected="mapping",
            tools_declaration=tools_declaration or [],
        )

    # Stream tool follow-up reply, prioritizing the provider that emitted the tool call.
    def stream_with_tool_result(
        self,
        system_instruction: str,
        messages: list[dict[str, str]],
        tool_name: str,
        tool_result: dict[str, Any],
        tool_args: dict[str, Any] | None = None,
        model_content: Any | None = None,
    ) -> Iterator[dict[str, Any]]:
        arguments = {
            "system_instruction": system_instruction,
            "messages": messages,
            "tool_name": tool_name,
            "tool_result": tool_result,
            "tool_args": tool_args or {},
        }
        if model_content is not None:
            arguments["model_content"] = model_content
        yield from self._run_stream(
            "stream_with_tool_result",
            "generate_with_tool_result",
            arguments,
            expected="text",
            prefer_active=True,
        )

    def _run_stream(
        self,
        stream_method_name: str,
        fallback_method_name: str,
        arguments: dict[str, Any],
        *,
        expected: str,
        prefer_active: bool = False,
        tools_declaration: list[dict[str, Any]] | None = None,
    ) -> Iterator[dict[str, Any]]:
        providers = self._provider_order(prefer_active=prefer_active)
        if not providers:
            fallback_val = self._fallback(expected)
            if expected == "mapping":
                yield {"type": "done", **fallback_val}
            else:
                yield {"type": "done", "text": fallback_val}
            return

        failover_enabled = bool(getattr(self._settings, "AI_FAILOVER_ENABLED", True))
        started = time.monotonic()

        for index, (name, provider) in enumerate(providers):
            if index > 0 and not failover_enabled:
                break
            emitted_any = False
            try:
                stream_fn = getattr(provider, stream_method_name, None)
                if callable(stream_fn):
                    for ev in stream_fn(**arguments, raise_on_failure=True):
                        if ev.get("type") == "token":
                            emitted_any = True
                            yield ev
                        elif ev.get("type") == "done":
                            self._active_provider = name
                            logger.info(
                                "[AI] Provider stream successful provider=%s latency_ms=%.1f",
                                name,
                                (time.monotonic() - started) * 1000,
                            )
                            if expected == "mapping":
                                validated = self._validate_generation_response(
                                    {"text": ev.get("text", ""), "tool_calls": ev.get("tool_calls", []), **({ "_model_content": ev["_model_content"] } if "_model_content" in ev else {})},
                                    tools_declaration or [],
                                )
                                yield {"type": "done", **validated}
                            else:
                                yield {"type": "done", "text": ev.get("text", "")}
                            return
                else:
                    # Provider (e.g. test double) only implements non-streaming method.
                    sync_fn = getattr(provider, fallback_method_name)
                    result = sync_fn(**arguments, raise_on_failure=True)
                    self._active_provider = name
                    if expected == "mapping":
                        validated = self._validate_generation_response(result, tools_declaration or [])
                        if validated["text"]:
                            yield {"type": "token", "text": validated["text"]}
                        yield {"type": "done", **validated}
                    else:
                        text = result if isinstance(result, str) else ""
                        if text:
                            yield {"type": "token", "text": text}
                        yield {"type": "done", "text": text}
                    return
            except GeminiRateLimitError:
                raise
            except GeminiRequestError:
                fallback_val = self._fallback(expected, rejected=True)
                if expected == "mapping":
                    yield {"type": "done", **fallback_val}
                else:
                    yield {"type": "done", "text": fallback_val}
                return
            except Exception:
                if emitted_any:
                    logger.warning("[AI] Provider stream interrupted mid-flight provider=%s", name)
                    return
                logger.warning("[AI] Provider stream failed before first token provider=%s", name)

        fallback_val = self._fallback(expected)
        if expected == "mapping":
            yield {"type": "done", **fallback_val}
        else:
            yield {"type": "done", "text": fallback_val}

    # Build an ordered list of configured adapters. A follow-up can prioritize the provider that
    # handled initial generation.
    def _provider_order(self, *, prefer_active: bool = False) -> list[tuple[str, TextGenerationProvider]]:
        configured = {
            name: provider
            for name, provider in self._providers.items()
            if provider.is_configured()
            and (name != "groq" or bool(getattr(self._settings, "GROQ_FALLBACK_ENABLED", True)))
        }
        raw_priority = str(getattr(self._settings, "AI_PROVIDER_PRIORITY", "gemini,groq"))
        priority = [item.strip().lower() for item in raw_priority.split(",") if item.strip()]
        names = [name for name in priority if name in configured]
        names.extend(name for name in ("gemini", "groq") if name in configured and name not in names)
        if prefer_active and self._active_provider in names:
            names.remove(self._active_provider)
            names.insert(0, self._active_provider)
        return [(name, configured[name]) for name in names]

    # Execute the provider call in priority order, failing over to the next configured provider
    # (e.g., Gemini -> Groq) only on quota, configuration, or transient errors.
    def _run(
        self,
        method_name: str,
        arguments: dict[str, Any],
        *,
        expected: str,
        prefer_active: bool = False,
    ) -> Any:
        providers = self._provider_order(prefer_active=prefer_active)
        if not providers:
            logger.warning("[AI] No text provider is configured")
            return self._fallback(expected)

        failover_enabled = bool(getattr(self._settings, "AI_FAILOVER_ENABLED", True))
        started = time.monotonic()
        last_provider: str | None = None

        for index, (name, provider) in enumerate(providers):
            if index > 0 and not failover_enabled:
                break
            if last_provider and last_provider != name:
                logger.warning(
                    "[AI] Provider switching: %s -> %s failure_category=%s",
                    last_provider,
                    name,
                    "temporary_failure",
                )
            try:
                method = getattr(provider, method_name)
                result = method(**arguments, raise_on_failure=True)
                if not self._valid_result(result, expected):
                    logger.error("[AI] Provider response validation failed provider=%s", name)
                    return self._fallback(expected)
                self._active_provider = name
                logger.info(
                    "[AI] Provider generation successful provider=%s latency_ms=%.1f",
                    name,
                    (time.monotonic() - started) * 1000,
                )
                return result
            except GeminiRateLimitError:
                # Application budgets are shared policy, not a reason to spend at another provider.
                raise
            except GeminiRequestError:
                logger.warning("[AI] Provider rejected request provider=%s category=invalid_request", name)
                return self._fallback(expected, rejected=True)
            except (GeminiProjectQuotaError, GeminiConfigurationError, GeminiUnavailableError) as error:
                last_provider = name
                category = "project_quota" if isinstance(error, GeminiProjectQuotaError) else "temporary_or_configuration"
                logger.warning("[AI] Provider exhausted provider=%s failure_category=%s", name, category)
            except Exception:
                last_provider = name
                logger.warning("[AI] Provider failed provider=%s failure_category=provider_error", name)

        logger.error("[AI] All configured text providers failed")
        return self._fallback(expected)

    # Verify the provider returned the expected string or {text, tool_calls} mapping shape.
    @staticmethod
    def _valid_result(result: Any, expected: str) -> bool:
        if expected == "text":
            return isinstance(result, str)
        if not isinstance(result, dict) or not isinstance(result.get("text"), str):
            return False
        return isinstance(result.get("tool_calls", []), list)

    # Drop any tool_calls whose name is not in TOOLS_DECLARATION or whose args is not a dict.
    @staticmethod
    def _validate_generation_response(
        result: dict[str, Any],
        tools_declaration: list[dict[str, Any]],
    ) -> dict[str, Any]:
        allowed_names = {
            item.get("name")
            for item in tools_declaration
            if isinstance(item, dict) and isinstance(item.get("name"), str)
        }
        validated_calls: list[dict[str, Any]] = []
        for call in result.get("tool_calls", []):
            if not isinstance(call, dict):
                continue
            name = call.get("name")
            args = call.get("args", {})
            if name not in allowed_names or not isinstance(args, dict):
                logger.warning("[AI] Dropped invalid tool request provider_response=invalid_tool_call")
                continue
            validated_calls.append({"name": name, "args": args})
        validated = {"text": result["text"], "tool_calls": validated_calls}
        # Gemini may require the original model content (including its
        # thought signature) when submitting tool results. Preserve it through
        # validation so the active provider can replay the signed response.
        if "_model_content" in result:
            validated["_model_content"] = result["_model_content"]
        return validated

    # Return a safe user-facing fallback message when all providers fail or reject the request.
    @staticmethod
    def _fallback(expected: str, rejected: bool = False) -> Any:
        message = REQUEST_REJECTED_MESSAGE if rejected else TEMPORARY_UNAVAILABLE_MESSAGE
        return message if expected == "text" else {"text": message, "tool_calls": []}

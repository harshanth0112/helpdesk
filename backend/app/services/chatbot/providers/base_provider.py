# Defines the generation and tool-result contracts shared by GeminiProvider, GroqProvider and
# ProviderManager, and the fallback messages returned by those adapters.

from __future__ import annotations

from typing import Any, Protocol


# ProviderManager depends on this interface so the service can pass the same history and tool data to
# either adapter.
class TextGenerationProvider(Protocol):
    name: str

    # Return True when the provider has the credentials/model config required to serve requests.
    def is_configured(self) -> bool: ...

    # Send system prompt, chat history, and tool schemas; return normalized text and tool_calls.
    def generate_chat_response(
        self,
        system_instruction: str,
        messages: list[dict[str, str]],
        tools_declaration: list[dict[str, Any]] | None = None,
        *,
        raise_on_failure: bool = True,
    ) -> dict[str, Any]: ...

    # Send backend tool output back to the model and return the final user-facing reply string.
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
    ) -> str: ...


TEMPORARY_UNAVAILABLE_MESSAGE = (
    "The AI assistant is temporarily unavailable. Please try again shortly."
)
REQUEST_REJECTED_MESSAGE = (
    "The AI service could not process this request. Please revise it or contact support."
)

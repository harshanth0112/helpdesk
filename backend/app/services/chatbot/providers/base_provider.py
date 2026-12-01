from __future__ import annotations

from typing import Any, Protocol


class TextGenerationProvider(Protocol):
    name: str

    def is_configured(self) -> bool: ...

    def generate_chat_response(
        self,
        system_instruction: str,
        messages: list[dict[str, str]],
        tools_declaration: list[dict[str, Any]] | None = None,
        *,
        raise_on_failure: bool = True,
    ) -> dict[str, Any]: ...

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

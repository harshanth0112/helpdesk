from __future__ import annotations

from typing import Any, Dict, List, Optional, Protocol


class TextGenerationProvider(Protocol):
    name: str

    def is_configured(self) -> bool: ...

    def generate_chat_response(
        self,
        system_instruction: str,
        messages: List[Dict[str, str]],
        tools_declaration: Optional[List[Dict[str, Any]]] = None,
        *,
        raise_on_failure: bool = True,
    ) -> Dict[str, Any]: ...

    def generate_with_tool_result(
        self,
        system_instruction: str,
        messages: List[Dict[str, str]],
        tool_name: str,
        tool_result: Dict[str, Any],
        tool_args: Optional[Dict[str, Any]] = None,
        *,
        raise_on_failure: bool = True,
    ) -> str: ...


TEMPORARY_UNAVAILABLE_MESSAGE = (
    "The AI assistant is temporarily unavailable. Please try again shortly."
)
REQUEST_REJECTED_MESSAGE = (
    "The AI service could not process this request. Please revise it or contact support."
)

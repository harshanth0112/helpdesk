# Translates chatbot input into Gemini generation requests through gemini_key_manager.py and normalizes
# replies for ProviderManager, preserving model content for a tool follow-up.

from __future__ import annotations

import logging
from typing import Any, Iterator

from app.config import settings
from app.services.chatbot.gemini_key_manager import (
    ConfiguredGeminiKey,
    GeminiKeyManager,
    GeminiRateLimitError,
    gemini_key_manager,
)
from app.services.chatbot.providers.base_provider import (
    TEMPORARY_UNAVAILABLE_MESSAGE,
    TextGenerationProvider,
)
from google import genai
from google.genai import types

logger = logging.getLogger(__name__)


# Gemini SDK adapter implementing TextGenerationProvider with multi-key failover.
class GeminiTextProvider(TextGenerationProvider):
    """
    Gemini text-generation provider using google-genai SDK and multi-key GeminiKeyManager.
    Supports chat generation, tool/function calling declarations, and tool result follow-ups.
    """

    name = "gemini"

    # Configure GeminiKeyManager (override, injected, or global) and model/timeout settings.
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        key_manager: GeminiKeyManager | None = None,
        settings_obj: Any = settings,
    ) -> None:
        self._settings = settings_obj
        if api_key:
            self.key_manager = GeminiKeyManager(
                settings_obj=settings_obj,
                keys=[("KEY_OVERRIDE", api_key)],
            )
        elif key_manager is not None:
            self.key_manager = key_manager
        else:
            self.key_manager = gemini_key_manager

        self.model = model or getattr(settings_obj, "GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.timeout = getattr(settings_obj, "GEMINI_TIMEOUT_SECONDS", 20)
        self.max_tokens = getattr(settings_obj, "CHATBOT_MAX_OUTPUT_TOKENS", 1024)

    # Return True if at least one usable Gemini API key is configured.
    def is_configured(self) -> bool:
        return bool(self.key_manager.configured_key_count)

    # Retrieve or lazily construct a cached google.genai.Client for a ConfiguredGeminiKey.
    def _client_for_key(self, key: ConfiguredGeminiKey) -> Any:
        return self.key_manager.get_client(
            key,
            lambda: genai.Client(
                api_key=key.api_key,
                http_options=types.HttpOptions(timeout=int(self.timeout * 1000)),
            ),
        )

    # Call Gemini generate_content with system prompt, history, and tool declarations.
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
                from app.services.chatbot.gemini_key_manager import (
                    GeminiConfigurationError,
                )

                raise GeminiConfigurationError("Gemini is not configured with a usable API key.")
            return {"text": TEMPORARY_UNAVAILABLE_MESSAGE, "tool_calls": []}

        # Convert internal chat history ("user"/"assistant") into Gemini Content objects
        contents: list[types.Content] = []
        for msg in messages:
            role = "user" if msg.get("role") == "user" else "model"
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=msg.get("content", ""))],
                )
            )

        # Convert ToolRegistry.TOOLS_DECLARATION schemas into Gemini FunctionDeclaration objects
        function_declarations = []
        if tools_declaration:
            for tool in tools_declaration:
                function_declarations.append(
                    types.FunctionDeclaration(
                        name=tool["name"],
                        description=tool.get("description", ""),
                        parameters=tool.get("parameters"),
                    )
                )

        gemini_tools = (
            [types.Tool(function_declarations=function_declarations)]
            if function_declarations
            else None
        )

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            max_output_tokens=self.max_tokens or 1024,
            temperature=0.2,
            tools=gemini_tools,
        )

        try:
            # Delegate execution to GeminiKeyManager for rate-limiting, retries, and key failover
            response = self.key_manager.execute(
                "chat_generation",
                lambda key: self._client_for_key(key).models.generate_content(
                    model=self.model,
                    contents=contents,
                    config=config,
                ),
            )

            # Extract any plain-text reply and/or requested function calls from the first candidate
            response_text = ""
            tool_calls = []
            model_content = None

            if response.candidates and len(response.candidates) > 0:
                first_cand = response.candidates[0]
                if first_cand.content and first_cand.content.parts:
                    for part in first_cand.content.parts:
                        if part.text:
                            response_text += part.text
                        if part.function_call:
                            tool_calls.append(
                                {
                                    "name": part.function_call.name,
                                    "args": (
                                        dict(part.function_call.args)
                                        if part.function_call.args
                                        else {}
                                    ),
                                }
                            )
                    # Preserve the raw candidate content (includes thought_signature)
                    # so the follow-up request can replay it verbatim.
                    if tool_calls:
                        model_content = first_cand.content

            result: dict[str, Any] = {
                "text": response_text.strip(),
                "tool_calls": tool_calls,
            }
            if model_content is not None:
                result["_model_content"] = model_content
            return result

        except GeminiRateLimitError:
            raise
        except Exception:
            if raise_on_failure:
                raise
            logger.warning("[AI] Gemini chat generation returned a sanitized failure.")
            return {"text": TEMPORARY_UNAVAILABLE_MESSAGE, "tool_calls": []}

    # Replay the model's function call and backend tool_result to generate the final text reply.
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
                from app.services.chatbot.gemini_key_manager import (
                    GeminiConfigurationError,
                )

                raise GeminiConfigurationError("Gemini is not configured with a usable API key.")
            return TEMPORARY_UNAVAILABLE_MESSAGE

        contents: list[types.Content] = []
        for msg in messages:
            role = "user" if msg.get("role") == "user" else "model"
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=msg.get("content", ""))],
                )
            )

        # Use the original candidate content (with thought_signature) when
        # available.  Newer Gemini models reject synthetic function-call parts
        # that lack the thought_signature the model emitted.
        if model_content is not None:
            contents.append(model_content)
        else:
            contents.append(
                types.Content(
                    role="model",
                    parts=[
                        types.Part.from_function_call(
                            name=tool_name,
                            args=tool_args or {},
                        )
                    ],
                )
            )

        contents.append(
            types.Content(
                role="user",
                parts=[
                    types.Part.from_function_response(
                        name=tool_name,
                        response={"result": tool_result},
                    )
                ],
            )
        )

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            max_output_tokens=self.max_tokens or 1024,
            temperature=0.2,
        )

        try:
            response = self.key_manager.execute(
                "chat_tool_followup",
                lambda key: self._client_for_key(key).models.generate_content(
                    model=self.model,
                    contents=contents,
                    config=config,
                ),
            )
            return response.text.strip() if response.text else ""
        except GeminiRateLimitError:
            raise
        except Exception:
            if raise_on_failure:
                raise
            logger.warning("[AI] Gemini tool follow-up returned a sanitized failure.")
            return TEMPORARY_UNAVAILABLE_MESSAGE

    # Stream chat response chunks using Gemini generate_content_stream for low TTFT.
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
                from app.services.chatbot.gemini_key_manager import (
                    GeminiConfigurationError,
                )
                raise GeminiConfigurationError("Gemini is not configured with a usable API key.")
            yield {"type": "done", "text": TEMPORARY_UNAVAILABLE_MESSAGE, "tool_calls": []}
            return

        contents = [
            types.Content(
                role="user" if msg.get("role") == "user" else "model",
                parts=[types.Part.from_text(text=msg.get("content", ""))],
            )
            for msg in messages
        ]

        function_declarations = []
        if tools_declaration:
            for tool in tools_declaration:
                function_declarations.append(
                    types.FunctionDeclaration(
                        name=tool["name"],
                        description=tool.get("description", ""),
                        parameters=tool.get("parameters"),
                    )
                )

        gemini_tools = (
            [types.Tool(function_declarations=function_declarations)]
            if function_declarations
            else None
        )

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            max_output_tokens=self.max_tokens or 1024,
            temperature=0.2,
            tools=gemini_tools,
        )

        response_text = ""
        tool_calls: list[dict[str, Any]] = []
        model_content = None

        stream = self.key_manager.execute(
            "chat_generation_stream",
            lambda key: self._client_for_key(key).models.generate_content_stream(
                model=self.model,
                contents=contents,
                config=config,
            ),
        )
        for chunk in stream:
            if not getattr(chunk, "candidates", None):
                continue
            first_cand = chunk.candidates[0]
            if not (first_cand.content and first_cand.content.parts):
                continue
            for part in first_cand.content.parts:
                if part.text:
                    response_text += part.text
                    yield {"type": "token", "text": part.text}
                if part.function_call:
                    tool_calls.append(
                        {
                            "name": part.function_call.name,
                            "args": (
                                dict(part.function_call.args)
                                if part.function_call.args
                                else {}
                            ),
                        }
                    )
                    model_content = first_cand.content

        result: dict[str, Any] = {
            "type": "done",
            "text": response_text.strip(),
            "tool_calls": tool_calls,
        }
        if model_content is not None:
            result["_model_content"] = model_content
        yield result

    # Stream tool follow-up natural-language reply using Gemini generate_content_stream.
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
                from app.services.chatbot.gemini_key_manager import (
                    GeminiConfigurationError,
                )
                raise GeminiConfigurationError("Gemini is not configured with a usable API key.")
            yield {"type": "done", "text": TEMPORARY_UNAVAILABLE_MESSAGE}
            return

        contents = [
            types.Content(
                role="user" if msg.get("role") == "user" else "model",
                parts=[types.Part.from_text(text=msg.get("content", ""))],
            )
            for msg in messages
        ]
        if model_content is not None:
            contents.append(model_content)
        else:
            contents.append(
                types.Content(
                    role="model",
                    parts=[
                        types.Part.from_function_call(
                            name=tool_name,
                            args=tool_args or {},
                        )
                    ],
                )
            )
        contents.append(
            types.Content(
                role="user",
                parts=[
                    types.Part.from_function_response(
                        name=tool_name,
                        response={"result": tool_result},
                    )
                ],
            )
        )

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            max_output_tokens=self.max_tokens or 1024,
            temperature=0.2,
        )

        response_text = ""
        stream = self.key_manager.execute(
            "chat_tool_followup_stream",
            lambda key: self._client_for_key(key).models.generate_content_stream(
                model=self.model,
                contents=contents,
                config=config,
            ),
        )
        for chunk in stream:
            if getattr(chunk, "text", None):
                response_text += chunk.text
                yield {"type": "token", "text": chunk.text}

        yield {"type": "done", "text": response_text.strip()}

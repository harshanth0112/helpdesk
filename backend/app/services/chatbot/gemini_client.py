import logging
from typing import List, Dict, Any, Optional
from google import genai
from google.genai import types

from app.config import settings
from app.services.chatbot.gemini_key_manager import (
    ConfiguredGeminiKey,
    GeminiConfigurationError,
    GeminiKeyManager,
    GeminiRequestError,
    GeminiRateLimitError,
    GeminiUnavailableError,
    gemini_key_manager,
)
from app.services.chatbot.providers.gemini_provider import GeminiTextProvider

logger = logging.getLogger(__name__)


class GeminiProvider:
    """
    Encapsulated Google Gemini client using the official `google-genai` Python SDK.
    Follows modern SDK patterns, supports tools/function calling, configurable timeouts,
    token limits, and safe error handling.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        key_manager: GeminiKeyManager = gemini_key_manager,
    ):
        self.key_manager = (
            GeminiKeyManager(
                keys=[("KEY_OVERRIDE", api_key)],
            )
            if api_key
            else key_manager
        )
        self.model = model or settings.GEMINI_MODEL
        self.timeout = settings.GEMINI_TIMEOUT_SECONDS
        self.max_tokens = settings.CHATBOT_MAX_OUTPUT_TOKENS

    def is_configured(self) -> bool:
        return bool(self.key_manager.configured_key_count)

    def _client_for_key(self, key: ConfiguredGeminiKey):
        return self.key_manager.get_client(
            key,
            lambda: genai.Client(
                api_key=key.api_key,
                http_options=types.HttpOptions(timeout=int(self.timeout * 1000)),
            ),
        )

    @staticmethod
    def _unavailable_text(error: Exception) -> str:
        if isinstance(error, GeminiConfigurationError):
            return "The AI service is not configured correctly. Please contact your administrator."
        if isinstance(error, GeminiRequestError):
            return "The AI service could not process this request. Please revise it or contact support."
        return "The AI assistant is temporarily unavailable. Please try again shortly."

    def generate_chat_response(
        self,
        system_instruction: str,
        messages: List[Dict[str, str]],
        tools_declaration: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Sends conversation history to Gemini with tool definitions.
        Returns:
            {
                "text": str,
                "tool_calls": List[{"name": str, "args": dict}]
            }
        """
        if not self.is_configured():
            return {
                "text": "The AI service is currently unavailable. Please contact your administrator.",
                "tool_calls": []
            }

        # Convert conversation messages into Gemini Content objects
        contents = []
        for msg in messages:
            role = "user" if msg["role"] == "user" else "model"
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=msg["content"])]
                )
            )

        # Build tools config
        function_declarations = []
        if tools_declaration:
            for tool in tools_declaration:
                function_declarations.append(
                    types.FunctionDeclaration(
                        name=tool["name"],
                        description=tool["description"],
                        parameters=tool.get("parameters")
                    )
                )

        gemini_tools = [types.Tool(function_declarations=function_declarations)] if function_declarations else None

        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            max_output_tokens=self.max_tokens or 1024,
            temperature=0.2,  # Low temperature for strict factual IT support
            tools=gemini_tools,
        )

        try:
            response = self.key_manager.execute(
                "chat_generation",
                lambda key: self._client_for_key(key).models.generate_content(
                    model=self.model,
                    contents=contents,
                    config=config,
                ),
            )

            response_text = ""
            tool_calls = []

            if response.candidates and len(response.candidates) > 0:
                first_cand = response.candidates[0]
                if first_cand.content and first_cand.content.parts:
                    for part in first_cand.content.parts:
                        if part.text:
                            response_text += part.text
                        if part.function_call:
                            tool_calls.append({
                                "name": part.function_call.name,
                                "args": dict(part.function_call.args) if part.function_call.args else {}
                            })

            return {
                "text": response_text.strip(),
                "tool_calls": tool_calls
            }

        except GeminiRateLimitError:
            raise
        except Exception as e:
            logger.warning("Gemini chat generation returned a sanitized failure.")
            return {
                "text": self._unavailable_text(e),
                "tool_calls": []
            }

    def generate_with_tool_result(
        self,
        system_instruction: str,
        messages: List[Dict[str, str]],
        tool_name: str,
        tool_result: Dict[str, Any]
    ) -> str:
        """
        Follows up after tool execution to produce a natural user response grounded in tool output.
        """
        if not self.is_configured():
            return "AI service is currently unavailable."

        contents = []
        for msg in messages:
            role = "user" if msg["role"] == "user" else "model"
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=msg["content"])]
                )
            )

        # Add function call representation from model
        contents.append(
            types.Content(
                role="model",
                parts=[
                    types.Part.from_function_call(
                        name=tool_name,
                        args={}
                    )
                ]
            )
        )

        # Add function response part
        contents.append(
            types.Content(
                role="user",
                parts=[
                    types.Part.from_function_response(
                        name=tool_name,
                        response={"result": tool_result}
                    )
                ]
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
        except Exception as e:
            logger.warning("Gemini tool follow-up returned a sanitized failure.")
            return "I retrieved the requested information from the system, but encountered an issue formatting the response. Please check the details above or try again."

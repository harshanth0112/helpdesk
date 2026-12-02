# Chat generation adapters and common provider types. ProviderManager coordinates Gemini and Groq
# behind the service-facing interface.

"""AI text-generation providers with controlled server-side failover."""

from app.services.chatbot.providers.base_provider import (
    REQUEST_REJECTED_MESSAGE,
    TEMPORARY_UNAVAILABLE_MESSAGE,
    TextGenerationProvider,
)
from app.services.chatbot.providers.gemini_provider import GeminiTextProvider
from app.services.chatbot.providers.groq_provider import (
    GroqConfigurationError,
    GroqRequestError,
    GroqTextProvider,
    GroqUnavailableError,
)
from app.services.chatbot.providers.provider_manager import ProviderManager

__all__ = [
    "REQUEST_REJECTED_MESSAGE",
    "TEMPORARY_UNAVAILABLE_MESSAGE",
    "GeminiTextProvider",
    "GroqConfigurationError",
    "GroqRequestError",
    "GroqTextProvider",
    "GroqUnavailableError",
    "ProviderManager",
    "TextGenerationProvider",
]


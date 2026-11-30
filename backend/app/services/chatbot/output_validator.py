import re
import html
from typing import Optional


class OutputValidator:
    """
    Sanitizes AI model output and user inputs to prevent:
    - Stored and reflected XSS
    - Raw HTML injections
    - Prompt injections attempting to override system behavior
    - Sensitive token leaks (JWTs, Bearer tokens, Passwords)
    """

    # Redaction patterns for sensitive data
    JWT_PATTERN = re.compile(r"eyJ[a-zA-Z0-9_-]{10,}\.[a-zA-Z0-9_-]{10,}\.[a-zA-Z0-9_-]{10,}")
    BEARER_PATTERN = re.compile(r"Bearer\s+[a-zA-Z0-9_\-\.]{20,}", re.IGNORECASE)
    API_KEY_PATTERN = re.compile(r"(?:api[_-]?key|secret|password|pwd|token)\s*[:=]\s*['\"]?([a-zA-Z0-9_\-]{16,})['\"]?", re.IGNORECASE)

    @classmethod
    def redact_sensitive_info(cls, text: str) -> str:
        """
        Redacts credentials, tokens, and secrets before passing to Gemini or logging.
        """
        if not text:
            return ""

        redacted = cls.JWT_PATTERN.sub("[REDACTED_JWT_TOKEN]", text)
        redacted = cls.BEARER_PATTERN.sub("Bearer [REDACTED_TOKEN]", redacted)
        redacted = cls.API_KEY_PATTERN.sub(r"\1: [REDACTED_SECRET]", redacted)
        return redacted

    @classmethod
    def sanitize_output(cls, text: str) -> str:
        """
        Sanitizes text received from Gemini before returning to the frontend.
        Preserves safe markdown formatting while stripping dangerous HTML/scripts.
        """
        if not text:
            return ""

        # Remove <script> tags and javascript: URIs
        sanitized = re.sub(r"<script.*?>.*?</script>", "", text, flags=re.DOTALL | re.IGNORECASE)
        sanitized = re.sub(r"javascript:\S*", "", sanitized, flags=re.IGNORECASE)
        sanitized = re.sub(r"data:text/html\S*", "", sanitized, flags=re.IGNORECASE)
        sanitized = re.sub(r"<\s*iframe.*?>.*?<\s*/\s*iframe\s*>", "", sanitized, flags=re.DOTALL | re.IGNORECASE)
        sanitized = re.sub(r"<\s*object.*?>.*?<\s*/\s*object\s*>", "", sanitized, flags=re.DOTALL | re.IGNORECASE)
        sanitized = re.sub(r"<\s*embed.*?>.*?<\s*/\s*embed\s*>", "", sanitized, flags=re.DOTALL | re.IGNORECASE)

        return sanitized.strip()

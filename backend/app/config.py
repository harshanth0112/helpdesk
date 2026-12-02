# Shared settings for FastAPI, SQLAlchemy, mail and the AI adapters. Pydantic reads runtime
# configuration and validates production secrets before consumers initialize.

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_DB_PASSWORD = "helpdesk_secure_pass_phase2"
DEV_JWT_SECRET_KEY = "change-this-to-a-long-random-secret-min-32-chars-dev-only"


# Central Pydantic settings object loaded from environment variables and .env.
class Settings(BaseSettings):
    PROJECT_NAME: str = "Smart IT Helpdesk Management System"
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    ALLOWED_ORIGINS: list[str] | str = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Database Settings (used only when DATABASE_URL is not set)
    DB_HOST: str = "127.0.0.1"
    DB_PORT: int = 5432
    DB_NAME: str = "smart_helpdesk"
    DB_USER: str = "helpdesk_app"
    DB_PASSWORD: str = DEV_DB_PASSWORD
    DB_SSLMODE: str = "prefer"
    DATABASE_URL: str | None = None

    # JWT Authentication
    JWT_SECRET_KEY: str = DEV_JWT_SECRET_KEY
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Password Reset
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = 30

    # Frontend URL for email links
    FRONTEND_URL: str = "http://localhost:5173"

    # n8n Email Automation
    N8N_EMAIL_WEBHOOK_URL: str = ""
    N8N_EMAIL_WEBHOOK_SECRET: str = ""
    EMAIL_SENDER_NAME: str = "Smart IT Helpdesk"
    EMAIL_TIMEOUT_SECONDS: int = 10

    # Gemini & Chatbot Configuration
    GEMINI_API_KEY: str = ""
    GEMINI_API_KEY_1: str = ""
    GEMINI_API_KEY_2: str = ""
    GEMINI_API_KEY_3: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-2"
    GEMINI_EMBEDDING_DIMENSIONS: int = 768
    GEMINI_TIMEOUT_SECONDS: int = 20
    GEMINI_MAX_RETRIES_PER_KEY: int = 2
    GEMINI_FAILOVER_ENABLED: bool = True
    GEMINI_MAX_REQUESTS_PER_MINUTE: int = 120
    GEMINI_MAX_BACKOFF_SECONDS: float = 5.0

    # Groq fallback
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    GROQ_FALLBACK_ENABLED: bool = True
    GROQ_TIMEOUT_SECONDS: int = 20

    # General AI provider settings
    AI_PROVIDER_PRIORITY: str = "gemini,groq"
    AI_MAX_RETRIES: int = 2
    AI_FAILOVER_ENABLED: bool = True
    AI_MAX_BACKOFF_SECONDS: float = 5.0

    CHATBOT_ENABLED: bool = True
    CHATBOT_MAX_MESSAGE_LENGTH: int = 2000
    CHATBOT_MAX_HISTORY_MESSAGES: int = 10
    CHATBOT_MAX_OUTPUT_TOKENS: int = 1024
    CHATBOT_RETENTION_DAYS: int = 7
    CHATBOT_RATE_LIMIT_USER: str = "20/minute"

    # Hybrid RAG Configuration
    CHATBOT_BM25_TOP_K: int = 10          # Candidates from BM25 for RRF
    CHATBOT_VECTOR_TOP_K: int = 10         # Candidates from vector search for RRF
    CHATBOT_FINAL_TOP_K: int = 3           # Final chunks passed to Gemini after RRF
    CHATBOT_VECTOR_SIMILARITY_THRESHOLD: float = 0.5   # Cosine similarity threshold (0-1)
    CHATBOT_RRF_K: int = 60               # RRF parameter k: score = 1/(k + rank)
    CHATBOT_CHUNK_SIZE: int = 500         # Max tokens/chars per chunk
    CHATBOT_CHUNK_OVERLAP: int = 50       # Overlap between consecutive chunks
    CHATBOT_KNOWLEDGE_BASE_ENABLED: bool = True

    # Normalize string environment values (e.g. "release", "false") into a boolean DEBUG flag.
    @field_validator("DEBUG", mode="before")
    def parse_debug(cls, v):
        if isinstance(v, str):
            val = v.strip().lower()
            if val in ("release", "prod", "production", "false", "0", "no", "off"):
                return False
            if val in ("debug", "dev", "development", "true", "1", "yes", "on"):
                return True
        return v

    # Parse comma-separated ALLOWED_ORIGINS env strings into a clean list for CORSMiddleware.
    @field_validator("ALLOWED_ORIGINS", mode="before")
    def parse_allowed_origins(cls, v):
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v

    # Block startup in production if default dev secrets or missing DB credentials are used.
    @model_validator(mode="after")
    def validate_production_secrets(self):
        # Skip strict secret checks during local development
        if not self.is_production:
            return self

        # In production, refuse to boot with the default dev JWT key or a short key
        if self.JWT_SECRET_KEY == DEV_JWT_SECRET_KEY or len(self.JWT_SECRET_KEY) < 32:
            raise ValueError("Production requires a non-default JWT_SECRET_KEY of at least 32 characters.")

        # In production, require either DATABASE_URL or a non-default DB password
        if not self.DATABASE_URL and (
            not self.DB_PASSWORD or self.DB_PASSWORD == DEV_DB_PASSWORD
        ):
            raise ValueError("Production requires DATABASE_URL or a non-default DB_PASSWORD.")

        return self

    # Normalize DATABASE_URL to postgresql+psycopg:// for SQLAlchemy (db/session.py) and Alembic.
    @property
    def sync_database_url(self) -> str:
        """
        Return a SQLAlchemy-compatible connection URL for psycopg (v3).

        Railway and some other providers emit  postgres://  (without '+psycopg' and
        sometimes with the legacy  postgres  scheme).  Normalise both so the driver
        always receives  postgresql+psycopg://  regardless of source.
        """
        raw = self.DATABASE_URL
        if raw:
            # 1. postgres:// → postgresql://  (legacy scheme emitted by some providers)
            if raw.startswith("postgres://"):
                raw = "postgresql" + raw[len("postgres"):]
            # 2. postgresql:// → postgresql+psycopg://  (add psycopg3 dialect)
            if raw.startswith("postgresql://"):
                raw = "postgresql+psycopg" + raw[len("postgresql"):]
            return raw
        # Fall back to individual host/port/name settings (local dev only)
        return (
            f"postgresql+psycopg://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )

    # True when ENVIRONMENT is set to "production"; gates docs, logging, and secret checks.
    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()

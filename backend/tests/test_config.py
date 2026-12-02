# Constructs settings for representative production configurations and checks required credentials
# without changing the deployed environment.

import pytest
from app.config import DEV_DB_PASSWORD, DEV_JWT_SECRET_KEY, Settings


def test_production_settings_reject_default_jwt_secret():
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            DATABASE_URL="postgresql://example.invalid/database",
            JWT_SECRET_KEY=DEV_JWT_SECRET_KEY,
        )


def test_production_settings_reject_default_database_password():
    with pytest.raises(ValueError, match="DB_PASSWORD"):
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            DATABASE_URL=None,
            JWT_SECRET_KEY="a" * 64,
            DB_PASSWORD=DEV_DB_PASSWORD,
        )


def test_production_settings_accept_configured_secrets():
    settings = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        DATABASE_URL="postgresql://example.invalid/database",
        JWT_SECRET_KEY="a" * 64,
    )

    assert settings.is_production

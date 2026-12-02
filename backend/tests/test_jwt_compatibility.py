# Checks that access tokens issued under the expected algorithm remain readable and that verification
# follows the configured algorithm.

import jwt
import pytest
from app.config import settings
from app.core.security import decode_jwt_token, generate_jwt_access_token

LEGACY_KEY = "legacy-fixture-key-for-compatibility-tests"
# Issued by python-jose 3.5.0 using the test key and configured HS256.
LEGACY_TOKEN = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
    "eyJzdWIiOiI0MiIsInJvbGUiOiJlbXBsb3llZSIsImlhdCI6MTcwMDAwMDAwMCwiZXhwIjo0MTAyNDQ0ODAwfQ."
    "5MM3zey959TTMIWjPX_Ptw50ILMyxVB9aJiD0mv9jGE"
)


def test_existing_access_token_remains_valid(monkeypatch):
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", LEGACY_KEY)
    monkeypatch.setattr(settings, "JWT_ALGORITHM", "HS256")

    assert decode_jwt_token(LEGACY_TOKEN) == {
        "sub": "42",
        "role": "employee",
        "iat": 1700000000,
        "exp": 4102444800,
    }


def test_access_token_uses_only_configured_algorithm(monkeypatch):
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", LEGACY_KEY * 2)
    monkeypatch.setattr(settings, "JWT_ALGORITHM", "HS384")
    token = generate_jwt_access_token({"sub": "42"})
    assert decode_jwt_token(token)["sub"] == "42"

    monkeypatch.setattr(settings, "JWT_ALGORITHM", "HS256")
    with pytest.raises(jwt.InvalidAlgorithmError):
        decode_jwt_token(token)

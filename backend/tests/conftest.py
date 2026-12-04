# Autouse pytest fixture protects test isolation by clearing the application auth limiter only when the
# backing storage is in memory.

"""Shared pytest isolation for module-level auth rate-limit state."""

import os
import secrets

os.environ.setdefault("JWT_SECRET_KEY", secrets.token_urlsafe(48))

import pytest
from app.routes.auth import limiter as auth_limiter
from limits.storage import MemoryStorage


@pytest.fixture(autouse=True)
def reset_auth_rate_limit_storage():
    """Prevent one test's requests from consuming another test's IP budget."""
    if not isinstance(auth_limiter._storage, MemoryStorage):
        pytest.fail("Tests require in-memory auth rate-limit storage; refusing to reset external storage")
    auth_limiter.reset()
    yield
    auth_limiter.reset()

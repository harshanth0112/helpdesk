# Exercises registration, approval-aware login, JWT checks, refresh rotation, logout and password reset
# through isolated FastAPI dependencies.

"""
backend/tests/test_auth.py — Comprehensive Phase 4 auth test suite.

All tests run against an in-memory SQLite database via the get_db dependency
override — no live PostgreSQL connection required.

Test coverage:
  1.  test_register_success
  2.  test_register_duplicate_email
  3.  test_register_invalid_password_too_short
  4.  test_register_invalid_password_no_digit
  5.  test_register_cannot_set_admin_role (role field ignored/rejected at schema level)
  6.  test_login_valid
  7.  test_login_invalid_password
  8.  test_login_nonexistent_user
  9.  test_expired_jwt
  10. test_invalid_jwt_signature
  11. test_refresh_token_rotation
  12. test_refresh_token_reuse_detection
  13. test_logout_revocation
  14. test_me_endpoint_authenticated
  15. test_me_endpoint_unauthenticated
  16. test_account_inactive_login
  17. test_forgot_password_registered_email
  18. test_forgot_password_unknown_email  (anti-enumeration: same 200 response)
  19. test_reset_password_success
  20. test_reset_password_invalid_token
"""

from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import pytest
from app.core.security import (
    generate_jwt_access_token,
)
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models import User
from app.models.refresh_token import RefreshToken
from app.models.password_reset_token import PasswordResetToken
from app.services import auth_service
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

# ---------------------------------------------------------------------------
# SQLite in-memory engine — shared across all tests in this module
# ---------------------------------------------------------------------------

SQLITE_URL = "sqlite:///:memory:"

engine = create_engine(
    SQLITE_URL,
    connect_args={"check_same_thread": False},
)

# SQLite doesn't enforce FK by default; enable it so cascade tests are correct.
@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

TestingSessionLocal = sessionmaker(
    bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
)


@pytest.fixture(scope="module", autouse=True)
def create_tables():
    """Create all tables once for the module, drop them when done."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db_session():
    """Provide a transactional session that is rolled back after each test."""
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture()
def client(db_session: Session):
    """TestClient using the per-test SQLite session override.

    The shared pytest fixture resets the auth route limiter's actual storage;
    production rate limits remain enabled during requests.
    """
    def override_get_db():
        try:
            yield db_session
        finally:
            pass  # rollback handled by db_session fixture

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        c.db_session = db_session
        yield c
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

VALID_REGISTER_PAYLOAD = {
    "email": "alice@example.com",
    "password": "Secure123",
    "first_name": "Alice",
    "last_name": "Smith",
}


def _register_user(client: TestClient, email: str = "alice@example.com", approve: bool = True) -> dict:
    """Register a user and optionally approve them in DB for login/token tests."""
    r = client.post("/api/v1/auth/register", json={**VALID_REGISTER_PAYLOAD, "email": email})
    assert r.status_code == 201, r.text
    if approve and hasattr(client, "db_session"):
        user = client.db_session.query(User).filter(User.email == email.lower()).first()
        user.approval_status = "approved"
        client.db_session.commit()
    return r.json()


def _login(client: TestClient, email: str = "alice@example.com", password: str = "Secure123") -> dict:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def test_concurrent_refresh_has_one_winner(tmp_path):
    isolated = create_engine(f"sqlite:///{tmp_path / 'refresh.db'}")
    try:
        check_concurrent_refresh(isolated)
    finally:
        isolated.dispose()


def test_stale_password_change_loses_to_reset(tmp_path, monkeypatch):
    isolated = create_engine(f"sqlite:///{tmp_path / 'password.db'}")
    try:
        check_password_change_race(isolated, monkeypatch)
    finally:
        isolated.dispose()


def check_password_change_race(engine, monkeypatch):
    from app.core import security
    from app.core.exceptions import ConflictError
    from app.routes.auth import change_password
    from app.schemas.auth import ChangePasswordRequest

    for model in (User, RefreshToken, PasswordResetToken):
        model.__table__.create(engine)
    with Session(engine) as db:
        user = User(email="race@example.test", password_hash=security.get_password_hash("Original123"),
                    first_name="Test", last_name="User", approval_status="approved")
        db.add(user)
        db.commit()
        uid = user.id
        token = auth_service.initiate_password_reset(db, user.email)

    verified, reset_finished = Event(), Event()
    verify = security.verify_password

    def pause_after_verification(plain, hashed):
        assert verify(plain, hashed)
        verified.set()
        assert reset_finished.wait(timeout=15)
        return True

    monkeypatch.setattr(security, "verify_password", pause_after_verification)

    def stale_request():
        with Session(engine) as db:
            data = ChangePasswordRequest(current_password="Original123", new_password="StalePass123")
            with pytest.raises(ConflictError):
                change_password(data, db.get(User, uid), db)

    with ThreadPoolExecutor(max_workers=1) as pool:
        stale = pool.submit(stale_request)
        try:
            assert verified.wait(timeout=15)
            with Session(engine) as db:
                auth_service.complete_password_reset(db, token, "Recovered123")
        finally:
            reset_finished.set()
        stale.result()
    with Session(engine) as db:
        assert verify("Recovered123", db.get(User, uid).password_hash)


def check_concurrent_refresh(isolated):
    User.__table__.create(isolated)
    RefreshToken.__table__.create(isolated)
    with Session(isolated) as db:
        user = User(email="race@example.com", password_hash="unused", first_name="Test",
                    last_name="User", role="employee", approval_status="approved")
        db.add(user)
        db.commit()
        token = auth_service.create_token_pair(db, user, user.session_version)["refresh_token"]

    both_read = Barrier(2)

    @event.listens_for(isolated, "after_cursor_execute")
    def synchronize_token_reads(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("SELECT") and "WHERE refresh_tokens.token_hash =" in statement:
            both_read.wait(timeout=10)

    def rotate():
        with Session(isolated) as db:
            try:
                auth_service.rotate_refresh_token(db, token)
            except ValueError as exc:
                assert str(exc) == "Invalid or expired refresh token."
                return False
            return True

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = [workers.submit(rotate) for _ in range(2)]
        assert sorted(result.result() for result in results) == [False, True]


# ===========================================================================
# 1. Registration tests
# ===========================================================================

class TestRegistration:
    def test_public_registration_cannot_claim_protection(self, client):
        payload = {**VALID_REGISTER_PAYLOAD, "email": "h641191@gmail.com", "is_protected_admin": True}
        assert client.post("/api/v1/auth/register", json=payload).status_code == 201
        user = client.db_session.query(User).filter_by(email=payload["email"]).one()
        assert not user.is_protected_admin and user.role == "employee"

    def test_register_success(self, client):
        r = client.post("/api/v1/auth/register", json=VALID_REGISTER_PAYLOAD)
        assert r.status_code == 201
        body = r.json()
        assert set(body) == {"message"}
        assert client.db_session.query(User).filter_by(email="alice@example.com").one().role == "employee"
        assert "password_hash" not in body
        assert "failed_login_attempts" not in body

    def test_register_duplicate_email(self, client):
        first = client.post("/api/v1/auth/register", json=VALID_REGISTER_PAYLOAD)
        r = client.post("/api/v1/auth/register", json=VALID_REGISTER_PAYLOAD)
        assert r.status_code == first.status_code == 201
        assert r.json() == first.json()
        assert client.db_session.query(User).filter_by(email=VALID_REGISTER_PAYLOAD["email"]).count() == 1

    def test_register_invalid_password_too_short(self, client):
        payload = {**VALID_REGISTER_PAYLOAD, "email": "b@b.com", "password": "Ab1"}
        r = client.post("/api/v1/auth/register", json=payload)
        assert r.status_code == 422

    def test_register_invalid_password_no_digit(self, client):
        payload = {**VALID_REGISTER_PAYLOAD, "email": "c@c.com", "password": "NoDigitsHere"}
        r = client.post("/api/v1/auth/register", json=payload)
        assert r.status_code == 422

    def test_register_cannot_set_admin_role(self, client):
        """
        The RegisterRequest schema has no 'role' field.
        Any role field sent in JSON is silently ignored (Pydantic extra='ignore'
        equivalent — Pydantic V2 forbids unknown fields by default on BaseModel,
        but we don't declare 'role' at all, so the validator never runs it).
        The created user must always be 'employee'.
        """
        payload = {**VALID_REGISTER_PAYLOAD, "email": "d@d.com", "role": "admin"}
        r = client.post("/api/v1/auth/register", json=payload)
        # Either 201 (role silently dropped) or 422 (extra field rejected).
        # Either is acceptable — what's NOT acceptable is role='admin' being stored.
        if r.status_code == 201:
            assert client.db_session.query(User).filter_by(email=payload["email"]).one().role == "employee"
        else:
            assert r.status_code == 422


# ===========================================================================
# 2. Login tests
# ===========================================================================

class TestLogin:
    def test_auth_limiter_is_the_app_middleware_limiter(self):
        from app.routes.auth import limiter as auth_limiter

        assert app.state.limiter is auth_limiter

    def test_login_valid(self, client):
        _register_user(client)
        r = client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "Secure123"})
        assert r.status_code == 200
        body = r.json()
        assert "access_token" in body
        assert "refresh_token" in body
        assert body["token_type"] == "bearer"
        assert body["expires_in"] > 0

    def test_login_rate_limit_stays_active_when_testing_env_is_set(self, client, monkeypatch):
        monkeypatch.setenv("TESTING", "true")
        payload = {"email": "missing@example.com", "password": "Wrong123"}

        responses = [client.post("/api/v1/auth/login", json=payload) for _ in range(6)]

        assert [response.status_code for response in responses] == [401, 401, 401, 401, 401, 429]

    def test_login_invalid_password(self, client):
        _register_user(client)
        r = client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "Wrong999"})
        assert r.status_code == 401
        # Generic message — no "wrong password" revelation
        assert "password" not in r.json()["detail"].lower() or "invalid" in r.json()["detail"].lower()

    def test_login_nonexistent_user(self, client):
        r = client.post("/api/v1/auth/login", json={"email": "ghost@example.com", "password": "Any1234"})
        assert r.status_code == 401

    def test_account_inactive_login(self, client, db_session: Session):
        """Suspended/inactive user is rejected with 403 after credential verification."""
        _register_user(client, email="inactive@example.com")
        # Deactivate directly in DB
        user = db_session.query(User).filter(User.email == "inactive@example.com").first()
        user.is_active = False
        user.approval_status = "suspended"
        db_session.commit()

        r = client.post("/api/v1/auth/login", json={"email": "inactive@example.com", "password": "Secure123"})
        assert r.status_code == 403
        assert "suspended" in r.json()["detail"].lower()


# ===========================================================================
# 3. JWT tests
# ===========================================================================

class TestJWT:
    def test_expired_jwt(self, client):
        _register_user(client)
        expired_token = generate_jwt_access_token(
            data={"sub": "1", "role": "employee"},
            expires_delta=timedelta(seconds=-1),
        )
        r = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        assert r.status_code == 401

    def test_invalid_jwt_signature(self, client):
        _register_user(client)
        tampered = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIn0.invalid_signature"
        r = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {tampered}"},
        )
        assert r.status_code == 401


# ===========================================================================
# 4. Refresh-token lifecycle
# ===========================================================================

class TestRefreshToken:
    def test_refresh_token_rotation(self, client):
        _register_user(client)
        tokens = _login(client)

        r = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
        assert r.status_code == 200
        new_tokens = r.json()
        assert "access_token" in new_tokens
        assert new_tokens["refresh_token"] != tokens["refresh_token"]  # new token issued

    def test_refresh_token_reuse_detection(self, client):
        """Using a refresh token twice triggers reuse detection (all tokens revoked)."""
        _register_user(client)
        tokens = _login(client)
        old_refresh = tokens["refresh_token"]

        # First use — legitimate rotation
        r1 = client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
        assert r1.status_code == 200

        # Second use of the same (now-revoked) token — reuse detected
        r2 = client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
        assert r2.status_code == 401


# ===========================================================================
# 5. Logout
# ===========================================================================

class TestLogout:
    def test_logout_revocation(self, client):
        _register_user(client)
        tokens = _login(client)
        access_token = tokens["access_token"]
        refresh_token = tokens["refresh_token"]

        # Logout
        r = client.post(
            "/api/v1/auth/logout",
            json={"refresh_token": refresh_token},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert r.status_code == 204

        # Revoked refresh token should no longer work
        r2 = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
        assert r2.status_code == 401


# ===========================================================================
# 6. /me endpoint
# ===========================================================================

class TestMeEndpoint:
    def test_me_endpoint_authenticated(self, client):
        _register_user(client)
        tokens = _login(client)
        r = client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["email"] == "alice@example.com"
        assert body["role"] == "employee"
        assert "password_hash" not in body
        assert "failed_login_attempts" not in body

    def test_me_endpoint_unauthenticated(self, client):
        r = client.get("/api/v1/auth/me")
        assert r.status_code == 401


# ===========================================================================
# 7. Password reset
# ===========================================================================

class TestPasswordReset:
    @pytest.fixture
    def mailbox(self, monkeypatch):
        send = AsyncMock()
        monkeypatch.setattr("app.routes.auth.dispatch_email", send)
        return send

    @pytest.mark.parametrize("environment", ["development", "production"])
    @pytest.mark.parametrize("debug", [True, False])
    def test_reset_token_only_sent_by_email(self, client, mailbox, monkeypatch, environment, debug):
        from app.config import settings

        monkeypatch.setattr(settings, "ENVIRONMENT", environment)
        monkeypatch.setattr(settings, "DEBUG", debug)
        _register_user(client, email="reset@example.com")
        mailbox.reset_mock()
        r = client.post("/api/v1/auth/forgot-password", json={"email": "reset@example.com"})
        assert r.status_code == 200
        assert r.json() == {"message": "If that email address is registered, a reset link has been sent."}
        assert mailbox.await_args.args == ("reset@example.com", "password_reset")
        link = mailbox.await_args.kwargs["template_data"]["reset_url"]
        token = parse_qs(urlsplit(link).query)["token"][0]
        assert token not in r.text and token not in str(r.headers)
        unknown = client.post("/api/v1/auth/forgot-password", json={"email": "unknown@example.com"})
        assert unknown.status_code == 200 and unknown.json() == r.json()
        mailbox.assert_awaited_once()

    def test_forgot_password_unknown_email(self, client):
        """Anti-enumeration: same 200 response even for unknown emails."""
        r = client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"})
        assert r.status_code == 200
        body = r.json()
        assert "message" in body
        # No reset_token for unregistered email
        assert "reset_token" not in body

    def test_forgot_password_is_rate_limited_without_revealing_account_existence(self, client):
        responses = [
            client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"})
            for _ in range(4)
        ]

        assert [response.status_code for response in responses] == [200, 200, 200, 429]
        assert responses[0].json() == responses[2].json()

    @pytest.mark.parametrize("flow", ["change", "reset"])
    def test_password_update_invalidates_all_existing_sessions(self, client, mailbox, flow):
        _register_user(client)
        sessions = [_login(client), _login(client)]
        client.post("/api/v1/auth/forgot-password", json={"email": "alice@example.com"})
        earlier_link = mailbox.await_args.kwargs["template_data"]["reset_url"]
        earlier_token = parse_qs(urlsplit(earlier_link).query)["token"][0]
        user_id = client.db_session.query(User).filter_by(email="alice@example.com").one().id
        legacy = generate_jwt_access_token({"sub": str(user_id), "role": "employee"})
        legacy_headers = {"Authorization": f"Bearer {legacy}"}
        assert client.get("/api/v1/auth/me", headers=legacy_headers).status_code == 200
        if flow == "reset":
            response = client.post("/api/v1/auth/forgot-password", json={"email": "alice@example.com"})
            assert response.status_code == 200
            link = mailbox.await_args.kwargs["template_data"]["reset_url"]
            token = parse_qs(urlsplit(link).query)["token"][0]
            r = client.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "NewPass456"})
        else:
            r = client.post("/api/v1/auth/change-password",
                            headers={"Authorization": f"Bearer {sessions[0]['access_token']}"},
                            json={"current_password": "Secure123", "new_password": "NewPass456"})
        assert r.status_code == 200
        fresh = _login(client, password="NewPass456")
        stale = client.post("/api/v1/auth/reset-password", json={"token": earlier_token, "new_password": "StalePass123"})
        assert stale.status_code == 400
        assert client.get("/api/v1/auth/me", headers=legacy_headers).status_code == 401
        for session in sessions:
            assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {session['access_token']}"}).status_code == 401
            assert client.post("/api/v1/auth/refresh", json={"refresh_token": session["refresh_token"]}).status_code == 401
        r_old = client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "Secure123"})
        assert r_old.status_code == 401
        assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {fresh['access_token']}"}).status_code == 200
        assert client.post("/api/v1/auth/refresh", json={"refresh_token": fresh["refresh_token"]}).status_code == 200

    def test_reset_password_invalid_token(self, client):
        r = client.post(
            "/api/v1/auth/reset-password",
            json={"token": "completely-fake-token-xyz", "new_password": "NewPass456"},
        )
        assert r.status_code == 400

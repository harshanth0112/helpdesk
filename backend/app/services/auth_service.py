# Implements account lookup, credential checks and refresh/reset token lifecycles for routes/auth.py.
# Raw tokens are returned at issuance and database lookups use digests.

"""
app/services/auth_service.py — Business logic for all authentication flows.

This module is the single source of truth for:
  - User registration
  - User authentication (with brute-force lockout)
  - JWT + refresh-token pair creation
  - Refresh-token rotation with reuse detection
  - Refresh-token revocation (logout)
  - Password-reset initiation and completion

Design decisions:
  - MAX_FAILED_ATTEMPTS = 5 before 15-minute lockout.
  - Refresh tokens are 256-bit random values; only their SHA-256 hash is
    persisted.  The raw token is returned to the client and immediately
    discarded from server memory.
  - Reuse detection: if a *revoked* refresh token is presented, all tokens
    for that user are revoked immediately (token theft assumed).
  - Password reset tokens are single-use and expire in 30 minutes.
  - Password-reset tokens are delivered by email.
  - Generic error messages are used throughout to prevent user enumeration.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.exceptions import ConflictError
from app.core.security import (
    generate_jwt_access_token,
    generate_secure_token,
    get_password_hash,
    hash_token,
    verify_password,
)
from app.models.password_reset_token import PasswordResetToken
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.schemas.auth import RegisterRequest

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MAX_FAILED_ATTEMPTS: int = 5
LOCKOUT_MINUTES: int = 15


# Exception carrying audit metadata when credentials are valid but account status blocks login.
class AccountStatusError(Exception):
    """Raised when credentials are valid but account is pending, rejected, or suspended."""

    # Store human message, audit action name, and user_id for routes/auth.py logging.
    def __init__(self, message: str, audit_action: str, user_id: int):
        super().__init__(message)
        self.audit_action = audit_action
        self.user_id = user_id


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

# Create a new employee User row in pending approval state with an Argon2 password hash.
def register_user(db: Session, data: RegisterRequest) -> User | None:
    """
    Create a new *employee* account with approval_status='pending'.

    Return None for a duplicate registration.
    Role is always set to 'employee' regardless of any client input.
    """
    user = User(
        email=data.email.lower(),
        password_hash=get_password_hash(data.password),
        first_name=data.first_name,
        last_name=data.last_name,
        role="employee",           # public registration always creates employee
        phone=data.phone,
        department=data.department,
        is_active=True,
        approval_status="pending",
        failed_login_attempts=0,
        locked_until=None,
    )
    if db.query(User.id).filter_by(email=user.email).first():
        return None
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.query(User.id).filter_by(email=data.email.lower()).first():
            return None
        raise
    db.refresh(user)
    return user


# ---------------------------------------------------------------------------
# Authentication (with brute-force protection & approval check)
# ---------------------------------------------------------------------------

# Verify email/password with brute-force lockout, then enforce approval and active status.
def authenticate_user(db: Session, email: str, password: str) -> User:
    """
    Verify credentials, check approval/active status, and return the authenticated User.

    Raises:
        ValueError — on invalid credentials or account lockout.
        AccountStatusError — when password is valid but account is pending, rejected, or suspended.
    """
    _GENERIC_MSG = "Invalid email or password."

    user: User | None = db.query(User).filter(User.email == email.lower()).first()
    if user is None or user.deleted_at is not None:
        # Run a dummy Argon2 verify so response time matches a real user lookup (prevents timing enumeration)
        verify_password(password, "$argon2id$v=19$m=65536,t=3,p=4$dummy$dummy")
        raise ValueError(_GENERIC_MSG)

    now = datetime.now(UTC)
    if user.locked_until:
        # Normalize naive timestamps (e.g., from SQLite) to UTC before comparing
        locked_until_aware = user.locked_until
        if locked_until_aware.tzinfo is None:
            locked_until_aware = locked_until_aware.replace(tzinfo=UTC)
        if locked_until_aware > now:
            raise ValueError(
                f"Account is temporarily locked. Try again after "
                f"{locked_until_aware.strftime('%H:%M UTC')}."
            )
        else:
            # Lockout expired — reset counters
            user.locked_until = None
            user.failed_login_attempts = 0
            db.commit()

    # Verify password BEFORE checking approval/active status to prevent unauthenticated enumeration
    if not verify_password(password, user.password_hash):
        user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
        if user.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
        db.commit()
        raise ValueError(_GENERIC_MSG)

    if user.approval_status == "pending":
        raise AccountStatusError(
            "Your account is awaiting administrator approval.",
            audit_action="login_blocked_pending_approval",
            user_id=user.id,
        )

    if user.approval_status == "rejected":
        raise AccountStatusError(
            "Your registration was not approved. Contact the administrator.",
            audit_action="login_blocked_rejected",
            user_id=user.id,
        )

    if user.approval_status == "suspended" or not user.is_active:
        raise AccountStatusError(
            "Your account has been suspended. Contact the administrator.",
            audit_action="login_blocked_suspended",
            user_id=user.id,
        )

    # Successful authentication — reset failure counters
    user.failed_login_attempts = 0
    user.locked_until = None
    db.commit()
    return user


# ---------------------------------------------------------------------------
# Token pair creation
# ---------------------------------------------------------------------------

# Issue a signed JWT access token and persist a SHA-256-hashed opaque refresh token.
def create_token_pair(
    db: Session,
    user: User,
    session_version: int,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict:
    """
    Generate a JWT access token + opaque refresh token for *user*.

    The raw refresh token is returned (to be sent to the client); only
    its SHA-256 hash is persisted in the database.
    """
    access_token_expires = timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = generate_jwt_access_token(
        data={"sub": str(user.id), "role": user.role, "session_version": session_version},
        expires_delta=access_token_expires,
    )

    raw_refresh = generate_secure_token()
    hashed_refresh = hash_token(raw_refresh)
    refresh_expires_at = datetime.now(UTC) + timedelta(
        days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS
    )

    db_refresh = RefreshToken(
        user_id=user.id,
        session_version=session_version,
        token_hash=hashed_refresh,
        expires_at=refresh_expires_at,
        is_revoked=False,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.add(db_refresh)
    db.commit()

    return {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "expires_in": int(access_token_expires.total_seconds()),
    }


# ---------------------------------------------------------------------------
# Refresh-token rotation
# ---------------------------------------------------------------------------

# Validate and revoke a single-use refresh token (revoking all user tokens on reuse) and issue a new pair.
def rotate_refresh_token(
    db: Session,
    raw_token: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> dict:
    """
    Validate *raw_token*, revoke it, and issue a new token pair.

    Reuse detection: if the presented token is already revoked, **all**
    refresh tokens for that user are revoked immediately (token theft assumed).

    Raises ``ValueError`` on any failure (generic message).
    """
    _GENERIC_MSG = "Invalid or expired refresh token."

    token_hash = hash_token(raw_token)
    db_token: RefreshToken | None = (
        db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
    )

    if db_token is None:
        raise ValueError(_GENERIC_MSG)

    user = db.get(User, db_token.user_id, with_for_update=True, populate_existing=True)
    if user is None or db_token.session_version != user.session_version:
        raise ValueError(_GENERIC_MSG)

    now = datetime.now(UTC)
    consumed = db.query(RefreshToken).filter_by(id=db_token.id, is_revoked=False).update(
        {"is_revoked": True, "revoked_at": now}, synchronize_session=False
    )
    if not consumed:
        # Revoke ALL tokens for this user (token theft response)
        db.query(RefreshToken).filter(
            RefreshToken.user_id == db_token.user_id,
            RefreshToken.session_version == db_token.session_version,
            RefreshToken.is_revoked.is_(False),
        ).update(
            {"is_revoked": True, "revoked_at": datetime.now(UTC)},
            synchronize_session=False,
        )
        db.commit()
        raise ValueError(_GENERIC_MSG)

    expires_at_aware = db_token.expires_at
    if expires_at_aware.tzinfo is None:
        expires_at_aware = expires_at_aware.replace(tzinfo=UTC)
    if expires_at_aware < now:
        raise ValueError(_GENERIC_MSG)

    if (
        user.deleted_at is not None
        or not user.is_active
        or user.approval_status != "approved"
    ):
        raise ValueError(_GENERIC_MSG)

    return create_token_pair(db, user, db_token.session_version, ip_address=ip_address, user_agent=user_agent)


# ---------------------------------------------------------------------------
# Logout / revocation
# ---------------------------------------------------------------------------

# Mark the matching refresh token digest as revoked on logout.
def revoke_refresh_token(db: Session, raw_token: str) -> None:
    """
    Mark a specific refresh token as revoked (logout).

    Silently succeeds even if the token is not found or already revoked,
    so logout is always idempotent from the client's perspective.
    """
    token_hash = hash_token(raw_token)
    db_token: RefreshToken | None = (
        db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
    )
    if db_token and not db_token.is_revoked:
        db_token.is_revoked = True
        db_token.revoked_at = datetime.now(UTC)
        db.commit()


# ---------------------------------------------------------------------------
# Password reset
# ---------------------------------------------------------------------------

# Store a hashed 30-minute reset token for an active user and return the raw token for email delivery.
def initiate_password_reset(db: Session, email: str) -> str | None:
    """
    Generate a password-reset token for *email*.

    Returns the **raw** token string so the caller can dispatch it via email.
    Returns ``None`` if the email is not registered (caller must NOT reveal
    this difference to the client — always return a generic success message).

    """
    user: User | None = db.query(User).filter(User.email == email.lower()).with_for_update().first()
    if user is None or user.deleted_at is not None or not user.is_active:
        return None

    raw_token = generate_secure_token()
    hashed = hash_token(raw_token)
    expires_at = datetime.now(UTC) + timedelta(
        minutes=settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
    )

    db_token = PasswordResetToken(
        user_id=user.id,
        token_hash=hashed,
        expires_at=expires_at,
        is_used=False,
    )
    db.add(db_token)
    db.commit()
    return raw_token


# Resolve the submitted token by digest, consume it with the password update, and revoke outstanding
# refresh tokens. The route returns generic completion feedback.
def complete_password_reset(db: Session, raw_token: str, new_password: str) -> None:
    """
    Validate *raw_token* and update the user's password.

    Raises ``ValueError`` on any failure (generic to prevent enumeration).
    """
    _GENERIC_MSG = "Invalid or expired password reset token."

    token_hash = hash_token(raw_token)
    db_token: PasswordResetToken | None = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == token_hash)
        .first()
    )

    if db_token is None:
        raise ValueError(_GENERIC_MSG)
    if db_token.is_used:
        raise ValueError(_GENERIC_MSG)

    now = datetime.now(UTC)
    expires_at_aware = db_token.expires_at
    if expires_at_aware.tzinfo is None:
        expires_at_aware = expires_at_aware.replace(tzinfo=UTC)
    if expires_at_aware < now:
        raise ValueError(_GENERIC_MSG)

    user: User | None = db.get(User, db_token.user_id, with_for_update=True)
    if user is None or user.deleted_at is not None or not user.is_active:
        raise ValueError(_GENERIC_MSG)

    consumed = db.query(PasswordResetToken).filter_by(id=db_token.id, is_used=False).update(
        {"is_used": True, "used_at": now}
    )
    if not consumed:
        raise ValueError(_GENERIC_MSG)
    update_password(db, user, new_password)


def update_password(db: Session, user: User, new_password: str) -> None:
    """Commit the credential change and invalidate every existing session together."""
    changed = db.query(User).filter_by(id=user.id, session_version=user.session_version).update(
        {User.password_hash: get_password_hash(new_password)}
    )
    if not changed:
        raise ConflictError("Credentials changed during this request. Please sign in again.")
    invalidate_credentials(db, user.id)
    db.commit()


def invalidate_credentials(db: Session, user_id: int) -> None:
    """Invalidate access, refresh and recovery credentials in the caller's transaction."""
    db.query(User).filter_by(id=user_id).update({User.session_version: User.session_version + 1})
    db.query(RefreshToken).filter_by(user_id=user_id, is_revoked=False).update(
        {"is_revoked": True, "revoked_at": datetime.now(UTC)}
    )
    db.query(PasswordResetToken).filter_by(user_id=user_id, is_used=False).update(
        {"is_used": True, "used_at": datetime.now(UTC)}
    )

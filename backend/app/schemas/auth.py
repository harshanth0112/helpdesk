# Request and response shapes for routes/auth.py. Password policy and field validation run before
# service code, and public user responses expose selected account fields.

"""
Auth Pydantic schemas — request/response contracts for all authentication endpoints.

Design decisions:
- RegisterRequest omits 'role': public registration always produces 'employee'.
- Passwords require >= 8 chars + at least one letter and one digit.
- UserMeResponse never exposes password_hash, failed_login_attempts, or locked_until.
"""

import re
from datetime import datetime

from pydantic import BaseModel, EmailStr, field_validator, model_validator

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

# Shared validator enforcing >=8 chars, at least one letter, and at least one digit.
def _validate_password_strength(password: str) -> str:
    """Enforce minimum security rules on a plain-text password."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if not re.search(r"[A-Za-z]", password):
        raise ValueError("Password must contain at least one letter.")
    if not re.search(r"\d", password):
        raise ValueError("Password must contain at least one digit.")
    return password


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

# Input contract for POST /api/v1/auth/register (public signup as employee).
class RegisterRequest(BaseModel):
    """Public registration payload. Role is intentionally absent."""

    email: EmailStr
    password: str
    first_name: str
    last_name: str
    phone: str | None = None
    department: str | None = None

    # Validate password complexity before creating the account.
    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        return _validate_password_strength(v)

    # Reject empty/whitespace-only first or last names and trim surrounding spaces.
    @field_validator("first_name", "last_name")
    @classmethod
    def name_not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Name fields must not be blank.")
        return v.strip()


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

# Input contract for POST /api/v1/auth/login.
class LoginRequest(BaseModel):
    email: EmailStr
    password: str


# ---------------------------------------------------------------------------
# Token responses
# ---------------------------------------------------------------------------

# Output contract returning JWT access token, opaque refresh token, and expiry seconds.
class TokenResponse(BaseModel):
    """Returned on successful login or token refresh."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds until access_token expires


# ---------------------------------------------------------------------------
# Refresh / Logout
# ---------------------------------------------------------------------------

# Input contract for POST /api/v1/auth/refresh.
class RefreshRequest(BaseModel):
    refresh_token: str


# Input contract for POST /api/v1/auth/logout.
class LogoutRequest(BaseModel):
    refresh_token: str


# ---------------------------------------------------------------------------
# Password management
# ---------------------------------------------------------------------------

# Input contract for POST /api/v1/auth/forgot-password.
class ForgotPasswordRequest(BaseModel):
    email: EmailStr


# Input contract for POST /api/v1/auth/reset-password.
class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str

    # Enforce password policy on the replacement password.
    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        return _validate_password_strength(v)


# Input contract for POST /api/v1/auth/change-password.
class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str

    # Enforce password policy on the new password.
    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        return _validate_password_strength(v)

    # Prevent reusing the current password as the new password.
    @model_validator(mode="after")
    def passwords_differ(self) -> "ChangePasswordRequest":
        if self.current_password == self.new_password:
            raise ValueError("New password must differ from the current password.")
        return self


# ---------------------------------------------------------------------------
# /me response — safe user representation
# ---------------------------------------------------------------------------

# Safe public user profile returned by /auth/me and /admin/users endpoints.
class UserMeResponse(BaseModel):
    """Public user profile — deliberately omits all security-sensitive columns."""

    is_protected_admin: bool = False
    id: int
    email: str
    first_name: str
    last_name: str
    role: str
    department: str | None = None
    phone: str | None = None
    is_active: bool
    approval_status: str = "approved"
    approved_by: int | None = None
    approved_at: datetime | None = None
    rejection_reason: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


# Output contract for POST /api/v1/auth/register extending UserMeResponse with an approval notice.
class RegisterResponse(BaseModel):
    """Returned on public registration — no tokens issued."""

    message: str = (
        "Your registration has been submitted successfully. "
        "Please wait for administrator approval before logging in."
    )

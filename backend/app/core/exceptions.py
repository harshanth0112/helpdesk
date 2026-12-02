# Domain-specific HTTP errors let route and service code return consistent status codes for
# authorization, missing records and conflicts.

"""
app/core/exceptions.py - Centralized Authorization and Access Control Exceptions.
"""

from fastapi import HTTPException, status


# Raised (HTTP 403) when an authenticated user lacks permission for the requested action.
class PermissionDeniedError(HTTPException):
    # Initialize 403 Forbidden response with an optional custom detail message.
    def __init__(self, detail: str = "You do not have permission to perform this action."):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
        )


# Raised (HTTP 404) when a record does not exist or is soft-deleted (prevents IDOR leaks).
class ResourceNotFoundError(HTTPException):
    """
    Used when a resource does not exist or user should not know it exists (IDOR prevention).
    """
    # Initialize 404 Not Found response with an optional custom detail message.
    def __init__(self, detail: str = "Resource not found."):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
        )


# Raised (HTTP 403) when a non-admin attempts to assign a privileged role.
class PrivilegeEscalationError(HTTPException):
    # Initialize 403 Forbidden response for unauthorized role assignment.
    def __init__(self, detail: str = "Privilege escalation detected: unauthorized role assignment."):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=detail,
        )


# Raised (HTTP 409) when an operation conflicts with existing resource state.
class ConflictError(HTTPException):
    # Initialize 409 Conflict response with an optional custom detail message.
    def __init__(self, detail: str = "Resource conflict."):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail=detail,
        )

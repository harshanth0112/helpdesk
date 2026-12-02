# Ticket and admin code call these authorization checks with an authenticated user and the affected
# record or target role. Rejected operations raise HTTP errors before the caller writes.

"""
app/core/permissions.py - Centralized RBAC and Resource Ownership checks.
"""

from app.core.exceptions import PermissionDeniedError, ResourceNotFoundError
from app.models.ticket import Ticket
from app.models.user import User


# Gate ticket read/download access to active, approved users and verify the ticket exists.
def check_ticket_access(user: User, ticket: Ticket) -> None:
    """
    Verify if user has permission to view/access the given ticket.
    Under Global Ticket Visibility:
    - All authenticated, approved, and active users (employee, technician, admin) can view tickets.
    Throws 403 (PermissionDeniedError) if user is not active/approved, or raises ResourceNotFoundError if ticket does not exist.
    """
    # Block users who are inactive, pending approval, rejected, or suspended
    if not user or not user.is_active or user.approval_status != "approved":
        raise PermissionDeniedError("Account is inactive, pending approval, or suspended.")
    # Return 404 if the ticket doesn't exist
    if not ticket:
        raise ResourceNotFoundError("Ticket not found.")


# Enforce role-based commenting rules (employees: own public comments; technicians: assigned tickets).
def check_ticket_comment_permission(user: User, ticket: Ticket, is_internal: bool = False) -> None:
    """
    Verify commenting permissions on a ticket.
    - Employee: can comment on own tickets only, cannot post internal notes.
    - Technician: can comment on assigned tickets, can post internal notes.
    - Admin: can comment on any ticket and post internal notes.
    """
    # First ensure the user is active/approved and the ticket exists
    check_ticket_access(user, ticket)
    if user.role == "employee":
        # Employees can only reply on tickets they created, and never as internal notes
        if ticket.requester_id != user.id:
            raise PermissionDeniedError("Employees can only comment on their own tickets.")
        if is_internal:
            raise PermissionDeniedError("Employees cannot create internal notes.")
    elif user.role == "technician":
        # Technicians can only comment on tickets assigned to them
        if ticket.assigned_to != user.id:
            raise PermissionDeniedError("Technicians can only comment on tickets assigned to them.")
    elif user.role != "admin":
        # Any other unknown role is denied
        raise PermissionDeniedError("Your role cannot comment on tickets.")


# Block non-admin callers from assigning technician or admin roles.
def verify_role_assignment(current_user: User, target_role: str) -> None:
    """
    Prevent privilege escalation. Only admin can assign technician or admin roles.
    """
    # Only admins are allowed to promote someone to technician or admin
    if target_role != "employee" and current_user.role != "admin":
        raise PermissionDeniedError("Only administrators can assign administrative or technician roles.")

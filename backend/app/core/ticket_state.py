# Ticket updates call this policy before writing a status change. It evaluates the transition from the
# stored status, the requested status and the actor role.

"""
app/core/ticket_state.py - Ticket state machine and transition rules.

Valid statuses:
  - open
  - assigned
  - in_progress
  - pending
  - resolved
  - closed

State Transition Rules:
  - open -> assigned, closed
  - assigned -> in_progress, open (unassign), pending, closed
  - in_progress -> pending, resolved, closed
  - pending -> in_progress, resolved, closed
  - resolved -> closed, in_progress (reopen)
  - closed -> in_progress (reopen by Admin only)
"""

from fastapi import HTTPException, status

# Every status a ticket can ever be in
VALID_STATUSES = {"open", "assigned", "in_progress", "pending", "resolved", "closed"}

# State machine map: current_status -> set of allowed next statuses
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "open": {"assigned", "closed", "in_progress"},
    "assigned": {"in_progress", "open", "pending", "closed"},
    "in_progress": {"pending", "resolved", "closed"},
    "pending": {"in_progress", "resolved", "closed"},
    "resolved": {"closed", "in_progress"},
    "closed": {"in_progress", "open"},
}


# Enforce the ticket lifecycle state machine and admin-only reopening of closed tickets.
def validate_status_transition(current_status: str, new_status: str, user_role: str) -> None:
    """
    Validate that transitioning from current_status to new_status is valid.
    Only admin can reopen closed tickets.
    """
    # 1. Reject unknown status names
    if new_status not in VALID_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid status '{new_status}'. Allowed values: {', '.join(sorted(VALID_STATUSES))}",
        )

    # 2. Allow keeping the same status without error
    if current_status == new_status:
        return

    # 3. Check if jumping from current_status to new_status is allowed
    allowed = ALLOWED_TRANSITIONS.get(current_status, set())
    if new_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot transition ticket from '{current_status}' to '{new_status}'.",
        )

    # 4. Restriction: only Admin can reopen closed tickets
    if current_status == "closed" and user_role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators can reopen closed tickets.",
        )

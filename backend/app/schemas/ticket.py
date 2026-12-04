# Pydantic contracts for tickets, comments, categories and administrative operations. Shape validation
# here complements role and lifecycle checks in routes and services.

"""
app/schemas/ticket.py - Comprehensive schemas for Ticket CRUD, pagination, filtering, and history.
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

# ---------------------------------------------------------------------------
# Comment Schemas
# ---------------------------------------------------------------------------

# Input contract for POST /api/v1/tickets/{id}/comments.
class CommentCreate(BaseModel):
    comment_text: str = Field(..., min_length=1)
    is_internal: bool = False


# Output contract serializing a Comment row.
class CommentResponse(BaseModel):
    id: int
    ticket_id: int
    user_id: int
    comment_text: str
    is_internal: bool
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Ticket Request Schemas
# ---------------------------------------------------------------------------

# Input contract for creating a ticket via POST /api/v1/tickets or chatbot confirmation.
class TicketCreate(BaseModel):
    # Validates incoming JSON when creating a new ticket
    title: str = Field(..., min_length=3, max_length=255)
    description: str = Field(..., min_length=5)
    category_id: int
    priority: str = Field(default="medium")
    tagged_user_ids: set[int] | None = Field(default=None, max_length=10)

    # Normalize priority to lowercase and validate against allowed levels.
    @field_validator("priority")
    @classmethod
    def validate_priority(cls, v: str) -> str:
        # Normalize priority to lowercase and reject invalid values
        allowed = {"low", "medium", "high", "critical"}
        if v.lower() not in allowed:
            raise ValueError(f"Priority must be one of: {', '.join(allowed)}")
        return v.lower()


# Input contract for PUT /api/v1/tickets/{id} updating title, description, and optional category.
class TicketPutUpdate(BaseModel):
    """Full ticket update schema for PUT /api/v1/tickets/{id}"""
    title: str = Field(..., min_length=3, max_length=255)
    description: str = Field(..., min_length=5)
    category_id: int | None = None


# Input contract for PATCH /api/v1/tickets/{id}/status.
class TicketStatusUpdate(BaseModel):
    status: str
    resolution_notes: str | None = None

    # Normalize status to lowercase and reject unknown workflow states.
    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        allowed = {"open", "assigned", "in_progress", "pending", "resolved", "closed"}
        if v.lower() not in allowed:
            raise ValueError(f"Status must be one of: {', '.join(allowed)}")
        return v.lower()


# Input contract for PATCH /api/v1/tickets/{id}/priority (Admin-only).
class TicketPriorityUpdate(BaseModel):
    priority: str

    # Normalize priority to lowercase and validate against allowed values.
    @field_validator("priority")
    @classmethod
    def validate_priority(cls, v: str) -> str:
        allowed = {"low", "medium", "high", "critical"}
        if v.lower() not in allowed:
            raise ValueError(f"Priority must be one of: {', '.join(allowed)}")
        return v.lower()


# Input contract for PATCH /api/v1/tickets/{id}/assign (None unassigns the ticket).
class TicketAssignUpdate(BaseModel):
    assigned_to: int | None = None  # None means unassign


# ---------------------------------------------------------------------------
# Ticket Response Schemas & Pagination
# ---------------------------------------------------------------------------

# Output contract serializing a Ticket row.
class TicketResponse(BaseModel):
    id: int
    ticket_number: str
    title: str
    description: str
    status: str
    priority: str
    category_id: int
    requester_id: int
    assigned_to: int | None = None
    resolved_at: datetime | None = None
    closed_at: datetime | None = None
    resolution_notes: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# Output contract serializing an AuditLog entry for GET /api/v1/tickets/{id}/history.
class TicketHistoryResponse(BaseModel):
    changed_fields: list[str] = Field(default_factory=list)
    id: int
    ticket_id: int
    actor_id: int | None
    action: str
    old_values: Any | None = None
    new_values: Any | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


# Output contract wrapping a page of TicketResponse items and pagination totals.
class PaginatedTicketResponse(BaseModel):
    items: list[TicketResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# ---------------------------------------------------------------------------
# User Administration Schemas
# ---------------------------------------------------------------------------

# Input contract for PATCH /api/v1/admin/users/{id}/role.
class UserRoleUpdate(BaseModel):
    role: str

    # Normalize and validate the target role against allowed RBAC roles.
    @field_validator("role")
    @classmethod
    def validate_role(cls, v: str) -> str:
        allowed = {"employee", "technician", "admin"}
        if v.lower() not in allowed:
            raise ValueError(f"Role must be one of: {', '.join(allowed)}")
        return v.lower()


# Input contract for PATCH /api/v1/admin/users/{id}/approve.
class UserApproveRequest(BaseModel):
    role: str

    # Normalize and validate the initial role assigned during user approval.
    @field_validator("role")
    @classmethod
    def validate_approval_role(cls, v: str) -> str:
        allowed = {"employee", "technician", "admin"}
        if v.lower() not in allowed:
            raise ValueError("Allowed roles during approval are: employee, technician, admin.")
        return v.lower()


# Input contract for PATCH /api/v1/admin/users/{id}/reject.
class UserRejectRequest(BaseModel):
    rejection_reason: str | None = Field(None, max_length=500)


# Input contract for PATCH /api/v1/admin/users/{id}/status (suspend or reactivate).
class UserStatusUpdate(BaseModel):
    action: str

    # Normalize and validate status action as 'suspend' or 'reactivate'.
    @field_validator("action")
    @classmethod
    def validate_action(cls, v: str) -> str:
        allowed = {"suspend", "reactivate"}
        if v.lower() not in allowed:
            raise ValueError("Action must be either 'suspend' or 'reactivate'.")
        return v.lower()


# ---------------------------------------------------------------------------
# Category Schemas
# ---------------------------------------------------------------------------

# Input contract for POST /api/v1/admin/categories.
class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    description: str | None = None
    is_active: bool = True


# Input contract for PATCH /api/v1/admin/categories/{id}.
class CategoryUpdate(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=100)
    description: str | None = None
    is_active: bool | None = None


# Output contract serializing a Category row.
class CategoryResponse(BaseModel):
    id: int
    name: str
    description: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Soft Delete & Recycle Bin Schemas (Phase 15)
# ---------------------------------------------------------------------------

# Optional reason body accepted by soft-delete endpoints.
class SoftDeleteRequest(BaseModel):
    deletion_reason: str | None = Field(None, max_length=500)


# Output contract serializing an Attachment metadata row.
class AttachmentResponse(BaseModel):
    id: int
    ticket_id: int
    uploaded_by: int
    file_name: str
    file_size_bytes: int
    mime_type: str
    created_at: datetime

    model_config = {"from_attributes": True}


# Normalized item shape returned for any entity tab in the Admin Recycle Bin.
class RecycleBinItemResponse(BaseModel):
    id: int
    entity: str
    identifier: str
    title: str
    subtitle: str
    status: str
    deletion_status: str
    deleted_at: datetime
    deleted_by: int | None = None
    deleted_by_name: str | None = None
    deleted_by_email: str | None = None
    deletion_reason: str | None = None


# Paginated wrapper for GET /api/v1/admin/recycle-bin/{entity}.
class PaginatedRecycleBinResponse(BaseModel):
    entity: str
    items: list[RecycleBinItemResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# Confirmation payload returned after restoring a soft-deleted record.
class RestoreResponse(BaseModel):
    status: str
    entity: str
    id: int
    restored_by: int

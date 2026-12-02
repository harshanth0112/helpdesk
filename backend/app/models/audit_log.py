# Stores actor, action and affected-record details for admin review. audit_service.py handles writes
# and sanitizes structured audit payloads.

from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.ticket import Ticket
    from app.models.user import User


# ORM model for 'audit_logs' recording immutable security, ticket, and admin action trails.
class AuditLog(Base):
    # Immutable history log of auth, user-admin, and ticket events
    __tablename__ = "audit_logs"

    # BigInteger with autoincrement=True
    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True
    )
    ticket_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("tickets.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=True,
        index=True
    )
    actor_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
        index=True
    )
    action: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False, default="ticket", index=True)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    
    # Use JSONB with generic JSON fallback for dialect independence
    old_values: Mapped[Any | None] = mapped_column(JSON().with_variant(JSONB, "postgresql"), nullable=True)
    new_values: Mapped[Any | None] = mapped_column(JSON().with_variant(JSONB, "postgresql"), nullable=True)

    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True
    )

    # Relationships
    ticket: Mapped[Optional["Ticket"]] = relationship("Ticket", back_populates="audit_logs")
    actor: Mapped[Optional["User"]] = relationship("User", back_populates="audit_logs")

    __table_args__ = (
        Index("idx_audit_ticket_id", "ticket_id"),
        Index("idx_audit_actor_id", "actor_id"),
        Index("idx_audit_action", "action"),
        Index("idx_audit_entity", "entity_type", "entity_id"),
        Index("idx_audit_created_at", "created_at"),
    )

    # Debug string representation showing audit id, ticket id, and action name.
    def __repr__(self) -> str:
        return f"<AuditLog(id={self.id}, ticket_id={self.ticket_id}, action='{self.action}')>"

# Shared SQLAlchemy declarative metadata and timestamp columns. Models build on this base and Alembic
# reads its metadata when comparing schemas.

from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


# Shared SQLAlchemy 2.0 declarative base inherited by all ORM models.
class Base(DeclarativeBase):
    """
    SQLAlchemy 2.0 Declarative Base class.
    All models inherit from Base.
    """
    pass


# Reusable mixin adding UTC created_at and updated_at columns to models.
class TimestampMixin:
    """
    Reusable timestamp mixin enforcing timezone-aware UTC timestamps.
    """
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

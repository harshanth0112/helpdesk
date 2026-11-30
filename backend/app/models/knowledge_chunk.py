"""
KnowledgeChunk model — stores chunked PDF content and its pre-computed
Gemini text-embedding-004 vector for pgvector similarity search.

Each row is keyed by (document_hash, chunk_index) so safe re-indexing can
delete-and-replace the entire document without touching other rows.
"""
from datetime import datetime
from typing import Optional, List
from sqlalchemy import String, Text, Integer, DateTime, func, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from pgvector.sqlalchemy import Vector
from app.db.base import Base
from app.config import settings

EMBEDDING_DIM = settings.GEMINI_EMBEDDING_DIMENSIONS   # 768 for text-embedding-004


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    document_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    section_title: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    section_name: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    pages: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)   # JSON-encoded list e.g. "[2,3]"
    embedding: Mapped[Optional[List[float]]] = mapped_column(
        Vector(EMBEDDING_DIM),
        nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("document_hash", "chunk_index", name="uq_knowledge_chunk_hash_idx"),
        Index("idx_knowledge_chunk_doc_hash", "document_hash"),
        Index("idx_knowledge_chunk_doc_name", "document_name"),
        # HNSW cosine-distance index is created separately in the Alembic migration
        # because pgvector index syntax is not supported by SQLAlchemy's DDL API.
    )

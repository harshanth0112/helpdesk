# Maps an indexed PDF passage to its document fingerprint, chunk position, citation metadata and
# optional pgvector embedding. Indexing writes these rows and retrieval reads them.

"""
KnowledgeChunk model — stores chunked PDF content and its pre-computed
Gemini text-embedding-004 vector for pgvector similarity search.

Each row is keyed by (document_hash, chunk_index) so safe re-indexing can
delete-and-replace the entire document without touching other rows.
"""
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.config import settings
from app.db.base import Base

EMBEDDING_DIM = settings.GEMINI_EMBEDDING_DIMENSIONS   # 768 for text-embedding-004


# ORM model for 'knowledge_chunks' storing PDF passages, page citations, and 768-dim vectors.
class KnowledgeChunk(Base):
    # Stores each PDF paragraph + its 768-dim Gemini embedding for pgvector search
    __tablename__ = "knowledge_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    document_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    section_title: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    section_name: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    pages: Mapped[str | None] = mapped_column(String(64), nullable=True)   # JSON-encoded list e.g. "[2,3]"
    embedding: Mapped[list[float] | None] = mapped_column(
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

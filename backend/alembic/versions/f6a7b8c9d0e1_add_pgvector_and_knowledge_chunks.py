"""add pgvector extension and knowledge_chunks table

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-11-30 11:30:00.000000

Steps:
 1. Enable the pgvector extension (requires superuser on Railway — works on Railway PG 18.7 with pgvector 0.8.7)
 2. Create knowledge_chunks table with VECTOR(768) embedding column
 3. Create HNSW cosine-similarity index for fast nearest-neighbour search
 4. Create B-tree indexes for document_hash and document_name lookups
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'f6a7b8c9d0e1'
down_revision: Union[str, Sequence[str], None] = 'e5f6a7b8c9d0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Enable pgvector extension (idempotent)
    op.execute("CREATE EXTENSION IF NOT EXISTS vector;")

    # 2. Create knowledge_chunks table
    op.create_table(
        'knowledge_chunks',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('document_name', sa.String(length=255), nullable=False),
        sa.Column('document_hash', sa.String(length=64), nullable=False),
        sa.Column('chunk_index', sa.Integer(), nullable=False),
        sa.Column('section_title', sa.String(length=512), nullable=False, server_default=''),
        sa.Column('section_name', sa.String(length=512), nullable=False, server_default=''),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('pages', sa.String(length=64), nullable=True),
        # VECTOR(768) for Gemini text-embedding-004 (768 dimensions)
        sa.Column('embedding', postgresql.ARRAY(sa.Float()), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('document_hash', 'chunk_index', name='uq_knowledge_chunk_hash_idx'),
    )

    # 3. Alter embedding column to actual VECTOR type after table creation
    # (The SQLAlchemy Column definition using ARRAY(Float) is a workaround for
    #  Alembic DDL; we ALTER it to vector(768) for proper pgvector semantics)
    op.execute("ALTER TABLE knowledge_chunks ALTER COLUMN embedding TYPE vector(768) USING embedding::text::vector;")

    # 4. B-tree indexes for lookup
    op.create_index('idx_knowledge_chunk_doc_hash', 'knowledge_chunks', ['document_hash'], unique=False)
    op.create_index('idx_knowledge_chunk_doc_name', 'knowledge_chunks', ['document_name'], unique=False)

    # 5. HNSW index for cosine similarity search (pgvector 0.5+)
    op.execute(
        "CREATE INDEX idx_knowledge_chunk_embedding_hnsw "
        "ON knowledge_chunks USING hnsw (embedding vector_cosine_ops) "
        "WITH (m = 16, ef_construction = 64);"
    )


def downgrade() -> None:
    op.drop_index('idx_knowledge_chunk_embedding_hnsw', table_name='knowledge_chunks')
    op.drop_index('idx_knowledge_chunk_doc_name', table_name='knowledge_chunks')
    op.drop_index('idx_knowledge_chunk_doc_hash', table_name='knowledge_chunks')
    op.drop_table('knowledge_chunks')
    # NOTE: We intentionally do NOT drop the vector extension on downgrade,
    # as it may be used by other tables in a shared Railway database.

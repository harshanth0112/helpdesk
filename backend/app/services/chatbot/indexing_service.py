# Synchronizes the bundled PDF into PostgreSQL and returns canonical passage metadata for
# KnowledgeService to index in memory. The document fingerprint includes the embedding configuration.

"""
indexing_service.py — Builds and maintains the persistent pgvector knowledge index.

Responsibilities:
  1. Load PDF via DocumentLoader.
  2. Chunk it via TextChunker.
  3. Compute SHA-256 hash of the PDF and an index fingerprint including
     the selected embedding model and dimensionality.
  4. If the index fingerprint matches what is already in DB → skip (idempotent).
  5. If hash differs → delete old chunks for this document, generate new embeddings,
     insert new knowledge_chunks rows in a single atomic transaction.
  6. Build in-memory BM25Index over the final chunk set (synced with DB).

This service is called once at application startup by KnowledgeService.
It can be re-triggered by calling `rebuild()`.

Security:
  - Only the static known PDF path is indexed; no user-supplied paths.
  - DB operations use parameterised SQLAlchemy ORM inserts.
  - Embeddings are generated server-side only.
"""
import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any

from app.config import settings
from app.db.session import SessionLocal
from app.models.knowledge_chunk import KnowledgeChunk
from app.services.chatbot import vector_service
from app.services.chatbot.document_loader import DocumentLoader
from app.services.chatbot.text_chunker import TextChunker
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

KNOWLEDGE_BASE_PATH = str(
    Path(__file__).parent.parent.parent / "knowledge_base" / "Smart_IT_Helpdesk_Knowledge_Base.pdf"
)
DOCUMENT_NAME = "Smart_IT_Helpdesk_Knowledge_Base.pdf"


# Hash (pdf_hash, model, dimensions) to detect when the PDF or embedding config changed.
def _index_fingerprint(source_hash: str, embedding_model: str, dimensions: int) -> str:
    """Identify one source document indexed with one model and vector size."""
    # Mixing PDF hash with model name and vector dimensions forces re-indexing if config.py changes.
    identity = f"{source_hash}\0{embedding_model.strip()}\0{int(dimensions)}"
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


# Compute the SHA-256 checksum of the Knowledge Base PDF in 64KB streaming chunks.
def _hash_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# Fetch the stored document_hash from PostgreSQL to check if the index is already current.
def _existing_hash(db: Session) -> str | None:
    """Return the document_hash of the first chunk of this document, if any."""
    row = db.execute(
        select(KnowledgeChunk.document_hash)
        .where(KnowledgeChunk.document_name == DOCUMENT_NAME)
        .limit(1)
    ).scalars().first()
    return row


# Load ordered KnowledgeChunk rows from PostgreSQL for in-memory BM25 indexing.
def _load_chunks_from_db(db: Session) -> list[dict[str, Any]]:
    """Load all chunks for the current document from PostgreSQL."""
    rows = db.execute(
        select(KnowledgeChunk)
        .where(KnowledgeChunk.document_name == DOCUMENT_NAME)
        .order_by(KnowledgeChunk.chunk_index)
    ).scalars().all()
    return [
        {
            "db_id":         row.id,
            "chunk_index":   row.chunk_index,
            "section_title": row.section_title,
            "section_name":  row.section_name,
            "content":       row.content,
            "pages":         json.loads(row.pages) if row.pages else [],
            "has_embedding": row.embedding is not None,
        }
        for row in rows
    ]


# Sync the PDF into PostgreSQL (extract -> chunk -> embed -> replace rows) when changed or forced.
def index_knowledge_base(force: bool = False) -> dict[str, Any]:
    """
    Main indexing entrypoint.
    Returns a summary dict describing what happened.
    """
    db: Session = SessionLocal()
    try:
        pdf_path = KNOWLEDGE_BASE_PATH
        if not Path(pdf_path).exists():
            raise FileNotFoundError(f"Knowledge base PDF not found: {pdf_path}")

        t0 = time.monotonic()
        source_hash = _hash_file(pdf_path)
        # Rebuild when the PDF, embedding model, or vector size changes.
        current_hash = _index_fingerprint(
            source_hash,
            settings.GEMINI_EMBEDDING_MODEL,
            settings.GEMINI_EMBEDDING_DIMENSIONS,
        )
        stored_hash  = _existing_hash(db)

        if stored_hash == current_hash and not force:
            existing = _load_chunks_from_db(db)
            logger.info(f"Knowledge base up-to-date ({len(existing)} chunks). Skipping re-index.")
            return {
                "status": "up_to_date",
                "document_hash": current_hash,
                "chunks_total": len(existing),
                "reindexed": False,
                "chunks": existing,
            }

        logger.info(f"PDF hash changed or force=True. Re-indexing '{DOCUMENT_NAME}' …")

        # DocumentLoader returns page text. TextChunker groups it by article heading.
        pages  = DocumentLoader(pdf_path).load_pdf()
        raw_chunks = TextChunker().chunk_pages(pages)
        logger.info(f"Extracted {len(raw_chunks)} chunks from PDF.")

        # Send text to vector_service.embed_texts and keep titles and pages for citations.
        texts  = [c["content"] for c in raw_chunks]
        embeddings = vector_service.embed_texts(texts, task_type="RETRIEVAL_DOCUMENT")

        # Keep the passages available for BM25 if Gemini cannot embed them.
        if embeddings is None:
            logger.warning("Embedding generation failed — storing chunks without embeddings (BM25-only mode).")
            embeddings = [None] * len(raw_chunks)
        elif len(embeddings) != len(raw_chunks):
            logger.error(f"Embedding count mismatch: {len(embeddings)} vs {len(raw_chunks)}. Padding with None.")
            embeddings += [None] * (len(raw_chunks) - len(embeddings))

        # Stage replacement rows in the same transaction as the delete.
        db.execute(
            delete(KnowledgeChunk).where(KnowledgeChunk.document_name == DOCUMENT_NAME)
        )

        inserted_chunks = []
        # Use PDF position as the shared key for vectors, stored passages and BM25 hits.
        for idx, chunk in enumerate(raw_chunks):
            emb = embeddings[idx]
            row = KnowledgeChunk(
                document_name  = DOCUMENT_NAME,
                document_hash  = current_hash,
                chunk_index    = idx,
                section_title  = chunk.get("title", ""),
                section_name   = chunk.get("section", ""),
                content        = chunk["content"],
                pages          = json.dumps(chunk.get("pages", [])),
                embedding      = emb,
            )
            db.add(row)
            inserted_chunks.append({
                "chunk_index":   idx,
                "section_title": chunk.get("title", ""),
                "section_name":  chunk.get("section", ""),
                "content":       chunk["content"],
                "pages":         chunk.get("pages", []),
                "has_embedding": emb is not None,
            })

        db.commit()
        # Return committed rows with their database IDs for KnowledgeService to index.
        refreshed = _load_chunks_from_db(db)

        elapsed = round((time.monotonic() - t0) * 1000, 1)
        logger.info(
            f"Re-indexed '{DOCUMENT_NAME}': {len(refreshed)} chunks, "
            f"{sum(1 for c in refreshed if c['has_embedding'])} with embeddings, "
            f"{elapsed}ms total."
        )
        return {
            "status":        "reindexed",
            "document_hash": current_hash,
            "chunks_total":  len(refreshed),
            "reindexed":     True,
            "chunks":        refreshed,
            "elapsed_ms":    elapsed,
        }

    except Exception as error:
        db.rollback()
        logger.error("Knowledge base indexing failed (%s)", type(error).__name__)
        raise
    finally:
        db.close()

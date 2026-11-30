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
from typing import List, Dict, Any, Optional

from sqlalchemy.orm import Session
from sqlalchemy import select, delete

from app.db.session import SessionLocal
from app.config import settings
from app.models.knowledge_chunk import KnowledgeChunk
from app.services.chatbot.document_loader import DocumentLoader
from app.services.chatbot.text_chunker import TextChunker
from app.services.chatbot.bm25_service import BM25Index
from app.services.chatbot import vector_service

logger = logging.getLogger(__name__)

KNOWLEDGE_BASE_PATH = str(
    Path(__file__).parent.parent.parent / "knowledge_base" / "Smart_IT_Helpdesk_Knowledge_Base.pdf"
)
DOCUMENT_NAME = "Smart_IT_Helpdesk_Knowledge_Base.pdf"


def _index_fingerprint(source_hash: str, embedding_model: str, dimensions: int) -> str:
    """Identify one source document indexed with one model and vector size."""
    identity = f"{source_hash}\0{embedding_model.strip()}\0{int(dimensions)}"
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def _hash_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _existing_hash(db: Session) -> Optional[str]:
    """Return the document_hash of the first chunk of this document, if any."""
    row = db.execute(
        select(KnowledgeChunk.document_hash)
        .where(KnowledgeChunk.document_name == DOCUMENT_NAME)
        .limit(1)
    ).scalars().first()
    return row


def _load_chunks_from_db(db: Session) -> List[Dict[str, Any]]:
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


def index_knowledge_base(force: bool = False) -> Dict[str, Any]:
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
        # Force a full replace when the embedding model or vector size changes.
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

        # 1. Extract & chunk the PDF
        pages  = DocumentLoader(pdf_path).load_pdf()
        raw_chunks = TextChunker().chunk_pages(pages)
        logger.info(f"Extracted {len(raw_chunks)} chunks from PDF.")

        # 2. Build embedding batch (one API call with all chunk texts for efficiency)
        texts  = [c["content"] for c in raw_chunks]
        embeddings = vector_service.embed_texts(texts, task_type="RETRIEVAL_DOCUMENT")

        if embeddings is None:
            logger.warning("Embedding generation failed — storing chunks without embeddings (BM25-only mode).")
            embeddings = [None] * len(raw_chunks)
        elif len(embeddings) != len(raw_chunks):
            logger.error(f"Embedding count mismatch: {len(embeddings)} vs {len(raw_chunks)}. Padding with None.")
            # Pad to match
            embeddings += [None] * (len(raw_chunks) - len(embeddings))

        # 3. Atomic replace: delete old, insert new
        db.execute(
            delete(KnowledgeChunk).where(KnowledgeChunk.document_name == DOCUMENT_NAME)
        )

        inserted_chunks = []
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
        # Refresh to get auto-assigned ids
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

    except Exception as e:
        db.rollback()
        logger.error(f"Knowledge base indexing failed: {e}", exc_info=True)
        raise
    finally:
        db.close()

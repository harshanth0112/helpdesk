# Gemini embedding and PostgreSQL cosine-search adapter. Indexing supplies document strings and hybrid
# retrieval supplies a query, then joins returned rows with BM25 results.

"""
vector_service.py — Gemini gemini-embedding-2 vector retrieval via pgvector.

Responsibilities:
  1. Generate embeddings for a batch of texts or a single query string
     using the official Google GenAI Python SDK.
  2. Run cosine-similarity nearest-neighbour search against
     knowledge_chunks.embedding (pgvector column, VECTOR(768)).
  3. Return ranked candidates with cosine distance, rank, and metadata.

Security notes:
  - Uses parameterised SQLAlchemy queries; no raw string interpolation.
  - Embedding API key comes from server-side settings only.
  - Query embeddings are generated fresh per request; not cached across users.
  - API key is never logged or exposed.

Model notes (gemini-embedding-2 — IMPORTANT):
  - gemini-embedding-2 does NOT support the task_type parameter in EmbedContentConfig.
    Passing task_type to this model will cause a 400 INVALID_ARGUMENT error.
  - Retrieval intent is communicated by formatting the INPUT TEXT itself:
      Document indexing : "title: <section_title> | text: <chunk content>"
      Query search      : "task: search result | query: <user query text>"
  - output_dimensionality=768 is the ONLY config field used.
  - Both document and query embeddings MUST use the same model and
    dimensionality; never mix embeddings from different models.
  - The same formatted-input convention must be used consistently at
    indexing time and at query time for retrieval to work correctly.
"""

from __future__ import annotations

import logging
from typing import Any

from app.config import settings
from app.services.chatbot.gemini_key_manager import (
    ConfiguredGeminiKey,
    GeminiKeyManager,
    gemini_key_manager,
)
from sqlalchemy import text
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Input text formatters
# ---------------------------------------------------------------------------

# Format a document chunk with its title so gemini-embedding-2 encodes document-indexing intent.
def format_document_input(section_title: str, content: str) -> str:
    """
    Format a document chunk for gemini-embedding-2 indexing.
    gemini-embedding-2 uses input text formatting instead of task_type.
    Format: "title: <section_title> | text: <content>"
    """
    title = (section_title or "").strip()
    body  = (content or "").strip()
    return f"title: {title} | text: {body}"


# Format a user search query so gemini-embedding-2 encodes query-retrieval intent.
def format_query_input(query: str) -> str:
    """
    Format a user query for gemini-embedding-2 retrieval search.
    gemini-embedding-2 uses input text formatting instead of task_type.
    Format: "task: search result | query: <query>"
    """
    q = (query or "").strip()
    return f"task: search result | query: {q}"


# ---------------------------------------------------------------------------
# Embedding clients are cached centrally by configured key identifier.
# ---------------------------------------------------------------------------
def _client_for_key(
    key: ConfiguredGeminiKey,
    key_manager: GeminiKeyManager,
) -> Any:
    from google import genai  # type: ignore
    from google.genai import types  # type: ignore

    return key_manager.get_client(
        key,
        lambda: genai.Client(
            api_key=key.api_key,
            http_options=types.HttpOptions(
                timeout=int(settings.GEMINI_TIMEOUT_SECONDS * 1000)
            ),
        ),
    )

# Call Gemini embed_content via gemini_key_manager and validate 768-dim output vectors.
def _call_embed_content(texts: list[str]) -> list[list[float]] | None:
    """
    Internal: call embed_content with ONLY output_dimensionality in the config.
    gemini-embedding-2 does NOT accept task_type — retrieval intent is encoded
    in the input text format (see format_document_input / format_query_input).

    Returns list of validated float vectors, or None on any error.
    """
    if not texts:
        return None

    if not gemini_key_manager.configured_key_count:
        logger.warning("Gemini embedding unavailable: no configured API key.")
        return None

    model = settings.GEMINI_EMBEDDING_MODEL
    dim = settings.GEMINI_EMBEDDING_DIMENSIONS

    try:
        from google.genai import types  # type: ignore

        # task_type is intentionally omitted — not supported by gemini-embedding-2.
        # output_dimensionality matches the pgvector column.
        response = gemini_key_manager.execute(
            "embedding_generation",
            lambda key: _client_for_key(key, gemini_key_manager).models.embed_content(
                model=model,
                contents=texts,
                config=types.EmbedContentConfig(output_dimensionality=dim),
            ),
        )

        embeddings: list[list[float]] = []
        # Keep vector order aligned with input text order. Reject a malformed response before indexing
        # can associate vectors with the wrong chunk.
        for idx, emb in enumerate(response.embeddings):
            vec = list(emb.values)
            if len(vec) != dim:
                logger.error(
                    "Embedding %d has wrong dimensionality: expected %d, got %d. "
                    "Rejecting entire batch.",
                    idx, dim, len(vec),
                )
                return None
            embeddings.append(vec)

        if len(embeddings) != len(texts):
            logger.error(
                "Embedding count mismatch: sent %d texts, got %d embeddings.",
                len(texts), len(embeddings),
            )
            return None

        return embeddings

    except Exception:
        logger.warning("Gemini embedding operation failed; vector retrieval will degrade safely.")
        return None


# ---------------------------------------------------------------------------
# Public embedding API
# ---------------------------------------------------------------------------

# Embed a batch of chunk dicts (title + content) for PostgreSQL/pgvector indexing.
def embed_documents(
    chunks: list[dict[str, Any]],
) -> list[list[float]] | None:
    """
    Generate embeddings for a list of document chunks for indexing.

    Each chunk dict must have 'section_title' and 'content' keys.
    Input text is formatted as: "title: <section_title> | text: <content>"

    Returns list of float vectors (one per chunk), or None on error.
    Each vector is validated to be exactly GEMINI_EMBEDDING_DIMENSIONS floats.
    """
    if not chunks:
        logger.warning("embed_documents called with empty chunk list.")
        return None

    formatted = [
        format_document_input(
            section_title=c.get("section_title") or c.get("title") or "",
            content=c.get("content") or "",
        )
        for c in chunks
    ]
    return _call_embed_content(formatted)


# Embed plain text strings for indexing_service.py using document-input formatting.
def embed_texts(
    texts: list[str],
    task_type: str = "RETRIEVAL_DOCUMENT",  # kept for call-site compat; ignored for gemini-embedding-2
) -> list[list[float]] | None:
    """
    Generate embeddings for plain text strings (document indexing path).

    NOTE: The task_type parameter is accepted for backward-compatibility with
    existing call sites but is NOT forwarded to the API — gemini-embedding-2
    does not support it.  Document-intent formatting is applied automatically.

    For best retrieval quality when you have section metadata, prefer
    embed_documents() which applies the full "title: ... | text: ..." format.
    """
    if not texts:
        logger.warning("embed_texts called with empty text list.")
        return None

    formatted = [format_document_input(section_title="", content=t) for t in texts]
    return _call_embed_content(formatted)


# Embed a single user query string for cosine similarity search in vector_search.
def embed_query(query: str) -> list[float] | None:
    """
    Embed a single user query string for similarity search.

    Input is formatted as: "task: search result | query: <query>"
    This is compatible with documents indexed via embed_documents() or embed_texts().

    Returns a single float vector of length GEMINI_EMBEDDING_DIMENSIONS, or None.
    """
    if not query or not query.strip():
        logger.warning("embed_query called with empty query.")
        return None

    formatted = format_query_input(query.strip())
    results = _call_embed_content([formatted])
    if results is None or len(results) == 0:
        return None
    return results[0]


# ---------------------------------------------------------------------------
# pgvector cosine similarity search
# ---------------------------------------------------------------------------

# Run parameterized pgvector cosine similarity search against knowledge_chunks.
def vector_search(
    db: Session,
    query_embedding: list[float],
    top_k: int = 10,
    similarity_threshold: float = 0.5,
    document_hash: str | None = None,
) -> list[dict[str, Any]]:
    """
    Cosine similarity search against knowledge_chunks using pgvector.

    Parameters
    ----------
    db                   : active SQLAlchemy session.
    query_embedding      : list of floats (must be GEMINI_EMBEDDING_DIMENSIONS long).
    top_k                : maximum number of results to return.
    similarity_threshold : minimum cosine similarity (0–1).  Results below
                           this threshold are excluded.
    document_hash        : if set, restrict search to chunks from that document.

    Returns
    -------
    List of dicts, each with keys:
      db_id, chunk_index, section_title, section_name, content, pages,
      cosine_similarity, vector_rank, embedding_model
    """
    if not query_embedding:
        logger.warning("vector_search called with empty query_embedding.")
        return []

    dim = settings.GEMINI_EMBEDDING_DIMENSIONS
    if len(query_embedding) != dim:
        logger.error(
            "query_embedding has wrong dimensionality: expected %d, got %d.",
            dim, len(query_embedding),
        )
        return []

    # Serialize the embedding for the bound pgvector query parameter.
    vec_literal = "[" + ",".join(f"{v:.8f}" for v in query_embedding) + "]"

    # pgvector cosine distance operator <=> returns 1 - cosine_similarity.
    # We filter by: 1 - distance >= threshold  ⟺  distance <= 1 - threshold.
    doc_filter_sql = "AND document_hash = :doc_hash" if document_hash else ""

    sql = text(f"""
        SELECT
            id,
            chunk_index,
            section_title,
            section_name,
            content,
            pages,
            1 - (embedding <=> CAST(:vec AS vector)) AS cosine_similarity
        FROM knowledge_chunks
        WHERE
            embedding IS NOT NULL
            AND (1 - (embedding <=> CAST(:vec AS vector))) >= :threshold
            {doc_filter_sql}
        ORDER BY embedding <=> CAST(:vec AS vector)
        LIMIT :top_k
    """)

    params: dict[str, Any] = {
        "vec": vec_literal,
        "threshold": similarity_threshold,
        "top_k": top_k,
    }
    if document_hash:
        params["doc_hash"] = document_hash

    try:
        # Return similarity plus citation metadata; the stored vectors themselves stay in PostgreSQL.
        rows = db.execute(sql, params).fetchall()
    except Exception as exc:
        logger.error("Vector search SQL error (%s)", type(exc).__name__)
        return []

    results: list[dict[str, Any]] = []
    for rank, row in enumerate(rows, 1):
        results.append({
            "db_id":             row[0],
            "chunk_index":       row[1],
            "section_title":     row[2],
            "section_name":      row[3],
            "content":           row[4],
            "pages":             row[5],
            "cosine_similarity": round(float(row[6]), 4),
            "vector_rank":       rank,
            "embedding_model":   settings.GEMINI_EMBEDDING_MODEL,
        })

    logger.debug(
        "Vector search returned %d results (threshold=%.2f, top_k=%d).",
        len(results), similarity_threshold, top_k,
    )
    return results

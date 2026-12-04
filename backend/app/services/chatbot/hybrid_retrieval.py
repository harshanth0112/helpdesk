# Combines BM25 keyword ranks and pgvector semantic ranks using reciprocal rank fusion.
# KnowledgeService returns the fused passages and search mode to the chatbot.

"""
hybrid_retrieval.py — Reciprocal Rank Fusion (RRF) over BM25 + pgvector results.

For every knowledge-base query:
  1. BM25 lexical search  → ranked list of chunk_index → bm25_rank
  2. Vector cosine search → ranked list of db_id/chunk_index → vector_rank
  3. RRF fusion           → score = Σ 1/(k + rank) per unique chunk_index
  4. Deduplicate, sort, return top-k

Fallback policy (explicit, never silent):
  - If vector retrieval fails → run BM25 only and report retrieval_mode="bm25_only"
  - If BM25 fails → run vector only and report retrieval_mode="vector_only"
  - If both fail  → return empty with retrieval_mode="failed"

Security:
  - Input validated upstream by tool_registry (Pydantic).
  - SQL queries use parameterised statements in vector_service.
  - No user-supplied text is interpolated into SQL.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from app.config import settings
from app.services.chatbot.bm25_service import BM25Index
from app.services.chatbot.vector_service import embed_query, vector_search
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


# Compute Reciprocal Rank Fusion contribution 1 / (k + rank) for a single search result.
def _rrf_score(rank: int, k: int) -> float:
    """RRF formula: 1 / (k + rank)"""
    return 1.0 / (k + rank)


# Run BM25 lexical search and pgvector semantic search, then fuse rankings via RRF.
def hybrid_retrieve(
    query: str,
    bm25_index: BM25Index,
    db: Session,
    bm25_top_k: int | None = None,
    vector_top_k: int | None = None,
    final_top_k: int | None = None,
    similarity_threshold: float | None = None,
    rrf_k: int | None = None,
) -> dict[str, Any]:
    """
    Run BM25 + pgvector retrieval, fuse with RRF, and return the best chunks.

    Returns a dict:
    {
        "chunks":          list of top-k chunk dicts (content, section_title, etc.),
        "retrieval_mode":  "hybrid" | "bm25_only" | "vector_only" | "failed",
        "bm25_results":    raw BM25 candidates,
        "vector_results":  raw vector candidates (or [] on degradation),
        "latency_ms":      total wall-clock ms,
    }
    """
    # Use configured search limits and the RRF smoothing value when callers omit them.
    _bm25_k    = bm25_top_k          or settings.CHATBOT_BM25_TOP_K
    _vec_k     = vector_top_k        or settings.CHATBOT_VECTOR_TOP_K
    _final_k   = final_top_k         or settings.CHATBOT_FINAL_TOP_K
    _thresh    = similarity_threshold or settings.CHATBOT_VECTOR_SIMILARITY_THRESHOLD
    _rrf_k_val = rrf_k               or settings.CHATBOT_RRF_K

    t_start = time.monotonic()

    # Run CPU/in-memory BM25 search and external Gemini embed_query HTTP call concurrently
    # (neither touches the SQLAlchemy Session).
    bm25_ok = False
    bm25_results: list[dict[str, Any]] = []
    q_emb: list[float] | None = None

    def _run_bm25():
        return bm25_index.search(query, top_k=_bm25_k)

    def _run_embed():
        return embed_query(query)

    with ThreadPoolExecutor(max_workers=2) as pool:
        bm25_future = pool.submit(_run_bm25)
        embed_future = pool.submit(_run_embed)

        try:
            bm25_results = bm25_future.result()
            bm25_ok = True
            logger.debug(f"BM25 returned {len(bm25_results)} candidates.")
        except Exception as e:
            logger.error(f"BM25 retrieval failed: {e}", exc_info=True)

        vector_ok = False
        vector_results: list[dict[str, Any]] = []
        try:
            q_emb = embed_future.result()
            if q_emb:
                vector_results = vector_search(
                    db=db,
                    query_embedding=q_emb,
                    top_k=_vec_k,
                    similarity_threshold=_thresh,
                )
                vector_ok = True
                logger.debug(f"Vector search returned {len(vector_results)} candidates.")
            else:
                logger.warning("Query embedding generation failed — vector search skipped.")
        except Exception as e:
            logger.error(f"Vector retrieval failed: {e}", exc_info=True)

    # Use results from either search when its peer fails.
    if bm25_ok and vector_ok:
        retrieval_mode = "hybrid"
    elif bm25_ok and not vector_ok:
        retrieval_mode = "bm25_only"
        logger.warning("Hybrid retrieval degraded to BM25-only: vector search unavailable.")
    elif not bm25_ok and vector_ok:
        retrieval_mode = "vector_only"
        logger.warning("Hybrid retrieval degraded to vector-only: BM25 unavailable.")
    else:
        retrieval_mode = "failed"
        latency_ms = round((time.monotonic() - t_start) * 1000, 1)
        return {
            "chunks": [],
            "retrieval_mode": retrieval_mode,
            "bm25_results": [],
            "vector_results": [],
            "latency_ms": latency_ms,
        }

    # Fuse by chunk_index. Reciprocal rank fusion adds 1/(k + rank) from each search,
    # so raw BM25 and cosine scores never need to share a scale.
    rrf_scores: dict[int, float] = {}
    chunk_meta: dict[int, dict[str, Any]] = {}

    if bm25_ok:
        for item in bm25_results:
            cidx = item["chunk_index"]
            rrf_scores[cidx] = rrf_scores.get(cidx, 0.0) + _rrf_score(item["bm25_rank"], _rrf_k_val)
            if cidx not in chunk_meta:
                chunk_meta[cidx] = {
                    "chunk_index":   cidx,
                    "db_id":         item.get("db_id"),
                    "section_title": item["section_title"],
                    "section_name":  item["section_name"],
                    "content":       item["content"],
                    "pages":         item["pages"],
                    "bm25_rank":     item["bm25_rank"],
                    "bm25_score":    item["bm25_score"],
                    "vector_rank":   None,
                    "cosine_similarity": None,
                }
            else:
                chunk_meta[cidx]["bm25_rank"]  = item["bm25_rank"]
                chunk_meta[cidx]["bm25_score"] = item["bm25_score"]

    if vector_ok:
        for item in vector_results:
            cidx = item["chunk_index"]
            rrf_scores[cidx] = rrf_scores.get(cidx, 0.0) + _rrf_score(item["vector_rank"], _rrf_k_val)
            if cidx not in chunk_meta:
                chunk_meta[cidx] = {
                    "chunk_index":       cidx,
                    "db_id":             item.get("db_id"),
                    "section_title":     item["section_title"],
                    "section_name":      item["section_name"],
                    "content":           item["content"],
                    "pages":             item["pages"],
                    "bm25_rank":         None,
                    "bm25_score":        None,
                    "vector_rank":       item["vector_rank"],
                    "cosine_similarity": item["cosine_similarity"],
                }
            else:
                chunk_meta[cidx]["vector_rank"]       = item["vector_rank"]
                chunk_meta[cidx]["cosine_similarity"] = item["cosine_similarity"]
                if chunk_meta[cidx].get("db_id") is None:
                    chunk_meta[cidx]["db_id"] = item.get("db_id")

    # Keep the best fused passages and their metadata for PromptManager.
    ranked = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)
    top_chunks = []
    for final_rank, (cidx, rrf_sc) in enumerate(ranked[:_final_k], 1):
        meta = chunk_meta[cidx]
        top_chunks.append({
            **meta,
            "rrf_score": round(rrf_sc, 6),
            "final_rank": final_rank,
        })

    latency_ms = round((time.monotonic() - t_start) * 1000, 1)
    logger.info(
        f"Hybrid retrieve: mode={retrieval_mode}, "
        f"bm25={len(bm25_results)}, vector={len(vector_results)}, "
        f"final={len(top_chunks)}, {latency_ms}ms"
    )

    return {
        "chunks":          top_chunks,
        "retrieval_mode":  retrieval_mode,
        "bm25_results":    bm25_results,
        "vector_results":  vector_results,
        "latency_ms":      latency_ms,
    }

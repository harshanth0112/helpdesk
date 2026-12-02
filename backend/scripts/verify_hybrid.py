# Diagnostic command checks stored embeddings, query embeddings, vector search and ranked hybrid
# results against the configured database.

"""
verify_hybrid.py — End-to-end Hybrid RAG verification script (Phase 16.1).

Verifies:
  1. All 17 knowledge_chunks have valid 768-dim embeddings (not NULL).
  2. Query embedding generation (gemini-embedding-2, 768 dims, NO task_type).
  3. Direct pgvector cosine similarity search returns relevant results.
  4. BM25 retrieval returns relevant results.
  5. Full hybrid (BM25 + pgvector → RRF) returns mode="hybrid", not "bm25_only".
  6. Noise query (chocolate cake) is filtered out or ranked very low.

Database safety:
  - This script performs READ-ONLY operations (SELECT / embed_query only).
  - No INSERT, UPDATE, DELETE, or DDL is executed.
  - It is safe to run against Railway / production for verification purposes,
    but it will warn you clearly when it detects a production database host.

Usage (from the backend/ directory):
    cd backend
    python scripts/verify_hybrid.py

Requires GEMINI_API_KEY to be set in backend/.env.
Run embed_chunks.py first if any chunks still have NULL embeddings.
"""

from __future__ import annotations

import logging
import os
import sys

# ---------------------------------------------------------------------------
# Path setup
# ---------------------------------------------------------------------------
_HERE = os.path.dirname(os.path.abspath(__file__))
_BACKEND_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, _BACKEND_ROOT)

from dotenv import load_dotenv

load_dotenv(os.path.join(_BACKEND_ROOT, ".env"))

from app.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Evaluation queries (same 6 from Phase 16 spec)
# ---------------------------------------------------------------------------
# 6 test queries: 5 real IT issues + 1 unrelated "noise" question to test filtering
EVAL_QUERIES = [
    ("A", "My Wi-Fi is connected but I cannot access the internet"),
    ("B", "VPN connection keeps dropping and I cannot connect"),
    ("C", "My MFA authenticator app is not working"),
    ("D", "The printer is not printing anything"),
    ("E", "TOTP code rejected every time I try to log in"),
    ("F", "How do I make the perfect chocolate cake?"),   # noise — should return nothing or very low score
]

PASS_SYMBOL = "✓"
FAIL_SYMBOL = "✗"
WARN_SYMBOL = "⚠"

results_summary: list[dict] = []


# Print a formatted section banner in the verification log output.
def section(title: str) -> None:
    logger.info("")
    logger.info("=" * 60)
    logger.info("  %s", title)
    logger.info("=" * 60)


# ---------------------------------------------------------------------------
# Database target safety display (read-only script — no writes)
# ---------------------------------------------------------------------------

_PRODUCTION_HOST_MARKERS = ("rlwy.net", "railway.app", "render.com",
                             "amazonaws.com", "neon.tech", "supabase.co")

# Log the target database host (without credentials) and warn if it is production.
def _display_db_target() -> None:
    """Print the DB host (no credentials) and warn if it appears to be production."""
    try:
        from urllib.parse import urlparse
        p = urlparse(settings.DATABASE_URL)
        host   = p.hostname or "unknown"
        port   = p.port   or ""
        dbname = p.path.lstrip("/") or ""
        display = f"{host}:{port}/{dbname}"
        is_prod = any(m in host for m in _PRODUCTION_HOST_MARKERS)
        logger.info("DB target       : %s", display)
        if is_prod:
            logger.warning(
                "Target appears to be a PRODUCTION/Railway database. "
                "This script is READ-ONLY — no data will be modified."
            )
        else:
            logger.info("DB classification: local / non-production")
    except Exception as exc:
        logger.warning("Could not parse DATABASE_URL host: %s", exc)


# ---------------------------------------------------------------------------
# Step 1 — Check NULL embeddings
# ---------------------------------------------------------------------------
def check_null_embeddings(db) -> bool:
    from sqlalchemy import text
    # Workflow: count total chunks vs chunks missing an embedding vector
    total  = db.execute(text("SELECT COUNT(*) FROM knowledge_chunks")).scalar()
    nulls  = db.execute(text("SELECT COUNT(*) FROM knowledge_chunks WHERE embedding IS NULL")).scalar()
    logger.info("Total chunks : %d", total)
    logger.info("NULL embeds  : %d", nulls)
    # Fail early if any chunk has not been embedded yet
    if nulls > 0:
        logger.error(
            "%s %d chunk(s) still have NULL embeddings. "
            "Run 'python scripts/embed_chunks.py' first.",
            FAIL_SYMBOL, nulls
        )
        return False
    logger.info("%s All %d chunks have embeddings.", PASS_SYMBOL, total)
    return True


# ---------------------------------------------------------------------------
# Step 2 — Query embedding generation
# ---------------------------------------------------------------------------
def check_query_embedding() -> list[float] | None:
    from app.services.chatbot.vector_service import embed_query
    test_query = "Wi-Fi connected but no internet access"
    logger.info("Embedding test query: '%s'", test_query)
    vec = embed_query(test_query)
    if vec is None:
        logger.error("%s embed_query returned None — check GEMINI_API_KEY.", FAIL_SYMBOL)
        return None
    if len(vec) != settings.GEMINI_EMBEDDING_DIMENSIONS:
        logger.error(
            "%s Wrong dimensionality: expected %d, got %d.",
            FAIL_SYMBOL, settings.GEMINI_EMBEDDING_DIMENSIONS, len(vec)
        )
        return None
    logger.info(
        "%s Query embedding OK — %d dims, first 5 values: %s",
        PASS_SYMBOL, len(vec), [round(v, 4) for v in vec[:5]]
    )
    return vec


# ---------------------------------------------------------------------------
# Step 3 — Direct pgvector search
# ---------------------------------------------------------------------------
def check_vector_search(db, vec: list[float]) -> bool:
    from app.services.chatbot.vector_service import vector_search
    results = vector_search(
        db=db,
        query_embedding=vec,
        top_k=3,
        similarity_threshold=0.3,
    )
    if not results:
        logger.warning(
            "%s Vector search returned 0 results (threshold=0.3). "
            "This may be normal if embeddings are very different from the query.",
            WARN_SYMBOL,
        )
        return False
    logger.info("%s Vector search returned %d result(s):", PASS_SYMBOL, len(results))
    for r in results:
        logger.info(
            "    rank=%d  sim=%.4f  section='%s'",
            r["vector_rank"], r["cosine_similarity"], r.get("section_title", "?")
        )
    return True


# ---------------------------------------------------------------------------
# Step 4–5 — Full hybrid retrieval for each evaluation query
# ---------------------------------------------------------------------------
def run_hybrid_eval(db) -> None:
    from app.services.chatbot.knowledge_service import knowledge_service

    # Workflow: run all 6 eval queries through full Hybrid RAG (BM25 + pgvector + RRF)
    for query_id, query in EVAL_QUERIES:
        logger.info("")
        logger.info("--- Query %s: '%s'", query_id, query)

        # 1. Execute hybrid search and unpack candidate counts + final RRF chunks
        result = knowledge_service.search(query=query, db=db)
        mode        = result.get("retrieval_mode", "unknown")
        bm25_cands  = result.get("bm25_candidates", 0)
        vec_cands   = result.get("vector_candidates", 0)
        final_chunks = result.get("chunks", [])
        rrf_scores  = [c.get("rrf_score", 0.0) for c in final_chunks]

        is_noise = (query_id == "F")

        if is_noise:
            # Noise query: expect no results above threshold, or very low scores
            if not final_chunks or all(s < 0.1 for s in rrf_scores):
                status = PASS_SYMBOL
                note   = "noise correctly filtered"
            else:
                status = WARN_SYMBOL
                note   = f"noise returned {len(final_chunks)} chunk(s) — check threshold"
        else:
            # Real query: must be hybrid mode with results from both systems
            if mode == "hybrid" and bm25_cands > 0 and vec_cands > 0 and final_chunks:
                status = PASS_SYMBOL
                note   = "hybrid OK"
            elif mode == "bm25_only":
                status = WARN_SYMBOL
                note   = "bm25_only — vector search returned nothing (embeddings may still be NULL)"
            else:
                status = FAIL_SYMBOL
                note   = f"unexpected mode='{mode}'"

        logger.info(
            "  %s mode=%-12s  bm25=%d  vec=%d  final=%d  note=%s",
            status, mode, bm25_cands, vec_cands, len(final_chunks), note,
        )
        if final_chunks:
            top = final_chunks[0]
            logger.info(
                "    top result: rrf=%.4f  section='%s'",
                top.get("rrf_score", 0.0), top.get("section_title", "?")
            )

        results_summary.append({
            "id": query_id,
            "query": query,
            "mode": mode,
            "bm25_cands": bm25_cands,
            "vec_cands": vec_cands,
            "final_chunks": len(final_chunks),
            "status": status,
            "note": note,
        })


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    section("Phase 16.1 — Hybrid RAG Verification")
    logger.info("Model         : %s", settings.GEMINI_EMBEDDING_MODEL)
    logger.info("Dimensionality: %d", settings.GEMINI_EMBEDDING_DIMENSIONS)
    logger.info("API key set   : %s", "YES" if settings.GEMINI_API_KEY else "NO")
    _display_db_target()

    if not settings.GEMINI_API_KEY:
        logger.error("GEMINI_API_KEY not configured. Aborting.")
        sys.exit(1)

    # DB session
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True, connect_args={"connect_timeout": 30})
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    # Step 1
    section("Step 1 — NULL embedding check")
    null_ok = check_null_embeddings(db)
    if not null_ok:
        db.close()
        sys.exit(1)

    # Step 2
    section("Step 2 — Query embedding generation")
    vec = check_query_embedding()
    if vec is None:
        db.close()
        sys.exit(1)

    # Step 3
    section("Step 3 — Direct pgvector cosine search")
    check_vector_search(db, vec)

    # Step 4–5
    section("Step 4+5 — Full hybrid retrieval evaluation (6 queries)")
    run_hybrid_eval(db)

    db.close()

    # Final report
    section("FINAL REPORT")
    passed = sum(1 for r in results_summary if r["status"] == PASS_SYMBOL)
    warned = sum(1 for r in results_summary if r["status"] == WARN_SYMBOL)
    failed = sum(1 for r in results_summary if r["status"] == FAIL_SYMBOL)

    for r in results_summary:
        logger.info(
            "  [%s] Query %s — mode=%-12s  chunks=%d  (%s)",
            r["status"], r["id"], r["mode"], r["final_chunks"], r["note"]
        )

    logger.info("")
    logger.info("Pass: %d  Warn: %d  Fail: %d  (of %d queries)", passed, warned, failed, len(results_summary))

    if failed > 0:
        logger.error("Some queries FAILED. Investigate the errors above.")
        sys.exit(2)
    elif warned > 0:
        logger.warning("Some queries have warnings. Review above output.")
        sys.exit(0)
    else:
        logger.info("All queries PASSED. Hybrid RAG is fully operational.")
        sys.exit(0)


if __name__ == "__main__":
    main()

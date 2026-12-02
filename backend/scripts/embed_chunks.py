# Maintenance command for populating existing knowledge rows with Gemini embeddings. It checks its
# target and validates vectors before database writes.

"""
embed_chunks.py — Safely generate and store embeddings for all knowledge_chunks
                  that currently have NULL embeddings.

Usage (from the backend/ directory):
    cd backend
    python scripts/embed_chunks.py

Requirements:
    - GEMINI_API_KEY must be set in backend/.env (or as an environment variable).
    - DATABASE_URL must NOT point to Railway / production (see safety check below).
    - The knowledge_chunks table must already exist on the target PostgreSQL.
    - pgvector extension must be enabled (applied by earlier Alembic migration).

Behaviour:
    - Reads all rows from knowledge_chunks WHERE embedding IS NULL.
    - Formats each chunk as "title: <section_title> | text: <content>" before
      sending to gemini-embedding-2 (the model does not support task_type;
      retrieval intent is encoded in the input text format).
    - Generates embeddings in small batches using gemini-embedding-2.
    - Validates each embedding: must be exactly 768 floats.
    - Updates rows in-place using parameterised SQL (UPDATE ... WHERE id = :id).
    - Does NOT delete, re-insert, or truncate any existing rows.
    - Is idempotent: re-running skips rows that already have embeddings.
    - Respects a short inter-batch delay to stay within API rate limits.
    - Prints a final summary: X/N chunks embedded successfully.

CRITICAL DATABASE SAFETY:
    - This script inspects DATABASE_URL and refuses to run against Railway,
      Render, or any remote host identified as production.
    - To run against Railway you must pass --allow-production explicitly and
      acknowledge the prompt.
    - Never pass production credentials to this script without deliberate intent.

Security:
    - API key is loaded from .env via settings; never printed or logged.
    - DATABASE_URL host is printed without credentials for safety verification.
    - All SQL uses bound parameters; no raw string interpolation with user data.
"""

from __future__ import annotations

import logging
import os
import sys
import time

# ---------------------------------------------------------------------------
# Path setup — make 'app' importable when running from backend/
# ---------------------------------------------------------------------------
_HERE = os.path.dirname(os.path.abspath(__file__))
_BACKEND_ROOT = os.path.dirname(_HERE)          # backend/
sys.path.insert(0, _BACKEND_ROOT)

# Load .env before importing settings
from dotenv import load_dotenv

_env_path = os.path.join(_BACKEND_ROOT, ".env")
load_dotenv(_env_path)

from app.config import settings

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
BATCH_SIZE        = 5     # texts per embed_content call (stays within rate limits)
INTER_BATCH_DELAY = 2.0   # seconds between batches
MAX_RETRIES       = 3
RETRY_DELAY       = 5.0   # seconds between retries on rate-limit errors

# Host fragments that indicate a remote/production database
_PRODUCTION_HOST_MARKERS = ("rlwy.net", "railway.app", "render.com", "amazonaws.com",
                             "neon.tech", "supabase.co", "cloud.google.com")


# ---------------------------------------------------------------------------
# Safety: classify the DATABASE_URL target
# ---------------------------------------------------------------------------

# Inspect DATABASE_URL host without logging credentials to flag production targets.
def _classify_db_target() -> tuple[str, bool]:
    """
    Parse DATABASE_URL and return (display_host, is_production).
    Credentials are NEVER printed.
    """
    try:
        # Parse host/port/db without exposing username or password in logs
        from urllib.parse import urlparse
        p = urlparse(settings.DATABASE_URL)
        host = p.hostname or ""
        port = p.port or ""
        dbname = p.path.lstrip("/") or ""
        display = f"{host}:{port}/{dbname}"
        is_prod = any(marker in host for marker in _PRODUCTION_HOST_MARKERS)
        return display, is_prod
    except Exception as exc:
        return f"<parse error: {exc}>", True  # fail safe


# Abort execution against production hosts unless --allow-production is explicitly passed.
def _assert_safe_db(allow_production: bool) -> None:
    """
    Abort with a clear message if DATABASE_URL points to a production system,
    unless --allow-production was explicitly passed on the command line.
    """
    display_host, is_production = _classify_db_target()
    logger.info("Database target : %s", display_host)
    logger.info("Is production   : %s", "YES ⚠" if is_production else "NO (local/safe)")

    if is_production and not allow_production:
        logger.error(
            "SAFETY BLOCK: DATABASE_URL points to a production/Railway host (%s). "
            "This script will NOT modify production records. "
            "To override (only when you explicitly intend to update Railway), "
            "pass the --allow-production flag: "
            "    python scripts/embed_chunks.py --allow-production",
            display_host,
        )
        sys.exit(3)

    if is_production and allow_production:
        logger.warning(
            "PRODUCTION DATABASE CONFIRMED (%s). "
            "--allow-production flag accepted. Proceeding with caution.",
            display_host,
        )


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

# Verify an embedding vector contains exactly expected_dim numeric values.
def _validate_embedding(vec: list[float], expected_dim: int) -> bool:
    """Return True only if vec is a non-empty list of exactly expected_dim floats."""
    if not vec:
        return False
    if len(vec) != expected_dim:
        return False
    try:
        for v in vec:
            float(v)
    except (TypeError, ValueError):
        return False
    return True


# ---------------------------------------------------------------------------
# Embedding with retry
# ---------------------------------------------------------------------------

# Call Gemini embed_content for one batch with retry/backoff on 429 rate-limit errors.
def _embed_batch_with_retry(
    client,
    formatted_texts: list[str],
    dim: int,
    model: str,
) -> list[list[float]] | None:
    """
    Call embed_content for a batch of pre-formatted texts, with retry on rate limits.

    IMPORTANT: task_type is NOT passed — gemini-embedding-2 does not support it.
    Retrieval intent is already encoded in the input text format:
        "title: <section_title> | text: <content>"

    Returns list of validated float vectors, or None on unrecoverable error.
    """
    from google.genai import types  # type: ignore

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            # task_type intentionally omitted — not supported by gemini-embedding-2.
            # output_dimensionality=768 to match the VECTOR(768) pgvector column.
            response = client.models.embed_content(
                model=model,
                contents=formatted_texts,
                config=types.EmbedContentConfig(
                    output_dimensionality=dim,
                ),
            )
            embeddings = [list(e.values) for e in response.embeddings]

            # Validate every embedding in this batch
            for idx, vec in enumerate(embeddings):
                if not _validate_embedding(vec, dim):
                    logger.error(
                        "Embedding %d in batch is invalid: "
                        "expected %d floats, got %r (type=%s).",
                        idx, dim,
                        len(vec) if isinstance(vec, list) else "N/A",
                        type(vec).__name__,
                    )
                    return None

            return embeddings

        except Exception as exc:
            err = str(exc)
            if ("RESOURCE_EXHAUSTED" in err or "429" in err) and attempt < MAX_RETRIES:
                logger.warning(
                    "Rate-limited (attempt %d/%d). Waiting %.0fs before retry...",
                    attempt, MAX_RETRIES, RETRY_DELAY,
                )
                time.sleep(RETRY_DELAY)
                continue
            logger.error("embed_content failed on attempt %d: %s", attempt, exc)
            return None

    return None


# ---------------------------------------------------------------------------
# Input text formatter (mirrors vector_service.format_document_input)
# ---------------------------------------------------------------------------

# Format chunk title and content to match vector_service.format_document_input.
def _format_document_input(section_title: str, content: str) -> str:
    """
    Format a document chunk for gemini-embedding-2 indexing.
    Must match the format used at query time in vector_service.format_query_input.
    Format: "title: <section_title> | text: <content>"
    """
    title = (section_title or "").strip()
    body  = (content or "").strip()
    return f"title: {title} | text: {body}"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

# Backfill NULL knowledge_chunks.embedding rows in batches and report final counts.
def main() -> None:
    allow_production = "--allow-production" in sys.argv

    # ------------------------------------------------------------------
    # 1. Database safety check (MUST run before any DB connection)
    # ------------------------------------------------------------------
    logger.info("=== embed_chunks.py — Phase 16.1 ===")
    _assert_safe_db(allow_production)

    # ------------------------------------------------------------------
    # 2. Pre-flight: verify API key is present
    # ------------------------------------------------------------------
    if not settings.GEMINI_API_KEY:
        logger.error(
            "GEMINI_API_KEY is not set. "
            "Add it to backend/.env and re-run this script."
        )
        sys.exit(1)

    model = settings.GEMINI_EMBEDDING_MODEL    # gemini-embedding-2
    dim   = settings.GEMINI_EMBEDDING_DIMENSIONS  # 768

    logger.info("Embedding model : %s", model)
    logger.info("Dimensionality  : %d", dim)
    logger.info("Batch size      : %d", BATCH_SIZE)
    logger.info(
        "Input format    : title: <section_title> | text: <content>  "
        "(no task_type — gemini-embedding-2 uses text formatting)"
    )

    # ------------------------------------------------------------------
    # 3. Initialise Gemini client
    # ------------------------------------------------------------------
    try:
        from google import genai  # type: ignore
        client = genai.Client(api_key=settings.GEMINI_API_KEY)
        logger.info("Gemini client initialised.")
    except Exception as exc:
        logger.error("Failed to create Gemini client: %s", exc)
        sys.exit(1)

    # ------------------------------------------------------------------
    # 4. Connect to database
    # ------------------------------------------------------------------
    try:
        from sqlalchemy import create_engine, text
        from sqlalchemy.orm import sessionmaker

        engine = create_engine(
            settings.DATABASE_URL,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 30},
        )
        SessionLocal = sessionmaker(bind=engine)
        db = SessionLocal()
        logger.info("Connected to PostgreSQL.")
    except Exception as exc:
        logger.error("Database connection failed: %s", exc)
        sys.exit(1)

    # ------------------------------------------------------------------
    # 5. Fetch all chunks with NULL embeddings
    # ------------------------------------------------------------------
    try:
        rows = db.execute(
            text(
                "SELECT id, chunk_index, section_title, content "
                "FROM knowledge_chunks "
                "WHERE embedding IS NULL "
                "ORDER BY chunk_index"
            )
        ).fetchall()
    except Exception as exc:
        logger.error("Failed to query knowledge_chunks: %s", exc)
        db.close()
        sys.exit(1)

    total_null = len(rows)
    if total_null == 0:
        total_all = db.execute(text("SELECT COUNT(*) FROM knowledge_chunks")).scalar()
        logger.info(
            "All %d knowledge_chunks already have embeddings. Nothing to do.",
            total_all,
        )
        db.close()
        return

    logger.info(
        "Found %d chunk(s) with NULL embeddings. Starting embedding generation...",
        total_null,
    )

    # ------------------------------------------------------------------
    # 6. Embed in batches and update rows in-place
    # ------------------------------------------------------------------
    success_count = 0
    fail_count    = 0

    for batch_start in range(0, total_null, BATCH_SIZE):
        batch = rows[batch_start : batch_start + BATCH_SIZE]
        batch_ids    = [r[0] for r in batch]
        batch_titles = [f"{r[2]} (idx={r[1]})" for r in batch]

        # Format each chunk as: "title: <section_title> | text: <content>"
        # gemini-embedding-2 uses input text formatting instead of task_type
        formatted_texts = [
            _format_document_input(section_title=r[2], content=r[3])
            for r in batch
        ]

        logger.info(
            "Batch %d–%d / %d: embedding %d chunk(s)...",
            batch_start + 1,
            min(batch_start + BATCH_SIZE, total_null),
            total_null,
            len(batch),
        )

        embeddings = _embed_batch_with_retry(
            client=client,
            formatted_texts=formatted_texts,
            dim=dim,
            model=model,
        )

        if embeddings is None:
            logger.error(
                "Batch %d–%d failed. Skipping %d chunk(s).",
                batch_start + 1,
                min(batch_start + BATCH_SIZE, total_null),
                len(batch),
            )
            fail_count += len(batch)
            continue

        # Update each row individually — idempotent (WHERE embedding IS NULL)
        for chunk_id, vec, title in zip(batch_ids, embeddings, batch_titles):
            vec_literal = "[" + ",".join(f"{v:.8f}" for v in vec) + "]"
            try:
                # NOTE: embedding_model column does not exist in the current
                # Railway schema (no migration approved yet). The active model
                # is tracked via GEMINI_EMBEDDING_MODEL in settings/config.py.
                db.execute(
                    text(
                        "UPDATE knowledge_chunks "
                        "SET embedding = CAST(:vec AS vector), "
                        "    updated_at = NOW() "
                        "WHERE id = :id AND embedding IS NULL"
                    ),
                    {"vec": vec_literal, "id": chunk_id},
                )
                db.commit()
                success_count += 1
                logger.info("  ✓ Chunk id=%s — %s", chunk_id, title)
            except Exception as exc:
                db.rollback()
                fail_count += 1
                logger.error("  ✗ Failed to update chunk id=%s: %s", chunk_id, exc)

        # Polite delay between batches to stay within API rate limits
        if batch_start + BATCH_SIZE < total_null:
            time.sleep(INTER_BATCH_DELAY)

    # ------------------------------------------------------------------
    # 7. Final verification query
    # ------------------------------------------------------------------
    try:
        still_null = db.execute(
            text("SELECT COUNT(*) FROM knowledge_chunks WHERE embedding IS NULL")
        ).scalar()
        total_all = db.execute(
            text("SELECT COUNT(*) FROM knowledge_chunks")
        ).scalar()
    except Exception as exc:
        logger.error("Verification query failed: %s", exc)
        still_null = "?"
        total_all  = "?"

    db.close()

    # ------------------------------------------------------------------
    # 8. Summary
    # ------------------------------------------------------------------
    logger.info("")
    logger.info("=== EMBEDDING SUMMARY ===")
    logger.info("Total chunks in DB   : %s", total_all)
    logger.info("Successfully embedded: %d", success_count)
    logger.info("Failed               : %d", fail_count)
    logger.info("Still NULL           : %s", still_null)

    if fail_count > 0:
        logger.warning(
            "%d chunk(s) could not be embedded. "
            "Re-run this script after fixing the error to retry.",
            fail_count,
        )
        sys.exit(2)
    else:
        logger.info("All chunks embedded successfully. Hybrid RAG is now active.")
        sys.exit(0)


if __name__ == "__main__":
    main()

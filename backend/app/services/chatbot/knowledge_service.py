# Owns the process-local BM25 index and exposes hybrid search to ChatbotService and ToolRegistry.
# Initialization loads canonical rows through indexing_service.py.

"""
knowledge_service.py — Singleton knowledge orchestrator for Hybrid RAG.

Initialisation sequence (called once at startup):
  1. IndexingService.index_knowledge_base() — sync PDF → PostgreSQL, generate embeddings.
  2. Load canonical chunk list from DB.
  3. Build in-memory BM25Index over those chunks (same chunk_index as DB rows).

At query time:
  - hybrid_retrieve() runs BM25 + pgvector, fuses with RRF.
  - Falls back to BM25-only if Gemini embedding API is unavailable.
  - Reports retrieval_mode explicitly; never claims hybrid when only BM25 ran.
"""
import logging
from typing import Any, Optional

from app.services.chatbot.bm25_service import BM25Index
from app.services.chatbot.hybrid_retrieval import hybrid_retrieve
from app.services.chatbot.indexing_service import index_knowledge_base
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


# Singleton orchestrator holding the in-memory BM25Index and delegating searches to hybrid_retrieve.
class KnowledgeService:
    _instance: Optional["KnowledgeService"] = None

    # Initialize empty state and immediately sync PDF chunks + BM25 index.
    def __init__(self):
        self.bm25_index: BM25Index | None = None
        self.chunks: list[dict[str, Any]] = []
        self.document_hash: str | None = None
        self.ready = False
        self._initialize()

    @classmethod
    # Create the process-local index on first use by the chatbot, its tool registry or a diagnostic caller.
    def get_instance(cls) -> "KnowledgeService":
        if cls._instance is None:
            cls._instance = KnowledgeService()
        return cls._instance

    # Run indexing_service.index_knowledge_base and build the in-memory BM25Index from DB chunks.
    def _initialize(self, force: bool = False):
        """Index the PDF and build the BM25 index from the resulting DB chunks."""
        try:
            # Step 1: Sync PDF chunks & embeddings into PostgreSQL
            result = index_knowledge_base(force=force)
            self.chunks         = result["chunks"]
            self.document_hash  = result["document_hash"]
            # Step 2: Build in-memory BM25 over the same chunk list (using chunk_index as the shared key)
            self.bm25_index = BM25Index(self.chunks)
            self.ready = True
            logger.info(
                f"KnowledgeService ready: {len(self.chunks)} chunks, "
                f"status={result['status']}, hash={self.document_hash[:12]}…"
            )
        except Exception as error:
            logger.error("KnowledgeService initialisation failed (%s)", type(error).__name__)
            self.chunks      = []
            self.bm25_index  = BM25Index([])
            self.ready       = False

    # ── Main search API (used by tool_registry) ─────────────────────────────

    # Execute Hybrid RAG (BM25 + pgvector + RRF) for ChatbotService and ToolRegistry.
    def search(
        self,
        query: str,
        db: Session,
        bm25_top_k: int | None = None,
        vector_top_k: int | None = None,
        final_top_k: int | None = None,
        similarity_threshold: float | None = None,
        rrf_k: int | None = None,
    ) -> dict[str, Any]:
        """
        Run hybrid BM25 + vector retrieval with RRF fusion.
        Returns full retrieval metadata including mode and latency.
        """
        if not self.ready or self.bm25_index is None:
            return {
                "chunks": [],
                "retrieval_mode": "failed",
                "bm25_results": [],
                "vector_results": [],
                "latency_ms": 0,
            }

        # Reuse the caller session for vector queries and the in-memory index for text search. Return
        # fused passages and diagnostics for either branch.
        return hybrid_retrieve(
            query=query,
            bm25_index=self.bm25_index,
            db=db,
            bm25_top_k=bm25_top_k,
            vector_top_k=vector_top_k,
            final_top_k=final_top_k,
            similarity_threshold=similarity_threshold,
            rrf_k=rrf_k,
        )

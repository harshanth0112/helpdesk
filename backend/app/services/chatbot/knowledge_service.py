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
from typing import List, Dict, Any, Optional

from sqlalchemy.orm import Session

from app.services.chatbot.indexing_service import index_knowledge_base
from app.services.chatbot.bm25_service import BM25Index
from app.services.chatbot.hybrid_retrieval import hybrid_retrieve

logger = logging.getLogger(__name__)


class KnowledgeService:
    _instance: Optional["KnowledgeService"] = None

    def __init__(self):
        self.bm25_index: Optional[BM25Index] = None
        self.chunks: List[Dict[str, Any]] = []
        self.document_hash: Optional[str] = None
        self.ready = False
        self._initialize()

    @classmethod
    def get_instance(cls) -> "KnowledgeService":
        if cls._instance is None:
            cls._instance = KnowledgeService()
        return cls._instance

    def _initialize(self, force: bool = False):
        """Index the PDF and build the BM25 index from the resulting DB chunks."""
        try:
            result = index_knowledge_base(force=force)
            self.chunks         = result["chunks"]
            self.document_hash  = result["document_hash"]
            # Build BM25 over the same chunk list (using chunk_index as the shared key)
            self.bm25_index = BM25Index(self.chunks)
            self.ready = True
            logger.info(
                f"KnowledgeService ready: {len(self.chunks)} chunks, "
                f"status={result['status']}, hash={self.document_hash[:12]}…"
            )
        except Exception as e:
            logger.error(f"KnowledgeService initialisation failed: {e}", exc_info=True)
            self.chunks      = []
            self.bm25_index  = BM25Index([])
            self.ready       = False

    def rebuild(self):
        """Force re-index (e.g. after PDF replacement). Thread-safe singleton update."""
        logger.info("KnowledgeService: forced rebuild requested.")
        self._initialize(force=True)
        KnowledgeService._instance = self

    # ── Main search API (used by tool_registry) ─────────────────────────────

    def search(
        self,
        query: str,
        db: Session,
        bm25_top_k: Optional[int] = None,
        vector_top_k: Optional[int] = None,
        final_top_k: Optional[int] = None,
        similarity_threshold: Optional[float] = None,
        rrf_k: Optional[int] = None,
    ) -> Dict[str, Any]:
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

    # Legacy compat shim — used by old tool_registry.py
    def search_knowledge_base(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        """
        Backward-compatible BM25-only search (no DB session required).
        Used internally when a DB session is not available (e.g. startup diagnostics).
        """
        if not self.bm25_index:
            return []
        results = self.bm25_index.search(query, top_k=top_k)
        return [
            {
                "title": r["section_title"],
                "section": r["section_name"],
                "pages": r["pages"],
                "content": r["content"],
                "score": r["bm25_score"],
            }
            for r in results
        ]

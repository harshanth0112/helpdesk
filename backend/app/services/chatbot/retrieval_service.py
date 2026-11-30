"""
retrieval_service.py — REMOVED (Phase 16).

The old standalone in-memory BM25/TF-IDF retrieval pipeline has been superseded
by the Hybrid RAG architecture:
  - Dedicated BM25 lexical retrieval: bm25_service.BM25Index
  - Vector semantic retrieval: vector_service.vector_search
  - RRF fusion: hybrid_retrieval.hybrid_retrieve
  - Singleton orchestrator: knowledge_service.KnowledgeService

This file is kept as a tombstone to ensure no stale imports succeed silently.
"""
raise ImportError(
    "retrieval_service.py has been removed. "
    "Use app.services.chatbot.knowledge_service.KnowledgeService.search() "
    "for hybrid retrieval, or app.services.chatbot.bm25_service.BM25Index "
    "for standalone BM25."
)

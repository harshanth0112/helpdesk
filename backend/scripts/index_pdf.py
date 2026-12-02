# Manual entry point for indexing the configured knowledge PDF. Delegates extraction, embedding and
# PostgreSQL writes to indexing_service.py.

"""
index_pdf.py — Standalone script to index the Knowledge Base PDF into PostgreSQL.
Run this after setting GEMINI_API_KEY in .env to get vector embeddings.
Without the API key, chunks are stored without embeddings (BM25-only mode).
"""
import os
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), '..'))

from app.services.chatbot.indexing_service import index_knowledge_base

if __name__ == "__main__":
    print("Starting PDF indexing...")
    result = index_knowledge_base(force=True)
    print(f"Status:         {result['status']}")
    print(f"Document hash:  {result['document_hash'][:16]}...")
    print(f"Chunks indexed: {result['chunks_total']}")
    embedded = sum(1 for c in result['chunks'] if c.get('has_embedding'))
    print(f"With embeddings:{embedded}")
    print(f"BM25-only:      {result['chunks_total'] - embedded}")
    if 'elapsed_ms' in result:
        print(f"Elapsed:        {result['elapsed_ms']}ms")

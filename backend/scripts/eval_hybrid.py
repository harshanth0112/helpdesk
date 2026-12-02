# Runs a fixed query set against the hybrid retrieval pipeline and reports ranked knowledge passages
# for inspection.

"""
Phase 16 Hybrid RAG Evaluation Script.

Tests the full hybrid retrieval pipeline (BM25 + vector via RRF).
When GEMINI_API_KEY is not set, vector search degrades gracefully to BM25-only
and reports retrieval_mode="bm25_only" explicitly (never silently claims hybrid).
"""
import os
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), '..'))

from app.db.session import SessionLocal
from app.services.chatbot.knowledge_service import KnowledgeService

QUERIES = [
    ("A: Internet/Wi-Fi",   "My laptop cannot access the company internet"),
    ("B: VPN",              "I cannot establish a secure connection from home"),
    ("C: Password/MFA",     "My verification code is not working"),
    ("D: Printer",          "My computer cannot communicate with the office printer"),
    ("E: Keyword match",    "MFA TOTP authenticator failure 403"),
    ("F: Unrelated",        "What is the best recipe for chocolate cake"),
]

# Run the 6 benchmark queries through KnowledgeService.search and print RRF rankings.
def main():
    print(f"\n{'='*72}")
    print("PHASE 16 — HYBRID RAG RETRIEVAL EVALUATION")
    print(f"{'='*72}\n")

    ks = KnowledgeService.get_instance()
    print(f"Knowledge service ready: {ks.ready}")
    print(f"Chunks in BM25 index:    {len(ks.chunks)}")
    print(f"Document hash:           {(ks.document_hash or 'N/A')[:20]}...")
    print()

    db = SessionLocal()
    try:
        for label, query in QUERIES:
            print(f"── {label} {'─'*(60-len(label))}")
            print(f"   Query: \"{query}\"")

            result = ks.search(query=query, db=db)

            mode       = result['retrieval_mode']
            chunks     = result['chunks']
            bm25_cands = result['bm25_results']
            vec_cands  = result['vector_results']
            latency    = result['latency_ms']

            print(f"   Mode:          {mode}")
            print(f"   Latency:       {latency}ms")
            print(f"   BM25 cands:    {len(bm25_cands)}  |  Vector cands: {len(vec_cands)}")
            print(f"   RRF top-{len(chunks)} final:")

            if chunks:
                for c in chunks:
                    rrf = c.get('rrf_score', 0)
                    bm25r = c.get('bm25_rank', '-')
                    vecr  = c.get('vector_rank', '-')
                    print(f"     [rank {c['final_rank']}] {c['section_title']!r:48s} "
                          f"RRF={rrf:.5f}  bm25={bm25r}  vec={vecr}")
            else:
                print("     >> No results returned")
            print()
    finally:
        db.close()

    print(f"{'='*72}")
    print("Evaluation complete.")

if __name__ == "__main__":
    main()

"""
Retrieval evaluation script for Phase 16 Hybrid RAG.
Runs BM25-only search against the 6 required test queries and reports results.
(Vector search requires a live API key and DB connection, evaluated separately.)
"""
import sys
import time

sys.path.append('backend')

from app.services.chatbot.bm25_service import BM25Index
from app.services.chatbot.document_loader import DocumentLoader
from app.services.chatbot.text_chunker import TextChunker

PDF_PATH = 'backend/app/knowledge_base/Smart_IT_Helpdesk_Knowledge_Base.pdf'

# Build chunk list
pages  = DocumentLoader(PDF_PATH).load_pdf()
chunks = TextChunker().chunk_pages(pages)

# Enrich chunks with chunk_index
for i, c in enumerate(chunks):
    c['chunk_index'] = i
    c['db_id'] = None

bm25 = BM25Index(chunks)

queries = [
    ("A: Internet/Wi-Fi",   "My laptop cannot access the company internet"),
    ("B: VPN",              "I cannot establish a secure connection from home"),
    ("C: Password/MFA",     "My verification code is not working"),
    ("D: Printer",          "My computer cannot communicate with the office printer"),
    ("E: Keyword match",    "MFA TOTP authenticator failure 403"),
    ("F: Unrelated",        "What is the best recipe for chocolate cake"),
]

print(f"\n{'='*70}")
print("PHASE 16 — BM25 RETRIEVAL EVALUATION")
print(f"{'='*70}")
print(f"PDF: {PDF_PATH}")
print(f"Total chunks in BM25 index: {len(chunks)}")
print()

for label, query in queries:
    t0 = time.monotonic()
    results = bm25.search(query, top_k=5)
    elapsed = round((time.monotonic() - t0) * 1000, 2)

    print(f"── {label} ──────────────────────────────────────────")
    print(f"   Query: \"{query}\"")
    print(f"   Latency: {elapsed}ms  |  Candidates: {len(results)}")
    if results:
        for r in results:
            print(f"   [{r['bm25_rank']}] {r['section_title']!r:50s}  score={r['bm25_score']:.4f}")
    else:
        print("   >> No results (correct for unrelated query)")
    print()

print(f"{'='*70}")
print("BM25 evaluation complete.")

"""
bm25_service.py — Dedicated BM25 lexical retrieval service.

Builds an in-memory BM25 index over the canonical KnowledgeChunk list
(the same chunks stored in PostgreSQL so chunk IDs align perfectly).

Key normalisation:
  Accepts chunks whose keys come from either:
    - TextChunker (title / section / content / pages / chunk_index)
    - PostgreSQL load (section_title / section_name / content / pages / chunk_index / db_id)
  Normalises all keys to section_title / section_name internally.

Returns ranked results with:
  - chunk_index (position in canonical list, used as shared ID with vector search)
  - db_id       (PostgreSQL knowledge_chunks.id, populated after DB insert)
  - bm25_score  (raw Okapi BM25)
  - bm25_rank   (1 = best)
  - section_title / section_name / content / pages
"""
import math
import re
import logging
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Okapi BM25 constants
# ---------------------------------------------------------------------------
_BM25_K1 = 1.5    # Term-frequency saturation
_BM25_B  = 0.75   # Document-length normalisation factor


def _tokenize(text: str) -> List[str]:
    """Lowercase, preserve hyphens (wi-fi, e-mail, vpn), split on whitespace/underscores."""
    cleaned = re.sub(r"[^\w\-\s]", " ", text.lower())
    return [t for t in re.split(r"[\s\-_]+", cleaned) if len(t) >= 2]


def _normalise(chunk: Dict[str, Any], index: int) -> Dict[str, Any]:
    """
    Return a fully-normalised chunk dict regardless of key origin.
    Sets chunk_index to `index` if not already present.
    """
    return {
        "chunk_index":   chunk.get("chunk_index", index),
        "db_id":         chunk.get("db_id"),
        "section_title": chunk.get("section_title") or chunk.get("title", ""),
        "section_name":  chunk.get("section_name")  or chunk.get("section", ""),
        "content":       chunk.get("content", ""),
        "pages":         chunk.get("pages", []),
    }


class BM25Index:
    """
    In-memory BM25 index built from a canonical list of chunk dicts.
    Both TextChunker output and PostgreSQL-loaded dicts are accepted.
    """

    def __init__(self, chunks: List[Dict[str, Any]]):
        # Normalise every chunk on ingestion
        self.chunks: List[Dict[str, Any]] = [_normalise(c, i) for i, c in enumerate(chunks)]
        self._doc_tokens: List[List[str]] = []
        self._df:   Dict[str, int]   = {}
        self._idf:  Dict[str, float] = {}
        self._avg_dl: float = 1.0
        self._build()

    # ── Index construction ────────────────────────────────────────────────────

    def _build(self) -> None:
        total_len = 0
        n = len(self.chunks)
        for chunk in self.chunks:
            title   = chunk["section_title"]
            section = chunk["section_name"]
            # Weight title 3× so exact article matches rank highest
            composite = f"{title} {title} {title} {section} {chunk['content']}"
            tokens = _tokenize(composite)
            self._doc_tokens.append(tokens)
            total_len += len(tokens)
            for tok in set(tokens):
                self._df[tok] = self._df.get(tok, 0) + 1

        self._avg_dl = total_len / n if n > 0 else 1.0

        # Okapi BM25 IDF
        for tok, df in self._df.items():
            self._idf[tok] = math.log((n - df + 0.5) / (df + 0.5) + 1.0)

        logger.info(
            f"BM25 index built: {n} docs, vocab={len(self._df)}, avg_dl={self._avg_dl:.1f}"
        )

    # ── Query ─────────────────────────────────────────────────────────────────

    def search(self, query: str, top_k: int = 10) -> List[Dict[str, Any]]:
        """
        Return up to top_k chunks ranked by BM25 score (descending).
        Each result dict has:
          chunk_index, db_id, section_title, section_name,
          content, pages, bm25_score, bm25_rank
        """
        q_tokens = _tokenize(query)
        if not q_tokens:
            return []

        raw_scores: List[tuple] = []

        for idx, doc_toks in enumerate(self._doc_tokens):
            dl = len(doc_toks)
            tf_dict: Dict[str, int] = {}
            for t in doc_toks:
                tf_dict[t] = tf_dict.get(t, 0) + 1

            score = 0.0
            for qt in q_tokens:
                if qt in tf_dict:
                    freq = tf_dict[qt]
                    idf  = self._idf.get(qt, 0.1)
                    num   = freq * (_BM25_K1 + 1.0)
                    denom = freq + _BM25_K1 * (1.0 - _BM25_B + _BM25_B * dl / self._avg_dl)
                    score += idf * num / denom

            # Exact substring boost: if any query term appears in the article title
            title_lower = self.chunks[idx]["section_title"].lower()
            if any(qt in title_lower for qt in q_tokens if len(qt) > 3):
                score += 2.0

            if score > 0.0:
                raw_scores.append((idx, score))

        raw_scores.sort(key=lambda x: x[1], reverse=True)

        results = []
        for rank, (idx, sc) in enumerate(raw_scores[:top_k]):
            c = self.chunks[idx]
            results.append({
                "chunk_index":   c["chunk_index"],
                "db_id":         c.get("db_id"),
                "section_title": c["section_title"],
                "section_name":  c["section_name"],
                "content":       c["content"],
                "pages":         c["pages"],
                "bm25_score":    round(sc, 4),
                "bm25_rank":     rank + 1,
            })

        return results

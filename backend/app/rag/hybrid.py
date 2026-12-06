"""Hybrid retrieval and reranking (ROADMAP §11).

Pure-vector search misses exact terms (names, error codes, identifiers), while
pure-keyword search misses paraphrase. Hybrid retrieval fuses both, then an
optional reranker reorders the merged set.

All implementations are dependency-free and deterministic so results are
reproducible in tests and CI.
"""

from __future__ import annotations

import math
import re
import threading
from collections.abc import Sequence
from threading import RLock

from app.rag.errors import InvalidQueryError, InvalidTopKError
from app.rag.types import Chunk, VectorSearchResult

_TOKEN = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    """a an the of to in on for and or is are was were be been being with by as at from
    it its this that these those than then so such but if into over under""".split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.casefold()) if t not in _STOPWORDS]


class BM25Index:
    """Okapi BM25 keyword index over chunk text.

    BM25 is the standard lexical ranking function: it rewards rare terms
    (IDF), saturates repeated matches (k1), and normalizes by document
    length (b).
    """

    def __init__(self, *, k1: float = 1.5, b: float = 0.75) -> None:
        if k1 < 0:
            raise ValueError("k1 must be non-negative")
        if not 0 <= b <= 1:
            raise ValueError("b must be between 0 and 1")
        self.k1 = k1
        self.b = b
        self._chunks: dict[str, Chunk] = {}
        self._freqs: dict[str, dict[str, int]] = {}
        self._doc_len: dict[str, int] = {}
        self._doc_freq: dict[str, int] = {}
        self._lock = RLock()

    def index(self, chunks: Sequence[Chunk]) -> None:
        with self._lock:
            for chunk in chunks:
                if chunk.chunk_id in self._chunks:
                    continue
                tokens = tokenize(chunk.text)
                counts: dict[str, int] = {}
                for token in tokens:
                    counts[token] = counts.get(token, 0) + 1
                self._chunks[chunk.chunk_id] = chunk.model_copy(deep=True)
                self._freqs[chunk.chunk_id] = counts
                self._doc_len[chunk.chunk_id] = len(tokens)
                for term in counts:
                    self._doc_freq[term] = self._doc_freq.get(term, 0) + 1

    def search(self, query: str, top_k: int) -> list[VectorSearchResult]:
        if not isinstance(query, str) or not query.strip():
            raise InvalidQueryError("Query must contain non-whitespace text.")
        if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
            raise InvalidTopKError("top_k must be a positive integer.")
        terms = tokenize(query)
        with self._lock:
            if not self._chunks or not terms:
                return []
            total_docs = len(self._chunks)
            avg_len = sum(self._doc_len.values()) / total_docs or 1.0
            scored: list[tuple[float, Chunk]] = []
            for chunk_id, counts in self._freqs.items():
                length = self._doc_len[chunk_id] or 1
                score = 0.0
                for term in terms:
                    freq = counts.get(term, 0)
                    if not freq:
                        continue
                    doc_freq = self._doc_freq.get(term, 0)
                    # Standard BM25 IDF with +0.5 smoothing (always positive).
                    idf = math.log(
                        1 + (total_docs - doc_freq + 0.5) / (doc_freq + 0.5)
                    )
                    denominator = freq + self.k1 * (
                        1 - self.b + self.b * length / avg_len
                    )
                    score += idf * (freq * (self.k1 + 1)) / denominator
                if score > 0:
                    scored.append((score, self._chunks[chunk_id]))
        scored.sort(key=lambda pair: (-pair[0], pair[1].chunk_id))
        return [
            VectorSearchResult(chunk=chunk.model_copy(deep=True), score=score)
            for score, chunk in scored[:top_k]
        ]


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[VectorSearchResult]],
    *,
    top_k: int,
    k: int = 60,
) -> list[VectorSearchResult]:
    """Fuse ranked lists using Reciprocal Rank Fusion.

    RRF combines rankings by position rather than raw score, so it needs no
    score normalization between a cosine similarity and a BM25 score — which
    are on entirely different scales.
    """
    if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
        raise InvalidTopKError("top_k must be a positive integer.")
    if k < 1:
        raise ValueError("k must be at least 1")
    fused: dict[str, float] = {}
    seen: dict[str, Chunk] = {}
    for ranking in rankings:
        for position, result in enumerate(ranking, start=1):
            chunk_id = result.chunk.chunk_id
            fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (k + position)
            seen.setdefault(chunk_id, result.chunk)
    ordered = sorted(fused.items(), key=lambda pair: (-pair[1], pair[0]))
    return [
        VectorSearchResult(chunk=seen[chunk_id].model_copy(deep=True), score=score)
        for chunk_id, score in ordered[:top_k]
    ]


class HybridVectorStore:
    """Vector store decorator adding BM25 keyword search fused via RRF.

    Implements the same ``VectorStore`` protocol as the wrapped store, so it is
    a drop-in replacement anywhere a vector store is injected.
    """

    def __init__(self, vector_store, *, candidate_multiplier: int = 3) -> None:
        if candidate_multiplier < 1:
            raise ValueError("candidate_multiplier must be at least 1")
        self._vector_store = vector_store
        self._keyword_index = BM25Index()
        self._multiplier = candidate_multiplier
        # Thread-local so concurrent retrievals cannot observe each other's
        # query text if this store is ever shared across threads.
        self._state = threading.local()

    @property
    def _last_query(self) -> str | None:
        return getattr(self._state, "query", None)

    def index(
        self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]
    ) -> None:
        self._vector_store.index(chunks, vectors)
        self._keyword_index.index(chunks)

    def set_query_text(self, query: str | None) -> None:
        """Provide the raw query so the keyword arm can run.

        The ``VectorStore`` protocol only passes an embedded vector, so the
        text is supplied out of band by :class:`HybridRetriever`.
        """
        self._state.query = query

    def search(
        self, query_vector: Sequence[float], top_k: int
    ) -> list[VectorSearchResult]:
        candidates = top_k * self._multiplier
        dense = self._vector_store.search(query_vector, candidates)
        query = self._last_query
        if not query:
            return dense[:top_k]
        lexical = self._keyword_index.search(query, candidates)
        if not lexical:
            return dense[:top_k]
        return reciprocal_rank_fusion([dense, lexical], top_k=top_k)


class LexicalOverlapReranker:
    """Rerank results by term overlap with the query.

    A deterministic stand-in for a cross-encoder: it re-scores the shortlist by
    how much of the query's vocabulary each chunk actually contains, which
    demotes chunks that matched only on embedding proximity.
    """

    def rerank(
        self, query: str, results: Sequence[VectorSearchResult], *, top_k: int
    ) -> list[VectorSearchResult]:
        if not isinstance(query, str) or not query.strip():
            raise InvalidQueryError("Query must contain non-whitespace text.")
        if not isinstance(top_k, int) or isinstance(top_k, bool) or top_k < 1:
            raise InvalidTopKError("top_k must be a positive integer.")
        query_terms = set(tokenize(query))
        if not query_terms:
            return list(results)[:top_k]
        rescored: list[tuple[float, VectorSearchResult]] = []
        for result in results:
            chunk_terms = set(tokenize(result.chunk.text))
            overlap = len(query_terms & chunk_terms) / len(query_terms)
            # Blend retrieval score with lexical evidence.
            combined = 0.5 * overlap + 0.5 * _normalize(result.score)
            rescored.append((combined, result))
        rescored.sort(key=lambda pair: (-pair[0], pair[1].chunk.chunk_id))
        return [
            VectorSearchResult(chunk=item.chunk.model_copy(deep=True), score=round(score, 6))
            for score, item in rescored[:top_k]
        ]


def _normalize(score: float) -> float:
    """Squash an arbitrary score into 0..1 without assuming its scale."""
    if score <= 0:
        return 0.0
    return score / (1.0 + score) if score > 1 else score

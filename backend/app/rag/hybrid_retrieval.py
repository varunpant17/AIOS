"""Retriever with hybrid search and reranking (ROADMAP §11).

Extends the baseline ``Retriever`` behaviour: it passes the raw query text to a
:class:`HybridVectorStore` so the keyword arm can run, then reranks the fused
shortlist before returning a ``RAGContext``.
"""

from __future__ import annotations

from app.observability.interfaces import Observability
from app.rag.errors import InvalidTopKError
from app.rag.hybrid import HybridVectorStore, LexicalOverlapReranker
from app.rag.interfaces import EmbeddingProvider
from app.rag.retrieval import Retriever
from app.rag.types import RAGContext, RetrievedChunk, VectorSearchResult


class HybridRetriever(Retriever):
    """Retriever that fuses dense and lexical matches, then reranks."""

    def __init__(
        self,
        embedding_provider: EmbeddingProvider,
        vector_store: HybridVectorStore,
        *,
        top_k: int = 5,
        reranker: LexicalOverlapReranker | None = None,
        observability: Observability | None = None,
    ) -> None:
        super().__init__(
            embedding_provider,
            vector_store,
            top_k=top_k,
            observability=observability,
        )
        self._hybrid_store = vector_store
        self._reranker = reranker

    def retrieve(self, query: str, *, top_k: int | None = None) -> RAGContext:
        # Supply the query text out of band; the VectorStore protocol only
        # receives an embedded vector.
        self._hybrid_store.set_query_text(query if isinstance(query, str) else None)
        try:
            context = super().retrieve(query, top_k=top_k)
        finally:
            self._hybrid_store.set_query_text(None)

        if self._reranker is None or not context.retrieved_chunks:
            return context

        effective_top_k = top_k if top_k is not None else self._top_k
        if (
            not isinstance(effective_top_k, int)
            or isinstance(effective_top_k, bool)
            or effective_top_k < 1
        ):
            raise InvalidTopKError("top_k must be a positive integer.")

        shortlist = [
            VectorSearchResult(chunk=item.chunk, score=item.score)
            for item in context.retrieved_chunks
        ]
        reranked = self._reranker.rerank(query, shortlist, top_k=effective_top_k)
        retrieved = [
            RetrievedChunk(
                chunk=match.chunk,
                document_id=match.chunk.document_id,
                source=match.chunk.source,
                score=match.score,
                metadata=dict(match.chunk.metadata),
            )
            for match in reranked
        ]
        return RAGContext(
            query=context.query,
            retrieved_chunks=retrieved,
            retrieved_at=context.retrieved_at,
            metadata={**context.metadata, "reranked": True, "result_count": len(retrieved)},
        )

"""Provider-neutral retrieval-augmented generation foundations."""

from app.rag.advanced_chunking import (
    SentenceWindowChunker,
    StructureAwareChunker,
    estimate_tokens,
)
from app.rag.chunking import FixedSizeChunker
from app.rag.embeddings import DeterministicHashEmbeddingProvider
from app.rag.errors import (
    ChunkingError,
    EmbeddingError,
    InvalidChunkError,
    InvalidDocumentError,
    InvalidQueryError,
    InvalidTopKError,
    RAGError,
    RetrievalError,
    VectorDimensionError,
    VectorStoreError,
)
from app.rag.ingestion import IngestionService
from app.rag.interfaces import Chunker, EmbeddingProvider, VectorStore
from app.rag.hybrid import (
    BM25Index,
    HybridVectorStore,
    LexicalOverlapReranker,
    reciprocal_rank_fusion,
)
from app.rag.hybrid_retrieval import HybridRetriever
from app.rag.retrieval import Retriever
from app.rag.types import (
    Chunk,
    Document,
    RAGContext,
    RetrievedChunk,
    VectorSearchResult,
)
from app.rag.vector_store import InMemoryVectorStore

__all__ = [
    "BM25Index",
    "Chunk",
    "Chunker",
    "ChunkingError",
    "DeterministicHashEmbeddingProvider",
    "Document",
    "EmbeddingError",
    "EmbeddingProvider",
    "FixedSizeChunker",
    "HybridRetriever",
    "HybridVectorStore",
    "InMemoryVectorStore",
    "IngestionService",
    "InvalidChunkError",
    "InvalidDocumentError",
    "InvalidQueryError",
    "InvalidTopKError",
    "LexicalOverlapReranker",
    "RAGContext",
    "RAGError",
    "RetrievedChunk",
    "RetrievalError",
    "Retriever",
    "SentenceWindowChunker",
    "StructureAwareChunker",
    "VectorDimensionError",
    "VectorSearchResult",
    "VectorStore",
    "VectorStoreError",
    "estimate_tokens",
    "reciprocal_rank_fusion",
]

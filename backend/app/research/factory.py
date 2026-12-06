"""Composition root for the Research Assistant application.

Builds a ``ResearchService`` wired to in-memory foundations. Swap individual
ports (embedding provider, vector store, search backend, stores) for durable
implementations without changing the service — see ROADMAP milestone M-P1.
"""

from __future__ import annotations

from app.agents import AgentRuntime
from app.core.config import settings
from app.llm.manager import LLMManager
from app.memory import InMemoryMemoryStore, MemoryService
from app.observability.interfaces import Observability
from app.planning.simple import SimplePlanner
from app.rag.advanced_chunking import SentenceWindowChunker
from app.rag.embeddings import DeterministicHashEmbeddingProvider
from app.rag.hybrid import HybridVectorStore, LexicalOverlapReranker
from app.rag.hybrid_retrieval import HybridRetriever
from app.rag.ingestion import IngestionService
from app.rag.retrieval import Retriever
from app.rag.vector_store import InMemoryVectorStore
from app.reflection.simple import SimpleReflector
from app.research.service import ResearchService
from app.research.store import InMemoryResearchStore, ResearchStore
from app.research.tools import SearchBackend, WebFetchTool, WebSearchTool
from app.tools.gateway import ToolGateway
from app.tools.policy import AllowListToolPolicy
from app.tools.registry import ToolRegistry


def build_tool_registry(search_backend: SearchBackend | None = None) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register_many([WebSearchTool(search_backend), WebFetchTool()])
    return registry


def build_tool_gateway(
    registry: ToolRegistry,
    *,
    observability: Observability | None = None,
) -> ToolGateway:
    policy = AllowListToolPolicy({"web_search", "web_fetch"})
    return ToolGateway(registry, policy, observability=observability)


def build_research_service(
    *,
    llm_manager: LLMManager | None = None,
    search_backend: SearchBackend | None = None,
    observability: Observability | None = None,
    embedding_dimensions: int = 256,
    max_workers: int = 4,
    store: ResearchStore | None = None,
) -> ResearchService:
    """Construct a Research Assistant service.

    Sessions go to ``store`` when given (the HTTP app passes the PostgreSQL
    store); otherwise to a process-local in-memory store.
    """
    manager = llm_manager or LLMManager(
        observability=observability,
        fallback_models=tuple(settings.FALLBACK_LLM_MODELS),
        model_cooldown_seconds=settings.LLM_MODEL_COOLDOWN_SECONDS,
    )
    runtime = AgentRuntime(observability=observability)
    planner = SimplePlanner(observability=observability)

    embedding_provider = DeterministicHashEmbeddingProvider(dimensions=embedding_dimensions)
    # Sentence-aware chunking keeps retrieved spans readable; hybrid search adds
    # exact-term matching that pure embeddings miss.
    chunker = SentenceWindowChunker(max_tokens=200)
    reranker = LexicalOverlapReranker()

    def index_factory() -> tuple[IngestionService, Retriever]:
        """Build an isolated index per research session.

        Each session gets its own vector store so that documents ingested for
        one session can never be retrieved into another (cross-session leak).
        """
        vector_store = HybridVectorStore(InMemoryVectorStore())
        return (
            IngestionService(
                chunker, embedding_provider, vector_store, observability=observability
            ),
            HybridRetriever(
                embedding_provider,
                vector_store,
                reranker=reranker,
                observability=observability,
            ),
        )

    memory_service = MemoryService(InMemoryMemoryStore(), observability=observability)
    reflector = SimpleReflector(observability=observability)

    return ResearchService(
        store if store is not None else InMemoryResearchStore(),
        runtime,
        manager,
        planner,
        index_factory,
        reflector=reflector,
        memory_service=memory_service,
        max_workers=max_workers,
    )

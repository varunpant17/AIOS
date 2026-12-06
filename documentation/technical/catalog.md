# AIOS — Component & Capability Catalog

Version: 1.0 · Last updated: 2026-09-30

A structured index of every subsystem, its public building blocks, HTTP surface,
data models, configuration, and error taxonomy. Use it as a quick reference and
as the map for wiring foundations to HTTP.

Status legend: ✅ live / HTTP-exposed · 🧩 foundation (library-only, in-memory,
unit-tested, consumed by the Research Assistant but with no dedicated HTTP
surface) · ⬜ placeholder.

---

## 1. Capability catalog

| # | Capability | Package | Status | Key entry points |
|---|------------|---------|--------|------------------|
| 0 | App foundation (factory, lifespan, health, security headers) | [`app/main.py`](../../backend/app/main.py) | ✅ | `create_app`, `/health/live`, `/health/ready` |
| 0 | Core (config, DB lifecycle, security, immutability) | [`app/core`](../../backend/app/core) | ✅ | `Settings`, `initialize_database`, `get_current_user` |
| — | User management + auth (JWT, OAuth2, Argon2, RBAC) | routers/services/repositories/models | ✅ | `/api/v1/users*` |
| 1 | LLM abstraction (provider-neutral gateway) | [`app/llm`](../../backend/app/llm) | 🧩 | `LLMManager`, `GeminiProvider` |
| 2 | Agent runtime (definitions, state machine) | [`app/agents`](../../backend/app/agents) | 🧩 | `AgentRuntime`, `LLMAgent` |
| 3 | Tools (registry, allow-list, gateway, budget) | [`app/tools`](../../backend/app/tools) | 🧩 | `ToolGateway`, `ToolRegistry` |
| 4 | MCP integration (stdio bridge/adapter/client) | [`app/mcp`](../../backend/app/mcp) | 🧩 | `MCPToolBridge`, `MCPToolAdapter` |
| 5 | Observability (run lifecycle, event sinks) | [`app/observability`](../../backend/app/observability) | 🧩 | `ObservabilityService`, `operation_run` |
| 6 | RAG (chunk → embed → index → retrieve) | [`app/rag`](../../backend/app/rag) | 🧩 | `IngestionService`, `Retriever` |
| 7 | Memory (immutable store/service) | [`app/memory`](../../backend/app/memory) | 🧩 | `MemoryService`, `InMemoryMemoryStore` |
| 8 | Planning (deterministic planner) | [`app/planning`](../../backend/app/planning) | 🧩 | `SimplePlanner` |
| 8 | Reflection (structured assessment) | [`app/reflection`](../../backend/app/reflection) | 🧩 | `SimpleReflector` |
| 9 | Workflow engine (versioned lifecycle) | [`app/workflows`](../../backend/app/workflows) | 🧩 | `WorkflowService`, `InMemoryWorkflowStore` |
| 10 | Multi-agent + A2A messaging | [`app/multi_agent`](../../backend/app/multi_agent) | 🧩 | `MultiAgentService`, `AgentRouter` |
| 11 | Evaluation (datasets, runs, metrics) | [`app/evaluation`](../../backend/app/evaluation) | 🧩 | `EvaluationService`, `BasicMetric` |
| — | Knowledge | removed | ⬜ | empty placeholder package, deleted |
| — | Runtime | removed | ⬜ | empty placeholder package, deleted |
| ★ | **Research Assistant application** (coordinator/researcher/analyst/reviewer/synthesizer, research pipeline, depth modes, quality scoring) | [`app/research`](../../backend/app/research) | ✅ | `ResearchService`, `build_research_service`, `/api/v1/research*` |
| ★ | **Web UI** (zero-dependency SPA) | [`app/static`](../../backend/app/static) | ✅ | served at `/`, assets under `/static` |

---

## 2. HTTP endpoint catalog

Base prefix: `/api/v1`. Health endpoints are mounted at the app root.

| Method | Path | Auth | Request | Response | Notes |
|--------|------|------|---------|----------|-------|
| GET | `/` | none | — | `{message}` | Root banner (hidden in prod) |
| GET | `/health/live` | none | — | `ApplicationHealthResponse` | Liveness |
| GET | `/health/ready` | none | — | `ApplicationHealthResponse` | 200 ready / 503 not ready |
| GET | `/api/v1/health/` | none | — | `MessageResponse` | Simple health |
| POST | `/api/v1/health/check` | none | `HealthRequest` | `MessageResponse` | Validation demo |
| POST | `/api/v1/users` | none | `UserCreate` | `UserResponse` | 409 on duplicate email |
| POST | `/api/v1/users/login` | none | `OAuth2PasswordRequestForm` | `Token` | 401 on bad creds |
| GET | `/api/v1/users/me` | user | — | `UserResponse` | Current profile |
| GET | `/api/v1/users` | admin | — | `list[UserResponse]` | Admin-only listing |
| GET | `/api/v1/users/{id}` | self or admin | — | `UserResponse` | 404 if missing |
| PUT | `/api/v1/users/{id}` | self or admin | `UserUpdate` | `UserResponse` | 404 if missing |
| DELETE | `/api/v1/users/{id}` | admin | — | — | 404 if missing |
| POST | `/api/v1/research` | user | `ResearchRequest` | `ResearchSession` | Start a session; `wait=true` runs synchronously |
| GET | `/api/v1/research/{id}` | user | — | `ResearchSession` | Full session incl. sources/evidence/claims/report |
| GET | `/api/v1/research/{id}/status` | user | — | `ResearchStatusResponse` | Status + progress events |
| GET | `/api/v1/research/{id}/sources` | user | — | `list[Source]` | Tracked sources |
| GET | `/api/v1/research/{id}/report` | user | — | `ResearchReport` | 409 until the report is ready |
| POST | `/api/v1/research/{id}/cancel` | user | — | `ResearchSession` | No-op on terminal sessions |

Auth dependencies: `get_current_user` (authenticated + active), `get_current_admin`
(is_admin), `_require_self_or_admin` (owner or admin).

---

## 3. Data model catalog

### 3.1 Persisted ORM model

**`User`** — table `users` ([`app/models/user.py`](../../backend/app/models/user.py))

| Column | Type | Constraints |
|--------|------|-------------|
| id | Integer | PK |
| email | String(255) | unique, indexed, not null |
| hashed_password | String | not null (Argon2) |
| full_name | String(100) | not null |
| is_active | Boolean | default `True` |
| is_admin | Boolean | default `False`, not null |
| created_at | DateTime | UTC-naive default |
| updated_at | DateTime | UTC-naive, on-update |

### 3.2 API schemas ([`app/schemas`](../../backend/app/schemas))

- `UserCreate` — email, password (8–128), full_name (1–100)
- `UserUpdate` — full_name, is_active
- `UserResponse` — id, email, full_name, is_active, is_admin, created_at, updated_at (`from_attributes`)
- `Token` — access_token, token_type
- `HealthRequest` — name, city
- `ApplicationHealthResponse` — status, app_name, version, environment, initialized, shutting_down
- `MessageResponse` — message

### 3.3 Foundation domain models (in-memory, immutable Pydantic)

| Package | Core models |
|---------|-------------|
| llm | `Message`/`MessageRole`, `LLMRequest`, `LLMResponse`, `StructuredOutputConfig`, `LLMCapability` |
| agents | `AgentDefinition`, `AgentContext`, `AgentState`, `AgentEvent`, `AgentResult`, `AgentExecutionStatus` |
| tools | `ToolDefinition`, `ToolResult`, `ToolExecutionContext`, `ToolErrorInfo`, `ToolErrorCode` |
| mcp | `MCPServerConfig`, `MCPToolSpec`, `MCPCallResult`, `MCPConnectionState` |
| rag | `Document`, `Chunk`, `VectorSearchResult`, `RetrievedChunk`, `RAGContext` |
| memory | `Memory`, `MemoryQuery`, `MemoryResult`, `MemoryType`, `MemoryScope` |
| planning | `Plan`, `PlanStep`, `PlanStepSpec`, `PlanStatus`, `PlanStepStatus` |
| reflection | `ReflectionResult`, `ReflectionOutcome` |
| workflows | `Workflow`, `WorkflowStep`, `StepResult`, `WorkflowContext`, `WorkflowStatus`, `WorkflowStepStatus` |
| multi_agent | `AgentTask`, `AgentMessage`, `AgentTaskStatus`, `AgentMessageType` |
| evaluation | `EvaluationDataset`, `EvaluationCase`, `EvaluationResult`, `EvaluationRun`, `EvaluationSummary`, `EvaluationRunStatus` |
| observability | `RunContext`, `ObservabilityEvent`, `RunStatus`, `EventType` |
| research | `ResearchBrief`, `ResearchSession`, `Source`, `Evidence`, `Claim`, `Citation`, `ResearchReport`, `ReportSection`, `ProgressEvent`, `ResearchMode`, `ResearchStatus`, `SourceType`, `OutputFormat` |

---

## 4. Subsystem class catalog (foundations)

### 4.1 llm/
| Class / symbol | Role |
|----------------|------|
| `LLMProvider` (protocol) | provider-neutral contract: `generate`, `capabilities`, `provider_name` |
| `LLMManager` | gateway; resolves provider, emits observability, returns `LLMResponse` |
| `RetryPolicy` / `is_retryable` | exponential backoff + jitter; retries only transient errors |
| `UsageTracker` / `UsageBudget` | token accounting, cost estimation, hard budgets |
| `ProviderRegistry` | register/instantiate providers; lazy factory + cache |
| `create_provider_registry` | registers `"google"` → `GeminiProvider` |
| `GeminiProvider` | maps AIOS ⇄ Google GenAI; normalizes errors + usage |
| `PromptManager` / `SYSTEM_PROMPT` | default system instruction source |

### 4.2 agents/
| Class | Role |
|-------|------|
| `BaseAgent` | abstract `run(context, event_sink)` |
| `LLMAgent` | one-shot agent over `LLMManager` |
| `AgentRuntime` | sync executor; owns state, transitions, observability |

State machine: `CREATED → RUNNING → COMPLETED | FAILED | CANCELLED`.

### 4.3 tools/
| Class | Role |
|-------|------|
| `BaseTool` | tool contract (name, description, input/output model, execute) |
| `ToolRegistry` | in-process catalog; atomic batch registration |
| `ToolPolicy` / `AllowListToolPolicy` | deny-by-default allow-list authorization |
| `ToolGateway` | validate → authorize → budget → execute → normalize |

### 4.4 mcp/
| Class | Role |
|-------|------|
| `MCPClientPort` / `SDKStdioMCPClient` | sync facade over async MCP SDK (stdio) |
| `MCPToolAdapter` | wraps a remote tool as a local `BaseTool` |
| `MCPToolBridge` | connect → discover_and_register → close |

### 4.5 rag/
| Class | Role |
|-------|------|
| `FixedSizeChunker` | deterministic char-window chunking |
| `SentenceWindowChunker` | token-aware chunking that never splits mid-sentence |
| `StructureAwareChunker` | paragraph-aware chunking, subdivides oversized blocks |
| `DeterministicHashEmbeddingProvider` | local hash embeddings (testing) |
| `InMemoryVectorStore` | cosine similarity search |
| `BM25Index` | Okapi BM25 lexical index |
| `HybridVectorStore` | fuses dense + BM25 results via Reciprocal Rank Fusion |
| `LexicalOverlapReranker` | reranks a shortlist by query-term overlap |
| `IngestionService` | chunk → embed → index |
| `Retriever` / `HybridRetriever` | embed query → search → (rerank) → `RAGContext` |

### 4.6 memory/
| Class | Role |
|-------|------|
| `InMemoryMemoryStore` | validated storage by id; substring + scope search |
| `MemoryService` | orchestration (`remember`/`recall`), observability |

### 4.7 planning/ + reflection/
| Class | Role |
|-------|------|
| `SimplePlanner` | normalize specs → validated `Plan` |
| `SimpleReflector` | build `ReflectionResult` from assessment |

### 4.8 workflows/
| Class | Role |
|-------|------|
| `WorkflowService` | create/execute/cancel/delete; sequential step loop |
| `InMemoryWorkflowStore` | versioned store, optimistic concurrency |
| `DeterministicStepExecutor` | test executor returning preconfigured `StepResult` |

### 4.9 multi_agent/
| Class | Role |
|-------|------|
| `InMemoryAgentRegistry` | agent discovery/identity |
| `AgentRouter` | resolve by `agent_id` or unique capability |
| `InMemoryA2AChannel` | per-recipient mailbox send/receive |
| `MultiAgentService` | bounded delegation around `AgentRuntime` |

### 4.10 evaluation/
| Class | Role |
|-------|------|
| `ExactMatchEvaluator` / `ContainsEvaluator` / `ThresholdEvaluator` | per-case judgments |
| `BasicMetric` | aggregate → `EvaluationSummary` |
| `InMemoryEvaluationStore` | versioned run store |
| `EvaluationService` | orchestrate dataset → run → metrics |

### 4.11 observability/
| Class | Role |
|-------|------|
| `ObservabilityService` | run lifecycle + event emission |
| `InMemoryEventSink` | thread-safe event list |
| `operation_run` / `safe_*` | telemetry-safe scoping and emission |
| `redact` / `redact_metadata` | strips PII and secrets before events are emitted |

### 4.12 research/ (application layer)
| Class / symbol | Role |
|----------------|------|
| `build_brief` | deterministic request → validated `ResearchBrief` |
| `coordinator_agent` | interprets the request into sub-questions |
| `researcher_agent` | extracts attributed facts from evidence |
| `analyst_agent` | compares evidence, surfaces trade-offs/contradictions |
| `reviewer_agent` | quality control: support, coverage, unsupported claims |
| `synthesizer_agent` | writes the final cited Markdown report |
| `WebSearchTool` / `WebFetchTool` | research tools via `ToolGateway` (SSRF-guarded) |
| `InMemoryResearchStore` | thread-safe session store |
| `ResearchService` | orchestrates the pipeline in a bounded thread pool |
| `build_research_service` | composition root wiring all foundations |
| `profile_for` (modes) | maps `ResearchMode` to top_k / sub-questions / rerun policy |
| `render` (rendering) | Markdown / HTML / JSON report output |
| `score_source` (reliability) | heuristic source reliability scoring |

Pipeline: `understand → plan → gather → retrieve → extract → analyze → review → synthesize → assess`
(deep modes may run one quality-gated re-research pass).

| Quality module | Role |
|----------------|------|
| `detect_conflicts` | flags contradicting evidence across sources (polarity/negation) |
| `score_research` | citation accuracy, coverage, supported-claim ratio, overall score |

---

## 5. Configuration catalog (environment / `.env`)

Loaded by `Settings` in [`app/core/config.py`](../../backend/app/core/config.py).

| Variable | Type / default | Notes |
|----------|----------------|-------|
| APP_NAME | str (required) | — |
| APP_VERSION | str (required) | — |
| APP_DESCRIPTION | str (required) | — |
| DATABASE_URL | str (required, secret) | SQLAlchemy URL |
| SECRET_KEY | str (required, secret) | ≥32 chars & non-placeholder in prod |
| ACCESS_TOKEN_EXPIRE_MINUTES | int > 0 | JWT expiry |
| ENVIRONMENT | development / test / production | guards behavior |
| DEBUG | bool = False | must be False outside development |
| CORS_ORIGINS | list[str] = [] | wildcard forbidden |
| TRUSTED_HOSTS | list[str] = [] | required & explicit in prod |
| GEMINI_API_KEY | str? (secret) | provider auth |
| DEFAULT_LLM_MODEL | str = gemini-flash-latest | default model |
| FALLBACK_LLM_MODELS | list[str] = ["gemini-flash-latest", "gemini-flash-lite-latest"] | models tried in order when the default is overloaded, rate limited, timing out, or retired |
| LLM_TIMEOUT_SECONDS | float = 30 | per-request LLM timeout |
| LLM_MODEL_COOLDOWN_SECONDS | float = 120 | how long an overloaded model is skipped (0 disables) |
| DEFAULT_LLM_PROVIDER | str = google | default provider |

Production guards (validator): DEBUG off, explicit CORS/TRUSTED_HOSTS, strong SECRET_KEY.

---

## 6. Error taxonomy catalog

| Domain | Base error | Notable members |
|--------|-----------|-----------------|
| llm | `LLMError` | `LLMAuthenticationError`, `LLMInvalidRequestError`, `LLMRateLimitError`, `LLMTimeoutError`, `LLMProviderUnavailableError`, `LLMProviderResponseError` |
| agents | — | `AgentStateTransitionError`, `AgentExecutionError`, `AgentLLMError` |
| tools | — | `DuplicateToolError`, `ToolNotFoundError`, `ToolInputValidationError`, `ToolInvocationError` (+`ToolErrorCode`) |
| mcp | `MCPClientError` | `MCPConnectionFailure`, `MCPDiscoveryFailure`, `MCPInvocationFailure`, `MCPTimeoutFailure`, `MCPInvalidResponseFailure` |
| rag | `RAGError` | `InvalidDocumentError`, `InvalidChunkError`, `InvalidQueryError`, `InvalidTopKError`, `ChunkingError`, `EmbeddingError`, `VectorStoreError`, `VectorDimensionError`, `RetrievalError` |
| memory | `MemoryError` | `InvalidMemoryError`, `MemoryNotFoundError`, `DuplicateMemoryError`, `InvalidMemoryQueryError`, `MemoryStoreError` |
| planning | `PlannerError` | `InvalidPlanError`, `InvalidPlanStepError` |
| reflection | `ReflectionError` | `InvalidReflectionError`, `ReflectorError` |
| workflows | — | `WorkflowConcurrencyError`, `StepExecutionError` (+ lifecycle guards) |
| multi_agent | — | `MissingAgentCapabilityError`, `AmbiguousAgentCapabilityError` |
| evaluation | `EvaluationError` | `DatasetValidationError`, `EvaluatorError`, `EvaluationRunError`, `EvaluationStoreError` |
| observability | — | `RunTransitionError` |

---

## 7. Test suite catalog

Located in [`backend/tests`](../../backend/tests) (Python `unittest`). Run:
`cd backend && uv run python -m unittest discover -s tests -v`.

| Suite | Covers |
|-------|--------|
| `test_llm_foundation.py` | LLM gateway, registry, provider mapping |
| `test_agent_runtime.py` | agent state machine + runtime |
| `test_tool_system.py` | registry, policy, gateway, budget |
| `test_mcp_integration.py` | bridge/adapter/client |
| `test_observability.py` | run lifecycle, sinks, safe wrappers |
| `test_rag_foundation.py` | chunk/embed/index/retrieve |
| `test_memory_foundation.py` | memory store/service |
| `test_planning_reflection_foundation.py` | planner + reflector |
| `test_workflow_foundation.py` | workflow engine lifecycle |
| `test_multi_agent_foundation.py` | registry/router/A2A/delegation |
| `test_evaluation_foundation.py` | datasets/runs/metrics |
| `test_deployment_foundation.py` | prod config guards / deployment |
| `test_research_foundation.py` | research brief, store, tools, full pipeline (fake LLM) |
| `test_research_quality.py` | conflict detection, quality metrics, reflection stage |
| `test_features_completion.py` | mode profiles, report rendering, reliability, redaction |
| `test_resilience_foundation.py` | LLM retry/backoff/fallback, usage+budgets, tool timeouts |
| `test_rag_advanced.py` | token-aware chunking, BM25, RRF fusion, hybrid retrieval, reranking |

---

## Related documents

- [Flow Diagrams](./flow-diagram.md)
- [Sequence Diagrams](./sequence-diagram.md)
- [Interactive HTML documentation](./aios-documentation.html)
- [Test Cases](../other/test-cases.md)

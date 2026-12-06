# AIOS — Flow Diagrams

Version: 1.0 · Last updated: 2026-09-30

This document captures the runtime and data flows across AIOS
(AI Enterprise Operating System). Diagrams use [Mermaid](https://mermaid.js.org/)
and render natively on GitHub and in the accompanying
[interactive HTML](./aios-documentation.html).

Legend:

- **Solid boxes** = implemented and HTTP-exposed today.
- **Dashed / noted boxes** = AI foundations (library-level, in-memory adapters,
  unit-tested). They are now consumed by the Research Assistant application,
  but most have no dedicated HTTP surface of their own.

---

## 1. System context (C4 level 1)

```mermaid
flowchart TB
    client([Client / API Consumer])
    subgraph AIOS["AIOS Backend (FastAPI)"]
        http[HTTP Layer<br/>routers + middleware]
        svc[Service Layer]
        repo[Repository Layer]
        research[Research Assistant<br/>application]
        ai[AI Foundations<br/>in-memory libraries]
    end
    db[(PostgreSQL)]
    gemini[[Google Gemini API]]
    mcp[[External MCP Servers<br/>stdio]]

    client -->|JWT / OAuth2| http
    http --> svc --> repo --> db
    http -->|/api/v1/research| research
    research --> ai
    ai -.-> gemini
    ai -.-> mcp
```

---

## 2. Layered architecture flow (live path)

```mermaid
flowchart LR
    A[Client] --> B[FastAPI Router<br/>routers/]
    B --> C[Service<br/>services/]
    C --> D[Repository<br/>repositories/]
    D --> E[SQLAlchemy ORM<br/>models/]
    E --> F[(PostgreSQL)]

    B -. validation .-> S[Pydantic Schemas<br/>schemas/]
    B -. auth deps .-> G[core/security.py]
    C -. hashing + JWT .-> G
    subgraph Core["core/ (cross-cutting)"]
        G
        CFG[config.py<br/>Settings]
        DBM[database.py<br/>engine lifecycle]
    end
```

Each layer has a single responsibility:

| Layer | Responsibility |
|-------|----------------|
| Router | HTTP request/response, validation, auth dependencies |
| Service | Business logic, password hashing, token generation |
| Repository | CRUD / SQLAlchemy queries |
| Model | ORM table definition |
| Core | Settings, DB engine lifecycle, security, immutability |

---

## 3. Application lifecycle (startup / shutdown)

```mermaid
flowchart TD
    start([Uvicorn starts]) --> factory[create_app]
    factory --> lifespan{lifespan enter}
    lifespan --> init[initialize_database<br/>DATABASE_URL]
    init -->|SELECT 1 ok| ready[lifecycle.initialized = true]
    init -->|fails| degraded[log error<br/>stay not_ready]
    ready --> serve[[Serve requests]]
    degraded --> serve
    serve --> stop{lifespan exit}
    stop --> cleanup[dispose_database]
    cleanup --> done([Shutdown complete])
```

Health endpoints reflect this state:

- `GET /health/live` → always `alive` (process is up).
- `GET /health/ready` → `ready` only when `initialized && !shutting_down && check_database()`.

---

## 4. Authentication & authorization flow

```mermaid
flowchart TD
    login[POST /api/v1/users/login<br/>OAuth2PasswordRequestForm] --> verify{verify_password<br/>Argon2}
    verify -->|invalid| e401[401 Unauthorized]
    verify -->|valid| token[create_access_token<br/>sub=email, exp]
    token --> client[Client stores JWT]

    client --> req[Protected request<br/>Authorization: Bearer]
    req --> decode[decode_access_token]
    decode -->|invalid/expired| e401
    decode --> lookup[UserRepository.get_user_by_email]
    lookup -->|missing| e401
    lookup -->|inactive| e403[403 Forbidden]
    lookup -->|active| authz{authorization}
    authz -->|get_current_user| ok[Handler runs]
    authz -->|get_current_admin<br/>is_admin required| adminok[Handler runs]
    authz -->|self-or-admin<br/>_require_self_or_admin| selfok[Handler runs]
```

---

## 5. AI execution flow (agent → LLM → tools → MCP)

> Foundation path. Wired in library code and tests; not yet exposed via HTTP.

```mermaid
flowchart TD
    ctx[AgentContext<br/>user_input, goal, conversation] --> rt[AgentRuntime.execute]
    rt --> state[Create AgentState<br/>status=CREATED]
    state --> run[transition RUNNING<br/>emit AGENT_STARTED]
    run --> agent[BaseAgent.run<br/>e.g. LLMAgent]
    agent --> build[Build messages<br/>system + goal + history + input]
    build --> mgr[LLMManager.generate]
    mgr --> reg[ProviderRegistry.get<br/>'google']
    reg --> prov[GeminiProvider.generate]
    prov --> api[[Gemini API]]
    api --> resp[LLMResponse]
    resp --> done[transition COMPLETED<br/>emit AGENT_COMPLETED]
    done --> result[AgentResult]

    agent -. optional tool use .-> gw[ToolGateway.invoke]
    gw --> tools[(ToolRegistry)]
    gw --> pol[AllowListToolPolicy]
    gw --> budget[reserve_invocation budget]
    gw --> exec[BaseTool.execute]
    exec -. MCP tool .-> adapter[MCPToolAdapter]
    adapter --> mcpc[SDKStdioMCPClient]
    mcpc --> ext[[External MCP Server]]
```

Notes:

- `AgentRuntime` can hold a `ToolGateway` but does **not** itself orchestrate an
  iterative tool loop; tool use flows through the gateway explicitly.
- Every step emits observability events via telemetry-safe wrappers.

---

## 6. Tool invocation pipeline

```mermaid
flowchart LR
    call[ToolGateway.invoke<br/>name, args, context] --> lookup{registry.get}
    lookup -->|missing| f1[ToolResult.failed<br/>TOOL_NOT_FOUND]
    lookup --> val{validate_arguments<br/>Pydantic}
    val -->|invalid| f2[ToolResult.failed<br/>INPUT_VALIDATION]
    val --> authz{policy.is_allowed}
    authz -->|denied| f3[ToolResult.failed<br/>NOT_ALLOWED]
    authz --> bud{reserve_invocation<br/>budget}
    bud -->|exceeded| f4[ToolResult.failed<br/>BUDGET_EXCEEDED]
    bud --> exec[tool.execute]
    exec --> safe[_json_safe<br/>allow_nan=false]
    safe --> ok[ToolResult.succeeded]
    exec -->|raises| f5[ToolResult.failed<br/>normalized]
```

---

## 7. MCP integration flow (external tools over stdio)

```mermaid
flowchart TD
    cfg[MCPServerConfig<br/>command, args, env, cwd] --> bridge[MCPToolBridge.connect]
    bridge --> client[SDKStdioMCPClient.connect<br/>portal + session worker]
    client --> disc[discover_and_register]
    disc --> list[client.list_tools<br/>paginated]
    list --> spec[MCPToolSpec per tool]
    spec --> adapt[MCPToolAdapter<br/>server__tool]
    adapt --> reg[(ToolRegistry.register)]
    reg --> gw[ToolGateway can now<br/>invoke like any tool]

    gw --> callremote[MCPToolAdapter.execute]
    callremote --> ct[client.call_tool]
    ct --> srv[[External MCP Server]]
    srv --> res[MCPCallResult<br/>is_error, output]
    res -->|error| err[ToolInvocationError<br/>MCP_* code]
    res -->|ok| out[return output]
```

---

## 8. RAG pipeline (chunk → embed → index → retrieve)

```mermaid
flowchart LR
    subgraph Ingest["IngestionService.ingest"]
        doc[Document] --> chunk[FixedSizeChunker.chunk]
        chunk --> emb[EmbeddingProvider.embed_many]
        emb --> idx[VectorStore.index]
    end
    subgraph Retrieve["Retriever.retrieve"]
        q[query] --> qe[embed query]
        qe --> search[VectorStore.search<br/>cosine top_k]
        search --> rc[RetrievedChunk +<br/>RAGContext]
    end
    idx --> store[(InMemoryVectorStore)]
    store --> search
```

---

## 9. Planning → Workflow → Reflection

```mermaid
flowchart TD
    goal[Goal + step specs] --> plan[SimplePlanner.plan]
    plan --> planobj[Plan<br/>ordered PlanSteps]
    planobj --> create[WorkflowService.create]
    create --> wf[Workflow<br/>status=PENDING]
    wf --> exec[WorkflowService.execute]
    exec --> claim[store.claim_pending<br/>PENDING to RUNNING]
    claim --> loop{next PENDING step?}
    loop -->|yes| step[run step via StepExecutor]
    step -->|success| loop
    step -->|failure| failed[Workflow FAILED]
    loop -->|none left| completed[Workflow COMPLETED]
    completed --> reflect[SimpleReflector.reflect]
    failed --> reflect
    reflect --> assess[ReflectionResult<br/>outcome + recommendations]
```

Workflow state machine:

```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> RUNNING
    PENDING --> CANCELLING
    RUNNING --> COMPLETED
    RUNNING --> FAILED
    RUNNING --> CANCELLING
    CANCELLING --> CANCELLED
    COMPLETED --> [*]
    FAILED --> [*]
    CANCELLED --> [*]
```

---

## 10. Multi-agent delegation (A2A)

```mermaid
flowchart TD
    req[MultiAgentService.delegate<br/>requester, payload, capability] --> resolve[AgentRouter.resolve]
    resolve --> reg[(InMemoryAgentRegistry)]
    resolve --> task[AgentTask PENDING]
    task --> running[task RUNNING<br/>emit AGENT_TASK_STARTED]
    running --> msg[AgentMessage TASK_REQUEST]
    msg --> chan[InMemoryA2AChannel.send/receive]
    chan --> agentctx[Build AgentContext]
    agentctx --> exec[AgentRuntime.execute target]
    exec -->|completed| ok[task COMPLETED]
    exec -->|error| fail[task FAILED]
```

---

## 11. Evaluation run

```mermaid
flowchart TD
    ds[EvaluationDataset + actuals] --> svc[EvaluationService.evaluate]
    svc --> run[EvaluationRun CREATED]
    run --> persist[store.create_run]
    persist --> start[run RUNNING]
    start --> iter{for each case}
    iter --> ev[Evaluator.evaluate<br/>ExactMatch / Contains / Threshold]
    ev --> res[EvaluationResult]
    res --> iter
    iter -->|case error| pf[synthetic fail +<br/>run FAILED]
    iter -->|all done| agg[BasicMetric.aggregate]
    agg --> summary[EvaluationSummary<br/>pass_rate, avg_score]
    summary --> comp[run COMPLETED]
```

---

## 12. Observability (cross-cutting)

```mermaid
flowchart LR
    op[operation_run<br/>reuse or start run] --> emit[safe_emit events]
    emit --> sink[(InMemoryEventSink)]
    op -->|success| complete[complete_run]
    op -->|exception| failrun[fail_run]

    subgraph Producers
        P1[planning]
        P2[workflows]
        P3[agents]
        P4[tools/mcp]
        P5[rag]
        P6[memory]
        P7[multi_agent]
        P8[evaluation]
        P9[llm]
    end
    P1 & P2 & P3 & P4 & P5 & P6 & P7 & P8 & P9 --> op
```

Run lifecycle: `RUNNING → COMPLETED | FAILED | CANCELLED`. Events are only
accepted while a run is `RUNNING`. `safe_*` wrappers guarantee telemetry never
breaks core execution.

---

## 13. Research Assistant pipeline (application layer)

The product layer built on top of every foundation above. Exposed at
`/api/v1/research` and executed in a bounded in-process thread pool.

```mermaid
flowchart TD
    req[POST /api/v1/research<br/>authenticated] --> brief[build_brief<br/>→ ResearchBrief]
    brief --> coord[Coordinator agent<br/>→ sub-questions]
    coord --> plan[SimplePlanner<br/>→ Plan]
    plan --> gather[Gather sources<br/>→ RAG ingestion]
    gather --> retrieve[Retriever<br/>→ Evidence + citations]
    retrieve --> extract[Researcher agent<br/>→ attributed findings]
    extract --> analyze[Analyst agent<br/>→ analysis + Claim]
    analyze --> review[Reviewer agent<br/>→ gaps / support]
    review --> synth[Synthesizer agent<br/>→ cited Markdown report]
    synth --> done[ResearchSession<br/>COMPLETED]
    done --> mem[(Working memory)]
```

Session lifecycle:
`PENDING → PLANNING → RESEARCHING → ANALYZING → REVIEWING → SYNTHESIZING → COMPLETED | FAILED | CANCELLED`.

Coordinator and Researcher steps are advisory: if either fails the pipeline
degrades gracefully (falls back to the original question / raw evidence) rather
than failing the session.

---

## Related documents

- [Component & Capability Catalog](./catalog.md)
- [Sequence Diagrams](./sequence-diagram.md)
- [Interactive HTML documentation](./aios-documentation.html)
- [Test Cases](../other/test-cases.md)

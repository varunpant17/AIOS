# AIOS — Sequence Diagrams

Version: 1.0 · Last updated: 2026-09-30

Interaction-level sequences for the key flows in AIOS. Diagrams use
[Mermaid](https://mermaid.js.org/) `sequenceDiagram` and render on GitHub and in
the [interactive HTML](./aios-documentation.html).

Contents:

1. [User registration](#1-user-registration)
2. [Login & JWT issuance](#2-login--jwt-issuance)
3. [Authenticated request (self-or-admin)](#3-authenticated-request-self-or-admin)
4. [Application startup / readiness](#4-application-startup--readiness)
5. [Agent execution](#5-agent-execution)
6. [Tool invocation](#6-tool-invocation-via-gateway)
7. [MCP discovery & remote call](#7-mcp-discovery--remote-tool-call)
8. [RAG ingestion & retrieval](#8-rag-ingestion--retrieval)
9. [Workflow execution](#9-workflow-execution)
10. [Multi-agent delegation](#10-multi-agent-delegation-a2a)
11. [Evaluation run](#11-evaluation-run)

---

## 1. User registration

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant R as users router
    participant S as UserService
    participant Sec as core.security
    participant Repo as UserRepository
    participant DB as PostgreSQL

    C->>R: POST /api/v1/users (UserCreate)
    R->>S: get_user_by_email(email)
    S->>Repo: get_user_by_email
    Repo->>DB: SELECT ... WHERE email
    DB-->>Repo: row or none
    alt email exists
        R-->>C: 409 Conflict
    else new email
        R->>S: create_user(...)
        S->>Sec: hash_password(password)
        Sec-->>S: argon2 hash
        S->>Repo: create_user(User)
        Repo->>DB: INSERT + COMMIT
        DB-->>Repo: user row
        Repo-->>S: User
        S-->>R: User
        R-->>C: 201 UserResponse
    end
```

---

## 2. Login & JWT issuance

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant R as users router
    participant S as UserService
    participant Sec as core.security
    participant Repo as UserRepository

    C->>R: POST /users/login (OAuth2PasswordRequestForm)
    R->>S: login_user(email, password)
    S->>Repo: get_user_by_email(email)
    Repo-->>S: User or none
    alt not found or bad password
        S->>Sec: verify_password(plain, hash)
        Sec-->>S: false
        S-->>R: None
        R-->>C: 401 Unauthorized
    else valid
        S->>Sec: create_access_token(sub=email)
        Sec-->>S: JWT
        S-->>R: Token(access_token, bearer)
        R-->>C: 200 Token
    end
```

---

## 3. Authenticated request (self-or-admin)

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant R as users router
    participant Sec as core.security
    participant Repo as UserRepository

    C->>R: GET /users/{id} (Authorization: Bearer)
    R->>Sec: get_current_user(token)
    Sec->>Sec: decode_access_token
    alt invalid / expired
        Sec-->>C: 401 Unauthorized
    else valid
        Sec->>Repo: get_user_by_email(sub)
        Repo-->>Sec: User
        alt inactive
            Sec-->>C: 403 Forbidden
        else active
            Sec-->>R: current_user
            R->>R: _require_self_or_admin(current_user, id)
            alt not owner and not admin
                R-->>C: 403 Forbidden
            else authorized
                R->>Repo: get_user(id)
                Repo-->>R: User or none
                alt missing
                    R-->>C: 404 Not Found
                else found
                    R-->>C: 200 UserResponse
                end
            end
        end
    end
```

---

## 4. Application startup / readiness

```mermaid
sequenceDiagram
    autonumber
    participant U as Uvicorn
    participant App as FastAPI (lifespan)
    participant DBM as core.database
    actor Probe as Readiness probe

    U->>App: startup
    App->>DBM: initialize_database(DATABASE_URL)
    DBM->>DBM: create engine + sessionmaker
    DBM->>DBM: SELECT 1
    alt success
        DBM-->>App: engine
        App->>App: lifecycle.initialized = true
    else failure
        DBM-->>App: raise (logged)
        App->>App: stays not initialized
    end
    Probe->>App: GET /health/ready
    App->>DBM: check_database()
    DBM-->>App: bool
    App-->>Probe: 200 ready / 503 not_ready
    U->>App: shutdown
    App->>DBM: dispose_database()
```

---

## 5. Agent execution

```mermaid
sequenceDiagram
    autonumber
    participant Caller
    participant RT as AgentRuntime
    participant A as LLMAgent
    participant PM as PromptManager
    participant M as LLMManager
    participant Reg as ProviderRegistry
    participant P as GeminiProvider
    participant O as Observability
    participant API as Gemini API

    Caller->>RT: execute(agent, context)
    RT->>RT: create AgentState (CREATED)
    RT->>RT: transition RUNNING
    RT->>O: safe_emit AGENT_STARTED
    RT->>A: run(context, event_sink)
    A->>PM: system prompt
    A->>A: build messages (system+goal+history+input)
    A->>O: emit LLM_INVOKED
    A->>M: generate(LLMRequest)
    M->>O: emit LLM_REQUEST
    M->>Reg: get("google")
    Reg-->>M: GeminiProvider
    M->>P: generate(request)
    P->>API: generate_content
    API-->>P: content + usage
    P-->>M: LLMResponse
    M->>O: emit LLM_RESPONSE
    M-->>A: LLMResponse
    A-->>RT: response.content (str)
    RT->>RT: transition COMPLETED
    RT->>O: safe_emit AGENT_COMPLETED
    RT-->>Caller: AgentResult
```

---

## 6. Tool invocation (via gateway)

```mermaid
sequenceDiagram
    autonumber
    participant Caller
    participant GW as ToolGateway
    participant Reg as ToolRegistry
    participant Pol as AllowListToolPolicy
    participant Ctx as ToolExecutionContext
    participant T as BaseTool
    participant O as Observability

    Caller->>GW: invoke(name, args, context)
    GW->>O: emit TOOL_REQUEST
    GW->>Reg: get(name)
    alt not found
        GW-->>Caller: ToolResult.failed(TOOL_NOT_FOUND)
    else found
        GW->>T: validate_arguments(args)
        alt invalid
            GW-->>Caller: ToolResult.failed(INPUT_VALIDATION)
        else valid
            GW->>Pol: is_allowed(definition, context)
            alt denied
                GW-->>Caller: ToolResult.failed(NOT_ALLOWED)
            else allowed
                GW->>Ctx: reserve_invocation(limit)
                alt budget exceeded
                    GW-->>Caller: ToolResult.failed(BUDGET_EXCEEDED)
                else within budget
                    GW->>T: execute(args, context)
                    T-->>GW: output
                    GW->>GW: _json_safe(output)
                    GW->>O: emit TOOL_RESPONSE
                    GW-->>Caller: ToolResult.succeeded(output)
                end
            end
        end
    end
```

---

## 7. MCP discovery & remote tool call

```mermaid
sequenceDiagram
    autonumber
    participant Br as MCPToolBridge
    participant Cl as SDKStdioMCPClient
    participant Reg as ToolRegistry
    participant Ad as MCPToolAdapter
    participant GW as ToolGateway
    participant Srv as External MCP Server

    Br->>Cl: connect()
    Cl->>Srv: spawn stdio session
    Br->>Cl: list_tools() (paginated)
    Cl->>Srv: tools/list
    Srv-->>Cl: tool specs
    Cl-->>Br: MCPToolSpec[]
    loop each tool
        Br->>Ad: build adapter (server__tool)
        Br->>Reg: register(adapter)
    end
    Note over GW,Ad: later, at call time
    GW->>Ad: execute(args, context)
    Ad->>Cl: call_tool(name, args)
    Cl->>Srv: tools/call
    Srv-->>Cl: CallToolResult
    Cl-->>Ad: MCPCallResult(is_error, output)
    alt is_error
        Ad-->>GW: raise ToolInvocationError(MCP_*)
    else ok
        Ad-->>GW: output
    end
```

---

## 8. RAG ingestion & retrieval

```mermaid
sequenceDiagram
    autonumber
    participant Ing as IngestionService
    participant Ch as FixedSizeChunker
    participant Emb as EmbeddingProvider
    participant VS as InMemoryVectorStore
    participant Ret as Retriever
    actor Q as Query caller

    Note over Ing,VS: Ingestion
    Ing->>Ch: chunk(document)
    Ch-->>Ing: Chunk[]
    Ing->>Emb: embed_many(texts)
    Emb-->>Ing: vectors[]
    Ing->>VS: index(chunks, vectors)
    VS-->>Ing: ok

    Note over Q,VS: Retrieval
    Q->>Ret: retrieve(query, top_k)
    Ret->>Emb: embed(query)
    Emb-->>Ret: query_vector
    Ret->>VS: search(query_vector, top_k)
    VS-->>Ret: VectorSearchResult[] (cosine)
    Ret-->>Q: RAGContext(retrieved_chunks)
```

---

## 9. Workflow execution

```mermaid
sequenceDiagram
    autonumber
    participant Caller
    participant WS as WorkflowService
    participant St as InMemoryWorkflowStore
    participant Ex as StepExecutor
    participant O as Observability

    Caller->>WS: create(plan, inputs)
    WS->>St: create(Workflow PENDING)
    Caller->>WS: execute(workflow_id)
    WS->>O: start run
    WS->>St: claim_pending() PENDING->RUNNING
    WS->>O: emit WORKFLOW_STARTED
    loop while pending step exists
        WS->>St: mark step RUNNING
        WS->>O: emit WORKFLOW_STEP_STARTED
        WS->>Ex: execute(step)
        Ex-->>WS: StepResult
        alt success
            WS->>St: step COMPLETED (+ outputs)
            WS->>O: emit WORKFLOW_STEP_COMPLETED
        else failure
            WS->>St: workflow FAILED
            WS->>O: emit WORKFLOW_STEP_FAILED + WORKFLOW_FAILED
        end
    end
    WS->>St: workflow COMPLETED
    WS->>O: emit WORKFLOW_COMPLETED
    WS-->>Caller: Workflow
```

---

## 10. Multi-agent delegation (A2A)

```mermaid
sequenceDiagram
    autonumber
    participant MAS as MultiAgentService
    participant Rt as AgentRouter
    participant Reg as AgentRegistry
    participant Ch as InMemoryA2AChannel
    participant RT as AgentRuntime
    participant O as Observability

    MAS->>O: start run
    MAS->>Reg: requester exists?
    MAS->>Rt: resolve(agent_id | capability)
    Rt->>Reg: lookup
    Rt-->>MAS: AgentDefinition (target)
    MAS->>MAS: AgentTask PENDING -> persist
    MAS->>O: emit AGENT_TASK_CREATED
    MAS->>MAS: task RUNNING
    MAS->>O: emit AGENT_TASK_STARTED
    MAS->>Ch: send(AgentMessage TASK_REQUEST)
    MAS->>Ch: receive(recipient, task_id)
    Ch-->>MAS: AgentMessage
    MAS->>RT: execute(target, AgentContext)
    alt completed
        RT-->>MAS: AgentResult COMPLETED
        MAS->>O: emit AGENT_TASK_COMPLETED
    else error
        RT-->>MAS: error / non-completed
        MAS->>O: emit AGENT_TASK_FAILED + fail run
    end
```

---

## 11. Evaluation run

```mermaid
sequenceDiagram
    autonumber
    participant Caller
    participant ES as EvaluationService
    participant St as InMemoryEvaluationStore
    participant Ev as Evaluator
    participant Me as BasicMetric
    participant O as Observability

    Caller->>ES: evaluate(dataset, actuals)
    ES->>ES: validate (one actual per case)
    ES->>St: create_run(CREATED)
    ES->>St: update_run(RUNNING)
    ES->>O: emit run started
    loop each case
        ES->>Ev: evaluate(case, actual)
        Ev-->>ES: EvaluationResult
        alt case error
            ES->>Me: aggregate(partial)
            ES->>St: update_run(FAILED + error)
            ES->>O: emit failure
            ES-->>Caller: EvaluationRun FAILED
        end
    end
    ES->>Me: aggregate(results)
    Me-->>ES: EvaluationSummary
    ES->>St: update_run(COMPLETED + summary)
    ES->>O: emit run completed
    ES-->>Caller: EvaluationRun COMPLETED
```

---

## 12. Research Assistant session (application layer)

End-to-end sequence for `POST /api/v1/research`. The five agent roles each run
one bounded execution through `AgentRuntime`.

```mermaid
sequenceDiagram
    autonumber
    actor C as Client
    participant R as research router
    participant S as ResearchService
    participant St as InMemoryResearchStore
    participant P as SimplePlanner
    participant I as IngestionService
    participant Rt as Retriever
    participant A as Agents (runtime + LLM)
    participant M as MemoryService

    C->>R: POST /api/v1/research (JWT)
    R->>R: build_brief() → ResearchBrief
    R->>S: submit(brief, documents)
    S->>St: create(session PENDING)
    S-->>C: ResearchSession (202-style, async)

    Note over S: executed in a bounded thread pool
    S->>A: Coordinator → sub-questions
    S->>P: plan(goal, steps)
    P-->>S: Plan
    S->>I: ingest(document) per source
    S->>Rt: retrieve(question, top_k)
    Rt-->>S: RAGContext → Evidence + citation markers
    S->>A: Researcher → attributed findings
    S->>A: Analyst → analysis + Claim
    S->>A: Reviewer → gaps / support notes
    S->>A: Synthesizer → cited Markdown report
    S->>St: save(session COMPLETED)
    S->>M: remember(working memory)

    C->>R: GET /api/v1/research/{id}/report
    R->>S: get(session_id)
    S-->>C: ResearchReport (409 if not ready)
```

Failure handling: Coordinator and Researcher steps degrade gracefully; any other
stage failure marks the session `FAILED` with a recorded error and progress trail.

---

## Related documents

- [Flow Diagrams](./flow-diagram.md)
- [Component & Capability Catalog](./catalog.md)
- [Interactive HTML documentation](./aios-documentation.html)
- [Test Cases](../other/test-cases.md)

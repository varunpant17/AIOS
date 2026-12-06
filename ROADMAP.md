# AIOS → Research Assistant — Master Roadmap & Task List

This document is the single source of truth for what AIOS is, what has been
built, what changed most recently, and everything we plan to build to turn the
**AIOS platform** into an enterprise-grade **Research Assistant** application.

## How to read this

- **AIOS platform** = reusable infrastructure/capabilities (already built).
- **Research Assistant** = the product/application we build on top of AIOS.
- **Cross-cutting** = concerns that span every milestone (security, observability, cost…).

### Status legend

| Symbol | Meaning |
|--------|---------|
| ✅ | Done |
| 🔄 | In progress |
| ⬜ | Planned / not started |
| 💡 | Suggested addition (proposed by assistant, not in original vision) |

---

## Part 1 — Already done (AIOS platform)

The platform underneath is substantial. All foundational phases are complete
(library-level, mostly in-memory adapters, unit-tested).

| Phase | Capability | Status |
|-------|------------|--------|
| 0 | Foundation (FastAPI app factory, config, DB engine lifecycle, health) | ✅ |
| 1 | LLM abstraction (provider-neutral gateway, Gemini provider, registry) | ✅ |
| 2 | Agent runtime (definitions, state machine, sync execution) | ✅ |
| 3 | Tools (registry, allow-list policy, execution gateway, invocation budget) | ✅ |
| 4 | MCP integration (bridge/adapter/client for external MCP servers, stdio) | ✅ |
| 5 | Observability (run lifecycle, event sinks, context propagation) | ✅ |
| 6 | RAG (chunk → embed → index → retrieve; in-memory vector store) | ✅ |
| 7 | Memory (immutable memory store/service) | ✅ |
| 8 | Planning + Reflection (deterministic planner, structured reflection) | ✅ |
| 9 | Workflow engine (versioned lifecycle state machine) | ✅ |
| 10 | Multi-agent + A2A (registry, router, in-process messaging) | ✅ |
| 11 | Evaluation (datasets, cases, runs, metrics, versioned store) | ✅ |
| 12 | Deployment foundation (Dockerfile, non-root image, prod config guards) | ✅ |

> Reality check: these are **foundations with in-memory adapters**. They are not
> yet persisted, wired to HTTP, or production-durable. Turning them durable and
> exposed is the bulk of the work below.

---

## Part 2 — Updated in the most recent session

### 2.1 Analysis-driven fixes (correctness & security) — ✅

- [x] Add authentication to previously **unauthenticated** user endpoints
      (`GET /users` admin-only, `GET/PUT /users/{id}` self-or-admin,
      `DELETE /users/{id}` admin-only) — `app/routers/users.py`, `app/core/security.py`
- [x] Reject inactive users at authentication time (403) — `app/core/security.py`
- [x] Add `is_admin` RBAC flag to the `User` model + Alembic migration
      `b7c4e1f92a3d_add_is_admin_to_users.py`
- [x] Return `409` on duplicate email registration instead of a raw DB error
- [x] Harden input schemas (password 8–128, `full_name` length, expose `is_admin`) — `app/schemas/user.py`
- [x] Fix route shadowing + remove toy `greet`/`search`/`{name}` health endpoints — `app/routers/health.py`
- [x] Replace deprecated `datetime.utcnow` with timezone-aware helper — `app/models/user.py`
- [x] Update `README.md` to reflect the real module map and foundation status

### 2.2 Engineering hygiene & CI (Phase 0) — ✅

- [x] Ruff (lint + format), mypy, pytest, coverage config — `backend/pyproject.toml`
- [x] Dev dependency group (ruff, mypy, pytest, pytest-asyncio, pytest-cov, coverage, httpx, pre-commit)
- [x] GitHub Actions CI: lint → format-check → type-check → tests → secret scan — `.github/workflows/ci.yml`
- [x] pre-commit hooks (ruff, mypy, gitleaks, hygiene) — `.pre-commit-config.yaml`
- [x] gitleaks config — `.gitleaks.toml`
- [x] `.editorconfig`, `CONTRIBUTING.md`, `SECURITY.md`, `backend/Makefile`
- [x] Security-headers middleware (nosniff, X-Frame-Options, Referrer-Policy,
      COOP; HSTS + CSP in production) — `app/main.py`

### 2.4 Research Assistant vertical slice (in-memory) — ✅

The core product layer, built on the existing foundations (in-memory,
process-local, following the codebase's established patterns). Delivers a
working narrow research flow; hardening (persistence, real embeddings,
durable async, frontend) remains in later milestones.

- [x] Domain model: `ResearchBrief`, `Source`, `Evidence`, `Claim`, `Citation`,
      `ResearchReport`, `ResearchSession` — `app/research/types.py`
- [x] In-memory research session store — `app/research/store.py`
- [x] Deterministic research-request understanding (`build_brief`) — `app/research/brief.py`
- [x] Specialized agents (coordinator, researcher, analyst, reviewer, synthesizer)
      on the existing `AgentRuntime`/`LLMAgent` — `app/research/agents.py`
- [x] All five agent roles wired into the pipeline, with graceful degradation for
      the advisory coordinator/researcher steps — `app/research/service.py`
- [x] Research tools (`web_search`, `web_fetch`) via the `ToolGateway`, stdlib-only,
      with an SSRF guard — `app/research/tools.py`
- [x] Orchestration service: understand → plan → gather → retrieve (RAG) → extract →
      analyze → review → synthesize, in a bounded thread pool — `app/research/service.py`
- [x] Composition root wiring in-memory foundations — `app/research/factory.py`
- [x] REST API behind auth (`/research`, `/{id}`, `/status`, `/sources`, `/report`,
      `/cancel`) — `app/routers/v1/research.py`, `app/schemas/research.py`
- [x] Unit tests incl. a fake-LLM end-to-end run — `tests/test_research_foundation.py`
- [x] Optional dependency extras for upcoming milestones — `backend/pyproject.toml`
- [x] Refreshed generated docs (`documentation/`): capability/endpoint/data-model/test
      catalogs, research pipeline flow + sequence diagrams, interactive HTML

> Note: this slice advances the *application* portions of M1, M3, M4, M5, M8,
> M11, and M13 below at an in-memory maturity level. Each remains open until its
> durable/production items are done.

### 2.5 Reliability, research quality & advanced RAG — ✅

Built and **verified by execution** (189 tests passing).

**Reliability (M-P2 / M-P3 partial)**
- [x] Wall-clock **tool execution timeouts** in `ToolGateway` (daemon-thread bounded,
      returns `ToolErrorCode.TIMEOUT`) — `app/tools/gateway.py`
- [x] **LLM retry with exponential backoff + full jitter**, retrying only transient
      `LLMProviderUnavailableError` (timeout/rate-limit) — `app/llm/resilience.py`
- [x] **Provider fallback chain** (primary → fallbacks) — `app/llm/manager.py`
- [x] **Token usage & cost tracking** with optional hard budgets — `app/llm/usage.py`

**Research quality (M9 / M10 partial)**
- [x] **Conflict detection** across contradicting sources (polarity + negation) — `app/research/quality.py`
- [x] **Quality metrics**: citation accuracy, coverage, supported-claim ratio, overall score
- [x] **Reflection stage** wired to `SimpleReflector`, flagging `needs_more_research`
- [x] Session now records `conflicts`, `quality`, `reflection`

**Advanced RAG (M6 partial)**
- [x] **SentenceWindowChunker** (token-aware, never splits mid-sentence) and
      **StructureAwareChunker** (paragraph-aware) — `app/rag/advanced_chunking.py`
- [x] **BM25 keyword index** + **Reciprocal Rank Fusion** hybrid search — `app/rag/hybrid.py`
- [x] **LexicalOverlapReranker** and `HybridRetriever` — `app/rag/hybrid_retrieval.py`
- [x] Research pipeline upgraded to sentence chunking + hybrid retrieval + reranking

### 2.6 Feature completion, PII redaction & frontend — ✅

Verified by execution (215 tests passing).

**Finished previously-inert features** (declared but did nothing)
- [x] `ResearchMode` now drives real behaviour via depth profiles (top_k,
      sub-question budget, guidance, rerun policy) — `app/research/modes.py`
- [x] **Quality-gated re-research pass**: deeper modes retry once with a wider
      net when quality is below threshold — acts on `needs_more_research`
- [x] `OutputFormat` now renders genuinely different **Markdown / HTML / JSON**
      (HTML is escaped and rejects `javascript:` URLs) — `app/research/rendering.py`
- [x] `Source.reliability` populated by transparent heuristics — `app/research/reliability.py`
- [x] **Episodic memory**: completed sessions stored as `EPISODIC`, with
      `recall_prior_research()` for "what did we already research?"
- [x] Removed the empty `knowledge/` and `runtime/` placeholder packages

**Security**
- [x] **PII/secret redaction before telemetry emission** — emails, JWTs, bearer
      tokens, vendor API keys, card numbers, and connection-string credentials;
      sensitive key names replaced wholesale. Wired into `ObservabilityService`
      (`start_run` + `emit`) — `app/observability/redaction.py`
- [x] CSP tightened to allow first-party UI assets only

**Frontend (M14 — first pass)**
- [x] Zero-dependency SPA served by FastAPI at `/` — `app/static/`
      (no npm/build step, so it works in restricted networks)
- [x] Sign in / register, research composer (depth, format, max sources,
      inline documents), **live agent pipeline visualisation**, report view
      with copy/download, source explorer with reliability, quality metrics
      with conflicts and reflection, and an execution trace
- [x] XSS-safe rendering throughout (escape-then-format; HTML/JSON shown as text)

### 2.3 Immediate follow-ups (required before next work) — ⬜

- [ ] Run `cd backend && uv lock` and commit refreshed `uv.lock`
      (dev group + optional extras added → frozen Docker build needs an updated lock)
- [ ] Run `uv sync --dev`, `uv run pre-commit install`, `make check`
- [ ] Apply migration: `uv run alembic upgrade head`
- [ ] Bootstrap the first admin: `UPDATE users SET is_admin = true WHERE email = '…';`
- [ ] Triage first CI run (ruff/mypy may flag pre-existing code) and fix or tune

---

## Part 3 — Platform hardening (prerequisite for the application)

Turn foundations into durable, exposed, production-grade services.

### M-P1 — Persistence: replace in-memory stores — ⬜

- [ ] SQLAlchemy + Alembic adapter for **Memory** store (keep the existing port)
- [ ] SQLAlchemy + Alembic adapter for **Workflow** store (preserve optimistic versioning)
- [ ] SQLAlchemy + Alembic adapter for **Evaluation** store
- [ ] **Vector store** adapter: `pgvector` (Postgres) — 💡 or Qdrant/Weaviate option
- [ ] **Real embedding provider** (Gemini/OpenAI/local) to replace the deterministic test stub
- [ ] **Object storage** (S3/MinIO) for raw documents — 💡
- [ ] **Redis** for cache / rate limiting / token denylist / queues — 💡
- [ ] DB connection pooling (PgBouncer) + backups/PITR — 💡

### M-P2 — LLM layer for production — ⬜ (vision §22–25)

- [ ] Additional providers behind the existing port: OpenAI, Anthropic, Azure, Bedrock, Ollama/vLLM
- [ ] **Model routing** (task/cost/latency/context/capability-aware) — §23
- [x] **Model fallback** chain (primary → fallback → alt provider) — §24
- [x] Retries/backoff (stdlib, no new dependency), jitter — 💡
- [x] **Token usage & cost tracking** per call/run, with optional budgets — §40
- [ ] Structured-output validation of model responses — 💡
- [ ] **Context management**: budgeting, summarization, compression, token-aware retrieval — §25

### M-P3 — Async & reliability — ⬜ (vision §42–44)

- [ ] Durable async execution engine (Temporal — 💡, or ARQ/Dramatiq on Redis)
- [ ] Wall-clock **timeouts + cancellation** for agents, tools, workflows
      (✅ tool timeouts done in `ToolGateway`; agent/workflow timeouts open)
- [ ] **Checkpointing** & resume for long-running research — §43
- [ ] Retries, circuit breakers, idempotency keys, dead-letter handling — §42
- [ ] **Human-in-the-loop** approval pauses — §44

---

## Part 4 — Research Assistant application

### M1 — Research domain model — ⬜ (vision §8, §9, §13, §26, §33)

- [ ] `ResearchSession` entity (id, question, status, metrics, timestamps) — §13
- [ ] `Source` entity (title, URL, author, date, type, retrieved_at, content, reliability) — §8
- [ ] `Evidence` and `Claim` entities with `Claim → Evidence → Source` linkage — §9
- [ ] **Provenance** model: `Final Answer → Claim → Agent → Evidence → Source` — §33
- [ ] **Citation** model: `Claim → Evidence Span → Chunk → Source` — §26
- [ ] Source reliability scoring — 💡
- [ ] Persistence for all of the above (Postgres)

### M2 — Research request understanding — ⬜ (vision §2)

- [ ] Structured request parser (topic, goals, constraints, depth, format,
      time range, scope, domain, required/excluded sources, citation rules)
- [ ] Request → normalized `ResearchBrief` schema
- [ ] Clarification loop for ambiguous requests — 💡

### M3 — Coordinator agent & planning — ⬜ (vision §3, §4)

- [ ] **Coordinator agent** (orchestrator: understand → plan → delegate → track → synthesize)
- [ ] Research **planning** via existing Planning subsystem (subquestions, deps, expected output)
- [ ] Progress tracking + "request additional research" loop
- [ ] Final synthesis stage

### M4 — Specialized agents + A2A — ⬜ (vision §5, §19, §20, §21)

- [ ] **Researcher agent** (search, read, extract, track sources, flag conflicts) — §5.2
- [ ] **Analyst agent** (compare, find patterns/contradictions, draw supported conclusions) — §5.3
- [ ] **Reviewer agent** (factual support, citation correctness, coverage, hallucination checks) — §5.4
- [ ] Structured A2A messaging between agents (`AgentTask`/`AgentMessage`/`AgentResult`) — §19
- [ ] **Parallel research** (concurrent researchers + result aggregation) — §20
- [ ] Distributed agents via message broker (Kafka/Redis) — §21 (later)
- [ ] Per-agent evaluation (planning/tool-selection/coverage/reasoning quality) — §47

### M5 — Tools & MCP for research — ⬜ (vision §6, §7, §30)

- [ ] `WebSearchTool`, `WebFetchTool` — §6
- [ ] `DocumentReaderTool`, `PDFReaderTool`, `FileSearchTool` — §6
- [ ] `CalculatorTool`, `CodeExecutionTool` (sandboxed) — §6, 💡 sandboxing
- [ ] MCP connectors: web research, files, GitHub, Drive, Slack, databases — §7, §57
- [ ] **Web research pipeline**: search → fetch → extract → clean → dedupe → store — §30
- [ ] Content extraction (readability/trafilatura), robots.txt compliance, URL + content-hash dedup — 💡
- [ ] Tool **timeouts** and per-agent tool permissions (Agent A → web ✓, DB ✗) — §36

### M6 — Advanced RAG — ⬜ (vision §10, §11, §31)

- [ ] Token-aware / semantic / structure-aware / hierarchical chunking — §11
      (✅ token-aware `SentenceWindowChunker` + `StructureAwareChunker` done; semantic/hierarchical open)
- [ ] Metadata filtering, hybrid (keyword + vector), multi-query, query expansion — §11
      (✅ hybrid BM25+vector via RRF done; metadata filtering / multi-query / expansion open)
- [ ] **Reranking** (cross-encoder), relevance scoring, retrieval evaluation — §11
      (✅ `LexicalOverlapReranker` done; true cross-encoder open)
- [ ] Document relationships / **knowledge graph** / entity linking / claim graphs — §11, §31
- [ ] Contextual retrieval + token-aware context selection — §11, §25

### M7 — Memory tiers — ⬜ (vision §12, §14)

- [ ] **Working memory** (current session: question, plan, sources, findings, agent state)
- [ ] **Episodic memory** (past sessions: "what did we research, what sources, what conclusions")
- [ ] **Semantic memory** (long-term concepts, facts, entities, relationships)
- [ ] **Long-running research** tasks that update over time — §14

### M8 — Workflow orchestration — ⬜ (vision §18)

- [ ] Deterministic **research workflow** (understand → plan → search → retrieve →
      analyze → review → more-research? → synthesize → evaluate → finalize)
- [ ] Bridge workflow engine with the durable async engine (M-P3)
- [ ] Checkpoint each workflow step (ties to §43)

### M9 — Reflection & quality control — ⬜ (vision §15, §16, §32)

- [ ] Post-research **reflection** (completeness, gaps, missing evidence → action) — §15
      (✅ reflection stage + `needs_more_research` flag done; automatic re-research loop open)
- [ ] **Reviewer** structured checks (factual support, citation, coverage, freshness,
      source quality, hallucination) — §16
      (✅ deterministic metrics for support/citation/coverage done; freshness/source-quality open)
- [x] **Conflict detection** across sources (report disagreement + likely cause) — §32

### M10 — Evaluation & continuous quality — ⬜ (vision §17, §46, §48, §49)

- [ ] Research quality metrics (completeness, factual support, citation accuracy,
      retrieval quality, answer relevance, consistency, task completion) — §17
      (✅ deterministic citation-accuracy / coverage / support / conflict metrics done;
      LLM-judge and retrieval-quality metrics open)
- [ ] LLM-as-judge + RAGAS-style metrics + custom domain metrics — §17
- [ ] **Golden research benchmark dataset** run in CI to catch regressions — §46, 💡
- [ ] **Prompt/model versioning** — §48
- [ ] **Experimentation** framework (A/B models, prompts, retrieval strategies) — §49
- [ ] Evaluation dashboards — §17

### M11 — Report generation & citations — ⬜ (vision §26, §27)

- [ ] Structured report (exec summary, question, methodology, findings, analysis,
      comparison, contradictions, limitations, conclusion, sources) — §27
- [ ] Output formats: Markdown, HTML, PDF, DOCX, JSON — §27
- [ ] Inline **citations** traceable to evidence spans — §26

### M12 — Research modes & inputs — ⬜ (vision §28, §29, §58, §59)

- [ ] Modes: Quick, Deep, Academic, Technical, Competitive, Internal-Enterprise — §28
- [ ] **File-based research**: upload PDF/DOCX/TXT/CSV/PPTX → process → RAG → analyze — §29
- [ ] **Scheduled research** ("every Monday, research …") — §58
- [ ] **Change detection** (research only what changed vs. previous run) — §59

### M13 — Application API — ⬜ (vision §56)

- [ ] `POST /research`, `GET /research/{id}`, `/status`, `/sources`, `/report`, `/trace`, `POST /cancel` — §56
- [ ] Streaming progress (SSE/WebSocket) — §53
- [ ] Pagination/filtering, idempotency keys, RFC-9457 problem+json errors — 💡

---

## Part 5 — Cross-cutting concerns

### X1 — Security & tenancy — 🔄 (vision §36, §37)

- [x] Baseline auth + `is_admin` + inactive-user checks + security headers (done this session)
- [ ] Refresh-token rotation + reuse detection + revocation (Redis) — 💡
- [ ] Email verification, password reset, change-email flows — 💡
- [ ] MFA (TOTP), enterprise SSO/social login (OIDC/SAML) — 💡
- [ ] Full **RBAC/permissions** model (roles, scopes) beyond `is_admin` — §36, 💡
- [ ] **Multi-tenancy** (org scoping on every row/query; data isolation) — §37
- [ ] **Tool permissions** per agent — §36
- [ ] API keys / service accounts — 💡
- [ ] Rate limiting (global + strict on `/login`, `/research`) — §41
- [ ] Audit logging + provenance for privileged actions — §33, 💡
- [ ] Secrets manager (Vault/KMS/SOPS), least-privilege DB user + TLS — 💡
- [ ] Supply chain: Trivy/Grype scan, SBOM (Syft), signed images (cosign), CodeQL SAST — 💡
- [ ] Guardrails: PII redaction + content moderation on inputs/outputs — 💡
      (✅ PII/secret redaction on telemetry done; input/output moderation open)

### X2 — Observability & operability — ⬜ (vision §34, §35, §5)

- [ ] OpenTelemetry export (traces/metrics/logs) → Grafana/Tempo/Prometheus/Loki — 💡
- [ ] Bridge existing `EventSink` to an OTel sink
- [ ] Structured JSON logging (structlog) with request/trace-id correlation — 💡
- [ ] Sentry error tracking — 💡
- [ ] LLM observability/eval (Langfuse or Arize Phoenix) — 💡
- [ ] Full **research run trace** (agents, LLM, tools, MCP, retrievals, steps, memory, eval, errors) — §34
- [ ] **Trace visualization** UI — §35

### X3 — Cost & reliability — ⬜ (vision §39, §40, §42)

- [ ] Caching (LLM responses, embeddings, web pages, retrieval, research results) — §39
- [ ] Cost tracking + budget enforcement (max tokens/tool-calls/duration/$) — §40
- [ ] Reliability primitives already listed in M-P3 — §42

### X4 — Testing & tooling — 🔄

- [x] Ruff + mypy + pytest + coverage + CI + pre-commit (done this session)
- [ ] Migrate `unittest` → pytest style incrementally; add router/integration tests — 💡
- [ ] **User/auth API tests** (currently none) — 💡
- [ ] testcontainers for real Postgres in integration tests — 💡
- [ ] Contract, load (k6/Locust) and chaos testing — 💡
- [ ] Coverage gate (start 80%, raise over time) — 💡
- [ ] Continuous evaluation benchmark in CI — §46

---

## Part 6 — Product & enterprise layer

### M14 — Frontend & dashboards — 🔄 (vision §51–55)

- [x] Chat-style composer with live progress (agent pipeline, stage states) — §51, §53
- [x] Report view (copy/download), source explorer with reliability — §54
- [x] Quality metrics, conflicts, reflection, and execution trace views — §55
- [ ] Multi-session dashboard with cost/eval history persisted server-side — §52
- [ ] Richer trace UI (per-agent LLM/tool call drill-down) — §55
- [ ] Framework build (React/Next) if/when a build toolchain is available

### M15 — Integrations & collaboration — ⬜ (vision §57, §60, §61, §62)

- [ ] Enterprise connectors (GitHub, Drive, Slack, Notion, Confluence, SharePoint, DBs) via MCP — §57
- [ ] Notifications (email, Slack, in-app, webhook) — §60
- [ ] Research collaboration (comments, annotations, shared sources, versioned reports) — §61
- [ ] Knowledge workspace (projects, sessions, documents, sources, knowledge, reports, agents) — §62

### M16 — Feedback & autonomy — ⬜ (vision §45, §63)

- [ ] User feedback system (👍/👎 + reasons) feeding evaluation — §45
- [ ] Bounded **autonomous research** (decides what to investigate next, stays controlled) — §63

### M17 — Production deployment (beyond current foundation) — ⬜ (vision §38, §50)

- [ ] Kubernetes + Helm (or PaaS to start); HPA autoscaling; migration init-job — §50
- [ ] Terraform IaC (DB, Redis, object storage, secrets) — 💡
- [ ] Reverse proxy/ingress + TLS + WAF; CDN — 💡
- [ ] Progressive delivery (blue-green/canary) + rollbacks — 💡
- [ ] Data retention/deletion (GDPR), audit exports, SOC2-oriented controls — 💡

---

## Part 7 — Suggested near-term order of execution

A pragmatic path that unblocks the most downstream work:

1. **Finish 2.3 follow-ups** (uv lock, migration, admin bootstrap, CI triage).
2. **M-P1 persistence** (Postgres store adapters + pgvector + real embeddings) —
   unblocks everything AI-facing.
3. **M1 research domain model** + **M13 minimal `/research` API** — a thin
   vertical slice end-to-end.
4. **M3 coordinator + M5 web-search/fetch tools + M6 basic retrieval** —
   first working (shallow) research run.
5. **M4 specialized agents + M9 review/reflection + M11 report** — quality loop.
6. **M-P3 durable async + M8 workflow** — reliability for long research.
7. **X1 security/tenancy + X2 observability + M10 evaluation** — production readiness.
8. **M14+ frontend, integrations, autonomy** — product surface.

> Guiding principle: **persist → model → thin vertical slice → widen → harden**.
> Ship a working narrow research flow early, then deepen quality and scale.

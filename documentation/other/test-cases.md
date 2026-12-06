# AIOS — Test Cases

Version: 1.0 · Last updated: 2026-09-30

This document is the human-readable test-case catalog for AIOS. It has two parts:

- **Part A — Automated coverage:** what the existing `unittest` suites already
  verify (≈153 tests across 12 suites).
- **Part B — Functional test cases:** structured, ID'd cases (preconditions,
  steps, expected results) — especially for the **live HTTP layer**, which
  currently has no automated tests, plus representative foundation cases.

Run automated tests:

```bash
cd backend
uv run python -m unittest discover -s tests -v
```

Priority: **P1** critical · **P2** important · **P3** edge/nice-to-have.

---

## Part A — Automated coverage summary

| Suite | Tests | Area verified |
|-------|:----:|---------------|
| [`test_llm_foundation.py`](../../backend/tests/test_llm_foundation.py) | 7 | Provider registry, request/response normalization, error mapping |
| [`test_agent_runtime.py`](../../backend/tests/test_agent_runtime.py) | 12 | Agent state machine, runtime execution, injected LLM manager |
| [`test_tool_system.py`](../../backend/tests/test_tool_system.py) | 13 | Registry, allow-list policy, gateway, invocation budget |
| [`test_mcp_integration.py`](../../backend/tests/test_mcp_integration.py) | 8 | Bridge/adapter/client, discovery, remote call errors |
| [`test_observability.py`](../../backend/tests/test_observability.py) | 11 | Run lifecycle, event sinks, safe wrappers, context binding |
| [`test_rag_foundation.py`](../../backend/tests/test_rag_foundation.py) | 12 | Chunk/embed/index/retrieve, dimension &amp; provenance checks |
| [`test_memory_foundation.py`](../../backend/tests/test_memory_foundation.py) | 14 | Store/service, scope validation, recall filtering |
| [`test_planning_reflection_foundation.py`](../../backend/tests/test_planning_reflection_foundation.py) | 16 | Planner normalization, reflection result validation |
| [`test_workflow_foundation.py`](../../backend/tests/test_workflow_foundation.py) | 21 | Versioned lifecycle, concurrency, cancellation, step loop |
| [`test_multi_agent_foundation.py`](../../backend/tests/test_multi_agent_foundation.py) | 15 | Registry, router, A2A channel, delegation |
| [`test_evaluation_foundation.py`](../../backend/tests/test_evaluation_foundation.py) | 12 | Datasets, evaluators, metrics, run store |
| [`test_deployment_foundation.py`](../../backend/tests/test_deployment_foundation.py) | 12 | Production config guards, security headers, deployment |
| [`test_research_foundation.py`](../../backend/tests/test_research_foundation.py) | 12 | Brief building, session store, research tools (incl. SSRF guard), full pipeline with a fake LLM |
| [`test_research_quality.py`](../../backend/tests/test_research_quality.py) | 13 | Conflict detection, quality metrics, reflection integration, advisory-failure safety, thread-local query state |
| [`test_resilience_foundation.py`](../../backend/tests/test_resilience_foundation.py) | 16 | LLM retry/backoff/fallback, usage tracking + budgets, tool timeouts |
| [`test_rag_advanced.py`](../../backend/tests/test_rag_advanced.py) | 24 | Token-aware chunking, BM25, RRF fusion, hybrid retrieval, reranking |
| [`test_features_completion.py`](../../backend/tests/test_features_completion.py) | 24 | Mode profiles, Markdown/HTML/JSON rendering (incl. XSS safety), source reliability, PII/secret redaction |
| **Total** | **≈239** | |

### Representative agent-runtime cases (example of existing depth)

| Test method | Verifies |
|-------------|----------|
| `test_agent_state_starts_created` | New state begins in `CREATED` |
| `test_state_transitions_enforce_lifecycle` | Only legal transitions allowed |
| `test_created_cannot_transition_directly_to_completed` | Illegal jump raises |
| `test_runtime_executes_and_normalizes_result_and_state` | Happy path → `AgentResult` |
| `test_llm_failure_becomes_agent_level_failed_result_and_state` | `LLMError` → failed result |
| `test_unexpected_agent_failure_is_normalized` | Any exception normalized |
| `test_empty_input_and_duplicate_execution_id_are_rejected` | Input + dedupe guards |
| `test_injected_manager_avoids_provider_sdk_dependency` | DI isolates SDK |

---

## Part B — Functional test cases

### B1. Health &amp; lifecycle (live)

| ID | P | Title | Preconditions | Steps | Expected |
|----|---|-------|---------------|-------|----------|
| TC-HL-01 | P1 | Liveness always up | App running | `GET /health/live` | 200; `status=alive`; app_name/version/environment present |
| TC-HL-02 | P1 | Readiness when DB ok | Valid `DATABASE_URL`, startup succeeded | `GET /health/ready` | 200; `status=ready`; `initialized=true` |
| TC-HL-03 | P1 | Readiness when DB down | `DATABASE_URL` unreachable | Start app, `GET /health/ready` | 503; `status=not_ready`; `initialized=false` |
| TC-HL-04 | P2 | Readiness during shutdown | App shutting down | Hit `/health/ready` mid-shutdown | 503; `shutting_down=true` |
| TC-HL-05 | P3 | Root banner hidden in prod | `ENVIRONMENT=production` | `GET /` | Not in schema; docs disabled |

### B2. User registration (live)

| ID | P | Title | Preconditions | Steps | Expected |
|----|---|-------|---------------|-------|----------|
| TC-UR-01 | P1 | Create valid user | Email unused | `POST /api/v1/users` valid body | 201; `UserResponse`; no password echoed |
| TC-UR-02 | P1 | Duplicate email rejected | Email exists | `POST` same email | 409 Conflict |
| TC-UR-03 | P1 | Password stored hashed | — | Create user, inspect DB | `hashed_password` is Argon2 (`$argon2id$…`), not plaintext |
| TC-UR-04 | P2 | Password too short | — | `POST` password len 7 | 422; validation error; no secret in response |
| TC-UR-05 | P2 | Invalid email format | — | `POST` `full_name` ok, bad email | 422 |
| TC-UR-06 | P2 | full_name length bounds | — | `POST` empty / 101-char name | 422 |
| TC-UR-07 | P3 | New user is non-admin | — | Create user, read back | `is_admin=false`, `is_active=true` |

### B3. Authentication (live)

| ID | P | Title | Preconditions | Steps | Expected |
|----|---|-------|---------------|-------|----------|
| TC-AU-01 | P1 | Login success | User exists | `POST /users/login` correct creds | 200; `Token` with `token_type=bearer` |
| TC-AU-02 | P1 | Login wrong password | User exists | `POST` bad password | 401 |
| TC-AU-03 | P1 | Login unknown email | — | `POST` unknown email | 401 (no user enumeration difference) |
| TC-AU-04 | P1 | Access with valid token | Logged in | `GET /users/me` with Bearer | 200; own profile |
| TC-AU-05 | P1 | Access without token | — | `GET /users/me` no header | 401 |
| TC-AU-06 | P1 | Expired token rejected | Token past `exp` | `GET /users/me` | 401 |
| TC-AU-07 | P1 | Tampered token rejected | Modified signature | `GET /users/me` | 401 |
| TC-AU-08 | P1 | Inactive user blocked | `is_active=false` | Valid token, `GET /users/me` | 403 |

### B4. Authorization / RBAC (live)

| ID | P | Title | Preconditions | Steps | Expected |
|----|---|-------|---------------|-------|----------|
| TC-AZ-01 | P1 | List users admin-only | Non-admin token | `GET /users` | 403 |
| TC-AZ-02 | P1 | List users as admin | Admin token | `GET /users` | 200; list |
| TC-AZ-03 | P1 | Read own record | User token | `GET /users/{ownId}` | 200 |
| TC-AZ-04 | P1 | Read other record blocked | User token | `GET /users/{otherId}` | 403 |
| TC-AZ-05 | P1 | Admin reads any record | Admin token | `GET /users/{anyId}` | 200 |
| TC-AZ-06 | P1 | Update own record | User token | `PUT /users/{ownId}` valid | 200; updated |
| TC-AZ-07 | P1 | Update other blocked | User token | `PUT /users/{otherId}` | 403 |
| TC-AZ-08 | P1 | Delete admin-only | User token | `DELETE /users/{id}` | 403 |
| TC-AZ-09 | P2 | Delete missing user | Admin token | `DELETE /users/{unknown}` | 404 |
| TC-AZ-10 | P2 | Update missing user | Self/admin | `PUT /users/{unknown}` | 404 |

### B5. Configuration &amp; deployment guards

| ID | P | Title | Preconditions | Steps | Expected |
|----|---|-------|---------------|-------|----------|
| TC-CF-01 | P1 | Prod rejects DEBUG on | `ENVIRONMENT=production`, `DEBUG=true` | Load `Settings` | ValueError at startup |
| TC-CF-02 | P1 | Wildcard CORS rejected | `CORS_ORIGINS=["*"]` | Load settings | ValueError |
| TC-CF-03 | P1 | Weak prod SECRET_KEY rejected | prod, short/placeholder key | Load settings | ValueError |
| TC-CF-04 | P1 | Prod requires TRUSTED_HOSTS | prod, empty/`*` hosts | Load settings | ValueError |
| TC-CF-05 | P2 | Security headers present | App running | Any response | `X-Content-Type-Options=nosniff`, `X-Frame-Options=DENY`, Referrer-Policy, COOP |
| TC-CF-06 | P2 | HSTS + CSP in prod | prod | Any response | HSTS and CSP headers set |
| TC-CF-07 | P2 | Secrets omitted from 422 | — | Submit invalid body w/ password | Response error omits submitted values |

### B6. LLM gateway (foundation)

| ID | P | Title | Steps | Expected |
|----|---|-------|-------|----------|
| TC-LLM-01 | P1 | Provider resolved via registry | `LLMManager.generate` with `"google"` | `GeminiProvider` used; `LLMResponse` returned |
| TC-LLM-02 | P1 | Structured output requested | Request with `StructuredOutputConfig.json_schema` | Provider requests JSON MIME + schema |
| TC-LLM-03 | P1 | Auth error normalized | Provider raises auth failure | `LLMAuthenticationError` |
| TC-LLM-04 | P2 | Rate limit normalized | Provider 429 | `LLMRateLimitError` |
| TC-LLM-05 | P2 | Timeout normalized | Provider timeout | `LLMTimeoutError` |
| TC-LLM-06 | P3 | Unknown provider name | `registry.get("nope")` | Error; not cached |

### B7. Tools &amp; gateway (foundation)

| ID | P | Title | Steps | Expected |
|----|---|-------|-------|----------|
| TC-TL-01 | P1 | Register + invoke tool | Register `BaseTool`, `gateway.invoke` | `ToolResult.succeeded` with JSON-safe output |
| TC-TL-02 | P1 | Unknown tool | Invoke unregistered name | `ToolResult.failed` `TOOL_NOT_FOUND` |
| TC-TL-03 | P1 | Invalid arguments | Invoke with bad schema | Failure with input-validation code |
| TC-TL-04 | P1 | Policy denies tool | Tool not in allow-list | Failure `NOT_ALLOWED` |
| TC-TL-05 | P1 | Budget exceeded | Exceed `reserve_invocation` limit | Failure budget code |
| TC-TL-06 | P2 | Duplicate batch registration | `register_many` with dup name | Rejected atomically |
| TC-TL-07 | P2 | Non-JSON output rejected | Tool returns NaN/inf | Normalized failure (`allow_nan=false`) |

### B8. MCP integration (foundation)

| ID | P | Title | Steps | Expected |
|----|---|-------|-------|----------|
| TC-MCP-01 | P1 | Discover + register tools | `bridge.discover_and_register` after connect | Adapters registered as `server__tool` |
| TC-MCP-02 | P1 | Remote call success | `adapter.execute` ok result | Returns `output` |
| TC-MCP-03 | P1 | Remote error flag | Server returns `is_error` | `ToolInvocationError` `MCP_INVOCATION_FAILED` |
| TC-MCP-04 | P2 | Timeout mapped | Remote timeout | `ToolInvocationError` `TIMEOUT` |
| TC-MCP-05 | P2 | Non-local $ref rejected | Schema with external `$ref` | Rejected |
| TC-MCP-06 | P3 | Discover before connect | Call discover while not CONNECTED | Error |

### B9. RAG (foundation)

| ID | P | Title | Steps | Expected |
|----|---|-------|-------|----------|
| TC-RAG-01 | P1 | Ingest document | `IngestionService.ingest(doc)` | Non-empty `Chunk[]` indexed |
| TC-RAG-02 | P1 | Retrieve top_k | `Retriever.retrieve(query, k)` | `RAGContext` sorted by score then chunk_id |
| TC-RAG-03 | P1 | Deterministic chunk ids | Ingest same doc twice | Identical `chunk_id`s (uuid5) |
| TC-RAG-04 | P2 | Dimension mismatch | Query vector wrong dim | `VectorDimensionError` |
| TC-RAG-05 | P2 | Blank query rejected | `retrieve("")` | `InvalidQueryError` |
| TC-RAG-06 | P2 | Provenance enforced | Chunk doc_id ≠ document | `InvalidChunkError` |
| TC-RAG-07 | P3 | Invalid top_k | `top_k=0` | `InvalidTopKError` |

### B10. Memory (foundation)

| ID | P | Title | Steps | Expected |
|----|---|-------|-------|----------|
| TC-MEM-01 | P1 | Remember + recall | `remember` then `recall` substring | Memory returned |
| TC-MEM-02 | P1 | Duplicate id rejected | Create same `memory_id` | `DuplicateMemoryError` |
| TC-MEM-03 | P2 | Global scope w/ scope_id | Create GLOBAL + scope_id | `InvalidMemoryError` |
| TC-MEM-04 | P2 | Non-global needs scope_id | Create USER without scope_id | `InvalidMemoryError` |
| TC-MEM-05 | P2 | Recall respects limit | Store N, recall limit L | ≤ L results, deterministic order |
| TC-MEM-06 | P3 | Get missing memory | `get(unknown)` | `MemoryNotFoundError` |

### B11. Planning &amp; reflection (foundation)

| ID | P | Title | Steps | Expected |
|----|---|-------|-------|----------|
| TC-PL-01 | P1 | Plan from specs | `SimplePlanner.plan(goal, steps)` | `Plan` with contiguous positions from 0 |
| TC-PL-02 | P2 | Blank goal rejected | `plan("", ...)` | `InvalidPlanError` |
| TC-PL-03 | P2 | String steps rejected | Pass a string as steps | `InvalidPlanError` |
| TC-RF-01 | P1 | Reflect builds result | `SimpleReflector.reflect(...)` | `ReflectionResult` with outcome + recommendations |
| TC-RF-02 | P2 | Observations must be list | Pass string observations | `InvalidReflectionError` |

### B12. Workflows (foundation)

| ID | P | Title | Steps | Expected |
|----|---|-------|-------|----------|
| TC-WF-01 | P1 | Create + execute | `create(plan)` then `execute` | All steps COMPLETED; workflow COMPLETED |
| TC-WF-02 | P1 | Step failure fails run | Executor fails a step | Workflow FAILED; step-failed event |
| TC-WF-03 | P1 | Optimistic concurrency | Stale `expected_version` update | `WorkflowConcurrencyError` |
| TC-WF-04 | P1 | Cancel running workflow | `cancel(id)` mid-run | Workflow CANCELLING → CANCELLED; pending steps cancelled |
| TC-WF-05 | P2 | Immutable definition | Attempt to mutate plan_id/steps | Rejected |
| TC-WF-06 | P2 | Delete active blocked | `delete` while RUNNING | Blocked |
| TC-WF-07 | P3 | Output propagation | Step writes `context.outputs` | Next steps see output by source id |

### B13. Multi-agent / A2A (foundation)

| ID | P | Title | Steps | Expected |
|----|---|-------|-------|----------|
| TC-MA-01 | P1 | Delegate by agent_id | `delegate(requester, payload, agent_id)` | Task COMPLETED; events emitted |
| TC-MA-02 | P1 | Resolve by capability | Delegate with unique capability | Correct target resolved |
| TC-MA-03 | P2 | Ambiguous capability | Two agents share capability | `AmbiguousAgentCapabilityError` |
| TC-MA-04 | P2 | Missing capability | No agent has capability | `MissingAgentCapabilityError` |
| TC-MA-05 | P2 | Duplicate agent id | Register same id twice | Rejected |
| TC-MA-06 | P2 | Target failure → task FAILED | Runtime returns error | Task FAILED; `AGENT_TASK_FAILED` |
| TC-MA-07 | P3 | Unknown requester | Delegate from unregistered requester | Error |

### B14. Evaluation (foundation)

| ID | P | Title | Steps | Expected |
|----|---|-------|-------|----------|
| TC-EV-01 | P1 | Exact-match run | Dataset + matching actuals | Run COMPLETED; `pass_rate=1.0` |
| TC-EV-02 | P1 | Mixed results | Some actuals wrong | Summary counts + avg_score consistent |
| TC-EV-03 | P1 | Missing actual for case | Omit one case's actual | `DatasetValidationError` / rejected |
| TC-EV-04 | P2 | Threshold evaluator | Numeric actual ≥ expected | Passes; boolean rejected |
| TC-EV-05 | P2 | Run store concurrency | Update with wrong version | Rejected |
| TC-EV-06 | P3 | Empty dataset | Create dataset with 0 cases | Rejected (non-empty invariant) |

### B15. Observability (foundation)

| ID | P | Title | Steps | Expected |
|----|---|-------|-------|----------|
| TC-OB-01 | P1 | Run completes | `start_run` → `emit` → `complete_run` | Events recorded; status COMPLETED |
| TC-OB-02 | P1 | Emit after terminal blocked | Emit after `complete_run` | `RunTransitionError` |
| TC-OB-03 | P2 | Safe wrappers never raise | Force sink error inside `safe_emit` | Logged, core unaffected |
| TC-OB-04 | P2 | Ambient run reuse | Nested `operation_run` under bound run | Reuses run id |
| TC-OB-05 | P3 | Events filtered per run | Two runs emit | `events_for_run` isolates correctly |

---

## Test data &amp; environment notes

- Foundation suites are deterministic and in-memory — no DB or network required.
- HTTP cases (B1–B5) need a running app and a configured `DATABASE_URL`; isolate
  DB-dependent cases and reset state between runs.
- Seed an admin user directly (e.g., via a fixture or migration) to exercise RBAC
  cases; `is_admin` defaults to `false` on registration.
- Keep secrets out of fixtures; never commit real credentials.

## Suggested next automation

The **HTTP layer (B1–B5) has no automated tests yet.** Adding `httpx`-based
tests (already a dev dependency per the roadmap) for auth, RBAC, and health would
close the biggest coverage gap before wiring AI foundations to routers.

---

## Related documents

- [Sequence Diagrams](../technical/sequence-diagram.md)
- [Component &amp; Capability Catalog](../technical/catalog.md)
- [Demo Video Script](./demo-video-script.md)

# AIOS — Demo Video Script &amp; Walkthrough

Version: 1.0 · Last updated: 2026-09-30 · Target length: **6–8 minutes**

> A screen-recorded technical demo. This script gives the exact commands,
> narration, and on-screen actions. What is *live* (HTTP-exposed) versus what is
> a *foundation* (library-level, shown via tests/REPL) is called out so the demo
> stays honest.

**Presenter setup**
- Terminal (dark theme), browser at `http://127.0.0.1:8000/docs`, editor open on
  [`backend/app`](../../backend/app).
- Repo cloned; `backend/.env` configured from `.env.example`.
- Recommended: 1080p, 16px+ terminal font.

---

## Segment 0 — Intro (0:00–0:30)

**Narration:** "This is AIOS — an AI Enterprise Operating System. In this demo
I'll show the live API first — users, auth, health — and then the AI foundations:
the LLM gateway, agents, tools, RAG, workflows, and evaluation, verified through
the test suite. Let's start."

**On screen:** Show the repo tree; hover over [`documentation/`](../) and the
[interactive HTML](../technical/aios-documentation.html).

---

## Segment 1 — Run the API (0:30–1:30)

**Actions / commands:**
```bash
cd backend
uv sync
uv run uvicorn app.main:app --reload
```
**Narration:** "Dependencies install with uv, then the app starts through a
factory that manages the database lifecycle on startup and shutdown."

**Then, in a second terminal:**
```bash
curl http://127.0.0.1:8000/health/live
curl -i http://127.0.0.1:8000/health/ready
```
**Narration:** "Liveness always reports the process is up. Readiness returns 200
only when the database initialized and the connection check passes — otherwise
503. This is the exact contract a Kubernetes probe needs."

---

## Segment 2 — Swagger &amp; user registration (1:30–2:45)

**Actions:** Open `http://127.0.0.1:8000/docs`.

**Narration:** "Every endpoint is documented via OpenAPI. Let's register a user."

```bash
curl -X POST http://127.0.0.1:8000/api/v1/users \
  -H "Content-Type: application/json" \
  -d '{"email":"demo@aios.dev","password":"Sup3r-Secret!","full_name":"Demo User"}'
```
**Narration:** "Passwords are hashed with Argon2 and never stored in plain text.
Registering the same email again returns a clean 409 Conflict — not a raw
database error."

**Show the duplicate:**
```bash
curl -i -X POST http://127.0.0.1:8000/api/v1/users \
  -H "Content-Type: application/json" \
  -d '{"email":"demo@aios.dev","password":"Sup3r-Secret!","full_name":"Demo User"}'
```

---

## Segment 3 — Login, JWT &amp; protected routes (2:45–4:00)

**Actions:**
```bash
curl -X POST http://127.0.0.1:8000/api/v1/users/login \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=demo@aios.dev&password=Sup3r-Secret!"
```
**Narration:** "Login uses the OAuth2 password flow and returns a signed JWT.
Copy the access token."

```bash
TOKEN=... # paste access_token
curl http://127.0.0.1:8000/api/v1/users/me -H "Authorization: Bearer $TOKEN"
```
**Narration:** "The token identifies the user with no server-side session.
Protected routes extract the current user through a FastAPI dependency, reject
inactive users with 403, and enforce admin-only and owner-or-admin rules."

**Show authorization:**
```bash
curl -i http://127.0.0.1:8000/api/v1/users -H "Authorization: Bearer $TOKEN"
```
**Narration:** "Listing all users is admin-only, so a normal user gets 403. That
layered authentication and authorization is the security backbone."

---

## Segment 4 — AI foundations via tests (4:00–6:00)

**Narration:** "The AI subsystems are library-level foundations — provider-neutral,
in-memory, and fully unit-tested. Let's run the suite."

```bash
uv run python -m unittest discover -s tests -v
```
**Narration (while it scrolls):** "Twelve suites cover the LLM gateway, the agent
runtime and its state machine, the tool system with its allow-list policy and
invocation budgets, MCP integration, RAG, memory, planning and reflection, the
workflow engine, multi-agent delegation, evaluation, and observability."

**Optional focused runs (pick 2–3 to show green quickly):**
```bash
uv run python -m unittest tests.test_agent_runtime -v
uv run python -m unittest tests.test_tool_system -v
uv run python -m unittest tests.test_rag_foundation -v
```

---

## Segment 5 — Code tour (6:00–7:15)

Open these files and narrate the design in ~15s each:

1. [`app/main.py`](../../backend/app/main.py) — "The app factory: lifespan-managed
   DB, security headers, health endpoints."
2. [`app/llm/manager.py`](../../backend/app/llm/manager.py) — "The provider-neutral
   gateway. Swap Gemini for another provider without touching agents."
3. [`app/agents/runtime.py`](../../backend/app/agents/runtime.py) — "A real state
   machine: CREATED, RUNNING, COMPLETED, FAILED, CANCELLED."
4. [`app/tools/gateway.py`](../../backend/app/tools/gateway.py) — "Every tool call
   is validated, authorized, budgeted, executed, and normalized."
5. [`app/workflows/service.py`](../../backend/app/workflows/service.py) — "Versioned
   workflows with optimistic concurrency and safe cancellation."

**Narration:** "Notice the pattern everywhere: protocol interfaces, immutable
Pydantic models, in-memory adapters, and observability-safe event emission."

---

## Segment 6 — Diagrams &amp; wrap-up (7:15–8:00)

**Actions:** Open [`aios-documentation.html`](../technical/aios-documentation.html);
scroll through the rendered flow and sequence diagrams.

**Narration:** "All of this is documented — flow diagrams, sequence diagrams, a
full component catalog, and this interactive HTML. The roadmap is to wire these
foundations to durable storage and HTTP, turning the platform into a full
Research Assistant. Thanks for watching."

**End card:** `github.com/varunpant17/AIOS` · link to
[ROADMAP.md](../../ROADMAP.md).

---

## Shot list / capture checklist

- [ ] Clean terminal, large font, dark theme.
- [ ] `uv run uvicorn ...` startup logs visible.
- [ ] Health `curl` (live 200, ready 200/503).
- [ ] User create + duplicate 409.
- [ ] Login → token → `/users/me`.
- [ ] Admin-only 403.
- [ ] Full `unittest` run showing OK.
- [ ] Editor tour of the 5 files above.
- [ ] HTML diagrams scroll.

## Honesty guardrails (say these)

- The AI subsystems are **foundations**: in-memory, not yet HTTP-exposed or
  persisted. Demonstrate them via tests/REPL, not fake endpoints.
- Do not fabricate an `/agents` or `/rag` HTTP route — none exist yet.

---

## Related documents

- [Marketing Video Script](./marketing-video-script.md)
- [Test Cases](./test-cases.md)
- [Sequence Diagrams](../technical/sequence-diagram.md)

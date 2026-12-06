# AIOS (AI Enterprise Operating System)

AIOS is an enterprise-grade AI platform being built from scratch to understand and implement modern AI systems beyond simply calling LLM APIs.

The objective of this project is to design a modular, production-inspired AI backend capable of powering AI agents, Retrieval-Augmented Generation (RAG), Model Context Protocol (MCP), enterprise workflows, and future multi-agent orchestration.

Instead of relying heavily on frameworks, this project focuses on understanding the engineering decisions behind every component while maintaining a clean, scalable architecture.

---

# Current Version

Version: **1.0**

Status:

- ✅ Backend Foundation
- ✅ Database Layer
- ✅ User Management
- ✅ JWT Authentication (with active-user and admin role checks)
- ✅ OAuth2 Integration
- 🚧 AI Foundations (in-memory libraries; consumed by the Research Assistant,
  no dedicated HTTP surface of their own):
  LLM providers (with retry/backoff, provider fallback, token+cost tracking),
  Agents, Tools (with execution timeouts), MCP bridge,
  RAG (token-aware chunking, hybrid BM25+vector search, reranking),
  Memory, Workflows, Planning, Reflection, Multi-Agent, Evaluation, Observability
- 🚧 Research Assistant application (HTTP-exposed):
  coordinator/researcher/analyst/reviewer/synthesizer agents, research pipeline,
  depth modes, conflict detection + quality scoring, Markdown/HTML/JSON reports,
  `/api/v1/research` API. Sessions are stored per user in PostgreSQL
  (`research_sessions`) and survive refreshes and restarts; file upload extracts
  text from PDF, Word (.docx), TXT, Markdown, CSV, JSON and HTML
- 🚧 Web UI (zero-dependency SPA served at `/`): sign in, research composer with
  file upload/drag-and-drop, research history, live agent pipeline,
  report/sources/quality/trace views

---

# Vision

The long-term goal of AIOS is to build an AI operating system capable of:

- Managing AI Agents
- Running Agent Workflows
- Executing MCP Tools
- Performing Retrieval-Augmented Generation (RAG)
- Integrating Multiple LLM Providers
- Managing Memory
- Supporting Enterprise Authentication
- Monitoring AI Pipelines
- Supporting Human-in-the-Loop workflows

---

# Tech Stack

## Backend

- FastAPI
- SQLAlchemy ORM
- Alembic
- PostgreSQL
- Pydantic v2

## Authentication

- JWT
- OAuth2 Password Flow
- Argon2 Password Hashing
- pwdlib

## Development

- Python 3.12
- Uvicorn
- Swagger UI
- uv Package Manager

---

# Project Structure

backend/

```text
app/
│
├── core/                # config, database engine lifecycle, security (JWT/Argon2)
├── models/              # SQLAlchemy ORM models (user)
├── repositories/        # persistence access (user_repository)
├── routers/             # FastAPI routers (api, users, health, v1/)
├── schemas/             # Pydantic request/response schemas
├── services/            # business logic (user_service)
├── main.py              # application factory, lifespan, health endpoints
│
│   # AI foundations — provider-neutral libraries with in-memory adapters.
│   # These are unit-tested and dependency-injected, but not yet wired to routers.
├── llm/                 # provider-neutral LLM gateway (Gemini provider)
├── agents/              # agent definitions, state machine, sync runtime
├── tools/               # tool registry, allow-list policy, execution gateway
├── mcp/                 # bridge/adapter for external MCP servers (stdio)
├── rag/                 # chunk → embed → index → retrieve pipeline
├── memory/              # long-term memory store/service
├── workflows/           # versioned workflow engine with lifecycle state machine
├── planning/            # deterministic planner
├── reflection/          # post-result assessment
├── multi_agent/         # agent registry, router, A2A messaging
├── evaluation/          # dataset/case/run evaluation service and metrics
├── observability/       # run lifecycle + event sinks + PII/secret redaction
│
│   # Research Assistant application — the product built on the platform above.
├── research/            # brief → plan → gather → retrieve → extract → analyze
│                        #   → review → synthesize → assess
│                        #   (domain model, agents, tools, modes, quality,
│                        #    reliability, rendering, service, API factory)
└── static/              # zero-dependency web UI served at /

alembic/                 # database migrations

tests/                   # unittest suites for the AI foundations + research app

pyproject.toml

.env
```

---

# Architecture

The backend follows a layered architecture.

```text
                Client
                   │
                   ▼
             FastAPI Router
                   │
                   ▼
             Service Layer
                   │
                   ▼
           Repository Layer
                   │
                   ▼
             SQLAlchemy ORM
                   │
                   ▼
              PostgreSQL
```

Each layer has a single responsibility.

### Router

Responsible for

- HTTP Requests
- Request Validation
- HTTP Responses

### Service

Responsible for

- Business Logic
- Authentication Logic
- Password Hashing
- Token Generation

### Repository

Responsible for

- Database Operations
- CRUD Queries

### Database

Responsible for

- Persistent Storage

---

# Features Implemented (Version 1)

## Backend Foundation

- FastAPI application setup
- Layered architecture
- Environment configuration using `.env`
- Database connection management
- Dependency Injection
- API Versioning

---

## Database

Implemented using:

- PostgreSQL
- SQLAlchemy ORM
- Alembic

Features:

- Database session management
- Declarative models
- Automatic migrations
- Repository pattern

---

## User Management

Implemented complete CRUD operations.

Features:

- Create User
- Get User
- Get All Users
- Update User
- Delete User

Architecture:

```text
Router
   │
   ▼
Service
   │
   ▼
Repository
   │
   ▼
Database
```

---

## Authentication

Implemented a complete JWT Authentication system.

Features:

- Password Hashing
- Password Verification
- JWT Generation
- JWT Validation
- OAuth2 Password Flow
- Protected Endpoints
- Current User Extraction
- Swagger Authentication

Authentication Flow

```text
User Login
      │
      ▼
Verify Password
      │
      ▼
Generate JWT
      │
      ▼
Client Stores JWT
      │
      ▼
Protected API Request
      │
      ▼
OAuth2PasswordBearer
      │
      ▼
Decode JWT
      │
      ▼
Extract Email
      │
      ▼
Find User
      │
      ▼
Return Current User
```

---

# Password Security

Passwords are never stored in plain text.

Workflow:

```text
Password

↓

Argon2 Hash

↓

Database
```

Example:

```text
$argon2id$v=19$m=65536,t=3,p=4...
```

During login:

```text
Entered Password

↓

Verify Against Hash

↓

Authenticated
```

---

# JWT Authentication

The backend uses JSON Web Tokens (JWT).

Example Payload

```json
{
    "sub": "user@example.com",
    "exp": "expiration_time"
}
```

JWT is used to identify authenticated users without maintaining server-side sessions.

Protected routes automatically extract the authenticated user through FastAPI dependencies.

---

# API Endpoints

## Authentication

| Method | Endpoint | Description |
|---------|----------|-------------|
| POST | `/api/v1/users/login` | Login |

---

## User

| Method | Endpoint |
|---------|----------|
| POST | `/api/v1/users` |
| GET | `/api/v1/users` |
| GET | `/api/v1/users/{id}` |
| GET | `/api/v1/users/me` |
| PUT | `/api/v1/users/{id}` |
| DELETE | `/api/v1/users/{id}` |

---

## Research Assistant

The Research Assistant application (built on the AIOS platform) exposes a
research pipeline: planning → source gathering → RAG retrieval → analysis →
review → synthesis. All endpoints require authentication. Submit documents
inline to research them without external web access, or configure a search
backend later (see `ROADMAP.md`).

| Method | Endpoint | Description |
|---------|----------|-------------|
| POST | `/api/v1/research` | Start a research session (set `wait=true` to run synchronously) |
| GET | `/api/v1/research/{id}` | Full session (sources, evidence, claims, report) |
| GET | `/api/v1/research/{id}/status` | Lightweight status + progress |
| GET | `/api/v1/research/{id}/sources` | Tracked sources for the session |
| GET | `/api/v1/research/{id}/report` | Final report (409 until ready) |
| POST | `/api/v1/research/{id}/cancel` | Cancel a non-terminal session |

> The Research Assistant currently uses in-memory, process-local stores and a
> lexical embedding provider. Durable persistence (Postgres/pgvector), real
> embeddings, multi-provider LLMs, and durable async execution are tracked in
> `ROADMAP.md`. A `GEMINI_API_KEY` (or an injected provider) is required for the
> analysis/synthesis steps to call an LLM.

---

## Web UI

A dependency-free single-page app is served at **`/`** (no npm or build step, so
it works in restricted networks). It provides sign in / registration, a research
composer (depth mode, output format, max sources, inline documents), a live agent
pipeline view, and tabs for the report, sources (with reliability), quality
metrics/conflicts, and the execution trace.

```sh
uv run uvicorn app.main:app --reload
# then open http://127.0.0.1:8000/
```

---

# Database Schema

## Users Table

| Column | Type |
|----------|------|
| id | Integer |
| email | String |
| hashed_password | String |
| full_name | String |
| is_active | Boolean |
| created_at | DateTime |
| updated_at | DateTime |

---

# Running the Project

## Install dependencies

```bash
uv sync
```

---

## Activate environment

Windows

```bash
.venv\Scripts\activate
```

Linux / macOS

```bash
source .venv/bin/activate
```

---

## Run Backend

```bash
uvicorn app.main:app --reload
```

Swagger

```
http://127.0.0.1:8000/docs
```

---

# Database Migration

Create Migration

```bash
alembic revision --autogenerate -m "message"
```

Apply Migration

```bash
alembic upgrade head
```

Current Version

```bash
alembic current
```

Migration History

```bash
alembic history
```

---

# Environment Variables

Example

```env
DATABASE_URL=postgresql+psycopg://username:password@localhost:5432/aios

SECRET_KEY=your_secret_key

ACCESS_TOKEN_EXPIRE_MINUTES=30
```

---

# Design Philosophy

AIOS is **not** being built as a tutorial project.

The objective is to understand and implement modern AI infrastructure from first principles while following production-inspired software engineering practices.

Every major component is built after understanding:

- Why the technology exists
- What problem it solves
- How it works internally
- How it scales in production
- Trade-offs compared to alternative approaches

The project intentionally prioritizes **understanding over speed**.

---

# Software Architecture Principles

The backend follows several engineering principles.

## Separation of Concerns

Each layer has a single responsibility.

```text
Router
    │
Business Logic
    │
Repository
    │
Database
```

---

## Dependency Injection

FastAPI's dependency injection system is used to manage:

- Database Sessions
- Authentication
- Current User
- Future Services

Example:

```python
db: Session = Depends(get_db)

current_user: User = Depends(get_current_user)
```

---

## Repository Pattern

Database queries remain inside repositories.

Business logic remains inside services.

This makes the code:

- Easier to test
- Easier to maintain
- Easier to extend

---

## API First

The backend is designed independently from the frontend.

Any client can communicate with the API:

- React
- Mobile Applications
- Desktop Applications
- AI Agents
- External Services
- Swagger UI

---

# Current Project Status

## Version 1

### Backend

- [x] FastAPI Setup
- [x] Environment Configuration
- [x] Database Connection
- [x] PostgreSQL
- [x] SQLAlchemy
- [x] Alembic
- [x] CRUD Architecture
- [x] Repository Pattern
- [x] Service Layer

---

### Authentication

- [x] Password Hashing (Argon2)
- [x] Password Verification
- [x] JWT Generation
- [x] JWT Validation
- [x] OAuth2 Password Flow
- [x] Protected Routes
- [x] Current User Dependency
- [x] Swagger Authorization

---

### Testing

- [x] CRUD Endpoints
- [x] Authentication Flow
- [x] JWT Validation
- [x] Protected Routes

---

# Roadmap

## Version 2

Focus:
Production Backend + AI Foundation

Planned Features

- [ ] Global Exception Handling
- [ ] Logging
- [ ] Middleware
- [ ] Request Tracking
- [ ] Configuration Improvements
- [ ] Agent Framework
- [ ] Agent Registry
- [ ] MCP Integration
- [ ] Tool Registry
- [ ] Base AI Agent

---

## Version 3

Focus:
RAG System

Planned Features

- [ ] File Upload
- [ ] Document Processing
- [ ] Text Chunking
- [ ] Embeddings
- [ ] Vector Database
- [ ] Retriever
- [ ] Prompt Builder
- [ ] LLM Integration

---

## Version 4

Focus:
Frontend

Planned Features

- [ ] React
- [ ] Authentication UI
- [ ] Dashboard
- [ ] Agent Management
- [ ] Chat Interface
- [ ] File Upload UI
- [ ] Monitoring Dashboard

---

## Version 5

Focus:
Enterprise

Planned Features

- [ ] Docker
- [ ] Docker Compose
- [ ] Redis
- [ ] Celery
- [ ] Background Tasks
- [ ] Monitoring
- [ ] Metrics
- [ ] CI/CD
- [ ] Deployment

---

# Learning Goals

This project aims to understand:

- Modern Backend Engineering
- Software Architecture
- Authentication
- AI Agents
- RAG
- LLM Integration
- Vector Databases
- MCP
- Production AI Systems
- Enterprise Development Practices

Rather than simply using libraries, the focus is on understanding the engineering principles behind each technology.

---

# Future AIOS Architecture

```text
                     Client
                        │
                        ▼
                FastAPI Backend
                        │
        ┌───────────────┼───────────────┐
        ▼               ▼               ▼
 Authentication      AI Agents        RAG
        │               │               │
        └───────────────┼───────────────┘
                        ▼
                 LLM Abstraction
                        ▼
                MCP Tool Registry
                        ▼
                  External Tools
                        ▼
                  PostgreSQL
```

---

# Author

**Varun Pant**

Computer Science Engineer

Specialization:
Artificial Intelligence & Data Science

Current Goal:

Design and build production-quality AI systems by understanding every component from first principles rather than relying solely on frameworks.

---

# License

This project is intended for educational, research, and portfolio purposes.

---

**AIOS is an evolving project.**

Each version introduces new capabilities while maintaining clean architecture, scalability, and engineering best practices.
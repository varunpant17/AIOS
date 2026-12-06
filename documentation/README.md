# AIOS Documentation

Latest technical and supporting documentation for **AIOS (AI Enterprise Operating
System)**. Generated from a full analysis of the codebase on 2026-09-30.

## Technical documents — [`technical/`](./technical)

| Document | Description |
|----------|-------------|
| [Flow Diagram](./technical/flow-diagram.md) | System, layered, auth, AI execution, RAG, workflow, multi-agent, and observability flows (Mermaid). |
| [Catalog](./technical/catalog.md) | Component, capability, endpoint, data-model, configuration, and error catalogs. |
| [Sequence Diagram](./technical/sequence-diagram.md) | Interaction-level sequences for the key flows (Mermaid). |
| [Interactive HTML](./technical/aios-documentation.html) | Single-page, self-contained explanation with rendered diagrams and navigation. |

> Open `technical/aios-documentation.html` in any modern browser — diagrams render
> via the Mermaid CDN (internet connection required for the first load).

## Other documents — [`other/`](./other)

| Document | Description |
|----------|-------------|
| [Marketing Video Script](./other/marketing-video-script.md) | 90-second storyboard, voiceover, and asset checklist. |
| [Demo Video Script](./other/demo-video-script.md) | 6–8 minute technical walkthrough with exact commands and narration. |
| [Test Cases](./other/test-cases.md) | Automated-coverage summary plus ID'd functional test cases. |

## About the two maturity tiers

- **Live layer** — the FastAPI app foundation, `core/`, user management + JWT/OAuth2
  auth, and the **Research Assistant application** (`/api/v1/research/*`) are
  implemented and HTTP-exposed.
- **AI foundations** — LLM, agents, tools, MCP, RAG, memory, planning, reflection,
  workflows, multi-agent, evaluation, and observability are provider-neutral libraries
  with in-memory adapters. They are unit-tested and are now **consumed by the
  Research Assistant**, though most have no dedicated HTTP surface of their own.

> All stores remain in-memory and process-local. Durable persistence, real
> embeddings, and durable async execution are tracked in the
> [ROADMAP](../ROADMAP.md).

See the repository [README](../README.md) and [ROADMAP](../ROADMAP.md) for the
product direction (evolving AIOS into a Research Assistant).

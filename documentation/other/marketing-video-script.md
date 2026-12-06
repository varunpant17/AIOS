# AIOS — Marketing Video Script &amp; Storyboard

Version: 1.0 · Last updated: 2026-09-30 · Target length: **90 seconds**

> This is a production-ready script/storyboard. It is a text deliverable — the
> actual video is produced by a motion/editor using these scenes, voiceover (VO),
> on-screen text, and visual direction. Timings sum to ~90s.

**Audience:** engineering leaders, AI platform teams, technical founders.
**Goal:** position AIOS as a clean, from-scratch, enterprise-grade AI platform —
not "just another LLM wrapper."
**Tone:** confident, technical, calm. Dark UI aesthetic matching the docs.
**Brand palette:** deep navy `#0d1117`, electric blue `#4f9dff`, mint `#7ee787`.
**Music:** minimal electronic build, low intensity, resolves on the logo.

---

## One-line pitch

> "AIOS is an enterprise AI operating system — agents, RAG, tools, and workflows
> engineered from first principles, not glued together."

## Elevator (30s) version

Use scenes 1, 3, 5, 8 only.

---

## Full storyboard (90s)

| # | Time | Visual | On-screen text | Voiceover (VO) |
|---|------|--------|----------------|----------------|
| 1 | 0:00–0:08 | Black screen. A single blinking cursor types `POST /v1/agents`. Camera pulls back to reveal a dark architecture grid. | **AIOS** | "Most AI products are a thin wrapper around an API call. AIOS is not." |
| 2 | 0:08–0:18 | Layered stack animates in: Router → Service → Repository → Database, each snapping into place. | *A real backend. Layered. Tested.* | "It's an enterprise AI backend — a clean, layered FastAPI core with real authentication, RBAC, and database lifecycle management." |
| 3 | 0:18–0:30 | Nodes light up one by one on a constellation: LLM, Agents, Tools, MCP, RAG, Memory, Planning, Workflows, Multi-agent, Evaluation, Observability. | *Twelve capabilities. One platform.* | "On top sits a full AI foundation: a provider-neutral LLM gateway, an agent runtime with a real state machine, a secure tool gateway, and Model Context Protocol integration." |
| 4 | 0:30–0:42 | Split screen: left, a document flows through chunk → embed → index; right, a query retrieves the top matches. | *Retrieval that's reproducible.* | "Retrieval-augmented generation is built in — chunk, embed, index, retrieve — deterministic and testable from day one." |
| 5 | 0:42–0:54 | A plan turns into a workflow; steps execute in sequence with green checks; one branch shows a safe cancellation. | *Plans become workflows. Workflows are governed.* | "Planning becomes versioned workflows with a strict lifecycle — every step tracked, cancellable, and recoverable." |
| 6 | 0:54–1:04 | Two agent avatars exchange a message envelope; a task moves PENDING → RUNNING → COMPLETED. | *Agents that delegate.* | "Agents delegate to other agents over a governed messaging channel — with identity, routing, and bounded execution." |
| 7 | 1:04–1:14 | An observability timeline scrubs across events; an evaluation dashboard fills in a pass-rate bar. | *Measured. Observable. Safe.* | "And everything is observable and measurable — run tracking on every operation, plus a full evaluation harness for quality." |
| 8 | 1:14–1:24 | All nodes connect into one glowing system; the AIOS wordmark forms at center. | **AIOS** · *AI Enterprise Operating System* | "AIOS. Built from first principles. Engineered for the enterprise." |
| 9 | 1:24–1:30 | Calm end card with repo/CTA. | *Explore the platform → github.com/varunpant17/AIOS* | (music resolves) |

---

## Voiceover script (clean read)

> Most AI products are a thin wrapper around an API call. AIOS is not.
> It's an enterprise AI backend — a clean, layered FastAPI core with real
> authentication, role-based access, and database lifecycle management.
> On top sits a full AI foundation: a provider-neutral LLM gateway, an agent
> runtime with a real state machine, a secure tool gateway, and Model Context
> Protocol integration. Retrieval-augmented generation is built in — chunk,
> embed, index, retrieve — deterministic and testable from day one. Planning
> becomes versioned workflows with a strict lifecycle: every step tracked,
> cancellable, and recoverable. Agents delegate to other agents over a governed
> messaging channel, with identity, routing, and bounded execution. And
> everything is observable and measurable. AIOS — built from first principles,
> engineered for the enterprise.

Word count: ~130 words (~55–60s of narration with breathing room for visuals).

---

## Key messages (must land)

1. **Not a wrapper** — real engineering, layered architecture, tested.
2. **Breadth** — 12 capabilities under one coherent platform.
3. **Governance** — allow-list tool policy, RBAC, workflow lifecycle, budgets.
4. **Observability &amp; evaluation** — measurable quality, not vibes.

## Do / Don't

- ✅ Do keep claims honest: emphasize "foundation" maturity where relevant.
- ✅ Do use real terminology (MCP, RAG, A2A) — the audience is technical.
- ❌ Don't imply the AI subsystems are already HTTP-exposed/production-durable.
- ❌ Don't over-animate; the dark, precise aesthetic is the differentiator.

## Assets checklist

- [ ] AIOS wordmark (SVG, light + dark).
- [ ] Capability node icons (12).
- [ ] Architecture layer graphic (reuse from HTML doc).
- [ ] Screen recording of Swagger UI at `/docs` for scene 2 texture.
- [ ] Licensed background track (minimal electronic, 90s).
- [ ] Captions file (.srt) generated from the VO script above.

---

## Related documents

- [Demo Video Script](./demo-video-script.md)
- [Interactive HTML documentation](../technical/aios-documentation.html)
- [Component &amp; Capability Catalog](../technical/catalog.md)

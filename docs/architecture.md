# OpsPilot AI: architecture

This document gives the whole-system view in one place. Each section points to the detailed
phase write-up in [docs/technical](technical) for the reasoning, trade-offs and measurements, so
the details are not repeated here. Endpoint details are in [api.md](api.md).

## 1. The system in one picture

```mermaid
flowchart LR
  subgraph Browser
    UI[Next.js pages<br/>landing, auth, dashboard, report]
  end
  subgraph Vercel["Vercel (Hobby)"]
    PX["/api/* proxy<br/>src/proxy.ts"]
  end
  subgraph Render["Render (Free, 512 MB, 1 worker)"]
    API[FastAPI]
    WF{{LangGraph workflow}}
    MCPS[MCP server<br/>stdio subprocess]
    RAG[(Qdrant in memory<br/>+ FastEmbed model)]
  end
  DB[(Neon PostgreSQL)]
  LLM[(Groq API<br/>openai/gpt-oss-120b)]

  UI -->|same-origin HTTPS, cookies| PX
  PX -->|proxy secret + client IP| API
  API --> DB
  API -->|background task| WF
  WF --> RAG
  WF -->|tool calls| MCPS
  WF --> LLM
```

- The browser only talks to its own origin. The Next.js proxy forwards `/api/*` to the backend and
  adds a shared secret and the real client IP. The backend refuses requests that do not carry
  the secret, so the public backend URL cannot be used directly
  ([phase 10](technical/phase10-deployment-cicd.md)).
- The backend is a single process: the API, the background investigation runner, the in-memory
  vector index and the embedding model all live in it. The MCP server is the only separate process.
- Everything runs on free plans. That shapes several decisions: one investigation at a time, a
  daily LLM budget and polling instead of long requests.

## 2. One investigation, end to end

```mermaid
sequenceDiagram
  actor U as User / guest
  participant F as Next.js
  participant A as FastAPI
  participant D as PostgreSQL
  participant W as LangGraph (background)
  participant G as Groq
  participant M as MCP server

  U->>F: Submit description + TXT log (or pick a demo scenario)
  F->>A: POST /investigations (cookie, CSRF token)
  A->>A: auth, CSRF, quotas, validation, redaction, line IDs
  A->>D: insert investigation (status = running)
  A-->>F: 202 Accepted + id
  A->>W: start workflow in a background task
  loop every few seconds
    F->>A: GET /investigations/{id}
  end
  W->>G: Log Agent (structured output)
  W->>W: Knowledge Agent: vector search over runbooks
  W->>G: Knowledge Agent (structured output)
  W->>G: Diagnostic Agent (tool calling, demo scenarios only)
  G-->>W: tool call requests
  W->>M: validated read-only tool calls
  W->>G: Diagnostic summary (structured output)
  W->>G: Resolution Agent (structured output)
  W->>W: re-validate every citation, flag conflicts
  W->>D: save report (status = completed / failed)
  F->>A: GET /investigations/{id} → completed report
  U->>F: Approve (priority) or reject (reason)
  F->>A: POST /investigations/{id}/approve
  A->>D: one ticket (UNIQUE constraint)
```

Why `202` + polling: a full investigation takes about 45 s to 2 minutes on the free LLM plan,
longer than is safe for a single proxied request ([phase 7](technical/phase7-langgraph-resolution-agent.md)).

## 3. The agents

The workflow is a LangGraph state graph with a **rule-based supervisor** (no LLM decides the
route). Each agent runs at most once, in a fixed order, and there are no agent loops.

| Agent | Input | What the LLM does | What OpsPilot checks afterwards | Details |
|---|---|---|---|---|
| **Log Analysis** | redacted log lines with IDs (`L12`) | separates observations, hypotheses and missing information, citing line IDs | drops citations to lines it was not shown; consistency checks can only lower confidence | phase 4 (prd.md §23), [eval](evaluation/phase4-summary.md) |
| **Knowledge** | description + log findings | explains which runbook guidance applies, citing excerpt IDs (`RB-001#2`) | citations must be retrieved excerpts; flags injected instructions in documents; risky steps marked "requires approval" | [phase 5](technical/phase5-rag-knowledge-agent.md) |
| **Diagnostic** | description + log findings | chooses which read-only tools to call (genuine tool calling) | allowlisted tool names, validated arguments, scenario check, limits on calls, time, output and tokens | [phase 6](technical/phase6-mcp-diagnostic-agent.md) |
| **Resolution** | all validated findings and evidence | writes the final structured report | every citation re-validated; hypotheses never become facts; conflicts and warnings added | [phase 7](technical/phase7-langgraph-resolution-agent.md) |

Supervisor rules (`backend/app/workflow/supervisor.py`):

- **Log Analysis** is skipped when no logs were supplied.
- **Knowledge** always runs, because the description alone is enough to search.
- **Diagnostic** runs only for the fictional demo scenarios. The tools hold simulated ShopKart
  data, which must never become evidence for a real user incident.
- Any LLM agent is skipped when the time limit is near, or when the remaining tokens are needed
  for the final report (6,000 tokens are reserved).
- **Resolution** always runs last. If no LLM call is possible, it produces a deterministic
  fallback report that keeps the validated findings and claims nothing new.

The route and the reason for each decision are stored in the report (`route`, `agents`).

## 4. RAG pipeline (Knowledge Agent)

```mermaid
flowchart LR
  RB[5 ShopKart runbooks<br/>backend/data/runbooks] --> C[Chunk per runbook section<br/>max 1000 chars, stable chunk IDs]
  C --> E[FastEmbed<br/>bge-small-en-v1.5, 384 dims]
  E --> Q[(Qdrant, embedded<br/>in memory)]
  Qy[Description + log findings] --> E2[Embed query] --> Q
  Q -->|top 6, cosine ≥ 0.60| K[Knowledge Agent prompt<br/>excerpts as untrusted data]
```

- Ingestion runs at startup (about 1 s). Chunk IDs and content hashes are stable, so re-ingesting
  never duplicates chunks.
- Embeddings are computed locally, with no API key and no per-call cost. The model is baked into
  the Docker image.
- Answer keys (`expected.json`) are never indexed or sent to any agent; tests check this.
- Details and measurements: [phase 5](technical/phase5-rag-knowledge-agent.md).

## 5. MCP tool calling (Diagnostic Agent)

```mermaid
flowchart LR
  G[Groq: model proposes<br/>tool calls] --> V{Validate<br/>name, args, scenario,<br/>limits}
  V -->|rejected| X[recorded as a warning,<br/>never executed]
  V -->|allowed| C[MCP client] -->|stdio JSON-RPC| S[MCP server subprocess<br/>read-only tools]
  S --> R[result labelled SIMULATED,<br/>size-limited, redacted] --> G
```

- Four read-only tools: `check_api_health`, `check_database_status`, `get_system_metrics`,
  `get_recent_errors`. Each takes a `scenario_id` and a `service` that must belong to that scenario.
- There are no URLs, shell commands or SQL in any tool. A fifth tool (`check_controlled_service`)
  performs the only live check, against a fixed URL of OpsPilot's own demo API. It isn't offered
  to the LLM; the dashboard's Live check page uses it.
- Limits per investigation: 4 tool-calling turns, 4 executed calls, 8 proposed calls, 5 s per
  tool, 90 s in total and 16K tokens.
- Groq doesn't allow strict structured output and tool calling in the same request, so the tool
  loop and the final structured summary are separate calls.
- Details: [phase 6](technical/phase6-mcp-diagnostic-agent.md).

## 6. Database schema

```mermaid
erDiagram
  users ||--o{ investigations : owns
  investigations ||--o| tickets : "0 or 1"
  users {
    uuid id PK
    string email UK
    string password_hash "Argon2id"
    int session_version "logout invalidates tokens"
    timestamptz created_at
  }
  investigations {
    uuid id PK
    uuid user_id FK "or guest_session_id"
    string guest_session_id
    text description "redacted"
    string scenario_id "null = user logs"
    string status "running | completed | failed"
    string approval_status "pending | approved | rejected"
    jsonb report "validated InvestigationReport"
    text error_message
    timestamptz created_at
    timestamptz decided_at
    text rejection_reason
  }
  tickets {
    uuid id PK
    uuid investigation_id FK,UK "at most one ticket"
    string priority "chosen by the human"
    string ai_suggested_priority
    string title
    bool is_demo
    string status
    timestamptz created_at
  }
  llm_usage {
    uuid id PK
    uuid investigation_id "no FK"
    int requests
    int tokens
    timestamptz created_at
  }
```

The database enforces the rules itself, so no code path can break them (`backend/app/db/models.py`):

- **One owner:** `CHECK num_nonnulls(user_id, guest_session_id) = 1`
- **Approval needs a finished investigation:** only a completed investigation can be approved.
- **Decisions are recorded:** `decided_at` is set exactly when a decision is made.
- **Reasons only on rejections:** a rejection reason exists only for rejected investigations.
- **One ticket per investigation:** `UNIQUE (tickets.investigation_id)` stops duplicates, even
  when two approve requests arrive at the same moment.

`llm_usage` is the persistent daily LLM ledger: one row per LLM call, retries included. It keeps
the deployment under the free provider limits even across restarts. Tables are created at startup
(`init_db`), and there are no migrations yet (see Limitations in the README).

## 7. Security and human approval

**Input layer** (`backend/app/safety`, phase 3 in prd.md):
- validation and TXT upload checks: size, line count, UTF-8, no binary content
- regex secret redaction
- stable line IDs
- untrusted-data framing with random delimiters
- prompt-injection tripwires

**Sessions** (`backend/app/core`, phase 2):
- Argon2id password hashes
- signed HttpOnly cookies
- token versioning, so logout invalidates every session at once
- CSRF double-submit token plus an Origin check
- per-IP rate limits

**Ownership:** the owner condition is inside every query, so another user's investigation returns
404 rather than 403 (`backend/app/services/access.py`).

**Guests** may only run the four predefined demo scenarios: no free text and no uploads.

**Proxy trust** (`backend/app/core/proxy_trust.py`): in production, the backend accepts only
requests carrying the proxy secret. It takes the client IP for rate limits only from the proxy and
ignores forwarded headers otherwise.

**Quota protection:**
- one investigation at a time
- per-IP, per-user, per-guest and global daily limits
- the persistent LLM ledger
- a cooldown after the provider rate-limits us

**Human approval** (phase 8, [details](technical/phase8-human-approval-evaluation.md)):

```mermaid
stateDiagram-v2
  [*] --> pending: investigation created
  pending --> approved: owner approves (status = completed)<br/>creates exactly one ticket
  pending --> rejected: owner rejects with a reason<br/>report is kept
  approved --> [*]
  rejected --> [*]
```

- Only the owner's explicit request changes the state. Text produced by the LLM can't approve
  anything.
- Approving the same investigation again returns the same ticket. The opposite decision gets 409.
- A ticket is only a database record. OpsPilot never executes any recommended action.

**Prompt injection is reduced, not prevented.** The real guarantee is that the AI has no power:
its tools are read-only and allowlisted, its output is validated against a schema, its citations
are checked, and a human makes every decision.

## 8. CI/CD and deployment

```mermaid
flowchart LR
  B[feature branch] --> PR[pull request]
  PR --> CI{GitHub Actions<br/>4 required checks}
  CI -->|all green| M[merge to main<br/>branch protection]
  M --> R[Render: deploys when checks pass]
  M --> V[Vercel: deploys on push to main]
  R & V --> L[live app]
```

| CI job | What it runs |
|---|---|
| Backend | full pytest suite against a PostgreSQL service (mock LLM), plus the offline AI evaluation |
| Frontend | ESLint, TypeScript, production build, mocked Playwright tests (including accessibility) |
| Security | `pip-audit`, `npm audit`, gitleaks over the full Git history |
| Docker | image build, Trivy scan, a check that there are no answer keys or env files, smoke test with production settings |

- CI never calls the real Groq API.
- `main` accepts changes only through a PR with all 4 checks passing; force pushes are blocked
  and admins aren't exempt.
- Render waits for the checks (`autoDeployTrigger: checksPass`). Vercel deploys on push, so it
  relies on branch protection.
- Details, free-tier limits and the deployment runbook:
  [phase 10](technical/phase10-deployment-cicd.md); live audit:
  [production audit](technical/phase10-production-audit.md).

## 9. Important files

**Backend** (`backend/app`)

| Path | Responsibility |
|---|---|
| `main.py` | FastAPI app, middleware (body limit, proxy trust), startup warm-up, docs disabled in production |
| `core/config.py` | typed settings from environment variables; refuses unsafe production settings |
| `core/security.py`, `core/sessions.py`, `core/csrf.py` | Argon2id hashing, signed session cookies, CSRF |
| `core/rate_limit.py`, `core/proxy_trust.py`, `core/body_limit.py` | per-IP limits, trusted proxy, request size limit |
| `api/deps.py`, `services/access.py` | current user or guest, ownership-scoped queries |
| `api/routes/*.py` | HTTP endpoints (see [api.md](api.md)) |
| `safety/validation.py`, `safety/redaction.py`, `safety/untrusted.py`, `safety/injection.py` | input checks, secret redaction, untrusted-data framing, injection tripwires |
| `services/input_preparation.py` | turns a request into redacted, line-numbered `PreparedInput` |
| `services/investigations.py` | quotas, background runner, timeouts, stale-run sweep |
| `services/approvals.py`, `safety/approval.py` | approve/reject transitions, ticket creation, "requires approval" flags |
| `workflow/graph.py`, `workflow/supervisor.py` | LangGraph state graph and the rule-based supervisor |
| `agents/log_agent.py`, `agents/log_selection.py` | Log Analysis Agent and token-budget log selection |
| `agents/knowledge_agent.py`, `rag/*.py` | Knowledge Agent, chunking, embeddings, Qdrant store |
| `agents/diagnostic_agent.py`, `mcp_client.py`, `mcp_server/*.py` | tool-calling loop, MCP client, MCP server and tools |
| `agents/resolution_agent.py`, `agents/consistency.py` | final report, citation validation, conflict detection |
| `llm/groq_client.py`, `llm/budget.py`, `llm/ledger.py`, `llm/mock.py` | Groq client with bounded retries, per-investigation budget, daily ledger, mock for tests |
| `db/models.py`, `schemas/*.py` | tables and API/report schemas |
| `fixtures.py`, `backend/data/` | fictional ShopKart scenarios and runbooks |
| `backend/scripts/eval_*.py` | real-LLM evaluations and the offline evaluation |

**Frontend** (`frontend/src`)

| Path | Responsibility |
|---|---|
| `proxy.ts` | same-origin `/api/*` proxy; adds the proxy secret and client IP |
| `app/page.tsx`, `components/landing/` | landing page with a labelled sample report |
| `app/login`, `app/register`, `components/auth-form.tsx` | authentication pages |
| `app/dashboard/**` | new investigation, history, report, tickets, live check |
| `components/dashboard/investigation-form.tsx` | description, TXT upload, scenario picker, client-side checks |
| `lib/use-investigation.ts` | polling that honours `Retry-After`, stops on completion, cleans up |
| `components/dashboard/report-view.tsx`, `decision-panel.tsx` | report rendering, approve/reject |
| `lib/api.ts` | fetch wrapper: CSRF header, session expiry, error messages |
| `e2e/*.spec.ts` | Playwright: mocked, live (local) and production audit suites |

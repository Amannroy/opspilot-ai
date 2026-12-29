# OpsPilot AI

**Project demonstration and system design:** [Demo video (MP4)](https://github.com/Amannroy/opspilot-ai/releases/download/v1.0.0/OpsPilot_AI_Final_Demo.mp4) · [High-Level Design (PDF)](https://github.com/Amannroy/opspilot-ai/releases/download/v1.0.0/OpsPilot_AI_High_Level_Design.pdf) · [HLD + LLD (PDF)](https://github.com/Amannroy/opspilot-ai/releases/download/v1.0.0/OpsPilot_AI_HLD_and_LLD.pdf) · [v1.0.0 release](https://github.com/Amannroy/opspilot-ai/releases/tag/v1.0.0)

**An agentic AI assistant that investigates production incidents, cites its evidence and leaves
every decision to a human.**

[**Live demo**](https://opspilot-ai-pi.vercel.app) · [Architecture](docs/architecture.md) ·
[API](docs/api.md) · [Evaluation results](docs/evaluation/README.md) ·
[Production audit](docs/technical/phase10-production-audit.md)

Four cooperating agents work on each incident:

1. read the logs
2. search the troubleshooting runbooks (RAG)
3. call read-only diagnostic tools through MCP, chosen by the LLM itself
4. write a structured incident report in which every claim cites the log line, runbook excerpt
   or tool result behind it

A human then approves the report, which creates one incident ticket, or rejects it with a reason.
OpsPilot never executes a fix.

![OpsPilot AI landing page](docs/screenshots/phase9/01-landing.png)

> **Demo data:** the demo uses **ShopKart, a fictional e-commerce company**. Its incidents, logs,
> metrics, tool results and runbooks are synthetic and labelled as simulated in the UI. Registered
> users can also upload their own TXT logs; secrets are redacted before anything reaches the LLM,
> but don't upload confidential data. AI output can be wrong, so reports are advisory.

## The problem

When an API starts failing in production, the on-call engineer has to:

- dig through thousands of log lines
- find the right runbook
- check databases and metrics
- piece together a theory, often under time pressure and at 3 a.m.

A general chatbot can help, but it may invent causes, can't show where a claim came from and
shouldn't be trusted to act on production systems.

OpsPilot AI is a portfolio project exploring how to build that assistant **responsibly**:

- every claim must cite real evidence
- hypotheses are never presented as facts
- the AI can only use read-only, allowlisted tools
- a human makes every decision

## Try it

1. Open https://opspilot-ai-pi.vercel.app and click **Try the demo, no sign-up**.
2. Pick a ShopKart scenario, for example **Checkout payments failing with 503 errors**, and start the investigation.
3. Watch the real status. After about 1 minute, read the report: root-cause hypotheses with a
   confidence level, cited evidence, conflicts, missing information and recommended next steps.
4. Approve it with a priority, which creates a `[DEMO]` ticket, or reject it with a reason.

It runs on free plans. After 15 idle minutes the backend sleeps, so the first request can take
about 45 s to 2 minutes. The free AI quota allows roughly a dozen investigations a day, and the
app says so when it runs out.

## Features

- **Four-agent investigation workflow:** a LangGraph state graph orchestrates it, with a
  deterministic rule-based supervisor and no agent loops.
- **Evidence-cited reports:** every fact and hypothesis cites IDs such as `L12`, `RB-001#2` and
  `T1`, and OpsPilot re-validates every citation after the LLM answers.
- **Honest uncertainty:** facts, hypotheses and missing information are kept separate, conflicts
  between agents are shown, and an "insufficient evidence" outcome is a valid result.
- **RAG over runbooks:** local FastEmbed embeddings with an embedded Qdrant vector store and
  source-cited excerpts.
- **Genuine LLM tool calling over MCP:** the model decides which diagnostic tools to call, and
  OpsPilot validates each call against an allowlist before running it in a separate MCP server
  process.
- **Human-in-the-loop approval:** priority chosen by the human (the AI's suggestion is
  pre-filled), exactly one ticket per investigation enforced by the database, and rejection
  reasons kept.
- **Input safety layer:**
  - TXT upload validation
  - secret redaction (API keys, passwords, tokens, JWTs, connection strings, private keys)
  - stable line IDs
  - untrusted-data framing and prompt-injection tripwires
- **Accounts and guest demo:** Argon2id passwords, signed HttpOnly cookies, CSRF protection and
  ownership checks. Guests can only run the predefined scenarios.
- **Free-tier protection:** one investigation at a time, per-IP, per-user and global limits, a
  persistent daily LLM ledger that counts retries, and honest "try again later" messages.

| Report with cited evidence | Human decision and ticket |
|---|---|
| ![Investigation report](docs/screenshots/phase9/04-report.png) | ![Approved ticket](docs/screenshots/phase9/05-approved-ticket.png) |
| **Investigation history** | **Own-incident upload (registered users)** |
| ![History](docs/screenshots/phase9/06-history.png) | ![Upload form](docs/screenshots/phase9/10-upload-form.png) |

Screenshots come from the real application with real Groq output (Phase 9 build), not mock-ups.
More are in [docs/screenshots/phase9](docs/screenshots/phase9).

## Architecture

```mermaid
flowchart LR
  U[Browser] -->|HTTPS, same origin| V[Next.js on Vercel<br/>pages + /api proxy]
  V -->|/api/* + proxy secret| B[FastAPI on Render<br/>1 worker, 512 MB]
  B --> P[(PostgreSQL on Neon)]
  B -->|background task| W{{LangGraph workflow<br/>rule-based supervisor}}
  W --> L[Log Analysis Agent]
  L --> K[Knowledge Agent<br/>RAG: FastEmbed + Qdrant]
  K --> D[Diagnostic Agent<br/>LLM tool calling]
  D -->|stdio| M[MCP server<br/>read-only tools]
  D --> R[Resolution Agent]
  L & K & D & R -.-> G[(Groq<br/>gpt-oss-120b)]
  R --> H[Human approves or rejects<br/>→ one incident ticket]
```

### How one investigation works

1. **Submit:** a guest picks a demo scenario; a registered user can describe their own incident
   and attach a TXT log.
2. **Safety layer:** the input is validated, secrets are redacted, each log line gets a stable ID,
   and the content is wrapped as untrusted data. The API answers `202 Accepted` immediately, and
   the browser polls for the status.
3. **Log Analysis Agent:** selects the relevant lines within a token budget and returns
   structured observations, hypotheses and missing information. Citations to lines it was never
   shown are removed.
4. **Knowledge Agent:** runs a semantic search over the runbooks, then the LLM explains which
   guidance applies, citing retrieved excerpts. Instructions hidden in documents are flagged, not
   followed.
5. **Diagnostic Agent** (demo scenarios only): the LLM calls tools such as
   `check_database_status`. Each call is validated (tool name, arguments, scenario, limits) and
   then run in the MCP server. The results are labelled SIMULATED and are never used as evidence
   for a real user incident.
6. **Resolution Agent:** combines everything into a structured report. OpsPilot re-checks every
   citation, flags contradictions and never upgrades a hypothesis to a fact. If the LLM is
   unavailable, a deterministic fallback report keeps the validated findings.
7. **Human decision:** approve with a priority, which creates exactly one ticket, or reject with a
   reason. Nothing is ever executed.

The details are in [docs/architecture.md](docs/architecture.md): sequence diagram, RAG and MCP
pipelines, database schema, security model and file map.

## Technology and why

| Technology | Why it's used |
|---|---|
| **Next.js 16, TypeScript, Tailwind CSS 4, Lucide** | typed, server-rendered UI; the built-in proxy keeps cookies same-origin, so the browser never talks to the backend directly |
| **FastAPI, Pydantic** | async Python API with schema-validated requests, responses and LLM output |
| **PostgreSQL 17, SQLAlchemy 2** | relational data with rules enforced in the database (one owner, one ticket, valid approval states) |
| **LangGraph** | explicit, inspectable state-graph orchestration of the agents with a deterministic supervisor |
| **LangChain + Groq (`openai/gpt-oss-120b`)** | a free-tier model with strict structured output and genuine tool calling |
| **FastEmbed (`bge-small-en-v1.5`) + Qdrant (embedded)** | local embeddings and vector search: no API key, no per-call cost, small enough for 512 MB |
| **Model Context Protocol (official Python SDK)** | a standard interface between the agent and its tools, with process isolation |
| **Argon2id, signed HttpOnly cookies, CSRF double-submit** | well-established, conservative session security |
| **Pytest, Playwright, axe-core** | backend unit and integration tests, browser journeys and accessibility audits |
| **Docker, GitHub Actions, Render, Vercel, Neon** | reproducible builds, CI-gated deploys and free hosting |

## Run locally

Prerequisites:
- Python 3.13 with [uv](https://docs.astral.sh/uv/)
- Node.js 24+
- Docker
- a free [Groq](https://console.groq.com/keys) API key, only for real AI runs (the tests don't
  need one)

```bash
git clone https://github.com/Amannroy/opspilot-ai.git && cd opspilot-ai
cp .env.example .env          # fill in the values; see the comments in the file
docker compose up -d          # PostgreSQL on 127.0.0.1:5440

cd backend
uv sync
uv run python -m app.db.init_db
uv run uvicorn app.main:app --port 8000      # API docs: http://localhost:8000/docs

# in a second terminal
cd frontend
npm install
npm run build && npm run start               # http://localhost:3000 (proxies /api to :8000)
```

## Environment variables

These are names only. Real values live in your local `.env`, which Git ignores, or in the hosting
dashboards, never in Git. See [.env.example](.env.example) for every option with comments.

| Variable | Where | Purpose |
|---|---|---|
| `DATABASE_URL` | backend | PostgreSQL connection (`postgresql+psycopg://…`) |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` / `POSTGRES_PORT` | docker compose | local database container |
| `SECRET_KEY` | backend | signs session cookies (at least 32 random characters) |
| `GROQ_API_KEY`, `GROQ_MODEL` | backend | LLM provider key and model |
| `FRONTEND_ORIGIN` | backend | the only browser origin allowed to send state-changing requests |
| `COOKIE_SECURE`, `APP_ENV` | backend | must be `true` / `production` when deployed (the app refuses unsafe combinations) |
| `TRUSTED_PROXY_SECRET` | backend and frontend | shared secret proving a request came through the Next.js proxy (production) |
| `BACKEND_URL` | frontend (server only) | where the proxy forwards `/api/*` |
| `EMBEDDING_MODEL`, `QDRANT_PATH`, `RAG_TOP_K`, `RAG_MIN_SCORE`, `RAG_WARMUP_ON_STARTUP` | backend | RAG settings |
| `INVESTIGATION_TOKEN_BUDGET`, `INVESTIGATION_TIMEOUT_SECONDS`, `MAX_CONCURRENT_INVESTIGATIONS` | backend | per-investigation limits |
| `USER_DAILY_INVESTIGATION_LIMIT`, `GLOBAL_DAILY_INVESTIGATION_LIMIT` | backend | free-quota protection |

## Testing and evaluation

```bash
cd backend && bash scripts/run_tests.sh                 # full suite with a mock LLM; keeps the full log
cd backend && uv run python -m scripts.eval_offline     # offline AI guardrail evaluation (no API key)
cd frontend && npm run lint && npx tsc --noEmit && npm run build
cd frontend && npx playwright test --project=mocked     # browser journeys + accessibility audits
```

Latest results (v1.0.0):

| Check | Result |
|---|---|
| Backend tests (pytest, PostgreSQL, mock LLM, no API key) | **557 passed** |
| Offline AI evaluation (scripted good and adversarial model outputs) | **11/11** adversarial cases, **9/9** recorded real reports pass the invariants |
| Browser tests (Playwright, mocked API) | **25 passed**, including axe WCAG 2.1 AA audits |
| Real-LLM evaluations (Groq free plan, Phases 4–9) | every run recorded, failures included: e.g. Log Agent 6/7, 7/7, 6/7; end-to-end 7/7 and 2/2 (one fallback) |
| Live production audit | **89/100**; 3 bugs found and fixed through PRs ([report](docs/technical/phase10-production-audit.md)) |

In the live audit, the payment scenario completed in 46 s using 6 LLM calls and 15,014 tokens:

- the right runbook (RB-001) ranked first in retrieval
- the model chose to call `check_database_status` through MCP
- every citation resolved to real evidence

The real-LLM samples are small and keyword-scored. They show real behaviour, not a reliable
accuracy figure. The mocked tests prove that OpsPilot's guarantees hold, not that the model is
accurate.

## Security architecture

- **Sessions:**
  - HttpOnly, SameSite=Lax cookies (Secure in production)
  - logout invalidates every session through token versioning
  - CSRF token plus an Origin check on every state-changing request
- **Ownership:** the owner condition is inside every database query; other users' data returns 404.
- **Trusted proxy:** in production the backend accepts requests only from the Next.js proxy (a
  shared secret), and takes the client IP for rate limits only from it. Spoofed forwarded headers
  are ignored. The API docs are disabled in production.
- **Least-privilege AI:**
  - read-only, allowlisted MCP tools with validated arguments
  - limits on tool calls, time, output and tokens
  - schema-validated output
  - citation checks
  - a human decision before any ticket exists
- **Limits:**
  - per-IP limits on authentication, guest sessions and investigations
  - per-user and global daily caps
  - a persistent daily LLM ledger
  - bounded retries that honour the provider's `Retry-After`
- **Supply chain:**
  - `pip-audit`, `npm audit` and gitleaks (full history) in CI
  - Trivy container scan
  - a check that the image contains no answer keys or env files
- **Honest limits:**
  - Prompt injection is **reduced, not prevented**.
  - Regex redaction lowers the risk of leaking secrets but can't guarantee it catches all of them.

## Deployment architecture

| Part | Service (free plan) | Notes |
|---|---|---|
| Frontend + `/api` proxy | Vercel Hobby | deploys from `main` |
| Backend (Docker) | Render Free, 512 MB | one uvicorn worker, embedding model in the image; deploys only after CI checks pass |
| Database | Neon Free (PostgreSQL 17) | started empty; no local data transferred |
| LLM | Groq free plan | daily request and token limits enforced by the app's ledger |
| CI/CD | GitHub Actions | 4 required checks; `main` is protected (PR-only, no force pushes) |

Hosting cost: **$0**. The runbook, free-tier limits and memory measurements are in
[phase 10](docs/technical/phase10-deployment-cicd.md).

## Known limitations

- **Free hosting:**
  - cold starts of 45 s to 2 minutes after 15 idle minutes
  - investigations take about 1 minute because of the free LLM rate limits
  - roughly a dozen investigations a day; two started close together may produce a fallback report
- **Demo scope:** the knowledge base has 5 fictional runbooks and 4 scenarios. Diagnostics run
  only for those scenarios; a real uploaded incident gets log and runbook analysis only.
- **AI judgement:**
  - the "evidence sufficient" verdict is unreliable, so it's flagged rather than trusted
  - the suggested priority is only a suggestion
  - citation checks confirm that evidence exists, not that it fully supports the claim
- **Single instance:**
  - in-memory rate limits reset on restart (the LLM ledger persists)
  - one investigation at a time
  - no database migrations yet (additive changes only)
- **Not included:** per-agent live progress, automatic remediation (by design), real monitoring
  integrations, screen-reader testing, and browsers other than Chromium.

## Documentation

- [Architecture](docs/architecture.md): system design, workflow, RAG, MCP, schema, security, CI/CD, file map
- [API reference](docs/api.md)
- [Evaluation results](docs/evaluation/README.md): every real run, failures included, and the offline evaluation
- [Technical write-ups per phase](docs/technical): reasoning, trade-offs and measurements
- [Production audit](docs/technical/phase10-production-audit.md)
- [Demo video script](docs/demo-video-script.md) and [learning roadmap](docs/learning-roadmap.md)
- [PRD](prd.md): requirements and the decisions made in each phase

## License

[MIT](LICENSE) © 2026 Aman Roy. ShopKart, its incidents, logs, metrics and runbooks are
fictional demo data written for this project.

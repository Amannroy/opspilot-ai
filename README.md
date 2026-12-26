# OpsPilot AI

An agentic AI assistant that investigates production incidents. Four cooperating agents read the
logs, search troubleshooting runbooks, run read-only diagnostic tools and draft an incident report
in which every claim cites its evidence. A human then approves (creating a ticket) or rejects it.
OpsPilot never executes a fix.

**Live demo:** https://opspilot-ai-pi.vercel.app (click "Try the demo", no sign-up). It runs on free
plans: after 15 idle minutes the backend sleeps and the first request takes about 45 s, and the
free AI quota allows roughly a dozen investigations a day.

The demo uses **ShopKart, a fictional e-commerce company**: its incidents, logs, metrics and
runbooks are simulated, and the UI labels them as such. Registered users can also investigate
their own incidents by uploading a TXT log (secrets are redacted before anything reaches the LLM).

> Portfolio project, built in phases with tests and documentation for each. AI output can be wrong:
> reports are advisory, and every action stays with a human.

## How it works

```mermaid
flowchart LR
  U[Browser] -->|HTTPS| V[Next.js on Vercel<br/>pages + /api proxy]
  V -->|/api/* + proxy secret| B[FastAPI on Render<br/>1 worker, 512 MB]
  B --> W{{LangGraph workflow<br/>rule-based supervisor}}
  W --> L[Log Analysis Agent]
  W --> K[Knowledge Agent<br/>RAG: FastEmbed + Qdrant]
  W --> D[Diagnostic Agent<br/>LLM tool calling]
  D -->|stdio| M[MCP server<br/>4 read-only tools]
  W --> R[Resolution Agent]
  L & K & D & R --> G[(Groq<br/>gpt-oss-120b)]
  B --> P[(PostgreSQL / Neon)]
  R --> H[Human approves or rejects<br/>→ incident ticket]
```

1. **Input safety:** validation, TXT upload checks, secret redaction, stable line IDs, untrusted-data framing.
2. **Log Analysis Agent:** selects relevant lines within a token budget; separates observations, hypotheses and missing information; every citation is checked against real line IDs.
3. **Knowledge Agent:** semantic search over the runbooks (local embeddings, embedded Qdrant) with cited excerpts.
4. **Diagnostic Agent:** the LLM chooses tools through genuine tool calling, limited to an allowlist of read-only MCP tools with validated arguments, call limits and timeouts. Used only for demo scenarios, never as evidence for a real user incident.
5. **Resolution Agent:** combines findings into a structured report; OpsPilot re-validates every citation, flags conflicts and never upgrades a hypothesis to a fact.
6. **Human decision:** approve with a chosen priority (one ticket, enforced by the database) or reject with a reason.

## Technology

| Layer | Tools |
|---|---|
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind CSS 4, Lucide icons, Playwright, axe-core |
| Backend | Python 3.13, FastAPI, SQLAlchemy 2, PostgreSQL 17, Argon2id, signed HttpOnly cookies, CSRF double-submit |
| AI | LangGraph, LangChain + Groq (`openai/gpt-oss-120b`, structured output and tool calling), FastEmbed (`bge-small-en-v1.5`), Qdrant (embedded), Model Context Protocol (official Python SDK) |
| Delivery | Docker, GitHub Actions, Render (backend), Vercel (frontend), Neon (database), all on free plans |

## Run locally

Prerequisites: Python 3.13 with [uv](https://docs.astral.sh/uv/), Node.js 24+, Docker, and a free
Groq API key for real AI runs (tests do not need one).

```bash
cp .env.example .env          # then fill in the values (see comments in the file)
docker compose up -d          # PostgreSQL on 127.0.0.1:5440

cd backend
uv sync
uv run python -m app.db.init_db
uv run uvicorn app.main:app --port 8000      # API docs: http://localhost:8000/docs

cd ../frontend
npm install
npm run build && npm run start               # http://localhost:3000
```

## Tests and evaluation

```bash
cd backend && bash scripts/run_tests.sh                 # 537 tests, mock LLM, keeps the full log
cd backend && uv run python -m scripts.eval_offline     # offline AI guardrail evaluation (no API key)
cd frontend && npm run lint && npx tsc --noEmit && npm run build
cd frontend && npx playwright test --project=mocked     # 24 browser tests incl. accessibility audits
```

Real-LLM evaluation results, failures included, are kept in [docs/evaluation](docs/evaluation/README.md).
CI (`.github/workflows/ci.yml`) runs the backend suite with PostgreSQL, the offline evaluation,
frontend checks and browser tests, dependency and secret scans, and a Docker build, vulnerability
scan and smoke test. It never calls the real Groq API.

## Production configuration

Variable names only; values live in the hosting dashboards, never in Git.

| Service | Variables |
|---|---|
| Backend (Render) | `DATABASE_URL`, `SECRET_KEY`, `TRUSTED_PROXY_SECRET`, `GROQ_API_KEY`, `FRONTEND_ORIGIN` (the image sets `APP_ENV=production`, `COOKIE_SECURE=true` and the RAG/MCP settings) |
| Frontend (Vercel) | `BACKEND_URL`, `TRUSTED_PROXY_SECRET` (same value as the backend) |

See [docs/technical/phase10-deployment-cicd.md](docs/technical/phase10-deployment-cicd.md) for the deployment runbook.
The audit of the live deployment (results, score, bugs found and fixed) is in
[docs/technical/phase10-production-audit.md](docs/technical/phase10-production-audit.md).

## Security highlights

- HttpOnly, SameSite=Lax session cookies (Secure in production), CSRF token plus Origin check, ownership enforced inside every query (404 for others' data).
- In production the backend accepts requests only from the Next.js proxy (shared secret) and takes the client IP for rate limits only from it; forwarded headers are otherwise ignored.
- Per-IP limits on authentication, guest sessions and investigations; global and per-user daily caps; a persistent daily LLM ledger (retries and failures included) keeps usage under the free provider limits; one investigation at a time.
- Prompt injection is reduced, not prevented: untrusted-data framing, injection tripwires, schema-validated output, citation checks, read-only allowlisted tools and a mandatory human decision.
- Regex redaction lowers the risk of sending secrets to the LLM but cannot guarantee complete detection; do not upload confidential data.

## Limitations

- Free hosting: the backend sleeps after 15 idle minutes and needs about 2 minutes to wake on its 0.1-CPU plan (the UI says so and retries); investigations take about 1 minute because of the free LLM rate limits.
- Small demo knowledge base (5 runbooks, 4 scenarios); evaluation samples are small and keyword-scored, so they show real behaviour, not an accuracy figure.
- Single backend instance; in-memory rate limits reset on restart; no Alembic migrations (additive schema updates only).
- No live per-agent progress, no automatic remediation (by design).

## Documentation

- [PRD](prd.md): requirements and the decisions made in each phase
- [docs/technical](docs/technical): detailed write-ups per phase
- [docs/evaluation](docs/evaluation/README.md): real and offline evaluation results
- [docs/screenshots](docs/screenshots/phase9): UI screenshots

## License

[MIT](LICENSE). The ShopKart company, its incidents, logs, metrics and runbooks are fictional demo data written for this project.

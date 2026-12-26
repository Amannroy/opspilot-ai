# OpsPilot AI — Product Requirements Document
Version 1.1 | Five-day portfolio MVP | Free-first
(v1.1: approved architectural decisions and verified free-tier deployment plan, see sections 13–14.)

## 1. Purpose
Help software engineers investigate application incidents using evidence from logs, documentation and authorised diagnostic tools. Produce likely causes, citations to evidence, suggested next steps and optional incident tickets. This is a portfolio demonstration, not an enterprise-ready autonomous remediation system.

## 2. Users and journeys
- Visitor: landing page → Try Demo → choose a seeded incident → investigate → review report → optionally approve a sandbox ticket.
- Registered user: register/login → dashboard → submit description and sanitised text logs → investigate → review report → approve or reject ticket → view own history.
- Demo data belongs to a fictional e-commerce service. Never request employer secrets or confidential data. Guest sessions are isolated and temporary.

## 3. MVP pages
Landing: hero, problem, features, how it works, sample report, technology overview, login and Try Demo.
Authentication: register, login, logout; clear errors.
Dashboard: incident form, sample incident selector, optional TXT log upload, investigation status, report, approval controls and history. Display whether evidence is simulated or collected from the controlled test service. Responsive layout, loading/error/empty states. No fake live progress.

## 4. Architecture and proposed stack
Next.js + Tailwind frontend; Python FastAPI backend; LangGraph workflow; LangChain limited to the Groq chat-model wrapper (retrieval is written directly); Groq-compatible LLM provider with configurable model; local lightweight embeddings via fastembed (ONNX, no PyTorch); Qdrant embedded/local mode, rebuilt from seeded runbooks at startup; PostgreSQL for users and incidents; official Python MCP SDK; Docker; GitHub Actions; pytest and focused browser tests. Prefer a lightweight embedding model. Use structured logs and optional Langfuse only if feasible. Verify current provider quotas, memory requirements and deployment compatibility before committing. No paid resources without approval.

Frontend → FastAPI → validation → LangGraph supervisor → log/knowledge/diagnostic nodes → resolution → report → explicit approval → ticket service → PostgreSQL.

## 5. Agent responsibilities
- Supervisor: routes to appropriate nodes based on the incident and available evidence. Deterministic, rule-based routing (no LLM call) in a bounded graph; do not invent unnecessary agent loops.
- Log agent: analyse sanitised logs using LLM structured output; cite log line identifiers; distinguish facts from hypotheses.
- Knowledge agent: embed query, retrieve relevant runbook chunks, return source IDs and excerpts. Ingest seeded runbooks offline; chunk and embed documents once; do not claim unsupported facts.
- Diagnostic agent: uses genuine LLM tool calling to select allowlisted read-only MCP tools (required MVP feature). The LLM only proposes tool calls; the backend validates tool name and arguments against the allowlist before executing through MCP, with a hard cap on tool calls and iterations and a per-call timeout. Tools: check_api_health, check_database_status, get_system_metrics, get_recent_errors. Each takes an authorised scenario/service ID, never arbitrary URLs or shell commands. Use real controlled service checks where feasible; explicitly label simulated metrics.
- Resolution agent: combine evidence, produce likely cause, uncertainty, missing information and recommended next steps. Do not execute fixes. If evidence is insufficient, ask for more information.
- Approval: separate authenticated backend action; never let LLM output substitute for consent. Create at most one ticket per investigation using idempotency and a database constraint. Rejection leaves report intact.

## 6. Data and APIs
Entities: User(id,email,password_hash,created_at); Investigation(id,user_id | guest_session_id — exactly one, enforced by a CHECK constraint,description,scenario_id,status[running|completed|failed],approval_status[pending|approved|rejected],report JSONB,error_message,created_at); Ticket(id,investigation_id unique,priority[low|medium|high|critical],title,status[open|closed],created_at). IDs are random UUIDs. Keep raw logs transient where possible; store only sanitised evidence required for reports. Enforce ownership server-side.
Proposed routes: POST /auth/register, POST /auth/login, POST /auth/logout, GET /auth/me; GET /demo/scenarios; POST /investigations; GET /investigations/{id}; GET /investigations; POST /investigations/{id}/approve; POST /investigations/{id}/reject; GET /health. Use typed request/response schemas. Investigation may run synchronously with a bounded timeout for MVP; expose truthful status. Do not add a queue unless required.
Report schema: summary, likely_cause, severity, evidence[{source_type,source_id,excerpt}], recommendations[], missing_information[], uncertainty, scenario_mode. Validate model output and handle invalid responses gracefully.

## 7. Demo fixtures
Seed payment/database connection exhaustion, authentication signing-key mismatch, and slow product query scenarios with matching logs, runbooks and metrics. Add an ambiguous 500 error case with insufficient evidence. Include a controlled test API that produces an intentional error; clearly distinguish its live health check from synthetic metrics. Provide resettable guest demo and limit usage to protect quotas.

## 8. Security and reliability
Validate input length, MIME/content and upload size; accept TXT only for MVP. Redact common secret patterns before LLM calls; disclose that redaction is imperfect and prohibit confidential uploads. Treat logs and retrieved text as untrusted data, not instructions. Allowlist tools and parameters; no arbitrary network targets, command execution or production access. Use password hashing, secure session/auth design, HTTPS in deployment, explicit CORS origins and CSRF protection where applicable. Rate-limit login and investigations; bound tokens, tool calls and timeouts. Never expose secrets in browser, logs or Git. Use .env.example placeholders and .gitignore. Use dependency/security scans and avoid logging raw sensitive inputs. No automatic remediation.

## 9. Testing and acceptance
Unit tests: validation/redaction, routing, tool parameter restrictions, report schema, ticket idempotency. Integration tests: auth, ownership, RAG retrieval, MCP tool responses, investigation and approval/rejection. AI evaluation: known scenarios, ambiguous input, malicious instructions in logs, tool failure; record actual results, not invented accuracy. Browser smoke test: guest demo → investigation → report → approve ticket; registered user flow if feasible. Verify deployment health, links and guest limits. Mock LLM for deterministic CI; run separate bounded real-model smoke/evaluation tests. Do not mark tests passed without executing them.

## 10. Deployment and delivery
Verify free hosting options first (frontend Vercel or equivalent; backend compatible free container host; PostgreSQL free tier). Check memory, persistence, cold starts, CORS/cookies and LLM quotas. Dockerfile and local compose where appropriate. GitHub Actions: lint, tests, build and security checks; deploy on approved main merge using supported provider integration. Keep secrets in deployment settings. Public repo only after checking for secrets and permission. Provide live demo, README, architecture diagram, setup commands, limitations, actual test results and short demo video. If free hosting cannot support a component, simplify or ask before spending; never claim a deployment succeeded without verification.

## 11. Five-day implementation plan
Day 1: review PRD, verify free stack, initialise repo and skeleton, document flow.
Day 2: backend, seeded data, LLM integration, RAG.
Day 3: LangGraph, MCP tools, approval, security and AI evaluation.
Day 4: landing, auth, dashboard, guest demo, integration tests.
Day 5: Docker, CI/CD, deployment, documentation, video and interview preparation.
Time budget 20–25 hours; optional polish/observability may be deferred transparently. Core learning, security and verification must not be skipped.

## 12. Development rules for Claude Code
Implement only the explicitly approved phase. Before editing, explain plan, files and dependencies. After editing, explain changed files, important functions, request/response flow, decisions, limitations, commands and actual test results in simple language. Ask before adding paid services, destructive operations or major scope changes. Use feature branches and review before merging; do not push directly to main. Keep README and PRD aligned with approved changes. Stop at each checkpoint for user review. Explain relevant interview questions and answers. Build → Understand → Verify → Test → Proceed.

## 13. Approved architectural decisions (v1.1)
1. Embeddings: fastembed (lightweight ONNX model) instead of sentence-transformers, to fit free-host memory.
2. Supervisor: deterministic rule-based routing; LLM calls reserved for analysis and tool selection.
3. Vector store: embedded Qdrant (in-process), index rebuilt from seeded runbooks at startup; no separate Qdrant server.
4. MCP: official MCP Python SDK server run as a stdio subprocess inside the backend container.
5. Frontend calls the backend through Next.js `/api/*` rewrites (same-origin for the browser) to avoid cross-site cookie and CORS problems.
6. Deferred as future work: Langfuse observability and Alembic migrations.
7. Required: diagnostic agent uses LLM tool calling with strict allowlist, bounded execution and MCP integration (see section 5).

## 14. Free-tier deployment plan (verified 2026-12-24 from official docs)
- Frontend: Vercel Hobby. Functions max 300 s; external rewrite (proxy) timeout 120 s; 100 GB fast data transfer.
- Backend: Render free web service (Docker). 0.1 CPU / 512 MB RAM; spins down after 15 min idle with roughly 1 min cold start; 750 free instance hours per month; ephemeral disk. Memory is the main constraint, so measure backend RAM in later phases.
- Database: Neon Free Postgres. 1 GB per project, 100 CU-hours per project per month, compute scales to zero after 5 min idle, no credit card, not paused for inactivity. Render free Postgres was rejected because it expires after 30 days.
- Rejected: Hugging Face Docker Spaces (now require a paid plan to create); Koyeb (no free web-service instance listed).
- LLM: Groq free plan. Exact free-plan limits are shown per account in the Groq console. The public Developer-plan table lists about 10 RPM, 100 RPD and 8K TPM for several tool-calling models, so keep calls per investigation low and limit guest usage.

## 15. Authentication and session design (Phase 2)
- Passwords hashed with Argon2id (argon2-cffi); login returns one generic error and verifies against a dummy hash for unknown emails (no account enumeration by timing). Registration returns 409 for a duplicate email (accepted MVP trade-off).
- Sessions: itsdangerous-signed tokens in HttpOnly, SameSite=Lax cookies (Secure in production, enforced at startup). User tokens carry `session_version`; logout increments it, revoking all existing tokens. User sessions last 24 h, guest sessions 2 h.
- Guest sessions: POST /auth/guest issues a random signed guest id (no database row); guests may only run predefined demo scenarios and never upload logs; guest investigation cap of 5 enforced when investigations are created.
- CSRF: SameSite=Lax + Origin check against FRONTEND_ORIGIN + double-submit token (GET /auth/csrf → `opspilot_csrf` cookie, echoed in `X-CSRF-Token` header) on every non-GET request.
- Rate limits (in-memory, per IP): register 5/min, login 5/min, guest 10/min.
- Ownership: every investigation query includes the owner condition; other owners' records return 404. Added routes: GET /auth/csrf, POST /auth/guest.

## 16. Input validation and safety layer (Phase 3)
- Limits: description 10–2000 chars; logs .txt only, UTF-8, ≤256 KB, ≤2000 lines; lines over 1000 chars truncated. 413 too large, 415 wrong type, 422 invalid content. Uploads are read with a size cap, never fully buffered.
- Rejected: binary content (NUL bytes / control characters), UTF-16, invalid UTF-8. Removed: zero-width and bidi characters, ANSI codes, control characters.
- Redaction (best effort, NOT a guarantee): private keys, connection-string passwords, JWTs, Bearer/Basic tokens, known API key formats, secret-named key=value pairs. Context is kept (key names, hosts); line count is preserved; only counts are reported. All patterns are bounded and tested against adversarial 256 KB inputs (ReDoS).
- Guests: predefined scenario only, no uploads or pasted logs, and their free-text description is replaced by the scenario's description. Users choose either a demo scenario or their own logs.
- Log lines get stable IDs (L<original line number>) for citations. Content for the LLM is wrapped in randomly named untrusted-data tags with look-alike tags neutralised; this reduces but does not prevent prompt injection, which is mitigated mainly by read-only allowlisted tools, schema-validated output and human approval.
- Raw input is never logged (only sizes and redaction counts); only the redacted description is persisted; log lines are not stored.
- Prompt-injection evaluation fixtures: backend/data/evaluation/prompt_injection/ (6 cases).

## 17. LLM integration and Log Analysis Agent (Phase 4)
- Model: `openai/gpt-oss-120b` on Groq (production; strict JSON-schema structured output; tool calling, no parallel tool calls). Fallback: `openai/gpt-oss-20b`. Groq retired llama-3.3-70b-versatile and llama-3.1-8b-instant on 2026-08-16. Configurable via GROQ_MODEL; temperature 0, reasoning effort low, hidden reasoning, 2048 max output tokens, 30 s timeout.
- Free-plan limits are not published as text (docs pages disagree); the authoritative values are in the Groq console. Design assumes about 8K TPM: one structured call per log analysis, log input capped at about 2000 estimated tokens.
- LLMClient interface with GroqLLMClient (LangChain ChatGroq, `with_structured_output(method="json_schema", strict=True)`) and MockLLMClient for CI. Bounded retries: invalid output ×1; 429 waits for `retry-after` (≤20 s) up to 3 attempts; timeouts/5xx back off up to 3 attempts; auth/permission/400 not retried. Errors become safe user-facing messages and a `failed` status.
- Log selection: everything if within budget; otherwise edges, ERROR > WARN > keyword lines, ±1 context around errors, near-duplicates limited, original line IDs and order kept, omission markers shown.
- Output: observations (facts with citations), hypotheses (confidence + citations), missing_information, suspicious_lines, evidence_sufficient. Citations to lines not shown to the model are removed and reported; observations without valid evidence are dropped; output text is redacted again.
- Consistency checks (app/agents/consistency.py) run after citation validation and only lower certainty or warn: unsupported medium/high hypotheses and hypotheses supported only by injection-flagged lines are lowered to low; evidence_sufficient=true without a supported medium/high hypothesis becomes false; the reverse contradiction is flagged, never upgraded.
- Evaluation: backend/scripts/eval_log_agent.py runs real calls and writes docs/evaluation/phase4-log-agent-results-<label>.md (summary: docs/evaluation/phase4-summary.md). Only the evaluator reads expected.json.

## 18. RAG and Knowledge Agent (Phase 5)
- Embeddings: FastEmbed `BAAI/bge-small-en-v1.5` (384 dims, ~67 MB ONNX, CPU, local, free); model cached in backend/.cache/fastembed and baked into the Docker image at build time.
- Vector store: embedded Qdrant (`:memory:` by default, rebuilt from data/runbooks/ at start-up in about 1 s; QDRANT_PATH may persist it). Only the five fictional runbooks are indexed, labelled `data_source: simulated`; expected.json, logs, evaluation fixtures and user incidents are never indexed (user text is only a query).
- Chunking: one chunk per `##` section (≤1000 chars), IDs `RB-001#2`, content hash. Ingestion is idempotent: UUID5 point IDs, unchanged chunks skipped, changed re-embedded, removed deleted.
- Retrieval: top 6 chunks with cosine ≥ 0.60 (calibrated: relevant ≥ 0.70, off-topic ≤ 0.59), plus the remaining sections of the best-matching runbook. Nothing relevant → status `insufficient` with no LLM call.
- Knowledge Agent output: findings and suggested checks citing excerpt IDs, suspicious passages, evidence_sufficient. Post-processing removes citations to non-retrieved excerpts, drops items without valid citations or relying only on injection-flagged excerpts, forces requires_approval=true for system-changing steps, redacts output, and never upgrades evidence_sufficient.
- Results carry a "fictional ShopKart runbooks" source label; user-uploaded incidents get an applicability warning.
- Hosting: about 390–405 MB peak RSS in a 512 MB Linux container, so it fits Render free with one uvicorn worker and RAG_WARMUP_ON_STARTUP=true.
- Details, measurements and evaluation results: docs/technical/phase5-rag-knowledge-agent.md.

## 19. MCP and Diagnostic Agent (Phase 6)
- MCP server: official MCP Python SDK 2.x (`MCPServer`), stdio subprocess (`python -m app.mcp_server.server`) started per investigation by `MCPDiagnosticsClient` (tool list verified, per-call timeout, clean shutdown, minimal environment without secrets, max one concurrent subprocess).
- Tools (read-only): check_api_health, check_database_status, get_system_metrics, get_recent_errors, each taking an allowlisted scenario ID (bound by the backend) and a service from that scenario; plus check_controlled_service, a live check of OpsPilot's own intentionally failing controlled API (`/controlled-service/*`), not offered to the LLM in scenario investigations. Results are labelled `simulated` or `live`, ≤3000 chars, log lines redacted.
- Diagnostic Agent: genuine Groq tool calling (`tool_step`, parallel calls off) with the same four tool specs for every scenario (no hardcoded mapping); the backend validates name, argument keys, types, service enum, limit and duplicates before execution; refused calls are audited and never run. Limits: 4 turns, 4 executed calls, 5 s per call, 90 s, 16K tokens. A separate strict structured call produces the DiagnosticSummary citing evidence IDs (T1…); citations are validated, injection-flagged evidence cannot be the only support, sufficiency is never upgraded.
- Real user incidents: the Diagnostic Agent is skipped (no simulated evidence for real incidents).
- Memory: about 430 MB non-cache in a 512 MB Linux container during an investigation (backend + FastEmbed + Qdrant + MCP subprocess).
- Details, evaluation and measurements: docs/technical/phase6-mcp-diagnostic-agent.md.

## 20. LangGraph workflow, Resolution Agent and Investigation API (Phase 7)
- Orchestration: LangGraph `StateGraph` with a deterministic rule-based supervisor hub (conditional edges). Fixed order Log → Knowledge → Diagnostic → Resolution, each at most once (no agent loops; recursion limit 20). The Log Agent's summary and hypotheses feed the Knowledge query and the Diagnostic context. An exception inside one agent is contained as that agent's `failed` run.
- Skips: Log Agent without logs; Diagnostic Agent for anything except an authorised demo scenario (fictional diagnostics never become evidence for real incidents; also enforced inside the agent); any LLM agent when the time limit is near or the remaining tokens are reserved (6K) for the final report.
- Resolution Agent: one strict structured call over an evidence catalog of cited, non-suspicious evidence (L#, RB-xxx#n, T#, each with its data source). Code-enforced: invalid citations removed; facts need a log line or tool result (otherwise demoted to low-confidence hypotheses, never the reverse); unsupported medium/high hypotheses lowered; sufficiency never upgraded; system-changing recommendations require approval; agent disagreements listed as conflicts. Deterministic fallback report (unmerged validated findings, no priority) when the call is impossible.
- Report: validated `InvestigationReport` JSON in `investigations.report`, with an evidence list (only cited items; only cited log lines are stored), data notice (simulated vs user-provided), agent audit trail, supervisor route, token usage.
- API (approved change from the synchronous option): `POST /investigations` (multipart: scenario, or description + TXT upload/paste) validates and returns **202** with status `running`; the workflow runs as an in-process FastAPI background task (no queue, no extra service); clients poll `GET /investigations/{id}`. Reason: a real investigation needs ~14K tokens against ~8K TPM on the Groq free plan, so it takes about 1–3 minutes, more than the 120 s Vercel proxy timeout plus a possible Render cold start.
- Limits: per-investigation token budget 30K and 240 s deadline (enforced at the LLM boundary); one concurrent investigation (512 MB host, one uvicorn worker); guests 5 per session, users 10 per 24 h, global 12 per 24 h (Groq free daily request limit, ~6 LLM calls per investigation); 60 s global cooldown after provider rate limits; 5 create requests per IP per 10 min; body limit ~336 KB checked before multipart parsing (411 without Content-Length). Rate-limit waits up to 60 s (`LLM_MAX_RATE_LIMIT_WAIT_SECONDS`).
- Status life cycle: running → completed | failed, saved conditionally (`WHERE status = 'running'`); a stale sweep on reads marks rows older than the deadline + 360 s failed, so no status stays running after a crash or restart.
- Details, evaluation and measurements: docs/technical/phase7-langgraph-resolution-agent.md.

## 21. Human approval, incident tickets and AI evaluation (Phase 8)
- Endpoints: `POST /investigations/{id}/approve` (optional `priority`; omitted = the AI's suggested priority) and `POST /investigations/{id}/reject` (`reason`, 5–500 characters, cleaned and redacted). Authentication, ownership (404 for others' records), CSRF and Origin checks as for every state-changing route; unknown body fields are refused.
- State machine: `pending → approved` (only when status is `completed`; creates exactly one ticket) and `pending → rejected` (allowed for completed or failed, not running); both final. Repeating the same decision is idempotent; the opposite decision is 409. Database CHECK constraints enforce the same rules (approved requires completed; `decided_at` set exactly when decided; a reason exactly when rejected).
- Tickets: the human-chosen priority plus the AI's suggestion (to show overrides), a redacted title from the report summary, and `is_demo` for guest sessions and fictional scenarios (title prefixed `[DEMO]`). A ticket is a database record only: approving never executes a recommended action. The report is kept unchanged after rejection.
- Duplicate prevention: the investigation row is locked (`SELECT … FOR UPDATE`) for the whole decision, and `UNIQUE(tickets.investigation_id)` refuses a second ticket even if a code path skipped the lock (the existing ticket is returned).
- AI text cannot authorise: only the approve endpoint creates tickets; no workflow, agent, LLM or MCP code touches tickets or approval state (checked by a structural test). An "APPROVED" claim inside logs or model output has no effect.
- Schema changes for existing local databases: additive, idempotent statements in `init_db` (no drops); Alembic remains future work.
- Report hardening: the model's conflicts that repeat a disagreement OpsPilot already listed are dropped (agent-aware word-overlap check, reported as warnings); cited log lines matching the injection heuristic are excluded from evidence even when the model did not flag them.
- Offline AI evaluation (`backend/scripts/eval_offline.py`, also run by pytest so CI fails when a guardrail breaks): scripted adversarial model outputs through the real workflow, plus invariant checks on the recorded real reports. No API key, no cost. It does not measure real model accuracy. All real evaluation results, failures included, are kept and indexed in `docs/evaluation/README.md`.
- Details, verification and deployment mitigations: docs/technical/phase8-human-approval-evaluation.md.

## 22. Frontend and full-stack integration (Phase 9)
- Next.js 16 (App Router, TypeScript), Tailwind CSS 4, Lucide icons; no UI library. Pages: landing, login, register, dashboard (new investigation, investigation detail, history, tickets, live service check), 404.
- Same-origin proxy: `/api/*` is rewritten server-side to `BACKEND_URL` (server-only). Cookies stay first-party, the CSRF double-submit and Origin check work unchanged, no CORS, and no backend secret reaches the browser.
- Investigations: submit returns 202; the page polls `GET /investigations/{id}` every 3 s only while `running`, honours `Retry-After`, backs off on errors, and stops on completion, failure or leaving the page. Progress shows the real backend status only (no per-agent progress is invented).
- Report: hypotheses are shown as hypotheses with confidence; conflicts, missing information, injected instructions, agent activity and validation notes are visible; the report-level "simulated" label follows the investigation (ShopKart scenario), and each evidence item carries its own data-source badge.
- Decision: priority pre-filled with the AI suggestion, explicit approval confirmation, mandatory rejection reason, final states read-only; the UI states that approving executes nothing.
- One backend addition: `GET /demo/live-check` runs the existing MCP `check_controlled_service` tool outside any AI workflow (session required, 6/min per IP, shares the single investigation slot).
- Tests: Playwright mocked suite (deterministic API mocks, CI-suitable), opt-in live suite against the real backend without AI calls, and a recorded real full-stack Groq run.
- Details: docs/technical/phase9-frontend-integration.md.

## 23. Docker, CI/CD, security audit and deployment (Phase 10)
- Backend image: two-stage `python:3.13-slim`, locked dependencies, FastEmbed model and runbook index built into the image (offline at runtime), pre-compiled bytecode, pip removed, non-root user, no answer keys or env files; `init_db` (additive, idempotent) then one uvicorn worker with `--no-proxy-headers` and a 20 s graceful shutdown. On shutdown, investigations running in that process are marked failed with the restart message.
- Trusted proxy: the Next.js proxy (`src/proxy.ts`) adds a shared secret and the visitor IP; with `TRUSTED_PROXY_SECRET` set (required in production, with an https `FRONTEND_ORIGIN` and secure cookies) the backend refuses other callers (except `/health` and the controlled demo endpoints) and uses only that IP for rate limits.
- Argon2id uses OWASP's minimum configuration (19 MiB, t=2, p=1), at most 2 hashes at once, to protect the 512 MB host.
- Memory: glibc `malloc_trim` after the embedding model loads and after each investigation; 1 ONNX thread; 12 worker threads; uvicorn `--limit-concurrency 40`. Worst-case test (investigation + 12 registrations + 30 reads, 0.1 CPU) peaked at 432–451 of 512 MB.
- Daily LLM ledger (`llm_usage` table): every Groq call with all attempts (retries, failures) is recorded; an investigation starts only if its worst case (24 requests, 38K tokens) still fits under 90 requests / 180K tokens per 24 h (about 10% under Groq's free limits). At most 8 LLM calls per investigation.
- Free-tier behaviour: MCP startup timeout configurable (90 s in the image for a 0.1-CPU host); the frontend wakes a sleeping backend early, retries 502/504 for up to 3.5 minutes with an honest "starting" message; self-hosted proxy timeout set to Vercel's 120 s.
- Accessibility: WCAG AA contrast fixes; axe-core audits of every page and state in the browser suite.
- CI (GitHub Actions, no real LLM): backend tests with PostgreSQL, offline evaluation, frontend lint/types/build/Playwright, pip-audit, npm audit, gitleaks, Docker build + Trivy + production-settings smoke test. Render deploys only when checks pass; main changes only through pull requests.
- Hosting (verified 2026-12-26): Vercel Hobby + Render Free (512 MB, 0.1 CPU) + Neon Free + Groq free; rehearsal at 0.1 CPU: ~2 min cold start, investigation ~1 min with all four agents, peak 428 MB.
- Details, measurements and the deployment runbook: docs/technical/phase10-deployment-cicd.md.

### 23.x Production audit (2026-12-26)
- Live: frontend https://opspilot-ai-pi.vercel.app (Vercel Hobby), backend on Render Free, Neon Free.
- Audit score 89/100 (docs/technical/phase10-production-audit.md). Fixed through PRs: API docs public via the proxy (now disabled in production), a colour-only inline link (accessibility), and a 60 s cooldown after daily-limit refusals (now follows the provider's retry-after, capped at 1 h).
- Measured: cold start 43.8 s through the proxy; investigation 44–46 s; data persists across restarts.
- Decision to recommend: a separate Groq organization for production (local testing exhausted the shared daily quota during the audit).


## 24. Final documentation and release (Phase 11)

- Whole-system documentation: [docs/architecture.md](docs/architecture.md) (diagrams, agents, RAG, MCP, schema, security, CI/CD, file map) and [docs/api.md](docs/api.md); the phase write-ups stay the detailed source and are linked rather than duplicated.
- The README was rewritten for readers new to the project: the problem, the live demo, screenshots, features, architecture, technology choices, environment variables, actual results, the security and deployment architecture, and limitations.
- A demo video script ([docs/demo-video-script.md](docs/demo-video-script.md)) that uses one real investigation, to save the free quota, and a learning roadmap ([docs/learning-roadmap.md](docs/learning-roadmap.md)).
- Release `v1.0.0` is tagged on `main` after CI passes. No application code changed in this phase.
- Owner decision (Phase 11): no second Groq account. Production and local development keep sharing one free quota, and the app's daily ledger and honest quota messages handle it.

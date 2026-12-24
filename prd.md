# OpsPilot AI — Product Requirements Document
Version 1.0 | Five-day portfolio MVP | Free-first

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
Next.js + Tailwind frontend; Python FastAPI backend; LangGraph workflow; LangChain retrieval integration where useful; Groq-compatible LLM provider with configurable model; local sentence-transformer embeddings; Qdrant local persistent mode or a verified free hosted instance; PostgreSQL for users and incidents; official Python MCP SDK; Docker; GitHub Actions; pytest and focused browser tests. Prefer a lightweight embedding model. Use structured logs and optional Langfuse only if feasible. Verify current provider quotas, memory requirements and deployment compatibility before committing. No paid resources without approval.

Frontend → FastAPI → validation → LangGraph supervisor → log/knowledge/diagnostic nodes → resolution → report → explicit approval → ticket service → PostgreSQL.

## 5. Agent responsibilities
- Supervisor: routes to appropriate nodes based on the incident and available evidence. Use a bounded graph and structured routing; do not invent unnecessary agent loops.
- Log agent: analyse sanitised logs using LLM structured output; cite log line identifiers; distinguish facts from hypotheses.
- Knowledge agent: embed query, retrieve relevant runbook chunks, return source IDs and excerpts. Ingest seeded runbooks offline; chunk and embed documents once; do not claim unsupported facts.
- Diagnostic agent: select allowlisted read-only MCP tools. Tools: check_api_health, check_database_status, get_system_metrics, get_recent_errors. Each takes an authorised scenario/service ID, never arbitrary URLs or shell commands. Use real controlled service checks where feasible; explicitly label simulated metrics.
- Resolution agent: combine evidence, produce likely cause, uncertainty, missing information and recommended next steps. Do not execute fixes. If evidence is insufficient, ask for more information.
- Approval: separate authenticated backend action; never let LLM output substitute for consent. Create at most one ticket per investigation using idempotency and a database constraint. Rejection leaves report intact.

## 6. Data and APIs
Entities: User(id,email,password_hash,created_at); Investigation(id,owner/session_id,description,scenario_id,status,report,created_at); Ticket(id,investigation_id unique,priority,title,status,created_at). Keep raw logs transient where possible; store only sanitised evidence required for reports. Enforce ownership server-side.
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

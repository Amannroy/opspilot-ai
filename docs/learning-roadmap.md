# Learning roadmap: understanding OpsPilot AI

This is a study plan built on the actual code, using the method from the start of the project:
**Build → Understand → Verify → Test → Proceed.** For each module we will:

1. **Understand:** read the listed files in the given order and explain them in your own words.
2. **Verify:** run something and predict the result before you look at it.
3. **Test:** read one existing test, then break the code on purpose and watch that test fail.
4. **Explain:** answer the interview questions out loud, without notes.

Plan for about 10 sessions of 1.5–2 hours. Each module lists its main files and the doc that
explains the reasoning.

## Module 1: The big picture (1 session)

- **Read:**
  - [README](../README.md)
  - [architecture.md](architecture.md), sections 1–3
  - [prd.md](../prd.md), the decisions section
- **Verify:** start Postgres, the backend and the frontend locally. Open `/docs`, call `GET /health`
  and `GET /demo/scenarios`.
- **Explain:** draw the system from memory: browser → proxy → API → workflow → agents → database.
  Say why investigations are asynchronous (`202` + polling).
- **Questions:** "Walk me through what happens when a user submits an incident." "Why a
  rule-based supervisor instead of an LLM router?"

## Module 2: Backend foundations and data (1 session)

- **Read:**
  - `backend/app/main.py`
  - `core/config.py`
  - `db/models.py`
  - `db/session.py`
  - `fixtures.py`
  - `backend/data/`
- **Verify:** connect to Postgres with `docker exec` and inspect the CHECK and UNIQUE constraints
  (`\d investigations`).
- **Test:** `tests/test_database.py`. Remove the `unique=True` on `tickets.investigation_id` and see
  which test fails.
- **Questions:** "Why enforce rules in the database?" "Why UUIDs?" "How do typed settings stop
  unsafe production configuration?"

## Module 3: Authentication and security (1–2 sessions)

- **Read:**
  - `core/security.py`
  - `core/sessions.py`
  - `core/csrf.py`
  - `core/rate_limit.py`
  - `api/deps.py`
  - `services/access.py`
  - `core/proxy_trust.py`
- **Verify:** use `curl` to register, call `/auth/me` and log out. Send a POST without the CSRF
  header and predict the status code.
- **Test:** `tests/test_auth.py`, `tests/test_ownership.py` and `tests/test_proxy_trust.py`.
- **Doc:** [phase 10 §security](technical/phase10-deployment-cicd.md).
- **Questions:**
  - "HttpOnly cookies vs localStorage?"
  - "What is CSRF and how did you stop it?"
  - "How does logout work with stateless tokens?"
  - "Why 404 instead of 403?"
  - "Why can't users spoof their IP for rate limiting?"

## Module 4: Input safety (1 session)

- **Read:**
  - `safety/validation.py`
  - `safety/redaction.py`
  - `safety/untrusted.py`
  - `safety/injection.py`
  - `services/input_preparation.py`
- **Verify:** run `redact()` in a Python shell on a line that contains a password and a JWT.
- **Test:** `tests/test_redaction.py`, including the ReDoS regression tests.
- **Questions:** "Why check file bytes, not the extension?" "What is ReDoS?" "Does sanitising
  input stop prompt injection?"

## Module 5: LLM integration and the Log Agent (1 session)

- **Read:**
  - `llm/base.py`
  - `llm/groq_client.py`
  - `llm/mock.py`
  - `llm/budget.py`
  - `llm/ledger.py`
  - `agents/log_selection.py`
  - `agents/log_agent.py`
  - `agents/consistency.py`
- **Verify:** read one real result in [docs/evaluation](evaluation/README.md) and find where a
  citation was removed or confidence was lowered.
- **Test:** `tests/test_log_agent.py`. Make the mock return an invented line ID and check that it
  gets dropped.
- **Questions:**
  - "What is structured output?"
  - "How do you stop invented evidence?"
  - "What does a mock LLM prove and not prove?"
  - "How do you stay inside free rate limits?"

## Module 6: RAG and the Knowledge Agent (1 session)

- **Read:**
  - `rag/chunking.py`
  - `rag/embeddings.py`
  - `rag/store.py`
  - `agents/knowledge_agent.py`
- **Doc:** [phase 5](technical/phase5-rag-knowledge-agent.md).
- **Verify:** search for "connection pool timeout" and "jwt signature invalid". Predict the top
  runbook, then check the scores against the 0.60 threshold.
- **Test:** `tests/test_rag.py`. Run ingestion twice and confirm no duplicates.
- **Questions:** "What is an embedding?" "Why chunk by section?" "How do you handle instructions
  hidden in documents?" "Why a local embedding model?"

## Module 7: MCP and tool calling (1–2 sessions)

- **Read:**
  - `mcp_server/tools.py`
  - `mcp_server/server.py`
  - `mcp_client.py`
  - `agents/diagnostic_agent.py`
- **Doc:** [phase 6](technical/phase6-mcp-diagnostic-agent.md).
- **Verify:** start the MCP server and list its tools. Call one with a wrong scenario and see it
  refused.
- **Test:** the malicious tool-call tests (unknown tool, extra arguments, wrong service,
  repeated calls).
- **Questions:**
  - "What is MCP and why use it instead of plain function calls?"
  - "How is tool calling different from structured output?"
  - "What stops the model from doing something dangerous?"
  - "Why never use simulated diagnostics for real incidents?"

## Module 8: LangGraph workflow and the Resolution Agent (1 session)

- **Read:**
  - `workflow/supervisor.py`
  - `workflow/graph.py`
  - `agents/resolution_agent.py`
  - `services/investigations.py`
- **Doc:** [phase 7](technical/phase7-langgraph-resolution-agent.md).
- **Verify:** follow the `route` and `agents` fields of a recorded report in
  `docs/evaluation/phase7-e2e-run1-reports.json`.
- **Test:** the supervisor routing tests and the partial-failure and fallback tests.
- **Questions:**
  - "Why no agent loops?"
  - "What happens if one agent fails?"
  - "How do you avoid an investigation stuck in 'running'?"
  - "Why one investigation at a time?"

## Module 9: Human approval and evaluation (1 session)

- **Read:**
  - `services/approvals.py`
  - `safety/approval.py`
  - `scripts/eval_offline.py`
- **Doc:** [phase 8](technical/phase8-human-approval-evaluation.md).
- **Verify:** approve the same investigation twice with `curl` and compare the ticket IDs.
- **Test:** the concurrency test that sends simultaneous approvals.
- **Questions:**
  - "How do you guarantee one ticket under concurrent clicks?"
  - "Why can't LLM text authorise a ticket?"
  - "How do you evaluate an LLM system in CI without calling the LLM?"

## Module 10: Frontend, CI/CD and production (1–2 sessions)

- **Read:**
  - `frontend/src/proxy.ts`
  - `lib/api.ts`
  - `lib/use-investigation.ts`
  - `components/dashboard/report-view.tsx`
  - `.github/workflows/ci.yml`
  - `backend/Dockerfile`
  - `render.yaml`
- **Docs:**
  - [phase 9](technical/phase9-frontend-integration.md)
  - [phase 10](technical/phase10-deployment-cicd.md)
  - [production audit](technical/phase10-production-audit.md)
- **Verify:** run the mocked Playwright suite, and build the Docker image locally.
- **Questions:**
  - "Why a same-origin proxy?"
  - "How does polling respect `Retry-After`?"
  - "How did you fit everything into 512 MB?"
  - "What did the production audit find?"
  - "What would you change with a paid budget?"

## Final check

Explain the whole system in **2 minutes** (an elevator pitch) and in **10 minutes** (a
whiteboard walkthrough). Then answer, honestly:

- "What are its limitations?"
- "What was the hardest bug?" Candidates: the ReDoS in redaction, the OOM under concurrent load,
  the intermittent subprocess test, the daily-quota cooldown.
- "What would you build next?"

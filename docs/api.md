# OpsPilot AI: API reference

The FastAPI backend serves these endpoints. In development the interactive OpenAPI docs are at
`http://localhost:8000/docs`; **they are disabled in production**.

The browser never calls the backend directly. It calls `/api/<path>` on the frontend's origin, and
the Next.js proxy forwards the request to `<backend>/<path>`. In production the backend refuses
any request without the proxy secret (403 `Not allowed.`), except `/health` and
`/controlled-service/*`.

## Conventions

- **Sessions:** HttpOnly cookies (`opspilot_session` for users, `opspilot_guest` for guests), set
  by the backend. They're Secure in production, and they're SameSite=Lax.
- **CSRF protection:** every POST needs the `X-CSRF-Token` header, matching the `opspilot_csrf`
  cookie (from `GET /auth/csrf`), and an allowed `Origin`. Otherwise it gets 403.
- **Errors:** `{"detail": "<safe message>"}`. `429` and `503` responses may carry `Retry-After`
  (seconds), and the frontend honours it.
- **Ownership:** an investigation that isn't yours returns 404, never 403, so its existence isn't
  revealed.
- **Request size:** bodies over the limit get 413 before they're read.

## Health and demo

| Method and path | Auth | Description |
|---|---|---|
| `GET /health` | none | `{"status":"ok","service":…,"version":…,"environment":…}`. Used by Render's health check. |
| `GET /demo/scenarios` | none | The 4 fictional ShopKart scenarios: id, title, description, service. Answer keys are never included. |
| `GET /demo/live-check` | user or guest | Runs the one live read-only check (OpsPilot's own controlled test API) through the MCP server. No LLM. Limited to 6 a minute; 503 + `Retry-After` while an investigation holds the slot. |
| `GET /controlled-service/health`, `/orders` | none | The intentionally broken demo API that the live check inspects: `/orders` always returns 500, by design. |

## Authentication

| Method and path | Body | Success | Errors |
|---|---|---|---|
| `GET /auth/csrf` | none | `{"csrf_token": …}` and sets the CSRF cookie | none |
| `POST /auth/register` | `{"email", "password"}` (password 8–128 chars) | 201 `{"id","email","created_at"}` and a session cookie | 409 email exists, 422 invalid input, 429 (5 a minute per IP) |
| `POST /auth/login` | `{"email","password"}` | 200 `UserPublic` and a session cookie | 401 (same message for a wrong email or a wrong password), 429 (5 a minute per IP) |
| `POST /auth/logout` | none | 204; clears cookies and invalidates all of the user's sessions | none |
| `POST /auth/guest` | none | 200 `{"kind":"guest","guest":{"expires_in_seconds",…}}`; 2-hour guest cookie | 409 if already logged in, 429 (10 a minute per IP) |
| `GET /auth/me` | none | `{"kind":"user","user":{…}}` or `{"kind":"guest","guest":{…}}` | 401 without a session |

Password hashes and secrets are never returned.

## Investigations

### `POST /investigations` (202 Accepted)

`multipart/form-data` fields:

| Field | Who | Notes |
|---|---|---|
| `scenario_id` | guests (required), users (optional) | one of the 4 demo scenarios; the scenario's own description and logs are used |
| `description` | users only | incident description; validated and redacted |
| `log_file` | users only | `.txt`, UTF-8 text, size and line limits, no binary content |
| `log_text` | users only | pasted log text; same checks as `log_file` |

It returns an `InvestigationPublic` with `status: "running"`. Poll `GET /investigations/{id}` every
few seconds until the status is `completed` or `failed`.

| Error | When |
|---|---|
| 401 / 403 | no session; missing CSRF token; a guest sends free text, an upload or an unknown scenario |
| 413 / 415 / 422 | file too large, unsupported type or encoding, binary content, too many lines, invalid description |
| 429 | 5 investigations per 10 minutes per IP; a guest's 5-investigation cap; a user's 10 per 24 hours |
| 503 + `Retry-After` | another investigation is running; cooldown after the AI provider rate-limited us; global daily capacity (12 per 24 hours) used up; the daily LLM ledger has no room for a worst-case investigation; AI not configured |

### Reading investigations

| Method and path | Description |
|---|---|
| `GET /investigations` | your own investigations, newest first; guests see only their session's |
| `GET /investigations/{id}` | one investigation with its report and ticket; 404 if it isn't yours |

### Decisions

| Method and path | Body | Rules |
|---|---|---|
| `POST /investigations/{id}/approve` | `{"priority": "low"\|"medium"\|"high"\|"critical"}`; omit `priority` to accept the AI's suggestion | Owner only. The investigation must be `completed`. Creates **one** ticket; repeating the approval returns the same ticket; approving after a rejection gets 409. A failed or running investigation gets 409. A priority is required when the report has no suggestion (422). |
| `POST /investigations/{id}/reject` | `{"reason": "…"}` (5–500 chars after cleaning, redacted) | Owner only; the report is kept; rejecting after an approval gets 409. |

A ticket is a database record. Approving one never executes any recommended action.

## Response shapes

`InvestigationPublic`:

```json
{
  "id": "uuid",
  "description": "redacted description",
  "scenario_id": "payment-db-pool-exhaustion",
  "status": "running | completed | failed",
  "approval_status": "pending | approved | rejected",
  "report": "InvestigationReport | null",
  "error_message": "truthful reason when failed | null",
  "created_at": "ISO-8601",
  "decided_at": "ISO-8601 | null",
  "rejection_reason": "string | null",
  "ticket": {
    "id": "uuid", "title": "[DEMO] …", "priority": "high",
    "ai_suggested_priority": "high", "status": "open", "is_demo": true, "created_at": "ISO-8601"
  }
}
```

`InvestigationReport` (`backend/app/schemas/report.py`), main fields:

| Field | Meaning |
|---|---|
| `generated_by` | `resolution_agent`, or `fallback` (deterministic report when the LLM wasn't available) |
| `summary`, `data_notice` | plain-language summary; whether the data is simulated demo data or user-provided |
| `evidence_sufficient`, `suggested_priority` | the AI's judgement; the priority is `null` when it couldn't synthesise one |
| `confirmed_facts[]` | statements shown directly by cited log lines or tool results |
| `hypotheses[]` | possible causes with a confidence level and citations; never presented as facts |
| `recommendations[]` | advice, each with a `requires_approval` flag; never executed |
| `conflicts[]`, `missing_information[]`, `warnings[]` | disagreements between agents, gaps, and the checks that changed something |
| `evidence[]` | every cited item: `L12` (log line), `RB-001#2` (runbook excerpt), `T1` (tool result), with a source and a redacted excerpt |
| `suspicious_inputs[]` | possible prompt-injection attempts that were flagged and ignored |
| `agents[]`, `route[]`, `usage` | each agent's status, reason, tokens and latency; the supervisor's decisions; token totals |

Check the scenario ids against `GET /demo/scenarios`. The example above is illustrative.

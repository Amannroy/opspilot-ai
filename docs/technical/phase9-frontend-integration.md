# Phase 9: Professional frontend and full-stack integration

Status: implemented on `feature/phase-9-frontend`, not merged. This document is the reference for
the later learning session.

## 1. What was built

A Next.js frontend that drives the real FastAPI backend, with no fake data paths:

| Area | What the user can do |
|---|---|
| Landing (`/`) | Read what OpsPilot does, the problem, how the four agents and the human work together, capabilities, a clearly labelled sample report, the stack; Log in, Register, Try demo |
| Auth (`/login`, `/register`) | Create an account or log in against the real auth API; client-side validation mirrors the backend; rate-limit (429) messages; "session ended" notice |
| Try demo | One click: `POST /auth/guest`, then the dashboard. Guests only see the four ShopKart scenarios |
| Dashboard (`/dashboard`) | New investigation: scenario picker (guests and users) or "Your incident" (users only: description + optional TXT log with a confidential-data warning) |
| Investigation (`/dashboard/investigations/[id]`) | Honest progress while `running`, then the full report and the approve/reject panel |
| History, Tickets | Every investigation with status, decision and ticket; ticket table |
| Live service check | A separate, clearly labelled real HTTP check of the controlled test service through MCP |
| 404 | Branded not-found page |

## 2. Architecture

```
Browser ──► Next.js (port 3000)
              │  pages + client components
              │  /api/*  ── rewrite (server side) ──►  FastAPI (BACKEND_URL, default 127.0.0.1:8000)
```

**Same-origin proxy.** `next.config.ts` rewrites `/api/:path*` to the backend. The browser never
learns the backend address, so:
- the backend's cookies (`opspilot_session`/`opspilot_guest` HttpOnly, `opspilot_csrf` readable)
  are first-party cookies of the frontend origin; SameSite=Lax works without CORS;
- the CSRF double-submit works: `src/lib/api.ts` reads `opspilot_csrf` (or fetches
  `GET /auth/csrf`) and sends it as `X-CSRF-Token` on every non-GET; on a stale-token 403 it
  refreshes once and retries;
- the backend's Origin check still applies: the browser's `Origin: http://localhost:3000` is
  forwarded unchanged and must equal `FRONTEND_ORIGIN`. Verified: a forged Origin and a missing
  token both get 403 through the proxy (live Playwright test).

**No secrets in the browser.** The only frontend setting is `BACKEND_URL`, read on the server
(no `NEXT_PUBLIC_` prefix). The Groq key, database URL and session secret exist only in the
backend's environment. The build output was searched for them (none).

**Security headers** on every page: `X-Content-Type-Options: nosniff`, `Referrer-Policy`,
`X-Frame-Options: DENY`, `Permissions-Policy`; `X-Powered-By` removed.

## 3. Key mechanisms

### API client (`src/lib/api.ts`)
- One function `api<T>()`: same-origin, `credentials: "same-origin"`, `cache: "no-store"`.
- `ApiError(status, message, retryAfter)`: the backend's `detail` becomes the message; validation
  errors are joined into readable text; `Retry-After` is parsed (seconds or HTTP date).
- 502/504 or non-JSON 5xx (backend down behind the proxy) → "The OpsPilot API is not reachable".
- 401 dispatches a `opspilot:session-expired` event (unless the caller handles 401 itself).

### Session guard (`src/components/dashboard/session.tsx`)
- The dashboard layout calls `GET /auth/me`; 401 → `/login?next=<path>`.
- A 401 later (expired cookie while polling) → `/login?expired=1&next=<path>`, where the form shows
  "Your session ended". A `signingOut` flag stops sign-out itself from looking like an expiry.
- `next` is only honoured if it starts with `/dashboard` (no open redirect; tested).

### Polling (`src/lib/use-investigation.ts`)
Investigations run in a backend background task (Phase 7 decision: `POST` returns 202). The hook:
- polls `GET /investigations/{id}` every 3 s **only while the status is `running`**, and stops on
  `completed` or `failed`;
- on 429/503 waits for the server's `Retry-After`; on other errors backs off exponentially up to 30 s
  and gives up after 20 consecutive failures (a "Check again" button resumes);
- aborts the in-flight request and clears its timer when the page unmounts (tested: no requests
  after leaving the page);
- 404/422 → "Investigation not found" (others' records are 404 by design).

### Honest progress (`progress-panel.tsx`)
The backend only reports `running`, not per-agent steps, so the UI says exactly that: the real
status, an elapsed timer, the fixed agent order with the note "Live per-agent progress is not
reported by the backend yet", and why the free plan can make it take 1–3 minutes. No fake
percentages or step ticks.

### Submission (`investigation-form.tsx`)
- Guests: scenario only (the backend enforces this too).
- Users: description 10–2,000 characters; optional `.txt` ≤ 256 KB, valid UTF-8, no NUL bytes,
  ≤ 2,000 lines, checked in the browser for fast feedback. The backend checks everything again;
  the browser checks are convenience, not security.
- Double submits are blocked by an in-flight ref (tested: double-click sends one POST).
- 429/503 (busy slot, cooldown, caps): the server's message plus a countdown from `Retry-After`;
  the button is disabled until it ends.

### Report (`report-view.tsx`)
Shows, in this order: summary with suggested priority and evidence-sufficient badges; data notice;
fallback notice; most likely cause (a hypothesis with its confidence, never presented as fact);
conflicting findings; confirmed facts; missing information; other possible causes; recommended
steps with "Requires human approval" badges; evidence list with per-item data-source badges and
anchors that the citation chips link to; ignored instructions found in the data; what each agent
did (status, tools called and refused); usage and validation notes.

**Data-source labelling.** The report-level "Simulated demo data" banner follows the investigation
(`scenario_id` set ⇒ ShopKart scenario). Each evidence item has its own badge (Simulated / Live /
Your data). This was a bug found in the real run: a user's own incident cites fictional runbooks,
and inferring "simulated" from the evidence mislabelled the whole report (fixed, regression-tested).

### Decision (`decision-panel.tsx`)
- Priority radio group pre-filled with the AI suggestion (marked "AI"); a fallback report has no
  suggestion, so a priority must be chosen.
- "Approve and create ticket" asks for an explicit confirmation; the panel always states that
  approving creates a ticket record and executes nothing.
- "Reject instead" requires a 5–500 character reason. Failed investigations can only be rejected.
- Final states (Approved + ticket card, or Rejected + reason) are read-only.

### Live service check (`live-check.tsx`, backend `GET /demo/live-check`)
The one backend addition in this phase. It calls the existing MCP tool `check_controlled_service`
(real HTTP checks of a local test service, data source `live`) outside any AI workflow. Protected
like the other routes: a session is required, 6 requests a minute per IP, and it shares the single
investigation slot so it cannot add memory pressure during an investigation (503 + `Retry-After: 30`).
4 backend tests cover it, including a real MCP subprocess call against a local HTTP server.

### Accessibility
Skip link (focuses the visible `<main>`: Next.js keeps hidden copies of recent routes mounted),
labelled landmarks and regions, real `<label>`s with hint/error ids, radio groups usable with arrow
keys, visible focus rings, `aria-live` toasts, Escape closes the mobile drawer, reduced-motion
respected. Colour contrast was chosen for dark backgrounds (no automated contrast audit was run).

## 4. Design system
Dark, neutral palette (`globals.css` `@theme` tokens: canvas, surfaces, lines, three text levels,
one indigo accent) with semantic badge tones (amber high, red critical, sky simulated, violet live,
green approved). Geist Sans/Mono. Small reusable primitives in `src/components/ui/`
(Button/LinkButton, Card, Badge, Callout, Field, Skeleton, EmptyState, PageHeader, Toast). Motion:
fade/slide on entry and an indeterminate bar while running, disabled under reduced motion. No
statistics, logos or testimonials; the landing sample report is a labelled excerpt of a real Phase 7
evaluation report on fictional data.

## 5. Testing

| Suite | Command | Result (2026-12-26) |
|---|---|---|
| Backend pytest (incl. offline eval) | `bash backend/scripts/run_tests.sh` | **528 passed** |
| Offline AI eval | `uv run python -m scripts.eval_offline` | 11/11 adversarial, 9/9 recorded reports |
| ESLint | `npm run lint` | clean |
| TypeScript | `npx tsc --noEmit` | clean |
| Production build | `npm run build` | success |
| Playwright mocked | `npx playwright test --project=mocked` | **19 passed** |
| Playwright live (real backend, no AI) | `E2E_LIVE=1 npx playwright test --project=live` | **3 passed** |
| Real full stack with Groq | one-off browser script | 2/2, 24,061 tokens, $0, see `docs/evaluation/phase9-fullstack-browser-run1.md` |

**Mocked suite** (`e2e/mock-api.ts` intercepts `/api/**` with deterministic data, so it needs no
backend or AI and suits CI): landing; guest journey through approve and history; polling stops on
completion and on leaving; reject with reason; insufficient/fallback report; failed investigation;
not found; busy 503 countdown with no duplicate POST; rate-limited poll recovery; session expiry
redirect; dashboard requires a session; unreachable API with retry; register/duplicate/upload/
logout/login; open-redirect prevention; own-incident data label; live check; 404; keyboard; mobile
drawer and no horizontal overflow at 390 px. The mocked fixtures are labelled `MOCK:`: they test
the UI, not AI quality.

It runs against a **production build** on port 3100: in development, React Strict Mode runs
effects twice, which consumed the mock's one-shot states and produced false failures.

**Live suite** (`e2e/live.spec.ts`, opt-in): real guest session (HttpOnly cookie invisible to page
JavaScript, scenarios from the backend, empty history, live MCP check, sign out), real account
(register, duplicate email, wrong password, login, unknown investigation 404), and CSRF/Origin
refusal through the proxy. It must run on port 3000 because the backend trusts only `FRONTEND_ORIGIN`.

## 6. Problems found during the phase
- Mobile header overflowed by 12 px at 390 px: header Log in/Register hidden below `sm`, with a
  Log in link under the hero buttons.
- `usePathname` outside Suspense failed the build under Cache Components: the session guard uses
  `window.location`, and the dashboard layout is wrapped in Suspense.
- Sign-out raced with polling and looked like an expired session: `signingOut` flag.
- Duplicate `main` ids and the data-source label bug (section 3).
- The global daily investigation cap (12) was full during real verification; see the evaluation file.

## 7. Limitations
- No per-agent live progress (the backend does not report it); only the overall status.
- Polling, not push (no WebSocket/SSE), to stay simple on free hosting.
- Browser file checks duplicate backend rules; if limits change, both must be updated.
- Per-IP rate limits: locally uvicorn trusts `X-Forwarded-For` from 127.0.0.1, so the proxy passes
  the browser's IP. In deployment, uvicorn's `--forwarded-allow-ips` must name the real proxy, or
  every user shares the proxy's IP (or headers become spoofable). Phase 10 item.
- Accessibility was tested with keyboard checks and semantic queries, not a screen reader or an
  automated contrast audit.
- Peer-dependency warnings from `eslint-config-next` plugins with ESLint 10 (lint works; 0 vulnerabilities).

## 8. Local commands
```bash
docker compose up -d                                   # PostgreSQL
cd backend && uv run uvicorn app.main:app --port 8000  # API (docs: http://localhost:8000/docs)
cd frontend && npm install && npm run build && npm run start   # http://localhost:3000
```

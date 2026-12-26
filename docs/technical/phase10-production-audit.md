# Phase 10: Production audit of the live deployment

Date: 2026-12-26. Target: the real deployment, not localhost.

| Part | URL / version |
|---|---|
| Frontend (Vercel Hobby) | https://opspilot-ai-pi.vercel.app |
| Backend (Render Free, Docker) | https://opspilot-api-q65a.onrender.com |
| Database | Neon Free (PostgreSQL) |
| Code | https://github.com/Amannroy/opspilot-ai, `main` at `b7cee57` (after the audit fixes) |

Method: Playwright against the production URL (`E2E_BASE_URL=... npx playwright test --project=live
--project=production`, specs `frontend/e2e/live.spec.ts` and `frontend/e2e/production.spec.ts`),
plus `curl` for headers, gates and bundle checks. Synthetic data only (guest sessions,
`@example.com` accounts). Nothing was deleted. Real AI calls were kept to the minimum: 2 completed
investigations (about 21K tokens in total), on the free Groq plan.

Legend: **PASS** = executed and passed. **FIXED** = failed, fixed through a PR, verified again on
production. **UNVERIFIED** = could not be checked from outside (needs the owner's dashboards).

## Score: 89 / 100

| Area | Points | Score | Why not full marks |
|---|---|---|---|
| Deployment and configuration | 15 | 14 | free-plan status confirmed by the owner, not visible from outside |
| Frontend, accessibility, responsiveness | 15 | 14 | one serious accessibility bug found (fixed); no screen-reader or non-Chromium testing |
| Authentication and sessions | 10 | 10 | |
| AI workflow (agents, RAG, MCP, LangGraph, report quality) | 20 | 16 | full path verified for the payment scenario only; the insufficient-evidence run fell back twice because of free-plan limits; the model's sufficiency verdict is unreliable (flagged, not hidden) |
| Human approval and tickets | 10 | 10 | |
| Security | 15 | 13 | public API docs found (fixed); in-memory rate limits reset on restart; Vercel deploys are not CI-gated; documented Pillow exception |
| Performance and reliability | 10 | 8 | production memory not visible from outside; daily AI capacity is small and was exhausted |
| CI/CD | 5 | 4 | Vercel deploys without waiting for checks (mitigated by branch protection) |

## 1. Deployment

| Check | Result | Evidence |
|---|---|---|
| Frontend ↔ backend connectivity | PASS | `/api/health` through the Vercel proxy: 200, `environment: production` |
| Neon connectivity | PASS | registrations, investigations, approvals and tickets were written and read back |
| Production configuration | PASS | `APP_ENV=production` (validators require `COOKIE_SECURE`, an https `FRONTEND_ORIGIN` and `TRUSTED_PROXY_SECRET`, so the service would not start without them); cookies `Secure`; Origin check accepts only the Vercel origin |
| Deployed commit = approved code | PASS | GitHub deployment records: Render deployed `267c7ec`, then `b7cee57`, each only after its CI passed (`autoDeployTrigger: checksPass`); Vercel status success on the same commits |
| HTTPS | PASS | HTTP → HTTPS redirects (Vercel 308, Render 301); HSTS 2 years on the frontend |
| Cold start through the proxy | see section 7 | |
| Free plans | UNVERIFIED (from outside) | the owner reported Render Free, Vercel Hobby, Neon Free; behaviour matches (Render sleeps when idle). No payment method was added during this work |

## 2. Frontend

| Check | Result |
|---|---|
| Pages: `/`, `/login`, `/register`, `/dashboard` (redirects to login when signed out), 404 page | PASS (200, 404 for the unknown page) |
| Navigation and buttons: Try demo, scenario selection, start, report, approve/confirm, reject, History, Tickets, Live check, Sign out | PASS (exercised by the live and production specs) |
| Accessibility (axe, WCAG 2.1 A/AA) on public pages, guest dashboard, report page | **FIXED**: the guest dashboard failed `link-in-text-block` (serious). Fixed in PR #2; 0 violations after deployment |
| Mobile (390 × 844): no horizontal overflow on `/`, `/login`, `/register` | PASS |
| Browser console | PASS: no uncaught page errors. The only console error is the expected 404 status of the not-found page |
| Loading / waiting states | PASS: "Investigation running on the server"; quota and rate-limit refusals were shown as clear alerts with the wait time (see section 7) |

## 3. Authentication

| Check | Result |
|---|---|
| Register, duplicate email refused, wrong password refused, log in, sign out | PASS (`live.spec.ts`) |
| Guest access without registration | PASS |
| Protected routes: signed-out `/dashboard` → `/login`; API 401 without a session | PASS |
| Session isolation: a second guest gets 404 for the first guest's investigation (read, approve, UI page) and an empty list | PASS |
| Session cookie `opspilot_guest`: HttpOnly, Secure, SameSite=Lax, invisible to `document.cookie` | PASS |

## 4. AI workflow (real Groq, real MCP, real RAG)

Payment scenario (guest), one run:

| Item | Result |
|---|---|
| Status | completed in 46 s (44 s of LLM time), 6 LLM calls, 15,014 tokens |
| LangGraph route | supervisor: log_analysis → knowledge → diagnostic → resolution, each with its recorded reason |
| Log Agent | completed: 25 of 25 lines sent, 3,708 tokens |
| Knowledge Agent (RAG) | completed: top 5 retrieved chunks all from RB-001 "DB connection pool" (cosine 0.72–0.77); 2 excerpts cited in the report |
| Diagnostic Agent (MCP tool calling) | completed: the model chose `check_database_status(payment-service)`, executed through the MCP subprocess, result labelled SIMULATED |
| Resolution Agent | completed (2 rate-limit retries, recovered) |
| Report quality | correct root cause (pool exhausted by RefundReconciliationJob holding connections after v2.14.0) as a medium-confidence hypothesis; 10 confirmed facts each citing log lines or T1; every citation resolves to an evidence item; risky actions (pause job, roll back, restart) marked "requires human approval"; the agents' disagreement about evidence sufficiency shown as a conflict |

Insufficient-evidence scenario ("Intermittent 500 errors", guest), one run:

| Item | Result |
|---|---|
| Status | completed in 44 s, honest: `evidence_sufficient=false`, no high-confidence hypothesis (medium + low), 4 missing-information items, no suggested priority |
| Agents | log_analysis completed, knowledge completed, **diagnostic failed** and **resolution fell back**: "The free LLM quota is temporarily used up". The run started ~60 s after the payment run (15K tokens), above Groq's free per-minute token limit; the retry wait exceeded the configured maximum. The deterministic fallback report kept the validated findings, unmerged, and claimed nothing new |
| Rejection | PASS: rejected with a reason in the UI; shown as Rejected in history; report kept |
| Re-run (after the per-minute window) | completed with the fallback report again, because the Groq organization's **daily** request limit was used up (section 7). The full Resolution path for this scenario was therefore **not verified on production**; it was verified in the earlier real evaluations (docs/evaluation, Phases 7–9) |

## 5. Human approval

| Check | Result |
|---|---|
| Approve in the UI (with confirmation) → "Incident ticket created", `[DEMO]` ticket in Tickets | PASS |
| Duplicate prevention: 3 concurrent repeat approvals | PASS: all 200 with the **same** ticket id; exactly 1 ticket row in Tickets |
| Opposite decision after approval | PASS: reject → 409 |
| Reject with reason, history | PASS |

## 6. Security (bounded, non-destructive)

| Check | Result |
|---|---|
| Direct backend calls without the proxy secret (`/investigations`, `/auth/*`, `/demo/scenarios`, `/docs`, `/openapi.json`) | PASS: 403 |
| Direct call with a forged secret | PASS: 403 |
| Open by design: `/health`, `/controlled-service/health` (200), `/controlled-service/orders` (500 on purpose, for the MCP live check) | as designed |
| API docs through the proxy | **FIXED**: `/api/docs` and `/api/openapi.json` were public (the proxy adds the secret to every `/api/*` path, contrary to the documentation). Disabled in production in PR #2; now 404 |
| CSRF: owner request without token → 403; with a forged Origin → 403 | PASS |
| Ownership: another guest → 404; anonymous → 401 | PASS |
| Guest restrictions: free-text description, log upload, unknown/path-like scenario id | PASS: all 403 |
| Request size limit through the proxy (100 KB body to login) | PASS: 413 |
| Login rate limit, with spoofed `X-Forwarded-For` **and** spoofed `X-OpsPilot-Client-IP` on every request | PASS: 401 ×5, then 429; spoofing does not create new buckets |
| Secrets in browser code: 12 JS chunks + HTML of 4 pages searched for Groq keys, connection strings, proxy-secret names, `SECRET_KEY`, private keys, the backend host | PASS: 0 matches |
| Response headers | no framework or version headers; only the hosting providers' names (`Server: Vercel/cloudflare`, `X-Render-Origin-Server`) |

## 7. Performance and reliability

| Measure | Result |
|---|---|
| Warm `/api/health` through Vercel | 0.36–0.39 s |
| Public pages (first load in a fresh browser) | `/` 3.4 s (includes waking the API), `/login` 0.1 s, `/register` 0.5 s |
| Full investigation (4 agents) | 44–46 s |
| Quota protection | PASS (live): after the provider rate limit, a new investigation was refused for 60 s with "The free AI quota is temporarily used up. Please try again in a minute." |
| Per-IP investigation limit (5 per 10 min) | PASS (live): the 6th start from the audit's IP got "Too many attempts … try again in 541 s" |
| Production memory | UNVERIFIED from outside (Render dashboard → Metrics). Locally, the same image under a worst-case burst peaked at 432–451 of 512 MB (see phase10-deployment-cicd.md §5.1) |

### Cold start and restart persistence

After 16.5 minutes with no traffic (Render Free sleeps after 15), one request to `/api/health`
through the Vercel proxy:

| Measure | Result |
|---|---|
| First request (instance asleep) | **200 after 43.8 s**, on the first attempt, inside Vercel's 120 s proxy limit |
| Next request | 0.46 s, which confirms the instance had been asleep and was restarted |
| Persistence after the restart | PASS: with the saved synthetic guest session, the payment investigation was still `completed`, `approved`, with the same single `[DEMO]` ticket (`high`); 1 investigation and 1 ticket listed. Data lives in Neon, not in the container |

### Daily quota observed live

The re-run of the insufficient-evidence scenario (18 minutes after the last AI call) completed with
the honest fallback report again: the Diagnostic Agent was refused at once, without retrying.
One minimal Groq request with the local development key returned
`x-ratelimit-remaining-requests: 0` of 100 (rolling 24 h). Most of that day's requests came from
local stress tests and rehearsals; production failed at the same moment, which fits both keys
sharing one Groq organization. Groq limits apply per organization, so the production ledger
(which sees only production calls) could not know. No further AI calls were made.

This exposed a weakness, fixed in this PR (bug 3 in section 9): after a daily-limit refusal, the
cooldown was only 60 s, so every minute a new investigation would be accepted and end in a fallback
report, while the message said "try again in a minute".

## 8. CI/CD

| Check | Result |
|---|---|
| GitHub Actions on PRs and `main`: backend (553 tests + offline evaluation), frontend (lint, types, build, 25 mocked browser tests), security (pip-audit, npm audit, gitleaks), Docker (Trivy, production smoke test) | PASS on PR #1, PR #2 and both `main` merges |
| Branch protection on `main` | PASS: PR required, 4 checks required and up to date, admins included, no force pushes or deletions |
| Render deploys only after checks pass | PASS (deployment records) |
| Vercel production deploys | deploys on every push to `main` without waiting for CI. Because `main` only changes through PRs whose checks passed, only tested code reaches it; recommendation in section 10 |

## 9. Bugs found and fixed (PR #2, merged `b7cee57`, verified on production)

1. **API docs publicly reachable** through the proxy (`/api/docs`, `/api/openapi.json`), contradicting
   the documentation. Low impact (every endpoint still enforces auth, CSRF and ownership) but it exposed
   the full API structure. Fix: no docs routes when `APP_ENV=production`; test proves a proxied
   request gets 404.
2. **Accessibility: link distinguished by colour only** on the guest dashboard (axe
   `link-in-text-block`, serious). Fix: inline text links always underlined. The mocked accessibility
   test claimed to cover the guest dashboard but ran as a user; a real guest test now exists and was
   shown to fail on the old code.

3. **Daily-limit cooldown too short** (found on production, section 7). After a provider refusal
   with a long retry-after (daily limits), the quota cooldown stayed at 60 s and the user was told
   "try again in a minute". Fix: the cooldown follows the provider's retry-after, at least 60 s and at
   most 1 hour, and the message states the real wait ("in about 30 minutes"). Tests cover the
   retry-after pass-through, the cap and the message. Live verification would need the daily limit to
   run out again, so it is covered by tests only.

Earlier, in the pre-publication review: the daily LLM budget did not count retries (fixed with the
`llm_usage` ledger) and the 512 MB container could be OOM-killed under a burst (fixed, see
phase10-deployment-cicd.md §5.1). CI also caught a test that depended on a local Groq key.

## 10. Limitations and recommendations

- **Free-plan AI limits:** two investigations within about a minute exceed Groq's free per-minute
  token limit; the second then degrades to the honest fallback report (observed live). Daily capacity
  is about 12 investigations.
- **Evidence-sufficiency verdict** from the model is often more cautious than its own hypotheses; it is
  flagged as a contradiction, never upgraded (known since Phase 4).
- **In-memory rate limits and cooldown** reset when the free instance restarts or sleeps.
- **Vercel is not CI-gated:** consider Vercel "Deployment Checks" (wait for the GitHub checks before
  promoting) once its availability on the Hobby plan is confirmed.
- **Groq quota is per organization** (observed: the daily requests ran out because of local testing):
  use a separate Groq account or organization for production, so development never consumes the
  public demo's quota. The ledger only sees production calls.
- **Pillow CVE exception** (documented; no fixed release; OpsPilot never processes images).
- **Not tested here:** screen readers, other browsers than Chromium, load beyond a single user.

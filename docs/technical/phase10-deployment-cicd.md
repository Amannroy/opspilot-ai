# Phase 10: Docker, CI/CD, security audit and deployment

Status (2026-12-26): everything that needs no account access is implemented and verified locally
on `feature/phase-10-deploy-cicd`. Public deployment waits for the owner's approval and accounts
(section 9). Nothing has been deployed or pushed.

## 1. Target architecture (all free plans)

```
Browser ──HTTPS──► Vercel (Next.js, Hobby)
                     │  src/proxy.ts: /api/* → BACKEND_URL
                     │  + X-OpsPilot-Proxy-Secret, + X-OpsPilot-Client-IP
                     ▼
                   Render (Docker web service, Free: 512 MB, 0.1 CPU)
                     │  uvicorn, 1 worker ─ FastAPI ─ LangGraph ─ RAG (FastEmbed + embedded Qdrant)
                     │                                  └─ MCP stdio subprocess (per use)
                     ├──► Neon PostgreSQL (Free)
                     └──► Groq API (free plan)
```

## 2. Backend image (`backend/Dockerfile`)

| Choice | Why |
|---|---|
| Two stages, `python:3.13-slim`, deps from `uv.lock` (`uv sync --frozen --no-dev`) | exact versions, no build tools at runtime |
| FastEmbed model downloaded at build, `HF_HUB_OFFLINE=1` at runtime | no Hugging Face call or download on start; works offline |
| Runbook index pre-built at build (`QDRANT_PATH=/app/.cache/qdrant`) | `ingest()` finds every chunk hash unchanged and embeds nothing: about 1 minute less cold start at 0.1 CPU |
| `compileall` of the app code | the runtime cannot write `.pyc`; each process (incl. each MCP subprocess) would recompile |
| pip and ensurepip removed from the runtime | not needed; their vendored urllib3/msgpack/setuptools were 5 fixable HIGH findings |
| Non-root user (uid 10001) | container compromise does not mean root |
| `.dockerignore` drops tests, scripts, caches, `.env*`, **`expected.json` answer keys and evaluation fixtures** | the app never loads them; CI asserts none is in the image |
| `CMD`: `init_db` then `exec uvicorn … --workers 1 --no-proxy-headers --timeout-graceful-shutdown 20` | idempotent additive schema setup (Render Free has no pre-deploy step); one worker because rate limits, the investigation slot and the quota guard are in process memory and two model copies do not fit in 512 MB; `exec` makes uvicorn PID 1 so SIGTERM triggers a graceful shutdown |
| `HEALTHCHECK` on `/health` | Docker-level health; Render uses `healthCheckPath` |
| `MCP_STARTUP_TIMEOUT_SECONDS=90` | the MCP SDK import alone takes ~26 s at 0.1 CPU (0.7 s at 1 CPU); 20 s (local default) made diagnostics fail |

MCP isolation is unchanged: each use still starts `python -m app.mcp_server.server` as a separate
process with only `PYTHONPATH` and `CONTROLLED_SERVICE_URL` in its environment (no secrets).

**Graceful shutdown.** On SIGTERM uvicorn stops accepting requests and waits up to 20 s. Then the
lifespan hook marks investigations that *this process* is running as FAILED ("server restarted,
run it again") instead of leaving them "running" until the 10-minute stale sweep. Rows of another
instance (Render overlaps instances during zero-downtime deploys) are not touched. Result writes
only succeed while a row is still RUNNING, so a late finish cannot overwrite that.

## 3. Trusted proxy (security audit item 13)

Problem: Render's load balancer adds `X-Forwarded-For`, and Render sets `FORWARDED_ALLOW_IPS=*`
by default (documented in its environment-variables page), so uvicorn would believe any caller's
claimed IP: anyone calling the backend URL directly could rotate fake IPs and bypass the per-IP
limits (login, register, guest, investigations).

Design:
- `frontend/src/proxy.ts` (Next 16 "proxy", formerly middleware) rewrites `/api/*` to `BACKEND_URL`,
  deletes any client-sent `x-opspilot-*` headers, and adds `X-OpsPilot-Proxy-Secret` and
  `X-OpsPilot-Client-IP` (from `X-Forwarded-For`, which Vercel overwrites with the visitor's address).
- `backend/app/core/proxy_trust.py`: with `TRUSTED_PROXY_SECRET` set, every request except
  GET/HEAD on `/health` and the two fixed-response controlled-demo endpoints gets 403 without the
  secret (constant-time compare). The rate-limit IP comes only from `X-OpsPilot-Client-IP`
  (validated with `ipaddress`; garbage → one shared "unknown" bucket). uvicorn runs with
  `--no-proxy-headers`, so forwarded headers are ignored entirely.
- Production refuses to start without the secret (≥ 32 chars), with an `http://` frontend origin,
  or with insecure cookies.
- The controlled demo endpoints stay open because the MCP subprocess calls them directly and is
  deliberately not given the secret; they return fixed responses and touch no data.

Side effects: `/docs` and `/openapi.json` are not publicly reachable in production (they need the
secret); the browser can never reach the backend directly, which also removes a cross-origin surface.

## 4. Security audit results

| Area | Result |
|---|---|
| Auth, cookies, CSRF, ownership | unchanged and re-verified (537 backend tests; live browser suite through the proxy: HttpOnly session cookie invisible to JS, forged Origin and missing CSRF token → 403) |
| HTTPS / cookies in production | `APP_ENV=production` forces `COOKIE_SECURE=true` and an `https://` `FRONTEND_ORIGIN`; HSTS header on the frontend; Render and Vercel terminate TLS. To verify on the live URL (section 9). |
| Rate limits and AI quota | per-IP limits now use the proxy-vouched IP (tests prove a spoofed `X-Forwarded-For` does not create a new bucket); global 12 investigations/24 h, 10 per user, 5 per guest, one at a time, 60 s cooldown. Groq free limits for `openai/gpt-oss-120b`: 10 RPM, 100 RPD, 8K TPM, 200K TPD. 12 × ~7 calls = 84 requests and 12 × ~15K = 180K tokens per day stay inside them. |
| Memory abuse | Argon2id needs ~64 MB per hash; at most 2 hashes run at once (`MAX_CONCURRENT_PASSWORD_HASHES`), so login bursts queue instead of exceeding 512 MB |
| Guest isolation | unchanged: signed guest cookie, scenario-only, 5 investigations, ownership by guest ID, demo tickets marked `[DEMO]` |
| Python dependencies (`pip-audit`, prod deps) | 1 finding: Pillow CVE-2026-137940 (ImageMath, **no fixed release**). Not reachable: Pillow comes only from fastembed's image support; OpsPilot never imports PIL or decodes images. Ignored by ID in CI with this justification; remove when fixed. |
| npm (`npm audit`, all deps) | 0 vulnerabilities |
| Container (Trivy, HIGH/CRITICAL) | 0 fixable; 0 secrets. 53 HIGH findings in Debian base packages have no released fix (CI fails on fixable ones only) |
| Secrets in Git history (gitleaks, all commits) | 0 after allowlisting one false positive (an evaluation case ID containing "secret"); committable working-tree files: 0 |
| Secrets in builds | the proxy secret, Groq key, DB password and session key appear nowhere in `.next/` (built with the secret set) or in the image (no `.env`; all from the environment) |
| Accessibility | axe-core (WCAG 2.1 A/AA) now audits every page and state in CI. Fixed: subtle text 3.4–4.1:1 → ≥ 4.8:1 (`#8b8b95`), white on primary buttons 3.1:1 → 5.2:1 (`accent-solid #565ee0`), white on approve button 3.8:1 → ≥ 5.4:1 (emerald-700). The audit was shown to fail with the old colour (16 violations). |
| Deleting records to bypass limits | not done in this phase; rehearsals used a separate local database (`opspilot_rehearsal`) |

## 5. Measurements (local Docker rehearsal)

Method: the production image, `docker run --memory=512m --memory-swap=512m --cpus=<n>`, production
settings with the proxy secret, a separate empty database, real Groq calls. The only difference
from production: `APP_ENV=production-rehearsal` with `FRONTEND_ORIGIN=http://localhost:3000`
(production requires https). Docker's `--cpus` quota is a model of Render's "0.1 CPU", not a
guarantee: real Render behaviour must be checked after deployment.

| CPU | Cold start to healthy | Idle RAM | Live MCP check | Register (Argon2) | Real investigation | Peak RAM |
|---|---|---|---|---|---|---|
| 0.1, first image | 237 s | 383 MB | fails (MCP start > 20 s) | 8.7 s | 47 s, Diagnostic Agent failed | 460 MB |
| **0.1, final image** | **118–124 s** | **352 MB** | **24–26 s** | ~9 s | **60 s, all 4 agents, 14,876 tokens** | **428 MB** |
| 0.5 | 23 s | 384 MB | 5.0 s | 0.8 s | 71 s, all 4 agents, 16,847 tokens; 30 concurrent requests during it all 200 | 459 MB |
| 1.0 | 9 s | 383 MB | 2.0 s | 0.5 s | – | – |

At 0.1 CPU, `import app.main` alone took 184 s (3.4 s at 1 CPU): CPU-quota throttling hurts
far more than 10×. Pre-compiling and the pre-built index brought the cold start to ~2 minutes.

Restart recovery (0.1 CPU): `docker restart` during an investigation → graceful stop in 26 s; the
interrupted investigation was FAILED with the restart message immediately; healthy again after
111 s; the guest session (signed cookie) still worked.

Memory headroom: ~84 MB at the investigation peak (428 of 512 MB). One investigation at a time and
the Argon2 cap keep it there; heavier concurrency is refused (503 + Retry-After), not attempted.

## 6. Free-tier verification (official docs, read 2026-12-26)

| Service | Plan and limits that matter | Qualifies? |
|---|---|---|
| **Vercel Hobby** ($0) | 100 GB transfer, 1M function invocations, 4 h active CPU per month; **proxied request timeout 120 s**; Hobby cannot connect repos owned by GitHub *organizations*; exceeding limits pauses features for 30 days (no paid overage on Hobby). Fair-use page lists "Proxies and VPNs" as not fair use; our rewrite only forwards this app's own API calls (Vercel's documented external-rewrite feature), not general traffic. | Yes, from a personal GitHub account |
| **Render Free** ($0) | 512 MB, 0.1 CPU; sleeps after 15 min without traffic, ~1 min to spin up; 750 instance hours per workspace per month; 5 GB outbound bandwidth and 500 build minutes (suspended or builds disabled when exceeded without a payment method); ephemeral disk; may restart at any time; Docker supported; `autoDeployTrigger: checksPass`. No card stated as required. | Yes, with ~2-minute cold starts (rehearsal) |
| **Neon Free** ($0, "no credit card required") | 1 GB storage per project, 100 CU-hours per month, scale to zero after 5 min (cannot disable on Free), resume "within a few hundred milliseconds", 5 GB egress; on exceeding, compute is suspended until the next month (data is not deleted). Postgres 17 available. | Yes (our data is a few MB) |
| **Groq free** | `openai/gpt-oss-120b` is a production model with tool use and strict structured outputs; 10 RPM, 100 RPD, 8K TPM, 200K TPD (confirm in console → Settings → Limits; the docs table is ambiguous between Free and Developer). | Yes, within our daily caps |
| **GitHub Actions** | standard runners free for **public** repositories; private repos on GitHub Free get ~2,000 Linux minutes per month; 6 h per job; service containers on Ubuntu runners. | Yes |

Alternatives checked: Hugging Face **Docker** Spaces now need a paid PRO plan ($9/month); Koyeb's
free instance is also 0.1 vCPU / 512 MB. Render Starter (paid) gives 0.5 CPU, matching the 0.5-CPU
rehearsal row (23 s cold start). Not used without approval.

## 7. Free-tier behaviour built into the frontend

- Pages with the Try-demo button (landing, login, register) send one `GET /api/health` on load to
  start waking a sleeping backend before the visitor clicks.
- `api.ts` marks 502/504/non-JSON 5xx as `unreachable`; `retryWhileWaking()` retries every 5 s
  for up to 3.5 minutes. Try demo shows "Waking the server…"; the dashboard shows "Starting the
  OpsPilot server… 1–3 minutes", then continues by itself. Both are covered by mocked browser tests.
- `experimental.proxyTimeout: 120000` makes self-hosted `next start` match Vercel's 120 s.

## 8. CI/CD (`.github/workflows/ci.yml`)

Runs on every pull request and on pushes to main; no Groq key, no cost.

| Job | Steps |
|---|---|
| backend | Postgres 17 service; `uv sync --frozen`; cached embedding model; `scripts/run_tests.sh` (537 tests incl. offline-evaluation and guardrail tests; full log kept as artifact); offline evaluation report |
| frontend | `npm ci`, lint, `tsc`, production build, Playwright mocked suite (24 tests incl. axe audits) |
| security | `pip-audit` (prod deps, one justified ignore), `npm audit --omit=dev --audit-level=high`, gitleaks over the full history |
| docker | build the image; Trivy (fail on fixable HIGH/CRITICAL); assert no `expected.json`/`.env` in the image; smoke test with production settings in 512 MB: `/health` 200, direct call 403, proxied call 200 |

Gating: Render deploys only when all checks on the main commit pass (`checksPass`). Main must be
protected so it changes only through pull requests with passing checks (GitHub ruleset: require a
pull request, require status checks `backend`, `frontend`, `security`, `docker`, block force pushes).
Vercel builds production from main (which is gated) and previews for PRs; production environment
variables are set for the Production environment only. The workflow could not be run on GitHub
yet (no repository); every step was run locally instead (section 10).

## 9. Deployment runbook (needs the owner)

Environment variables (names only):

| Where | Variable | Value |
|---|---|---|
| Render | `DATABASE_URL` | Neon string as `postgresql+psycopg://USER:PASSWORD@HOST/DB?sslmode=require` (direct, non-pooler host: one backend instance with a small pool; `pool_pre_ping` handles scale-to-zero) |
| Render | `SECRET_KEY` | new random ≥ 32 chars |
| Render + Vercel | `TRUSTED_PROXY_SECRET` | the same new random ≥ 32 chars |
| Render | `GROQ_API_KEY` | preferably a separate key for production, so it can be revoked alone |
| Render | `FRONTEND_ORIGIN` | the Vercel production URL, e.g. `https://opspilot-ai.vercel.app` |
| Vercel | `BACKEND_URL` | the Render URL, e.g. `https://opspilot-api.onrender.com` |

Fixed in the image: `APP_ENV=production`, `COOKIE_SECURE=true`, `RAG_WARMUP_ON_STARTUP=true`,
`QDRANT_PATH`, `HF_HUB_OFFLINE=1`, `MCP_STARTUP_TIMEOUT_SECONDS=90`, `PORT=10000`.

Database: `init_db` runs at container start and only creates tables or applies additive upgrades.
The public database starts empty; no local records are copied.

Order: GitHub repo and PR → Neon project → Render Blueprint (env vars) → Vercel project (root
directory `frontend`, env vars) → set `FRONTEND_ORIGIN` on Render to the Vercel URL → merge the PR →
CI → Render deploys → live verification (HTTPS, cookies `Secure`/`HttpOnly`, direct backend call
403, guest demo, report, approval, history, memory in the Render dashboard, cold start after 15 min idle).

## 10. Local verification of this phase

| Check | Result |
|---|---|
| Backend tests | 537 passed |
| Frontend lint, `tsc`, build | clean |
| Playwright mocked (incl. 3 axe audits, 2 cold-start tests) | 24 passed |
| Playwright live, production image at 0.1 CPU behind the real proxy with the secret | 3 passed |
| Real investigations in the container | 0.5 CPU: completed, 4/4 agents; 0.1 CPU: completed, 4/4 agents (after the MCP timeout fix) |
| pip-audit / npm audit / Trivy / gitleaks | see section 4 |

## 11. Limitations

- Cold starts: ~2 minutes after 15 idle minutes (plus Render's own ~1 minute), measured with a
  Docker CPU quota, not on Render. The first request may still meet Vercel's 120 s limit; the UI
  retries and says why.
- 0.1 CPU makes registration (~9 s) and the live check (~25 s) slow; investigations are dominated
  by Groq rate-limit waits anyway (~1 minute).
- In-memory rate limits and quota counters reset on restart or spin-down (documented since Phase 2);
  the daily caps are re-derived from the database where they are counted from rows.
- Image size 873 MB (onnxruntime, numpy, qdrant, langchain); fine for Render, slow-ish to build.
- Previews on Vercel: the backend accepts only the production origin, so preview deployments can
  show pages but cannot sign in. Intentional for the MVP.
- Single instance by design; scaling out would need Redis for limits and a real job queue.

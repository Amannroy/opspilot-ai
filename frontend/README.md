# OpsPilot AI frontend

Next.js 16 (App Router, TypeScript, Tailwind CSS 4, Lucide icons). The browser only ever talks to
this app: `/api/*` is rewritten server-side to the FastAPI backend (`BACKEND_URL`, server-only,
default `http://127.0.0.1:8000`), so session cookies stay first-party and no secret reaches the browser.

## Run locally

Prerequisites: the backend running on port 8000 (see the repository README) with
`FRONTEND_ORIGIN=http://localhost:3000`.

```bash
npm install
npm run dev                         # http://localhost:3000 (development)
# or a production build:
npm run build && npm run start      # http://localhost:3000
```

## Checks

```bash
npm run lint
npx tsc --noEmit
npm run build
npx playwright install chromium     # once
npx playwright test --project=mocked            # 19 browser tests, mocked API, no backend or AI needed
E2E_LIVE=1 npx playwright test --project=live   # 3 tests against the real backend (no AI calls)
```

The mocked suite builds and serves a production build on port 3100. The live suite uses port
3000, because the backend's Origin check only trusts `FRONTEND_ORIGIN`; stop any other server on
port 3000 first.

Design and implementation notes: `../docs/technical/phase9-frontend-integration.md`.

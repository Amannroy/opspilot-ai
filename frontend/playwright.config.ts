import { defineConfig, devices } from "@playwright/test";

/*
 * Two suites:
 *  - "mocked" (default, CI-friendly): every /api request is intercepted in the browser and answered
 *    with deterministic, scripted data (e2e/mock-api.ts). No backend, no database, no LLM calls.
 *  - "live" (opt-in, E2E_LIVE=1): runs against the real FastAPI backend through the Next.js proxy.
 *    It never starts an AI investigation, so it uses no LLM quota.
 */
// Always a production build (no dev-only behaviour such as React Strict Mode double effects).
// The live suite must run on the origin the backend trusts (FRONTEND_ORIGIN, default
// http://localhost:3000), otherwise the backend's Origin check rightly refuses every POST.
const live = process.env.E2E_LIVE === "1";
const port = Number(process.env.E2E_PORT ?? (live ? 3000 : 3100));
// Production audit (opt-in): E2E_BASE_URL=https://<deployment> runs the live and production
// suites against that deployment. Nothing is started locally. It runs real AI investigations,
// so it uses free LLM quota: run it deliberately, not in CI.
const external = process.env.E2E_BASE_URL?.replace(/\/+$/, "");
const baseURL = external ?? `http://localhost:${port}`;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? 2 : undefined,
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]],
  use: {
    baseURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "mocked", testIgnore: /(live|production)\.spec\.ts/, use: { ...devices["Desktop Chrome"] } },
    ...(live || external ? [{ name: "live", testMatch: /live\.spec\.ts/, use: { ...devices["Desktop Chrome"] } }] : []),
    ...(external ? [{ name: "production", testMatch: /production\.spec\.ts/, use: { ...devices["Desktop Chrome"] } }] : []),
  ],
  webServer: external ? undefined : {
    command: `npm run build && npm run start -- -p ${port}`,
    url: baseURL,
    reuseExistingServer: false,
    timeout: 240_000,
  },
});

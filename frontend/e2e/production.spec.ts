/* eslint-disable @typescript-eslint/no-explicit-any -- the audit reads raw API JSON */
import AxeBuilder from "@axe-core/playwright";
import { expect as baseExpect, test, type APIRequestContext, type BrowserContext, type Page } from "@playwright/test";
import { writeFileSync } from "node:fs";

/*
 * Production audit: runs against a real deployment (E2E_BASE_URL), through the Vercel proxy, with
 * the real backend, database and Groq. It starts TWO real AI investigations (payment scenario and
 * the insufficient-evidence scenario), so it uses roughly 30K tokens of the free LLM quota.
 * Synthetic data only (guest sessions, @example.com accounts). Nothing is deleted.
 * Run deliberately: E2E_BASE_URL=https://... npx playwright test --project=live --project=production
 */

test.describe.configure({ mode: "serial", timeout: 600_000 });
const expect = baseExpect.configure({ timeout: 60_000 });
const BASE = (process.env.E2E_BASE_URL ?? "").replace(/\/+$/, "");
const OUT = process.env.E2E_AUDIT_OUT; // optional folder for the raw evidence (JSON) of this audit
const save = (name: string, data: unknown) => OUT && writeFileSync(`${OUT}/${name}.json`, JSON.stringify(data, null, 2));

const PAYMENT = "Checkout payments failing with 503 errors";
const UNKNOWN = "Intermittent 500 errors on order details page";
const audit: Record<string, unknown> = {};
let paymentId = "";
let ownerContext: BrowserContext;

/** Uncaught page errors and console errors, so the report can state what the browser saw. */
function watchConsole(page: Page, label: string) {
  const seen: string[] = [];
  page.on("pageerror", (e) => seen.push(`pageerror: ${e.message}`));
  page.on("console", (m) => m.type() === "error" && seen.push(`console: ${m.text()}`));
  audit[`console:${label}`] = seen;
  return seen;
}

async function mutationHeaders(context: BrowserContext) {
  const csrf = (await context.cookies()).find((c) => c.name === "opspilot_csrf")?.value ?? "";
  return { "X-CSRF-Token": csrf, Origin: BASE, "Content-Type": "application/json" };
}

async function axe(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  return result.violations.map((v) => `${v.id} (${v.nodes.length})`);
}

async function startGuest(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Try the demo, no sign-up" }).click();
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: 240_000 }); // includes a possible cold start
  await expect(page.getByText("Guest session").first()).toBeVisible();
}

/** Start a scenario and wait for the real backend to finish (polling is the app's own). */
async function runScenario(page: Page, request: APIRequestContext, title: string) {
  await page.getByText(title).click();
  const started = Date.now();
  await page.getByRole("button", { name: "Start investigation" }).click();
  await expect(page).toHaveURL(/\/dashboard\/investigations\/[0-9a-f-]{36}$/);
  const id = page.url().split("/").pop()!;
  await expect(page.getByText("Investigation running on the server")).toBeVisible();
  let body: any;
  await baseExpect
    .poll(async () => {
      body = await (await request.get(`/api/investigations/${id}`)).json();
      return body.status;
    }, { timeout: 420_000, intervals: [10_000] })
    .toMatch(/completed|failed/);
  return { id, body, seconds: Math.round((Date.now() - started) / 1000) };
}

test("public pages: load, accessibility, mobile layout, console", async ({ page }) => {
  const errors = watchConsole(page, "public");
  const timings: Record<string, number> = {};
  for (const path of ["/", "/login", "/register", "/no-such-page"]) {
    const t = Date.now();
    await page.goto(path);
    timings[path] = Date.now() - t;
    await page.emulateMedia({ reducedMotion: "reduce" });
    expect(await axe(page), `axe on ${path}`).toEqual([]);
  }
  await expect(page.getByText(/not found/i).first()).toBeVisible(); // the 404 page
  await page.setViewportSize({ width: 390, height: 844 });
  for (const path of ["/", "/login", "/register"]) {
    await page.goto(path);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `horizontal overflow on ${path} (mobile)`).toBeLessThanOrEqual(0);
  }
  audit.publicPageLoadMs = timings;
  expect(errors.filter((e) => e.startsWith("pageerror"))).toEqual([]);
});

test("guest: payment investigation runs all four agents, report is cited, approval creates exactly one ticket", async ({ browser }) => {
  ownerContext = await browser.newContext();
  const page = await ownerContext.newPage();
  const errors = watchConsole(page, "guest-payment");
  await startGuest(page);

  // Session cookie: HttpOnly, Secure, SameSite=Lax; never readable by page JavaScript.
  const cookies = await ownerContext.cookies();
  const guest = cookies.find((c) => c.name === "opspilot_guest")!;
  const csrf = cookies.find((c) => c.name === "opspilot_csrf")!;
  expect([guest.httpOnly, guest.secure, guest.sameSite]).toEqual([true, true, "Lax"]);
  expect([csrf.httpOnly, csrf.secure]).toEqual([false, true]); // double-submit token: readable by design
  expect(await page.evaluate(() => document.cookie)).not.toContain("opspilot_guest");
  audit.cookies = cookies.map(({ name, httpOnly, secure, sameSite }) => ({ name, httpOnly, secure, sameSite }));
  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(await axe(page), "axe on dashboard").toEqual([]);

  // Guest restrictions: no free text, no uploads, only the four demo scenarios.
  const headers = await mutationHeaders(ownerContext);
  const freeText = await ownerContext.request.post("/api/investigations", {
    headers: { "X-CSRF-Token": headers["X-CSRF-Token"], Origin: BASE },
    multipart: { description: "Synthetic audit: guests must not send free text to the AI." },
  });
  const upload = await ownerContext.request.post("/api/investigations", {
    headers: { "X-CSRF-Token": headers["X-CSRF-Token"], Origin: BASE },
    multipart: { description: "Synthetic audit upload", log_file: { name: "a.txt", mimeType: "text/plain", buffer: Buffer.from("ERROR synthetic\n") } },
  });
  const unknownScenario = await ownerContext.request.post("/api/investigations", {
    headers: { "X-CSRF-Token": headers["X-CSRF-Token"], Origin: BASE },
    multipart: { scenario_id: "../../etc/passwd" },
  });
  audit.guestRestrictions = { freeText: freeText.status(), upload: upload.status(), unknownScenario: unknownScenario.status() };
  for (const r of [freeText, upload, unknownScenario]) expect(r.status()).toBeGreaterThanOrEqual(400);
  expect(freeText.status()).toBeLessThan(500);

  // The real investigation.
  const run = await runScenario(page, ownerContext.request, PAYMENT);
  paymentId = run.id;
  save("payment-investigation", run.body);
  const report = run.body.report;
  audit.payment = {
    status: run.body.status, seconds: run.seconds, usage: report.usage, route: report.route,
    agents: report.agents.map((a: any) => `${a.agent}:${a.status}`),
    evidenceKinds: [...new Set(report.evidence.map((e: any) => e.kind))],
    evidenceSufficient: report.evidence_sufficient, priority: report.suggested_priority, warnings: report.warnings,
  };
  expect(run.body.status).toBe("completed");
  expect(report.generated_by).toBe("resolution_agent");
  for (const agent of ["log_analysis", "knowledge", "diagnostic", "resolution"]) {
    expect(report.agents.find((a: any) => a.agent === agent)?.status, agent).toMatch(/completed|insufficient/);
  }
  const kinds = new Set(report.evidence.map((e: any) => e.kind));
  expect(kinds.has("log_line") && kinds.has("runbook_excerpt") && kinds.has("tool_result")).toBe(true); // logs + RAG + MCP
  const cited = new Set(report.evidence.map((e: any) => e.id));
  for (const item of [...report.confirmed_facts, ...report.hypotheses]) {
    for (const id of item.evidence_ids ?? []) expect(cited.has(id), `citation ${id} resolves`).toBe(true);
  }

  // The rendered report.
  await expect(page.getByRole("region", { name: "Most likely cause" })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText("Simulated demo data", { exact: true })).toBeVisible();
  await expect(page.getByText(/does not run, schedule or automate/).first()).toBeVisible();
  expect(await axe(page), "axe on report").toEqual([]);

  // Human approval through the UI.
  await page.getByRole("button", { name: "Approve and create ticket" }).click();
  await page.getByRole("button", { name: "Confirm approval" }).click();
  await expect(page.getByText("Incident ticket created")).toBeVisible();
  const ticketId = (await (await ownerContext.request.get(`/api/investigations/${paymentId}`)).json()).ticket?.id;
  expect(ticketId).toBeTruthy();

  // Duplicate prevention: three concurrent repeats return the same ticket; the opposite decision is refused.
  const mh = await mutationHeaders(ownerContext);
  const repeats = await Promise.all([1, 2, 3].map(() =>
    ownerContext.request.post(`/api/investigations/${paymentId}/approve`, { headers: mh, data: { priority: "high" } })));
  const repeatTickets = await Promise.all(repeats.map(async (r) => (await r.json()).ticket?.id));
  const reject = await ownerContext.request.post(`/api/investigations/${paymentId}/reject`, { headers: mh, data: { reason: "Synthetic audit: must be refused" } });
  audit.duplicates = { repeatStatuses: repeats.map((r) => r.status()), sameTicket: repeatTickets.every((t) => t === ticketId), rejectAfterApprove: reject.status() };
  expect(repeatTickets.every((t) => t === ticketId)).toBe(true);
  expect(reject.status()).toBe(409);

  await page.getByRole("link", { name: "Tickets" }).first().click();
  await expect(page.getByRole("table", { name: "Incident tickets" })).toContainText("[DEMO]");
  expect(await page.getByRole("table", { name: "Incident tickets" }).locator("tbody tr").count()).toBe(1);
  expect(errors.filter((e) => e.startsWith("pageerror"))).toEqual([]);
});

test("isolation: another guest and anonymous callers cannot see or decide the investigation; CSRF and Origin are enforced", async ({ browser }) => {
  const other = await browser.newContext();
  const page = await other.newPage();
  await startGuest(page);
  const mh = await mutationHeaders(other);
  const read = await other.request.get(`/api/investigations/${paymentId}`);
  const approve = await other.request.post(`/api/investigations/${paymentId}/approve`, { headers: mh, data: { priority: "low" } });
  const list = await (await other.request.get("/api/investigations")).json();
  await page.goto(`/dashboard/investigations/${paymentId}`);
  await expect(page.getByRole("heading", { name: "Investigation not found" })).toBeVisible();

  const anonymous = await browser.newContext();
  const anon = await anonymous.request.get(`/api/investigations/${paymentId}`);
  const anonList = await anonymous.request.get("/api/investigations");
  const anonPage = await anonymous.newPage();
  await anonPage.goto("/dashboard");
  await expect(anonPage).toHaveURL(/\/login/);

  // Without the CSRF token, or from another origin, the owner's own approve is refused.
  const ownerNoCsrf = await ownerContext.request.post(`/api/investigations/${paymentId}/reject`, { headers: { Origin: BASE }, data: { reason: "x".repeat(20) } });
  const ownerForged = await ownerContext.request.post(`/api/investigations/${paymentId}/reject`, {
    headers: { ...(await mutationHeaders(ownerContext)), Origin: "https://evil.example" }, data: { reason: "x".repeat(20) } });
  audit.isolation = {
    otherGuestRead: read.status(), otherGuestApprove: approve.status(), otherGuestListSize: list.length,
    anonymousRead: anon.status(), anonymousList: anonList.status(), ownerWithoutCsrf: ownerNoCsrf.status(), ownerForgedOrigin: ownerForged.status(),
  };
  expect([read.status(), approve.status()]).toEqual([404, 404]);
  expect(list).toEqual([]);
  expect([anon.status(), anonList.status()]).toEqual([401, 401]);
  expect([ownerNoCsrf.status(), ownerForged.status()]).toEqual([403, 403]);
  await other.close();
  await anonymous.close();
});

test("insufficient evidence: the unknown-error scenario is reported honestly and can be rejected", async ({ browser }) => {
  const context = await browser.newContext();
  const page = await context.newPage();
  const errors = watchConsole(page, "guest-unknown");
  await startGuest(page);
  const run = await runScenario(page, context.request, UNKNOWN);
  save("unknown-investigation", run.body);
  const report = run.body.report;
  audit.unknown = {
    status: run.body.status, seconds: run.seconds, usage: report?.usage, evidenceSufficient: report?.evidence_sufficient,
    agents: report?.agents.map((a: any) => `${a.agent}:${a.status}`), hypotheses: report?.hypotheses.map((h: any) => `${h.confidence}: ${h.statement}`),
    missing: report?.missing_information?.length, priority: report?.suggested_priority,
  };
  expect(run.body.status).toBe("completed");
  expect(report.evidence_sufficient).toBe(false); // must not claim certainty
  expect(report.hypotheses.every((h: any) => h.confidence !== "high")).toBe(true);
  expect(report.missing_information.length).toBeGreaterThan(0);
  await expect(page.getByText("Insufficient evidence", { exact: true })).toBeVisible({ timeout: 60_000 });

  await page.getByRole("button", { name: "Reject instead" }).click();
  await page.getByLabel("Reason for rejecting").fill("Synthetic audit: not enough evidence to open a ticket.");
  await page.getByRole("button", { name: "Reject report" }).click();
  await expect(page.getByRole("heading", { name: "Rejected" })).toBeVisible();
  await page.getByRole("link", { name: "History" }).first().click();
  await expect(page.getByText("Rejected").first()).toBeVisible();
  expect(errors.filter((e) => e.startsWith("pageerror"))).toEqual([]);
  await context.close();
});

test("rate limiting by real client IP, even with spoofed X-Forwarded-For and X-OpsPilot-Client-IP", async ({ browser }) => {
  // Bounded: 7 wrong-password logins for a synthetic account (limit 5 per minute per IP).
  const context = await browser.newContext();
  await context.request.get("/api/auth/csrf");
  const statuses: number[] = [];
  for (let i = 0; i < 7; i++) {
    const r = await context.request.post("/api/auth/login", {
      // Both spoofed: X-Forwarded-For (Vercel overwrites it) and the header the backend trusts
      // (the proxy deletes any client copy and sets its own).
      headers: { ...(await mutationHeaders(context)), "X-Forwarded-For": `198.51.100.${i + 1}`, "X-OpsPilot-Client-IP": `203.0.113.${i + 1}` },
      data: { email: "rate-limit-audit@example.com", password: "wrong-password-1" },
    });
    statuses.push(r.status());
  }
  audit.rateLimit = statuses;
  expect(statuses).toContain(429);
  await context.close();
});

test.afterAll(async () => {
  save("audit-summary", audit);
  // For the persistence check after a restart (cold start): the synthetic guest's session and the
  // investigation id. Written only to the private audit folder; never committed.
  if (OUT && ownerContext && paymentId) {
    await ownerContext.storageState({ path: `${OUT}/owner-state.json` });
    save("owner-investigation", { id: paymentId });
  }
  await ownerContext?.close();
});

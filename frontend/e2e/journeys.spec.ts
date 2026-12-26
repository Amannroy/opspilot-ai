import { expect, test } from "@playwright/test";
import { COMPLETED_REPORT, INSUFFICIENT_REPORT, mockApi } from "./mock-api";

test.describe("landing page", () => {
  test("shows the product, a labelled sample report and the calls to action", async ({ page }) => {
    await mockApi(page);
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Investigate incidents with evidence, not guesses.");
    await expect(page.getByText("Sample · simulated ShopKart data").first()).toBeVisible();
    await expect(page.getByText(/Excerpt of a real report .* Not a live result\./).first()).toBeVisible();
    for (const id of ["problem", "how-it-works", "capabilities", "sample", "stack"]) {
      await expect(page.locator(`section#${id}`)).toBeVisible();
    }
    await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Log in" })).toHaveAttribute("href", "/login");
    await expect(page.getByRole("button", { name: /Try the demo/ }).first()).toBeVisible();
  });
});

test.describe("guest demo journey", () => {
  test("try demo → run scenario → honest progress → report → approve → ticket in history", async ({ page }) => {
    const api = await mockApi(page, { runningPolls: 1 });
    await page.goto("/");
    await page.getByRole("button", { name: "Try the demo, no sign-up" }).click();
    await expect(page).toHaveURL(/\/dashboard$/);
    await expect(page.getByText("Guest session").first()).toBeVisible();
    await expect(page.getByText("Guest sessions can run the demo scenarios only.")).toBeVisible();
    await expect(page.getByRole("radio", { name: /Your incident/ })).toHaveCount(0); // guests cannot upload

    await page.getByText("Product pages are slow").click();
    await page.getByRole("button", { name: "Start investigation" }).click();
    await expect(page).toHaveURL(/\/dashboard\/investigations\/.+/);
    expect(api.requests.find((r) => r.method === "POST" && r.path === "/investigations")?.body).toContain("catalog-slow-query");

    // Honest progress: the real backend status, no invented per-agent steps.
    await expect(page.getByText("Investigation running on the server")).toBeVisible();
    await expect(page.getByText("Live per-agent progress is not reported by the backend yet.")).toBeVisible();
    await expect(page.getByText(/free AI plan limited to roughly 8,000 tokens per minute/)).toBeVisible();

    // The next poll returns the completed report.
    await expect(page.getByText(COMPLETED_REPORT.summary)).toBeVisible({ timeout: 10_000 });
    await expect(page.getByRole("region", { name: "Most likely cause" })).toContainText("A long-running job holds pooled connections.");
    await expect(page.getByText("Simulated demo data", { exact: true })).toBeVisible();
    await expect(page.getByRole("region", { name: /Conflicting findings/ })).toBeVisible();
    await expect(page.getByText("Requires human approval")).toBeVisible();
    await expect(page.getByRole("region", { name: /Ignored instructions in the data/ })).toBeVisible();
    await page.getByRole("link", { name: "Evidence T1" }).first().click();
    await expect(page).toHaveURL(/#evidence-T1$/);

    // Approve with the AI's suggestion pre-selected, after an explicit confirmation.
    await expect(page.getByRole("radio", { name: /critical/ })).toBeChecked();
    await expect(page.getByText(/does not run, schedule or automate/).first()).toBeVisible();
    await page.getByRole("button", { name: "Approve and create ticket" }).click();
    await page.getByRole("button", { name: "Confirm approval" }).click();
    await expect(page.getByText("Incident ticket created")).toBeVisible();
    await expect(page.getByText("This decision is final.", { exact: false })).toBeVisible();
    await expect(page.getByRole("button", { name: /Approve/ })).toHaveCount(0);
    expect(JSON.parse(api.requests.find((r) => r.path.endsWith("/approve"))!.body!)).toEqual({ priority: "critical" });

    await page.getByRole("link", { name: "History" }).first().click();
    await expect(page.getByRole("link", { name: new RegExp(COMPLETED_REPORT.summary.slice(0, 30)) })).toBeVisible();
    await expect(page.getByText("Ticket", { exact: true })).toBeVisible();
    await page.getByRole("link", { name: "Tickets" }).first().click();
    await expect(page.getByRole("table", { name: "Incident tickets" })).toContainText("[DEMO]");
  });

  test("polling stops when the report is ready and when leaving the page", async ({ page }) => {
    const api = await mockApi(page, { session: "guest", runningPolls: 1 });
    const inv = api.newInvestigation();
    await page.goto(`/dashboard/investigations/${inv.id}`);
    await expect(page.getByText(COMPLETED_REPORT.summary)).toBeVisible({ timeout: 10_000 });
    const afterDone = api.count("GET", /^\/investigations\/[^/]+$/);
    await page.waitForTimeout(4000);
    expect(api.count("GET", /^\/investigations\/[^/]+$/)).toBe(afterDone);

    const second = api.newInvestigation();
    api.polls.set(second.id as string, -1000); // keep it running
    await page.goto(`/dashboard/investigations/${second.id}`);
    await expect(page.getByText("Investigation running on the server")).toBeVisible();
    await page.getByRole("link", { name: "New investigation" }).first().click();
    await expect(page).toHaveURL(/\/dashboard$/);
    const afterLeave = api.count("GET", new RegExp(`/investigations/${second.id}$`));
    await page.waitForTimeout(4000);
    expect(api.count("GET", new RegExp(`/investigations/${second.id}$`))).toBe(afterLeave);
  });
});

test.describe("decisions and report variants", () => {
  test("reject requires a reason and is final", async ({ page }) => {
    const api = await mockApi(page, { session: "guest" });
    const inv = api.newInvestigation({ status: "completed", report: COMPLETED_REPORT });
    await page.goto(`/dashboard/investigations/${inv.id}`);
    await page.getByRole("button", { name: "Reject instead" }).click();
    const submit = page.getByRole("button", { name: "Reject report" });
    await expect(submit).toBeDisabled();
    await page.getByLabel("Reason for rejecting").fill("no");
    await expect(submit).toBeDisabled();
    await page.getByLabel("Reason for rejecting").fill("Known issue already tracked in INC-42");
    await submit.click();
    await expect(page.getByRole("heading", { name: "Rejected" })).toBeVisible();
    await expect(page.getByText("Known issue already tracked in INC-42")).toBeVisible();
    await expect(page.getByText(COMPLETED_REPORT.summary)).toBeVisible(); // report kept
  });

  test("insufficient evidence and fallback report: honest labels, priority must be chosen", async ({ page }) => {
    const api = await mockApi(page, { session: "guest" });
    const inv = api.newInvestigation({ status: "completed", report: INSUFFICIENT_REPORT, scenario_id: "unknown-500-error" });
    await page.goto(`/dashboard/investigations/${inv.id}`);
    await expect(page.getByText("Insufficient evidence", { exact: true })).toBeVisible();
    await expect(page.getByText("Fallback report", { exact: true })).toBeVisible();
    await expect(page.getByText("Weakly supported")).toBeVisible();
    await expect(page.getByText(/judged insufficient to confirm this/)).toBeVisible();
    await expect(page.getByText("No suggested priority")).toBeVisible();
    await expect(page.getByText("Diagnostics run only for demo scenarios.")).toBeVisible();
    const approve = page.getByRole("button", { name: "Approve and create ticket" });
    await expect(approve).toBeDisabled();
    await page.getByText("medium", { exact: true }).click();
    await approve.click();
    await page.getByRole("button", { name: "Confirm approval" }).click();
    await expect(page.getByText("Incident ticket created")).toBeVisible();
    expect(JSON.parse(api.requests.find((r) => r.path.endsWith("/approve"))!.body!)).toEqual({ priority: "medium" });
  });

  test("own incident citing fictional runbooks is labelled as the user's data, not simulated", async ({ page }) => {
    const api = await mockApi(page, { session: "user" });
    const report = {
      ...COMPLETED_REPORT,
      data_notice: "Your logs were analysed as provided; OpsPilot did not verify them. Runbook guidance comes from fictional ShopKart demo documentation.",
      evidence: [
        { id: "L2", kind: "log_line", data_source: "user_provided", source: "uploaded logs", excerpt: "ERROR checkout timeout" },
        { id: "RB-001#3", kind: "runbook_excerpt", data_source: "simulated", source: "RB-001", excerpt: "Check in_use and waiting." },
      ],
    };
    const inv = api.newInvestigation({ status: "completed", report, scenario_id: null, description: "My incident" });
    await page.goto(`/dashboard/investigations/${inv.id}`);
    await expect(page.getByText("Based on data you provided")).toBeVisible();
    await expect(page.getByText("Simulated demo data", { exact: true })).toHaveCount(0);
    await expect(page.locator("#evidence-L2").getByText("Your data")).toBeVisible();
    await expect(page.locator("#evidence-RB-001-3").getByText("Simulated")).toBeVisible();
  });

  test("failed investigation shows the reason and can only be rejected", async ({ page }) => {
    const api = await mockApi(page, { session: "guest", runningPolls: 0, finalStatus: "failed" });
    const inv = api.newInvestigation();
    await page.goto(`/dashboard/investigations/${inv.id}`);
    await expect(page.getByText("The investigation could not be completed")).toBeVisible();
    await expect(page.getByText("The AI provider was unavailable. Please try again later.")).toBeVisible();
    await expect(page.getByRole("button", { name: /Approve/ })).toHaveCount(0);
    await expect(page.getByLabel("Reason for rejecting")).toBeVisible();
  });

  test("an unknown or foreign investigation shows not found", async ({ page }) => {
    await mockApi(page, { session: "guest" });
    await page.goto("/dashboard/investigations/00000000-0000-4000-8000-999999999999");
    await expect(page.getByRole("heading", { name: "Investigation not found" })).toBeVisible();
  });
});

test.describe("errors, limits and sessions", () => {
  test("busy server on submit: retry hint countdown, no duplicate submissions", async ({ page }) => {
    const api = await mockApi(page, { session: "guest" });
    api.failNext("POST", /^\/investigations$/, 503, "Another investigation is running. Please try again shortly.", 5);
    await page.goto("/dashboard");
    const start = page.getByRole("button", { name: "Start investigation" });
    await start.dblclick();
    await expect(page.getByText("Please wait a moment")).toBeVisible();
    await expect(page.getByText(/OpsPilot runs on a free AI plan/)).toBeVisible();
    await expect(page.getByRole("button", { name: /Try again in \d+s/ })).toBeDisabled();
    expect(api.count("POST", /^\/investigations$/)).toBe(1);
    await expect(page.getByRole("button", { name: "Start investigation" })).toBeEnabled({ timeout: 8000 });
    await page.getByRole("button", { name: "Start investigation" }).click();
    await expect(page).toHaveURL(/\/dashboard\/investigations\/.+/);
    expect(api.count("POST", /^\/investigations$/)).toBe(2);
  });

  test("rate-limited poll: shows the server's retry hint, then recovers", async ({ page }) => {
    const api = await mockApi(page, { session: "guest", runningPolls: 2 });
    const inv = api.newInvestigation();
    await page.goto(`/dashboard/investigations/${inv.id}`);
    await expect(page.getByText("Investigation running on the server")).toBeVisible();
    api.failNext("GET", /^\/investigations\/[^/]+$/, 429, "Too many requests.", 2);
    await expect(page.getByText("Having trouble checking the status")).toBeVisible({ timeout: 8000 });
    await expect(page.getByText(/Retrying in \d+s/)).toBeVisible();
    await expect(page.getByText(COMPLETED_REPORT.summary)).toBeVisible({ timeout: 15_000 });
  });

  test("session expiring during polling redirects to login with a message", async ({ page }) => {
    const api = await mockApi(page, { session: "guest", runningPolls: 100 });
    const inv = api.newInvestigation();
    await page.goto(`/dashboard/investigations/${inv.id}`);
    await expect(page.getByText("Investigation running on the server")).toBeVisible();
    api.session = "none";
    await expect(page).toHaveURL(/\/login\?expired=1/, { timeout: 10_000 });
    await expect(page.getByText("Your session ended")).toBeVisible();
  });

  test("the dashboard requires a session", async ({ page }) => {
    await mockApi(page);
    await page.goto("/dashboard/tickets");
    await expect(page).toHaveURL(/\/login\?next=%2Fdashboard%2Ftickets/);
  });

  test("server unreachable on the history page shows a retryable error", async ({ page }) => {
    const api = await mockApi(page, { session: "guest" });
    api.failNext("GET", /^\/investigations$/, 502, "Bad gateway");
    await page.goto("/dashboard/investigations");
    await expect(page.getByText("The OpsPilot API is starting up or unreachable.", { exact: false })).toBeVisible();
    await page.getByRole("button", { name: "Retry" }).click();
    await expect(page.getByText("No investigations yet")).toBeVisible();
  });
});

test.describe("free-tier cold start", () => {
  test("try demo waits while the backend wakes up, then opens the dashboard", async ({ page }) => {
    const api = await mockApi(page, { session: "none" });
    api.failNext("POST", /^\/auth\/guest$/, 504, "Gateway timeout");
    await page.goto("/");
    await page.getByRole("button", { name: "Try the demo, no sign-up" }).click();
    await expect(page.getByRole("button", { name: "Waking the server…" })).toBeVisible();
    await expect(page).toHaveURL(/\/dashboard$/, { timeout: 15_000 });
    expect(api.count("POST", /^\/auth\/guest$/)).toBe(2);
    expect(api.count("GET", /^\/health$/)).toBeGreaterThanOrEqual(1); // landing nudged the backend awake
  });

  test("dashboard shows an honest starting message and continues automatically", async ({ page }) => {
    const api = await mockApi(page, { session: "guest" });
    api.failNext("GET", /^\/auth\/me$/, 502, "Bad gateway");
    await page.goto("/dashboard");
    await expect(page.getByText("Starting the OpsPilot server…")).toBeVisible();
    await expect(page.getByRole("heading", { name: "New investigation" })).toBeVisible({ timeout: 15_000 });
  });
});

test.describe("registered user", () => {
  test("register (validation, duplicate), upload logs, sign out, log in", async ({ page }) => {
    test.setTimeout(60_000);
    const api = await mockApi(page);
    await page.goto("/register");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("Enter a valid email address.")).toBeVisible();
    await page.getByLabel("Email").fill("taken@example.com");
    await page.getByLabel("Password", { exact: true }).fill("short");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("Use at least 8 characters.")).toBeVisible();
    await page.getByLabel("Password", { exact: true }).fill("long-enough-password");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("An account with this email already exists.")).toBeVisible();
    await page.getByLabel("Email").fill("new@example.com");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL(/\/dashboard$/);
    await expect(page.getByText("new@example.com").first()).toBeVisible();

    // Own incident with a TXT upload
    await page.getByText("Your incident").click();
    await expect(page.getByText("Do not upload confidential data")).toBeVisible();
    await page.getByLabel("Log file (optional)").setInputFiles({ name: "app.log", mimeType: "text/plain", buffer: Buffer.from("x") });
    await expect(page.getByText("Only .txt files are accepted.")).toBeVisible();
    await page.getByLabel("Log file (optional)").setInputFiles({ name: "big.txt", mimeType: "text/plain", buffer: Buffer.alloc(300 * 1024, 97) });
    await expect(page.getByText(/the limit is 256 KB/)).toBeVisible();
    await page.getByLabel("Log file (optional)").setInputFiles({ name: "bin.txt", mimeType: "text/plain", buffer: Buffer.from([0x41, 0x00, 0x42]) });
    await expect(page.getByText(/looks binary/)).toBeVisible();
    await page.getByLabel("Log file (optional)").setInputFiles({ name: "app.txt", mimeType: "text/plain", buffer: Buffer.from("ERROR checkout failed\nWARN retry\n") });
    await expect(page.getByText("app.txt")).toBeVisible();
    await page.getByRole("button", { name: "Start investigation" }).click();
    await expect(page.getByText(/Describe the incident in 10/)).toBeVisible();
    await page.getByLabel("Incident description").fill("Checkout requests fail with 504 since 14:00 UTC.");
    await page.getByRole("button", { name: "Start investigation" }).click();
    await expect(page).toHaveURL(/\/dashboard\/investigations\/.+/);
    const post = api.requests.find((r) => r.method === "POST" && r.path === "/investigations")!;
    expect(post.body).toContain('filename="app.txt"');
    expect(post.body).toContain("Checkout requests fail with 504");

    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL("/");
    await page.goto("/login");
    await page.getByLabel("Email").fill("new@example.com");
    await page.getByLabel("Password", { exact: true }).fill("wrong");
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page.getByText("Invalid email or password.")).toBeVisible();
    api.failNext("POST", /^\/auth\/login$/, 429, "Too many attempts.", 60);
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page.getByText("Too many attempts. Please wait 60 seconds and try again.")).toBeVisible();
    await page.getByLabel("Password", { exact: true }).fill("correct-password");
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/\/dashboard$/);
  });

  test("login never redirects outside the dashboard", async ({ page }) => {
    await mockApi(page);
    await page.goto("/login?next=https://evil.example/");
    await page.getByLabel("Email").fill("a@example.com");
    await page.getByLabel("Password", { exact: true }).fill("correct-password");
    await page.getByRole("button", { name: "Log in" }).click();
    await expect(page).toHaveURL(/^http:\/\/localhost:\d+\/dashboard$/);
  });
});

test.describe("live check, 404, accessibility and responsive layout", () => {
  test("live service check is labelled live and separate from AI", async ({ page }) => {
    await mockApi(page, { session: "guest" });
    await page.goto("/dashboard/live-check");
    await expect(page.getByText("Separate from the AI investigation")).toBeVisible();
    await page.getByRole("button", { name: "Run live check" }).click();
    await expect(page.getByText("Live data", { exact: true })).toBeVisible();
    await expect(page.getByRole("table", { name: "Live check results" })).toContainText("500");
  });

  test("unknown routes show the 404 page", async ({ page }) => {
    await page.goto("/does-not-exist");
    await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
  });

  test("keyboard: skip link, scenario selection with arrows, submit with Enter", async ({ page }) => {
    const api = await mockApi(page, { session: "guest" });
    await page.goto("/dashboard");
    await expect(page.getByText("Checkout payments are timing out")).toBeVisible();
    await page.keyboard.press("Tab");
    await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("main")).toBeFocused(); // the visible main, even with hidden cached routes
    await page.getByRole("radio", { name: /Checkout payments/ }).focus();
    await page.keyboard.press("ArrowDown");
    await expect(page.getByRole("radio", { name: /Users get 401/ })).toBeChecked();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/dashboard\/investigations\/.+/);
    expect(api.requests.find((r) => r.method === "POST")?.body).toContain("auth-jwt-key-mismatch");
  });

  test("mobile: navigation drawer opens, closes with Escape, no horizontal overflow", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await mockApi(page, { session: "guest" });
    await page.goto("/");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    await page.goto("/dashboard");
    await page.getByRole("button", { name: "Open navigation" }).click();
    const drawer = page.getByRole("dialog", { name: "Navigation" });
    await expect(drawer).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(drawer).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  });
});

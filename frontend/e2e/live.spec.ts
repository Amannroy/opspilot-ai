import { expect as baseExpect, test } from "@playwright/test";

/*
 * Full-stack checks against the REAL FastAPI backend and PostgreSQL through the Next.js proxy.
 * Opt-in: E2E_LIVE=1 with the backend running on BACKEND_URL (default http://127.0.0.1:8000).
 * No AI investigation is started here, so no LLM quota is used.
 */

// The real backend may run on a throttled free-tier CPU (Argon2 hashing alone takes ~9 s at
// 0.1 CPU), so waits are longer than in the mocked suite. What is checked does not change.
test.describe.configure({ timeout: 180_000 });
const expect = baseExpect.configure({ timeout: 60_000 });

const unique = () => `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 7)}@example.com`;

test("real guest session: try demo, scenarios load, empty history, live MCP check, sign out", async ({ page, context }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Try the demo, no sign-up" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByText("Guest session").first()).toBeVisible();

  const cookies = await context.cookies();
  const guest = cookies.find((c) => c.name === "opspilot_guest");
  expect(guest?.httpOnly).toBe(true); // the session cookie is invisible to page JavaScript
  expect(await page.evaluate(() => document.cookie)).not.toContain("opspilot_guest");

  await expect(page.getByRole("radio")).toHaveCount(4); // the four ShopKart scenarios from the backend
  await page.getByRole("link", { name: "History" }).first().click();
  await expect(page.getByText("No investigations yet")).toBeVisible();

  await page.getByRole("link", { name: "Live service check" }).first().click();
  await page.getByRole("button", { name: "Run live check" }).click();
  await expect(page.getByText("Live data", { exact: true })).toBeVisible({ timeout: 90_000 }); // ~25 s at 0.1 CPU (MCP subprocess start)
  await expect(page.getByRole("table", { name: "Live check results" })).toContainText("500"); // fails on purpose

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login/);
});

test("real account: register, duplicate email, sign out, wrong password, log in, unknown investigation", async ({ page }) => {
  const email = unique();
  await page.goto("/register");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("Correct-Horse-9-battery");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByText(email).first()).toBeVisible();
  await expect(page.getByRole("radio", { name: /Your incident/ })).toHaveCount(1);

  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/$/);

  await page.goto("/register");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("Another-password-1");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByText("An account with this email already exists.")).toBeVisible();

  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("wrong-password");
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByText("Invalid email or password.")).toBeVisible();
  await page.getByLabel("Password", { exact: true }).fill("Correct-Horse-9-battery");
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);

  await page.goto("/dashboard/investigations/00000000-0000-4000-8000-000000000000");
  await expect(page.getByRole("heading", { name: "Investigation not found" })).toBeVisible();
});

test("the proxy keeps CSRF and Origin protection", async ({ request }) => {
  const forged = await request.post("/api/auth/guest", { headers: { Origin: "https://evil.example" } });
  expect(forged.status()).toBe(403);
  const noToken = await request.post("/api/auth/guest");
  expect(noToken.status()).toBe(403);
});

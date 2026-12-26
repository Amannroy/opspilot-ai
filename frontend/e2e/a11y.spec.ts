import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { COMPLETED_REPORT, INSUFFICIENT_REPORT, mockApi } from "./mock-api";

/*
 * Automated accessibility audit (axe-core, WCAG 2.1 A and AA rules, including colour contrast)
 * of every page and the main states. Reduced motion is emulated so entrance animations (opacity)
 * cannot distort the contrast measurement. Automated rules catch roughly a third of issues;
 * keyboard behaviour is covered in journeys.spec.ts, and a screen-reader pass is still manual.
 */
async function audit(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const summary = results.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.length}× ${v.nodes[0]?.target.join(" ")}`);
  expect(summary, summary.join("\n")).toEqual([]);
}

test.beforeEach(async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
});

test("public pages: landing, login, register, 404", async ({ page }) => {
  await mockApi(page);
  for (const path of ["/", "/login", "/register", "/login?expired=1", "/does-not-exist"]) {
    await page.goto(path);
    await expect(page.getByRole("main")).toBeVisible();
    await audit(page);
  }
});

test("dashboard pages as a user", async ({ page }) => {
  const api = await mockApi(page, { session: "user" });
  api.newInvestigation({ status: "completed", report: COMPLETED_REPORT });
  await page.goto("/dashboard");
  await expect(page.getByRole("heading", { name: "New investigation" })).toBeVisible();
  await audit(page);
  await page.getByText("Your incident").click(); // custom-incident form with the upload field
  await audit(page);
  for (const [path, text] of [
    ["/dashboard/investigations", "Investigation history"],
    ["/dashboard/tickets", "Incident tickets"],
    ["/dashboard/live-check", "Live service check"],
  ]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: text, level: 1 })).toBeVisible();
    await audit(page);
  }
});

test("guest dashboard (guest-only notice with an inline link to register)", async ({ page }) => {
  // The test above runs as a user; the guest dashboard renders different text and links.
  // Found by the production audit: the inline link was distinguished by colour only.
  await mockApi(page, { session: "guest" });
  await page.goto("/dashboard");
  await expect(page.getByText("Guest sessions can run the demo scenarios only.")).toBeVisible();
  await audit(page);
});

test("investigation states: running, completed with decision panel, fallback, approved", async ({ page }) => {
  const api = await mockApi(page, { session: "guest", runningPolls: 1000 });
  const running = api.newInvestigation({ status: "running" });
  const completed = api.newInvestigation({ status: "completed", report: COMPLETED_REPORT });
  const fallback = api.newInvestigation({ status: "completed", report: INSUFFICIENT_REPORT });
  await page.goto(`/dashboard/investigations/${running.id}`);
  await expect(page.getByText("Investigation running on the server")).toBeVisible();
  await audit(page);
  await page.goto(`/dashboard/investigations/${fallback.id}`);
  await expect(page.getByRole("heading", { name: "Your decision" })).toBeVisible();
  await audit(page);
  await page.goto(`/dashboard/investigations/${completed.id}`);
  await expect(page.getByRole("heading", { name: "Your decision" })).toBeVisible();
  await audit(page);
  await page.getByRole("button", { name: "Approve and create ticket" }).click();
  await page.getByRole("button", { name: "Confirm approval" }).click();
  await expect(page.getByText("Incident ticket created")).toBeVisible();
  await audit(page);
});

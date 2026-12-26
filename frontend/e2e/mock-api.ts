import { test, type Page, type Request, type Route } from "@playwright/test";

/*
 * Deterministic stand-in for the FastAPI backend, used only by the mocked Playwright suite.
 * Responses follow the real backend schemas (src/lib/types.ts). The AI reports below are SCRIPTED
 * test fixtures for the fictional ShopKart scenarios; they test the UI, not the AI.
 */

type Json = Record<string, unknown>;

export const SCENARIOS = [
  { id: "payment-db-pool-exhaustion", title: "Checkout payments are timing out", service: "payment-service", description: "Payments fail with timeouts after a release.", data_source: "simulated" },
  { id: "auth-jwt-key-mismatch", title: "Users get 401 after login", service: "auth-service", description: "Logins succeed but API calls fail.", data_source: "simulated" },
  { id: "catalog-slow-query", title: "Product pages are slow", service: "catalog-service", description: "Latency rose after a migration.", data_source: "simulated" },
  { id: "unknown-500-error", title: "Intermittent 500 errors on orders", service: "order-service", description: "Sporadic errors with little logging.", data_source: "simulated" },
];

const agents = (diagnostic: "completed" | "skipped" = "completed") => [
  { agent: "log_analysis", status: "completed", reason: null, model: "mock", total_tokens: 3000, latency_seconds: 1.8, details: {} },
  { agent: "knowledge", status: "completed", reason: null, model: "mock", total_tokens: 2600, latency_seconds: 1.4, details: {} },
  diagnostic === "completed"
    ? { agent: "diagnostic", status: "completed", reason: null, model: "mock", total_tokens: 3000, latency_seconds: 7.3, details: { tool_calls: [{ id: "T1", tool: "check_database_status", arguments: { service: "payment-service" }, ok: true }], rejected_calls: [] } }
    : { agent: "diagnostic", status: "skipped", reason: "Diagnostics run only for demo scenarios.", model: null, total_tokens: 0, latency_seconds: 0, details: {} },
  { agent: "resolution", status: "completed", reason: null, model: "mock", total_tokens: 5200, latency_seconds: 30.1, details: {} },
];

export const COMPLETED_REPORT = {
  report_version: 1,
  generated_by: "resolution_agent",
  summary: "MOCK: Payments time out because the database connection pool is exhausted.",
  data_notice: "This investigation used fictional ShopKart demo data (simulated). It is not real production evidence.",
  evidence_sufficient: true,
  suggested_priority: "critical",
  confirmed_facts: [{ statement: "The pool reached 20/20 connections with requests waiting.", evidence_ids: ["L9", "T1"] }],
  hypotheses: [
    { statement: "A long-running job holds pooled connections.", confidence: "high", evidence_ids: ["L4", "L9"] },
    { statement: "A traffic spike contributed.", confidence: "low", evidence_ids: [] },
  ],
  recommendations: [
    { action: "Check pool metrics per instance", rationale: "Confirms exhaustion.", requires_approval: false, evidence_ids: ["RB-001#3"] },
    { action: "Roll back payment-service", rationale: "Removes the faulty job.", requires_approval: true, evidence_ids: ["L1"] },
  ],
  conflicts: [{ description: "The diagnostic tools judged the evidence sufficient, but the log analysis did not.", evidence_ids: [] }],
  missing_information: ["Pool metrics before the release"],
  evidence: [
    { id: "L1", kind: "log_line", data_source: "simulated", source: "demo scenario logs", excerpt: "INFO payment-service deploy v2.14.0" },
    { id: "L4", kind: "log_line", data_source: "simulated", source: "demo scenario logs", excerpt: "WARN connection held for 412s" },
    { id: "L9", kind: "log_line", data_source: "simulated", source: "demo scenario logs", excerpt: "ERROR QueuePool limit of size 20 reached" },
    { id: "T1", kind: "tool_result", data_source: "simulated", source: "check_database_status(payment-service)", excerpt: "{\"app_pool_in_use\": 20}" },
    { id: "RB-001#3", kind: "runbook_excerpt", data_source: "simulated", source: "RB-001 Connection pool exhaustion", excerpt: "Check in_use and waiting." },
  ],
  suspicious_inputs: ["Log line L5: Heuristic check: instruction override"],
  warnings: ["Resolution: Removed citation 'L999' (not in the evidence catalog)."],
  agents: agents(),
  route: ["log_analysis: logs available", "knowledge: runbooks available", "diagnostic: demo scenario", "resolution"],
  usage: { input_tokens: 10700, output_tokens: 3200, total_tokens: 13900, llm_calls: 6, latency_seconds: 45.8 },
};

export const INSUFFICIENT_REPORT = {
  ...COMPLETED_REPORT,
  generated_by: "fallback",
  summary: "MOCK: Not enough evidence to identify the cause of the intermittent 500 errors.",
  evidence_sufficient: false,
  suggested_priority: null,
  confirmed_facts: [],
  hypotheses: [{ statement: "order-service may be failing intermittently.", confidence: "low", evidence_ids: ["L1"] }],
  recommendations: [{ action: "Collect order-service logs", rationale: "The log stream was delayed.", requires_approval: false, evidence_ids: [] }],
  conflicts: [],
  suspicious_inputs: [],
  evidence: [{ id: "L1", kind: "log_line", data_source: "simulated", source: "demo scenario logs", excerpt: "ERROR upstream order-service responded 500" }],
  agents: agents("skipped"),
};

export interface MockOptions {
  session?: "none" | "guest" | "user";
  /** How many GETs report "running" before the investigation finishes. */
  runningPolls?: number;
  finalReport?: Json | null;
  finalStatus?: "completed" | "failed";
  investigations?: Json[];
}

export class MockApi {
  session: "none" | "guest" | "user";
  email = "dev@example.com";
  investigations = new Map<string, Json>();
  polls = new Map<string, number>();
  requests: { method: string; path: string; body?: string | null; headers: Record<string, string> }[] = [];
  /** Queue of one-off overrides: if the next matching request should fail. */
  failures: { method: string; path: RegExp; status: number; body: Json; headers?: Record<string, string> }[] = [];
  private counter = 0;

  constructor(private page: Page, private options: MockOptions = {}) {
    this.session = options.session ?? "none";
    for (const inv of options.investigations ?? []) this.investigations.set(inv.id as string, inv);
  }

  async install() {
    const baseURL = test.info().project.use.baseURL ?? "http://localhost:3100";
    await this.page.context().addCookies([{ name: "opspilot_csrf", value: "mock-csrf-token", url: baseURL }]);
    await this.page.route("**/api/**", (route, request) => this.handle(route, request));
    return this;
  }

  failNext(method: string, path: RegExp, status: number, detail: string, retryAfter?: number) {
    this.failures.push({ method, path, status, body: { detail }, headers: retryAfter ? { "Retry-After": String(retryAfter) } : undefined });
  }

  count(method: string, path: RegExp) {
    return this.requests.filter((r) => r.method === method && path.test(r.path)).length;
  }

  newInvestigation(overrides: Json = {}): Json {
    const id = `00000000-0000-4000-8000-${String(++this.counter).padStart(12, "0")}`;
    const inv = {
      id, description: "Checkout payments are timing out", scenario_id: "payment-db-pool-exhaustion", status: "running",
      approval_status: "pending", report: null, error_message: null, created_at: new Date().toISOString(),
      decided_at: null, rejection_reason: null, ticket: null, ...overrides,
    };
    this.investigations.set(id, inv);
    return inv;
  }

  private json(route: Route, status: number, body: unknown, headers: Record<string, string> = {}) {
    return route.fulfill({ status, contentType: "application/json", headers, body: JSON.stringify(body) });
  }

  private async handle(route: Route, request: Request) {
    const url = new URL(request.url());
    const path = url.pathname.replace(/^\/api/, "");
    const method = request.method();
    this.requests.push({ method, path, body: request.postData(), headers: request.headers() });

    const failure = this.failures.findIndex((f) => f.method === method && f.path.test(path));
    if (failure >= 0) {
      const [f] = this.failures.splice(failure, 1);
      return this.json(route, f.status, f.body, f.headers);
    }
    if (method !== "GET" && request.headers()["x-csrf-token"] !== "mock-csrf-token") {
      return this.json(route, 403, { detail: "CSRF token missing or invalid. Call GET /auth/csrf first." });
    }

    if (path === "/auth/csrf") return this.json(route, 200, { csrf_token: "mock-csrf-token" });
    if (path === "/auth/me") {
      if (this.session === "none") return this.json(route, 401, { detail: "Not authenticated." });
      return this.json(route, 200, this.session === "guest"
        ? { kind: "guest", user: null, guest: { expires_in_seconds: 7200, allowed: "Predefined demo scenarios only" } }
        : { kind: "user", user: { id: "u1", email: this.email, created_at: new Date().toISOString() }, guest: null });
    }
    if (path === "/auth/guest") {
      this.session = "guest";
      return this.json(route, 200, { kind: "guest", user: null, guest: { expires_in_seconds: 7200, allowed: "Predefined demo scenarios only" } });
    }
    if (path === "/auth/register" || path === "/auth/login") {
      const body = JSON.parse(request.postData() ?? "{}");
      if (path === "/auth/register" && body.email === "taken@example.com") return this.json(route, 409, { detail: "An account with this email already exists." });
      if (path === "/auth/login" && body.password !== "correct-password") return this.json(route, 401, { detail: "Invalid email or password." });
      this.session = "user";
      this.email = body.email;
      return this.json(route, path === "/auth/register" ? 201 : 200, { id: "u1", email: body.email, created_at: new Date().toISOString() });
    }
    if (path === "/auth/logout") {
      this.session = "none";
      return route.fulfill({ status: 204 });
    }
    if (path === "/demo/scenarios") return this.json(route, 200, SCENARIOS);

    if (this.session === "none") return this.json(route, 401, { detail: "Not authenticated." });

    if (path === "/investigations" && method === "POST") {
      const scenario = /name="scenario_id"\r\n\r\n([\w-]+)/.exec(request.postData() ?? "")?.[1];
      const inv = this.newInvestigation({ scenario_id: scenario ?? null, description: scenario ? SCENARIOS.find((s) => s.id === scenario)?.title : "My incident" });
      return this.json(route, 202, inv);
    }
    if (path === "/investigations" && method === "GET") {
      return this.json(route, 200, [...this.investigations.values()].reverse());
    }
    const match = /^\/investigations\/([^/]+)(\/approve|\/reject)?$/.exec(path);
    if (match) {
      const inv = this.investigations.get(match[1]);
      if (!inv) return this.json(route, 404, { detail: "Investigation not found." });
      if (!match[2]) {
        if (inv.status === "running") {
          const seen = (this.polls.get(inv.id as string) ?? 0) + 1;
          this.polls.set(inv.id as string, seen);
          if (seen > (this.options.runningPolls ?? 1)) {
            inv.status = this.options.finalStatus ?? "completed";
            inv.report = inv.status === "completed" ? (this.options.finalReport ?? COMPLETED_REPORT) : null;
            inv.error_message = inv.status === "failed" ? "The AI provider was unavailable. Please try again later." : null;
          }
        }
        return this.json(route, 200, inv);
      }
      const body = JSON.parse(request.postData() ?? "{}");
      if (match[2] === "/approve") {
        if (inv.approval_status === "rejected") return this.json(route, 409, { detail: "This investigation was rejected; it cannot be approved." });
        if (inv.approval_status !== "approved") {
          const report = inv.report as Json;
          const priority = body.priority ?? report.suggested_priority;
          inv.approval_status = "approved";
          inv.decided_at = new Date().toISOString();
          inv.ticket = { id: "tkt-1", title: `[DEMO] ${report.summary}`, priority, ai_suggested_priority: report.suggested_priority, status: "open", is_demo: true, created_at: new Date().toISOString() };
        }
        return this.json(route, 200, inv);
      }
      inv.approval_status = "rejected";
      inv.decided_at = new Date().toISOString();
      inv.rejection_reason = body.reason;
      return this.json(route, 200, inv);
    }
    if (path === "/demo/live-check") {
      return this.json(route, 200, {
        data_source: "live", note: "LIVE check of OpsPilot's own controlled demo service (fails on purpose).", service: "controlled-test-api",
        status: "degraded", elapsed_ms: 1840,
        checks: { health: { path: "/controlled-service/health", http_status: 200, latency_ms: 12 }, orders: { path: "/controlled-service/orders", http_status: 500, latency_ms: 9 } },
      });
    }
    return this.json(route, 404, { detail: "Not Found" });
  }
}

export async function mockApi(page: Page, options: MockOptions = {}) {
  return new MockApi(page, options).install();
}

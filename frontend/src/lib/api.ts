// Browser-side API client. Every request goes to the same-origin /api proxy (see next.config.ts).
// It never sees a backend URL or secret: the session lives in an HttpOnly cookie the browser
// attaches automatically, and state-changing requests carry the CSRF double-submit header.

const CSRF_COOKIE = "opspilot_csrf";
export const SESSION_EXPIRED_EVENT = "opspilot:session-expired";

export const UNREACHABLE_MESSAGE =
  "The OpsPilot API is starting up or unreachable. The free backend sleeps after 15 minutes without visitors and needs 1–3 minutes to wake.";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public retryAfter: number | null = null,
    /** The proxy could not get an answer from the backend (asleep, starting or down). */
    public unreachable = false,
  ) {
    super(message);
    this.name = "ApiError";
  }

  get isRateLimited() {
    return this.status === 429 || this.status === 503;
  }
}

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.split("; ").find((part) => part.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

async function ensureCsrfToken(forceNew = false): Promise<string> {
  const existing = readCookie(CSRF_COOKIE);
  if (existing && !forceNew) return existing;
  const response = await fetch("/api/auth/csrf", { credentials: "same-origin", cache: "no-store" });
  if (!response.ok) throw new ApiError(response.status, "Could not start a secure session. Please retry.");
  const body = (await response.json()) as { csrf_token: string };
  return body.csrf_token;
}

function messageFrom(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors: [{loc, msg}, ...]
    return detail
      .map((d: { msg?: string; loc?: unknown[] }) => {
        const field = Array.isArray(d.loc) ? d.loc.filter((p) => p !== "body").join(".") : "";
        return field ? `${field}: ${d.msg}` : d.msg;
      })
      .filter(Boolean)
      .join("; ");
  }
  if (status >= 500) return "The server had a problem. Please try again in a moment.";
  return `Request failed (${status}).`;
}

function retryAfterSeconds(response: Response): number | null {
  const value = response.headers.get("retry-after");
  if (!value) return null;
  const seconds = Number(value);
  if (Number.isFinite(seconds)) return Math.max(1, Math.round(seconds));
  const date = Date.parse(value);
  return Number.isNaN(date) ? null : Math.max(1, Math.round((date - Date.now()) / 1000));
}

interface RequestOptions {
  method?: "GET" | "POST";
  json?: unknown;
  form?: FormData;
  signal?: AbortSignal;
  /** Do not broadcast "session expired" on 401 (used by the initial session probe). */
  quiet401?: boolean;
}

export async function api<T>(path: string, options: RequestOptions = {}, retried = false): Promise<T> {
  const method = options.method ?? (options.json !== undefined || options.form ? "POST" : "GET");
  const headers: Record<string, string> = { Accept: "application/json" };
  let body: BodyInit | undefined;
  if (options.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.json);
  } else if (options.form) {
    body = options.form; // the browser sets the multipart boundary and Content-Length
  }
  if (method !== "GET") headers["X-CSRF-Token"] = await ensureCsrfToken();

  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body,
      credentials: "same-origin",
      cache: "no-store",
      signal: options.signal,
    });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new ApiError(0, "Cannot reach the OpsPilot server. Check your connection and try again.");
  }

  if (response.status === 204) return undefined as T;
  const text = await response.text();
  let parsed: unknown = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = null; // e.g. an HTML error page from the proxy when the backend is down
  }

  if (!response.ok) {
    const message = messageFrom(response.status, parsed);
    // A stale CSRF cookie (e.g. after logout) gets one transparent refresh and retry.
    if (response.status === 403 && message.startsWith("CSRF token") && !retried) {
      await ensureCsrfToken(true);
      return api<T>(path, options, true);
    }
    if (response.status === 401 && !options.quiet401 && typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT));
    }
    if (response.status === 502 || response.status === 504 || (response.status >= 500 && parsed === null)) {
      throw new ApiError(response.status, UNREACHABLE_MESSAGE, retryAfterSeconds(response), true);
    }
    throw new ApiError(response.status, message, retryAfterSeconds(response));
  }
  return parsed as T;
}

/** Fire-and-forget request that starts waking a sleeping free backend before it is needed. */
export function wakeBackend(): void {
  fetch("/api/health", { cache: "no-store" }).catch(() => {});
}

/** Retry `call` while the backend is asleep/starting, for up to `maxMs` (free-tier cold starts). */
export async function retryWhileWaking<T>(call: () => Promise<T>, onWaiting?: (elapsedMs: number) => void, maxMs = 210_000): Promise<T> {
  const started = Date.now();
  for (;;) {
    try {
      return await call();
    } catch (error) {
      const elapsed = Date.now() - started;
      if (!(error instanceof ApiError && error.unreachable) || elapsed > maxMs) throw error;
      onWaiting?.(elapsed);
      await new Promise((resolve) => setTimeout(resolve, 5000));
    }
  }
}

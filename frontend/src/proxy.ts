import { NextResponse, type NextRequest } from "next/server";

/*
 * Same-origin API proxy. The browser only ever calls this app; /api/* is forwarded on the server
 * to the FastAPI backend, so its cookies are first-party and no backend URL or secret reaches the
 * browser. Both settings are server-only (no NEXT_PUBLIC_ prefix):
 *   BACKEND_URL            where the API runs (default http://127.0.0.1:8000)
 *   TRUSTED_PROXY_SECRET   production: proves to the backend that a request came through here
 *
 * With the secret set, the backend refuses any caller without it, and takes the visitor IP for
 * rate limiting only from X-OpsPilot-Client-IP. We derive that from X-Forwarded-For, which Vercel
 * overwrites with the real visitor address (a client cannot inject it), and we always drop
 * client-supplied copies of our own headers.
 */
const PROXY_SECRET_HEADER = "x-opspilot-proxy-secret";
const CLIENT_IP_HEADER = "x-opspilot-client-ip";

export function proxy(request: NextRequest) {
  const backend = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
  const target = new URL(backend + request.nextUrl.pathname.replace(/^\/api/, "") + request.nextUrl.search);

  const headers = new Headers(request.headers);
  headers.delete(PROXY_SECRET_HEADER);
  headers.delete(CLIENT_IP_HEADER);
  const secret = process.env.TRUSTED_PROXY_SECRET;
  if (secret) {
    headers.set(PROXY_SECRET_HEADER, secret);
    const ip = request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() || request.headers.get("x-real-ip") || "";
    if (ip) headers.set(CLIENT_IP_HEADER, ip);
  }
  return NextResponse.rewrite(target, { request: { headers } });
}

export const config = { matcher: "/api/:path*" };

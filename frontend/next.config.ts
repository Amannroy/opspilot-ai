import type { NextConfig } from "next";

// Same-origin API proxy: the browser only ever talks to this Next.js app. Requests to /api/* are
// forwarded on the server to the FastAPI backend, so the backend's HttpOnly session cookie, the
// CSRF double-submit cookie and the Origin check all behave as first-party, and no backend URL,
// key or secret is ever shipped to the browser. BACKEND_URL is a server-only variable (no
// NEXT_PUBLIC_ prefix), read when the server starts.
const backendUrl = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  poweredByHeader: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        ],
      },
    ];
  },
};

export default nextConfig;

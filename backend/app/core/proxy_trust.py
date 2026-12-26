"""Trusted-proxy gate for production.

Deployed, the browser never talks to the backend directly: the Next.js server (on Vercel)
forwards `/api/*` here. The backend host's load balancer adds its own X-Forwarded-For, and
platform defaults may trust it from anywhere (Render sets FORWARDED_ALLOW_IPS=*), which would
let anyone who calls the backend URL directly invent an IP and dodge the per-IP rate limits.

So, when TRUSTED_PROXY_SECRET is configured (required in production):
- every request except GET/HEAD to OPEN_PATHS must carry `X-OpsPilot-Proxy-Secret` with the secret
  (constant-time compare); anything else gets 403 before any route runs;
- the client IP used for rate limiting comes ONLY from `X-OpsPilot-Client-IP`, which the
  Next.js proxy sets from the platform's own client-IP header (Vercel overwrites
  X-Forwarded-For with the visitor's address, and the proxy strips client copies of our headers).
  Generic forwarded headers are ignored, and uvicorn runs with --no-proxy-headers.

Without the secret (local development and tests) nothing changes: the IP is the TCP peer.
"""

import ipaddress
import secrets

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import get_settings

PROXY_SECRET_HEADER = "x-opspilot-proxy-secret"
CLIENT_IP_HEADER = "x-opspilot-client-ip"
# Open without the secret (GET/HEAD only): the platform health check, and the controlled demo
# service's two fixed-response endpoints, which the MCP subprocess calls directly for the live
# check (it is deliberately not given the proxy secret). None of them touches data.
OPEN_PATHS = {"/health", "/controlled-service/health", "/controlled-service/orders"}


def _expected_secret() -> str | None:
    secret = get_settings().trusted_proxy_secret
    return secret.get_secret_value() if secret else None


def _header(scope: Scope, name: str) -> str | None:
    raw = name.encode()
    for key, value in scope.get("headers", []):
        if key == raw:
            return value.decode("latin-1")
    return None


class TrustedProxyMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        expected = _expected_secret()
        if scope["type"] != "http" or expected is None:
            await self.app(scope, receive, send)
            return
        is_open = scope["path"] in OPEN_PATHS and scope["method"] in {"GET", "HEAD"}
        provided = _header(scope, PROXY_SECRET_HEADER) or ""
        if not is_open and not secrets.compare_digest(provided.encode(), expected.encode()):
            await JSONResponse({"detail": "Not allowed."}, status_code=403)(scope, receive, send)
            return
        await self.app(scope, receive, send)


def client_ip(request: Request) -> str:
    """The client IP for rate limiting (see module docstring for why it is trustworthy)."""
    if _expected_secret() is not None:  # the middleware has already verified the proxy secret
        value = (request.headers.get(CLIENT_IP_HEADER) or "").strip()
        try:
            return str(ipaddress.ip_address(value))
        except ValueError:
            return "unknown"
    return request.client.host if request.client else "unknown"

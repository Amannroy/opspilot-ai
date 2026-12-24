"""CSRF protection for cookie-based authentication.

The attack: a malicious site makes your browser send a POST to our API, and the browser
automatically attaches your session cookie. Three layers stop it:

1. SameSite=Lax cookies: browsers do not attach them to cross-site POST requests.
2. Origin check: if the browser says the request came from another site, reject it.
3. Double-submit token: the client must copy the value of the readable `opspilot_csrf`
   cookie into an `X-CSRF-Token` header. Another site cannot read our cookies, so it
   cannot produce a matching header.

Safe methods (GET, HEAD, OPTIONS) must never change data, so they are not checked.
"""

import secrets

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.core.config import get_settings

CSRF_COOKIE = "opspilot_csrf"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def set_csrf_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        CSRF_COOKIE,
        token,
        httponly=False,  # the frontend must be able to read it and copy it into the header
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _forbidden(detail: str) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": detail})


class CSRFMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method in SAFE_METHODS:
            return await call_next(request)

        origin = request.headers.get("origin")
        if origin is not None and origin != get_settings().frontend_origin:
            return _forbidden("Cross-site request blocked (origin not allowed).")

        cookie_token = request.cookies.get(CSRF_COOKIE)
        header_token = request.headers.get(CSRF_HEADER)
        # compare_digest takes the same time whether the values match early or late.
        if not cookie_token or not header_token or not secrets.compare_digest(cookie_token, header_token):
            return _forbidden("CSRF token missing or invalid. Call GET /auth/csrf first.")

        return await call_next(request)

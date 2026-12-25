"""Reject oversized request bodies BEFORE they are parsed.

FastAPI parses multipart form data (and spools uploaded files to memory/disk) before any
route code or dependency runs, so a size check inside the route would come too late: a
1 GB upload would already have been received. This small ASGI middleware looks at the
declared Content-Length first and answers 413 without reading the body.

The upload endpoint also REQUIRES a Content-Length (411 otherwise), so a chunked upload of
unknown size cannot sneak past the check; the HTTP server (h11/httptools) enforces that the
body is not longer than the declared length. Browsers and HTTP clients always send it for
form uploads.
"""

from starlette.types import ASGIApp, Receive, Scope, Send

from app.safety.validation import MAX_DESCRIPTION_CHARS, MAX_LOG_BYTES

# One TXT log (256 KB) OR the same amount pasted, plus the description (UTF-8: up to 4 bytes
# per character) and multipart overhead.
MAX_INVESTIGATION_BODY_BYTES = MAX_LOG_BYTES + MAX_DESCRIPTION_CHARS * 4 + 64 * 1024
DEFAULT_MAX_BODY_BYTES = 64 * 1024  # every other endpoint takes small JSON bodies


def _is_upload_endpoint(method: str, path: str) -> bool:
    return method == "POST" and path.rstrip("/") == "/investigations"


class BodySizeLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return
        upload = _is_upload_endpoint(scope["method"], scope["path"])
        limit = MAX_INVESTIGATION_BODY_BYTES if upload else DEFAULT_MAX_BODY_BYTES
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is None and upload:
            await _reject(send, 411, b'{"detail":"Content-Length header required."}')
            return
        if declared is not None and (not declared.isdigit() or int(declared) > limit):
            await _reject(send, 413, b'{"detail":"Request body is too large."}')
            return
        await self.app(scope, receive, send)


async def _reject(send: Send, status: int, body: bytes) -> None:
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})

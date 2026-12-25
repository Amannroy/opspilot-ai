"""Session cookies for registered users and anonymous guests.

Cookie flags used everywhere:
- HttpOnly : JavaScript cannot read the cookie, so an XSS bug cannot steal the session.
- Secure   : only sent over HTTPS (enabled in production via COOKIE_SECURE=true).
- SameSite=Lax : not sent on cross-site POSTs (first CSRF defence layer).
- Max-Age  : the browser deletes it after the session lifetime; the server also
             enforces the same expiry through the token's signed timestamp.
"""

import secrets
import uuid
from typing import Any

from fastapi import Response

from app.core.config import get_settings
from app.core.security import GUEST_SESSION_SALT, USER_SESSION_SALT, create_token, read_token

USER_COOKIE = "opspilot_session"
GUEST_COOKIE = "opspilot_guest"


def user_max_age() -> int:
    return get_settings().session_max_age_hours * 3600


def guest_max_age() -> int:
    return get_settings().guest_session_max_age_hours * 3600


def _set_cookie(response: Response, name: str, value: str, max_age: int) -> None:
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, path="/", secure=get_settings().cookie_secure, httponly=True, samesite="lax")


# ---------- Registered users ----------


def set_user_session(response: Response, user_id: uuid.UUID, session_version: int) -> None:
    token = create_token({"uid": str(user_id), "ver": session_version}, USER_SESSION_SALT)
    _set_cookie(response, USER_COOKIE, token, user_max_age())


def read_user_session(token: str | None) -> dict[str, Any] | None:
    return read_token(token, USER_SESSION_SALT, user_max_age())


# ---------- Guests ----------


def new_guest_session_id() -> str:
    # 128 bits of randomness: impossible to guess another guest's id.
    return f"guest_{secrets.token_urlsafe(16)}"


def set_guest_session(response: Response, guest_session_id: str) -> None:
    token = create_token({"gid": guest_session_id}, GUEST_SESSION_SALT)
    _set_cookie(response, GUEST_COOKIE, token, guest_max_age())


def read_guest_session(token: str | None) -> str | None:
    payload = read_token(token, GUEST_SESSION_SALT, guest_max_age())
    gid = payload.get("gid") if payload else None
    return gid if isinstance(gid, str) and gid.startswith("guest_") else None

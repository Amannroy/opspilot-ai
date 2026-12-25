"""Reusable FastAPI dependencies: "who is making this request?"

A Principal is either a registered user or an anonymous guest. Routes declare what
they need, e.g. `principal: Principal = Depends(require_principal)`, and FastAPI
runs these checks before the route code, so no route can forget them.
"""

import uuid
from dataclasses import dataclass
from typing import Literal

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.sessions import GUEST_COOKIE, USER_COOKIE, read_guest_session, read_user_session
from app.db.models import User
from app.db.session import get_db


@dataclass(frozen=True)
class Principal:
    kind: Literal["user", "guest"]
    user: User | None = None
    guest_session_id: str | None = None

    @property
    def is_guest(self) -> bool:
        return self.kind == "guest"


def _load_user(db: Session, token: str | None) -> User | None:
    payload = read_user_session(token)
    if not payload:
        return None
    try:
        user_id = uuid.UUID(str(payload.get("uid")))
    except ValueError:
        return None
    user = db.get(User, user_id)
    # A token from before the last logout carries an old version number: reject it.
    if user is None or payload.get("ver") != user.session_version:
        return None
    return user


def get_optional_principal(
    db: Session = Depends(get_db),
    user_token: str | None = Cookie(default=None, alias=USER_COOKIE),
    guest_token: str | None = Cookie(default=None, alias=GUEST_COOKIE),
) -> Principal | None:
    """A valid user session wins over a guest session; invalid/expired tokens are ignored."""
    user = _load_user(db, user_token)
    if user is not None:
        return Principal(kind="user", user=user)
    guest_id = read_guest_session(guest_token)
    if guest_id is not None:
        return Principal(kind="guest", guest_session_id=guest_id)
    return None


def require_principal(principal: Principal | None = Depends(get_optional_principal)) -> Principal:
    if principal is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated. Log in or start a demo session.")
    return principal


def require_user(principal: Principal = Depends(require_principal)) -> User:
    if principal.is_guest or principal.user is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This action requires a registered account.")
    return principal.user

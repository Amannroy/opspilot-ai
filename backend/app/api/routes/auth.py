"""Authentication routes: CSRF token, register, login, logout, guest demo session, me."""

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_optional_principal, require_principal
from app.core.csrf import new_csrf_token, set_csrf_cookie
from app.core.rate_limit import rate_limit
from app.core.security import hash_password, password_needs_rehash, verify_password
from app.core.sessions import (
    GUEST_COOKIE,
    USER_COOKIE,
    clear_cookie,
    guest_max_age,
    new_guest_session_id,
    set_guest_session,
    set_user_session,
)
from app.db.models import User
from app.db.session import get_db
from app.schemas.auth import CsrfResponse, GuestPublic, LoginRequest, MeResponse, RegisterRequest, UserPublic

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID_CREDENTIALS = "Invalid email or password."


def _start_user_session(response: Response, user: User) -> None:
    set_user_session(response, user.id, user.session_version)
    clear_cookie(response, GUEST_COOKIE)  # a logged-in user is no longer a guest
    set_csrf_cookie(response, new_csrf_token())  # fresh CSRF token for the new session


@router.get("/csrf", response_model=CsrfResponse)
def get_csrf_token(response: Response) -> CsrfResponse:
    """Issue a CSRF token (cookie + body). Clients send it back in the X-CSRF-Token header."""
    token = new_csrf_token()
    set_csrf_cookie(response, token)
    return CsrfResponse(csrf_token=token)


@router.post(
    "/register",
    response_model=UserPublic,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("register", limit=5, window_seconds=60))],
)
def register(body: RegisterRequest, response: Response, db: Session = Depends(get_db)) -> User:
    user = User(email=body.email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # the UNIQUE(email) constraint caught a duplicate
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.") from None
    db.refresh(user)
    _start_user_session(response, user)
    return user


@router.post(
    "/login",
    response_model=UserPublic,
    dependencies=[Depends(rate_limit("login", limit=5, window_seconds=60))],
)
def login(body: LoginRequest, response: Response, db: Session = Depends(get_db)) -> User:
    user = db.scalars(select(User).where(User.email == body.email)).first()
    # verify_password runs a real Argon2 check even when the user does not exist (timing safety),
    # and the same error is returned for "no such email" and "wrong password".
    if not verify_password(body.password, user.password_hash if user else None) or user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, INVALID_CREDENTIALS)
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
        db.commit()
    _start_user_session(response, user)
    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    response: Response,
    principal: Principal | None = Depends(get_optional_principal),
    db: Session = Depends(get_db),
) -> Response:
    """Log out. For users, bump session_version so every existing token stops working."""
    if principal is not None and principal.user is not None:
        principal.user.session_version += 1
        db.commit()
    clear_cookie(response, USER_COOKIE)
    clear_cookie(response, GUEST_COOKIE)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post(
    "/guest",
    response_model=MeResponse,
    dependencies=[Depends(rate_limit("guest", limit=10, window_seconds=60))],
)
def start_guest_session(
    response: Response, principal: Principal | None = Depends(get_optional_principal)
) -> MeResponse:
    """Start (or keep) an anonymous Try Demo session. No database row is needed."""
    if principal is not None and not principal.is_guest:
        raise HTTPException(status.HTTP_409_CONFLICT, "You are already logged in.")
    if principal is None:  # reuse an existing valid guest session instead of creating many
        set_guest_session(response, new_guest_session_id())
    return MeResponse(kind="guest", guest=GuestPublic(expires_in_seconds=guest_max_age()))


@router.get("/me", response_model=MeResponse)
def me(principal: Principal = Depends(require_principal)) -> MeResponse:
    if principal.is_guest:
        return MeResponse(kind="guest", guest=GuestPublic(expires_in_seconds=guest_max_age()))
    return MeResponse(kind="user", user=UserPublic.model_validate(principal.user))

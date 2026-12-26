"""Registration, login, logout and /auth/me."""

from sqlalchemy import select

from app.core.sessions import USER_COOKIE
from app.db.models import User
from tests.helpers import EMAIL, PASSWORD, csrf, login, register, replace_cookie


# ---------- Registration ----------


def test_register_creates_user_and_logs_in(client):
    response = register(client, email="  Alice@Example.COM ")

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "email", "created_at"}  # nothing sensitive
    assert body["email"] == EMAIL  # normalised to lowercase, trimmed
    assert client.cookies.get(USER_COOKIE)
    assert client.get("/auth/me").json()["user"]["email"] == EMAIL


def test_password_is_stored_as_argon2_hash_not_plain_text(client, db):
    register(client)
    user = db.scalars(select(User)).one()
    assert user.password_hash.startswith("$argon2id$")
    assert "$m=19456,t=2,p=1$" in user.password_hash  # OWASP minimum; bounded memory on a 512 MB host
    assert PASSWORD not in user.password_hash


def test_duplicate_email_is_rejected(client):
    assert register(client).status_code == 201
    response = register(client, email=EMAIL.upper())
    assert response.status_code == 409


def test_register_validates_email_and_password_length(client):
    assert register(client, email="not-an-email").status_code == 422
    assert register(client, password="short").status_code == 422
    assert register(client, password="x" * 129).status_code == 422


# ---------- Login ----------


def test_login_with_correct_password(client):
    register(client)
    client.post("/auth/logout", headers=csrf(client))

    response = login(client)

    assert response.status_code == 200
    assert response.json()["email"] == EMAIL
    assert client.get("/auth/me").json()["kind"] == "user"


def test_wrong_password_and_unknown_email_give_same_error(client):
    register(client)
    wrong_password = login(client, password="wrong-password-123")
    unknown_email = login(client, email="nobody@example.com")

    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json() == {"detail": "Invalid email or password."}


# ---------- /auth/me and logout ----------


def test_me_requires_authentication(client):
    assert client.get("/auth/me").status_code == 401


def test_logout_clears_session(client):
    register(client)
    response = client.post("/auth/logout", headers=csrf(client))

    assert response.status_code == 204
    assert client.get("/auth/me").status_code == 401


def test_old_token_is_rejected_after_logout(client):
    """Even a copied/stolen cookie stops working once the user logs out."""
    register(client)
    stolen_token = client.cookies.get(USER_COOKIE)
    client.post("/auth/logout", headers=csrf(client))

    replace_cookie(client, USER_COOKIE, stolen_token)
    assert client.get("/auth/me").status_code == 401

    # Logging in again issues a new, working token.
    client.cookies.clear()
    assert login(client).status_code == 200
    assert client.get("/auth/me").status_code == 200

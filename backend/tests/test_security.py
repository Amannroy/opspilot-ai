"""CSRF, rate limiting, token integrity, cookie flags, secret handling, password hashing."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.security import USER_SESSION_SALT, create_token, hash_password, read_token, verify_password
from app.core.sessions import USER_COOKIE
from tests.helpers import PASSWORD, csrf, register, replace_cookie

CREDS = {"email": "bob@example.com", "password": "correct-horse-battery"}


# ---------- CSRF ----------


def test_state_changing_request_without_csrf_token_is_blocked(client):
    response = client.post("/auth/register", json=CREDS)
    assert response.status_code == 403
    assert "CSRF" in response.json()["detail"]


def test_csrf_header_must_match_cookie(client):
    client.get("/auth/csrf")
    response = client.post("/auth/register", json=CREDS, headers={"X-CSRF-Token": "forged-value"})
    assert response.status_code == 403


def test_request_from_foreign_origin_is_blocked(client):
    headers = {**csrf(client), "Origin": "https://evil.example"}
    response = client.post("/auth/register", json=CREDS, headers=headers)
    assert response.status_code == 403
    assert "origin" in response.json()["detail"]


def test_request_from_allowed_origin_passes(client):
    headers = {**csrf(client), "Origin": get_settings().frontend_origin}
    assert client.post("/auth/register", json=CREDS, headers=headers).status_code == 201


def test_safe_get_requests_need_no_csrf_token(client):
    assert client.get("/health").status_code == 200
    assert client.get("/demo/scenarios").status_code == 200


# ---------- Rate limiting ----------


def test_login_is_rate_limited(client):
    headers = csrf(client)
    bad = {"email": "x@example.com", "password": "wrong-password"}
    statuses = [client.post("/auth/login", json=bad, headers=headers).status_code for _ in range(6)]

    assert statuses[:5] == [401] * 5
    assert statuses[5] == 429
    last = client.post("/auth/login", json=bad, headers=headers)
    assert last.headers["Retry-After"] == "60"


# ---------- Tokens and cookies ----------


def test_tampered_session_cookie_is_rejected(client):
    register(client)
    token = client.cookies.get(USER_COOKIE)
    replace_cookie(client, USER_COOKIE, token[:-3] + "xyz")
    assert client.get("/auth/me").status_code == 401


def test_forged_token_signed_with_wrong_secret_is_rejected(client):
    from itsdangerous import URLSafeTimedSerializer

    forged = URLSafeTimedSerializer("attacker-guessed-secret", salt=USER_SESSION_SALT).dumps({"uid": "x", "ver": 1})
    replace_cookie(client, USER_COOKIE, forged)
    assert client.get("/auth/me").status_code == 401


def test_expired_token_is_rejected():
    token = create_token({"uid": "x"}, USER_SESSION_SALT)
    assert read_token(token, USER_SESSION_SALT, max_age_seconds=3600) is not None
    assert read_token(token, USER_SESSION_SALT, max_age_seconds=-1) is None  # older than max age


def test_session_cookie_has_secure_flags(client):
    response = register(client)
    session_cookie = next(c for c in response.headers.get_list("set-cookie") if c.startswith(USER_COOKIE))
    lowered = session_cookie.lower()
    assert "httponly" in lowered
    assert "samesite=lax" in lowered
    assert "max-age=86400" in lowered
    assert "path=/" in lowered


def test_production_refuses_insecure_cookies():
    with pytest.raises(ValidationError, match="COOKIE_SECURE"):
        Settings(app_env="production", cookie_secure=False, secret_key="s" * 40)
    # Valid production settings (since Phase 10 also: proxy secret + https origin, see test_proxy_trust.py)
    Settings(_env_file=None, app_env="production", cookie_secure=True, secret_key="s" * 40,
             trusted_proxy_secret="p" * 40, frontend_origin="https://opspilot.example")


def test_short_secret_key_is_refused():
    with pytest.raises(ValidationError):
        Settings(secret_key="too-short")


# ---------- No secrets in responses ----------


def test_responses_never_contain_hash_password_or_secret(client):
    secret = get_settings().secret_key.get_secret_value()
    texts = [register(client).text, client.get("/auth/me").text]
    for text in texts:
        assert "argon2" not in text
        assert "password" not in text.lower()
        assert PASSWORD not in text
        assert secret not in text
        assert "session_version" not in text


def test_settings_repr_hides_secret_key():
    assert get_settings().secret_key.get_secret_value() not in repr(get_settings())


# ---------- Password hashing ----------


def test_password_hashing():
    first, second = hash_password("same-password"), hash_password("same-password")
    assert first != second  # random salt per hash
    assert verify_password("same-password", first)
    assert not verify_password("other-password", first)
    assert not verify_password("anything", None)  # unknown user
    assert not verify_password("anything", "not-a-valid-hash")

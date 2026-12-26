"""Production trusted-proxy gate: only the Next.js proxy (holding the shared secret) may call the
API, and per-IP rate limits use the IP that proxy vouches for, never a client-supplied header."""

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, get_settings
from app.core.proxy_trust import CLIENT_IP_HEADER, PROXY_SECRET_HEADER

SECRET = "s" * 40


@pytest.fixture
def gated(monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_proxy_secret", SecretStr(SECRET))


def proxied(ip="203.0.113.7", secret=SECRET):
    return {PROXY_SECRET_HEADER: secret, CLIENT_IP_HEADER: ip}


def csrf(client):
    """Like tests.helpers.csrf, but through the (simulated) trusted proxy."""
    return {"X-CSRF-Token": client.get("/auth/csrf", headers=proxied()).json()["csrf_token"]}


def test_without_a_secret_nothing_changes(client):
    assert client.get("/demo/scenarios").status_code == 200


def test_requests_without_the_secret_are_refused(client, gated):
    assert client.get("/demo/scenarios").status_code == 403
    assert client.get("/demo/scenarios", headers={PROXY_SECRET_HEADER: "wrong" * 8}).status_code == 403
    assert client.post("/auth/guest").status_code == 403  # refused before CSRF or any route runs
    assert client.get("/docs").status_code == 403


def test_health_stays_open_for_the_platform_health_check(client, gated):
    assert client.get("/health").status_code == 200
    assert client.post("/health").status_code == 403


def test_controlled_demo_service_stays_open_for_the_mcp_live_check(client, gated):
    # The MCP subprocess calls these directly and never holds the proxy secret.
    assert client.get("/controlled-service/health").status_code == 200
    assert client.get("/controlled-service/orders").status_code == 500  # fails on purpose
    assert client.get("/controlled-service/other").status_code == 403


def test_proxied_requests_work_end_to_end(client, gated):
    assert client.get("/demo/scenarios", headers=proxied()).status_code == 200
    assert client.post("/auth/guest", headers={**csrf(client), **proxied()}).status_code == 200
    assert client.get("/auth/me", headers=proxied()).json()["kind"] == "guest"


def test_rate_limit_uses_the_proxy_vouched_ip_not_forwarded_headers(client, gated):
    body = {"email": "nobody@example.com", "password": "wrong-password-123"}
    # 5 failed logins from one visitor IP; a spoofed X-Forwarded-For must not create a new bucket.
    for i in range(5):
        h = {**csrf(client), **proxied("198.51.100.1"), "X-Forwarded-For": f"10.0.0.{i}"}
        assert client.post("/auth/login", json=body, headers=h).status_code == 401
    h = {**csrf(client), **proxied("198.51.100.1"), "X-Forwarded-For": "10.9.9.9"}
    assert client.post("/auth/login", json=body, headers=h).status_code == 429
    # A different real visitor (as vouched for by the proxy) has their own limit.
    assert client.post("/auth/login", json=body, headers={**csrf(client), **proxied("198.51.100.2")}).status_code == 401


def test_garbage_client_ip_is_bucketed_as_unknown(client, gated):
    body = {"email": "nobody@example.com", "password": "wrong-password-123"}
    for _ in range(5):
        client.post("/auth/login", json=body, headers={**csrf(client), **proxied("not-an-ip")})
    assert client.post("/auth/login", json=body, headers={**csrf(client), **proxied("also<bad>")}).status_code == 429


def _prod(**overrides):
    base = dict(_env_file=None, secret_key="k" * 40, app_env="production", cookie_secure=True,
                frontend_origin="https://opspilot.example", trusted_proxy_secret=SECRET)
    return Settings(**{**base, **overrides})


def test_production_settings_are_enforced():
    assert _prod().trusted_proxy_secret is not None
    with pytest.raises(ValidationError, match="TRUSTED_PROXY_SECRET must be set"):
        _prod(trusted_proxy_secret="")
    with pytest.raises(ValidationError, match="at least 32"):
        _prod(trusted_proxy_secret="short")
    with pytest.raises(ValidationError, match="https://"):
        _prod(frontend_origin="http://opspilot.example")
    with pytest.raises(ValidationError, match="COOKIE_SECURE"):
        _prod(cookie_secure=False)


def test_api_docs_are_not_served_in_production(monkeypatch):
    """Even a correctly proxied request (holding the secret) must not get the docs in production."""
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setattr(get_settings(), "app_env", "production")
    monkeypatch.setattr(get_settings(), "trusted_proxy_secret", SecretStr(SECRET))
    with TestClient(create_app()) as prod:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert prod.get(path, headers=proxied()).status_code == 404, path
        assert prod.get("/health").status_code == 200


def test_api_docs_are_served_in_development(client):
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200

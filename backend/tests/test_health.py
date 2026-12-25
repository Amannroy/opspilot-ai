from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_ok_with_expected_shape():
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "OpsPilot AI"
    assert set(body) == {"status", "service", "version", "environment"}


def test_health_rejects_wrong_method():
    # Only GET is allowed; this guards against accidentally exposing write routes.
    # A valid CSRF token is sent so the request reaches routing (the CSRF guard runs first).
    token = client.get("/auth/csrf").json()["csrf_token"]
    response = client.post("/health", headers={"X-CSRF-Token": token})

    assert response.status_code == 405


def test_post_without_csrf_token_is_blocked_before_routing():
    assert client.post("/health").status_code == 403

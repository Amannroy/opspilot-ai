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
    response = client.post("/health")

    assert response.status_code == 405

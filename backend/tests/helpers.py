"""Small shared helpers for API tests (kept out of conftest.py so they can be imported normally)."""

from fastapi.testclient import TestClient

EMAIL = "alice@example.com"
PASSWORD = "correct-horse-battery"


def csrf(client: TestClient) -> dict[str, str]:
    """Fetch a CSRF token like the frontend will, and return the header to send with it."""
    token = client.get("/auth/csrf").json()["csrf_token"]
    return {"X-CSRF-Token": token}


def register(client: TestClient, email: str = EMAIL, password: str = PASSWORD):
    return client.post("/auth/register", json={"email": email, "password": password}, headers=csrf(client))


def login(client: TestClient, email: str = EMAIL, password: str = PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password}, headers=csrf(client))


def replace_cookie(client: TestClient, name: str, value: str) -> None:
    """Make `value` the ONLY cookie sent. cookies.set() alone would add a second cookie
    next to the server-issued one, so the original valid token would still be sent."""
    client.cookies.clear()
    client.cookies.set(name, value)

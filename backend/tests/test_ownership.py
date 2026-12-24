"""Users and guests can only ever see their own investigations."""

import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.sessions import GUEST_COOKIE, read_guest_session
from app.db.models import Investigation
from app.main import app
from tests.helpers import csrf, register


@pytest.fixture
def setup(client, db) -> Iterator[dict]:
    """Alice (user), Bob (user) and a guest, each owning one investigation."""
    with TestClient(app) as bob_client, TestClient(app) as guest_client:
        alice_id = uuid.UUID(register(client, email="alice@example.com").json()["id"])
        bob_id = uuid.UUID(register(bob_client, email="bob@example.com").json()["id"])
        guest_client.post("/auth/guest", headers=csrf(guest_client))
        guest_id = read_guest_session(guest_client.cookies.get(GUEST_COOKIE))

        invs = {
            "alice": Investigation(user_id=alice_id, description="Alice incident"),
            "bob": Investigation(user_id=bob_id, description="Bob incident"),
            "guest": Investigation(
                guest_session_id=guest_id, description="Guest incident", scenario_id="catalog-slow-query"
            ),
        }
        db.add_all(invs.values())
        db.commit()
        yield {
            "alice": client,
            "bob": bob_client,
            "guest": guest_client,
            "ids": {name: str(inv.id) for name, inv in invs.items()},
        }


def test_each_principal_lists_only_their_own_investigations(setup):
    for name in ("alice", "bob", "guest"):
        listed = setup[name].get("/investigations").json()
        assert [inv["id"] for inv in listed] == [setup["ids"][name]]


def test_owner_can_read_own_investigation(setup):
    response = setup["alice"].get(f"/investigations/{setup['ids']['alice']}")
    assert response.status_code == 200
    body = response.json()
    assert body["description"] == "Alice incident"
    assert "user_id" not in body and "guest_session_id" not in body


@pytest.mark.parametrize(
    ("viewer", "target"),
    [("alice", "bob"), ("bob", "alice"), ("alice", "guest"), ("guest", "alice"), ("guest", "bob")],
)
def test_cannot_read_someone_elses_investigation(setup, viewer, target):
    response = setup[viewer].get(f"/investigations/{setup['ids'][target]}")
    # 404 (not 403): an attacker cannot even tell that the id exists.
    assert response.status_code == 404


def test_nonexistent_and_malformed_ids(setup):
    assert setup["alice"].get(f"/investigations/{uuid.uuid4()}").status_code == 404
    assert setup["alice"].get("/investigations/1").status_code == 422


def test_anonymous_visitor_cannot_list_or_read(client, setup):
    with TestClient(app) as anonymous:
        assert anonymous.get("/investigations").status_code == 401
        assert anonymous.get(f"/investigations/{setup['ids']['alice']}").status_code == 401


def test_after_logout_investigations_are_inaccessible(setup):
    alice = setup["alice"]
    alice.post("/auth/logout", headers=csrf(alice))
    assert alice.get(f"/investigations/{setup['ids']['alice']}").status_code == 401

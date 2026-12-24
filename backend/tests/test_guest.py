"""Anonymous guest (Try Demo) sessions and the demo-scenario restriction."""

import pytest
from fastapi import HTTPException

from app.api.deps import Principal
from app.core.security import USER_SESSION_SALT, create_token
from app.core.sessions import GUEST_COOKIE, USER_COOKIE, read_guest_session
from app.services.access import ensure_scenario_allowed
from tests.helpers import csrf, login, register, replace_cookie

GUEST = Principal(kind="guest", guest_session_id="guest_test")


def test_start_guest_session(client):
    response = client.post("/auth/guest", headers=csrf(client))

    assert response.status_code == 200
    assert response.json()["kind"] == "guest"
    guest_id = read_guest_session(client.cookies.get(GUEST_COOKIE))
    assert guest_id and guest_id.startswith("guest_")

    me = client.get("/auth/me").json()
    assert me["kind"] == "guest" and me["user"] is None


def test_repeated_guest_start_keeps_same_session(client):
    client.post("/auth/guest", headers=csrf(client))
    first = client.cookies.get(GUEST_COOKIE)
    client.post("/auth/guest", headers=csrf(client))
    assert client.cookies.get(GUEST_COOKIE) == first


def test_logged_in_user_cannot_start_guest_session(client):
    register(client)
    assert client.post("/auth/guest", headers=csrf(client)).status_code == 409


def test_login_replaces_guest_session(client):
    register(client)
    client.post("/auth/logout", headers=csrf(client))
    client.post("/auth/guest", headers=csrf(client))
    assert client.cookies.get(GUEST_COOKIE)

    login(client)

    assert client.cookies.get(GUEST_COOKIE) is None
    assert client.get("/auth/me").json()["kind"] == "user"


def test_tampered_guest_cookie_is_rejected(client):
    client.post("/auth/guest", headers=csrf(client))
    token = client.cookies.get(GUEST_COOKIE)
    replace_cookie(client, GUEST_COOKIE, token[:-3] + "xyz")
    assert client.get("/auth/me").status_code == 401


def test_user_token_cannot_be_used_as_guest_token(client):
    # Different signing salts: a valid user token placed in the guest cookie is rejected.
    user_token = create_token({"gid": "guest_fake"}, USER_SESSION_SALT)
    replace_cookie(client, GUEST_COOKIE, user_token)
    assert client.get("/auth/me").status_code == 401
    assert client.cookies.get(USER_COOKIE) is None


def test_demo_scenarios_list_is_public_and_safe(client):
    response = client.get("/demo/scenarios")

    assert response.status_code == 200
    scenarios = response.json()
    assert len(scenarios) == 4
    for scenario in scenarios:
        assert set(scenario) == {"id", "title", "service", "description", "data_source"}
        assert scenario["data_source"] == "simulated"


# ---------- Scenario restriction policy ----------


def test_guest_may_run_predefined_scenario():
    ensure_scenario_allowed(GUEST, "payment-db-pool-exhaustion", has_custom_logs=False)


@pytest.mark.parametrize(
    ("scenario_id", "custom_logs", "expected_status"),
    [
        (None, True, 403),  # guest uploading own logs
        (None, False, 403),  # guest without a demo scenario
        ("payment-db-pool-exhaustion", True, 403),  # guest mixing in own logs
        ("../../etc/passwd", False, 422),  # unknown / malicious id
    ],
)
def test_guest_restrictions(scenario_id, custom_logs, expected_status):
    with pytest.raises(HTTPException) as error:
        ensure_scenario_allowed(GUEST, scenario_id, has_custom_logs=custom_logs)
    assert error.value.status_code == expected_status


def test_registered_user_may_upload_own_logs_but_not_unknown_scenarios(db):
    from app.db.models import User

    user = Principal(kind="user", user=User(email="u@example.com", password_hash="x"))
    ensure_scenario_allowed(user, None, has_custom_logs=True)
    with pytest.raises(HTTPException):
        ensure_scenario_allowed(user, "not-a-scenario", has_custom_logs=False)

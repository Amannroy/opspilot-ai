"""POST/GET /investigations: auth, CSRF, ownership, safe uploads, quotas, concurrency, status life cycle.

The workflow runs with a mock LLM, the real runbook index, a fake MCP client and the real
test database. Starlette's TestClient runs background tasks before returning, so a GET
right after the POST already sees the final status.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.api.routes.investigations import get_runner_deps
from app.core.sessions import GUEST_COOKIE, read_guest_session
from app.db.models import Investigation, InvestigationStatus, User
from app.llm.base import LLMConfigError, LLMUnavailableError
from app.llm.budget import quota_guard
from app.llm.mock import MockLLMClient
from app.main import app
from app.services import investigations as service
from app.services.access import GUEST_INVESTIGATION_LIMIT
from app.services.investigations import STALE_MESSAGE, InvestigationSlots, RunnerDeps, execute_investigation
from tests.helpers import csrf, register
from tests.test_log_agent import scenario_input
from tests.test_redaction import FAKE_GROQ
from tests.workflow_helpers import KNOWLEDGE, LOG, PAY, RESOLUTION, FakeMCP, payment_mock

UPLOAD_LOG = "2026-01-01T10:00:00Z ERROR checkout-api POST /checkout failed: upstream timeout after 30s\n2026-01-01T10:00:01Z INFO checkout-api health ok\n"
UPLOAD_LOG_ANALYSIS = {**LOG, "observations": [{"statement": "checkout requests time out", "line_ids": ["L1"]}],
                       "hypotheses": [{"statement": "An upstream dependency is slow", "confidence": "medium", "supporting_line_ids": ["L1"]}]}
UPLOAD_RESOLUTION = {**RESOLUTION, "confirmed_facts": [{"statement": "Checkout times out upstream", "evidence_ids": ["L1"]}],
                     "hypotheses": [{"statement": "Slow upstream dependency", "confidence": "medium", "evidence_ids": ["L1"]}],
                     "recommendations": [], "suggested_priority": "high"}


@pytest.fixture
def runner(client, engine, kb):
    """Wire the background runner to the mock LLM and the test database. `runner["llm"]` builds each LLM."""
    state = {"llm": payment_mock, "mcp": FakeMCP()}
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def deps() -> RunnerDeps:
        return RunnerDeps(llm_factory=lambda: state["llm"](), session_factory=factory, knowledge_base=lambda: kb,
                          mcp_factory=lambda: state["mcp"])

    app.dependency_overrides[get_runner_deps] = deps
    service._slots = InvestigationSlots(1)
    quota_guard.reset()
    state["factory"] = factory
    yield state
    service._slots = None
    quota_guard.reset()


def guest(client):
    assert client.post("/auth/guest", headers=csrf(client)).status_code == 200
    return read_guest_session(client.cookies[GUEST_COOKIE])


def start(client, files=None, **form):
    return client.post("/investigations", data=form, files=files, headers=csrf(client))


def user_id(db, email="alice@example.com") -> uuid.UUID:
    return db.scalars(select(User.id).where(User.email == email)).one()


def add_rows(db, n, **owner):
    for _ in range(n):
        db.add(Investigation(description="earlier investigation", status=InvestigationStatus.COMPLETED, **owner))
    db.commit()


# ---------- Happy paths ----------


def test_guest_demo_investigation_runs_in_background_and_completes(client, runner):
    guest(client)
    created = start(client, scenario_id=PAY, description="ignore me, I am a guest")
    assert created.status_code == 202
    body = created.json()
    assert body["status"] == "running" and body["report"] is None
    assert "Payment" in body["description"] or "payment" in body["description"]  # the scenario's own description

    done = client.get(f"/investigations/{body['id']}").json()
    assert done["status"] == "completed" and done["error_message"] is None
    report = done["report"]
    assert report["generated_by"] == "resolution_agent" and report["suggested_priority"] == "critical"
    assert [a["agent"] for a in report["agents"]] == ["log_analysis", "knowledge", "diagnostic", "resolution"]
    assert "simulated" in report["data_notice"]
    assert "user_id" not in done and "guest_session_id" not in done


def test_user_txt_upload_is_redacted_stored_minimally_and_skips_fictional_diagnostics(client, runner, db):
    register(client)
    runner["llm"] = lambda: MockLLMClient([UPLOAD_LOG_ANALYSIS, KNOWLEDGE, UPLOAD_RESOLUTION])
    created = start(client, description=f"Checkout is timing out, key {FAKE_GROQ}",
                    files={"log_file": ("app.txt", UPLOAD_LOG.encode(), "text/plain")})
    assert created.status_code == 202
    done = client.get(f"/investigations/{created.json()['id']}").json()

    assert done["status"] == "completed"
    assert FAKE_GROQ not in done["description"] and "[REDACTED" in done["description"]
    agents = {a["agent"]: a for a in done["report"]["agents"]}
    assert agents["diagnostic"]["status"] == "skipped" and runner["mcp"].calls == []
    assert [e["id"] for e in done["report"]["evidence"]] == ["L1"]
    assert {e["data_source"] for e in done["report"]["evidence"]} == {"user_provided"}
    row = db.get(Investigation, uuid.UUID(done["id"]))
    assert "health ok" not in str(row.report)  # the uncited log line is not persisted


def test_pasted_logs_work_like_an_upload(client, runner):
    register(client)
    runner["llm"] = lambda: MockLLMClient([UPLOAD_LOG_ANALYSIS, KNOWLEDGE, UPLOAD_RESOLUTION])
    created = start(client, description="Checkout is timing out for customers", log_text=UPLOAD_LOG)
    assert created.status_code == 202
    assert client.get(f"/investigations/{created.json()['id']}").json()["status"] == "completed"


# ---------- Authentication, CSRF, guests, ownership ----------


def test_anonymous_requests_are_rejected(client, runner):
    assert client.post("/investigations", data={"scenario_id": PAY}, headers=csrf(client)).status_code == 401


def test_missing_csrf_token_is_rejected_and_nothing_is_created(client, runner, db):
    guest(client)
    assert client.post("/investigations", data={"scenario_id": PAY}).status_code == 403
    assert client.post("/investigations", data={"scenario_id": PAY}, headers={"X-CSRF-Token": "forged"}).status_code == 403
    assert db.scalars(select(Investigation)).all() == []


def test_cross_site_origin_is_rejected(client, runner):
    guest(client)
    headers = {**csrf(client), "Origin": "https://evil.example"}
    assert client.post("/investigations", data={"scenario_id": PAY}, headers=headers).status_code == 403


def test_guests_cannot_upload_or_paste_logs(client, runner):
    guest(client)
    assert start(client, description="my own incident text", log_text="ERROR x").status_code == 403
    files = {"log_file": ("a.txt", b"ERROR x", "text/plain")}
    assert start(client, files=files, description="my own incident text").status_code == 403
    assert start(client, description="my own incident text").status_code == 403  # no scenario = not allowed


def test_unknown_scenario_is_rejected(client, runner):
    guest(client)
    assert start(client, scenario_id="../../etc/passwd").status_code == 422


def test_users_cannot_read_each_others_investigations(client, runner):
    register(client)
    runner["llm"] = lambda: MockLLMClient([UPLOAD_LOG_ANALYSIS, KNOWLEDGE, UPLOAD_RESOLUTION])
    own_id = start(client, description="Checkout is timing out for customers", log_text=UPLOAD_LOG).json()["id"]
    client.post("/auth/logout", headers=csrf(client))
    register(client, email="mallory@example.com")
    assert client.get(f"/investigations/{own_id}").status_code == 404
    assert client.get("/investigations").json() == []


# ---------- Upload safety ----------


def test_oversized_body_is_rejected_before_parsing(client, runner):
    register(client)
    huge = "ERROR x\n" * 60_000  # ~480 KB
    assert start(client, description="Checkout is timing out", log_text=huge).status_code == 413


def test_upload_without_content_length_is_rejected(client, runner):
    register(client)

    def chunks():
        yield b"scenario_id=" + PAY.encode()

    response = client.post("/investigations", content=chunks(), headers={**csrf(client), "Content-Type": "application/x-www-form-urlencoded"})
    assert response.status_code == 411


@pytest.mark.parametrize("name,content,code", [
    ("app.exe", b"MZ\x90\x00binary", 415),
    ("app.txt", b"\x00\x01\x02\x03binary\x00", 422),
    ("app.txt", "caf\u00e9".encode("utf-16"), 422),
])
def test_unsafe_files_are_rejected(client, runner, name, content, code):
    register(client)
    files = {"log_file": (name, content, "application/octet-stream")}
    assert start(client, files=files, description="Checkout is timing out").status_code == code


# ---------- Quotas and global protection ----------


def test_guest_investigation_cap(client, runner, db):
    gid = guest(client)
    add_rows(db, GUEST_INVESTIGATION_LIMIT, guest_session_id=gid)
    response = start(client, scenario_id=PAY)
    assert response.status_code == 429 and "Register" in response.json()["detail"]


def test_user_daily_cap(client, runner, db, monkeypatch):
    register(client)
    monkeypatch.setattr(service.get_settings(), "user_daily_investigation_limit", 2)
    add_rows(db, 2, user_id=user_id(db))
    assert start(client, description="Checkout is timing out", log_text=UPLOAD_LOG).status_code == 429


def test_rows_older_than_24h_do_not_count_against_the_daily_cap(client, runner, db, monkeypatch):
    register(client)
    monkeypatch.setattr(service.get_settings(), "user_daily_investigation_limit", 1)
    db.add(Investigation(description="old", status=InvestigationStatus.COMPLETED, user_id=user_id(db),
                         created_at=datetime.now(UTC) - timedelta(hours=25)))
    db.commit()
    runner["llm"] = lambda: MockLLMClient([UPLOAD_LOG_ANALYSIS, KNOWLEDGE, UPLOAD_RESOLUTION])
    assert start(client, description="Checkout is timing out", log_text=UPLOAD_LOG).status_code == 202


def test_global_daily_cap_protects_the_shared_free_quota(client, runner, db, monkeypatch):
    register(client, email="other@example.com")
    add_rows(db, 3, user_id=user_id(db, "other@example.com"))
    client.post("/auth/logout", headers=csrf(client))
    monkeypatch.setattr(service.get_settings(), "global_daily_investigation_limit", 3)
    guest(client)
    response = start(client, scenario_id=PAY)
    assert response.status_code == 503 and "capacity" in response.json()["detail"]


def test_provider_rate_limit_cooldown_refuses_new_investigations(client, runner):
    guest(client)
    quota_guard.note_rate_limited(30)
    response = start(client, scenario_id=PAY)
    assert response.status_code == 503 and int(response.headers["Retry-After"]) > 0


def test_per_ip_rate_limit_on_creating_investigations(client, runner):
    guest(client)
    codes = [start(client, scenario_id="no-such-scenario").status_code for _ in range(6)]
    assert codes[:5] == [422] * 5 and codes[5] == 429


def test_missing_llm_configuration_fails_fast_without_creating_a_row(client, runner, db):
    guest(client)

    def unconfigured():
        raise LLMConfigError("GROQ_API_KEY is not configured.")

    runner["llm"] = unconfigured
    response = start(client, scenario_id=PAY)
    assert response.status_code == 503 and "GROQ" not in response.text
    assert db.scalars(select(Investigation)).all() == []


# ---------- Concurrency and status life cycle ----------


def test_only_one_investigation_runs_at_a_time(client, runner, db):
    guest(client)
    slots = service.get_slots()
    assert slots.try_acquire()  # simulate an investigation already running
    try:
        response = start(client, scenario_id=PAY)
        assert response.status_code == 503 and "busy" in response.json()["detail"]
        assert db.scalars(select(Investigation)).all() == []
    finally:
        slots.release()
    assert start(client, scenario_id=PAY).status_code == 202  # the slot is free again


def test_slot_is_released_when_the_request_is_refused_after_acquiring_it(client, runner, db):
    gid = guest(client)
    add_rows(db, GUEST_INVESTIGATION_LIMIT, guest_session_id=gid)
    assert start(client, scenario_id=PAY).status_code == 429
    assert service.get_slots().try_acquire()  # not leaked by the refused request
    service.get_slots().release()


def test_crashing_workflow_leaves_a_failed_status_and_frees_the_slot(client, runner, monkeypatch, caplog):
    guest(client)

    detail = "secret internal " + "detail"  # runtime data, not source code

    def crash(*args, **kwargs):
        raise RuntimeError(detail)

    monkeypatch.setattr(service, "run_investigation", crash)
    created = start(client, scenario_id=PAY).json()
    done = client.get(f"/investigations/{created['id']}").json()
    assert done["status"] == "failed" and "internal error" in done["error_message"]
    assert "secret internal detail" not in str(done)
    assert "RuntimeError" in caplog.text and "secret internal detail" not in caplog.text
    monkeypatch.undo()
    assert start(client, scenario_id=PAY).status_code == 202


def test_every_agent_failing_gives_a_truthful_failed_status(client, runner):
    guest(client)
    down = LLMUnavailableError("The LLM provider did not respond in time. Please try again.")
    runner["llm"] = lambda: payment_mock(log=down, knowledge=down, diagnostic=down, resolution=down, tool_steps=[down])
    created = start(client, scenario_id=PAY).json()
    done = client.get(f"/investigations/{created['id']}").json()
    assert done["status"] == "failed"
    assert "No agent could complete the investigation" in done["error_message"]
    assert done["report"]["agents"]  # the audit trail is still visible


def test_stale_running_rows_are_marked_failed_on_read(client, runner, db):
    gid = guest(client)
    stale = Investigation(description="stuck", status=InvestigationStatus.RUNNING, guest_session_id=gid,
                          created_at=datetime.now(UTC) - timedelta(hours=1))
    fresh = Investigation(description="in progress", status=InvestigationStatus.RUNNING, guest_session_id=gid)
    db.add_all([stale, fresh])
    db.commit()
    rows = {r["description"]: r for r in client.get("/investigations").json()}
    assert rows["stuck"]["status"] == "failed" and rows["stuck"]["error_message"] == STALE_MESSAGE
    assert rows["in progress"]["status"] == "running"


def test_a_late_result_never_overwrites_a_row_that_was_already_failed(runner, db, kb):
    row = Investigation(description="swept", status=InvestigationStatus.FAILED, error_message=STALE_MESSAGE,
                        guest_session_id="guest_x")
    db.add(row)
    db.commit()
    slots = InvestigationSlots(1)
    assert slots.try_acquire()
    deps = RunnerDeps(llm_factory=payment_mock, session_factory=runner["factory"], knowledge_base=lambda: kb,
                      mcp_factory=lambda: FakeMCP())
    execute_investigation(row.id, scenario_input(PAY), payment_mock(), deps, slots)  # a full, successful run
    db.expire_all()
    again = db.get(Investigation, row.id)
    assert again.status == InvestigationStatus.FAILED and again.error_message == STALE_MESSAGE
    assert slots.try_acquire()  # released even though nothing was saved


def test_graceful_shutdown_fails_only_this_process_running_investigations(db, engine):
    """Deploy/restart: our own unfinished investigations become FAILED with the restart message;
    a running row this process does not own (e.g. the other instance during a deploy) is left alone."""
    user = User(email="shutdown@example.com", password_hash="x")
    db.add(user)
    db.commit()
    ours = Investigation(user_id=user.id, description="ours", status=InvestigationStatus.RUNNING)
    other = Investigation(user_id=user.id, description="other instance", status=InvestigationStatus.RUNNING)
    done = Investigation(user_id=user.id, description="done", status=InvestigationStatus.COMPLETED, report={})
    db.add_all([ours, other, done])
    db.commit()
    service._in_progress.add(ours.id)
    service._in_progress.add(done.id)  # finished meanwhile: must not be touched
    try:
        assert service.fail_in_progress_on_shutdown(sessionmaker(bind=engine)) == 1
    finally:
        service._in_progress.clear()
    db.expire_all()
    assert db.get(Investigation, ours.id).status == InvestigationStatus.FAILED
    assert db.get(Investigation, ours.id).error_message == STALE_MESSAGE
    assert db.get(Investigation, other.id).status == InvestigationStatus.RUNNING
    assert db.get(Investigation, done.id).status == InvestigationStatus.COMPLETED


def test_every_llm_call_of_an_investigation_is_recorded_in_the_daily_ledger(runner, db, kb):
    from app.db.models import LLMUsage

    row = Investigation(description="ledger", status=InvestigationStatus.RUNNING, guest_session_id="guest_l")
    db.add(row)
    db.commit()
    slots = InvestigationSlots(1)
    assert slots.try_acquire()
    deps = RunnerDeps(llm_factory=payment_mock, session_factory=runner["factory"], knowledge_base=lambda: kb,
                      mcp_factory=lambda: FakeMCP())
    execute_investigation(row.id, scenario_input(PAY), payment_mock(), deps, slots)
    db.expire_all()
    report = db.get(Investigation, row.id).report
    entries = db.query(LLMUsage).filter(LLMUsage.investigation_id == row.id).all()
    assert len(entries) == report["usage"]["llm_calls"] >= 3  # one ledger row per LLM call
    assert sum(e.tokens for e in entries) >= report["usage"]["total_tokens"]

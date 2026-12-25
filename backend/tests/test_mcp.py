"""MCP diagnostics: tool functions, the real stdio subprocess, lifecycle and failures."""

import http.server
import json
import sys
import threading

import psutil
import pytest
from mcp.client.stdio import StdioServerParameters

from app.core.config import BACKEND_DIR
from app.fixtures import scenario_ids
from app.mcp_client import EXPECTED_TOOLS, MCPDiagnosticsClient, MCPUnavailableError, server_parameters
from app.mcp_server import tools
from tests.test_redaction import FAKE_PASSWORD

PAY = "payment-db-pool-exhaustion"


# ---------- Tool functions ----------


@pytest.mark.parametrize("scenario_id", scenario_ids())
def test_every_tool_returns_labelled_simulated_data_for_the_primary_service(scenario_id):
    service = tools.get_scenario(scenario_id).service
    for fn in (tools.check_api_health, tools.check_database_status, tools.get_system_metrics, tools.get_recent_errors):
        result = fn(scenario_id, service)
        assert result["data_source"] == "simulated" and result["note"] == tools.SIMULATED_NOTE
        assert result["scenario_id"] == scenario_id and result["service"] == service


def test_secondary_service_without_data_says_not_available():
    result = tools.check_api_health(PAY, "api-gateway")
    assert result["available"] is False and "No API health data" in result["reason"]


@pytest.mark.parametrize("scenario_id", ["../../.env", "payment-db-pool-exhaustion/../x", "", None, 5, "PAYMENT-DB-POOL-EXHAUSTION"])
def test_unknown_scenario_ids_are_refused(scenario_id):
    with pytest.raises(tools.ToolInputError, match="scenario_id"):
        tools.check_api_health(scenario_id, "payment-service")


@pytest.mark.parametrize("service", ["auth-service", "http://169.254.169.254", "payment-service; rm -rf /", "", None, ["payment-service"]])
def test_services_outside_the_scenario_are_refused(service):
    with pytest.raises(tools.ToolInputError, match="service"):
        tools.check_database_status(PAY, service)


@pytest.mark.parametrize("limit", [0, 21, -1, True, "5", 2.5])
def test_error_line_limit_is_bounded(limit):
    with pytest.raises(tools.ToolInputError, match="limit"):
        tools.get_recent_errors(PAY, "payment-service", limit)


def test_recent_errors_are_error_or_warn_lines_of_that_service_with_ids():
    result = tools.get_recent_errors(PAY, "payment-service", 5)
    assert 1 <= len(result["lines"]) <= 5
    assert all(line.startswith("[L") and ("ERROR" in line or "WARN" in line) and "payment-service" in line for line in result["lines"])


def test_recent_errors_are_redacted_and_truncated(monkeypatch):
    secret_line = f"2026-12-18T14:00:00Z ERROR payment-service db: connect failed password={FAKE_PASSWORD} " + "x" * 600
    monkeypatch.setattr(tools, "load_scenario_logs", lambda _sid: secret_line)
    line = tools.get_recent_errors(PAY, "payment-service", 1)["lines"][0]
    assert FAKE_PASSWORD not in line and "[REDACTED" in line
    assert len(line) <= tools.MAX_LINE_CHARS + len("[L1] ")


def test_output_is_size_limited():
    text = tools.limit_output({"data_source": "simulated", "blob": "a" * 10000})
    assert len(text) <= tools.MAX_OUTPUT_CHARS and json.loads(text)["truncated"] is True


# ---------- Live controlled-service check ----------


class _Handler(http.server.BaseHTTPRequestHandler):
    routes = {"/controlled-service/health": 200, "/controlled-service/orders": 500}

    def do_GET(self):  # noqa: N802
        code = self.routes.get(self.path, 404)
        if code == 302:
            self.send_response(302)
            self.send_header("Location", "http://169.254.169.254/latest/meta-data")
            self.end_headers()
            return
        self.send_response(code)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


@pytest.fixture
def live_server(monkeypatch):
    httpd = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setenv("CONTROLLED_SERVICE_URL", f"http://127.0.0.1:{httpd.server_port}")
    yield _Handler
    httpd.shutdown()
    _Handler.routes = {"/controlled-service/health": 200, "/controlled-service/orders": 500}


def test_live_check_is_labelled_live_and_reports_the_intentional_failure(live_server):
    result = tools.check_controlled_service()
    assert result["data_source"] == "live" and result["note"] == tools.LIVE_NOTE
    assert result["status"] == "degraded"
    assert result["checks"]["health"]["http_status"] == 200 and result["checks"]["orders"]["http_status"] == 500


def test_live_check_refuses_redirects(live_server):
    live_server.routes = {"/controlled-service/health": 302, "/controlled-service/orders": 302}
    result = tools.check_controlled_service()
    assert result["checks"]["health"]["http_status"] == 302 and result["status"] == "unreachable"


def test_live_check_unreachable(monkeypatch):
    monkeypatch.setenv("CONTROLLED_SERVICE_URL", "http://127.0.0.1:9")
    assert tools.check_controlled_service()["status"] == "unreachable"


def test_live_check_rejects_non_http_urls(monkeypatch):
    monkeypatch.setenv("CONTROLLED_SERVICE_URL", "file:///etc/passwd")
    with pytest.raises(tools.ToolInputError):
        tools.check_controlled_service()


def test_controlled_service_endpoints_fail_on_purpose(client):
    assert client.get("/controlled-service/health").status_code == 200
    assert client.get("/controlled-service/orders").status_code == 500


# ---------- Real stdio subprocess ----------


@pytest.fixture(scope="module")
def mcp():
    with MCPDiagnosticsClient() as client:
        yield client


def test_server_exposes_exactly_the_expected_read_only_tools(mcp):
    assert mcp.tools == EXPECTED_TOOLS


def test_tool_call_through_mcp_returns_labelled_json(mcp):
    outcome = mcp.call("check_database_status", {"scenario_id": PAY, "service": "payment-service"}, timeout=10)
    assert outcome.ok and outcome.data["data_source"] == "simulated"
    assert outcome.data["app_pool_in_use"] == outcome.data["app_pool_size"]


@pytest.mark.parametrize("arguments", [
    {"scenario_id": "../../.env", "service": "payment-service"},
    {"scenario_id": PAY, "service": "http://evil.example"},
])
def test_server_refuses_bad_arguments_even_if_the_backend_check_were_bypassed(mcp, arguments):
    outcome = mcp.call("check_api_health", arguments, timeout=10)
    assert not outcome.ok and "Refused" in outcome.error


def test_unknown_tool_is_an_error_result(mcp):
    outcome = mcp.call("delete_database", {}, timeout=10)
    assert not outcome.ok


def test_subprocess_environment_contains_no_secrets():
    names = set(server_parameters().env)
    assert names == {"PYTHONPATH", "CONTROLLED_SERVICE_URL"}
    params = StdioServerParameters(command=sys.executable, args=["-m", "tests.fake_mcp_server"], cwd=str(BACKEND_DIR),
                                   env={"PYTHONPATH": str(BACKEND_DIR)})
    with MCPDiagnosticsClient(params, expected_tools=set()) as client:
        env = set(client.call("env_names", {}, timeout=10).data)
    assert not env & {"GROQ_API_KEY", "SECRET_KEY", "DATABASE_URL", "POSTGRES_PASSWORD"}


def test_closing_the_client_terminates_the_subprocess():
    before = {p.pid for p in psutil.Process().children(recursive=True)}
    client = MCPDiagnosticsClient()
    with client:
        spawned = [p for p in psutil.Process().children(recursive=True) if p.pid not in before]
        assert spawned
    assert not client.running
    # On Windows the venv python.exe is a launcher that starts the real interpreter as a
    # grandchild; the tree is ended on close but a process can take a few ms to disappear.
    # Checking pid_exists() and then status() raced with that exit (a flaky NoSuchProcess).
    # wait_procs() treats "already gone" as exited and fails if anything is still alive.
    _, alive = psutil.wait_procs(spawned, timeout=5)
    assert not [p for p in alive if _is_running(p)], f"subprocess still running after close: {alive}"


def _is_running(proc: psutil.Process) -> bool:
    try:
        return proc.status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def test_startup_failure_raises_a_clear_error():
    bad = StdioServerParameters(command=sys.executable, args=["-c", "import sys; sys.exit(3)"])
    with pytest.raises(MCPUnavailableError):
        with MCPDiagnosticsClient(bad):
            pass


def test_missing_tools_are_detected():
    params = StdioServerParameters(command=sys.executable, args=["-m", "tests.fake_mcp_server"], cwd=str(BACKEND_DIR),
                                   env={"PYTHONPATH": str(BACKEND_DIR)})
    with pytest.raises(MCPUnavailableError, match="missing tools"):
        with MCPDiagnosticsClient(params):
            pass


@pytest.fixture
def fake():
    params = StdioServerParameters(command=sys.executable, args=["-m", "tests.fake_mcp_server"], cwd=str(BACKEND_DIR),
                                   env={"PYTHONPATH": str(BACKEND_DIR)})
    with MCPDiagnosticsClient(params, expected_tools=set()) as client:
        yield client


def test_slow_tool_times_out(fake):
    outcome = fake.call("slow", {"seconds": 10}, timeout=1)
    assert not outcome.ok and "timed out" in outcome.error


def test_oversized_and_malformed_outputs_are_rejected(fake):
    assert "size limit" in fake.call("huge", {}, timeout=10).error
    assert "malformed" in fake.call("not_json", {}, timeout=10).error


def test_server_crash_is_reported_not_raised(fake):
    outcome = fake.call("crash", {}, timeout=10)
    assert not outcome.ok
    again = fake.call("crash", {}, timeout=5)
    assert not again.ok and fake.broken


def test_only_one_subprocess_runs_at_a_time(monkeypatch):
    from app import mcp_client

    monkeypatch.setattr(mcp_client, "_slots", threading.BoundedSemaphore(mcp_client.MAX_CONCURRENT_SERVERS))
    monkeypatch.setattr(mcp_client, "SLOT_WAIT_SECONDS", 0.5)
    with MCPDiagnosticsClient():
        with pytest.raises(MCPUnavailableError, match="busy"):
            with MCPDiagnosticsClient():
                pass
    with MCPDiagnosticsClient() as again:  # the slot is released after close
        assert again.running


def test_slot_is_released_after_startup_failure(monkeypatch):
    from app import mcp_client

    monkeypatch.setattr(mcp_client, "_slots", threading.BoundedSemaphore(1))
    monkeypatch.setattr(mcp_client, "SLOT_WAIT_SECONDS", 0.5)
    bad = StdioServerParameters(command=sys.executable, args=["-c", "import sys; sys.exit(3)"])
    with pytest.raises(MCPUnavailableError):
        with MCPDiagnosticsClient(bad):
            pass
    with MCPDiagnosticsClient() as client:
        assert client.running

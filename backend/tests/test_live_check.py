"""GET /demo/live-check: the one LIVE diagnostic, run through the real MCP subprocess outside any investigation."""

import http.server
import threading

import pytest

from app.api.routes import demo
from app.core.config import get_settings
from app.mcp_client import MCPUnavailableError
from app.services import investigations as service
from tests.test_investigations_api import guest


class _Controlled(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response({"/controlled-service/health": 200, "/controlled-service/orders": 500}.get(self.path, 404))
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


@pytest.fixture
def controlled(monkeypatch):
    httpd = http.server.HTTPServer(("127.0.0.1", 0), _Controlled)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setattr(get_settings(), "controlled_service_url", f"http://127.0.0.1:{httpd.server_port}")
    yield
    httpd.shutdown()


@pytest.fixture(autouse=True)
def fresh_slots(monkeypatch):
    monkeypatch.setattr(service, "_slots", None)


def test_requires_a_session(client):
    assert client.get("/demo/live-check").status_code == 401


def test_real_mcp_live_check_is_labelled_live(client, controlled):
    guest(client)
    body = client.get("/demo/live-check").json()
    assert body["data_source"] == "live" and body["status"] == "degraded"
    assert body["checks"]["health"]["http_status"] == 200 and body["checks"]["orders"]["http_status"] == 500


def test_busy_slot_returns_503_with_retry_after(client):
    guest(client)
    slots = service.get_slots()
    assert slots.try_acquire()
    try:
        response = client.get("/demo/live-check")
        assert response.status_code == 503 and response.headers["retry-after"] == "30"
    finally:
        slots.release()


def test_mcp_failure_is_a_clean_503_and_frees_the_slot(client, monkeypatch):
    class Broken:
        def __enter__(self):
            raise MCPUnavailableError("boom")

        def __exit__(self, *a):
            pass

    monkeypatch.setattr(demo, "MCPDiagnosticsClient", Broken)
    guest(client)
    assert client.get("/demo/live-check").status_code == 503
    assert service.get_slots().try_acquire()  # released despite the failure
    service.get_slots().release()

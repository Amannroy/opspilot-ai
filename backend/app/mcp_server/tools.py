"""The four READ-ONLY diagnostic tools, as plain functions (the MCP server wraps them).

Evidence labels (every result has `data_source`):
- "simulated": read from the fictional ShopKart scenario fixtures. NOT collected from any
  real system. Useful to demonstrate the investigation flow, never real production evidence.
- "live": a real HTTP health check of OpsPilot's own controlled test service (a demo endpoint
  that fails on purpose). Real, but it is OpsPilot's demo service, not the user's system.

Safety rules enforced here (the backend also checks them before calling, defence in depth):
- every tool takes an allowlisted scenario ID and a service from THAT scenario: no URLs,
  hostnames, file paths, shell commands or SQL are accepted anywhere;
- nothing is written, restarted or changed: the tools only read fixtures or send one GET
  request to a fixed, operator-configured URL;
- outputs are size-limited and log lines are redacted.

This module must stay lightweight: the MCP subprocess imports it, and it must not load
app settings (it never receives the API key, session secret or database URL).
"""

import json
import os
import time
import urllib.error
import urllib.request

from app.fixtures import get_scenario, load_scenario_logs, load_scenario_metrics, scenario_ids
from app.safety.redaction import redact

TOOL_NAMES = ("check_api_health", "check_database_status", "get_system_metrics", "get_recent_errors")
CONTROLLED_SERVICE = "controlled-test-api"
SIMULATED_NOTE = "SIMULATED fictional ShopKart demo data. Not collected from any real system."
LIVE_NOTE = "LIVE check of OpsPilot's own controlled demo service (fails on purpose). Not the user's system."
MAX_OUTPUT_CHARS = 3000
MAX_ERROR_LINES = 20
MAX_LINE_CHARS = 300
LIVE_TIMEOUT_SECONDS = 3.0


class ToolInputError(ValueError):
    """The request was refused before reading any data."""


def allowed_services(scenario_id: str) -> tuple[str, ...]:
    scenario = get_scenario(scenario_id)
    return tuple(dict.fromkeys([scenario.service, *scenario.affected_services]))


def _check(scenario_id: object, service: object) -> None:
    if not isinstance(scenario_id, str) or scenario_id not in scenario_ids():
        raise ToolInputError("Unknown or unauthorised scenario_id")
    if not isinstance(service, str) or service not in allowed_services(scenario_id):
        raise ToolInputError("service is not part of this scenario")


def _simulated(scenario_id: str, service: str, **data: object) -> dict:
    return {"data_source": "simulated", "note": SIMULATED_NOTE, "scenario_id": scenario_id, "service": service, **data}


def _not_available(scenario_id: str, service: str, what: str) -> dict:
    return _simulated(scenario_id, service, available=False, reason=f"No {what} is recorded for {service} in this scenario.")


def limit_output(result: dict) -> str:
    """Serialise a result as JSON, never longer than MAX_OUTPUT_CHARS."""
    text = json.dumps(result, ensure_ascii=False)
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    return json.dumps({"data_source": result.get("data_source"), "truncated": True, "partial": text[: MAX_OUTPUT_CHARS - 120]})


# ---------- Tools ----------


def check_api_health(scenario_id: str, service: str) -> dict:
    _check(scenario_id, service)
    metrics = load_scenario_metrics(scenario_id)
    if service != metrics.service:
        return _not_available(scenario_id, service, "API health data")
    return _simulated(scenario_id, service, available=True, **metrics.api_health.model_dump())


def check_database_status(scenario_id: str, service: str) -> dict:
    _check(scenario_id, service)
    metrics = load_scenario_metrics(scenario_id)
    db = metrics.database
    if service not in (metrics.service, db.name):
        return _not_available(scenario_id, service, "database status")
    data = db.model_dump()
    data["top_slow_queries"] = data["top_slow_queries"][:3]
    return _simulated(scenario_id, service, available=True, used_by=metrics.service, **data)


def get_system_metrics(scenario_id: str, service: str) -> dict:
    _check(scenario_id, service)
    metrics = load_scenario_metrics(scenario_id)
    if service != metrics.service:
        return _not_available(scenario_id, service, "system metrics")
    return _simulated(scenario_id, service, available=True, interval="5 minutes", **metrics.system.model_dump())


def get_recent_errors(scenario_id: str, service: str, limit: int = 10) -> dict:
    _check(scenario_id, service)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_ERROR_LINES:
        raise ToolInputError(f"limit must be an integer from 1 to {MAX_ERROR_LINES}")
    matches: list[str] = []
    for number, line in enumerate(load_scenario_logs(scenario_id).splitlines(), start=1):
        parts = line.split()
        if len(parts) >= 3 and parts[1] in ("ERROR", "WARN") and parts[2] == service:
            matches.append(f"[L{number}] {redact(line).text[:MAX_LINE_CHARS]}")
    recent = matches[-limit:]
    return _simulated(scenario_id, service, available=bool(recent), total_matching=len(matches), lines=recent)


def check_controlled_service() -> dict:
    """LIVE health check of OpsPilot's controlled test API (fixed URL from the operator's config).

    The URL is never chosen by the model or the user. Redirects are refused so the request
    cannot be bounced to another host.
    """
    base = os.environ.get("CONTROLLED_SERVICE_URL", "http://127.0.0.1:8000").rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise ToolInputError("controlled service URL is misconfigured")

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):  # noqa: ANN002, ANN003
            return None

    opener = urllib.request.build_opener(_NoRedirect)
    checks = {}
    for name, path in (("health", "/controlled-service/health"), ("orders", "/controlled-service/orders")):
        started = time.perf_counter()
        try:
            with opener.open(base + path, timeout=LIVE_TIMEOUT_SECONDS) as response:
                status = response.status
        except urllib.error.HTTPError as error:
            status = error.code
        except (urllib.error.URLError, TimeoutError, OSError):
            status = None
        checks[name] = {"path": path, "http_status": status, "latency_ms": round((time.perf_counter() - started) * 1000)}
    reachable = checks["health"]["http_status"] == 200
    healthy = reachable and checks["orders"]["http_status"] == 200
    return {
        "data_source": "live",
        "note": LIVE_NOTE,
        "service": CONTROLLED_SERVICE,
        "status": "healthy" if healthy else ("degraded" if reachable else "unreachable"),
        "checks": checks,
    }

"""Load and validate the ShopKart demo fixtures from backend/data/.

Every fixture is SYNTHETIC and labelled `data_source: "simulated"`. Later, results from
the controlled test service will be labelled "live", so the UI and the AI report can
always tell users which evidence is simulated and which was really collected.

Scenario evaluation answers (expected.json) are deliberately NOT loaded here: this
module feeds the agents, and the agents must never see the answer key.
"""

import json
import os
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

# OPSPILOT_DATA_DIR exists only so tests/evaluation can point the MCP subprocess at a
# copy of the fixtures (e.g. with a poisoned log). It is never set in production.
DATA_DIR = Path(os.environ.get("OPSPILOT_DATA_DIR") or Path(__file__).resolve().parents[1] / "data")
SCENARIOS_DIR = DATA_DIR / "scenarios"
RUNBOOKS_DIR = DATA_DIR / "runbooks"

# "simulated" = synthetic fixture data; "live" = collected from the controlled test service.
DataSource = Literal["simulated", "live"]


# ---------- Typed fixture models ----------


class Scenario(BaseModel):
    id: str
    title: str
    service: str
    affected_services: list[str]
    description: str
    started_at: datetime
    data_source: Literal["simulated"]


class ApiHealth(BaseModel):
    endpoint: str
    status: Literal["healthy", "degraded", "down"]
    http_status: int
    latency_ms: int
    error_rate_percent: float


class SlowQuery(BaseModel):
    statement: str
    avg_ms: int
    calls_last_15m: int
    plan: str


class DatabaseStatus(BaseModel):
    name: str
    status: Literal["healthy", "degraded", "down"]
    server_active_connections: int
    server_max_connections: int
    idle_in_transaction: int
    longest_transaction_seconds: int
    app_pool_size: int
    app_pool_in_use: int
    app_pool_waiting: int
    avg_query_ms: int
    slow_queries_last_15m: int
    top_slow_queries: list[SlowQuery] = Field(default_factory=list)


class SystemMetrics(BaseModel):
    timestamps: list[str]
    cpu_percent: list[float]
    memory_percent: list[float]
    p95_latency_ms: list[float]
    error_rate_percent: list[float]
    requests_per_minute: list[float]


class ScenarioMetrics(BaseModel):
    data_source: Literal["simulated"]
    scenario_id: str
    service: str
    api_health: ApiHealth
    database: DatabaseStatus
    system: SystemMetrics


class Runbook(BaseModel):
    id: str
    title: str
    services: list[str]
    owner_team: str
    last_reviewed: str
    content: str  # markdown body without the metadata header
    source_file: str


# ---------- Scenarios ----------


@lru_cache
def scenario_ids() -> tuple[str, ...]:
    """The allowlist of scenario IDs = the folder names that exist on disk."""
    return tuple(sorted(p.name for p in SCENARIOS_DIR.iterdir() if p.is_dir()))


def _scenario_dir(scenario_id: str) -> Path:
    # Only exact matches from the allowlist are accepted. This blocks path tricks
    # such as "../../.env" — an important habit before the MCP tools use scenario IDs.
    if scenario_id not in scenario_ids():
        raise KeyError(f"Unknown scenario id: {scenario_id!r}")
    return SCENARIOS_DIR / scenario_id


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def get_scenario(scenario_id: str) -> Scenario:
    return Scenario.model_validate(_read_json(_scenario_dir(scenario_id) / "scenario.json"))


def list_scenarios() -> list[Scenario]:
    return [get_scenario(sid) for sid in scenario_ids()]


def load_scenario_logs(scenario_id: str) -> str:
    return (_scenario_dir(scenario_id) / "logs.txt").read_text(encoding="utf-8")


def load_scenario_metrics(scenario_id: str) -> ScenarioMetrics:
    return ScenarioMetrics.model_validate(_read_json(_scenario_dir(scenario_id) / "metrics.json"))


# ---------- Runbooks ----------


def _parse_runbook(path: Path) -> Runbook:
    """Split the simple `key: value` header (between --- lines) from the markdown body."""
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")  # tolerate Windows line endings
    _, header, body = text.split("---\n", 2)
    meta = dict(line.split(":", 1) for line in header.strip().splitlines())
    meta = {k.strip(): v.strip() for k, v in meta.items()}
    return Runbook(
        id=meta["id"],
        title=meta["title"],
        services=[s.strip() for s in meta["services"].split(",")],
        owner_team=meta["owner_team"],
        last_reviewed=meta["last_reviewed"],
        content=body.strip(),
        source_file=path.name,
    )


def load_runbook_file(path: Path) -> Runbook:
    """Parse one runbook file (used for evaluation fixtures outside data/runbooks/)."""
    return _parse_runbook(path)


def list_runbooks() -> list[Runbook]:
    return [_parse_runbook(p) for p in sorted(RUNBOOKS_DIR.glob("*.md"))]


# ---------- Company ----------


def load_company() -> dict:
    return _read_json(DATA_DIR / "shopkart.json")

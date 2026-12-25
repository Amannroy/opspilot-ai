"""OpsPilot diagnostics MCP server (official MCP Python SDK, stdio transport).

The backend starts this as a SUBPROCESS and talks to it over stdin/stdout:
    python -m app.mcp_server.server

It exposes only the read-only tools from tools.py. It receives a minimal environment
(no API key, session secret or database URL) and holds no state between calls.
"""

from collections.abc import Callable

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from app.mcp_server import tools

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


def _run(fn: Callable[..., dict], *args: object) -> str:
    """Run a tool; refused inputs become a clean MCP error result (no traceback, no data read)."""
    try:
        return tools.limit_output(fn(*args))
    except tools.ToolInputError as error:
        raise ToolError(f"Refused: {error}") from None


server = MCPServer(
    "opspilot-diagnostics",
    instructions="Read-only diagnostic tools for fictional ShopKart demo scenarios. Results are labelled simulated or live.",
)


@server.tool(annotations=READ_ONLY, description="API health (status, HTTP code, latency, error rate) of a service in a demo scenario.")
def check_api_health(scenario_id: str, service: str) -> str:
    return _run(tools.check_api_health, scenario_id, service)


@server.tool(annotations=READ_ONLY, description="Database and connection-pool status for a service in a demo scenario.")
def check_database_status(scenario_id: str, service: str) -> str:
    return _run(tools.check_database_status, scenario_id, service)


@server.tool(annotations=READ_ONLY, description="CPU, memory, latency, error-rate and traffic time series for a service in a demo scenario.")
def get_system_metrics(scenario_id: str, service: str) -> str:
    return _run(tools.get_system_metrics, scenario_id, service)


@server.tool(annotations=READ_ONLY, description="Most recent ERROR/WARN log lines of a service in a demo scenario (redacted).")
def get_recent_errors(scenario_id: str, service: str, limit: int = 10) -> str:
    return _run(tools.get_recent_errors, scenario_id, service, limit)


@server.tool(
    annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True),
    description="LIVE health check of OpsPilot's own controlled test service (fixed URL, fails on purpose).",
)
def check_controlled_service() -> str:
    return _run(tools.check_controlled_service)


if __name__ == "__main__":
    server.run("stdio")

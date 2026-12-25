"""MCP client: starts the diagnostics server as a stdio subprocess and calls its tools.

Lifecycle (one subprocess per investigation, closed when the investigation ends):

    with MCPDiagnosticsClient() as mcp:          # spawn subprocess, handshake, verify tool list
        outcome = mcp.call("check_api_health", {...}, timeout=5)
    # leaving the block closes the session and terminates the subprocess

Why a background thread: the backend is synchronous, while the MCP SDK is async (anyio).
A dedicated thread runs ONE asyncio task that owns the whole MCP session (anyio requires
a session to be opened and closed in the same task); the backend sends it requests
through a queue and waits for each answer with a timeout.

The subprocess gets a minimal environment: the SDK's safe defaults (PATH etc.) plus
PYTHONPATH and the controlled-service URL. No API key, session secret or database URL.
"""

import asyncio
import concurrent.futures
import json
import sys
import threading
import time
from dataclasses import dataclass, field

import anyio
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

from app.core.config import BACKEND_DIR, get_settings
from app.mcp_server.tools import MAX_OUTPUT_CHARS

STARTUP_TIMEOUT_SECONDS = 20.0
# Each subprocess costs ~77 MB. On a 512 MB free instance only ONE may run at a time;
# a second investigation waits briefly for the slot, then fails with a clear message.
MAX_CONCURRENT_SERVERS = 1
SLOT_WAIT_SECONDS = 30.0
_slots = threading.BoundedSemaphore(MAX_CONCURRENT_SERVERS)
EXPECTED_TOOLS = {"check_api_health", "check_database_status", "get_system_metrics", "get_recent_errors", "check_controlled_service"}


class MCPUnavailableError(RuntimeError):
    """The diagnostics server could not be started or stopped responding."""


@dataclass
class ToolOutcome:
    ok: bool
    data: dict | None = None  # parsed JSON result when ok
    error: str | None = None  # safe, short message when not ok
    elapsed_ms: float = 0.0
    raw_chars: int = 0


@dataclass
class _Request:
    name: str
    arguments: dict
    timeout: float
    future: concurrent.futures.Future = field(default_factory=concurrent.futures.Future)


def server_parameters() -> StdioServerParameters:
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.mcp_server.server"],
        cwd=str(BACKEND_DIR),
        env={"PYTHONPATH": str(BACKEND_DIR), "CONTROLLED_SERVICE_URL": get_settings().controlled_service_url},
    )


class MCPDiagnosticsClient:
    def __init__(self, params: StdioServerParameters | None = None, expected_tools: set[str] = EXPECTED_TOOLS) -> None:
        self._params = params or server_parameters()
        self._expected_tools = expected_tools
        self._ready: concurrent.futures.Future = concurrent.futures.Future()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queue: asyncio.Queue | None = None
        self._thread: threading.Thread | None = None
        self.tools: set[str] = set()
        self.broken = False
        self._has_slot = False

    # ----- lifecycle -----

    def __enter__(self) -> "MCPDiagnosticsClient":
        if not _slots.acquire(timeout=SLOT_WAIT_SECONDS):
            raise MCPUnavailableError("The diagnostics tools are busy with another investigation. Please try again shortly.")
        self._has_slot = True
        self._thread = threading.Thread(target=lambda: asyncio.run(self._main()), name="mcp-client", daemon=True)
        self._thread.start()
        try:
            self.tools = self._ready.result(timeout=STARTUP_TIMEOUT_SECONDS)
        except Exception as error:
            self.close()
            raise MCPUnavailableError("The diagnostics tool server could not be started.") from error
        missing = self._expected_tools - self.tools
        if missing:
            self.close()
            raise MCPUnavailableError(f"The diagnostics tool server is missing tools: {sorted(missing)}")
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        if self._loop and self._queue and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._queue.put_nowait, None)  # ask the session task to finish
        if self._thread:
            self._thread.join(timeout=10)
        if self._has_slot:
            self._has_slot = False
            _slots.release()

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    async def _main(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._queue = asyncio.Queue()
        try:
            async with Client(self._params) as client:
                listed = await client.list_tools()
                self._ready.set_result({t.name for t in listed.tools})
                while (request := await self._queue.get()) is not None:
                    await self._serve(client, request)
        except BaseException as error:  # noqa: BLE001 - report every failure to the waiting caller
            self.broken = True
            if not self._ready.done():
                self._ready.set_exception(error)
            while self._queue and not self._queue.empty():  # fail anything still waiting
                pending = self._queue.get_nowait()
                if pending is not None and not pending.future.done():
                    pending.future.set_result(ToolOutcome(ok=False, error="diagnostics server stopped"))

    async def _serve(self, client: Client, request: _Request) -> None:
        started = time.perf_counter()
        try:
            with anyio.fail_after(request.timeout):
                result = await client.call_tool(request.name, request.arguments)
            text = "".join(getattr(block, "text", "") for block in result.content)
            elapsed = round((time.perf_counter() - started) * 1000, 1)
            if result.is_error:
                outcome = ToolOutcome(ok=False, error=_short(text) or "tool reported an error", elapsed_ms=elapsed)
            elif len(text) > MAX_OUTPUT_CHARS + 200:  # defence in depth: the server already limits output
                outcome = ToolOutcome(ok=False, error="tool output exceeded the size limit", elapsed_ms=elapsed, raw_chars=len(text))
            else:
                outcome = ToolOutcome(ok=True, data=json.loads(text), elapsed_ms=elapsed, raw_chars=len(text))
        except TimeoutError:
            outcome = ToolOutcome(ok=False, error=f"tool timed out after {request.timeout:.0f}s",
                                  elapsed_ms=round((time.perf_counter() - started) * 1000, 1))
        except (json.JSONDecodeError, ValueError):
            outcome = ToolOutcome(ok=False, error="tool returned malformed output")
        except Exception:  # noqa: BLE001 - MCP/transport failure: report safely, never crash the agent
            self.broken = True
            outcome = ToolOutcome(ok=False, error="diagnostics server error")
        request.future.set_result(outcome)

    # ----- calls -----

    def call(self, name: str, arguments: dict, timeout: float) -> ToolOutcome:
        """Call one tool (arguments must already be validated by the caller)."""
        if not self.running or self._loop is None or self._queue is None:
            return ToolOutcome(ok=False, error="diagnostics server is not running")
        request = _Request(name=name, arguments=arguments, timeout=timeout)
        self._loop.call_soon_threadsafe(self._queue.put_nowait, request)
        try:
            return request.future.result(timeout=timeout + 2)
        except concurrent.futures.TimeoutError:
            return ToolOutcome(ok=False, error=f"tool timed out after {timeout:.0f}s")


def _short(text: str, limit: int = 200) -> str:
    return " ".join(text.split())[:limit]

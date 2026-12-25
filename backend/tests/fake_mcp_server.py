"""A misbehaving MCP server for client lifecycle tests (slow tool, crashing tool, huge output)."""

import os
import time

from mcp.server.mcpserver import MCPServer

server = MCPServer("fake")


@server.tool()
def slow(seconds: float = 10.0) -> str:
    time.sleep(seconds)
    return "{}"


@server.tool()
def crash() -> str:
    os._exit(1)


@server.tool()
def huge() -> str:
    return '{"x": "' + "a" * 20000 + '"}'


@server.tool()
def not_json() -> str:
    return "this is not json"


@server.tool()
def env_names() -> str:
    import json

    return json.dumps(sorted(os.environ))


if __name__ == "__main__":
    server.run("stdio")

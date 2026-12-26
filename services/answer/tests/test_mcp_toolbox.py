"""Talks to a real MCP server, started inside the test."""

import json
import socket
import threading
import time

import pytest
import uvicorn
from answer.mcp_toolbox import McpToolbox
from mcp.server.fastmcp import FastMCP


@pytest.fixture(scope="module")
def server_url():
    server = FastMCP("test", stateless_http=True, json_response=True)

    @server.tool()
    def add(a: int, b: int) -> dict:
        """Add two numbers."""
        return {"sum": a + b}

    @server.tool()
    def broken() -> dict:
        raise ValueError("no luck")

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = uvicorn.Config(server.streamable_http_app(), port=port, log_level="warning")
    running = uvicorn.Server(config)
    thread = threading.Thread(target=running.run)
    thread.start()
    deadline = time.monotonic() + 10
    while not running.started and time.monotonic() < deadline:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    running.should_exit = True
    thread.join(timeout=10)


def test_tools_are_discovered_and_called(server_url):
    toolbox = McpToolbox([server_url])
    assert [tool.name for tool in toolbox.tools] == ["add", "broken"]
    assert toolbox.tools[0].description == "Add two numbers."
    assert set(toolbox.tools[0].input_schema["properties"]) == {"a", "b"}
    assert json.loads(toolbox.call("add", {"a": 2, "b": 3})) == {"sum": 5}
    assert toolbox.used == ["add"]


@pytest.mark.parametrize(
    ("name", "arguments"), [("broken", {}), ("add", {"a": "x"}), ("missing", {})]
)
def test_failures_become_text(server_url, name, arguments):
    toolbox = McpToolbox([server_url])
    assert toolbox.call(name, arguments).startswith("Error")
    assert toolbox.used == []


def test_a_server_that_is_down_does_not_hide_the_others(server_url):
    toolbox = McpToolbox(["http://127.0.0.1:9/mcp", server_url])
    assert [tool.name for tool in toolbox.tools] == ["add", "broken"]

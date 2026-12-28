"""Toolbox that gets its tools from MCP servers.

It asks each server which tools it has. Adding a tool therefore needs a new
address in MCP_SERVER_URLS, but no new code here.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from answer.tools import Tool

TIMEOUT_SECONDS = 10
log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def _connect(url: str) -> AsyncIterator[ClientSession]:
    async with (
        asyncio.timeout(TIMEOUT_SECONDS),
        streamable_http_client(url) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        yield session


async def _list_tools(url: str) -> list[Tool]:
    """Return a server's tools, or none if it is down: answers from the course
    documents must keep working without it."""
    try:
        async with _connect(url) as session:
            found = (await session.list_tools()).tools
    except Exception as error:  # connection problems arrive as exception groups
        log.warning("No tools from %s: %s", url, type(error).__name__)
        return []
    return [
        Tool(name=tool.name, description=tool.description or "", input_schema=tool.inputSchema)
        for tool in found
    ]


async def _call_tool(url: str, name: str, arguments: dict[str, Any]) -> tuple[bool, str]:
    async with _connect(url) as session:
        result = await session.call_tool(name, arguments)
    text = "\n".join(part.text for part in result.content if part.type == "text")
    return not result.isError, text


class McpToolbox:
    def __init__(self, urls: list[str]) -> None:
        self.tools: list[Tool] = []
        self.used: list[str] = []
        self._url_of: dict[str, str] = {}
        for url, tools in zip(urls, asyncio.run(self._list_all(urls)), strict=True):
            for tool in tools:
                if tool.name in self._url_of:
                    log.warning("Ignoring a second tool named %s from %s", tool.name, url)
                    continue
                self._url_of[tool.name] = url
                self.tools.append(tool)

    @staticmethod
    async def _list_all(urls: list[str]) -> list[list[Tool]]:
        return await asyncio.gather(*map(_list_tools, urls))

    def call(self, name: str, arguments: dict[str, Any]) -> str:
        url = self._url_of.get(name)
        if url is None:
            return f"Error: there is no tool named {name}"
        try:
            succeeded, text = asyncio.run(_call_tool(url, name, arguments))
        except Exception as error:
            log.warning("Tool %s failed: %s", name, type(error).__name__)
            return f"Error: {name} is not responding"
        if not succeeded:
            return f"Error: {text}"
        if name not in self.used:
            self.used.append(name)
        return text

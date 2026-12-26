"""The running services offer exactly what contracts/ promises."""

import asyncio

import httpx
import pytest
from conftest import NAMES
from contract import describe_api, tools_in_contract
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


@pytest.mark.parametrize("name", NAMES)
def test_service_matches_its_openapi_contract(api, name):
    service = getattr(api, name)
    built = describe_api(httpx.get(f"{service.url}/openapi.json").json())
    agreed = describe_api(service.contract)
    assert built.keys() == agreed.keys()
    for operation in agreed:
        assert built[operation] == agreed[operation], operation


def test_mcp_servers_offer_the_agreed_tools():
    async def list_tools(url):
        async with streamable_http_client(url) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return (await session.list_tools()).tools

    found = {}
    for url in ("http://mcp-calendar:8011/mcp", "http://mcp-course-files:8012/mcp"):
        for tool in asyncio.run(list_tools(url)):
            found[tool.name] = sorted(tool.inputSchema["properties"])
    assert found == tools_in_contract()

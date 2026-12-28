"""MCP server for course dates. Contract: contracts/mcp-tools.md

The events in events.json are made up. Edit that file to change them.
"""

import json
from datetime import date
from pathlib import Path
from typing import Literal

from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

EVENTS = json.loads(Path(__file__).with_name("events.json").read_text(encoding="utf-8"))

server = FastMCP(
    "Course calendar", host="0.0.0.0", port=8011, stateless_http=True, json_response=True
)


@server.tool()
def get_events(
    from_date: date | None = None,
    to_date: date | None = None,
    kind: Literal["exam", "assignment", "lecture"] | None = None,
) -> dict:
    """List course events (exams, assignment deadlines, lectures) in date order.

    from_date defaults to today. Leave out to_date for no end, and kind for all kinds.
    """
    start = from_date or date.today()
    events = [
        event
        for event in EVENTS
        if start <= date.fromisoformat(event["date"])
        and (to_date is None or date.fromisoformat(event["date"]) <= to_date)
        and kind in (None, event["kind"])
    ]
    return {"events": sorted(events, key=lambda event: event["date"])}


@server.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


if __name__ == "__main__":
    server.run(transport="streamable-http")

"""MCP server for course files. Contract: contracts/mcp-tools.md

It keeps no data. It asks Ingestion, so the list is always up to date.
"""

import os

import httpx
from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

server = FastMCP(
    "Course files", host="0.0.0.0", port=8012, stateless_http=True, json_response=True
)


def fetch_documents() -> list[dict]:
    response = httpx.get(
        f"{os.environ['INGESTION_URL']}/documents",
        params={"status": "ready"},
        headers={"X-Internal-Key": os.environ["INTERNAL_KEY"]},
        timeout=10,
    )
    response.raise_for_status()
    return response.json()


@server.tool()
def list_files(topic: str | None = None) -> dict:
    """List the course files that can be searched, with their topic and page count.

    Give a topic to list only the files whose topic contains it.
    """
    wanted = (topic or "").strip().lower()
    return {
        "files": [
            {
                "document_id": document["id"],
                "file_name": document["file_name"],
                "topic": document["topic"],
                "pages": document["pages"],
            }
            for document in fetch_documents()
            if wanted in document["topic"].lower()
        ]
    }


@server.custom_route("/health", methods=["GET"])
async def health(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


if __name__ == "__main__":
    server.run(transport="streamable-http")

"""Connects a service to PostgreSQL, and reports clearly when that fails."""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg import OperationalError
from psycopg_pool import ConnectionPool

WAIT_SECONDS = 4
log = logging.getLogger("uvicorn.error")


def open_pool(url: str, wait_seconds: float = WAIT_SECONDS) -> ConnectionPool:
    return ConnectionPool(
        url,
        min_size=1,
        max_size=5,
        open=True,
        timeout=wait_seconds,  # then give up, so users get an answer quickly
        check=ConnectionPool.check_connection,  # replaces connections a restart broke
    )


def report_database_errors(app: FastAPI) -> None:
    """Answer 503 with a clear message, instead of an unexplained 500."""

    @app.exception_handler(OperationalError)
    def database_unavailable(_: Request, error: OperationalError) -> JSONResponse:
        log.error("Database error: %s", type(error).__name__)
        return JSONResponse({"detail": "The database is not responding"}, status_code=503)

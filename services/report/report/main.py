"""HTTP interface of Report. Contract: contracts/openapi/report.yaml"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from functools import lru_cache
from typing import Annotated, Literal

from common.auth import current_instructor
from common.database import open_pool, report_database_errors
from common.events import EventConsumer
from fastapi import Depends, FastAPI, HTTPException, Query, Response

from report.export import to_pdf, to_xlsx
from report.repository import Filters, ReportRepository, UsageReport

FORMATS = {
    "pdf": (to_pdf, "application/pdf"),
    "xlsx": (to_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
}


@lru_cache
def get_repository() -> ReportRepository:
    pool = open_pool(os.environ["DATABASE_URL"])
    return ReportRepository(pool, os.environ.get("REPORT_TIMEZONE", "UTC"))


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    repository = get_repository()
    repository.prepare()
    consumer = EventConsumer(
        os.environ["REDIS_URL"],
        "report",
        {
            "question.answered": repository.save_question,
            "answer.rated": repository.save_rating,
        },
    )
    consumer.start()
    yield
    consumer.stop()


def read_filters(
    first_day: Annotated[date | None, Query(alias="from")] = None,
    last_day: Annotated[date | None, Query(alias="to")] = None,
    topic: str | None = None,
) -> Filters:
    if first_day and last_day and first_day > last_day:
        raise HTTPException(422, "The first day is after the last day")
    return Filters(first_day=first_day, last_day=last_day, topic=topic)


app = FastAPI(title="Report", version="1.0.0", lifespan=lifespan)
report_database_errors(app)
RepositoryDep = Annotated[ReportRepository, Depends(get_repository)]
FiltersDep = Annotated[Filters, Depends(read_filters)]
instructor_only = [Depends(current_instructor)]


@app.get("/health", include_in_schema=False)
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/reports/usage", dependencies=instructor_only)
def get_usage_report(repository: RepositoryDep, filters: FiltersDep) -> UsageReport:
    return repository.usage(filters)


@app.get("/reports/usage/export", dependencies=instructor_only, response_class=Response)
def export_usage_report(
    repository: RepositoryDep, filters: FiltersDep, format: Literal["pdf", "xlsx"]
) -> Response:
    convert, media_type = FORMATS[format]
    return Response(
        convert(repository.usage(filters), filters),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="usage-report.{format}"'},
    )

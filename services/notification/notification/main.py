"""HTTP interface of Notification. Contract: contracts/openapi/notification.yaml"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Annotated
from uuid import UUID

from common.auth import CurrentUser
from common.database import open_pool, report_database_errors
from common.events import EventConsumer
from fastapi import Depends, FastAPI, HTTPException

from notification.alerts import create_handlers
from notification.repository import Notification, NotificationRepository


@lru_cache
def get_repository() -> NotificationRepository:
    pool = open_pool(os.environ["DATABASE_URL"])
    return NotificationRepository(pool)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    repository = get_repository()
    repository.prepare()
    consumer = EventConsumer(
        os.environ["REDIS_URL"], "notification", create_handlers(repository)
    )
    consumer.start()
    yield
    consumer.stop()


app = FastAPI(title="Notification", version="1.0.0", lifespan=lifespan)
report_database_errors(app)
RepositoryDep = Annotated[NotificationRepository, Depends(get_repository)]


@app.get("/health", include_in_schema=False)
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/notifications")
def list_notifications(
    user: CurrentUser, repository: RepositoryDep, unread_only: bool = False
) -> list[Notification]:
    return repository.list(user.id, unread_only)


@app.put("/notifications/{notification_id}/read", status_code=204)
def mark_as_read(notification_id: UUID, user: CurrentUser, repository: RepositoryDep) -> None:
    if not repository.mark_as_read(notification_id, user.id):
        raise HTTPException(404, "Alert not found")

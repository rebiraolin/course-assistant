"""HTTP interface of ingestion. Contract: contracts/openapi/ingestion.yaml"""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Annotated
from uuid import UUID

from common.auth import CurrentInstructor, user_or_service
from common.database import open_pool, report_database_errors
from common.events import EventPublisher, EventsUnavailable
from fastapi import BackgroundTasks, Depends, FastAPI, Form, HTTPException, UploadFile

from ingestion.pdf import UnreadablePdf, read_pages, split_pages
from ingestion.repository import Document, DocumentRepository, Status
from ingestion.retriever_client import RetrieverClient, RetrieverUnavailable

MAX_BYTES = 20 * 1024 * 1024
log = logging.getLogger("uvicorn.error")


@lru_cache
def get_repository() -> DocumentRepository:
    pool = open_pool(os.environ["DATABASE_URL"])
    return DocumentRepository(pool)


@lru_cache
def get_retriever() -> RetrieverClient:
    return RetrieverClient(os.environ["RETRIEVER_URL"], os.environ["INTERNAL_KEY"])


@lru_cache
def get_publisher() -> EventPublisher:
    return EventPublisher(os.environ["REDIS_URL"])


RepositoryDep = Annotated[DocumentRepository, Depends(get_repository)]
RetrieverDep = Annotated[RetrieverClient, Depends(get_retriever)]
PublisherDep = Annotated[EventPublisher, Depends(get_publisher)]


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    get_repository().prepare()
    yield


app = FastAPI(title="Ingestion", version="1.0.0", lifespan=lifespan)
report_database_errors(app)


def process(
    document: Document,
    content: bytes,
    uploaded_by: UUID,
    repository: DocumentRepository,
    retriever: RetrieverClient,
    publisher: EventPublisher,
) -> None:
    """Extract, split and index one document. Runs after the upload has returned."""
    facts = {
        "document_id": str(document.id),
        "file_name": document.file_name,
        "uploaded_by": str(uploaded_by),
    }
    try:
        pages = read_pages(content)
        retriever.index(document.id, document.file_name, document.topic, split_pages(pages))
    except (UnreadablePdf, RetrieverUnavailable) as error:
        reason = str(error)
    except Exception:
        log.exception("Could not process document %s", document.id)
        reason = "Unexpected error while processing"
    else:
        if repository.finish(document.id, "ready", len(pages), None):
            announce(
                publisher, "document.ready", {**facts, "topic": document.topic, "pages": len(pages)}
            )
        else:  # it was deleted meanwhile
            retriever.remove(document.id)
        return
    if repository.finish(document.id, "failed", None, reason):
        announce(publisher, "document.failed", {**facts, "reason": reason})


def announce(publisher: EventPublisher, event_type: str, data: dict) -> None:
    """Publish an event. The document is saved already, so a failure is only logged."""
    try:
        publisher.publish(event_type, data)
    except EventsUnavailable:
        log.error("Could not publish %s for %s", event_type, data["document_id"])


@app.get("/health", include_in_schema=False)
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/documents", status_code=202)
def upload_document(
    file: UploadFile,
    topic: Annotated[str, Form(min_length=1)],
    background: BackgroundTasks,
    user: CurrentInstructor,
    repository: RepositoryDep,
    retriever: RetrieverDep,
    publisher: PublisherDep,
) -> Document:
    topic = topic.strip()
    if not topic:
        raise HTTPException(422, "The topic is empty")
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise HTTPException(413, "The file is larger than 20 MB")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(415, "The file is not a PDF")
    document = repository.add(file.filename or "document.pdf", topic, user.id)
    background.add_task(process, document, content, user.id, repository, retriever, publisher)
    return document


@app.get("/documents", dependencies=[Depends(user_or_service)])
def list_documents(
    repository: RepositoryDep, topic: str | None = None, status: Status | None = None
) -> list[Document]:
    return repository.list(topic, status)


@app.get("/documents/{document_id}", dependencies=[Depends(user_or_service)])
def get_document(document_id: UUID, repository: RepositoryDep) -> Document:
    document = repository.get(document_id)
    if document is None:
        raise HTTPException(404, "Document not found")
    return document


@app.delete("/documents/{document_id}", status_code=204)
def delete_document(
    document_id: UUID,
    _: CurrentInstructor,
    repository: RepositoryDep,
    retriever: RetrieverDep,
) -> None:
    get_document(document_id, repository)
    try:
        retriever.remove(document_id)
    except RetrieverUnavailable as error:
        raise HTTPException(503, str(error)) from error
    repository.delete(document_id)

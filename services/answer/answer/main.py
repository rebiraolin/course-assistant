"""HTTP interface of the answer service. Contract: contracts/openapi/answer.yaml"""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

from common.auth import CurrentUser
from common.database import open_pool, report_database_errors
from common.events import EventPublisher, EventsUnavailable
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from answer.citations import Source, link_sources
from answer.llm import create_language_model
from answer.llm.base import NOT_FOUND, Draft, LanguageModel, ModelUnavailable
from answer.mcp_toolbox import McpToolbox
from answer.repository import AnswerRepository
from answer.retriever_client import RetrieverClient, RetrieverUnavailable
from answer.tools import Toolbox

NOT_FOUND_MESSAGE = "I couldn't find this in the course materials."
log = logging.getLogger("uvicorn.error")


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


class Answer(BaseModel):
    id: UUID
    answer: str
    found: bool
    sources: list[Source]
    tools_used: list[str]
    model: str
    retriever: str


class Rating(BaseModel):
    rating: Literal["helpful", "not_helpful"]


@lru_cache
def get_model() -> LanguageModel:
    return create_language_model()


@lru_cache
def get_retriever() -> RetrieverClient:
    return RetrieverClient(os.environ["RETRIEVER_URL"], os.environ["INTERNAL_KEY"])


@lru_cache
def get_repository() -> AnswerRepository:
    pool = open_pool(os.environ["DATABASE_URL"])
    return AnswerRepository(pool)


@lru_cache
def get_publisher() -> EventPublisher:
    return EventPublisher(os.environ["REDIS_URL"])


def get_toolbox() -> Toolbox:
    """Not cached: a tool server that comes back is found on the next question."""
    urls = os.environ.get("MCP_SERVER_URLS", "").split(",")
    return McpToolbox([url.strip() for url in urls if url.strip()])


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    get_model()  # a missing key or wrong provider name stops the service at once
    get_repository().prepare()
    yield


RepositoryDep = Annotated[AnswerRepository, Depends(get_repository)]
PublisherDep = Annotated[EventPublisher, Depends(get_publisher)]

app = FastAPI(title="Answer", version="1.0.0", lifespan=lifespan)
report_database_errors(app)


@app.exception_handler(RetrieverUnavailable)
@app.exception_handler(ModelUnavailable)
@app.exception_handler(EventsUnavailable)
def dependency_unavailable(_: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.get("/health", include_in_schema=False)
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/ask")
def ask(
    body: Question,
    user: CurrentUser,
    retriever: Annotated[RetrieverClient, Depends(get_retriever)],
    model: Annotated[LanguageModel, Depends(get_model)],
    toolbox: Annotated[Toolbox, Depends(get_toolbox)],
    repository: RepositoryDep,
    publisher: PublisherDep,
) -> Answer:
    result = retriever.search(body.question)
    draft = Draft(NOT_FOUND, "none")
    text, sources = NOT_FOUND, []
    if result.passages or toolbox.tools:
        passages = [item.text for item in result.passages]
        draft = model.write_answer(body.question, passages, toolbox)
        text, sources = link_sources(draft.text, result.passages)
    # An answer must come from a page or a tool. Otherwise it cannot be checked,
    # so we do not show it
    has_origin = bool(sources or toolbox.used)
    found = has_origin and bool(text) and NOT_FOUND not in text
    answer = Answer(
        id=repository.add(user.id),
        answer=text if found else NOT_FOUND_MESSAGE,
        found=found,
        sources=sources if found else [],
        tools_used=toolbox.used if found else [],
        model=draft.model,
        retriever=result.backend,
    )
    topic_of = {item.document_id: item.topic for item in result.passages}
    try:
        publisher.publish(
            "question.answered",
            {
                "answer_id": str(answer.id),
                "topic": topic_of[answer.sources[0].document_id] if answer.sources else None,
                "found": answer.found,
                "tools_used": answer.tools_used,
                "model": answer.model,
                "retriever": answer.retriever,
            },
        )
    except EventsUnavailable:
        # The student still gets the answer. It will be missing from the report
        log.error("Could not publish question.answered for %s", answer.id)
    return answer


@app.put("/answers/{answer_id}/rating", status_code=204)
def rate_answer(
    answer_id: UUID,
    body: Rating,
    user: CurrentUser,
    repository: RepositoryDep,
    publisher: PublisherDep,
) -> None:
    if not repository.belongs_to(answer_id, user.id):
        raise HTTPException(404, "Answer not found")
    publisher.publish("answer.rated", {"answer_id": str(answer_id), "rating": body.rating})

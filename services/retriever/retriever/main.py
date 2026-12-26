"""HTTP interface of the retriever. Contract: contracts/openapi/retriever.yaml"""

import os
import secrets
from dataclasses import asdict
from functools import lru_cache
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient

from retriever.embedding import Embedder, FastEmbedder
from retriever.mirrored_store import MirroredStore
from retriever.pgvector_store import PgVectorStore
from retriever.qdrant_store import QdrantStore
from retriever.store import Passage, StoreUnavailable, VectorStore


class PassageIn(BaseModel):
    text: str = Field(min_length=1)
    page: int = Field(ge=1)


class IndexRequest(BaseModel):
    document_id: UUID
    file_name: str
    topic: str
    passages: list[PassageIn] = Field(min_length=1)


class IndexResult(BaseModel):
    indexed: int


class SearchRequest(BaseModel):
    question: str = Field(min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)


class FoundPassageOut(BaseModel):
    document_id: UUID
    file_name: str
    topic: str
    page: int
    text: str
    score: float


class SearchResult(BaseModel):
    backend: str
    passages: list[FoundPassageOut]


@lru_cache
def get_embedder() -> Embedder:
    return FastEmbedder()


@lru_cache
def get_store() -> VectorStore:
    size = get_embedder().size
    pool = ConnectionPool(
        os.environ["DATABASE_URL"],
        min_size=1,
        max_size=5,
        open=True,
        timeout=4,
        check=ConnectionPool.check_connection,
    )
    stores = [
        QdrantStore(QdrantClient(url=os.environ["QDRANT_URL"], timeout=10), size),
        PgVectorStore(pool, size),
    ]
    return MirroredStore(stores, active=os.environ.get("RETRIEVER_BACKEND", "qdrant"))


def check_internal_key(
    key: Annotated[str | None, Depends(APIKeyHeader(name="X-Internal-Key", auto_error=False))],
) -> None:
    expected = os.environ["INTERNAL_KEY"]
    if key is None or not secrets.compare_digest(key.encode(), expected.encode()):
        raise HTTPException(401, "Missing or wrong internal key")


EmbedderDep = Annotated[Embedder, Depends(get_embedder)]
StoreDep = Annotated[VectorStore, Depends(get_store)]
internal_only = [Depends(check_internal_key)]

app = FastAPI(title="Retriever", version="1.0.0")


@app.exception_handler(StoreUnavailable)
def store_unavailable(_: Request, error: StoreUnavailable) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=503)


@app.get("/health", include_in_schema=False)
def health(_embedder: EmbedderDep, _store: StoreDep) -> dict[str, str]:
    """Healthy once the model is loaded and the store has been reached."""
    return {"status": "ok"}


@app.post("/index", dependencies=internal_only)
def index_document(body: IndexRequest, embedder: EmbedderDep, store: StoreDep) -> IndexResult:
    document_id = str(body.document_id)
    passages = [
        Passage(document_id, body.file_name, body.topic, item.page, item.text)
        for item in body.passages
    ]
    vectors = embedder.embed_passages([passage.text for passage in passages])
    store.replace_document(document_id, passages, vectors)
    return IndexResult(indexed=len(passages))


@app.delete("/index/{document_id}", status_code=204, dependencies=internal_only)
def remove_document(document_id: UUID, store: StoreDep) -> None:
    store.remove_document(str(document_id))


@app.post("/search", dependencies=internal_only)
def search(body: SearchRequest, embedder: EmbedderDep, store: StoreDep) -> SearchResult:
    found = store.search(embedder.embed_question(body.question), body.top_k)
    return SearchResult(
        backend=store.name,
        passages=[
            FoundPassageOut(**asdict(item.passage), score=item.score) for item in found
        ],
    )

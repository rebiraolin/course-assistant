"""VectorStore built on Qdrant."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from uuid import uuid4

from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ApiException

from retriever.store import FoundPassage, Passage, StoreUnavailable


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Hide Qdrant's own exceptions, so callers do not depend on Qdrant."""
    try:
        yield
    except ApiException as error:
        raise StoreUnavailable("Qdrant is not responding") from error


class QdrantStore:
    name = "qdrant"
    COLLECTION = "passages"
    BATCH = 200

    def __init__(self, client: QdrantClient, vector_size: int) -> None:
        self._client = client
        with _translate_errors():
            if not client.collection_exists(self.COLLECTION):
                client.create_collection(
                    self.COLLECTION,
                    vectors_config=models.VectorParams(
                        size=vector_size, distance=models.Distance.COSINE
                    ),
                )

    def replace_document(
        self, document_id: str, passages: list[Passage], vectors: list[list[float]]
    ) -> None:
        self.remove_document(document_id)
        points = [
            models.PointStruct(id=str(uuid4()), vector=vector, payload=asdict(passage))
            for passage, vector in zip(passages, vectors, strict=True)
        ]
        with _translate_errors():
            for start in range(0, len(points), self.BATCH):
                self._client.upsert(
                    self.COLLECTION, points[start : start + self.BATCH], wait=True
                )

    def remove_document(self, document_id: str) -> None:
        same_document = models.Filter(
            must=[
                models.FieldCondition(
                    key="document_id", match=models.MatchValue(value=document_id)
                )
            ]
        )
        with _translate_errors():
            self._client.delete(
                self.COLLECTION, models.FilterSelector(filter=same_document), wait=True
            )

    def search(self, vector: list[float], top_k: int) -> list[FoundPassage]:
        with _translate_errors():
            result = self._client.query_points(
                self.COLLECTION, query=vector, limit=top_k, with_payload=True
            )
        return [
            FoundPassage(Passage(**point.payload), point.score)
            for point in result.points
        ]

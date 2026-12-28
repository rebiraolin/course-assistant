"""The interface every vector store must provide.

The rest of the service only knows VectorStore, never Qdrant or
PostgreSQL. Both stores pass the same tests, so either can be used.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Passage:
    document_id: str
    file_name: str
    topic: str
    page: int
    text: str


@dataclass(frozen=True)
class FoundPassage:
    passage: Passage
    score: float


class StoreUnavailable(Exception):
    """The vector store did not respond."""


class VectorStore(Protocol):
    name: str

    def replace_document(
        self, document_id: str, passages: list[Passage], vectors: list[list[float]]
    ) -> None:
        """Store these passages in place of any the document already has."""

    def remove_document(self, document_id: str) -> None:
        """Remove a document's passages. Does nothing if it has none."""

    def search(self, vector: list[float], top_k: int) -> list[FoundPassage]:
        """Return the closest passages, best match first."""

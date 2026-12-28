"""Keeps every store up to date, but searches only one.

This is why changing RETRIEVER_BACKEND works at once: the other store already
has all the documents.
"""

from retriever.store import FoundPassage, Passage, VectorStore


class MirroredStore:
    """A VectorStore made of other VectorStores."""

    def __init__(self, stores: list[VectorStore], active: str) -> None:
        by_name = {store.name: store for store in stores}
        if active not in by_name:
            raise ValueError(f"Unknown RETRIEVER_BACKEND: {active}. Use one of {list(by_name)}")
        self._stores = stores
        self._active = by_name[active]
        self.name = active

    def replace_document(
        self, document_id: str, passages: list[Passage], vectors: list[list[float]]
    ) -> None:
        for store in self._stores:
            store.replace_document(document_id, passages, vectors)

    def remove_document(self, document_id: str) -> None:
        for store in self._stores:
            store.remove_document(document_id)

    def search(self, vector: list[float], top_k: int) -> list[FoundPassage]:
        return self._active.search(vector, top_k)

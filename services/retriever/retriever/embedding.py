"""Turns text into vectors: lists of numbers that represent meaning."""

from typing import Protocol

from fastembed import TextEmbedding


class Embedder(Protocol):
    size: int

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_question(self, text: str) -> list[float]: ...


class FastEmbedder:
    """Runs a small English model on the CPU. No API key is needed."""

    MODEL = "BAAI/bge-small-en-v1.5"
    size = 384

    def __init__(self) -> None:
        self._model = TextEmbedding(self.MODEL)

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.passage_embed(texts)]

    def embed_question(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()

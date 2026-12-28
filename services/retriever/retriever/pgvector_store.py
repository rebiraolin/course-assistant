"""VectorStore built on PostgreSQL with the pgvector extension."""

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg_pool import ConnectionPool

from retriever.store import FoundPassage, Passage, StoreUnavailable


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Hide PostgreSQL's own exceptions, so callers do not depend on it."""
    try:
        yield
    except psycopg.OperationalError as error:
        raise StoreUnavailable("PostgreSQL is not responding") from error


def _to_sql(vector: list[float]) -> str:
    """pgvector reads a vector as text: [0.1,0.2]"""
    return "[" + ",".join(map(str, vector)) + "]"


class PgVectorStore:
    name = "pgvector"

    def __init__(self, pool: ConnectionPool, vector_size: int) -> None:
        self._pool = pool
        with _translate_errors(), pool.connection() as connection:
            connection.execute(
                f"""
                CREATE TABLE IF NOT EXISTS retriever.passages (
                    id bigserial PRIMARY KEY,
                    document_id uuid NOT NULL,
                    file_name text NOT NULL,
                    topic text NOT NULL,
                    page integer NOT NULL,
                    text text NOT NULL,
                    embedding vector({int(vector_size)}) NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS passages_document_id "
                "ON retriever.passages (document_id)"
            )

    def replace_document(
        self, document_id: str, passages: list[Passage], vectors: list[list[float]]
    ) -> None:
        rows = [
            (item.document_id, item.file_name, item.topic, item.page, item.text, _to_sql(vector))
            for item, vector in zip(passages, vectors, strict=True)
        ]
        # One transaction: a search never sees a half-replaced document
        with _translate_errors(), self._pool.connection() as connection:
            connection.execute(
                "DELETE FROM retriever.passages WHERE document_id = %s", (document_id,)
            )
            connection.cursor().executemany(
                "INSERT INTO retriever.passages "
                "(document_id, file_name, topic, page, text, embedding) "
                "VALUES (%s, %s, %s, %s, %s, %s::vector)",
                rows,
            )

    def remove_document(self, document_id: str) -> None:
        with _translate_errors(), self._pool.connection() as connection:
            connection.execute(
                "DELETE FROM retriever.passages WHERE document_id = %s", (document_id,)
            )

    def search(self, vector: list[float], top_k: int) -> list[FoundPassage]:
        # <=> is cosine distance, so 1 - distance is the similarity Qdrant reports
        with _translate_errors(), self._pool.connection() as connection:
            rows = connection.execute(
                "SELECT document_id::text, file_name, topic, page, text, "
                "1 - (embedding <=> %(vector)s::vector) "
                "FROM retriever.passages "
                "ORDER BY embedding <=> %(vector)s::vector LIMIT %(top_k)s",
                {"vector": _to_sql(vector), "top_k": top_k},
            ).fetchall()
        return [FoundPassage(Passage(*row[:5]), row[5]) for row in rows]

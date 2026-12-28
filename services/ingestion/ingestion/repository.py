"""Stores document records in PostgreSQL, in the ingestion schema only."""

from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from psycopg.rows import class_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

Status = Literal["processing", "ready", "failed"]


class Document(BaseModel):
    id: UUID
    file_name: str
    topic: str
    status: Status
    pages: int | None
    error: str | None
    uploaded_at: datetime


class DocumentRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def prepare(self) -> None:
        """Create the table, and fail uploads that a restart interrupted."""
        with self._pool.connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS ingestion.documents (
                    id uuid PRIMARY KEY,
                    file_name text NOT NULL,
                    topic text NOT NULL,
                    status text NOT NULL DEFAULT 'processing',
                    pages integer,
                    error text,
                    uploaded_at timestamptz NOT NULL DEFAULT now()
                )
                """
            )
            # Added in a later version, so it is empty for older documents
            connection.execute(
                "ALTER TABLE ingestion.documents ADD COLUMN IF NOT EXISTS uploaded_by uuid"
            )
            connection.execute(
                "UPDATE ingestion.documents SET status = 'failed', "
                "error = 'Processing was interrupted. Please upload it again' "
                "WHERE status = 'processing'"
            )

    def add(self, file_name: str, topic: str, uploaded_by: UUID) -> Document:
        with self._pool.connection() as connection:
            cursor = connection.cursor(row_factory=class_row(Document))
            return cursor.execute(
                "INSERT INTO ingestion.documents (id, file_name, topic, uploaded_by) "
                "VALUES (%s, %s, %s, %s) RETURNING *",
                (uuid4(), file_name, topic, uploaded_by),
            ).fetchone()

    def get(self, document_id: UUID) -> Document | None:
        with self._pool.connection() as connection:
            cursor = connection.cursor(row_factory=class_row(Document))
            return cursor.execute(
                "SELECT * FROM ingestion.documents WHERE id = %s", (document_id,)
            ).fetchone()

    def list(self, topic: str | None, status: Status | None) -> list[Document]:
        with self._pool.connection() as connection:
            cursor = connection.cursor(row_factory=class_row(Document))
            return cursor.execute(
                "SELECT * FROM ingestion.documents "
                "WHERE (%(topic)s::text IS NULL OR topic = %(topic)s) "
                "AND (%(status)s::text IS NULL OR status = %(status)s) "
                "ORDER BY uploaded_at DESC",
                {"topic": topic, "status": status},
            ).fetchall()

    def finish(
        self, document_id: UUID, status: Status, pages: int | None, error: str | None
    ) -> bool:
        """Save the result. Returns False if the document was deleted meanwhile."""
        with self._pool.connection() as connection:
            cursor = connection.execute(
                "UPDATE ingestion.documents SET status = %s, pages = %s, error = %s "
                "WHERE id = %s",
                (status, pages, error, document_id),
            )
            return cursor.rowcount == 1

    def delete(self, document_id: UUID) -> None:
        with self._pool.connection() as connection:
            connection.execute("DELETE FROM ingestion.documents WHERE id = %s", (document_id,))

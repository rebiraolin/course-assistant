"""Remembers who received which answer, so only that person can rate it.

The question and the answer text are not stored.
"""

from uuid import UUID, uuid4

from psycopg_pool import ConnectionPool


class AnswerRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def prepare(self) -> None:
        with self._pool.connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS answer.answers (
                    id uuid PRIMARY KEY,
                    user_id uuid NOT NULL,
                    created_at timestamptz NOT NULL DEFAULT now()
                )
                """
            )

    def add(self, user_id: UUID) -> UUID:
        answer_id = uuid4()
        with self._pool.connection() as connection:
            connection.execute(
                "INSERT INTO answer.answers (id, user_id) VALUES (%s, %s)", (answer_id, user_id)
            )
        return answer_id

    def belongs_to(self, answer_id: UUID, user_id: UUID) -> bool:
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT 1 FROM answer.answers WHERE id = %s AND user_id = %s",
                (answer_id, user_id),
            ).fetchone()
        return row is not None

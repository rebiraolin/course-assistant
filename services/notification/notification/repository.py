"""Stores alerts in PostgreSQL, in the notification schema only."""

from datetime import datetime
from uuid import UUID

from psycopg.rows import class_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

MOST_RECENT = 100
_MINE = "(a.recipient IS NULL OR a.recipient = %(user)s)"


class Notification(BaseModel):
    id: UUID
    title: str
    message: str
    read: bool
    created_at: datetime


class NotificationRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def prepare(self) -> None:
        with self._pool.connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS notification.alerts (
                    id uuid PRIMARY KEY,
                    recipient uuid,  -- empty means everyone
                    title text NOT NULL,
                    message text NOT NULL,
                    created_at timestamptz NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS notification.reads (
                    alert_id uuid NOT NULL REFERENCES notification.alerts ON DELETE CASCADE,
                    user_id uuid NOT NULL,
                    PRIMARY KEY (alert_id, user_id)
                )
                """
            )

    def add(
        self, event_id: str, recipient: str | None, title: str, message: str, created_at: str
    ) -> None:
        """The event's id becomes the alert's id, so a repeated event adds nothing."""
        with self._pool.connection() as connection:
            connection.execute(
                "INSERT INTO notification.alerts (id, recipient, title, message, created_at) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
                (event_id, recipient, title, message, created_at),
            )

    def list(self, user_id: UUID, unread_only: bool) -> list[Notification]:
        with self._pool.connection() as connection:
            cursor = connection.cursor(row_factory=class_row(Notification))
            return cursor.execute(
                "SELECT a.id, a.title, a.message, a.created_at, r.user_id IS NOT NULL AS read "
                "FROM notification.alerts a "
                "LEFT JOIN notification.reads r ON r.alert_id = a.id AND r.user_id = %(user)s "
                f"WHERE {_MINE} AND (r.user_id IS NULL OR NOT %(unread_only)s) "
                "ORDER BY a.created_at DESC LIMIT %(limit)s",
                {"user": user_id, "unread_only": unread_only, "limit": MOST_RECENT},
            ).fetchall()

    def mark_as_read(self, alert_id: UUID, user_id: UUID) -> bool:
        """Return False if this user has no such alert."""
        values = {"alert": alert_id, "user": user_id}
        with self._pool.connection() as connection:
            mine = connection.execute(
                f"SELECT 1 FROM notification.alerts a WHERE a.id = %(alert)s AND {_MINE}", values
            ).fetchone()
            if mine:
                connection.execute(
                    "INSERT INTO notification.reads (alert_id, user_id) "
                    "VALUES (%(alert)s, %(user)s) ON CONFLICT DO NOTHING",
                    values,
                )
        return mine is not None

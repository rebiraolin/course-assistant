"""Stores what the usage report needs in PostgreSQL, in the report schema only."""

from datetime import date
from typing import Any

from psycopg_pool import ConnectionPool
from pydantic import BaseModel

NO_TOPIC = "No topic"


class Count(BaseModel):
    name: str
    count: int


class UsageReport(BaseModel):
    total_questions: int
    not_found: int
    helpful: int
    not_helpful: int
    by_topic: list[Count]
    by_tool: list[Count]
    by_day: list[Count]


class Filters(BaseModel):
    first_day: date | None = None
    last_day: date | None = None
    topic: str | None = None


class ReportRepository:
    def __init__(self, pool: ConnectionPool, timezone: str) -> None:
        self._pool = pool
        self._timezone = timezone  # decides where one day ends and the next starts

    def prepare(self) -> None:
        with self._pool.connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS report.questions (
                    answer_id uuid PRIMARY KEY,
                    -- empty when the rating arrived before the question
                    asked_at timestamptz,
                    topic text,
                    found boolean,
                    tools_used text[] NOT NULL DEFAULT '{}',
                    rating text,
                    rated_at timestamptz
                )
                """
            )

    def save_question(self, event: dict) -> None:
        """Safe to repeat: the same event gives the same row."""
        data = event["data"]
        with self._pool.connection() as connection:
            connection.execute(
                "INSERT INTO report.questions (answer_id, asked_at, topic, found, tools_used) "
                "VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT (answer_id) DO UPDATE SET asked_at = excluded.asked_at, "
                "topic = excluded.topic, found = excluded.found, tools_used = excluded.tools_used",
                (
                    data["answer_id"],
                    event["occurred_at"],
                    data["topic"],
                    data["found"],
                    data["tools_used"],
                ),
            )

    def save_rating(self, event: dict) -> None:
        """Keeps the newest rating, whatever order the events arrive in."""
        data = event["data"]
        with self._pool.connection() as connection:
            connection.execute(
                "INSERT INTO report.questions AS q (answer_id, rating, rated_at) "
                "VALUES (%s, %s, %s) "
                "ON CONFLICT (answer_id) DO UPDATE "
                "SET rating = excluded.rating, rated_at = excluded.rated_at "
                "WHERE q.rated_at IS NULL OR q.rated_at <= excluded.rated_at",
                (data["answer_id"], data["rating"], event["occurred_at"]),
            )

    def usage(self, filters: Filters) -> UsageReport:
        values: dict[str, Any] = {
            **filters.model_dump(),
            "timezone": self._timezone,
            "no_topic": NO_TOPIC,
        }
        selected = """
            WITH selected AS (
                SELECT *, coalesce(topic, %(no_topic)s) AS topic_name,
                       (asked_at AT TIME ZONE %(timezone)s)::date AS day
                FROM report.questions WHERE asked_at IS NOT NULL
            ), chosen AS (
                SELECT * FROM selected
                WHERE (%(first_day)s::date IS NULL OR day >= %(first_day)s)
                  AND (%(last_day)s::date IS NULL OR day <= %(last_day)s)
                  AND (%(topic)s::text IS NULL OR topic_name = %(topic)s)
            )
        """
        with self._pool.connection() as connection:

            def counts(query: str) -> list[Count]:
                rows = connection.execute(selected + query, values).fetchall()
                return [Count(name=name, count=count) for name, count in rows]

            totals = connection.execute(
                selected + "SELECT count(*), count(*) FILTER (WHERE NOT found), "
                "count(*) FILTER (WHERE rating = 'helpful'), "
                "count(*) FILTER (WHERE rating = 'not_helpful') FROM chosen",
                values,
            ).fetchone()
            return UsageReport(
                total_questions=totals[0],
                not_found=totals[1],
                helpful=totals[2],
                not_helpful=totals[3],
                by_topic=counts(
                    "SELECT topic_name, count(*) FROM chosen GROUP BY 1 ORDER BY 2 DESC, 1"
                ),
                by_tool=counts(
                    "SELECT tool, count(*) FROM chosen, unnest(tools_used) AS tool "
                    "GROUP BY 1 ORDER BY 2 DESC, 1"
                ),
                by_day=counts("SELECT day::text, count(*) FROM chosen GROUP BY 1 ORDER BY 1"),
            )

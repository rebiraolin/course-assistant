"""Stores users and login sessions in PostgreSQL, in the auth schema only."""

import hashlib
import secrets
from typing import Literal
from uuid import UUID, uuid4

from psycopg.errors import UniqueViolation
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

Role = Literal["student", "instructor"]
SESSION_LENGTH = "12 hours"


class EmailTaken(Exception):
    """There is already an account with this email."""


class User(BaseModel):
    id: UUID
    email: str
    full_name: str
    role: Role


def _hash_token(token: str) -> str:
    """Tokens are long and random, so a fast hash is enough here."""
    return hashlib.sha256(token.encode()).hexdigest()


class UserRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def prepare(self) -> None:
        with self._pool.connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS auth.users (
                    id uuid PRIMARY KEY,
                    email text NOT NULL UNIQUE,
                    full_name text NOT NULL,
                    role text NOT NULL,
                    password_hash text NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS auth.sessions (
                    token_hash text PRIMARY KEY,
                    user_id uuid NOT NULL REFERENCES auth.users ON DELETE CASCADE,
                    expires_at timestamptz NOT NULL
                )
                """
            )

    def add(self, email: str, full_name: str, role: Role, password_hash: str) -> User:
        user = User(id=uuid4(), email=email.lower(), full_name=full_name, role=role)
        try:
            with self._pool.connection() as connection:
                connection.execute(
                    "INSERT INTO auth.users (id, email, full_name, role, password_hash) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (user.id, user.email, user.full_name, user.role, password_hash),
                )
        except UniqueViolation as error:
            raise EmailTaken from error
        return user

    def find_by_email(self, email: str) -> tuple[User, str] | None:
        """Return the user and their password hash."""
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT id, email, full_name, role, password_hash "
                "FROM auth.users WHERE email = %s",
                (email.lower(),),
            ).fetchone()
        return (_to_user(row), row[4]) if row else None

    def open_session(self, user_id: UUID) -> str:
        """Return a new token. Only its hash is stored."""
        token = secrets.token_urlsafe(32)
        with self._pool.connection() as connection:
            connection.execute("DELETE FROM auth.sessions WHERE expires_at < now()")
            connection.execute(
                "INSERT INTO auth.sessions (token_hash, user_id, expires_at) "
                "VALUES (%s, %s, now() + %s::interval)",
                (_hash_token(token), user_id, SESSION_LENGTH),
            )
        return token

    def find_by_token(self, token: str) -> User | None:
        with self._pool.connection() as connection:
            row = connection.execute(
                "SELECT u.id, u.email, u.full_name, u.role "
                "FROM auth.sessions s JOIN auth.users u ON u.id = s.user_id "
                "WHERE s.token_hash = %s AND s.expires_at > now()",
                (_hash_token(token),),
            ).fetchone()
        return _to_user(row) if row else None

    def close_session(self, token: str) -> None:
        with self._pool.connection() as connection:
            connection.execute(
                "DELETE FROM auth.sessions WHERE token_hash = %s", (_hash_token(token),)
            )


def _to_user(row: tuple) -> User:
    return User(id=row[0], email=row[1], full_name=row[2], role=row[3])

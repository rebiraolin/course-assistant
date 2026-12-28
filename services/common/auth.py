"""Finds out who sent a request, by asking the Auth service: ITokenCheck.

No service except Auth knows what a token looks like.
"""

import os
import secrets
from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel


class User(BaseModel):
    id: UUID
    email: str
    full_name: str
    role: Literal["student", "instructor"]


class AuthUnavailable(Exception):
    """The Auth service did not answer."""


class AuthClient:
    def __init__(self, base_url: str) -> None:
        self._http = httpx.Client(base_url=base_url, timeout=10)

    def find_user(self, token: str) -> User | None:
        """Return the token's user, or None if the token is not valid."""
        try:
            response = self._http.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
            if response.status_code == 401:
                return None
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise AuthUnavailable from error
        return User.model_validate(response.json())


@lru_cache
def get_auth_client() -> AuthClient:
    return AuthClient(os.environ["AUTH_URL"])


Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]
InternalKey = Annotated[
    str | None, Depends(APIKeyHeader(name="X-Internal-Key", auto_error=False))
]
AuthDep = Annotated[AuthClient, Depends(get_auth_client)]


def current_user(bearer: Bearer, auth: AuthDep) -> User:
    try:
        user = auth.find_user(bearer.credentials) if bearer else None
    except AuthUnavailable as error:
        raise HTTPException(503, "The login service is not responding") from error
    if user is None:
        raise HTTPException(401, "Please log in", headers={"WWW-Authenticate": "Bearer"})
    return user


def current_instructor(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != "instructor":
        raise HTTPException(403, "Only instructors can do this")
    return user


def user_or_service(bearer: Bearer, key: InternalKey, auth: AuthDep) -> None:
    """Allow any logged-in user, or another of our services."""
    if key is not None and secrets.compare_digest(
        key.encode(), os.environ["INTERNAL_KEY"].encode()
    ):
        return
    current_user(bearer, auth)


CurrentUser = Annotated[User, Depends(current_user)]
CurrentInstructor = Annotated[User, Depends(current_instructor)]

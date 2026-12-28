"""HTTP interface of Auth. Contract: contracts/openapi/auth.yaml"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Annotated, Literal

from common.database import open_pool, report_database_errors
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, StringConstraints

from auth.passwords import hash_password, password_matches
from auth.repository import EmailTaken, User, UserRepository

Email = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class Credentials(BaseModel):
    email: Email
    password: str = Field(max_length=200)


class NewUser(BaseModel):
    email: Email
    password: str = Field(min_length=8, max_length=200)
    full_name: Name


class Token(BaseModel):
    access_token: str
    token_type: Literal["bearer"]


@lru_cache
def get_repository() -> UserRepository:
    pool = open_pool(os.environ["DATABASE_URL"])
    return UserRepository(pool)


def create_first_instructor(repository: UserRepository) -> None:
    """Create the instructor from .env, once. The sign-up form only makes students."""
    account = NewUser(
        email=os.environ["INSTRUCTOR_EMAIL"],
        password=os.environ["INSTRUCTOR_PASSWORD"],
        full_name="Course instructor",
    )
    if repository.find_by_email(account.email) is None:
        repository.add(
            account.email, account.full_name, "instructor", hash_password(account.password)
        )


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    get_repository().prepare()
    create_first_instructor(get_repository())
    yield


app = FastAPI(title="Auth", version="1.0.0", lifespan=lifespan)
report_database_errors(app)
RepositoryDep = Annotated[UserRepository, Depends(get_repository)]
Bearer = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]

# Checked when the email is unknown, so that takes as long as a wrong password
# and the response time does not reveal who has an account
_NOBODY = hash_password("nobody")


@app.get("/health", include_in_schema=False)
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/auth/register", status_code=201)
def register(body: NewUser, repository: RepositoryDep) -> User:
    try:
        return repository.add(
            body.email, body.full_name, "student", hash_password(body.password)
        )
    except EmailTaken as error:
        raise HTTPException(409, "This email is already registered") from error


@app.post("/auth/login")
def login(body: Credentials, repository: RepositoryDep) -> Token:
    found = repository.find_by_email(body.email)
    matches = password_matches(body.password, found[1] if found else _NOBODY)
    if found is None or not matches:
        raise HTTPException(401, "Wrong email or password")
    return Token(access_token=repository.open_session(found[0].id), token_type="bearer")


@app.get("/auth/me")
def get_current_user(bearer: Bearer, repository: RepositoryDep) -> User:
    user = repository.find_by_token(bearer.credentials) if bearer else None
    if user is None:
        raise HTTPException(401, "Please log in", headers={"WWW-Authenticate": "Bearer"})
    return user


@app.post("/auth/logout", status_code=204)
def logout(bearer: Bearer, repository: RepositoryDep) -> None:
    get_current_user(bearer, repository)
    repository.close_session(bearer.credentials)

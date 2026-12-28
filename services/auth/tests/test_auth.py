"""Uses the empty test database from docker-compose.test.yml."""

import os

import psycopg
import pytest
from auth.main import app, create_first_instructor, get_repository
from auth.passwords import hash_password, password_matches
from auth.repository import UserRepository
from common.database import open_pool
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool

STUDENT = {"email": "sara@example.com", "password": "long enough", "full_name": "Sara"}


@pytest.fixture
def repository():
    url = os.environ["TEST_DATABASE_URL"]
    assert url.endswith("/test"), "These tests empty the database they use"
    with psycopg.connect(url) as connection:
        connection.execute("DROP TABLE IF EXISTS auth.sessions, auth.users")
    with ConnectionPool(url, min_size=1, max_size=2, open=True) as pool:
        repository = UserRepository(pool)
        repository.prepare()
        yield repository


@pytest.fixture
def client(repository):
    app.dependency_overrides = {get_repository: lambda: repository}
    yield TestClient(app)
    app.dependency_overrides = {}


def login(client, email=STUDENT["email"], password=STUDENT["password"]):
    return client.post("/auth/login", json={"email": email, "password": password})


def bearer(response):
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_register_login_and_check_token(client):
    created = client.post("/auth/register", json=STUDENT)
    assert created.status_code == 201
    assert "password" not in created.text
    user = client.get("/auth/me", headers=bearer(login(client, "SARA@example.com"))).json()
    assert user == created.json()
    assert user["role"] == "student"


def test_nobody_can_register_as_instructor(client):
    created = client.post("/auth/register", json={**STUDENT, "role": "instructor"})
    assert created.json()["role"] == "student"


def test_an_email_can_be_used_once(client):
    client.post("/auth/register", json=STUDENT)
    again = client.post("/auth/register", json={**STUDENT, "email": "Sara@Example.com"})
    assert again.status_code == 409


def test_wrong_password_and_unknown_email_look_the_same(client):
    client.post("/auth/register", json=STUDENT)
    wrong, unknown = login(client, password="not this"), login(client, email="no@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


@pytest.mark.parametrize(
    "change", [{"password": "short"}, {"email": "not-an-email"}, {"full_name": "  "}]
)
def test_bad_registrations_are_refused(client, change):
    assert client.post("/auth/register", json={**STUDENT, **change}).status_code == 422


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer made-up"}])
def test_invalid_tokens_are_refused(client, headers):
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_logout_ends_the_session(client):
    client.post("/auth/register", json=STUDENT)
    headers = bearer(login(client))
    assert client.post("/auth/logout", headers=headers).status_code == 204
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_expired_session_is_refused(client, repository):
    client.post("/auth/register", json=STUDENT)
    headers = bearer(login(client))
    with psycopg.connect(os.environ["TEST_DATABASE_URL"]) as connection:
        connection.execute("UPDATE auth.sessions SET expires_at = now() - interval '1 second'")
    assert client.get("/auth/me", headers=headers).status_code == 401


def test_first_instructor_is_created_once(client, repository, monkeypatch):
    monkeypatch.setenv("INSTRUCTOR_EMAIL", "teacher@example.com")
    monkeypatch.setenv("INSTRUCTOR_PASSWORD", "first password")
    create_first_instructor(repository)
    monkeypatch.setenv("INSTRUCTOR_PASSWORD", "second password")
    create_first_instructor(repository)
    response = login(client, "teacher@example.com", "first password")
    assert client.get("/auth/me", headers=bearer(response)).json()["role"] == "instructor"


def test_same_password_gets_different_hashes():
    first, second = hash_password("secret"), hash_password("secret")
    assert first != second
    assert password_matches("secret", first) and not password_matches("Secret", first)


def test_a_database_that_is_down_gives_a_clear_503(client):
    with open_pool("postgresql://x@127.0.0.1:9/x", wait_seconds=0.2) as pool:
        app.dependency_overrides = {get_repository: lambda: UserRepository(pool)}
        response = login(client)
    assert response.status_code == 503
    assert response.json() == {"detail": "The database is not responding"}

import os
import time
from types import SimpleNamespace
from uuid import uuid4

import pytest
from contract import Service

NAMES = ("auth", "ingestion", "retriever", "answer", "notification", "report")


@pytest.fixture(scope="session")
def api():
    return SimpleNamespace(**{name: Service(name) for name in NAMES})


def log_in(api, email, password):
    body = {"email": email, "password": password}
    return api.auth.call("POST", "/auth/login", json=body).json()["access_token"]


@pytest.fixture(scope="session")
def instructor(api):
    return log_in(api, os.environ["INSTRUCTOR_EMAIL"], os.environ["INSTRUCTOR_PASSWORD"])


@pytest.fixture
def new_student(api):
    """Call it to get the token of a student nobody else uses."""

    def create():
        account = {"email": f"{uuid4()}@example.com", "password": "a long password"}
        body = {**account, "full_name": "Test Student"}
        assert api.auth.call("POST", "/auth/register", json=body).status_code == 201
        return log_in(api, **account)

    return create


@pytest.fixture
def student(new_student):
    return new_student()


def wait_for(read, seconds=30):
    """Call read until it returns something, because events take a moment."""
    deadline = time.monotonic() + seconds
    while not (value := read()):
        assert time.monotonic() < deadline, "It did not happen in time"
        time.sleep(0.2)
    return value


@pytest.fixture
def upload(api, instructor):
    """Upload a PDF, wait until it is processed, and delete it after the test."""
    created = []

    def send(content, name="notes.pdf", topic="Testing"):
        reply = api.ingestion.call(
            "POST", "/documents", instructor, files={"file": (name, content)}, data={"topic": topic}
        )
        assert reply.status_code == 202
        ids = {"document_id": reply.json()["id"]}
        created.append(ids)

        def finished():
            document = api.ingestion.call(
                "GET", "/documents/{document_id}", instructor, ids=ids
            ).json()
            return document if document["status"] != "processing" else None

        return wait_for(finished)

    yield send
    for ids in created:
        api.ingestion.call("DELETE", "/documents/{document_id}", instructor, ids=ids)

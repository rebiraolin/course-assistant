"""Uses in-memory stand-ins for the services and stores around ingestion."""

from datetime import datetime, timezone
from io import BytesIO
from uuid import uuid4

import pytest
from common.auth import AuthUnavailable, User, get_auth_client
from fastapi.testclient import TestClient
from fpdf import FPDF
from ingestion.main import app, get_publisher, get_repository, get_retriever
from ingestion.pdf import UnreadablePdf, read_pages, split_pages
from ingestion.repository import Document
from ingestion.retriever_client import RetrieverUnavailable
from pypdf import PdfReader, PdfWriter


def make_pdf(*pages):
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    for text in pages:
        pdf.add_page()
        if text:
            pdf.multi_cell(0, 8, text)
    return bytes(pdf.output())


class MemoryRepository:
    def __init__(self):
        self.rows = {}

    def add(self, file_name, topic, uploaded_by):
        document = Document(
            id=uuid4(), file_name=file_name, topic=topic, status="processing",
            pages=None, error=None, uploaded_at=datetime.now(timezone.utc),
        )
        self.rows[document.id] = document
        return document

    def list(self, topic, status):
        return list(self.rows.values())

    def get(self, document_id):
        return self.rows.get(document_id)

    def finish(self, document_id, status, pages, error):
        if document_id not in self.rows:
            return False
        changes = {"status": status, "pages": pages, "error": error}
        self.rows[document_id] = self.rows[document_id].model_copy(update=changes)
        return True

    def delete(self, document_id):
        del self.rows[document_id]


class MemoryRetriever:
    def __init__(self):
        self.indexed = {}
        self.down = False
        self.on_index = lambda document_id: None

    def index(self, document_id, file_name, topic, passages):
        if self.down:
            raise RetrieverUnavailable("The search service is not responding")
        self.indexed[document_id] = passages
        self.on_index(document_id)

    def remove(self, document_id):
        if self.down:
            raise RetrieverUnavailable("The search service is not responding")
        self.indexed.pop(document_id, None)


@pytest.fixture
def repository():
    return MemoryRepository()


@pytest.fixture
def retriever():
    return MemoryRetriever()


def make_user(role):
    return User(id=uuid4(), email="x@example.com", full_name="X", role=role)


USERS = {role: make_user(role) for role in ("student", "instructor")}


class StubAuth:
    """The token is simply the name of the role."""

    def find_user(self, token):
        if token == "auth-is-down":
            raise AuthUnavailable
        return USERS.get(token)


class MemoryPublisher:
    def __init__(self):
        self.events = []

    def publish(self, event_type, data):
        self.events.append((event_type, data))


def as_role(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def publisher():
    return MemoryPublisher()


@pytest.fixture
def client(repository, retriever, publisher, monkeypatch):
    monkeypatch.setenv("INTERNAL_KEY", "test-key")
    app.dependency_overrides = {
        get_auth_client: StubAuth,
        get_publisher: lambda: publisher,
        get_repository: lambda: repository,
        get_retriever: lambda: retriever,
    }
    yield TestClient(app, headers=as_role("instructor"))
    app.dependency_overrides = {}


def upload(client, content, topic="Interfaces"):
    return client.post(
        "/documents", files={"file": ("ch3.pdf", content)}, data={"topic": topic}
    )


def test_passages_keep_their_page_number():
    passages = split_pages(read_pages(make_pdf("first page", "", "word " * 400)))
    assert passages[0].page == 1
    assert {item.page for item in passages} == {1, 3}
    assert len(passages) > 2
    assert all(len(item.text) <= 1000 for item in passages)


def test_pdf_without_text_is_refused():
    with pytest.raises(UnreadablePdf, match="selectable text"):
        read_pages(make_pdf(""))


def test_password_protected_pdf_is_refused():
    writer = PdfWriter(clone_from=PdfReader(BytesIO(make_pdf("secret"))))
    writer.encrypt("password")
    output = BytesIO()
    writer.write(output)
    with pytest.raises(UnreadablePdf, match="password"):
        read_pages(output.getvalue())


def test_upload_is_accepted_then_becomes_ready(client, retriever):
    response = upload(client, make_pdf("one", "two"))
    assert response.status_code == 202
    assert response.json()["status"] == "processing"
    document = client.get(f"/documents/{response.json()['id']}").json()
    assert (document["status"], document["pages"]) == ("ready", 2)
    assert len(retriever.indexed) == 1


def test_failure_reason_is_saved(client, retriever):
    retriever.down = True
    document_id = upload(client, make_pdf("one")).json()["id"]
    document = client.get(f"/documents/{document_id}").json()
    assert document["status"] == "failed"
    assert "not responding" in document["error"]


def test_document_deleted_during_processing_leaves_nothing_behind(
    client, repository, retriever
):
    retriever.on_index = repository.delete
    upload(client, make_pdf("one"))
    assert retriever.indexed == {}


def test_delete_removes_passages_too(client, retriever):
    document_id = upload(client, make_pdf("one")).json()["id"]
    assert client.delete(f"/documents/{document_id}").status_code == 204
    assert retriever.indexed == {}
    assert client.get(f"/documents/{document_id}").status_code == 404


def test_delete_keeps_the_document_if_the_retriever_is_down(client, retriever):
    document_id = upload(client, make_pdf("one")).json()["id"]
    retriever.down = True
    assert client.delete(f"/documents/{document_id}").status_code == 503
    assert client.get(f"/documents/{document_id}").status_code == 200


@pytest.mark.parametrize(
    ("content", "topic", "status"),
    [
        (b"hello", "T", 415),
        (b"%PDF-" + b"0" * (20 * 1024 * 1024), "T", 413),
        (b"%PDF-1.4", "   ", 422),
    ],
)
def test_bad_uploads_are_refused(client, content, topic, status):
    assert upload(client, content, topic).status_code == status


def test_ready_document_is_announced(client, publisher):
    document_id = upload(client, make_pdf("one", "two")).json()["id"]
    assert publisher.events == [
        (
            "document.ready",
            {
                "document_id": document_id,
                "file_name": "ch3.pdf",
                "uploaded_by": str(USERS["instructor"].id),
                "topic": "Interfaces",
                "pages": 2,
            },
        )
    ]


def test_failed_document_is_announced_with_the_reason(client, publisher):
    upload(client, make_pdf(""))
    [(event_type, data)] = publisher.events
    assert event_type == "document.failed"
    assert "selectable text" in data["reason"]


@pytest.mark.parametrize(
    ("token", "status"), [("student", 403), ("made-up", 401), ("auth-is-down", 503)]
)
def test_only_instructors_can_change_documents(client, repository, token, status):
    document_id = upload(client, make_pdf("one")).json()["id"]
    headers = as_role(token)
    files, data = {"file": ("a.pdf", make_pdf("x"))}, {"topic": "T"}
    assert client.post("/documents", files=files, data=data, headers=headers).status_code == status
    assert client.delete(f"/documents/{document_id}", headers=headers).status_code == status
    assert len(repository.rows) == 1


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        (as_role("student"), 200),
        ({"X-Internal-Key": "test-key"}, 200),
        ({"X-Internal-Key": "wrong"}, 401),
        ({}, 401),
    ],
)
def test_users_and_services_can_list_documents(client, headers, status):
    del client.headers["Authorization"]
    assert client.get("/documents", headers=headers).status_code == status

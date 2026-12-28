import course_files_server
import pytest


@pytest.fixture(autouse=True)
def documents(monkeypatch):
    rows = [
        {"id": "1", "file_name": "ch3.pdf", "topic": "Interfaces", "pages": 9, "status": "ready"},
        {"id": "2", "file_name": "ch5.pdf", "topic": "Reuse", "pages": 4, "status": "ready"},
    ]
    monkeypatch.setattr(course_files_server, "fetch_documents", lambda: rows)


@pytest.mark.parametrize(
    ("topic", "names"),
    [
        (None, ["ch3.pdf", "ch5.pdf"]),
        ("", ["ch3.pdf", "ch5.pdf"]),
        ("interface", ["ch3.pdf"]),
        ("Databases", []),
    ],
)
def test_topic_filter(topic, names):
    files = course_files_server.list_files(topic)["files"]
    assert [file["file_name"] for file in files] == names


def test_only_the_agreed_fields_are_returned():
    file = course_files_server.list_files()["files"][0]
    assert file == {"document_id": "1", "file_name": "ch3.pdf", "topic": "Interfaces", "pages": 9}

"""Whole journeys through the running system.

Every reply is also checked against its contract, inside Service.call.
"""

import json
import os
from pathlib import Path
from uuid import uuid4

import pytest
from conftest import wait_for
from contract import check, load
from fpdf import FPDF
from redis import Redis

SAMPLE = Path("/samples/component-basics.pdf").read_bytes()
KEY = {"X-Internal-Key": os.environ["INTERNAL_KEY"]}


def make_pdf(text):
    pdf = FPDF()
    pdf.set_font("Helvetica", size=12)
    pdf.add_page()
    if text:
        pdf.multi_cell(0, 8, text)
    return bytes(pdf.output())


def ask(api, token, question):
    reply = api.answer.call("POST", "/ask", token, json={"question": question})
    assert reply.status_code == 200
    return reply.json()


def rate(api, token, answer_id, rating="helpful"):
    return api.answer.call(
        "PUT",
        "/answers/{answer_id}/rating",
        token,
        ids={"answer_id": answer_id},
        json={"rating": rating},
    ).status_code


def alerts(api, token, **params):
    return api.notification.call("GET", "/notifications", token, params=params).json()


def test_from_upload_to_report(api, instructor, student, upload):
    topic = f"Interfaces {uuid4()}"  # so other tests cannot change this report
    document = upload(SAMPLE, "component-basics.pdf", topic)
    assert (document["status"], document["pages"]) == ("ready", 4)

    [alert] = wait_for(lambda: [a for a in alerts(api, student) if topic in a["message"]])
    ids = {"notification_id": alert["id"]}
    read = "/notifications/{notification_id}/read"
    assert api.notification.call("PUT", read, student, ids=ids).status_code == 204
    assert alert["id"] not in [a["id"] for a in alerts(api, student, unread_only=True)]

    answer = ask(api, student, "What is a required interface?")
    assert "needs from others" in answer["answer"]
    [source] = answer["sources"]
    assert (source["document_id"], source["page"]) == (document["id"], 2)
    assert answer["retriever"] == os.environ["EXPECTED_RETRIEVER"]
    assert rate(api, student, answer["id"]) == 204

    def report():
        found = api.report.call("GET", "/reports/usage", instructor, params={"topic": topic})
        return found.json() if found.json()["helpful"] else None

    assert wait_for(report)["total_questions"] == 1
    for file_format, start in (("pdf", b"%PDF"), ("xlsx", b"PK")):
        params = {"topic": topic, "format": file_format}
        file = api.report.call("GET", "/reports/usage/export", instructor, params=params)
        assert file.content.startswith(start)


def test_deleted_document_is_no_longer_used(api, instructor, student, upload):
    document = upload(make_pdf("Zebrafish coupling is a term made up for this test."))
    question = "What is zebrafish coupling?"
    assert ask(api, student, question)["sources"][0]["document_id"] == document["id"]
    ids = {"document_id": document["id"]}
    path = "/documents/{document_id}"
    assert api.ingestion.call("DELETE", path, instructor, ids=ids).status_code == 204
    assert api.ingestion.call("GET", path, instructor, ids=ids).status_code == 404
    assert ask(api, student, question)["found"] is False


def test_unreadable_document_alerts_the_uploader_only(api, instructor, student, upload):
    name = f"{uuid4()}.pdf"
    document = upload(make_pdf(""), name)
    assert document["status"] == "failed"
    wait_for(lambda: [a for a in alerts(api, instructor) if name in a["message"]])
    assert not [a for a in alerts(api, student) if name in a["message"]]


def test_tools_answer_what_documents_cannot(api, student, upload):
    name = f"{uuid4()}.pdf"
    upload(make_pdf("Some text."), name)
    answer = ask(api, student, "Which files are there?")
    assert name in answer["answer"]
    assert answer["tools_used"] == ["list_files"]
    assert ask(api, student, "When are the exams?")["tools_used"] == ["get_events"]


def test_students_cannot_do_instructor_work(api, student):
    path, ids = "/documents/{document_id}", {"document_id": uuid4()}
    files, data = {"file": ("a.pdf", SAMPLE)}, {"topic": "T"}
    replies = [
        api.ingestion.call("POST", "/documents", student, files=files, data=data),
        api.ingestion.call("DELETE", path, student, ids=ids),
        api.report.call("GET", "/reports/usage", student),
        api.report.call("GET", "/reports/usage/export", student, params={"format": "pdf"}),
    ]
    assert [reply.status_code for reply in replies] == [403] * 4


def test_nothing_works_without_logging_in(api):
    replies = [
        api.auth.call("GET", "/auth/me"),
        api.ingestion.call("GET", "/documents"),
        api.answer.call("POST", "/ask", json={"question": "Q?"}),
        api.notification.call("GET", "/notifications"),
        api.report.call("GET", "/reports/usage"),
        api.retriever.call("POST", "/search", json={"question": "Q?"}),
    ]
    assert [reply.status_code for reply in replies] == [401] * 6


def test_logging_out_ends_access_everywhere(api, student):
    assert api.ingestion.call("GET", "/documents", student).status_code == 200
    assert api.auth.call("POST", "/auth/logout", student).status_code == 204
    assert api.ingestion.call("GET", "/documents", student).status_code == 401


def test_answers_can_only_be_rated_by_their_reader(api, new_student):
    first, second = new_student(), new_student()
    answer_id = ask(api, first, "Anything?")["id"]
    assert rate(api, second, answer_id) == 404
    assert rate(api, first, answer_id) == 204


@pytest.mark.parametrize(
    ("content", "topic", "status"),
    [
        (b"not a pdf", "T", 415),
        (b"%PDF-" + b"0" * (20 * 1024 * 1024), "T", 413),
        (SAMPLE, " ", 422),
    ],
)
def test_bad_uploads_are_refused(api, instructor, content, topic, status):
    files, data = {"file": ("a.pdf", content)}, {"topic": topic}
    reply = api.ingestion.call("POST", "/documents", instructor, files=files, data=data)
    assert reply.status_code == status


def test_every_event_matches_the_asyncapi_contract(api, student, upload):
    upload(make_pdf("Readable."))
    upload(make_pdf(""))
    assert rate(api, student, ask(api, student, "Anything?")["id"]) == 204

    contract = load("asyncapi.yaml")
    redis = Redis(host="redis", decode_responses=True)
    for channel in contract["channels"].values():
        [message] = channel["messages"].values()
        name = message["$ref"].rsplit("/", 1)[1]
        entries = redis.xrange(channel["address"])
        assert entries, f"No {channel['address']} event was published"
        for _, fields in entries:
            assert fields.keys() == {"event"}
            payload = contract["components"]["messages"][name]["payload"]
            check(json.loads(fields["event"]), payload, contract)


def test_search_scores_are_ordered(api, upload):
    upload(SAMPLE)
    body = {"question": "What is loose coupling?", "top_k": 3}
    reply = api.retriever.call("POST", "/search", json=body, headers=dict(KEY)).json()
    scores = [passage["score"] for passage in reply["passages"]]
    assert len(scores) == 3
    assert scores == sorted(scores, reverse=True)

"""Uses the empty test database from docker-compose.test.yml."""

import os
from io import BytesIO
from uuid import uuid4

import psycopg
import pytest
from common.auth import User, get_auth_client
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from psycopg_pool import ConnectionPool
from pypdf import PdfReader
from report.main import app, get_repository
from report.repository import ReportRepository


class StubAuth:
    """The token is simply the name of the role."""

    def find_user(self, token):
        return User(id=uuid4(), email="x@example.com", full_name="X", role=token)


@pytest.fixture
def repository():
    url = os.environ["TEST_DATABASE_URL"]
    assert url.endswith("/test"), "These tests empty the database they use"
    with psycopg.connect(url) as connection:
        connection.execute("DROP TABLE IF EXISTS report.questions")
    with ConnectionPool(url, min_size=1, max_size=2, open=True) as pool:
        repository = ReportRepository(pool, "Africa/Addis_Ababa")
        repository.prepare()
        yield repository


@pytest.fixture
def client(repository):
    app.dependency_overrides = {
        get_repository: lambda: repository,
        get_auth_client: StubAuth,
    }
    yield TestClient(app, headers={"Authorization": "Bearer instructor"})
    app.dependency_overrides = {}


def ask(repository, at="2030-01-10T09:00:00Z", topic="Interfaces", found=True, tools=()):
    answer_id = str(uuid4())
    data = {"answer_id": answer_id, "topic": topic, "found": found, "tools_used": list(tools)}
    event = {"occurred_at": at, "data": data}
    repository.save_question(event)
    repository.save_question(event)  # events can arrive twice
    return answer_id


def rate(repository, answer_id, rating, at="2030-01-10T10:00:00Z"):
    data = {"answer_id": answer_id, "rating": rating}
    repository.save_rating({"occurred_at": at, "data": data})


def usage(client, **params):
    response = client.get("/reports/usage", params=params)
    assert response.status_code == 200
    return response.json()


def pairs(counts):
    return [(item["name"], item["count"]) for item in counts]


def test_report_counts_everything_once(client, repository):
    rate(repository, ask(repository), "helpful")
    rate(repository, ask(repository, topic="Reuse"), "not_helpful")
    ask(repository)
    ask(repository, topic=None, tools=["get_events"])
    ask(repository, topic=None, found=False)
    report = usage(client)
    assert (report["total_questions"], report["not_found"]) == (5, 1)
    assert (report["helpful"], report["not_helpful"]) == (1, 1)
    assert pairs(report["by_topic"]) == [("Interfaces", 2), ("No topic", 2), ("Reuse", 1)]
    assert pairs(report["by_tool"]) == [("get_events", 1)]
    assert pairs(report["by_day"]) == [("2030-01-10", 5)]


def test_the_newest_rating_wins_in_any_order(client, repository):
    answer_id = ask(repository)
    rate(repository, answer_id, "helpful", at="2030-01-10T12:00:00Z")
    rate(repository, answer_id, "not_helpful", at="2030-01-10T11:00:00Z")
    report = usage(client)
    assert (report["helpful"], report["not_helpful"]) == (1, 0)


def test_a_rating_without_its_question_is_not_counted_yet(client, repository):
    rate(repository, str(uuid4()), "helpful")
    assert usage(client)["helpful"] == usage(client)["total_questions"] == 0


def test_days_follow_local_time_and_both_ends_are_included(client, repository):
    ask(repository, at="2030-01-10T20:59:00Z")  # 23:59 in Addis Ababa
    ask(repository, at="2030-01-10T21:00:00Z")  # midnight, so the 11th
    assert pairs(usage(client)["by_day"]) == [("2030-01-10", 1), ("2030-01-11", 1)]
    assert usage(client, **{"from": "2030-01-11"})["total_questions"] == 1
    assert usage(client, to="2030-01-10")["total_questions"] == 1
    assert usage(client, **{"from": "2030-01-10", "to": "2030-01-11"})["total_questions"] == 2


def test_topic_filter(client, repository):
    ask(repository)
    ask(repository, topic=None)
    assert usage(client, topic="Interfaces")["total_questions"] == 1
    assert usage(client, topic="No topic")["total_questions"] == 1


def test_excel_export_has_the_same_numbers_and_no_formulas(client, repository):
    ask(repository, topic="=1+1")
    response = client.get("/reports/usage/export", params={"format": "xlsx"})
    book = load_workbook(BytesIO(response.content))
    assert book.sheetnames == [
        "Summary", "Questions by topic", "Tool usage", "Questions by day"
    ]
    assert [cell.value for cell in book["Summary"][2]] == ["Questions asked", 1]
    cell = book["Questions by topic"]["A2"]
    assert (cell.value, cell.data_type) == ("=1+1", "s")
    assert "usage-report.xlsx" in response.headers["content-disposition"]


def test_pdf_export_has_the_numbers_and_survives_other_alphabets(client, repository):
    ask(repository)
    ask(repository, topic="ሶፍትዌር")
    response = client.get("/reports/usage/export", params={"format": "pdf"})
    text = PdfReader(BytesIO(response.content)).pages[0].extract_text()
    assert "usage report" in text
    assert "Interfaces" in text and "2030-01-10" in text


@pytest.mark.parametrize("format", ["pdf", "xlsx"])
def test_empty_report_can_be_exported(client, format):
    assert client.get("/reports/usage/export", params={"format": format}).status_code == 200


@pytest.mark.parametrize("path", ["/reports/usage", "/reports/usage/export?format=pdf"])
def test_students_cannot_see_reports(client, path):
    headers = {"Authorization": "Bearer student"}
    assert client.get(path, headers=headers).status_code == 403


@pytest.mark.parametrize(
    "query", ["from=2030-02-01&to=2030-01-01", "from=yesterday"]
)
def test_bad_dates_are_refused(client, query):
    assert client.get(f"/reports/usage?{query}").status_code == 422

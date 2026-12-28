"""Uses the empty test database and Redis from docker-compose.test.yml.

These tests also cover common/events.py, which every event goes through.
"""

import os
import time
from uuid import uuid4

import psycopg
import pytest
from common.auth import User, get_auth_client
from common.events import EventConsumer, EventPublisher, EventsUnavailable
from fastapi.testclient import TestClient
from notification.alerts import create_handlers
from notification.main import app, get_repository
from notification.repository import NotificationRepository
from psycopg_pool import ConnectionPool
from redis import Redis

SARA, TEACHER = (
    User(id=uuid4(), email="x@example.com", full_name=role, role=role)
    for role in ("student", "instructor")
)
READY = {"file_name": "ch3.pdf", "topic": "Interfaces", "pages": 9}


class StubAuth:
    def find_user(self, token):
        return {"sara": SARA, "teacher": TEACHER}.get(token)


@pytest.fixture
def repository():
    url = os.environ["TEST_DATABASE_URL"]
    assert url.endswith("/test"), "These tests empty the database they use"
    with psycopg.connect(url) as connection:
        connection.execute("DROP TABLE IF EXISTS notification.reads, notification.alerts")
    with ConnectionPool(url, min_size=1, max_size=2, open=True) as pool:
        repository = NotificationRepository(pool)
        repository.prepare()
        yield repository


@pytest.fixture
def handlers(repository):
    return create_handlers(repository)


@pytest.fixture
def client(repository):
    app.dependency_overrides = {
        get_repository: lambda: repository,
        get_auth_client: StubAuth,
    }
    yield TestClient(app)
    app.dependency_overrides = {}


def make_event(data, minute=0):
    occurred_at = f"2030-01-01T10:{minute:02}:00+00:00"
    return {"event_id": str(uuid4()), "occurred_at": occurred_at, "data": data}


def alerts(client, who, **params):
    headers = {"Authorization": f"Bearer {who}"}
    return client.get("/notifications", params=params, headers=headers).json()


def mark_read(client, who, alert_id):
    headers = {"Authorization": f"Bearer {who}"}
    return client.put(f"/notifications/{alert_id}/read", headers=headers).status_code


def test_new_material_alerts_everyone_once(client, handlers):
    event = make_event(READY)
    handlers["document.ready"](event)
    handlers["document.ready"](event)  # events can arrive twice
    for who in ("sara", "teacher"):
        [alert] = alerts(client, who)
        assert alert["message"] == "ch3.pdf (Interfaces) is ready to search."


def test_failure_alerts_only_the_uploader(client, handlers):
    data = {"file_name": "a.pdf", "reason": "It is a scan", "uploaded_by": str(TEACHER.id)}
    handlers["document.failed"](make_event(data))
    assert alerts(client, "sara") == []
    [alert] = alerts(client, "teacher")
    assert alert["message"] == "a.pdf: It is a scan."
    assert mark_read(client, "sara", alert["id"]) == 404


def test_reading_is_personal_and_newest_comes_first(client, handlers):
    handlers["document.ready"](make_event({**READY, "file_name": "old.pdf"}, minute=1))
    handlers["document.ready"](make_event({**READY, "file_name": "new.pdf"}, minute=2))
    newest, oldest = alerts(client, "sara")
    assert newest["message"].startswith("new.pdf")
    assert mark_read(client, "sara", newest["id"]) == 204
    assert mark_read(client, "sara", newest["id"]) == 204  # again is harmless
    assert [item["id"] for item in alerts(client, "sara", unread_only=True)] == [oldest["id"]]
    assert [item["read"] for item in alerts(client, "sara")] == [True, False]
    assert len(alerts(client, "teacher", unread_only=True)) == 2


def test_login_is_required(client):
    assert client.get("/notifications").status_code == 401


# --- common/events.py ---


@pytest.fixture
def stream():
    """A new stream name for each test, so tests cannot affect each other."""
    redis, name = Redis.from_url(os.environ["TEST_REDIS_URL"]), f"test.{uuid4()}"
    yield redis, name
    redis.delete(name)


def wait_until(condition):
    deadline = time.monotonic() + 8
    while not condition():
        assert time.monotonic() < deadline, "It did not happen in time"
        time.sleep(0.02)


def run_consumer(name, handler):
    consumer = EventConsumer(os.environ["TEST_REDIS_URL"], "group", {name: handler})
    consumer.RETRY_SECONDS = 0.05
    consumer.start()
    return consumer


def test_events_published_before_and_after_start_arrive_in_order(stream):
    _, name = stream
    publisher, received = EventPublisher(os.environ["TEST_REDIS_URL"]), []
    publisher.publish(name, {"number": 1})
    consumer = run_consumer(name, received.append)
    publisher.publish(name, {"number": 2})
    wait_until(lambda: len(received) == 2)
    consumer.stop()
    assert [event["data"]["number"] for event in received] == [1, 2]
    assert {"event_id", "type", "occurred_at", "data"} == set(received[0])


def test_a_failing_handler_is_tried_again(stream):
    redis, name = stream
    attempts = []

    def fail_twice(event):
        attempts.append(event)
        if len(attempts) < 3:
            raise ConnectionError("the database is down")

    EventPublisher(os.environ["TEST_REDIS_URL"]).publish(name, {})
    consumer = run_consumer(name, fail_twice)
    wait_until(lambda: len(attempts) == 3)
    wait_until(lambda: redis.xpending(name, "group")["pending"] == 0)
    consumer.stop()
    assert len(attempts) == 3


def test_a_malformed_event_does_not_block_the_next_one(stream):
    redis, name = stream
    received = []
    redis.xadd(name, {"event": "not json"})
    redis.xadd(name, {"other": "field"})
    EventPublisher(os.environ["TEST_REDIS_URL"]).publish(name, {"number": 1})
    consumer = run_consumer(name, received.append)
    wait_until(lambda: len(received) == 1)
    consumer.stop()


def test_publishing_reports_when_redis_is_down():
    with pytest.raises(EventsUnavailable):
        EventPublisher("redis://127.0.0.1:9").publish("x", {})

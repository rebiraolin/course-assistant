from datetime import date, timedelta

import calendar_server
import pytest


@pytest.fixture(autouse=True)
def events(monkeypatch):
    def event(title, kind, day):
        return {"title": title, "kind": kind, "date": day, "location": "Room"}

    monkeypatch.setattr(
        calendar_server,
        "EVENTS",
        [
            event("late", "exam", "2030-03-01"),
            event("early", "exam", "2030-01-01"),
            event("work", "assignment", "2030-02-01"),
        ],
    )


def titles(**filters):
    return [event["title"] for event in calendar_server.get_events(**filters)["events"]]


def test_events_are_in_date_order():
    assert titles(from_date=date(2030, 1, 1)) == ["early", "work", "late"]


def test_both_end_dates_are_included():
    assert titles(from_date=date(2030, 1, 1), to_date=date(2030, 2, 1)) == ["early", "work"]


def test_kind_filter():
    assert titles(from_date=date(2030, 1, 1), kind="assignment") == ["work"]


def test_past_events_are_hidden_by_default():
    yesterday, today = date.today() - timedelta(days=1), date.today()
    for event, day in zip(calendar_server.EVENTS, [yesterday, today, today]):
        event["date"] = day.isoformat()
    assert titles() == ["early", "work"]

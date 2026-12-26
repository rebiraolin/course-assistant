"""Runs the screens without a browser, with a stand-in for all services."""

import api
import httpx
import pytest
from streamlit.testing.v1 import AppTest

ANSWER = {
    "id": "a1",
    "answer": "It is what a component needs. [1]",
    "sources": [{"file_name": "ch3.pdf", "page": 12, "excerpt": "A required..."}],
    "tools_used": ["get_events"],
    "model": "fake",
    "retriever": "qdrant",
}
DOCUMENT = {
    "id": "d1", "file_name": "ch3.pdf", "topic": "T", "status": "failed", "pages": None,
    "error": "It is a scan",
}
EMPTY = {
    "total_questions": 0, "not_found": 0, "helpful": 0, "not_helpful": 0,
    "by_topic": [], "by_tool": [], "by_day": [],
}


class StubSession:
    def __init__(self, role="student", error=None):
        self.user = {"full_name": "Sara", "role": role}
        self.is_instructor = role == "instructor"
        self.error = error

    def _reply(self, value):
        if self.error:
            raise self.error
        return value

    def list_alerts(self, unread_only=False):
        return []

    def ask(self, question):
        return self._reply(ANSWER)

    def list_documents(self):
        return self._reply([DOCUMENT])

    def usage_report(self, filters):
        return self._reply(EMPTY)


def open_app(session=None):
    screen = AppTest.from_file("/app/app.py", default_timeout=20)
    if session:
        screen.session_state["session"] = session
    return screen.run()


def open_page(name, session):
    screen = AppTest.from_string(f"import app\napp.{name}()", default_timeout=20)
    screen.session_state["session"] = session
    return screen.run()


def button_labels(screen):
    return [button.label for button in screen.button]


def test_visitors_only_see_the_login_page():
    screen = open_app()
    assert not screen.exception
    assert button_labels(screen) == ["Log in", "Create account"]
    assert not screen.chat_input


def test_wrong_password_is_explained(monkeypatch):
    def refuse(email, password):
        raise api.ApiError("Wrong email or password")

    monkeypatch.setattr(api, "login", refuse)
    screen = open_app()
    screen.button[0].click().run()
    assert [error.value for error in screen.error] == ["Wrong email or password"]


def test_answer_is_shown_with_its_source_and_tools():
    screen = open_app(StubSession())
    screen.chat_input[0].set_value("What is a required interface?").run()
    assert not screen.exception
    assert ANSWER["answer"] in [text.value for text in screen.markdown]
    assert [item.label for item in screen.expander] == ["[1] ch3.pdf, page 12"]
    assert "Tools: get_events" in " ".join(text.value for text in screen.caption)


def test_a_service_that_is_down_gives_a_message_not_a_crash():
    session = StubSession("instructor", api.ApiError("The database is not responding"))
    screen = open_app(session)
    screen.chat_input[0].set_value("Q?").run()
    pages = [open_page(name, session) for name in ("documents_page", "report_page")]
    for shown in [screen, *pages]:
        assert not shown.exception
        assert [error.value for error in shown.error] == ["The database is not responding"]


def test_an_ended_session_returns_to_the_login_page():
    screen = open_app(StubSession(error=api.LoginRequired()))
    screen.chat_input[0].set_value("Q?").run()
    assert not screen.exception
    assert "Create account" in button_labels(screen)


@pytest.mark.parametrize(("role", "labels"), [("student", []), ("instructor", ["Upload", "Delete"])])
def test_only_instructors_see_upload_and_delete(role, labels):
    screen = open_page("documents_page", StubSession(role))
    assert not screen.exception
    assert button_labels(screen) == labels
    assert [error.value for error in screen.error] == ["It is a scan"]


def test_empty_report_is_explained():
    screen = open_page("report_page", StubSession("instructor"))
    assert not screen.exception
    assert "No questions match these filters." in [text.value for text in screen.markdown]


@pytest.mark.parametrize(
    ("detail", "message"),
    [
        ("Wrong email or password", "Wrong email or password"),
        ([{"loc": ["body", "password"]}], "The password must have 8 to 200 characters."),
        (
            [{"loc": ["body", "email"]}, {"loc": ["body", "full_name"]}],
            "Enter a valid email address. Enter your full name.",
        ),
        ([{"loc": ["body", "other"]}], "Please check what you entered."),
        (None, "Please check what you entered."),
    ],
)
def test_refusals_say_what_is_wrong(monkeypatch, detail, message):
    reply = httpx.Response(422, json={"detail": detail})
    monkeypatch.setattr(httpx, "request", lambda *args, **options: reply)
    with pytest.raises(api.ApiError) as raised:
        api.register("a", "b", "c")
    assert str(raised.value) == message

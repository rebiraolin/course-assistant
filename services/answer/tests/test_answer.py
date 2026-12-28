"""Uses stand-ins for everything around the service, so no key is needed."""

from uuid import uuid4

import pytest
from answer.citations import link_sources
from answer.llm import create_language_model
from answer.llm.base import NOT_FOUND, Draft, ModelUnavailable
from answer.llm.chat import ChatModel, _describe
from answer.llm.fake import FakeModel
from answer.llm.fallback import FallbackModel
from answer.main import app, get_model, get_publisher, get_repository, get_retriever, get_toolbox
from answer.retriever_client import Passage, RetrieverUnavailable, SearchResult
from answer.tools import Tool
from common.auth import User, get_auth_client
from common.events import EventsUnavailable
from fastapi.testclient import TestClient
from langchain_core.language_models import FakeListChatModel, GenericFakeChatModel
from langchain_core.messages import AIMessage


def passage(page, text="text"):
    return Passage(document_id="d1", file_name="ch3.pdf", topic="Interfaces", page=page, text=text)


PASSAGES = [
    passage(4, "Docker packages software. It uses images."),
    passage(12, "A required interface is what a component needs. It is drawn as a socket."),
]


class StubRetriever:
    def __init__(self, passages=(), error=None):
        self.passages, self.error = list(passages), error

    def search(self, question):
        if self.error:
            raise self.error
        return SearchResult(backend="stub", passages=self.passages)


class ScriptedModel:
    def __init__(self, reply, name="scripted"):
        self.reply, self.name = reply, name

    def write_answer(self, question, passages, toolbox):
        if isinstance(self.reply, Exception):
            raise self.reply
        return Draft(self.reply, self.name)


class StubToolbox:
    """Holds one tool, and always gives the same result."""

    def __init__(self, name=None, result=""):
        self.tools = [Tool(name=name, description="", input_schema={})] if name else []
        self.result, self.used, self.calls = result, [], []

    def call(self, name, arguments):
        self.calls.append((name, arguments))
        if not self.result.startswith("Error"):
            self.used.append(name)
        return self.result


NO_TOOLS = StubToolbox()
EXAMS = """{"events": [
    {"title": "Mid exam", "date": "2030-01-29", "location": "Room 101"},
    {"title": "Final exam", "date": "2030-03-12", "location": "Room 102"}
]}"""


class StubAuth:
    """Every token is a valid student, and each token is a different one."""

    users = {}

    def find_user(self, token):
        new = User(id=uuid4(), email="x@example.com", full_name="X", role="student")
        return self.users.setdefault(token, new)


class MemoryRepository:
    def __init__(self):
        self.owners = {}

    def add(self, user_id):
        answer_id = uuid4()
        self.owners[answer_id] = user_id
        return answer_id

    def belongs_to(self, answer_id, user_id):
        return self.owners.get(answer_id) == user_id


class MemoryPublisher:
    def __init__(self):
        self.events, self.down = [], False

    def publish(self, event_type, data):
        if self.down:
            raise EventsUnavailable("down")
        self.events.append((event_type, data))


@pytest.fixture(autouse=True)
def publisher():
    repository, publisher = MemoryRepository(), MemoryPublisher()
    app.dependency_overrides = {
        get_auth_client: StubAuth,
        get_repository: lambda: repository,
        get_publisher: lambda: publisher,
    }
    yield publisher
    app.dependency_overrides = {}


def as_user(token):
    return {"Authorization": f"Bearer {token}"}


def ask(retriever, model, question="What is a required interface?", toolbox=NO_TOOLS):
    app.dependency_overrides |= {
        get_retriever: lambda: retriever,
        get_model: lambda: model,
        get_toolbox: lambda: toolbox,
    }
    return TestClient(app).post("/ask", json={"question": question}, headers=as_user("sara"))


def test_answer_cites_the_right_page():
    body = ask(StubRetriever(PASSAGES), FakeModel()).json()
    assert body["found"] is True
    assert body["answer"] == "A required interface is what a component needs. [1]"
    assert [source["page"] for source in body["sources"]] == [12]
    assert (body["model"], body["retriever"]) == ("fake", "stub")


@pytest.mark.parametrize("reply", [NOT_FOUND, "Sure, it is a thing.", "It is this. [9]"])
def test_no_source_means_not_found(reply):
    body = ask(StubRetriever(PASSAGES), ScriptedModel(reply)).json()
    assert (body["found"], body["sources"]) == (False, [])
    assert "couldn't find" in body["answer"]


def test_model_is_not_called_when_nothing_is_indexed():
    body = ask(StubRetriever(), ScriptedModel(AssertionError("called"))).json()
    assert body["found"] is False


@pytest.mark.parametrize(
    ("retriever", "model"),
    [
        (StubRetriever(error=RetrieverUnavailable("down")), FakeModel()),
        (StubRetriever(PASSAGES), ScriptedModel(ModelUnavailable("down"))),
    ],
)
def test_a_broken_dependency_gives_503(retriever, model):
    response = ask(retriever, model)
    assert (response.status_code, response.json()) == (503, {"detail": "down"})


@pytest.mark.parametrize("question", ["", "x" * 1001])
def test_question_length_is_checked(question):
    assert ask(StubRetriever(), FakeModel(), question).status_code == 422


def test_markers_are_renumbered_and_pages_merged():
    passages = [passage(1), passage(7), passage(7), passage(2)]
    text, sources = link_sources("A [3]. B [2, 4]. C [8].", passages)
    assert text == "A [1]. B [1][2]. C ."
    assert [source.page for source in sources] == [7, 2]


def test_fake_model_admits_when_it_does_not_know():
    assert FakeModel().write_answer("Who won the football?", [PASSAGES[0].text], NO_TOOLS).text == NOT_FOUND


def test_fake_model_does_not_join_a_heading_to_the_next_sentence():
    page = (
        "Provided and required interfaces\nA provided interface is what a component\n"
        "offers. A required interface is what a component\nneeds."
    )
    reply = FakeModel().write_answer("What is a required interface?", [page], NO_TOOLS)
    assert reply.text == "A required interface is what a component needs. [1]"


def test_chat_adapter_returns_the_reply_text():
    model = ChatModel("any", FakeListChatModel(responses=["Yes. [1]"]))
    assert model.write_answer("Q?", ["text"], NO_TOOLS) == Draft("Yes. [1]", "any")


def test_chat_adapter_hides_provider_errors():
    model = ChatModel("any", FakeListChatModel(responses=[]))
    with pytest.raises(ModelUnavailable):
        model.write_answer("Q?", ["text"], NO_TOOLS)


class ToolCallingModel(GenericFakeChatModel):
    """Replays prepared replies, and accepts tools like a real chat model."""

    def bind_tools(self, tools, **_):
        return self


def wants_tool(name, **arguments):
    call = {"name": name, "args": arguments, "id": "call-1", "type": "tool_call"}
    return AIMessage("", tool_calls=[call])


def test_chat_adapter_runs_the_tool_the_model_asks_for():
    replies = iter([wants_tool("get_events", kind="exam"), AIMessage("On 29 January.")])
    toolbox = StubToolbox("get_events", EXAMS)
    model = ChatModel("any", ToolCallingModel(messages=replies))
    assert model.write_answer("When is my exam?", [], toolbox).text == "On 29 January."
    assert toolbox.calls == [("get_events", {"kind": "exam"})]


def test_chat_adapter_stops_a_model_that_never_answers():
    replies = iter([wants_tool("get_events") for _ in range(20)])
    toolbox = StubToolbox("get_events", EXAMS)
    model = ChatModel("any", ToolCallingModel(messages=replies))
    assert model.write_answer("When?", [], toolbox).text == NOT_FOUND
    assert len(toolbox.calls) == 4


def test_tool_answer_works_without_any_document():
    toolbox = StubToolbox("get_events", EXAMS)
    body = ask(StubRetriever(), FakeModel(), "When is my next exam?", toolbox).json()
    assert body["answer"] == "Mid exam: 2030-01-29, Room 101"
    assert (body["found"], body["tools_used"], body["sources"]) == (True, ["get_events"], [])


def test_failed_tool_is_not_reported_as_used():
    toolbox = StubToolbox("get_events", "Error: get_events is not responding")
    body = ask(StubRetriever(), FakeModel(), "When is my next exam?", toolbox).json()
    assert (body["found"], body["tools_used"]) == (False, [])


def test_empty_reply_after_a_tool_means_not_found():
    toolbox = StubToolbox("get_events", EXAMS)
    toolbox.call("get_events", {})
    assert ask(StubRetriever(), ScriptedModel(""), toolbox=toolbox).json()["found"] is False


@pytest.mark.parametrize("provider", ["groq", "mistral"])
def test_a_provider_needs_its_key(monkeypatch, provider):
    monkeypatch.setenv("LLM_PROVIDER", provider)
    monkeypatch.setenv(f"{provider.upper()}_MODEL", "some-model")
    monkeypatch.delenv(f"{provider.upper()}_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match=f"{provider.upper()}_API_KEY"):
        create_language_model()
    monkeypatch.setenv(f"{provider.upper()}_API_KEY", "not-a-real-key")
    assert isinstance(create_language_model(), ChatModel)


def test_unknown_provider_is_reported_clearly(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "other")
    with pytest.raises(RuntimeError, match="Unknown language model: other"):
        create_language_model()


def rate(answer_id, token="sara", rating="helpful"):
    url = f"/answers/{answer_id}/rating"
    return TestClient(app).put(url, json={"rating": rating}, headers=as_user(token))


def test_login_is_required():
    app.dependency_overrides |= {
        get_retriever: StubRetriever, get_model: FakeModel, get_toolbox: lambda: NO_TOOLS
    }
    assert TestClient(app).post("/ask", json={"question": "Q?"}).status_code == 401
    url = f"/answers/{uuid4()}/rating"
    assert TestClient(app).put(url, json={"rating": "helpful"}).status_code == 401


def test_question_event_has_the_topic_but_not_the_question_or_user(publisher):
    body = ask(StubRetriever(PASSAGES), FakeModel()).json()
    assert publisher.events == [
        (
            "question.answered",
            {
                "answer_id": body["id"],
                "topic": "Interfaces",
                "found": True,
                "tools_used": [],
                "model": "fake",
                "retriever": "stub",
            },
        )
    ]


def test_answer_is_returned_even_if_events_are_down(publisher):
    publisher.down = True
    assert ask(StubRetriever(PASSAGES), FakeModel()).json()["found"] is True


def test_only_the_person_who_asked_can_rate(publisher):
    answer_id = ask(StubRetriever(PASSAGES), FakeModel()).json()["id"]
    assert rate(answer_id, token="someone-else").status_code == 404
    assert rate(uuid4()).status_code == 404
    assert rate(answer_id, rating="great").status_code == 422
    assert rate(answer_id).status_code == 204
    assert publisher.events[1:] == [
        ("answer.rated", {"answer_id": answer_id, "rating": "helpful"})
    ]


def test_a_rating_that_cannot_be_saved_is_reported(publisher):
    answer_id = ask(StubRetriever(PASSAGES), FakeModel()).json()["id"]
    publisher.down = True
    assert rate(answer_id).status_code == 503


DOWN = ModelUnavailable("down")


def test_the_next_model_answers_when_the_first_cannot():
    chain = FallbackModel([ScriptedModel(DOWN), ScriptedModel("Yes. [1]", name="second")])
    body = ask(StubRetriever(PASSAGES), chain).json()
    assert (body["found"], body["model"]) == (True, "second")


def test_later_models_are_not_used_when_the_first_answers():
    unused = ScriptedModel(AssertionError("called"))
    chain = FallbackModel([ScriptedModel("Yes. [1]", name="first"), unused])
    assert ask(StubRetriever(PASSAGES), chain).json()["model"] == "first"


def test_not_found_is_an_answer_and_does_not_start_the_next_model():
    unused = ScriptedModel(AssertionError("called"))
    chain = FallbackModel([ScriptedModel(NOT_FOUND), unused])
    assert ask(StubRetriever(PASSAGES), chain).json()["found"] is False


def test_tools_used_by_a_failed_model_do_not_count():
    class UsesToolThenFails:
        def write_answer(self, question, passages, toolbox):
            toolbox.call("get_events", {})
            raise DOWN

    chain = FallbackModel([UsesToolThenFails(), ScriptedModel("Trust me, it is Monday.")])
    toolbox = StubToolbox("get_events", EXAMS)
    body = ask(StubRetriever(), chain, toolbox=toolbox).json()
    assert (body["found"], body["tools_used"]) == (False, [])


def test_all_models_down_gives_a_clear_503():
    response = ask(StubRetriever(PASSAGES), FallbackModel([ScriptedModel(DOWN)] * 2))
    assert response.status_code == 503
    assert "No language model is responding" in response.json()["detail"]


def test_fallback_order_comes_from_the_settings(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_FALLBACK", "groq, mistral,groq:small-model,fake")
    for provider in ("GROQ", "MISTRAL"):
        monkeypatch.setenv(f"{provider}_MODEL", f"{provider.lower()}-main")
        monkeypatch.setenv(f"{provider}_API_KEY", "not-a-real-key")
    models = create_language_model()._models
    names = [getattr(model, "_name", "fake") for model in models]
    assert names == ["groq-main", "mistral-main", "small-model", "fake"]


def test_ollama_needs_no_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama:any-model")
    monkeypatch.setenv("LLM_FALLBACK", "")
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9")
    model = create_language_model()
    with pytest.raises(ModelUnavailable):  # nothing listens there
        model.write_answer("Q?", ["text"], NO_TOOLS)


def test_optional_tool_inputs_are_described_simply():
    kind = {"type": "string", "enum": ["exam", "lecture"]}
    schema = {
        "type": "object",
        "properties": {
            "kind": {"anyOf": [kind, {"type": "null"}], "default": None, "title": "Kind"},
            "id": {"anyOf": [{"type": "string"}, {"type": "integer"}]},
        },
    }
    described = _describe(Tool(name="t", description="", input_schema=schema))
    inputs = described["function"]["parameters"]["properties"]
    assert inputs["kind"] == {**kind, "title": "Kind"}
    assert inputs["id"] == schema["properties"]["id"]


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        ("Yes【1】【2】.", "Yes[1][2]."),
        ("Yes 【2†L1-L4】.", "Yes [1]."),
        ("Yes [1] [1].", "Yes [1]."),
        ('On Friday【{"date": "x"}】. Yes [1].', "On Friday. Yes [1]."),
    ],
)
def test_other_ways_of_citing_are_understood(written, shown):
    text, sources = link_sources(written, [passage(1), passage(2)])
    assert text == shown
    assert sources


def test_an_answer_with_unusual_citations_is_not_lost():
    model = ScriptedModel("No, it is unreliable【1】.")
    assert ask(StubRetriever(PASSAGES), model).json()["found"] is True


@pytest.mark.parametrize("toolbox", [NO_TOOLS, StubToolbox("get_events", EXAMS)])
def test_date_reminder_is_only_given_when_there_are_tools(toolbox):
    seen = []

    class Recorder(ToolCallingModel):
        def invoke(self, messages, *args, **options):
            seen.append(messages[-1].content)
            return AIMessage("Yes. [1]")

    model = ChatModel("any", Recorder(messages=iter([])))
    model.write_answer("When is my exam?", ["text"], toolbox)
    assert ("call a tool" in seen[0]) is bool(toolbox.tools)
    assert seen[0].endswith("Question: When is my exam?")

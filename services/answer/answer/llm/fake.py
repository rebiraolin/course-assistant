"""A stand-in model for tests and offline work. It needs no key or internet.

It does not think. It copies the sentence that shares the most words with the
question, and uses a tool when it sees certain words.
"""

import json
import re

from answer.llm.base import NOT_FOUND, Draft
from answer.tools import Toolbox

COMMON = set(
    "a an and are as at be by can do does for from has have how i in is it its of on "
    "or that the this to was what when where which who why with you your".split()
)


# A sentence ends at punctuation. A heading has none, so also cut where a new
# line starts with a capital letter.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n\s*(?=[A-Z])")


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower())) - COMMON


def _answer_with_tool(question: str, toolbox: Toolbox) -> str | None:
    """Handle "When is my next exam?" and "Which files are there?"."""
    words = set(re.findall(r"\w+", question.lower()))
    available = {tool.name for tool in toolbox.tools}
    try:
        if "get_events" in available and words & {"when", "next", "upcoming"}:
            for kind in ("exam", "assignment", "lecture"):
                if words & {kind, f"{kind}s"}:
                    events = json.loads(toolbox.call("get_events", {"kind": kind}))["events"]
                    if "next" in words:
                        events = events[:1]
                    lines = [f"{e['title']}: {e['date']}, {e['location']}" for e in events]
                    return "; ".join(lines) or f"No {kind} is in the course calendar."
        if "list_files" in available and words & {"files", "documents"}:
            files = json.loads(toolbox.call("list_files", {}))["files"]
            return ", ".join(f["file_name"] for f in files) or "There are no course files yet."
    except ValueError:  # the tool returned an error instead of JSON
        return NOT_FOUND
    return None


class FakeModel:

    def write_answer(self, question: str, passages: list[str], toolbox: Toolbox) -> Draft:
        text = _answer_with_tool(question, toolbox) or self._copy_sentence(question, passages)
        return Draft(text, "fake")

    def _copy_sentence(self, question: str, passages: list[str]) -> str:
        wanted = _words(question)
        best_score, best_answer = 0, NOT_FOUND
        for number, passage in enumerate(passages, start=1):
            for sentence in SENTENCE_END.split(passage):
                score = len(wanted & _words(sentence))
                if score > best_score:
                    best_score = score
                    best_answer = f"{' '.join(sentence.split())} [{number}]"
        return best_answer

"""Connects the [1] markers in an answer to the pages they came from."""

import re

from pydantic import BaseModel

from answer.retriever_client import Passage

# Matches [1] and [1, 2], and the forms some models use instead: 【1】 and 【1†source】
_MARKER = re.compile(r"[\[【](\d+(?:\s*,\s*\d+)*)(?:†[^\]】]*)?[\]】]")
# Anything else in these brackets is a model's private note, not part of the answer
_NOTE = re.compile(r"【[^】]*】")
_REPEATED = re.compile(r"(\[\d+\])(?:\s*\1)+")


class Source(BaseModel):
    document_id: str
    file_name: str
    page: int
    excerpt: str


def link_sources(text: str, passages: list[Passage]) -> tuple[str, list[Source]]:
    """Return the text with markers renumbered to match the list of sources.

    Two passages from the same page become one source. Markers that point to a
    passage that does not exist are removed.
    """
    sources: list[Source] = []
    numbers: dict[tuple[str, int], int] = {}

    def renumber(match: re.Match[str]) -> str:
        found: list[int] = []
        for position in map(int, match[1].split(",")):
            if not 1 <= position <= len(passages):
                continue
            passage = passages[position - 1]
            page = (passage.document_id, passage.page)
            if page not in numbers:
                sources.append(
                    Source(
                        document_id=passage.document_id,
                        file_name=passage.file_name,
                        page=passage.page,
                        excerpt=passage.text,
                    )
                )
                numbers[page] = len(sources)
            if numbers[page] not in found:
                found.append(numbers[page])
        return "".join(f"[{number}]" for number in found)

    linked = _NOTE.sub("", _MARKER.sub(renumber, text))
    return _REPEATED.sub(r"\1", linked).strip(), sources

"""The interface every language model must provide: ILanguageModel."""

from dataclasses import dataclass
from typing import Protocol

from answer.tools import Toolbox

NOT_FOUND = "NOT_FOUND"


class ModelUnavailable(Exception):
    """The language model did not answer."""


@dataclass(frozen=True)
class Draft:
    text: str
    model: str  # the name of the model that wrote it


class LanguageModel(Protocol):
    def write_answer(self, question: str, passages: list[str], toolbox: Toolbox) -> Draft:
        """Answer using only these passages and the tools in the toolbox.

        Cites passages by position, starting at 1, like this: [1] or [2][3].
        The text is NOT_FOUND if neither contains the answer.
        Raises ModelUnavailable if the model cannot answer now.
        """

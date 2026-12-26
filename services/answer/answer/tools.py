"""The interface the answer service requires for tools: IMcpTools."""

from typing import Any, Protocol

from pydantic import BaseModel


class Tool(BaseModel):
    name: str
    description: str
    input_schema: dict[str, Any]


class Toolbox(Protocol):
    """The tools for one question. A new one is made for each question."""

    tools: list[Tool]
    used: list[str]  # names of tools that returned a result

    def call(self, name: str, arguments: dict[str, Any]) -> str:
        """Run a tool and return its result as text.

        Never raises. A failure is returned as text starting with "Error", so
        the language model can react to it.
        """

"""Tries several language models in order, until one answers."""

import logging

from answer.llm.base import Draft, LanguageModel, ModelUnavailable
from answer.tools import Toolbox

log = logging.getLogger("uvicorn.error")


class FallbackModel:
    """A LanguageModel made of other LanguageModels.

    The rest of the service cannot tell it from a single model, so nothing else
    had to change to support it.
    """

    def __init__(self, models: list[LanguageModel]) -> None:
        self._models = models

    def write_answer(self, question: str, passages: list[str], toolbox: Toolbox) -> Draft:
        for model in self._models:
            try:
                return model.write_answer(question, passages, toolbox)
            except ModelUnavailable:
                # The next model starts again, so forget the tools this one used
                toolbox.used.clear()
        raise ModelUnavailable("No language model is responding. Please try again soon")

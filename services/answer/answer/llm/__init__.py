"""Chooses the language models from the LLM settings.

This is the only place that knows which models exist. To add a provider, write
a function that returns a LanguageModel and list it in PROVIDERS.
"""

import os

from answer.llm.base import LanguageModel

TIMEOUT_SECONDS = 20
LOCAL_TIMEOUT_SECONDS = 120  # a model on a laptop processor needs much longer


def _fake(_: str | None) -> LanguageModel:
    from answer.llm.fake import FakeModel

    return FakeModel()


def _groq(model: str | None) -> LanguageModel:
    from langchain_groq import ChatGroq

    from answer.llm.chat import ChatModel

    name = model or _required("GROQ_MODEL")
    client = ChatGroq(
        model=name,
        api_key=_required("GROQ_API_KEY"),
        temperature=0,
        timeout=TIMEOUT_SECONDS,
        max_retries=0,  # the next model in the chain is faster than waiting
    )
    return ChatModel(name, client)


def _mistral(model: str | None) -> LanguageModel:
    from langchain_mistralai import ChatMistralAI

    from answer.llm.chat import ChatModel

    name = model or _required("MISTRAL_MODEL")
    client = ChatMistralAI(
        model=name,
        api_key=_required("MISTRAL_API_KEY"),
        temperature=0,
        timeout=TIMEOUT_SECONDS,
        max_retries=0,
    )
    return ChatModel(name, client)


def _ollama(model: str | None) -> LanguageModel:
    """A model on this computer. It needs no key and no internet."""
    from langchain_ollama import ChatOllama

    from answer.llm.chat import ChatModel

    name = model or _required("OLLAMA_MODEL")
    client = ChatOllama(
        model=name,
        base_url=_required("OLLAMA_URL"),
        temperature=0,
        num_ctx=8192,  # room for the passages, the tools and their results
        keep_alive="30m",  # loading it again for every question would be slow
        client_kwargs={"timeout": LOCAL_TIMEOUT_SECONDS},
    )
    return ChatModel(name, client)


PROVIDERS = {"fake": _fake, "groq": _groq, "mistral": _mistral, "ollama": _ollama}


def create_language_model() -> LanguageModel:
    """LLM_PROVIDER is tried first, then each entry of LLM_FALLBACK in order.

    An entry is a provider, such as "mistral", or a provider and one of its
    models, such as "groq:openai/gpt-oss-20b".
    """
    first = os.environ.get("LLM_PROVIDER") or "fake"
    others = os.environ.get("LLM_FALLBACK", "").split(",")
    entries = [entry.strip() for entry in [first, *others] if entry.strip()]
    # dict.fromkeys removes repeats, so LLM_PROVIDER may also be in LLM_FALLBACK
    models = [_create(entry) for entry in dict.fromkeys(entries)]
    if len(models) == 1:
        return models[0]
    from answer.llm.fallback import FallbackModel

    return FallbackModel(models)


def _create(entry: str) -> LanguageModel:
    provider, _, model = entry.partition(":")
    if provider not in PROVIDERS:
        raise RuntimeError(f"Unknown language model: {provider}. Use one of {list(PROVIDERS)}")
    return PROVIDERS[provider](model or None)


def _required(setting: str) -> str:
    value = os.environ.get(setting)
    if not value:
        raise RuntimeError(f"Set {setting} in the .env file")
    return value

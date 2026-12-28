"""The interface the answer service requires from the retriever: ISearch."""

import httpx
from pydantic import BaseModel


class Passage(BaseModel):
    document_id: str
    file_name: str
    topic: str
    page: int
    text: str


class SearchResult(BaseModel):
    backend: str
    passages: list[Passage]


class RetrieverUnavailable(Exception):
    """The retriever did not answer."""


class RetrieverClient:
    def __init__(self, base_url: str, internal_key: str) -> None:
        self._http = httpx.Client(
            base_url=base_url, headers={"X-Internal-Key": internal_key}, timeout=30
        )

    def search(self, question: str) -> SearchResult:
        try:
            response = self._http.post("/search", json={"question": question, "top_k": 5})
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise RetrieverUnavailable("The search service is not responding") from error
        return SearchResult.model_validate(response.json())

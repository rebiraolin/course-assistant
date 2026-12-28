"""The interface ingestion requires from the retriever: IIndex."""

from uuid import UUID

import httpx

from ingestion.pdf import Passage


class RetrieverUnavailable(Exception):
    """The retriever did not accept the request."""


class RetrieverClient:
    def __init__(self, base_url: str, internal_key: str) -> None:
        # Embedding a long document on a CPU can take minutes
        self._http = httpx.Client(
            base_url=base_url, headers={"X-Internal-Key": internal_key}, timeout=600
        )

    def index(
        self, document_id: UUID, file_name: str, topic: str, passages: list[Passage]
    ) -> None:
        self._send(
            "POST",
            "/index",
            json={
                "document_id": str(document_id),
                "file_name": file_name,
                "topic": topic,
                "passages": [{"text": item.text, "page": item.page} for item in passages],
            },
        )

    def remove(self, document_id: UUID) -> None:
        self._send("DELETE", f"/index/{document_id}")

    def _send(self, method: str, path: str, **options) -> None:
        try:
            self._http.request(method, path, **options).raise_for_status()
        except httpx.HTTPError as error:
            raise RetrieverUnavailable("The search service is not responding") from error

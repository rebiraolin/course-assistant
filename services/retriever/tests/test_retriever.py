"""Every test using the client fixture runs once per vector store.

Together they are the contract each VectorStore must meet. Qdrant runs in
memory; pgvector uses the empty test database from docker-compose.test.yml.
"""

import os
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool
from qdrant_client import QdrantClient
from retriever.main import app, get_embedder, get_store
from retriever.mirrored_store import MirroredStore
from retriever.pgvector_store import PgVectorStore
from retriever.qdrant_store import QdrantStore
from retriever.store import Passage, StoreUnavailable

KEY = {"X-Internal-Key": "test-key"}


class WordEmbedder:
    """One number per known word, so matches are easy to predict."""

    words = ["interface", "docker", "testing"]
    size = 3

    def embed_question(self, text):
        return [text.lower().count(word) + 0.01 for word in self.words]

    def embed_passages(self, texts):
        return [self.embed_question(text) for text in texts]


def make_qdrant():
    return QdrantStore(QdrantClient(":memory:"), WordEmbedder.size)


@pytest.fixture
def pool():
    url = os.environ["TEST_DATABASE_URL"]
    assert url.endswith("/test"), "These tests empty the database they use"
    with psycopg.connect(url) as connection:
        connection.execute("DROP TABLE IF EXISTS retriever.passages")
    with ConnectionPool(url, min_size=1, max_size=2, open=True) as pool:
        yield pool


@pytest.fixture(params=["qdrant", "pgvector"])
def store(request):
    if request.param == "qdrant":
        return make_qdrant()
    return PgVectorStore(request.getfixturevalue("pool"), WordEmbedder.size)


@pytest.fixture
def client(monkeypatch, store):
    monkeypatch.setenv("INTERNAL_KEY", "test-key")
    app.dependency_overrides = {get_embedder: WordEmbedder, get_store: lambda: store}
    yield TestClient(app)
    app.dependency_overrides = {}


def index(client, document_id, *texts):
    passages = [{"text": text, "page": page} for page, text in enumerate(texts, start=1)]
    body = {"document_id": document_id, "file_name": "a.pdf", "topic": "T", "passages": passages}
    return client.post("/index", json=body, headers=KEY)


def search(client, question, **extra):
    response = client.post("/search", json={"question": question, **extra}, headers=KEY)
    assert response.status_code == 200
    return response.json()["passages"]


def test_best_match_comes_first_with_its_page(client):
    assert index(client, str(uuid4()), "docker images", "an interface").json() == {"indexed": 2}
    best = search(client, "what is an interface")[0]
    assert (best["text"], best["page"]) == ("an interface", 2)


def test_top_k_limits_results(client):
    index(client, str(uuid4()), "docker", "interface", "testing")
    assert len(search(client, "docker", top_k=2)) == 2


def test_indexing_again_replaces_old_passages(client):
    document_id = str(uuid4())
    index(client, document_id, "docker old", "docker older")
    index(client, document_id, "docker new")
    assert [item["text"] for item in search(client, "docker")] == ["docker new"]


def test_removing_one_document_keeps_the_others(client):
    removed, kept = str(uuid4()), str(uuid4())
    index(client, removed, "docker one")
    index(client, kept, "docker two")
    assert client.delete(f"/index/{removed}", headers=KEY).status_code == 204
    assert [item["document_id"] for item in search(client, "docker")] == [kept]


def test_nothing_indexed_gives_an_empty_list(client):
    assert search(client, "anything") == []


@pytest.mark.parametrize("headers", [{}, {"X-Internal-Key": "wrong"}])
def test_internal_key_is_required(client, headers):
    assert client.post("/search", json={"question": "x"}, headers=headers).status_code == 401


def test_scores_are_cosine_similarity(client):
    index(client, str(uuid4()), "docker", "interface")
    scores = [item["score"] for item in search(client, "docker")]
    assert scores[0] == pytest.approx(1, abs=0.001)
    assert scores[1] < 0.1


def test_mirrored_store_writes_to_all_and_searches_the_active_one(pool):
    qdrant, pgvector = make_qdrant(), PgVectorStore(pool, WordEmbedder.size)
    both = MirroredStore([qdrant, pgvector], active="pgvector")
    assert both.name == "pgvector"
    document_id = str(uuid4())
    vector = WordEmbedder().embed_question("docker")
    both.replace_document(document_id, [Passage(document_id, "a.pdf", "T", 1, "docker")], [vector])
    assert [len(store.search(vector, 5)) for store in (qdrant, pgvector)] == [1, 1]
    qdrant.remove_document(document_id)
    assert len(both.search(vector, 5)) == 1
    both.remove_document(document_id)
    assert both.search(vector, 5) == []


def test_unknown_backend_is_reported_clearly():
    with pytest.raises(ValueError, match="Unknown RETRIEVER_BACKEND: other"):
        MirroredStore([make_qdrant()], active="other")


def test_database_failure_becomes_store_unavailable(pool):
    store = PgVectorStore(pool, WordEmbedder.size)
    pool.close()
    with pytest.raises(StoreUnavailable):
        store.search([1, 0, 0], 5)

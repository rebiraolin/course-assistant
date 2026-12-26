# Retriever

Stores passages as vectors and finds the ones closest to a question. Qdrant and pgvector are interchangeable.

- **Provides:** index, search
- **Requires:** Embedding model (FastEmbed), Qdrant, pgvector
- **Contract:** `contracts/openapi/retriever.yaml`

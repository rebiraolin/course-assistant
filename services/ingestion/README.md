# Ingestion

Accepts course PDFs, extracts the text and splits it into passages.

- **Provides:** document upload and listing; events `document.ready`, `document.failed`
- **Requires:** Auth token check, Retriever index, PostgreSQL, Redis
- **Contract:** `contracts/openapi/ingestion.yaml`, `contracts/asyncapi.yaml`

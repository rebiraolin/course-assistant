# Contracts

These files define what each component offers. Code must follow them, not the
other way round. To change one, tell the owners of every component that uses it.

| Component | Port | Contract |
|---|---|---|
| Auth | 8001 | `openapi/auth.yaml` |
| Ingestion | 8002 | `openapi/ingestion.yaml` |
| Retriever | 8003 | `openapi/retriever.yaml` |
| Answer | 8004 | `openapi/answer.yaml` |
| Notification | 8005 | `openapi/notification.yaml` |
| Report | 8006 | `openapi/report.yaml` |
| MCP calendar | 8011 | `mcp-tools.md` |
| MCP course files | 8012 | `mcp-tools.md` |
| Events (Redis) | 6379 | `asyncapi.yaml` |

## Rules

- **Users** send `Authorization: Bearer <token>`. A service checks the token by
  calling Auth `GET /auth/me`, so only Auth knows how tokens work.
- **Services** calling each other's internal endpoints send `X-Internal-Key`.
- **Errors** use FastAPI's standard shape: `{"detail": ...}`.
- **Events** can arrive twice. Consumers ignore an `event_id` they have seen.

## Direct call or event?

- **Direct call** when the caller needs the result: Answer waits for `search`.
- **Event** when it does not: Answer never waits for Report.

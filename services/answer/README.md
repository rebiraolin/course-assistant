# Answer

Answers questions from retrieved passages, with sources. The language model sits behind an adapter so it can be swapped.

- **Provides:** ask, rate; events `question.answered`, `answer.rated`
- **Requires:** Auth token check, Retriever search, language model, MCP tools, PostgreSQL, Redis
- **Contract:** `contracts/openapi/answer.yaml`, `contracts/asyncapi.yaml`

# AI Course Assistant

Answers students' questions from their own course PDFs and shows the page each
answer came from. The retriever, the language model and the tools are
replaceable components.

SWEG5107 Software Component Design, project P9, Section C, Group 2.

| Member | Component |
|---|---|
| Kidist Alemayehu | Ingestion |
| Mikiyas Mechalo | Auth and the shared code |
| Paul Bereket | Notification and the MCP tool servers |
| Philipos Hailu | Report and the data analysis |
| Rajaf Dereje | Retriever |
| Rebira Oli | Answer and the language models |

The web app, the contracts and the whole-system tests were built together. The
[project document](docs/project-document.docx) describes the design.

![Component diagram](docs/diagrams/component-diagram.svg)

## Run it

You need Docker Desktop.

```
cp .env.example .env
docker compose up -d --build --wait
```

Then open http://localhost:8501.

1. Log in as the instructor. The sample login is in `.env`
   (`INSTRUCTOR_EMAIL` and `INSTRUCTOR_PASSWORD`).
2. On **Documents**, upload `samples/component-basics.pdf`.
3. Log out and create a student account. **Alerts** shows the new document.
4. On **Ask**, ask "What is a required interface?". The source should be page 2.
   Rate the answer.
5. Log in as the instructor again and open **Usage report**.

| | Student | Instructor |
|---|---|---|
| Ask and rate answers, see alerts and the document list | Yes | Yes |
| Upload and delete documents | No | Yes |
| See and export the usage report | No | Yes |

Changing the instructor's password in `.env` after the first start has no
effect, because the account already exists.

The first build downloads several hundred megabytes, so it can take a while.

### Swap a part

Change a line in `.env`, then run `docker compose up -d --wait` again. No code
changes and no new uploads are needed.

| Setting | Choices |
|---|---|
| `RETRIEVER_BACKEND` | `qdrant`, `pgvector` |
| `LLM_PROVIDER` | `fake`, `groq`, `mistral`, `ollama` |
| `LLM_FALLBACK` | Models to try, in order, when the first cannot answer. Example: `groq:openai/gpt-oss-20b,ollama` |

`fake` is the default. It copies the best-matching sentence, so it works without
a key or internet. For real answers, create a key and put it in `.env`:

- Groq: https://console.groq.com/keys, then `GROQ_API_KEY`
- Mistral: https://console.mistral.ai, then `MISTRAL_API_KEY`

Mistral needs a paid plan or prepaid credits; without them it refuses every
request. The page shows which model wrote each answer.

With these, your question, the passages found for it and any tool results are
sent to that company, so only upload material you may share.

**Ollama** runs a model on your own computer: free, private and without internet.
Install it from https://ollama.com, keep it running, and download the model once
with `ollama pull qwen2.5:7b` (4.7 GB). Without a graphics card, expect 10 to 35
seconds per answer.

### Try the MCP tools

Ask "When is my next exam?" or "Which files are there?". The dates are made up;
they are in `services/mcp-servers/calendar/events.json`. After changing them, run
`docker compose up -d --build --wait`.

To add another tool server, add its address to `MCP_SERVER_URLS` in
`docker-compose.yml`. The Answer service discovers its tools by itself.

### Run the tests

You need Docker and Python 3.9 or newer. No API key is needed.

```
python tests/run.py
```

| Kind | What it checks | Run only this |
|---|---|---|
| Unit | Each component on its own | `python tests/run.py unit` |
| Contract and integration | The whole system: every reply, event and tool must match `contracts/` | `python tests/run.py integration` |

The integration tests run twice, once with Qdrant and once with pgvector. They
use a throwaway copy of the system with its own data, so yours is not touched.
GitHub runs the same command on every push (`.github/workflows/tests.yml`).

To test one component while working on it:

```
docker compose -f docker-compose.test.yml run --rm --build answer
```

### If something goes wrong

| Problem | What to do |
|---|---|
| A service does not start | `docker compose logs answer` (or another service name) shows why |
| "Set GROQ_API_KEY in the .env file" in those logs | Add the key, or set `LLM_PROVIDER=fake` |
| "port is already allocated" | Another program uses that port. Stop it, or change the port in `docker-compose.yml` or `.env` |
| A download fails during the build | Run the same command again. Finished steps are kept |

### Known limits

- The PDF report can only print Latin letters. Topics in other alphabets, such
  as Amharic, appear as "?" there. The Excel report shows them correctly.
- Reloading the web page logs you out.
- If Redis is down, answers still work, but those questions are missing from the
  usage report.

### Storage

| Store | Address on your machine | Used for |
|---|---|---|
| PostgreSQL + pgvector | `localhost:5434` | Users, documents, reports, second vector store |
| Qdrant | `localhost:6333/dashboard` | Main vector store |
| Redis | `localhost:6379` | Events between components |

`docker compose down` stops everything and keeps the data.
`docker compose down -v` also **deletes** the data.

## Where things are

| Folder | Contents |
|---|---|
| `contracts/` | The agreed interfaces. Read `contracts/README.md` first |
| `services/` | One folder per component, each with its own README. `common/` is code they share |
| `web/` | Streamlit user interface |
| `infra/` | Database set-up |
| `samples/` | A small PDF for trying the system |
| `tests/` | Contract and integration tests, and the test runner |
| `analysis/` | Python notebook that analyses made-up usage data |
| `docs/` | Component diagram, project document and slides |

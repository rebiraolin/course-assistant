# MCP tool contracts

Both servers use the Model Context Protocol over streamable HTTP, at `/mcp`.
MCP clients discover these tools at run time, so Answer needs no
tool-specific code.

## Calendar server (port 8011)

### `get_events`

| Input | Type | Required | Meaning |
|---|---|---|---|
| `from_date` | date, `YYYY-MM-DD` | no | Defaults to today |
| `to_date` | date, `YYYY-MM-DD` | no | No limit if left out |
| `kind` | `exam`, `assignment` or `lecture` | no | All kinds if left out |

Returns, ordered by date:

```json
{"events": [{"title": "Final exam", "kind": "exam", "date": "2027-01-20", "location": "Block 57"}]}
```

## Course files server (port 8012)

### `list_files`

| Input | Type | Required | Meaning |
|---|---|---|---|
| `topic` | text | no | Part of a topic name, in any case. All topics if left out |

Returns only documents that are ready to search:

```json
{"files": [{"document_id": "6f1c1f0e-3f0b-4a55-9d0c-0a4b7a1d2c3e", "file_name": "Chapter 3.pdf", "topic": "Interfaces", "pages": 42}]}
```

All dates and files shown here are made-up examples.

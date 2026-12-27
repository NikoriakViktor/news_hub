---
title: "FastAPI Docs: Swagger UI at /docs and OpenAPI Explained"
description: "Where the FastAPI /docs page comes from: an OpenAPI schema built from types, plus summary, tags and responses, common mistakes and docs in production."
---

# FastAPI Docs: Swagger UI at /docs and OpenAPI Explained

**In short.** FastAPI creates the documentation itself: the `/docs` page (Swagger UI) shows all the addresses and lets you try them in the browser, and `/openapi.json` gives the same description to programs. Everything comes from the code: types, models and decorator parameters, so the description does not fall behind the API.

## Plain Python first { #plain-python }

The notes API can already read, create, change and delete. Taras asks: "And where can I see which addresses and parameters there are?" Dmytro could write him a list.

Without a framework, documentation is written apart from the code: in a README, in a wiki, or in a dictionary next to it:

```python title="plain_docs.py"
# Documentation apart from the code: a dictionary or a README
DOCS = {
    "GET /notes": {"limit": "ціле число 1–100, за замовчуванням 10"},
}


def list_notes(limit: int = 10) -> tuple[int, object]:
    if not 1 <= limit <= 50:              # the limit was changed to 50, DOCS was forgotten
        return 400, {"error": "limit від 1 до 50"}
    return 200, []


print("документація:", DOCS["GET /notes"]["limit"])
print("клієнт вірить документації, просить limit=60 ->", *list_notes(60))
```

```text
документація: ціле число 1–100, за замовчуванням 10
клієнт вірить документації, просить limit=60 -> 400 {'error': 'limit від 1 до 50'}
```

The output says: "documentation: an integer 1–100, default 10", and "the client trusts the documentation and asks for limit=60" gets `400` with "limit from 1 to 50". The code and the description are two different places. Dmytro changed one, forgot the other, and Taras gets an error on a request that the documentation allows.

## The problem { #problem }

A client of an API needs to know the contract: addresses, methods, parameters, the format of the body, the possible responses. A document written by hand goes out of date with the first change of the code, like `DOCS` above. And without a machine-readable description you cannot generate a client, import the API into Postman, or check the contract in CI.

## How FastAPI solves it { #solution }

The limit is written **once**, in the code: `limit: Annotated[int, Query(ge=1, le=50, description="скільки нотаток віддати")] = 10` (the description means "how many notes to return"). FastAPI puts it into the API description by itself:

```json
{"name": "limit", "in": "query", "required": false,
 "schema": {"type": "integer", "maximum": 50, "minimum": 1, "description": "скільки нотаток віддати",
            "default": 10, "title": "Limit"},
 "description": "скільки нотаток віддати"}
```

You changed `le=50`, and the description changed too. They have no way to drift apart.

## The mental model { #mental-model }

**OpenAPI** is a standard for a machine-readable description of an HTTP API in JSON or YAML. FastAPI does not ask you to write it separately: it **assembles the description from what is already in the code** and serves it at `/openapi.json`. Swagger UI (`/docs`) and ReDoc (`/redoc`) are just two "readers" of this JSON.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph CODE ["code"]
        direction TB
        R["routes<br>method + path"]
        T["parameter types<br>Query, Path"]
        M["Pydantic models<br>Field(description=)"]
        D["summary, tags,<br>docstring, responses"]
    end
    J["/openapi.json"]
    CODE --> J
    J --> S["/docs<br>Swagger UI"]
    J --> RD["/redoc"]
    J --> PM["Postman,<br>client generators"]

    class R,T,M,D step
    class J warning
    class S,RD,PM success
```

## What comes from where { #mapping }

| In the code | In OpenAPI | Example |
|---|---|---|
| `FastAPI(title=, version=, description=)` | `info` | `"title": "Нотатки"` |
| `@app.post("/notes")` | `paths./notes.post` | — |
| `summary="..."` | the operation's `summary` | without it, from the function name: `get_note` → `Get Note` |
| the function's docstring | the operation's `description` (Markdown) | — |
| `tags=["notes"]`, `openapi_tags=[...]` | groups in `/docs` | `notes`, `system` |
| function parameters | `parameters` with `in: path/query/header` and `schema` | `{'type': 'integer', 'title': 'Note Id'}` |
| body model | `requestBody` → `$ref` to a schema | `#/components/schemas/NoteCreate` |
| `Field(min_length=, ge=, description=)` | `minLength`, `minimum`, `description` in the schema | — |
| `status_code=201` | the status code of a successful response | `'201'` |
| `responses={404: {...}}` | additional responses | `'404'` |
| any validation | a `422` response with `HTTPValidationError` | added by itself |
| function name + path + method | `operationId` | `create_note_notes_post` |

## A minimal example { #minimal }

```python title="ex_openapi.py"
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Нотатки", version="1.0.0",
              openapi_tags=[{"name": "notes", "description": "Нотатки"}])
NOTES = {1: {"id": 1, "title": "Купити молоко", "done": False}}


class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100, description="текст нотатки")
    done: bool = Field(False, description="чи виконано")


class Note(NoteCreate):
    id: int = Field(ge=1, description="номер нотатки, дає сервер")


@app.post("/notes", status_code=201, tags=["notes"], summary="Створити нотатку")
def create_note(note: NoteCreate) -> Note:
    """Creates a note. **Markdown** in the docstring becomes the description in /docs."""
    return Note(id=2, **note.model_dump())


@app.get("/notes/{note_id}", tags=["notes"],
         responses={404: {"description": "такої нотатки немає"}})
def get_note(note_id: int) -> Note:
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return Note(**NOTES[note_id])
```

```python
s = TestClient(app).get("/openapi.json").json()
op = s["paths"]["/notes"]["post"]
print(op["summary"], "|", op["description"], "|", op["operationId"])
print(sorted(op["responses"]), op["requestBody"]["content"]["application/json"]["schema"])
one = s["paths"]["/notes/{note_id}"]["get"]
print(one["summary"], one["parameters"][0]["schema"], sorted(one["responses"]))
print(s["components"]["schemas"]["Note"])
```

```text
Створити нотатку | Створює нотатку. **Markdown** у docstring стає описом у /docs. | create_note_notes_post
['201', '422'] {'$ref': '#/components/schemas/NoteCreate'}
Get Note {'type': 'integer', 'title': 'Note Id'} ['200', '404', '422']
{'properties': {'title': {'type': 'string', 'maxLength': 100, 'minLength': 1, 'title': 'Title', 'description': 'текст нотатки'}, 'done': {'type': 'boolean', 'title': 'Done', 'description': 'чи виконано', 'default': False}, 'id': {'type': 'integer', 'minimum': 1.0, 'title': 'Id', 'description': 'номер нотатки, дає сервер'}}, 'type': 'object', 'required': ['title', 'id'], 'title': 'Note'}
```

The output above comes from the original Ukrainian example, so its summary and descriptions are in Ukrainian: `Створити нотатку` is "Create a note", and the long `description` is the docstring ("Creates a note. Markdown in the docstring becomes the description in /docs"). `"Нотатки"` in the code means "Notes".

- The `422` response appeared by itself, because the endpoint has something to check.
- `responses={404: ...}` only **describes** a response. The code itself has to return the `404` (`raise HTTPException(status_code=404, ...)`): OpenAPI does not check that the server does what is described.
- The `Field` constraints became part of the schema (`minLength`, `maxLength`, `minimum`). The client and client generators see them.

## Further on, in the news { #news-hub }

On a bigger project, the news aggregator, `/docs` already shows three groups: news, news collection and service addresses. The description of the aggregator on [step 1](../tutorials/01_fastapi_basics/openapi_and_postman.md): 6 operations in three groups, 7 schemas.

```text
GET    /api/news          ['news'] Список новин
DELETE /api/news          ['news'] Видалити всі новини
POST   /api/scrape        ['scrape'] Зібрати новини
...
['HTTPValidationError', 'NewsItem', 'PageResult', 'ScrapeReport', 'ScrapeRequest', 'Stats', 'ValidationError']
```

Here every operation has a `summary` set (`"Видалити всі новини"`, "Delete all news"), and a full description through `description=...` in each decorator. Without `summary`, FastAPI would make one from the function name: `delete_all_news` → `Delete All News`. For an API that people read, it is worth setting `summary` on all operations.

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| an endpoint returns a `dict` without a model or an annotation | in `/docs` the response is "string" or an empty schema | `response_model=` or `-> Model` |
| `HTTPException(404)` in the code but not in `responses` | the client does not know that `404` can happen | `responses={404: {"description": ...}}` |
| the same function names in different modules | duplicate `operationId`s, warnings and confusion in generated clients | unique names or `operation_id=` |
| field descriptions in comments instead of `Field(description=)` | `/docs` does not show them | `Field(description=...)` |

## Debugging { #debugging }

- `/openapi.json` in a browser, or `app.openapi()` in Python, shows how FastAPI understood the code. When `/docs` does not look the way you expect, look for the reason there.
- `app.openapi_schema = None` resets the cached description after you change the routes in the same Python session (for example, in a notebook).

## Security { #security }

- `/docs` shows **all** endpoints, including service ones. For an API that must not be public, turn the documentation off: `FastAPI(docs_url=None, redoc_url=None, openapi_url=None)`, or close it behind nginx.
- A description is not protection: the fact that an endpoint is not in `/docs` (`include_in_schema=False`) does not make it unreachable.

## Questions { #questions }

1. Where does the summary of an operation come from if you did not set it?
2. You described `responses={404: ...}`. Will the server return `404` by itself?
3. Why is there `minLength: 1` in the `Note` schema?
4. How do you remove `/docs` from a production server?

??? success "Answers"

    1. From the function name: `get_note` → `Get Note`.
    2. No, it is only a description. The code has to raise `HTTPException(404, ...)` itself.
    3. From `Field(min_length=1)`: Pydantic constraints go into the JSON Schema.
    4. `FastAPI(docs_url=None, redoc_url=None, openapi_url=None)`, or close the addresses on the proxy.

## What's next { #next }

[FastAPI Depends: Dependency Injection with Examples](dependencies.md): how an endpoint gets resources and checks without creating them itself, and why their parameters also appear in `/docs`.

**Sources:** [OpenAPI Specification](https://spec.openapis.org/oas/latest.html); FastAPI — [Metadata and Docs URLs](https://fastapi.tiangolo.com/tutorial/metadata/), [Path Operation Configuration](https://fastapi.tiangolo.com/tutorial/path-operation-configuration/), [Additional Responses in OpenAPI](https://fastapi.tiangolo.com/advanced/additional-responses/).

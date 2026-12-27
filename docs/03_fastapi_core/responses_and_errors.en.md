---
title: "FastAPI Response Model, Status Codes and HTTPException"
description: "Control the response in FastAPI: response_model hides extra fields, status_code sets 201 and 204, HTTPException returns 404, and a handler catches your own errors."
---

# FastAPI Response Model, Status Codes and HTTPException

**In short.** `response_model` decides which fields the client sees, and `status_code` sets the success code, for example `201` for creation. For an error write `raise HTTPException(404, ...)`, not `return`. Your program's own errors are turned into an HTTP response by `@app.exception_handler`.

> **What you will take away from this chapter.** So far we looked at what comes **to** the server. Now at what goes **back**: how not to hand internal fields to the client, which code to set on creation and deletion, how to say "not found", and how to turn a domain error ("the note is already being edited") into a clear HTTP response. Code: [`examples/fastapi_core/responses_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/responses_demo.py), versions: FastAPI 0.168.4.

## Story: an extra field in the response { #story }

In the storage every note has an internal field `secret`: Dmytro added it for himself, not for clients ([the same story in the notes](../notes_tutorial/03_writing.md#response-model)). The endpoint returns the note as a dictionary, the way it lies in the storage:

```python
@app.get("/raw/notes/{note_id}")
def get_raw(note_id: int) -> dict:
    return NOTES[note_id].model_dump()
```

```text
   GET /raw/notes/1                   → 200 {'id': 1, 'title': 'Купити молоко', 'done': False, 'secret': 'внутрішнє'}
```

(`Купити молоко` means "Buy milk", `внутрішнє` "internal".)

??? question "Think: why is this a problem if Taras simply does not show `secret` in the app?"
    Because the response is seen not only by Taras's app. Anyone can open the address in a browser or with `curl` and read everything the server sent. "The client does not show it" is not protection. Today it is an internal mark, tomorrow it is a password hash or Olena's email. This is item API3 of OWASP, excessive data exposure ([OWASP API Top 10](../08_security/owasp_api_top10.md)).

The rule: **the server itself decides which fields to send**, and does not rely on the client.

## Step 1. A response model { #response-model }

Let's describe what the client **is supposed** to see with a separate model. And let the function return the full internal object:

```python
class Note(BaseModel):             # what the client sees
    id: int
    title: str
    done: bool


class NoteInternal(Note):          # what lies in the storage
    secret: str


@app.get("/notes/{note_id}", response_model=Note)
def get_note(note_id: int) -> NoteInternal:
    ...
    return NOTES[note_id]
```

```text
   GET /notes/1                       → 200 {'id': 1, 'title': 'Купити молоко', 'done': False}
```

`response_model=Note` is a filter on the way out: FastAPI passes the function's result through `Note`, and only its fields get into the JSON. `secret` is gone.

??? question "Think: why write both `-> NoteInternal` and `response_model=Note`? Is one not enough?"
    They answer two different readers. `-> NoteInternal` is the truth for Python and mypy: the function really returns the internal object, and the editor will suggest its fields. `response_model=Note` is the contract for the client: what goes over the network and what is described in `/docs`.

    If the two are the same, the `-> Note` annotation is enough: FastAPI uses it as the response model. `response_model` is needed exactly when the public shape **differs** from what the function returns. This is what the FastAPI documentation advises.

A response model does three things at once: it **filters** (extra fields go away), **checks** (are all required fields really there) and **documents** (the schema in `/docs`).

### When the function returned the wrong thing { #response-validation }

What if the function forgot a field?

```python
@app.get("/broken/notes/{note_id}", response_model=Note)
def get_broken(note_id: int) -> dict:
    return {"id": note_id, "title": "Купити молоко"}  # done was forgotten
```

```text
   GET /broken/notes/1                → 500 'Internal Server Error'
```

And in the server log:

```text
ResponseValidationError
1 validation error:
  {'type': 'missing', 'loc': ('response', 'done'), 'msg': 'Field required', 'input': {'id': 1, 'title': 'Купити молоко'}}
```

??? question "Think: why `500` here and not `422`, as with a bad request body?"
    Because the **server** made the mistake, not the client. `422` means "your data did not pass the check, fix the request". Here the client could not fix anything: broken code returned an incomplete response. That is why it is `500`, and the details go only to the server log, not to the client. `loc` starts with `response`, and that is a hint where to look.

## Step 2. Success codes: `201` and `204` { #status-codes }

Not every success is `200`. Creating a new resource is `201 Created`, and it is good to say where it lives now (the `Location` header). A deletion after which there is nothing to show is `204 No Content`, without a body.

```python
@app.post("/notes", status_code=status.HTTP_201_CREATED, response_model=Note)
def create_note(note: NoteCreate, response: Response) -> NoteInternal:
    note_id = max(NOTES, default=0) + 1
    NOTES[note_id] = NoteInternal(id=note_id, secret="внутрішнє", **note.model_dump())
    response.headers["Location"] = f"/notes/{note_id}"
    return NOTES[note_id]


@app.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: int) -> None:
    if NOTES.pop(note_id, None) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Нотатку {note_id} не знайдено")
```

```text
   POST /notes                        → 201 {'id': 2, 'title': 'Купити хліб', 'done': False} Location=/notes/2
   DELETE /notes/2                    → 204 ''
   DELETE /notes/2 (вдруге)           → 404 {'detail': 'Нотатку 2 не знайдено'}
```

(`Купити хліб` means "Buy bread", `вдруге` "the second time", and `Нотатку 2 не знайдено` "Note 2 not found".)

- `status_code=` in the decorator is the code of a **successful** response. Errors are set differently (step 3).
- `status.HTTP_201_CREATED` is the same as `201`, but with a name: it reads more easily and does not allow typos.
- `response: Response` in the parameters is for adding a header. FastAPI passes this object in by itself and merges the headers into the response.

Which code to set when, and why, is in [HTTP Status Codes for REST APIs: List and When to Use](../01_http_and_rest/status_codes.md).

## Step 3. An error is a `raise`, not a `return` { #http-exception }

Taras asks for note number 7, which does not exist. Dmytro's first attempt:

```python
@app.get("/wrong/notes/{note_id}")
def get_wrong(note_id: int) -> dict:
    if note_id not in NOTES:
        return {"error": "not found"}
    ...
```

```text
   GET /wrong/notes/7                 → 200 {'error': 'not found'}
```

??? question "Think: what will Taras's code see if it checks only the status code?"
    `200 OK`, "all good". The app will try to show a note with an `error` field instead of a title. Caches will decide that this is an ordinary page and store it. Monitoring will not see a single error. An error wrapped in `200` hides from everyone who looks at the code, and almost everyone looks at it.

The right way is to **raise** an `HTTPException` with a code:

```python
@app.get("/notes/{note_id}", response_model=Note)
def get_note(note_id: int) -> NoteInternal:
    if note_id not in NOTES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]
```

```text
   GET /notes/7                       → 404 {'detail': 'Нотатку 7 не знайдено'}
```

Why `raise` and not `return`? An exception interrupts a function **from anywhere**, even from deep inside another function or dependency, and FastAPI turns it into a response. `return` works only in the endpoint itself. The same `raise HTTPException(401)` is used in the dependencies that check access: [Dependencies](dependencies.md).

## Step 4. Your own domain error { #exception-handler }

Olena started editing a note on her phone and then opened it on her tablet as well. So that one device does not wipe out the changes of the other, the code has a rule: a note that is already being edited cannot be opened for editing a second time. The function `start_editing` knows nothing about HTTP, and that is how it should be: it is called both from the API and from a nightly script that cleans up old notes.

```python
class NoteLocked(Exception):
    def __init__(self, note_id: int, until: str) -> None:
        self.note_id, self.until = note_id, until


def start_editing(note_id: int) -> None:         # "deep in the code": knows nothing about HTTP
    raise NoteLocked(note_id, until="18:05")
```

For simplicity, `start_editing` here always finds the note busy: we are interested in what happens to the exception.

??? question "Think: if `start_editing` raises `NoteLocked` and the endpoint does not catch it, what will Taras get?"
    `500 Internal Server Error`: FastAPI does not know what this exception is, so it treats it as a server failure. In fact it is an ordinary situation with a clear meaning, "conflict, try later". It has to be translated into the language of HTTP.

The translator is an **exception handler**. It is registered once for the whole application:

```python
@app.exception_handler(NoteLocked)
async def note_locked_handler(request: Request, exc: NoteLocked) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_409_CONFLICT,
                        content={"detail": f"нотатку {exc.note_id} редагують на іншому пристрої до {exc.until}"},
                        headers={"Retry-After": "300"})


@app.post("/notes/{note_id}/edit")
def edit_note(note_id: int) -> dict:
    start_editing(note_id)
    return {"ok": True}
```

```text
   POST /notes/1/edit                 → 409 {'detail': 'нотатку 1 редагують на іншому пристрої до 18:05'} Retry-After=300
```

(The message in the response reads "note 1 is being edited on another device until 18:05".)

The `edit_note` endpoint contains no `try` at all. The domain code raises its own exception, the handler translates it into `409` once, and so it goes in every endpoint where this situation can happen.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;

    subgraph T1 ["1 · endpoint"]
        direction LR
        a1["POST /notes/1/edit"] --> a2["edit_note(1)"]
    end
    subgraph T2 ["2 · domain code"]
        direction LR
        b1["start_editing(1)"] --> b2["raise NoteLocked"]
    end
    subgraph T3 ["3 · FastAPI looks for a handler"]
        direction LR
        c1{"is there an exception_handler<br>for NoteLocked?"} -->|yes| c2["note_locked_handler"]
        c1 -->|no| c3["500"]
    end
    subgraph T4 ["4 · response"]
        direction LR
        d1["409 + detail<br>+ Retry-After"]
    end
    T1 --> T2 --> T3 --> T4

    class a1,a2,b1 step
    class b2 error
    class c1 decision
    class c2,d1 success
    class c3 error
```

One error format for the whole API (with the fields `type`, `title`, `status`, `detail`) is the RFC 9457 standard, and handlers are exactly the place where it is introduced: [Error format](../01_http_and_rest/errors.md).

## What the documentation sees { #openapi }

```text
   POST /notes responses: ['201', '422']
   схема 201: {'$ref': '#/components/schemas/Note'}
```

(`схема 201` means "schema for 201".)

FastAPI described `201` with the `Note` model and `422` for a bad body by itself. But `404` and `409` are not in the description: FastAPI cannot guess which `raise`s are in the code. They are added with the `responses=` parameter, which is the next topic: [OpenAPI](openapi.md).

## Later, in the news project { #news-hub }

In the news aggregator the same four techniques work on real cases: a duplicate news item, a failure of the language model. The diagram shows the path of a request there; `422` and `404` on it are the same as in the notes.

!!! tip "Interactive diagram"
    [The path of one request in FastAPI: middleware, router, dependencies, Pydantic, 200 / 422 / 404 / 429](../interactive/fastapi_request_flow.html){ target=_blank }

| Technique | Where |
|---|---|
| `response_model=list[NewsItem]`, `ScrapeReport`, `Stats` | [step 2](../tutorials/02_typing_pydantic/newsitem_in_api.md#docs); in [step 1](../tutorials/01_fastapi_basics/pains.md#docs), `list[dict]` and what comes of it |
| input `NewsCreate`, output `NewsOut` (with `id`) | [step 3](../tutorials/03_sqlalchemy_alembic/crud.md) |
| `HTTPException(404)` and `409` for a duplicate `url` | `GET /api/news/{news_id}`, `POST /api/news` ([step 3](../tutorials/03_sqlalchemy_alembic/crud.md)) |
| `status_code=201`, `204` | creating and deleting a news item (step 3) |
| `@app.exception_handler(LLMError)` | a language model error → `502`, an open circuit breaker → `503` with `Retry-After` ([step 7](../tutorials/07_llm_api/endpoints_and_tests.md)) |

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| one model for input and output with fields like `password` | the secret is returned to the client | separate `XxxIn` and `XxxOut`, `response_model` |
| `return {"error": "not found"}` | the client gets `200` | `raise HTTPException(404, ...)` |
| `HTTPException` in domain code | business logic depends on HTTP, you cannot call it from a script | your own exception + `exception_handler` |
| `status_code=201` for an error | `status_code` in the decorator is only for success | `raise HTTPException(...)` |
| a body in a `204` response | breaks HTTP; clients may fail | `-> None`, return nothing |
| exception details in `detail` for `500` | the client sees the internal structure | a general message; details go to the log |

## Debugging { #debugging }

- `500` and `ResponseValidationError` in the log mean the function returned the wrong shape. `loc` starts with `response`: look which field is missing.
- A field does not appear in the response? It is not in the response model. A response model filters silently.
- `/openapi.json` → `paths` → `responses` shows which codes FastAPI knows for an endpoint.

## Security { #security }

- **A response model is a filter.** Do not return ORM objects and internal dictionaries without one.
- **`500` tells no details.** The exception text and traceback go only to the server log.
- **`404` or `403`?** If the very fact that a resource exists is a secret (someone else's note), answer `404` even when the resource is there but access is not. In detail: [Authorization](../08_security/authorization.md).

## Check yourself { #questions }

1. What does `response_model` do if the function returns an object with extra fields? And if a field is missing?
2. When do you need `response_model`, and when is the `-> Model` annotation enough?
3. Why is the "not found" error raised with `raise HTTPException` and not returned with `return`?
4. How does `422` differ from a `500` with `ResponseValidationError`?
5. Why have your own exception and an `exception_handler` if you can raise `HTTPException(409)` right in `start_editing`?

??? success "Answers"

    1. It drops extra fields. If a field is missing: `500` and `ResponseValidationError` in the log.
    2. `response_model` when the public shape differs from what the function returns. If they are the same, `-> Model` is enough.
    3. `return` would give `200` with an error in the body. `raise` interrupts execution from anywhere, and FastAPI turns the exception into a response with the right code.
    4. `422` is the client's error: its data did not pass the check. `500` is the server's error: the code returned an incomplete response.
    5. So that the domain code does not depend on HTTP: it can be called from a script or a test, and the translation into `409` lives in one place.

## What's next { #next }

[OpenAPI: describing the API from code](openapi.md): how everything you declared (parameters, body, responses) becomes the `/docs` documentation, and how to add what FastAPI cannot see by itself.

**Sources:** FastAPI — [Response Model](https://fastapi.tiangolo.com/tutorial/response-model/), [Extra Models](https://fastapi.tiangolo.com/tutorial/extra-models/), [Response Status Code](https://fastapi.tiangolo.com/tutorial/response-status-code/), [Handling Errors](https://fastapi.tiangolo.com/tutorial/handling-errors/), [Response — Change Headers](https://fastapi.tiangolo.com/advanced/response-headers/).

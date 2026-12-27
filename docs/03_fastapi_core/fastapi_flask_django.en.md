---
title: "FastAPI vs Django vs Flask: Which Should You Use?"
description: "FastAPI vs Django vs Flask on one API written three ways: validation, docs, database and async compared, with a table of what to choose for which task."
---

# FastAPI vs Django vs Flask: Which Should You Use?

**In short.** For a site with pages, login and an admin take Django. For a separate API that does a lot of network work take FastAPI. For a small service with a few pages Flask is enough. Choose by what the framework does for you, not by speed.

## The problem { #problem }

Python has three popular web frameworks, and comparisons on the internet often come down to "FastAPI is the fastest". But people do not choose by speed. It matters more **what the framework does for you**: who checks the input data, where the API documentation comes from, whether there is a database and an admin, and how asynchrony works. The easiest way to see this is one and the same API written in three ways.

## The mental model { #mental-model }

Three frameworks are three answers to the question "how many decisions to make for the developer".

| | Django | Flask | FastAPI |
|---|---|---|---|
| Year, author | 2005 (in-house since 2003), Lawrence Journal-World | 2010, Armin Ronacher | 2018, Sebastián Ramírez |
| Approach | "batteries included": ORM, migrations, admin, authentication, templates, forms | a microframework: routes, request/response, Jinja2 templates; you choose the rest yourself | a framework made for APIs: Python types → validation, serialization, documentation |
| What it stands on | its own stack | Werkzeug (WSGI) + Jinja2 | Starlette (ASGI) + Pydantic |
| Server protocol | WSGI; ASGI since 3.0 | WSGI | ASGI |
| Routes | a URLConf table (`urlpatterns`) | `@app.route` decorators, `@app.get` since 2.0 | `@app.get`, `@app.post` decorators |
| Data checking | `forms.Form`, model validators; for an API, DRF or Django Ninja | by hand or with a library (marshmallow, Pydantic) | Pydantic from annotations, an error is `422` |
| OpenAPI and `/docs` | none; the drf-spectacular or Ninja packages | none; packages such as flask-smorest | out of the box: `/openapi.json`, `/docs`, `/redoc` |
| Dependency injection | none | none (there are `g`, `current_app`) | `Depends` |
| Database | built-in ORM + migrations + admin | none: usually SQLAlchemy (Flask-SQLAlchemy) | none: SQLAlchemy or SQLModel (by the author of FastAPI) |

## The same API in three ways { #same-api }

The code is in [`examples/frameworks_compared`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/frameworks_compared). The rules are the same: `title` is a string of 1 to 200 characters, `priority` is an integer from 1 to 4, `limit` is an integer from 1 to 100.

=== "FastAPI"

    ```python title="fastapi_app.py"
    class NoteIn(BaseModel):
        title: str = Field(min_length=1, max_length=200)
        priority: int = Field(1, ge=1, le=4)


    @app.get("/api/notes")
    def list_notes(limit: Annotated[int, Query(ge=1, le=100)] = 10) -> list[dict]:
        return NOTES[:limit]


    @app.post("/api/notes", status_code=201)
    def create_note(note: NoteIn) -> dict:
        NOTES.append({"id": len(NOTES) + 1, **note.model_dump()})
        return NOTES[-1]
    ```

    The rules are written in the types. Only checked data reaches the body of the function.

=== "Flask"

    ```python title="flask_app.py"
    @app.get("/api/notes")
    def list_notes():
        limit = request.args.get("limit", 10, type=int)   # "abc" → silently becomes 10
        if not 1 <= limit <= 100:
            return jsonify(error="limit: від 1 до 100"), 400
        return jsonify(NOTES[:limit])


    @app.post("/api/notes")
    def create_note():
        data = request.get_json(silent=True) or {}
        errors = {}
        title = data.get("title")
        if not isinstance(title, str) or not 1 <= len(title) <= 200:
            errors["title"] = "рядок від 1 до 200 символів"
        priority = data.get("priority", 1)
        if not isinstance(priority, int) or not 1 <= priority <= 4:
            errors["priority"] = "ціле від 1 до 4"
        if errors:
            return jsonify(errors=errors), 400
        NOTES.append({"id": len(NOTES) + 1, "title": title, "priority": priority})
        return jsonify(NOTES[-1]), 201
    ```

    The data is taken out of `request` by hand, and every rule is an `if`. You invent the error format yourself. The Ukrainian messages mean "`limit`: from 1 to 100", "a string of 1 to 200 characters" and "an integer from 1 to 4".

=== "Django"

    ```python title="django_app.py (abridged)"
    class NoteForm(forms.Form):
        title = forms.CharField(min_length=1, max_length=200)
        priority = forms.IntegerField(min_value=1, max_value=4, required=False)


    @csrf_exempt
    @require_http_methods(["GET", "POST"])
    def notes(request):
        if request.method == "GET":
            form = LimitForm(request.GET)
            if not form.is_valid():
                return JsonResponse({"errors": form.errors}, status=400)
            return JsonResponse(NOTES[: form.cleaned_data["limit"] or 10], safe=False)
        form = NoteForm(json.loads(request.body or b"{}"))
        if not form.is_valid():
            return JsonResponse({"errors": form.errors}, status=400)
        ...


    urlpatterns = [path("api/notes", notes)]      # routes as a table, not decorators
    ```

    The rules live in a form class, as for HTML forms. JSON, methods and CSRF are done by hand. For a real API in Django people use DRF ([the next page](fastapi_vs_drf.md)) or Django Ninja.

## Same requests, different responses { #results }

`compare.py` sends the same requests to all three through their test clients:

```text
POST добра
  FastAPI  201  {"id": 1, "title": "Купити каву", "priority": 2}
  Flask    201  {"id": 1, "priority": 2, "title": "Купити каву"}
  Django   201  {"id": 1, "title": "Купити каву", "priority": 2}
POST погана  {"title": "", "priority": 9}
  FastAPI  422  [(['body', 'title'], 'String should have at least 1 character'), (['body', 'priority'], 'Input should be less than or equal to 4')]
  Flask    400  {"errors": {"priority": "ціле від 1 до 4", "title": "рядок від 1 до 200 символів"}}
  Django   400  {"errors": {"title": ["This field is required."], "priority": ["Ensure this value is less than or equal to 4."]}}
GET limit=abc
  FastAPI  422  [(['query', 'limit'], 'Input should be a valid integer, unable to parse string as an integer')]
  Flask    200  [{"id": 1, "priority": 2, "title": "Купити каву"}]
  Django   400  {"errors": {"limit": ["Enter a whole number."]}}
GET limit=1
  FastAPI  200  [{"id": 1, "title": "Купити каву", "priority": 2}]
  Flask    200  [{"id": 1, "priority": 2, "title": "Купити каву"}]
  Django   200  [{"id": 1, "title": "Купити каву", "priority": 2}]
OpenAPI:
  FastAPI  200 ['/api/notes']
  Flask    404
  Django   404
```

(For FastAPI, pairs of `loc` and `msg` are shown instead of the full `detail`.) In the output, `POST добра` is a good POST, `POST погана` is a bad one, and `Купити каву` means "Buy coffee".

What you can see here:

- **Flask answered `200` to `limit=abc`.** `request.args.get(..., type=int)` silently returns the default value when the conversion fails. The client made a mistake and has no way to find out. The line of code looks right, but it does not follow the rule "wrong parameter → error".
- **Django called an empty `title` missing.** For a `CharField`, an empty string means "the field was not filled in", so the message is "This field is required", not "too short". This is the logic of HTML forms, not of an API.
- **FastAPI** gives `422` and a list of errors with the location of each (`body.title`, `query.limit`). This format is the same for all endpoints and is described in the API schema.
- **OpenAPI** exists only in FastAPI. In Flask and Django `/openapi.json` is `404` until you add a separate package.

## Asynchrony: ASGI and WSGI { #async }

**WSGI** (Flask, classic Django): one request takes one thread or process from start to finish. While the handler waits for the database or another site, the thread stands still. **ASGI** (FastAPI, Django since 3.0): the server and the application talk through `async`, and one event loop thread serves many requests that are waiting for the network.

- **FastAPI:** `async def` runs in the event loop, an ordinary `def` in a thread pool, so blocking code in a `def` does not stop the loop ([how it works](what_is_fastapi.md#inside)). A blocking call inside `async def` stops the whole server. The measurements of this are on [step 1](../tutorials/01_fastapi_basics/async_measurements.md).
- **Flask** has accepted `async def` handlers since 2.0 (the `flask[async]` package), but stays WSGI: each such request gets its own event loop in a worker thread. This does not increase concurrency, it only lets you call async libraries. The ASGI version of Flask is a separate framework, Quart.
- **Django:** ASGI since 3.0, async views since 3.1, async ORM methods (`aget`, `acreate`, `async for`) since 4.1. Part of the ORM still runs in threads inside (`sync_to_async`).

**About speed.** FastAPI is fast among Python frameworks, and in synthetic benchmarks it is close to Node.js and Go. But in a real API the response time is usually set by the database, the network and external services, not by the framework. So choosing a framework for speed rarely decides anything, while correct asynchrony does, wherever there is a lot of waiting for I/O.

## FastAPI, Django or Flask: how to choose { #how-to-choose }

| Task | What to take | Why |
|---|---|---|
| a site with HTML pages, an admin, users | Django | all of this is already there and fits together |
| an API on top of an existing Django project | Django + DRF or Ninja | the same models, permissions and admin |
| a separate API service: a lot of I/O, integrations, ML | FastAPI | types → validation and documentation, async, `Depends` |
| a small service, a webhook, an internal tool with a few pages | Flask or FastAPI | minimum code; Flask if you need templates and a familiar stack |
| an API where contract documentation for other teams matters | FastAPI | OpenAPI is generated from the code and does not fall behind it |

News Hub is the third row: a separate service that constantly goes out to the network (sites, an LLM, Telegram), without HTML pages or an admin.

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| choosing FastAPI "because it is fast" and writing blocking code in `async def` | one slow request stops the whole server | put blocking code in a `def` or `run_in_threadpool`; use async libraries (`httpx`, `asyncpg`) |
| `request.args.get(..., type=int)` in Flask as a check | a wrong parameter silently becomes the default value | an explicit check, or Pydantic / marshmallow |
| Django `forms.Form` for a JSON API | errors in the format of HTML forms, CSRF, JSON by hand | DRF or Django Ninja |
| expecting an ORM, an admin and user login from FastAPI | they are not there | SQLAlchemy + Alembic ([Part V](../05_databases/README.md)), JWT ([Part VIII](../08_security/README.md)) |

## Questions { #questions }

1. Why did Flask return `200` and not an error on `?limit=abc`?
2. What does FastAPI take from the annotation `limit: Annotated[int, Query(ge=1, le=100)] = 10`?
3. Does `async def` in Flask make the server able to serve more requests at the same time?
4. What would you choose for an API that returns the predictions of ML models and nothing else, and why?

??? success "Answers"

    1. `request.args.get(..., type=int)` catches the conversion error and returns the default value (10).
    2. The type (integer), the source (the query string), the default value and the bounds. From these come the check with `422`, the conversion of the string into `int` and the description of the parameter in OpenAPI.
    3. No: Flask stays WSGI, each async request takes a worker thread and gets its own event loop.
    4. FastAPI: a separate API without pages or an admin; input validation and `/docs` out of the box.

## What's next { #next }

[FastAPI vs Django REST Framework: One API Built Twice](fastapi_vs_drf.md): the same comparison exercise, but with DRF, that is, with a full Django API layer.

**Sources:** [FastAPI — Alternatives, Inspiration and Comparisons](https://fastapi.tiangolo.com/alternatives/); [FastAPI — Concurrency and async / await](https://fastapi.tiangolo.com/async/); [Flask — Using async and await](https://flask.palletsprojects.com/en/stable/async-await/); [Django — Asynchronous support](https://docs.djangoproject.com/en/stable/topics/async/); [Django — URL dispatcher](https://docs.djangoproject.com/en/stable/topics/http/urls/).

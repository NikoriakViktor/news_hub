---
title: "FastAPI CRUD with SQLAlchemy: PATCH, 201, 404 and 409"
description: "A FastAPI SQLAlchemy CRUD example: create, read, update and delete, codes 201, 204, 404, 409 and 422, PATCH with exclude_unset and IntegrityError."
---

# FastAPI CRUD with SQLAlchemy: PATCH, 201, 404 and 409

**In short.** CRUD is four actions on a record: create, read, update, delete. An API needs precise codes: `201` after creation, `204` after deletion, `404` if there is no record, `409` if it already exists. In `PATCH` use `exclude_unset=True` to change only the fields that were sent.

> Step 3 · chapter 5 of 6. Code: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py), [`tests/test_crud.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/test_crud.py), [`postman/news_hub.postman_collection.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/postman/news_hub.postman_collection.json).
> Theory: [HTTP Status Codes for REST APIs: List and When to Use](../../01_http_and_rest/status_codes.md), [HTTP methods](../../01_http_and_rest/http_methods.md).

> **What you will take away from this chapter.** You will add work with a single news item to the API: create, read, change, delete. In short this is called **CRUD** (Create, Read, Update, Delete). You will learn to answer with exact codes `201`, `404`, `409`, `204`, `422`, move "find it or 404" into one dependency and understand why `PATCH` must change only the fields that were sent. At the end you will repeat the experiments from the step overview and see that the news no longer disappears.

## The task { #task }

Every news item now has an `id`. This opens doors that were closed in step 2. The API must be able to work with **one** news item: add it by hand, read it, change its title or category, delete it.

And it has to answer with the right codes. A client, a mobile app or a bot, does not read the error text like a human. It looks at the code and decides what to do: show the news item, say "there is no such one" or "it already exists".

??? question "Think: a client tries to create a news item with a `url` that is already in the database. The request is correct in form. Which code should you answer with: `400`, `422` or `409`?"
    `409 Conflict`. The data is valid (so not `422`), the request is understandable (so not `400`). But it **conflicts with the state of the database**: this `url` is already taken. A client that sees `409` knows: "do not retry, this news item already exists".

Here is the full plan that we will implement:

| Action | Method and path | Success | Errors |
|---|---|---|---|
| create | `POST /api/news` | `201` + the news item with `id` | `422`: did not pass `NewsItem`; `409`: this `url` already exists |
| read | `GET /api/news/{news_id}` | `200` | `404`; `422`: `news_id` is not a number |
| change | `PATCH /api/news/{news_id}` | `200` | `404`, `422` |
| delete | `DELETE /api/news/{news_id}` | `204`, no body | `404` |
| list, search | `GET /api/news`, `GET /api/news/search?q=` | `200` | `422` |

## Idea: a card by its number { #idea }

In the archive from the [step overview](index.md#idea) you can do four things with a card: file a new one, look at it, correct it, throw it away. For three of them the archivist needs the **card number**. And for all three the first step is the same: find the card on the shelf. No card, nothing to talk about.

??? question "Think: three endpoints (`GET`, `PATCH`, `DELETE` with `{news_id}`) start the same way: find the news item, and if there is none, `404`. Where should this shared piece live, so as not to repeat it three times?"
    In a **dependency**. FastAPI runs it before the endpoint. The dependency either returns the row it found or raises `HTTPException(404)`, and things never get to the endpoint. The endpoint receives a news item that is guaranteed to exist.

## Change 1: "find it or `404`", one dependency { #row-dep }

This shared part is moved into the dependency `get_news_or_404`. How FastAPI calls it and what `Annotated[…, Depends(…)]` means is in the [previous chapter](endpoint_inputs.md#by-hand).

```python title="news_hub/api.py (fragment)"
async def get_news_or_404(news_id: Annotated[int, Path(description="id новини в базі")],
                          repo: RepoDep) -> NewsRow:
    row = await repo.get(news_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"новини {news_id} немає")
    return row


RowDep = Annotated[NewsRow, Depends(get_news_or_404)]


@app.get("/api/news/{news_id}", response_model=NewsOut, tags=["news"], summary="Одна новина за id",
         description=GET_NEWS_DOC, responses={404: NEWS_NOT_FOUND})
async def get_news(row: RowDep) -> NewsRow:
    return row
```

What happens here:

- `news_id` in the dependency is a **path** parameter of type `int` (`Path(description=...)` only adds a description for `/docs`): FastAPI takes it from `/api/news/{news_id}` because the name matches the one in the path. `/api/news/abc` → `422` with `loc: ["path", "news_id"]`, and the request never reaches the database.
- `repo: RepoDep`: the dependency asks for a repository itself. Dependencies can have their own dependencies.
- `RowDep = Annotated[NewsRow, Depends(get_news_or_404)]` is a short name for "a news item found by `news_id`, or `404`".
- `responses={404: ...}` is only a description for `/docs`; the `404` itself comes from `HTTPException`. `NEWS_NOT_FOUND` (the `error_doc` function in the same file) is the description and example of the response body `{"detail": "новини 42 немає"}` ("there is no news item 42"), shared by all the endpoints with `{news_id}`. `summary` and `description=GET_NEWS_DOC` (a Markdown string above the decorator) are the title and the full description of the operation in `/docs`.
- The endpoint `get_news` is one line: the dependency did all the work.

??? question "Think: a client asks for `GET /api/news/abc`. Will `repo.get` be called?"
    No. FastAPI first turns `"abc"` into an `int` and cannot do it. It answers `422` with `loc: ["path", "news_id"]` before the dependency is even called. The request does not reach the database. You will see the response [below](#result).

## Change 2: `POST /api/news`, `201`, `422`, `409` { #create }

!!! tip "Interactive diagram"
    [A database session per request: SELECT, INSERT, COMMIT / ROLLBACK, migration](../../interactive/db_session_flow.html){ target=_blank }

A news item can be added by hand. But it must pass **the same check** as the news from the parser. Otherwise the API would let into the database what the parser would reject.

```python title="news_hub/api.py (fragment)"
class NewsCreate(BaseModel):
    """The body of POST /api/news is like a raw parser row; NewsItem checks it."""
    title: str
    url: str
    published_time: str = ""


@app.post("/api/news", response_model=NewsOut, status_code=status.HTTP_201_CREATED, tags=["news"],
          summary="Додати новину вручну", description=CREATE_NEWS_DOC, responses={409: NEWS_EXISTS})
async def create_news(body: NewsCreate, repo: RepoDep) -> NewsRow:
    """Add a news item by hand. The check is the same NewsItem model as for the parser."""
    try:
        item = NewsItem.from_raw({"title": body.title, "url": body.url, "category": "",
                                  "description": "", "datetime": body.published_time})
    except ValidationError as error:
        raise HTTPException(422,
                            detail=error.errors(include_url=False, include_context=False)) from error
    try:
        return await repo.create(item)
    except IntegrityError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"новина з url {item.url} уже є") from error
```

A request goes through four checkpoints. At each one it can stop with its own code:

| Step | What happens | Code |
|---|---|---|
| `NewsCreate` | the body is three strings, like a raw parser row | `422` if the body is not a JSON object with `title` and `url` |
| `NewsItem.from_raw` | **the same check as for the parser**: title length, the rbc.ua domain; language, source and category are derived from the URL | `422` with the `NewsItem` errors |
| `repo.create` → `flush` | `INSERT` inside the transaction | `201` |
| `IntegrityError` | the database rejected a duplicate `url` | `409` |

Two more words about the codes. `status_code=201` means a resource was created successfully, not just `200`. `409 Conflict` means the request is correct but conflicts with the state of the database.

You can catch `IntegrityError` in the endpoint only because `repo.create` does a `flush()`: the `INSERT` goes to the database here and now, not during the COMMIT in `get_db` ([chapter 3](session_per_request.md#flush)).

??? question "Think: the title is `Коротко` (“Briefly”) and the `url` is from `example.com`. Here we run the `NewsItem` check by hand, not through FastAPI. Will the `422` response be the same as FastAPI's automatic `422`?"
    Almost, but not quite (`очікуємо новину з rbc.ua` means "expected a news item from rbc.ua"):

    ```text
    422 {'detail': [{'type': 'string_too_short', 'loc': ['title'], 'msg': 'String should have at least 10 characters', 'input': 'Коротко'}, {'type': 'value_error', 'loc': ['url'], 'msg': 'Value error, очікуємо новину з rbc.ua', 'input': 'https://example.com/ukr/news/x.html'}]}
    ```

    The `NewsItem` check runs by hand, so this `422` has a slightly different shape from the automatic one: there is no `"body"` in `loc`. FastAPI adds `"body"` itself when it checks the body. We pass the Pydantic errors into `HTTPException` as they are. Both errors, the title and the domain, came together: Pydantic checks all the fields and does not stop at the first one.

## Change 3: `PATCH`, only the fields that were sent { #patch }

`PATCH` is a partial change: the client sends only what it wants to change. `{"category": "Економіка"}` ("Economy") means "change the category and leave the title alone".

??? question "Think: the body model has two optional fields, `title` and `category`, both with the default value `None`. The client sent only `category`. How do you tell 'the title was not sent' from 'the title was sent as `null`'?"
    By the value you cannot: in both cases `body.title is None`. But Pydantic remembers **which fields arrived in the body**. `model_dump(exclude_unset=True)` returns only those. This is what tells "not sent" from "sent".

Here are the model and the endpoint:

```python title="news_hub/api.py (fragment)"
class NewsPatch(BaseModel):
    """PATCH: only the fields that were sent."""
    title: str | None = Field(None, min_length=10, max_length=300)
    category: str | None = Field(None, min_length=2, max_length=100)

    @field_validator("title", "category")
    @classmethod
    def not_null(cls, value: str | None) -> str:
        """An explicit null is not "do not change" but an attempt to erase a required field: 422, not a 500 from NewsOut.
        The validator does not see default values, so a skipped field stays unsent."""
        if value is None:
            raise ValueError("поле не може бути null; не хочеш міняти — не передавай його")
        return value


@app.patch("/api/news/{news_id}", response_model=NewsOut, tags=["news"], summary="Змінити новину",
           description=UPDATE_NEWS_DOC, responses={404: NEWS_NOT_FOUND})
async def update_news(body: NewsPatch, row: RowDep) -> NewsRow:
    """Change the title and/or category; fields that are not in the body are left alone."""
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    return row
```

Line by line:

1. `title`, `category` are both optional, with the same length limits as in the table and in `NewsItem`.
2. `not_null` is a validator: an explicit `null` is forbidden for these fields. Why is explained below.
3. `row: RowDep`: the news item has already been found, or the client has already got `404`.
4. `model_dump(exclude_unset=True)`: only the fields that arrived in the body.
5. `setattr(row, field, value)` changes an attribute of the object. No SQL at all.

`exclude_unset=True` is the heart of `PATCH`. Let's check what gets into the loop for different bodies:

```python
from pydantic import ValidationError
from news_hub.api import NewsPatch

for raw in ({"category": "Економіка"}, {"title": None}, {}):
    try:
        body = NewsPatch.model_validate(raw)
        print(raw, "→", body.model_dump(exclude_unset=True), "| без exclude_unset:", body.model_dump())
    except ValidationError as error:
        print(raw, "→ 422:", error.errors()[0]["msg"])
```

??? question "Think: what will this code print for each of the three bodies?"
    In the output `без exclude_unset` means "without exclude_unset", and `поле не може бути null; не хочеш міняти — не передавай його` means "the field cannot be null; if you do not want to change it, do not send it".

    ```text
    {'category': 'Економіка'} → {'category': 'Економіка'} | без exclude_unset: {'title': None, 'category': 'Економіка'}
    {'title': None} → 422: Value error, поле не може бути null; не хочеш міняти — не передавай його
    {} → {} | без exclude_unset: {'title': None, 'category': None}
    ```

    Without `exclude_unset`, `PATCH {"category": …}` would write `None` into the title. And an empty body `{}` changes nothing, which is correct.

The endpoint does not write an `UPDATE`: after `setattr` the session knows that the row has changed, and `commit()` in `get_db` will send the `UPDATE` ([chapter 3](session_per_request.md#get-db)).

??? question "Think: why the `not_null` validator? Without it `{"title": null}` passes the body check: the type `str | None` allows `None`. What happens next?"
    `setattr(row, "title", None)`, and then the `NewsOut` response requires `title: str`. It is the **response** that fails, and the client gets `500`, not `422`. The details are in the warning below.

!!! warning "Why `not_null`: without it `PATCH {"title": null}` → `500`, not `422`"
    An **explicit** `null` counts as a "sent" field, and `exclude_unset` keeps it. `Field(None, min_length=10)` does not check `None`: the type `str | None` allows it. Without the validator the next thing would be `setattr(row, "title", None)`, and the `NewsOut` response requires `title: str`:

    ```text
    PATCH null 500 'Internal Server Error'
    ```

    ```text
    fastapi.exceptions.ResponseValidationError: 1 validation error:
      {'type': 'string_type', 'loc': ('response', 'title'), 'msg': 'Input should be a valid string', 'input': None}
    ```

    The same with `{"category": null}`. The data is not damaged: the exception happens before the COMMIT, `get_db` does a ROLLBACK, and the next `GET` shows the old title (both on PostgreSQL and on SQLite). But the client gets `500` instead of `422` with an explanation. This is how the first version of the step behaved, without `not_null`; the full analysis is an exercise in the [checkpoint](checkpoint.md#find-bug-patch). The validator does not touch skipped fields: Pydantic does not check default values, so `{}` and `{"category": …}` work as before.

## Change 4: `DELETE`, `204` without a body { #delete }

```python title="news_hub/api.py (fragment)"
@app.delete("/api/news/{news_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["news"], summary="Видалити новину",
            description=DELETE_NEWS_DOC, responses={404: NEWS_NOT_FOUND})
async def delete_news(row: RowDep, repo: RepoDep) -> Response:
    await repo.delete(row)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
```

??? question "Think: what should you return to the client after deleting? The deleted news item, `{"ok": true}` or nothing?"
    Nothing. `204 No Content` means "done, and there is no body". So the endpoint returns an empty `Response`, not a dictionary. The client does not need the data of something that no longer exists.

Note the two dependencies: `RowDep` and `RepoDep`. They get the same session ([chapter 3](session_per_request.md#get-db)): finding and deleting are one transaction.

Next to it, `DELETE /api/news` from step 2 remains: clear everything. Now it is `DELETE FROM news RETURNING id`, and the response is `{"deleted": N}`.

## Search: `GET /api/news/search` { #search }

```python title="news_hub/api.py (fragment)"
@app.get("/api/news/search", response_model=list[NewsOut], tags=["news"], summary="Пошук у заголовках",
         description=SEARCH_NEWS_DOC)
async def search_news(
    repo: RepoDep,
    q: Annotated[str, Query(min_length=2, max_length=60, description="слово або частина слова")],
    limit: Annotated[int, Query(ge=1, le=100, description="скільки новин віддати")] = 20,
) -> list[NewsRow]:
    """Declared BEFORE `/api/news/{news_id}`: otherwise "search" would go into news_id and get 422."""
    return await repo.search(q, limit)
```

??? question "Think: what happens if you declare `/api/news/search` **after** `/api/news/{news_id}`?"
    FastAPI checks routes in the order they are declared. `/api/news/search` fits the pattern `/api/news/{news_id}`, so FastAPI would try to read `"search"` as `news_id: int` and answer `422`. That is why the search is declared earlier.

- `q` is from 2 to 60 characters; an empty or too long search is cut off before SQL (`422`).
- `limit` is from 1 to 100.

How the search was built step by step (parameters, SQL, the order of routes) is shown in the [worked example in the checkpoint](checkpoint.md#worked-example).

## Result: CRUD on a real server { #result }

PostgreSQL 16, after two snapshot collections and one added news item ([chapter 2](repository.md#id-gaps)). Let's go the full circle: create, create a second time, change, read, delete, read again:

```python
row = api.post("/api/news", json={"title": "НБУ залишив облікову ставку без змін",
                                  "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html",
                                  "published_time": "14:00"})
news_id = row.json()["id"]
print("POST  ", row.status_code, {key: row.json()[key] for key in ("id", "lang", "category", "published_time")})

again = api.post("/api/news", json={"title": "НБУ залишив облікову ставку без змін",
                                    "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html"})
print("POST  ", again.status_code, again.json())

patched = api.patch(f"/api/news/{news_id}", json={"category": "Економіка"})
print("PATCH ", patched.status_code, patched.json()["category"], "|", patched.json()["title"])
print("GET   ", api.get(f"/api/news/{news_id}").json()["category"])

deleted = api.delete(f"/api/news/{news_id}")
print("DELETE", deleted.status_code, repr(deleted.text))
missing = api.get(f"/api/news/{news_id}")
print("GET   ", missing.status_code, missing.json())
```

??? question "Think: which codes and fields will each line print? In particular: which `lang`, `category` and `published_time` will the first news item get if they are not in the body?"
    In the output `Новини` means "News", `Економіка` means "Economy", the title means "The National Bank left the key rate unchanged", `новина з url … уже є` means "a news item with url … already exists", and `новини 338 немає` means "there is no news item 338".

    ```text
    POST   201 {'id': 338, 'lang': 'uk', 'category': 'Новини', 'published_time': '14:00:00'}
    POST   409 {'detail': 'новина з url https://www.rbc.ua/ukr/news/nbu-rate-778.html уже є'}
    PATCH  200 Економіка | НБУ залишив облікову ставку без змін
    GET    Економіка
    DELETE 204 ''
    GET    404 {'detail': 'новини 338 немає'}
    ```

What you can see from the result:

- `lang`, `category` and `published_time` were not sent in the body: `NewsItem` derived them from the URL and the string `"14:00"`, as for the news from the parser.
- `id` is 338: the previous one was 337 (see [gaps in `id`](repository.md#id-gaps)).
- `PATCH` changed the category and did not touch the title.
- The `GET` after `PATCH` is **a new request and a new session**, so the category really is in the database and not only in the memory of an object.
- `DELETE` returned `204` and an empty body `''`.

Three more errors: invalid data, a news item that does not exist, an `id` that is not a number:

```python
for method, path, body in (("PATCH", "/api/news/1", {"title": "Коротко"}),
                           ("PATCH", "/api/news/999", {"category": "Економіка"}),
                           ("GET", "/api/news/abc", None)):
    response = api.request(method, path, json=body)
    print(method, path, body or "", "→", response.status_code, response.json())
```

??? question "Think: `PATCH /api/news/999` with a valid body. What is checked first, the body or the presence of the news item? And which code will it be?"
    ```text
    PATCH /api/news/1 {'title': 'Коротко'} → 422 {'detail': [{'type': 'string_too_short', 'loc': ['body', 'title'], 'msg': 'String should have at least 10 characters', 'input': 'Коротко', 'ctx': {'min_length': 10}}]}
    PATCH /api/news/999 {'category': 'Економіка'} → 404 {'detail': 'новини 999 немає'}
    GET /api/news/abc  → 422 {'detail': [{'type': 'int_parsing', 'loc': ['path', 'news_id'], 'msg': 'Input should be a valid integer, unable to parse string as an integer', 'input': 'abc'}]}
    ```

    `PATCH /api/news/999` with a valid body is `404`, because the body passed the check and `RowDep` did not find the row. Note the shape of the `422` too: here FastAPI checked the body itself, so `loc` has `"body"`, unlike the manual check in `POST`.

### The answer: data survives a restart { #persistence }

It is time to return to the story from the [step overview](index.md#problem). There two processes of step 2 saw different data, and a restart wiped everything. Let's repeat the same experiments with the code of step 3: two uvicorn processes on ports 8031 and 8032, both with the same `DATABASE_URL` (an SQLite file after `alembic upgrade head`).

??? question "Think: the first process saved 168 news items. How many will the second one show? And how many will the first one show after a restart?"
    ```text
    8031 POST /api/scrape: {'news_saved': 168, 'news_total': 168}
    8031 GET /api/news/count: {'count': 168}
    8032 GET /api/news/count: {'count': 168}
    ```

    After `Ctrl+C` and a new start of the process on 8031:

    ```text
    8031 GET /api/news/count: {'count': 168}
    ```

    Both processes go to the same archive, and the archive survived the restart. The news is now in the database, not in the server process.

You can even count the news with a **separate program**, without FastAPI, only through the repository (from the step folder, `DATABASE_URL` is the same database, PostgreSQL from the example above):

```text
$ python -c "import asyncio; from news_hub.db import SessionFactory; from news_hub.repository import NewsRepository; print(asyncio.run(NewsRepository(SessionFactory()).count()))"
169
```

On the same PostgreSQL database we stopped uvicorn (`Ctrl+C`) and started it again: `GET /api/news/count` returned `{"count":169}`. Two uvicorn processes with the same `DATABASE_URL` see the same news.

### `/docs` and Postman { #docs }

The operations of the application with their response codes, as `/openapi.json` describes them:

```text
GET    /health                ['200']
GET    /api/news              ['200', '422']
DELETE /api/news              ['200']
POST   /api/news              ['201', '409', '422']
GET    /api/news/search       ['200', '422']
GET    /api/news/count        ['200']
GET    /api/news/stats        ['200']
POST   /api/scrape            ['200', '422']
GET    /api/news/{news_id}    ['200', '404', '422']
PATCH  /api/news/{news_id}    ['200', '404', '422']
DELETE /api/news/{news_id}    ['204', '404', '422']
```

`409` and `404` got into the description thanks to `responses={...}` in the decorators. FastAPI adds `422` itself everywhere there are parameters or a body to check.

The Postman collection grew from 7 to 13 requests. After step 2 (requests 1–6) comes the CRUD scenario:

- "7. створити новину" ("create a news item") saves the `id` into the variable `newsId`;
- "8. та сама новина вдруге" ("the same news item again") (`409`);
- "9. змінити категорію" ("change the category");
- "10. прочитати" ("read");
- "11. видалити" ("delete") (`204`);
- "12. вже немає" ("no longer there") (`404`);
- "13. очистити" ("clear").

In total the collection has 18 `pm.test` checks.

## The trap: "`PATCH` erased my title" { #pitfall }

Someone "simplified" `update_news` and removed `exclude_unset=True`: `for field, value in body.model_dump().items()`.

??? question "Think: a client sends `PATCH {"category": "Економіка"}`. What happens to the title?"
    `model_dump()` without `exclude_unset` gives `{'title': None, 'category': 'Економіка'}` (the run above). The loop executes `setattr(row, "title", None)`. The `NewsOut` response requires `title: str`, so the client gets `500`, and the category change is rolled back along with everything else. We checked it in a copy of the step with `body.model_dump()` (test client, SQLite):

    ```text
    PATCH 500 | GET Новини
    ```

    The category stayed the old one, `Новини` ("News"): the ROLLBACK in `get_db` cancelled both `title = None` and the new category.

    **Rule:** in `PATCH` change only the fields that were sent: `model_dump(exclude_unset=True)`.

## Summary and rule { #rule }

1. The response code is part of the contract. `201` created, `204` deleted with no body, `404` no such resource, `409` a conflict with the state of the database, `422` invalid data.
2. "Find it or `404`" lives in one dependency, `RowDep`. The endpoints receive a news item that has already been found.
3. A manually added news item passes the same `NewsItem` check as the news from the parser. The database catches a duplicate `url`, and the code turns `IntegrityError` into `409`.
4. `PATCH` changes only the fields that were sent (`exclude_unset=True`), and the validator cuts off an explicit `null`.
5. The news lives in the database: all processes see it, and it survives a restart.

!!! tip "Rule"
    The response code is part of the contract: `201` for creation, `204` for deletion with no body, `404` no such resource, `409` a conflict with the state of the database, `422` invalid data. Move the shared part of the endpoints ("find it or `404`") into a dependency, and in `PATCH` change only the fields that were sent.

## Check yourself { #questions }

1. A client sends `DELETE /api/news/338` twice in a row. Which codes will it get?
2. You add the endpoint `GET /api/news/latest`. Where do you declare it relative to `/api/news/{news_id}`, and why?
3. A client sends `PATCH` with an empty body `{}`. What changes in the database, and which code will it get?
4. Why is `IntegrityError` in `create_news` caught around `repo.create` and not around the whole endpoint?

??? success "Answers"

    1. First `204`, then `404`: the news item is gone, and `RowDep` does not find it (test client: `DELETE 204 404`).
    2. Before `/api/news/{news_id}`, like `search`: otherwise `"latest"` will be read as `news_id: int`, and the client will get `422`.
    3. Nothing: `model_dump(exclude_unset=True)` is empty, and the loop does not run. The response is `200` with the unchanged news item.
    4. Because it is there that `flush()` sends the `INSERT`, and the database can reject a duplicate. A narrow `try` turns only this situation into `409` and does not hide other errors.

## Reference { #reference }

| Action | Method and path | Success | Errors | Dependencies |
|---|---|---|---|---|
| create | `POST /api/news` | `201` + the news item with `id` | `422` (`NewsCreate` / `NewsItem`), `409` | `RepoDep` |
| read | `GET /api/news/{news_id}` | `200` | `404`, `422` | `RowDep` |
| change | `PATCH /api/news/{news_id}` | `200` | `404`, `422` | `RowDep` |
| delete | `DELETE /api/news/{news_id}` | `204`, no body | `404` | `RowDep`, `RepoDep` |
| clear everything | `DELETE /api/news` | `200 {"deleted": N}` | — | `RepoDep` |
| list | `GET /api/news` | `200` | `422` | `RepoDep` |
| search | `GET /api/news/search?q=` (before `/{news_id}`) | `200` | `422` | `RepoDep` |

| `PATCH` body | `model_dump(exclude_unset=True)` | Result |
|---|---|---|
| `{"category": "Економіка"}` | `{'category': 'Економіка'}` | only the category changed |
| `{}` | `{}` | nothing changed |
| `{"title": null}` | — | `422` from `not_null` |
| `{"title": "Коротко"}` | — | `422`, `string_too_short`, `loc: ['body', 'title']` |

**Next:** [Alembic Migration Tutorial: upgrade, downgrade, PostgreSQL](alembic.md). CRUD works, but the `news` table did not appear in the database by itself. The next question is who creates it and how to change it later without losing the news.

**Official documentation:** [Body — Updates](https://fastapi.tiangolo.com/tutorial/body-updates/): `PATCH` and `exclude_unset`; [Response Status Code](https://fastapi.tiangolo.com/tutorial/response-status-code/): which code to return; [Handling Errors](https://fastapi.tiangolo.com/tutorial/handling-errors/): `HTTPException` and custom handlers.

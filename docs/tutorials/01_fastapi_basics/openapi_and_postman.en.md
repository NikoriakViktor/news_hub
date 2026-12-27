---
title: "FastAPI and Postman: Request Collection and API Checks"
description: "How to check a FastAPI API with Postman: the OpenAPI description, requests from /docs, a collection with tests, newman in the console and in CI."
---

# FastAPI and Postman: Request Collection and API Checks

**In short.** For a quick check the `/docs` page that FastAPI creates by itself is enough. Postman is needed when requests should be saved, given checks and shared with others. The same collection runs from the console with `newman`, so it can be executed in CI after every change.

> Step 1 · section 5 of 7. Code: [`postman/news_hub.postman_collection.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/postman/news_hub.postman_collection.json).
> Theory: [FastAPI Docs: Swagger UI at /docs and OpenAPI Explained](../../03_fastapi_core/openapi.md).

> **What you will take away from this section.** You will see that FastAPI itself puts together a full description of the API from what is already in the code, and shows it as the interactive page `/docs`. You will learn to keep a set of requests with automatic checks in Postman and run it from the console with newman. And you will know when to choose what.

## The task { #task }

Taras writes to Dmytro: "What addresses do you have? What does `POST /api/scrape` accept? What happens if I pass `lang=en`?" Dmytro can answer with a letter. But tomorrow he will add a parameter, and the letter will go out of date. Taras will find out about it only when something breaks.

API clients (a frontend, a bot, a colleague) need to know which addresses there are, what they accept and what they return. And you need to check quickly that everything still works after changes. Reading the code or writing requests anew every time is not an option.

??? question "Think: API documentation is written separately from the code. What happens to it after half a year of development?"
    It drifts away from the code. Somebody added a parameter and forgot to update the document. Somebody changed the `limit` bound from 1000 to 100. The document says one thing, the server does another, and the client believes the document.

    The reliable way out is for the description **not to be written separately** but built from the same code that handles requests. Then they have no way to drift apart.

## Idea: a menu printed by the kitchen { #idea }

Remember the restaurant from the [step introduction](index.md#idea). Imagine that the menu is not written by a separate designer but **printed by the kitchen itself**: from the very recipes it really cooks by. A dish was added, and it appeared on the menu. A portion was changed, and the menu changed too. The menu cannot lie, because it is the recipes.

FastAPI does this with an API. Routes, parameter types, models, descriptions: it already knows them, because it checks requests by them. From the same it prints a description in the **OpenAPI** standard. **OpenAPI** is a generally accepted format for describing an HTTP API as JSON: which addresses, which methods, which parameters, which responses. Many tools understand it: Swagger UI, Postman, client generators.

And **Postman** is no longer a menu but a **regular customer's notebook**: "every Monday I order this, and I check that it was brought hot". A set of saved requests with checks that can be passed to a colleague or run automatically.

## The API description: FastAPI makes it by itself { #openapi }

FastAPI describes the API in the **OpenAPI** standard from what is already in the code: routes, parameter types, models, `tags`, `summary` and docstrings. The description is available at `/openapi.json`. Let us look at what is in it:

```python
schema = api.get("/openapi.json").json()
print(schema["openapi"], "|", schema["info"]["title"], schema["info"]["version"])
for path, methods in schema["paths"].items():
    for method, operation in methods.items():
        print(f"{method.upper():6} {path:18} {operation['tags']} {operation['summary']}")
print(sorted(schema["components"]["schemas"]))
```

What the code does: it takes the description, prints the version of the standard and the API title, then every "path + method" pair with its tags and short description (`summary`), and at the end the names of all models.

??? question "Think: we set a `summary` for every endpoint. And what would the `summary` of `delete_all_news` be if it had not been set?"
    ```text
    3.1.0 | news_hub API 0.1.0
    GET    /health            ['system'] Сервер працює
    GET    /api/news          ['news'] Список новин
    DELETE /api/news          ['news'] Видалити всі новини
    GET    /api/news/count    ['news'] Кількість новин
    GET    /api/news/stats    ['news'] Статистика новин
    POST   /api/scrape        ['scrape'] Зібрати новини
    ['HTTPValidationError', 'ScrapeRequest', 'ValidationError']
    ```

    Every operation has the `summary` from the code (`"Видалити всі новини"`, "Delete all news"). Without it FastAPI would make it from the function name: `delete_all_news` → `Delete All News`. So even the name of a function is part of the documentation.

What we see in the description:

- `3.1.0` is the version of the OpenAPI standard, `news_hub API 0.1.0` is the `title` and `version` from `FastAPI(...)`.
- Six "method + path" pairs with the tags `news`, `scrape`, `system` are the `openapi_tags` and `tags=[...]` from the code.
- `summary` is the short title of an operation from the decorator (`"Список новин"`, "List of news"); where there is none, FastAPI makes it from the function name: `delete_all_news` → `Delete All News`. The full description is `description=...` in the decorator (in this step these are the Markdown strings `LIST_NEWS_DOC`, `SCRAPE_DOC`… above each endpoint): `/docs` shows it when you expand an operation.
- `components.schemas` are the schemas: one of ours (`ScrapeRequest`, the request body) and two service ones for `422` (`HTTPValidationError`, `ValidationError`). There is no schema of a **news item** here: the endpoints return `dict`, and FastAPI has nothing to take it from.

??? question "Think: we never wrote a model `HTTPValidationError`. Where does it come from in the description?"
    FastAPI added it. Every endpoint with parameters can answer `422`, and the description has to say what such a response looks like. That is why two responses are documented for `GET /api/news`: `['200', '422']`. `HTTPValidationError` is `{"detail": [...]}`, and `ValidationError` is one element of the list with `loc`, `msg`, `type`. The same format we read in [section 1](fastapi_app.md#errors).

??? question "Think: what does the description say about the parameter `limit`? Did our `ge=1, le=1000` get there?"
    Yes. Here are the parameters of `GET /api/news` from `/openapi.json`:

    ```text
    skip query {'type': 'integer', 'minimum': 0, 'description': 'скільки новин пропустити: для наступних сторінок', 'default': 0, 'title': 'Skip'}
    limit query {'type': 'integer', 'maximum': 1000, 'minimum': 1, 'description': 'скільки новин віддати', 'default': 50, 'title': 'Limit'}
    category query {'type': 'string', 'description': 'Новини, Економіка, …', 'default': '', 'title': 'Category'}
    source query {'type': 'string', 'description': 'rbc.ua, auto.rbc.ua, …', 'default': '', 'title': 'Source'}
    lang query {'anyOf': [{'enum': ['uk', 'ru'], 'type': 'string'}, {'type': 'null'}], 'description': 'мова новини; не задано — усі', 'title': 'Lang'}
    ```

    `ge=1` became `minimum: 1`, `le=1000` became `maximum: 1000`, `Literal["uk", "ru"]` became `enum`. The `description` from `Query(...)` is here too. The same notations both check a request and describe it. So the description cannot drift from the behavior: this is the "menu printed by the kitchen".

Three addresses that appear by themselves:

| Address | What is there |
|---|---|
| `http://127.0.0.1:8000/docs` | **Swagger UI**: interactive documentation, you can send a request right from the browser |
| `http://127.0.0.1:8000/redoc` | ReDoc: the same description for reading |
| `http://127.0.0.1:8000/openapi.json` | the description itself: clients are generated from it, Postman imports it |

`/docs` and `/redoc` are HTML pages that read the same `/openapi.json` and draw it differently.

![The aggregator's Swagger UI: endpoints grouped by the tags news, scrape, system](img/swagger.png)

At the bottom is the **Schemas** section: `ScrapeRequest` and two service error schemas. There is no news item schema among them.

**Try it out** → parameters → **Execute**: Swagger UI sends a real request and shows the `curl` command, URL, response and headers. Below them is the schema of the `200` and `422` responses:

![GET /api/news with lang=uk and limit=2 in Swagger UI: a 200 response with two news dictionaries, and the example response is additionalProp1](img/swagger_try.png)

Compare the two parts of the screenshot. The real response is news items with five fields. And the example of the `200` response, which Swagger UI builds from the description, is `{"additionalProp1": {}}`: the description does not know a single field.

Now expand the `200` response of `GET /api/news`. Taras wants to know which fields a news item has. Here is what the description says:

```text
{'type': 'array', 'items': {'type': 'object', 'additionalProperties': True}, 'title': 'Response List News Api News Get'}
```

"An array of objects with any fields". The request parameters are described down to the last `maximum`, but the response is not. Because we described the parameters with types, and the response as `list[dict]`. The description is honest: it says exactly what the code knows. How to let it know more is shown in [step 2](../02_typing_pydantic/newsitem_in_api.md).

## Postman: a collection of requests with checks { #postman }

`/docs` is handy for trying one request. **Postman** is for keeping a set of requests, passing it to a team and checking responses automatically.

??? question "Think: you changed the code and want to make sure everything works. In `/docs` you have to click seven requests by hand and check the responses by eye. What is missing here?"
    Two things. **Saving**: requests with bodies and parameters have to be typed again every time. And **automatic checking**: a human easily misses that `167` came instead of `168`. A Postman collection gives both: the requests are saved in a file, and after each one, checks run that say "yes" or "no".

The step has the collection [`postman/news_hub.postman_collection.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/postman/news_hub.postman_collection.json): 7 requests, each with a **Tests** tab holding checks in JavaScript, 12 checks in total.

```javascript
// 2. collect the snapshot: POST {{baseUrl}}/api/scrape, body {"source": "snapshot"}
const report = pm.response.json();
pm.test("200", () => pm.response.to.have.status(200));
pm.test("знайдено 168 новин зі знімка", () => pm.expect(report.news_found).to.eql(168));
pm.collectionVariables.set("total", report.news_total);   // remembered for requests 4 and 7
```

Line by line:

- `pm.response.json()`: the response body as an object;
- `pm.test("200", ...)`: a check with a name: the status must be `200`;
- the second check (its name means "168 news items found from the snapshot"): in the report `news_found` equals 168;
- `pm.collectionVariables.set("total", ...)`: remember how many news items are in the storage, so that later requests can verify it.

| Notation | What it does |
|---|---|
| `{{baseUrl}}` | a collection variable (`http://127.0.0.1:8000`): change it once, and it changes in all requests |
| `pm.test(name, function)` | one check; in the report ✓ or ✗ with the name |
| `pm.collectionVariables.set` | pass a value from one request to another |

??? question "Think: why does request 2 remember `total`? Why not just have request 4 check `total == 168`?"
    Because 168 is true only for an empty storage. If someone had already collected live news before the collection was run, there will be more in the storage, and a hard-coded `168` will fail for no reason. Request 4 ("statistics") checks that `total` equals the count **after collecting**, whatever it is. Request 7 ("clear") checks that as many were deleted as there were. The check compares with what the server itself said, not with a number we guessed.

**How to work:** Postman → **Import** → the collection file → **Run collection**. Or **Import** → `http://127.0.0.1:8000/openapi.json`: Postman creates a request for every endpoint itself, but without checks.

## newman: the same collection from the console { #newman }

**newman** runs a collection without Postman, from a terminal or in CI (automatic checking of code on a server, step 12). The run: the server was working on port 8063, so the address is replaced with `--env-var`; request times depend on the machine.

```text
$ npx newman run postman/news_hub.postman_collection.json --env-var baseUrl=http://127.0.0.1:8063
newman

news_hub — крок 1

→ 1. health
  GET http://127.0.0.1:8063/health [200 OK, 140B, 26ms]
  √  200 і status ok

→ 2. зібрати знімок
  POST http://127.0.0.1:8063/api/scrape [200 OK, 241B, 14ms]
  √  200
  √  знайдено 168 новин зі знімка

→ 3. українські новини
  GET http://127.0.0.1:8063/api/news?lang=uk&limit=5 [200 OK, 1.53kB, 8ms]
  √  200
  √  не більше limit
  √  усі з /ukr/ в адресі

→ 4. статистика
  GET http://127.0.0.1:8063/api/news/stats [200 OK, 224B, 5ms]
  √  total = кількості після збору
  √  є мови uk і ru

→ 5. помилка: lang=en
  GET http://127.0.0.1:8063/api/news?lang=en [422 Unprocessable Entity, 288B, 2ms]
  √  422 — FastAPI перевірив параметр
  √  помилка в полі lang

→ 6. помилка: чужий сайт
  POST http://127.0.0.1:8063/api/scrape [422 Unprocessable Entity, 246B, 3ms]
  √  422 — сервер не завантажує чужі URL

→ 7. очистити
  DELETE http://127.0.0.1:8063/api/news [200 OK, 140B, 4ms]
  √  видалено стільки, скільки було

┌─────────────────────────┬─────────────────┬─────────────────┐
│                         │        executed │          failed │
├─────────────────────────┼─────────────────┼─────────────────┤
│              iterations │               1 │               0 │
├─────────────────────────┼─────────────────┼─────────────────┤
│                requests │               7 │               0 │
├─────────────────────────┼─────────────────┼─────────────────┤
│            test-scripts │               7 │               0 │
├─────────────────────────┼─────────────────┼─────────────────┤
│      prerequest-scripts │               0 │               0 │
├─────────────────────────┼─────────────────┼─────────────────┤
│              assertions │              12 │               0 │
├─────────────────────────┴─────────────────┴─────────────────┤
│ total run duration: 618ms                                   │
├─────────────────────────────────────────────────────────────┤
│ total data received: 1.89kB (approx)                        │
├─────────────────────────────────────────────────────────────┤
│ average response time: 8ms [min: 2ms, max: 26ms, s.d.: 7ms] │
└─────────────────────────────────────────────────────────────┘
```

Check 3 looks at the address (`/ukr/`), not at a `lang` field: there is no such field in the response of step 1. With a model in step 2 the check will become direct.

How to read this output: each `→` arrow is one request with its method, address, status, size and time. Below it are the `✓` marks of the checks. The table at the bottom is the summary: 7 requests, 12 checks (`assertions`), none failed (`failed: 0`). The Ukrainian names of the requests and checks mean: health, collect the snapshot, Ukrainian news, statistics, error: lang=en, error: a foreign site, clear.

??? question "Think: requests 5 and 6 return `422`. Why does newman consider them successful?"
    Because success is not "code 200" but "the server behaved as we expected". For `?lang=en` we **expect** `422` with an error in the field `lang`. If the server suddenly answered `200` with an empty list, the check would fail: that would mean somebody broke the parameter check. Checking error cases is as important as checking correct ones.

## How to choose { #how-to-choose }

The three tools for checking an API do not compete but complement each other:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;

    Q["need to check an API"] --> A{"one request<br>here and now?"}
    A -->|yes| D["/docs<br>Try it out"]
    A -->|no| B{"a set of requests<br>for people and CI?"}
    B -->|yes| P["Postman collection<br>+ newman in CI"]
    B -->|no| T["pytest + TestClient<br>tests in code, step 5"]

    class Q step
    class A,B decision
    class D,P,T success
```

- **`/docs`**: try one request here and now, read the contract.
- **Postman + newman**: keep a set of requests with checks, share it with a team, run it against a running server.
- **pytest + `TestClient`**: tests in code, next to the application, without a running server; replacing dependencies ([section 2](depends_and_lifespan.md#tests)). In detail in step 5.

## The rule { #rule }

!!! tip "Rule"
    The API description is a by-product of the code, not a separate document. Write `summary`, `description`, docstring, `tags` and `Field(description=...)` where you declare a route and a model, and `/docs` will always match what the server really does.

## Summary { #summary }

1. **FastAPI builds an OpenAPI description from the code:** routes, types, constraints, models, `tags`, `summary`, docstring.
2. **`/docs` and `/redoc` draw the same `/openapi.json`;** in `/docs` a request can be sent from the browser.
3. **Constraints from the code go into the description:** `ge=1` → `minimum: 1`, `Literal` → `enum`. The description does not drift from the check.
4. **A Postman collection is saved requests with checks;** newman runs it from the console and in CI.
5. **Check error responses too:** an expected `422` is also a successful test.

## Check yourself { #self-check }

1. You added an endpoint `get_sources` without `summary`. What will `/docs` show?
2. Where did `maximum: 1000` for `limit` come from in the API description?
3. You imported `/openapi.json` into Postman. What will the resulting requests lack compared with the step's collection?
4. A check in Postman says `total === 168`. Why is it fragile, and how do you fix it?

??? success "Answers"

    1. `Get Sources`: FastAPI makes the `summary` from the function name.
    2. From `Annotated[int, Query(ge=1, le=1000)] = 50`: `le=1000` became `maximum`, `50` became `default`.
    3. Checks (the **Tests** tab) and variables like `total`: Postman creates only the requests themselves.
    4. 168 is correct only for an empty storage. It is better to remember `news_total` from the collection report (`pm.collectionVariables.set`) and compare with it.

**Next:** [FastAPI Async vs Sync Performance: Measured on Real Code](async_measurements.md). All our endpoints are `async def`, and the scraper is on `aiohttp`. It is time to find out whether this is a habit or a necessity.

**Official documentation:** [Metadata and Docs URLs](https://fastapi.tiangolo.com/tutorial/metadata/): the title, tags, the address of `/docs`; [OpenAPI Specification](https://spec.openapis.org/oas/latest.html): the format of an API description; [Postman: Import](https://learning.postman.com/docs/getting-started/importing-and-exporting/importing-data/): importing OpenAPI.

---
title: "FastAPI Query Filters Example: a News List Endpoint"
description: "The first endpoint of a FastAPI aggregator: GET /api/news with Query and Literal parameters, running fastapi dev, httpx requests and reading a 422 error."
---

# FastAPI Query Filters Example: a News List Endpoint

**In short.** To return a list with filters, declare function parameters: `limit: Annotated[int, Query(ge=1)] = 50` becomes a checked parameter `?limit=50`. A wrong value gets `422` before your code runs. FastAPI ignores unknown parameters, so a typo in a name gives no error.

> Step 1 · section 1 of 7. Code: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/api.py).
> Theory: [FastAPI Path vs Query Parameters, with Examples](../../03_fastapi_core/path_and_query.md), [FastAPI Response Model, Status Codes and HTTPException](../../03_fastapi_core/responses_and_errors.md).

> **What you will take away from this section.** You will start the first FastAPI application of News Hub and send it requests. You will understand how a parameter of an ordinary Python function becomes a parameter of an HTTP request, and its type becomes a validation rule. And you will learn to read a `422` response: it says exactly what is wrong and where.

## The task { #task }

Taras wants to get news over HTTP. He needs:

- `GET /api/news`: a list of news;
- filters by category, source and language: `?lang=uk`;
- pagination `skip`/`limit`: "skip 20, give the next 10".

And one more condition, more important than it seems. Wrong parameters (`limit=0`, `lang=en`) **must not reach our code**. Taras may make a mistake, or may send something odd on purpose. Our code must not crash because of this or silently return an empty list.

??? question "Think: how would you check `limit` and `lang` in an ordinary function without FastAPI? How many lines would it take?"
    Probably like this: turn the string into a number (`int(limit)`) and catch `ValueError`; check `1 <= limit <= 1000`; check `lang in ("uk", "ru")`. A separate text for each error. And you also must not forget to describe these rules in the documentation for Taras, and then update it on every change.

    That comes to a dozen `if` lines that are easy to forget to update. FastAPI lets you write none of them. You will see how below.

## Idea: an order slip { #idea }

Let us return to the restaurant from the [step introduction](index.md#idea). Taras fills in an **order slip**: "news, language: uk, quantity: 2". The waiter (FastAPI) reads the slip **before** going to the kitchen:

- "quantity: 0": the slip comes back at once, this is not allowed;
- "quantity: many": it comes back, a number is expected here;
- "language: en": it comes back, the menu has no such thing.

The cook (our function) receives only correctly filled slips. And we do not write the rules for the waiter separately: FastAPI reads them **from the function signature**. The type of a parameter and `Query(...)` are the rules.

## The change: the application and the first endpoint { #change }

The main thought of the section: FastAPI builds an API from **type annotations**. Let us split it into two parts:

1. **A function parameter becomes a request parameter.** The function's parameter `limit` means `?limit=...` in the address.
2. **The parameter's type and `Query(...)` become validation rules.** `int` is "must be an integer"; `Query(ge=1, le=1000)` is "not less than 1, not more than 1000"; `= 50` after them is "if it was not passed, take 50".

These rules are checked by the **Pydantic** library, on which FastAPI is built. For now it works only on the **input**: it checks what Taras sent. What we **give** him in this step is ordinary dictionaries from the parser. What comes of this you will see in [Why Not dict: 5 Problems](pains.md).

```python title="news_hub/api.py (fragment)"
app = FastAPI(
    title="news_hub API",
    version="0.1.0",
    openapi_tags=[...],                     # endpoint groups in /docs
)


@app.get("/api/news", tags=["news"], summary="Список новин", description=LIST_NEWS_DOC)
async def list_news(
    store: StoreDep,                        # section 2: the storage through Depends
    skip: Annotated[int, Query(ge=0, description="скільки новин пропустити: для наступних сторінок")] = 0,
    limit: Annotated[int, Query(ge=1, le=1000, description="скільки новин віддати")] = 50,
    category: Annotated[str, Query(description="Новини, Економіка, …")] = "",
    source: Annotated[str, Query(description="rbc.ua, auto.rbc.ua, …")] = "",
    lang: Annotated[Literal["uk", "ru"] | None, Query(description="мова новини; не задано — усі")] = None,
) -> list[dict]:
    """News with filters and pagination: `?lang=uk&limit=5`."""
    return store.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
```

The Ukrainian strings are texts for `/docs`: "List of news", "how many news items to skip: for the next pages", "how many news items to return", "news language; not set means all". Let us read it line by line:

- `app = FastAPI(...)` is the application itself. `title` and `version` go into the API description. We will look at `openapi_tags` later.
- `@app.get("/api/news", ...)` is a **route**: "on a `GET /api/news` request, call the function below". The method (`get`) plus the path (`/api/news`) pick the function unambiguously.
- `summary` and `description=LIST_NEWS_DOC` are the title and the full description of the endpoint for `/docs`. `LIST_NEWS_DOC` is a Markdown string declared in the file right above the decorator. More in [section 5](openapi_and_postman.md#openapi).
- `store: StoreDep` is the news storage. Where it comes from is explained in [section 2](depends_and_lifespan.md). For now accept that the function receives it ready.
- `skip`, `limit`, `category`, `source`, `lang` are **query string** parameters (`?skip=...&limit=...`).
- `limit: Annotated[int, Query(ge=1, le=1000)] = 50` is read from left to right in three parts: the **type** `int`, the **rules** in `Query(...)`, the **default value** after `=`. `Annotated[type, ...]` is an ordinary Python construct from the `typing` module: "here is the type, and here is a note on it". Python and mypy see just `int`, while FastAPI reads the note `Query(...)` and turns it into a check.
- `lang: Literal["uk", "ru"] | None` is "either `uk`, or `ru`, or not passed at all".
- `-> list[dict]`: the function returns a list of dictionaries. FastAPI turns it into JSON as it is.
- The function body is one line: ask the storage to find news. There is no parameter checking here. It has already happened.

??? question "Think: nowhere does it say “`limit` is taken from the query string”. How does FastAPI decide this?"
    By the parameter's type. `int`, `str`, `Literal[...]` are simple types. If there is no such name in the path (`/api/news/{news_id}`), a simple type is taken from the **query string**: `?limit=5`. A Pydantic model, FastAPI would look for in the request **body**. You will see this in [section 4](scrape_endpoint.md#change).

What FastAPI does here without a single line of our code:

| Notation | What happens with the request `GET /api/news?limit=abc&lang=en` |
|---|---|
| `limit: Annotated[int, Query(ge=1, le=1000)] = 50` | `"abc"` → not a number → `422`; `0` → less than `ge=1` → `422`; absent → `50` |
| <code>lang: Literal["uk", "ru"] &#124; None</code> | `"en"` → not in the list → `422` |
| `-> list[dict]` | the response is JSON made of the dictionaries the parser gave; what is in them, FastAPI does not know and does not check |
| `tags`, `summary`, docstring | go into OpenAPI → `/docs` |

Next to it are service endpoints without parameters:

```python title="news_hub/api.py (fragment)"
@app.get("/health", tags=["system"], summary="Сервер працює", description=HEALTH_DOC)
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/news/count", tags=["news"], summary="Кількість новин", description=NEWS_COUNT_DOC)
async def news_count(store: StoreDep) -> dict[str, int]:
    return {"count": store.count()}
```

`/health` is the simplest endpoint: "I am alive" (its summary means "The server is working"; the second one means "Number of news items"). Monitoring systems ask it, and in step 10 Docker does.

??? question "Think: how does FastAPI know that `news_count` returns a JSON object with a number?"
    From the annotation of the result: `-> dict[str, int]`. FastAPI reads it the same way as parameter types: it goes into `/docs` as the response schema. `list_news`, however, returns `list[dict]`, "a list of dictionaries, and what is in them is unknown". That is exactly how `/docs` describes it.

## Result: starting it and the first requests { #result }

The server is started by the command `fastapi dev`. Under the hood is **uvicorn**: a program that listens on a network port, reads HTTP requests and passes them to the FastAPI application. From the folder `steps/01_fastapi_basics`:

```bash
pip install -r requirements.txt
fastapi dev                             # INFO: Uvicorn running on http://127.0.0.1:8000
```

- Which application to run, `fastapi dev` reads from `pyproject.toml`: `[tool.fastapi] entrypoint = "news_hub.api:app"`, "the module `news_hub/api.py`, the variable `app`".
- `dev` restarts the server when the code changes. This is handy during development. For production there is `fastapi run`, without restarting.

In a second terminal (or in a Python console), send requests with the `httpx` client. It is an HTTP library: it sends requests the same way Taras's app would.

??? question "Think: the server has just started. What will `GET /api/news` return? And `/api/news/count`?"
    ```python
    import httpx

    api = httpx.Client(base_url="http://127.0.0.1:8000")
    print(api.get("/health").json())
    print(api.get("/api/news").json(), api.get("/api/news/count").json())
    ```

    ```text
    {'status': 'ok'}
    [] {'count': 0}
    ```

    The storage is empty: nobody has collected any news yet. An empty list is not an error but the correct answer "there is no news". The statistics answer just as honestly: `{'total': 0, 'category': {}, 'lang': {}, 'source': {}}`.

Let us collect the news from the snapshot (168 news items the parser collected earlier). The collection endpoint itself is taken apart in [section 4](scrape_endpoint.md), here we only use it:

```python
report = api.post("/api/scrape", json={"source": "snapshot"}).json()
print({key: report[key] for key in ("news_found", "news_saved", "news_total")})

response = api.get("/api/news", params={"lang": "uk", "limit": 2})
print(response.status_code, response.headers["content-type"])
for news in response.json():
    print(news)
print(api.get("/api/news/stats").json())
```

??? question "Think: `limit=2` and `lang=uk`. How many news items will come, and what fields will they have?"
    ```text
    {'news_found': 168, 'news_saved': 168, 'news_total': 168}
    200 application/json
    {'title': 'Реформа ВСУ', 'url': 'https://www.rbc.ua/ukr/news/reforma-zsu-kih-zmin-armiyi-chekati-vzhe-1777644218.html', 'category': '', 'description': '', 'datetime': ''}
    {'title': 'Долги теплокоммунэнерго перед "Нафтогазом" превысили 150 млрд грн, - Свириденко', 'url': 'https://www.rbc.ua/ukr/news/borgi-teplokomunenergo-pered-naftogazom-perevishchili-1778323211.html', 'category': '', 'description': '', 'datetime': ''}
    {'total': 168, 'category': {'': 168}, 'lang': {'ru': 138, 'uk': 30}, 'source': {'rbc.ua': 167, 'auto.rbc.ua': 1}}
    ```

    Two news items, as asked, and exactly the five fields the parser put into the dictionary. The time is the string `datetime`, empty in these two items; in later ones it is `'14:19'`, `'13:40'`.

Three observations. Remember them: they will come back in [Why Not dict: 5 Problems](pains.md).

- **`category` is empty everywhere.** The statistics honestly say `{'': 168}`: the feed has no category, and a dictionary cannot "derive" it from the address.
- **The language comes from the URL string.** Both news items lie under `/ukr/`, so the filter `lang=uk` found them, although the headlines are in Russian (`Реформа ВСУ`, "Reform of the Armed Forces", and `Долги …`, "Debts …"). The storage guesses the language from the substring `"/ukr/"` in the address, not from the text. The aggregator will learn to detect the language by content with an LLM in [step 7](../07_llm_api/index.md).
- **The response has no `lang` and `source`.** Filtering by them works, but Taras cannot see them: the storage computes them on the fly, they are not in the dictionary.

??? question "Think: the snapshot has 168 news items. What will `?skip=160` return (with the default `limit` of 50)?"
    Eight news items: 160 were skipped, 168 − 160 = 8 were left. This is less than `limit`, and that is normal: `limit` is a **maximum**, not a promise. A run returned a list of length `8`.

## 422: a validation error { #errors }

Now the thing for which we described parameters with types. Wrong parameters do not even reach our function. FastAPI answers with the code `422 Unprocessable Content` ("cannot process the content") with a list of errors.

??? question "Think: `?limit=0`. What will Taras get: an empty list, the default `limit=50`, or an error? And `?limit=abc` and `?lang=en`?"
    A `422` error in all three cases. The function `list_news` is not called even once:

    ```python
    for params in ({"limit": 0}, {"limit": "abc"}, {"lang": "en"}):
        response = api.get("/api/news", params=params)
        error = response.json()["detail"][0]
        print(response.status_code, params, "→", error["loc"], error["msg"])
    ```

    ```text
    422 {'limit': 0} → ['query', 'limit'] Input should be greater than or equal to 1
    422 {'limit': 'abc'} → ['query', 'limit'] Input should be a valid integer, unable to parse string as an integer
    422 {'lang': 'en'} → ['query', 'lang'] Input should be 'uk' or 'ru'
    ```

    The default value works only when the parameter is **absent**. If the parameter is there but wrong, that is an error, not a reason to quietly substitute something else.

The full response to `?limit=0`:

```json
{"detail": [{"type": "greater_than_equal", "loc": ["query", "limit"],
             "msg": "Input should be greater than or equal to 1", "input": "0", "ctx": {"ge": 1}}]}
```

`detail` is a **list**: if there are several errors, FastAPI returns all of them at once. Each error has the same fields:

| Field | What it says |
|---|---|
| `loc` | where the error is: `["query", "limit"]` is the query string parameter `limit`; for a request body it will be `["body", …]` |
| `msg` | what is wrong, in human language |
| `type` | the error code for programs: `greater_than_equal`, `int_parsing`, `literal_error`… |
| `input` | what arrived (the string `"0"`: in a URL everything is a string) |

Postman, a frontend and a bot get the same format: learn to read it once and you read it everywhere.

??? question "Think: Taras sent `limit=0` as a number. Why does `input` hold the string `'0'`?"
    Because an address is text. `?limit=0` is sent as the characters `l-i-m-i-t-=-0`. There are no numbers in a URL, only strings. The type `int` in the signature is what makes FastAPI first turn the string `"0"` into a number and then check `ge=1`. That is also why `"abc"` gives a different error: it could not be turned into a number at all (`int_parsing`).

Two more cases that are easy to predict wrongly. Answer on your own first.

??? question "Think: `?lang=`, the parameter is there but empty. Is that “the language is not given” (`None`) or an error?"
    An error. The response:

    ```text
    422 {"detail":[{"type":"literal_error","loc":["query","lang"],"msg":"Input should be 'uk' or 'ru'","input":"","ctx":{"expected":"'uk' or 'ru'"}}]}
    ```

    `None` means "the parameter is **not** in the address". An empty string `""` is a value, and it is neither `uk` nor `ru`. If a client builds the address from empty form fields, it has to skip the empty parameters rather than send `lang=`.

??? question "Think: Taras sent an extra parameter `?foo=bar` that is not in the signature. `422` or not?"
    No: `200`, and two news items in the list (the request was `?lang=uk&limit=2&foo=bar`). FastAPI simply ignores unknown query string parameters. So a typo in a name (`?lmit=5`) gives no error: the parameter silently does not work, and the default 50 news items come back. If "the filter does not work", check the spelling of the name first.

The limits work on both sides. `?skip=-1` gives `Input should be greater than or equal to 0`, and `?limit=1001` gives `Input should be less than or equal to 1000`.

## Where the core came from { #origin }

The API was not written from scratch. Its base is the first FastAPI prototype of the aggregator: 618 lines, 16 endpoints, MongoDB, NLP, an archive parser. That is too much for the first step: a beginner would immediately get lost in sixteen endpoints, MongoDB and NLP. So the **core** was taken, and the rest was moved to steps where the ground for it appears:

| Prototype endpoints | What became of them | Where they come back |
|---|---|---|
| `/health`, `GET /api/news`, `/count`, `/stats`, `POST /api/scrape`, `DELETE /api/news` | **taken**: the core | this step |
| MongoDB in every endpoint | → `NewsStore` through `Depends` | [step 3](../03_sqlalchemy_alembic/index.md): SQLAlchemy |
| archive collection and `/api/scrape/jobs` (`BackgroundTasks`) | background collection | [step 4](../04_middleware_redis/index.md) |
| `/keywords`, `/entities`, `/reanalyze` (spaCy, langdetect) | text analysis | [step 7](../07_llm_api/index.md): LLM |
| `/trends`, `/timeline` (`$regex` from a user string) | search | step 3 (SQL); security in [step 8](../08_security/index.md) |
| CORS `allow_origins=["*"]` + `allow_credentials=True` | removed: there is no browser client | — |

And what changed in what was taken:

| In the prototype | Became | Why |
|---|---|---|
| a second news model: 13 fields separate from the parser | the dictionary from the parser as it is | one shape for the whole project; a model for it is [step 2](../02_typing_pydantic/index.md) |
| <code>lang: str = Query(default="", description="uk &#124; ru &#124; unknown")</code> (the old notation: the rule in the place of the default value) | <code>lang: Literal["uk", "ru"] &#124; None</code> | `?lang=en` gives `422`, not an empty list |
| <code>mode: str = Field(pattern="^(async&#124;sequential)$")</code> | `mode: Literal["async", "sequential"]` | the same without a regex; mypy knows the values |
| `from fastapi import HTTPException` inside functions | imports at the top of the module | readability |
| 16 endpoints | 6 + `openapi_tags` | the core, grouped in `/docs` |

??? question "Think: in the prototype `lang` was a `str` with the description `uk | ru | unknown`. What would Taras get on `?lang=en`? How is this worse than `422`?"
    An empty list and code `200`. A description is only text for a human, it does no checking. The server would look for news with the language `en`, find none and honestly return `[]`.

    Taras sees `200` and an empty list. He will decide that there is simply no news, not that he made a mistake. The error hides. With `Literal["uk", "ru"]` he gets `422` and the text `Input should be 'uk' or 'ru'` right away.

## The rule { #rule }

!!! tip "Rule"
    Describe a parameter with a type and a constraint (`int`, `Query(ge=1)`, `Literal[...]`) instead of checking it with `if`s inside the function. Then the check, the `422` with the exact place of the error and the description in `/docs` appear together and do not drift apart.

## Summary { #summary }

1. **A route is a method plus a path** tied to a function: `@app.get("/api/news")`.
2. **A function parameter of a simple type is a query string parameter.** Its type and `Query(...)` are the validation rules.
3. **A wrong request does not reach the function:** FastAPI answers `422`, and `loc` in the response says where exactly the error is.
4. **The annotation of the result sets the shape of the response in `/docs`.** `-> list[dict]` says only "a list of dictionaries": FastAPI does not know what is in them.
5. **A default value is only for an absent parameter.** Unknown parameters are ignored, so a typo in a name stays silent.

## Check yourself { #self-check }

1. What response does `GET /api/news?limit=5000` get, and what will be in `loc`?
2. Taras says: "The filter `?categry=Новини` does not work, all news comes back". Why is there no `422`?
3. You want `limit` to be no greater than 100. What do you change in the code, and what else changes by itself?
4. Why do the statistics show `category: {'': 168}`, although news on the site has sections?

??? success "Answers"

    1. `422`, `loc: ["query", "limit"]`, `msg: Input should be less than or equal to 1000`.
    2. FastAPI ignores unknown parameters, and `category` was not passed, so the default value `""` applies: "no filter". The typo has to be fixed.
    3. `limit: Annotated[int, Query(ge=1, le=100)] = 50`. Together with the check, the parameter description in `/docs` (`maximum: 100`) and the text of the `422` error change.
    4. The parser puts into the dictionary what it sees in the feed, and there is no category there. A dictionary promises nothing and derives nothing. How a model will derive the category from the URL is shown in [step 2](../02_typing_pydantic/newsitem_in_api.md).

**Next:** [FastAPI Shared Resource: Depends with Lifespan Scope](depends_and_lifespan.md): where `store: StoreDep` comes from. The endpoints already use the storage, but it is not yet visible who creates it and why the function does not do it itself.

**Official documentation:** [FastAPI: First Steps](https://fastapi.tiangolo.com/tutorial/first-steps/): the first application and `/docs`; [Query Parameters and String Validations](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/): `Annotated` and the `Query` rules.

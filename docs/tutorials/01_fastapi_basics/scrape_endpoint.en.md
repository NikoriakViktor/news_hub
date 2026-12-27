---
title: "FastAPI Web Scraping: Run a Scraper with a POST Request"
description: "How to run a scraper through a FastAPI API: a request body with BaseModel and Literal, parallel page loading, no duplicates on repeat, SSRF protection."
---

# FastAPI Web Scraping: Run a Scraper with a POST Request

**In short.** To run a scraper through an API, make a `POST` endpoint and describe its body with a `BaseModel` class: which pages to collect and in which mode. Load the pages at the same time, and the collection takes as long as the slowest one. Always check the addresses, otherwise the server will go anywhere.

> Step 1 · section 4 of 7. Code: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/api.py), [`news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/scraper.py).
> Theory: [Request Body and Validation → how the body is checked](../../03_fastapi_core/request_body.md#inside).

> **What you will take away from this section.** You will see how data for an action arrives in the **body** of a request and how a template class of the body checks it in the same way as query string parameters. You will add a rule of your own, "rbc.ua only", and see why it is a matter of security and not just of convenience. And you will measure how much faster it is to download pages at the same time than one after another.

## The task { #task }

After the server starts, the storage is empty. Taras wants a "refresh" button: press it, and the aggregator collects fresh news. So the aggregator must collect news **on an HTTP request**, with various settings:

- **where from**: the live site or a saved snapshot (the site is not reachable from every network);
- **how**: pages at the same time or one after another;
- **what**: the standard list of pages or your own.

And report what came out: how many were found, how many are new, how many there are in total.

??? question "Think: should this be `GET` or `POST`? And where to put the settings: in the query string (`?mode=async`) or somewhere else?"
    `POST`. The request **changes** the server's state: after it, news appears in the storage. By convention `GET` only reads, and a browser or proxy may repeat it or cache it.

    The settings go into the request **body**, as JSON. There are several of them, including a list of addresses. In a query string this would be awkward (`?pages=...&pages=...`), and an address with such data settles in logs. The body is the natural place for a "slip" with data for an action.

## Idea: an order slip on a separate sheet { #idea }

In [section 1](fastapi_app.md#idea) Taras wrote the order right on the envelope: `?lang=uk&limit=2`. For simple filters that is enough.

Now the order is more complex: "collect from the site, at the same time, these pages". Such a thing is written on a **separate sheet inside the envelope**, in the request body. And the waiter (FastAPI) checks the sheet against a **template**: which fields there are, which values are allowed, what the defaults are.

One field of the template needs special attention: `pages`, a list of addresses. The server will go to these addresses itself. It is like letting a guest write the address of any warehouse on the slip, and the cook drives there for groceries. We will come back to this in the section [Security](#ssrf).

## The change: the request body is a template class { #change }

The body template is a class that inherits from `BaseModel`. `BaseModel` comes from the **Pydantic** library, on which FastAPI stands. What else it can do is the topic of [step 2](../02_typing_pydantic/index.md). Here one thing is enough: the fields of the class with types are the rules for the JSON in the body, just as parameter types are the rules for the query string.

```python title="news_hub/api.py (fragment)"
class ScrapeRequest(BaseModel):
    source: Literal["live", "snapshot"] = Field("live", description="live — сайт; snapshot — збережений знімок")
    mode: Literal["async", "sequential"] = Field("async", description="сторінки одночасно чи по черзі")
    pages: list[str] | None = Field(None, max_length=20, description="порожньо — стандартний список сторінок")


@app.post("/api/scrape", tags=["scrape"], summary="Зібрати новини", description=SCRAPE_DOC)
async def scrape(
    request: ScrapeRequest,
    store: StoreDep,
    scrapers: Annotated[dict[str, Scraper], Depends(get_scrapers)],
) -> dict:
    """Downloads the pages (or the snapshot) and saves new news as the parser gave it."""
    for url in request.pages or []:                      # we check the addresses by hand
        host = urlsplit(url).hostname or ""
        if not host.endswith("rbc.ua"):
            raise HTTPException(422, f"сервер завантажує лише сторінки rbc.ua, а не {host or url!r}")
    if request.source == "snapshot":
        outcome = ScrapeOutcome(pages=[], news=load_snapshot(), total_time=0.0)
    else:
        outcome = await scrapers[request.mode](request.pages)

    saved = store.add_many(outcome.news)
    return {"source": request.source, "mode": request.mode, "total_time": outcome.total_time,
            "pages": outcome.pages, "news_found": len(outcome.news), "news_saved": saved,
            "news_total": store.count()}
```

The Ukrainian strings are descriptions for `/docs`: "live: the site; snapshot: a saved snapshot", "pages at the same time or one after another", "empty: the standard list of pages", the summary "Collect news", and the error "the server downloads only rbc.ua pages, not …". Let us take `ScrapeRequest` apart field by field:

- `source: Literal["live", "snapshot"] = "live"`: only two values; if not passed, we collect from the site.
- `mode: Literal["async", "sequential"] = "async"`: at the same time or one after another.
- `pages: list[str] | None`: a list of strings or nothing. `max_length=20` means no more than 20 addresses: one request will not make the server download a thousand pages. The type `str` does not check that a string really is an address.
- `description=...`: hints that go into `/docs`.

The body of `scrape` reads like a recipe:

1. **A manual check of the addresses.** `urlsplit` takes the string apart, `hostname` is the domain. Not rbc.ua: `HTTPException(422, ...)`, and FastAPI turns the exception into a response with this code and text.
2. If `source == "snapshot"`, we take the news from the snapshot, no network needed.
3. Otherwise we call the needed scraper: `scrapers[request.mode]`. `await`, because downloading pages takes time, and while it goes on, the server serves others ([section 6](async_measurements.md)).
4. `store.add_many` saves the news **as the parser gave it** and says how many of them are new.
5. We return a report, a dictionary.

How FastAPI tells where to take each parameter of the function `scrape` from:

| Parameter | Type | Where from |
|---|---|---|
| `request: ScrapeRequest` | a `BaseModel` subclass | from the request **body** (JSON) |
| `store: StoreDep` | `Annotated[..., Depends(...)]` | from a dependency |
| `scrapers: Annotated[..., Depends(get_scrapers)]` | a dependency | from a dependency, so the test replaces it |
| `limit: int` in `list_news` | a simple type | from the **query string** `?limit=5` |

The scraper is a dependency too (`get_scrapers`), not a direct call of `scrape_all_async`. That is why the test from the [previous section](depends_and_lifespan.md#tests) replaces it and does not go to the network.

??? question "Think: all fields of `ScrapeRequest` have default values. What happens if you send `POST /api/scrape` with no body at all?"
    `422`. The response:

    ```text
    422 {"detail":[{"type":"missing","loc":["body"],"msg":"Field required","input":null}]}
    ```

    It is the **fields** of the class that have default values, not the body itself. The parameter `request: ScrapeRequest` has no default, so the body is required. The minimal body is an empty object `{}`: then all fields take their defaults (`live`, `async`, the standard pages), and a live collection starts.

??? question "Think: a client sent the same data, but as a form (`source=snapshot`) and not as JSON. Will FastAPI understand it?"
    No:

    ```text
    form: 422 {"detail":[{"type":"model_attributes_type","loc":["body"],"msg":"Input should be a valid dictionary or object to extract fields from","input":"source=snapshot"}]}
    ```

    A `BaseModel` subclass as a parameter means "the body is a JSON object". The string `source=snapshot` is not an object. In `httpx` JSON is sent with `json=...`, not `data=...`.

## What happens during the request { #flow }

Let us follow one request `POST /api/scrape {"mode": "async"}` from the client to the report:

```mermaid
sequenceDiagram
    participant C as Client (Postman, httpx)
    participant F as FastAPI
    participant S as scrape_all_async
    participant R as rbc.ua
    participant DB as NewsStore

    C->>F: POST /api/scrape {"mode": "async"}
    F->>F: JSON → ScrapeRequest (otherwise 422)
    F->>F: pages: domain rbc.ua? (otherwise HTTPException 422)
    F->>S: pages = None → 7 standard pages
    par at the same time, asyncio.gather
        S->>R: GET /ukr/news/
        S->>R: GET /rus/news/
        S->>R: … 5 more pages
    end
    R-->>S: HTML or an error
    S-->>F: ScrapeOutcome: raw news + time of each page
    F->>DB: add_many(dictionaries as they are)
    DB-->>F: how many are new
    F-->>C: 200 dict report
```

There is one check here, at the input: JSON → `ScrapeRequest` plus a manual check of the domain. That is the **client's request**. And the **data from someone else's site**, the headlines, addresses, times, goes into the storage without any check. If the site made a mistake or changed its layout, garbage will reach Taras. This is the main pain of the step, and [Why Not dict: 5 Problems](pains.md) is devoted to it.

## Result: the snapshot, collecting again, a foreign site { #result }

Predict first, then look. Four requests:

1. collect the snapshot twice in a row;
2. ask for a page from a foreign site;
3. send `"mode": "fast"`.

??? question "Think: what will `news_saved` be the second time? And will the errors for a foreign site and for `mode` look the same?"
    ```python
    api.post("/api/scrape", json={"source": "snapshot"})                 # перший збір: 168 нових
    again = api.post("/api/scrape", json={"source": "snapshot"}).json()
    print("вдруге:", {key: again[key] for key in ("news_found", "news_saved", "news_total")})

    response = api.post("/api/scrape", json={"pages": ["https://example.com/admin"]})
    print(response.status_code, response.json())

    response = api.post("/api/scrape", json={"mode": "fast"})
    print(response.status_code, response.json()["detail"][0]["loc"], response.json()["detail"][0]["msg"])
    ```

    ```text
    вдруге: {'news_found': 168, 'news_saved': 0, 'news_total': 168}
    422 {'detail': "сервер завантажує лише сторінки rbc.ua, а не 'example.com'"}
    422 ['body', 'mode'] Input should be 'async' or 'sequential'
    ```

    Here `вдруге` means "the second time", and the error text says "the server downloads only rbc.ua pages, not 'example.com'".

What we see:

- Collecting again does not duplicate news (`news_saved: 0`): the storage key is `url`.
- `loc` for `mode` is `["body", "mode"]`: the error is in the request body, not in the query string.
- **Two `422` errors, two different formats.** For `mode`, `detail` is a list with `loc`, `msg`, `type`. For a foreign site it is just a string: we raised `HTTPException` by hand, and FastAPI does not know which field is at fault. Our response will break the code of a client that reads `detail[0]["loc"]`.

??? question "Think: `['not a url']` was sent in `pages`. And `['ftp://www.rbc.ua/x']`? What will the manual check catch?"
    ```text
    bad url: 422 {'detail': "сервер завантажує лише сторінки rbc.ua, а не 'not a url'"}
    ftp: 200 {..., 'pages': [{'url': 'ftp://www.rbc.ua/x', ..., 'count': 0, 'error': 'NonHttpUrlClientError: ftp://www.rbc.ua/x'}], 'news_found': 0, ...}
    ```

    The check rejected `not a url`, but with a strange text: "not rbc.ua", although it is not an address at all. And `ftp://www.rbc.ua/x` passed: the domain is right, and we did not check that the scheme is not `http(s)`. The request reached the scraper, and the error was seen only there. A manual check catches what you thought of, and misses what you forgot. How the type `HttpUrl` does the same is shown in [step 2](../02_typing_pydantic/newsitem_in_api.md).

??? question "Think: 21 rbc.ua addresses in `pages`. All correct. What will the server answer?"
    ```text
    21 pages: 422 ['body', 'pages'] List should have at most 20 items after validation, not 21
    ```

    `max_length=20` worked. It is a rule in a class field, so the response format is the standard one, with `loc`. Each address is correct on its own, but the list is too long. This protects against a request that would make the server download hundreds of pages.

??? question "Think: Taras checks the endpoint in a browser by typing the address `/api/scrape`. The browser sends `GET`. What will he see?"
    ```text
    GET scrape: 405 POST {"detail":"Method Not Allowed"}
    ```

    `405`: the address exists, but there is no route for `GET`. The header `allow: POST` suggests which method is needed. It is handy to send a `POST` with a body from `/docs`, Postman or `httpx` ([section 5](openapi_and_postman.md)).

## Live collection { #live }

Until now we collected from the snapshot. Now from the live site.

`scraper.py` downloads pages with `aiohttp`, an asynchronous HTTP library: while one page is loading, the program can wait for others too. The file has two functions:

- `scrape_all_async`: all pages at the same time through `asyncio.gather`;
- `scrape_sequential`: one after another, for comparison.

`fetch_one` gives every downloaded page to `parse_rbc_news`, the parser from [section 3](parser.md).

For each page the scraper records when it started and finished (seconds from the start), how many news items there were and whether there was an error:

```python
report = api.post("/api/scrape", json={"pages": ["https://www.rbc.ua/ukr/news/"]}).json()
for page in report["pages"]:
    print(page["url"], "→ новин:", page["count"], "| помилка:", page["error"])
```

```text
https://www.rbc.ua/ukr/news/ → новин: 32 | помилка: None
```

In the output `новин` means "news items" and `помилка` means "error". The feed is alive, so the number changes from run to run: on 2026-12-09 the same request gave `новин: 28`.

??? question "Think: 7 pages, each loads in about 0.15–0.3 s. How long will collecting take at the same time (`async`) and one after another (`sequential`)?"
    At the same time: about the time of the **slowest** page. One after another: the **sum** of all. Runs (the time depends on the network):

    | Mode | `total_time` | How the pages go |
    |---|---:|---|
    | `{"mode": "async"}` | 0.405 s | all start at 0.0 s, the longest finishes at 0.405 s |
    | `{"mode": "sequential"}` | 1.582 s | each starts when the previous one finished: 0.0 → 0.167 → 0.375 → … → 1.582 |

    This is the run of 2026-11-11. A repeated run on 2026-12-09 gave the same ratio: `async` 0.304 s (all pages started at 0.0 s), `sequential` 1.003 s (0.0 → 0.142 → 0.319 → … → 1.002).

Together it is the time of the **slowest** page, one after another the **sum** of all. Why this is so and where the limit is: [Part IV. Async](../../04_async/README.md).

??? question "Think: rbc.ua answered `403 Forbidden`, with a page saying “access denied”. What will Taras see in the report: “0 news items” or an error?"
    An error. A page with an error code (`403`, `503`) is an error and not "0 news items": `fetch_one` calls `resp.raise_for_status()`. This is how the report looked in an environment where rbc.ua answered `403`:

    ```text
    https://www.rbc.ua/ukr/news/ → новин: 0 | помилка: ClientResponseError: 403, message='Forbidden', url='https://www.rbc.ua/ukr/news/'
    ```

    The prototype did not check the status, and it parsed a "403 Forbidden" page as a feed with no news. The report would say "0 news items", and nobody would guess why. With the check, the reason is visible in the report.

## Security: why only rbc.ua { #ssrf }

Limiting `pages` to the site rbc.ua is not a formality. The prototype accepted any URL: anyone could make the server download an arbitrary address.

??? question "Think: what is dangerous about the server downloading any address it was sent? After all, the client could download it themselves."
    They could not. The server stands **in a different network** than the client. It sees addresses that are not reachable from outside: `http://localhost:…` (services on the same machine), a company's internal services, the cloud's service addresses with access keys. By asking the server to "download `http://localhost:…`", an attacker reaches, with the server's hands, where they have no access themselves.

This is **SSRF** (Server-Side Request Forgery, "forging a request on behalf of the server"): the attacker makes the server send a request that benefits the attacker. That is why the endpoint lets through only rbc.ua pages.

!!! warning "The check here is still incomplete"
    `host.endswith("rbc.ua")` also lets through the foreign domain `fakerbc.ua`: `POST /api/scrape` with `{"pages": ["https://fakerbc.ua/x"]}` returns `200`, and the server goes to a foreign site.

    Tests in [step 5](../05_api_testing/index.md) will find this hole, and full protection against SSRF will appear in [step 8](../08_security/index.md). Until then, try to formulate the correct check yourself.

## The rule { #rule }

!!! tip "Rule"
    Data for an action goes in the request body as a `BaseModel` subclass with `Literal` and constraints. Resources and external services (the storage, the scraper) come as dependencies. Whatever does not fit into a type, check before any action, and remember that a manual check catches only what you thought of.

## Summary { #summary }

1. **A parameter that is a `BaseModel` subclass is taken from the request body (JSON)**, a simple type from the query string, `Depends` from a dependency.
2. **Body errors have a `loc` that starts with `"body"`**: `["body", "mode"]`.
3. **A manual check with `HTTPException` gives a different format of `422`**, a string without `loc`, and misses what you did not think of (`ftp://`).
4. **Downloading at the same time lasts as long as the slowest page, one after another as long as the sum of all.**
5. **An address the server will go to is a security matter (SSRF).** Check the domain, and check it correctly.

## Check yourself { #self-check }

1. What is the minimal request body for collecting news from the live site with all default settings?
2. `POST /api/scrape` with `{"source": "Snapshot"}` (with a capital letter). What will the server return?
3. Why is the scraper a dependency and not a direct call of `scrape_all_async`?
4. Suggest a domain check that lets through `rbc.ua` and `www.rbc.ua` but not `fakerbc.ua`.

??? success "Answers"

    1. `{}`, an empty JSON object. With no body at all there will be `422` with `loc: ["body"]`.
    2. `422`, `loc: ["body", "source"]`: `Literal` compares exactly, `"Snapshot"` ≠ `"snapshot"`.
    3. So that a test can replace it through `dependency_overrides` and not go to the network.
    4. For example: `host == "rbc.ua" or host.endswith(".rbc.ua")`, with a dot before a subdomain. The full check (including where the address really leads) is taken apart in step 8.

**Next:** [FastAPI and Postman: Request Collection and API Checks](openapi_and_postman.md). There are already six endpoints, each with its own parameters and body. Taras needs a way to learn all this without reading our code.

**Official documentation:** [Request Body](https://fastapi.tiangolo.com/tutorial/body/): the request body as a Pydantic model; [Concurrency and async / await](https://fastapi.tiangolo.com/async/): when `def` and when `async def`.

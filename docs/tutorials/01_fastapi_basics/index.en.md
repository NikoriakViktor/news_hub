---
title: "How to Turn a Python Script into an API with FastAPI"
description: "How to turn a Python script into a web service with FastAPI: the project, files, routes, storage and launch. Step 1 of a news aggregator, parser to API."
---

# How to Turn a Python Script into an API with FastAPI

**In short.** A script becomes an API when its functions can be called with a request over the network. Keep the logic in its own module and add a file with FastAPI next to it: it accepts a request, checks the parameters, calls your function and returns JSON. In this step we do that with a news parser.

> **Code of the step:** [`steps/01_fastapi_basics`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/01_fastapi_basics).
>
> **Prerequisites:** functions, dictionaries, classes, exceptions, pytest; what a client, a server and an API are, see [Step 0](../00_first_api/index.md). The News Hub code starts here.

> **What you will take away from this step.** You will turn a script that parses news into a service. Any program will be able to ask it for news over HTTP and get JSON. You will see how FastAPI checks requests by itself, how an endpoint gets a storage without creating it, and how an API describes itself without a single line of documentation written by hand.
>
> **How to read.** Every section has "Think" questions. Answer on your own first, even by guessing, and only then open the answer. The most useful thing is to notice where your prediction differed from the run.

## Where we are { #where }

This book builds a **news aggregator**, News Hub. An aggregator is a program that collects news from sites in one place. For Dmytro this is not a convenience but a filter: after 24 February he wants to read less, without duplicates and when he decides to ([step 0](../00_first_api/index.md#story)). Over 15 steps it will grow an API, data checking, a database, a cache, LLM summaries, a Telegram bot and Docker. Every next step is a refactoring of the previous one: we do not rewrite the project, we improve the same code.

We do not start from scratch. There is a working starter parser for the site rbc.ua, the function `parse_rbc_news(html) -> list[dict]`. It gets the HTML of a page and returns a list of dictionaries. How does it find the news? First, blocks with known CSS classes. If there are none, it takes all links that have `/news/` in the address and something like "14:19 Headline" in the text. Each news item is a dictionary with five strings: `title`, `url`, `category`, `description`, `datetime`. Exactly how it does this is taken apart line by line in [Python News Scraper Example with BeautifulSoup](parser.md).

The parser has already collected 168 news items. They lie in the file `data/rbc_news_snapshot.json`.

!!! note "Where the data comes from"
    The site `www.rbc.ua` is not reachable from every network. That is why the aggregator can work on a **snapshot**: 168 news items that `parse_rbc_news` collected earlier. The parser code is the same.

But all of this lives inside a Python process. The aggregator can be used only by someone who imports the `news_hub` module into their own Python code. A browser, Postman, another program or a Telegram bot (step 9) cannot reach it.

## Story: news that nobody sees { #problem }

Taras is writing a mobile app and is ready to rework his Telegram bot so that it shows news from Dmytro's filter rather than from pages for people. He asks: "Where do I send requests? What is the address?"

There is no address. The checked news exists only in the script's memory while it is running. Neither Taras's phone nor the bot can "import a module": all they can do is send HTTP requests.

??? question "Think: what exactly has to appear so that Taras gets the news? What must this thing be able to do to be used every day?"
    Compare your list with the one below. If you named only "accept requests and return JSON", that is half of it. The other half is what makes a service reliable and convenient for other people.

What is needed is a **service**: a program that runs all the time, accepts HTTP requests and answers with JSON. And this service must:

- **check everything that comes from outside.** Taras may send `limit=0` or `lang=en`, and that must not reach our code;
- **describe itself**: which addresses, which parameters, what it returns. Otherwise clients will have to read the code;
- **not stop while it is downloading rbc.ua pages.** If collecting the news takes a second, other clients must not freeze for that second.

These three requirements are the plan of the step. By the end of the step you will meet each of them and check it with a run. And at the end you will see what this service **still cannot do**: it gives out the data from the parser as it is. Step 2 will start from this pain.

## The idea at a high level: a serving window { #idea }

Imagine that the script is a cook who cooks at home. The food is tasty, but only someone who comes into the kitchen can try it.

An API is a **restaurant with a serving window**:

- there is a **menu** with the addresses of the dishes and the rules of ordering. In FastAPI this is `/docs`, and it is printed from the code itself;
- there is a **waiter** who checks the order slip before taking it to the kitchen. "Portions: 0" is sent back at once, the cook does not even see it. In FastAPI this is type checking and the code `422`;
- the cook **does not run for groceries** on every order. The pantry is opened in the morning, and the cook takes what is needed from it. In FastAPI the pantry is opened by `lifespan` and handed out by `Depends`;
- the cook **does not stand over the pot** while the water boils: they set a timer and take up another order. In FastAPI this is `async def` and `await`.

This analogy will come back in every section of the step.

## What we add { #what }

Each requirement from the story turns into a concrete change in the code:

| What | Where | Section |
|---|---|---|
| a FastAPI application: `GET /api/news` with filters, `/count`, `/stats`, `DELETE`, `/health` | `news_hub/api.py` | [FastAPI Query Filters Example: a News List Endpoint](fastapi_app.md) |
| the `NewsStore` storage and the dependencies `Depends`, `lifespan` | `news_hub/store.py`, `api.py` | [Storage through `Depends`](depends_and_lifespan.md) |
| how the starter parser gets news out of HTML: BeautifulSoup, two strategies | `news_hub/parser.py` (starter) | [Python News Scraper Example with BeautifulSoup](parser.md) |
| `POST /api/scrape`: collecting news on an HTTP request | `news_hub/api.py`, `scraper.py` | [Collecting through the API](scrape_endpoint.md) |
| the API description `/docs`, `/openapi.json`, a Postman collection | `postman/` | [OpenAPI and Postman](openapi_and_postman.md) |
| measurements: `async def` against blocking code | `examples/fastapi_demo` | [Async vs Sync: Measurements](async_measurements.md) |
| what this code lets through and why FastAPI will not solve it | `tests/test_api.py`, the tests `test_pain_*` | [Why Not dict: 5 Problems](pains.md) |

## Architecture: before → after { #architecture }

So far News Hub has been a **script**: your code called `parse_rbc_news`. In step 1 it becomes a **service**: a client sends a request, and the service calls the right functions itself.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["before step 1: a script"]
        direction LR
        U0["your code<br>import news_hub"] --> P0["parser.py<br>parse_rbc_news"] --> D0["list[dict]"]
    end
    subgraph NEW ["step 1: a service"]
        direction LR
        C["client<br>browser, Postman, httpx"] --> API["api.py<br>routes, ScrapeRequest"]
        API -- "Depends" --> ST["store.py<br>NewsStore"]
        API -- "Depends" --> SC["scraper.py<br>aiohttp, gather"]
        SC --> P["parser.py<br>list[dict]"]
        P --> ST
    end
    OLD --> NEW

    class U0,P0,D0 step
    class C,SC,P step
    class API warning
    class ST success
```

The three ideas of this scheme:

- **Layers.** Each file knows only its own business. `api.py` knows HTTP (routes, codes, the request body), `scraper.py` knows the network, `parser.py` knows HTML, `store.py` knows storing. Step 3 will replace only `store.py`.
- **Dependencies through `Depends`.** An endpoint does not create the storage and does not choose the scraper, it receives them. That is why a test replaces the scraper with one line.
- **News items are dictionaries.** Only the parser knows what is in them. FastAPI checks Taras's request, but not the data it gives him. This hole is the topic of [Why Not dict: 5 Problems](pains.md) and of the whole of step 2.

??? question "Think: in step 3 the news will move into a database. Which files will have to change, and which will not?"
    Only `store.py`. The endpoints in `api.py` do not create the storage, they **receive** it through `Depends` ("give me the storage"). They do not care what it is: a dictionary in memory or a database. As long as it has the same methods `find`, `add_many`, `count`.

    The same idea gives one more advantage already now. A test can replace the scraper with one line and not go to the network. How exactly is shown in [Storage through `Depends`](depends_and_lifespan.md#tests).

??? question "Think: FastAPI will reject `GET /api/news?limit=0` with code `422`. And if the parser gives a news item with the headline `Коротко` (“In brief”), who will stop it?"
    Nobody. FastAPI checks what **comes** in a request: parameters, body. What an endpoint **returns** in this step is a dictionary, and FastAPI gives it out as it is. The run is in [Why Not dict: 5 Problems](pains.md).

## Files of the step { #files }

| File | What is in it | New? |
|---|---|---|
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/api.py) | the application, dependencies, the `ScrapeRequest` body, 6 endpoints | new |
| [`news_hub/store.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/store.py) | `NewsStore`: news dictionaries in memory, the key is `url`; the language and source come from the URL string | new |
| [`news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/scraper.py) | `scrape_all_async`, `scrape_sequential` on aiohttp | new |
| [`postman/news_hub.postman_collection.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/postman/news_hub.postman_collection.json) | 7 requests with checks | new |
| [`tests/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/tests/test_api.py) | 13 tests through `TestClient`: 10 about the API and 3 `test_pain_*` that record what the code lets through | new |
| [`news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/parser.py), `snapshot.py`, `data/` | the starter parser `parse_rbc_news` (BeautifulSoup; taken apart in [section 3](parser.md)) and a snapshot of 168 news items | starter |

## Reading order { #reading-order }

1. [FastAPI Query Filters Example: a News List Endpoint](fastapi_app.md): the first application, running it, `422`.
2. [FastAPI Shared Resource: Depends with Lifespan Scope](depends_and_lifespan.md): where an endpoint takes resources from.
3. [Python News Scraper Example with BeautifulSoup](parser.md): `parse_rbc_news` line by line on a saved rbc.ua page.
4. [Collecting through the API](scrape_endpoint.md): the request body, a validator, live collection.
5. [FastAPI and Postman: Request Collection and API Checks](openapi_and_postman.md): the API description and checking requests.
6. [FastAPI Async vs Sync Performance: Measured on Real Code](async_measurements.md): what blocks a server and how to prove it.
7. [Why Not dict: 5 Problems](pains.md): what FastAPI does not check, and why step 2 closes this.
8. [Checkpoint](checkpoint.md): tests, practice, self-check.

Theory for the step: [FastAPI Basics: Endpoints, Parameters, Pydantic, Depends](../../03_fastapi_core/README.md) and [Part IV. Async](../../04_async/README.md); for the parser: [Python BeautifulSoup Tutorial: find_all and CSS Selectors](../../01_http_and_rest/html_parsing.md) and [Is Web Scraping Legal? robots.txt and Polite Scraping](../../01_http_and_rest/scraping_responsibly.md) from Part I.

## Running it { #run }

From the step folder `steps/01_fastapi_basics`:

```bash
pip install -r requirements.txt
pytest -q                           # 15 passed
fastapi dev                         # → http://127.0.0.1:8000/docs
```

This step does not pass `mypy --strict`: `Found 21 errors in 5 files`, and almost all of them are `Missing type arguments for generic type "dict"`. The code does not say what lies in the dictionary. This is a pain too, and step 2 closes it.

## What is next { #next }

Start with [FastAPI Query Filters Example: a News List Endpoint](fastapi_app.md) and follow the [reading order](#reading-order); the step is closed by the [checkpoint](checkpoint.md). And after the step, here is what comes next.

At the end of the step you will have a working service. But two weaknesses will remain.

The first is the data: the service gives out dictionaries from the parser, and nobody checks them. That is [Why Not dict: 5 Problems](pains.md) and [Step 2. Types and Pydantic](../02_typing_pydantic/index.md).

The second is memory:

??? question "Think: you collected 375 news items and then restarted the server. How many news items will `GET /api/news/count` show?"
    Zero. A run, before the restart and after it:

    ```text
    {'count': 375}
    {'count': 0}
    ```

    `NewsStore` keeps the news in a dictionary in the process memory. The process stopped, and the memory was freed.

It is closed by [Step 3. The Database: SQLAlchemy and Alembic](../03_sqlalchemy_alembic/index.md): it will replace `NewsStore` with a database **with the same methods**, so the endpoints will not change. But first comes [Step 2](../02_typing_pydantic/index.md): data you can trust.

**Official documentation:** [Tutorial — User Guide](https://fastapi.tiangolo.com/tutorial/): the official order of topics; [FastAPI: First Steps](https://fastapi.tiangolo.com/tutorial/first-steps/): the first application and `/docs`.

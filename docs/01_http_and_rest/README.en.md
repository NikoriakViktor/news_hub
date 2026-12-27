---
title: "HTTP and REST API Basics: Explained with Examples"
description: "HTTP and REST API basics with examples: request and response, methods, status codes, URLs, pagination, versions and error format, shown on a notes API."
---

# HTTP and REST API Basics: Explained with Examples

**In short.** HTTP is the set of rules by which a client and a server exchange messages: the client sends a request, the server returns a response. A REST API uses these rules to work with data through addresses and methods, for example `GET /notes/2`. This part takes every detail of that conversation apart.

> **What you will take away from this part.** You will learn to see an API the way a client sees it: what exactly travels over the network, what each part of a request and a response means, and how those parts add up to a convenient, predictable contract. What an API is and which kinds there are (REST, gRPC, GraphQL, WebSocket), the principles of REST, status codes, versioning: it is all here. The first seven chapters explain everything on familiar ground: the notes API that [Dmytro builds for Taras's app](../notes_tutorial/index.md#story), and Olena uses it. The harder examples, other people's news sites and the weather station API `examples/meteo_api`, come later, once the basics are in place.
>
> **How to read.** The chapters form a chain: each one answers a question that comes up after the previous one. Every chapter has "Think" questions. First answer them yourself, even if it is a guess, and only then open the hint.

## The map of this part: from one letter to a whole service { #map }

Dmytro has notes on a server, and Taras has a phone app that wants to show them. What is the first question? Not "which framework", but **what actually travels between the client and the server**. That is where we start.

1. **[HTTP Request Structure Explained: Headers, Body, Cookies](http_anatomy.md)**: *what is a message made of?* You will see an HTTP request byte by byte, like a letter: the first line, the headers, the body. And you will find out where FastAPI takes each parameter of your function from.
2. **[HTTP Methods](http_methods.md)**: *what does the action in the first line mean?* Why a `GET` can be safely repeated and a `POST` cannot. What safety and idempotency are, and what follows from them for caching.
3. **[HTTP Status Codes for REST APIs: List and When to Use](status_codes.md)**: *how does the server say how it all ended?* The status code is the first thing a client looks at. Who is to blame, whether to retry, whether the response can be cached: all of it is in three digits.
4. **[REST API Principles Explained with Examples](rest_principles.md)**: *how do methods and codes add up to a whole style?* Fielding's constraints: which of them modern JSON APIs follow strictly, and why.
5. **[REST API Pagination: Offset vs Cursor, Filters, Sorting](collections.md)**: *how to return many records?* The list endpoint is the busiest one in an API. This is where pages "slide", deep pages slow down, and sort parameters turn into a security hole.
6. **[API Versioning Best Practices with FastAPI Examples](versioning.md)**: *how to change the contract without breaking clients?* Which changes are compatible, when to start a new version and how to live with two.
7. **[REST API Error Handling: Problem Details (RFC 9457)](errors.md)**: *how to explain what went wrong?* The code says "what", the body has to explain "why" and what to do about it. One error format for the whole API.
8. **[HTTP Clients: requests, httpx, aiohttp](http_clients.md)**: *what if our server becomes a client itself?* Timeouts, the connection pool, retries, concurrent requests, encoding, and the choice between three libraries.
9. **[Chrome DevTools Network Tab Explained for Web Scraping](browser_devtools.md)**: *what exactly will a scraper receive?* Three views of one page: the HTML from the network (`Ctrl+U`), the tree after JavaScript (Elements) and the page's requests (Network). A selector in the console, "Copy as cURL" without the session, a fragment as a fixture.
10. **[Python BeautifulSoup Tutorial: find_all and CSS Selectors](html_parsing.md)**: *the client has brought a page, how do you get data out of it?* HTML as a tree, parsers, `find` and CSS selectors, text, attributes and addresses, a fallback strategy for when the layout changes, parsing and the event loop.
11. **[Is Web Scraping Legal? robots.txt and Polite Scraping](scraping_responsibly.md)**: *may you take this data, and how often?* RSS and APIs instead of HTML, `robots.txt`, the pace of requests, an honest `User-Agent`, a cache, personal data, JavaScript pages.
12. **[What Kinds of API There Are](api_styles.md)**: *do you always need REST?* GraphQL, gRPC, WebSocket, SSE, webhook: who starts the conversation and how many messages it has.
13. **[REST API Refactoring Example: Migrating from v1 to v2](legacy_case.md)**: *what does all this look like on a real API with flaws?* The first version of the Meteo API next to the second one: what was wrong, what changed and how to move clients over without breaking anyone.
14. **[API Architecture Example: Layers, Client, Map and Docker](meteo_architecture.md)**: *how to split a service into parts?* The storage, the API, the client and the weather map: who knows what, the path of one request, Docker Compose and tests.

The first seven chapters are the **language**: what a conversation between a client and a server is made of and how to make it predictable. All of it is shown on notes, and it is enough to start the tutorial. Then a harder project begins: the news. Chapters 8–11 are our server as a client: download someone else's page, look at it through the browser's eyes, get the news out of it and do it politely. Chapters 12–14 are a **deeper look** (the menu groups them that way too): other API styles, fixing a real API and the architecture of a whole service; you can come back to them later.

**Where this is used in the tutorial.** First of all, in the notes route: [chapters 1–4](../notes_tutorial/01_first_api.md) (the first API, reading, writing and CRUD) refer to this part, and versions, pagination and the error format will be needed later. Then in the news: this part is the theory for [Step 0. What an API Is and What We Will Build](../tutorials/00_first_api/index.md) and [Step 1. The First API with FastAPI](../tutorials/01_fastapi_basics/index.md) (the parser is in [Step 1 → News Parser](../tutorials/01_fastapi_basics/parser.md)); pagination and CRUD will be needed in [Step 3](../tutorials/03_sqlalchemy_alembic/index.md).

## Chapters { #chapters }

The same sequence as a reference table: each chapter and the code it is built on.

| Chapter | Code | Status |
|---|---|---|
| [HTTP Request Structure Explained: Headers, Body, Cookies](http_anatomy.md) | `examples/http_anatomy/inspect_app.py`, `raw_client.py` | ready |
| [HTTP Methods: Safety, Idempotency, Caching](http_methods.md) | `examples/http_anatomy/methods_app.py` | ready |
| [HTTP Status Codes for REST APIs: List and When to Use](status_codes.md) | `examples/http_anatomy/codes_app.py` | ready |
| [REST API Principles Explained with Examples](rest_principles.md) | `examples/http_anatomy/memory_app.py`, `cache_app.py`, `cache_demo.py` | ready |
| [REST API Pagination: Offset vs Cursor, Filters, Sorting](collections.md) | `examples/pagination/pagination_app.py`, `pagination_demo.py` | ready |
| [API Versioning Best Practices with FastAPI Examples](versioning.md) | `examples/versioning/versioning_app.py`, `versioning_demo.py` | ready |
| [REST API Error Handling: Problem Details (RFC 9457)](errors.md) | `examples/errors/problem_app.py`, `naive_app.py` | ready |
| [HTTP Clients: requests, httpx, aiohttp](http_clients.md) | `examples/http_clients/` | ready |
| [Chrome DevTools Network Tab Explained for Web Scraping](browser_devtools.md) | `examples/browser_devtools/` | ready |
| [Python BeautifulSoup Tutorial: find_all and CSS Selectors](html_parsing.md) | `steps/01_fastapi_basics/news_hub/parser.py`, `steps/05_api_testing/tests/fixtures/` | ready |
| [Is Web Scraping Legal? robots.txt and Polite Scraping](scraping_responsibly.md) | `steps/01_fastapi_basics/news_hub/scraper.py`, `steps/06_ai_dev_tools/news_hub/rss.py` | ready |
| [What Kinds of API There Are](api_styles.md) | `examples/meteo_api/api_styles_demo.py`, `examples/realtime/realtime_app.py` | ready |
| [REST API Refactoring Example: Migrating from v1 to v2](legacy_case.md) | `meteo_api/legacy/` | ready |
| [API Architecture Example: Layers, Client, Map and Docker](meteo_architecture.md) | `examples/meteo_api` | ready |

## Code { #code }

[`examples/http_anatomy`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/http_anatomy), [`pagination`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/pagination), [`versioning`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/versioning), [`errors`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/errors): the notes API for chapters 1–7, one small file per idea.

[`examples/meteo_api`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/meteo_api): the weather station API: REST, a gRPC version for comparison, a map client (chapters 12–14).

Next: [HTTP Request Structure Explained: Headers, Body, Cookies](http_anatomy.md): what one message is made of; the whole part stands on this.

**Official documentation:** [MDN: HTTP](https://developer.mozilla.org/en-US/docs/Web/HTTP): methods, headers, codes; [Tutorial — User Guide](https://fastapi.tiangolo.com/tutorial/): the official order of topics.

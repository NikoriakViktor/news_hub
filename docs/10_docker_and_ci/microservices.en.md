---
title: "Microservices vs Monolith: When to Split a Python App"
description: "Microservices vs monolith in plain words: what changes when a function call becomes a network request, the benefits and the price, BFF, events, when to split."
---

# Microservices vs Monolith: When to Split a Python App

**In short.** Start with a monolith with clear modules: it is easier to change, test and deploy. A microservice is worth separating when the boundary is already stable and there is a reason, such as a separate team or a different release rhythm. Move heavy tasks into a separate process from the same image first.

> **What you will take away from this chapter.** You will understand what happens when a function call becomes a request over the network. First you will measure it in plain Python: the same function as an ordinary call and as a small HTTP service. You will see three things that a function call never has: the service is not running, the service hangs, availability that multiplies. Then you will work out what microservices give and what you pay for them with, how to tell them from a "distributed monolith", why a BFF is needed, and why News Hub deliberately stays a modular monolith with several processes. Code: [`examples/docker_ci/microservices/call_vs_network.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/microservices/call_vs_network.py), [`examples/docker_ci/bff/bff_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/bff/bff_demo.py); versions: Python 3.12, FastAPI 0.168.1, httpx 0.29.

## Story: "let's cut it up" { #story }

News Hub is growing. Dmytro already knows how to pack it into an image ([FastAPI Dockerfile](docker_image.md)), bring it up together with the database, Redis and nginx ([Docker Compose](compose.md)), keep it on a server ([uvicorn, nginx and HTTPS](production_server.md)) and check every change automatically ([CI/CD](ci_cd.md)). Taras comes to have a look. He reads articles about big systems, looks at `docker-compose.yml` and says:

— We have everything in one application. Let's cut it up: a "news" service, an "analysis" service, a "bot" service. Each in its own container, with its own database. Like in big companies.

On a whiteboard it looks neat: three little squares instead of one big one. Then Taras remembers his own mobile client: "Wait, so I'd have to go to three places?"

??? question "Think: right now analyzing a news item is a call of the function `analyze_news(...)` in the same process. What changes when it becomes an HTTP request to the "analysis" service?"
    The result is the same, and everything around it is different:

    - the call becomes **thousands of times slower**, even on the same machine;
    - failures appear that a function does not have: the service is **not running**, the service **hangs**, the network **breaks** the connection;
    - a wrong argument type is no longer caught by `mypy`: between services there is only JSON, and the contract has to be maintained separately;
    - the transaction "save the news item and its analysis" is no longer one: each service has its own database.

    Let's check the first and the second by running code.

## First, plain Python { #plain-python }

Take one function, "summarize a news item", and call it in two ways. The first is an ordinary call. The second is as a "microservice": an HTTP server from the standard library (`http.server`) in a neighboring thread, which we reach with `urllib`. The network here is local (`127.0.0.1`), that is, the fastest possible: the packets do not even leave the computer.

```python title="examples/docker_ci/microservices/call_vs_network.py (fragment)"
def summarize(title: str) -> dict[str, object]:
    """Business logic: the same in both variants."""
    return {"title": title, "words": len(title.split())}


class SummaryHandler(BaseHTTPRequestHandler):          # a "microservice": the same function behind HTTP
    def do_GET(self) -> None:
        time.sleep(HANG_SECONDS)
        body = json.dumps(summarize("Курс гривні стабільний")).encode()
        self.send_response(200)
        ...
        self.wfile.write(body)


def call_service(port: int, timeout: float = 2.0) -> dict[str, object]:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/summary", timeout=timeout) as response:
        return json.loads(response.read())
```

`Курс гривні стабільний` means "The hryvnia rate is stable".

```text
$ python microservices/call_vs_network.py
--- 1. той самий результат, різна ціна
виклик функції                            0.2 мкс на виклик   → {'title': 'Курс гривні стабільний', 'words': 3}
HTTP до сервісу на 127.0.0.1           1364.7 мкс на виклик   → {'title': 'Курс гривні стабільний', 'words': 3}
```

The output lines say "the same result, different price", "function call" and "HTTP to a service on 127.0.0.1", in microseconds (`мкс`) per call. The result is the same. But the price is 0.2 microseconds against 1.4 milliseconds: **about 7000 times** more. And that is without a real network, without TLS, without a database. Between two servers in a data center, hundreds more microseconds are added; between regions, tens of milliseconds.

??? question "Think: 1.4 ms is not much. When does this difference become noticeable?"
    When there are many calls. A page that called `summarize()` in a loop over 50 news items spent 10 µs. If `summarize` becomes a service, the same loop is 50 network requests: 70 ms even on a local machine, and several hundred milliseconds on a real network. Hence a rule of microservices: **network calls are not made in a loop**, they are grouped ("give me the summaries for these 50 news items") or made concurrently.

Slowness is not the worst part. A function call has no such cases:

```text
--- 2. сервіс не запущено
   URLError: [Errno 111] Connection refused
--- 3. сервіс завис (відповідає за 3 с), тайм-аут клієнта 0.5 с
   TimeoutError: timed out — через 0.50 с
```

The labels in this output say "the service is not running" and "the service hangs (answers after 3 s), client timeout 0.5 s".

??? question "Think: the function `summarize` cannot "not be running" or "hang halfway". What does the code that calls a service now have to decide?"
    For **every** call:

    - **How long to wait.** Without a `timeout` the client waits until the hung service answers: seconds, minutes. Here the timeout is 0.5 s, and the error arrived after exactly 0.5 s.
    - **What to do on an error.** Retry? Show the page without this block? Return `503`?
    - **Whether it is safe to retry.** If a "create an order" request arrived but the response got lost, a retry creates a second order.

    A function call either returns a result or raises an exception that you see in the traceback. A service call may **give no response at all**, and you do not know whether it was carried out.

The last one is availability. If a user's request passes through several services **one after another** and each is available 99.9% of the time, the request succeeds only when all of them are available:

```text
--- 4. доступність ланцюга: кожен сервіс 99.9 %
    1 сервісів поспіль: 99.90 %, простою на рік ≈ 9 год
    3 сервісів поспіль: 99.70 %, простою на рік ≈ 26 год
    5 сервісів поспіль: 99.50 %, простою на рік ≈ 44 год
   10 сервісів поспіль: 99.00 %, простою на рік ≈ 87 год
```

This output is about the availability of a chain where each service has 99.9%: it shows services in a row, availability and downtime per year in hours.

Three services at "99.9% each" already mean not 9 but 26 hours of downtime a year, if you do nothing with timeouts and fallback responses.

??? question "Think: which of this already hurts in the monolith, and which appears only after cutting it up?"
    The News Hub monolith already goes over the network: to Redis, to the database, to the LLM provider, to rbc.ua, to Telegram. These calls already have timeouts, retries and a circuit breaker ([step 7](../tutorials/07_llm_api/index.md)). But these are **external** systems: you cannot do without them. By cutting up the monolith you add such calls **inside your own code**, where now there is an ordinary function checked by `mypy` and tests.

## Idea: one office or branches { #idea }

Imagine a small company in one office. The accountant wants to ask the lawyer something, so they stand up and ask across the desk. The answer comes in a minute, and if the lawyer has stepped out, you see it at once.

Now the company opens branches in different cities: accounting in Kyiv, lawyers in Lviv, the warehouse in Odesa. A question now goes by letter. The letter can take a day, get lost, or arrive while the lawyer is on vacation. Each branch has its own rules, its own schedule and its own document archive. On the other hand, the branches can hire people and change processes **without asking each other**.

Branches are opened not because "it is neater", but when a company has grown so much that one office gets in the way: people do not fit, departments block each other. It is the same with services.

- A **monolith** is one application, one image, one deployment. The parts call each other as functions.
- A **modular monolith** is a monolith with clear boundaries inside: a module does not reach into other modules' tables and does not import their details.
- A **microservice** is a part of a system that **is deployed separately**, has **its own data** and is changed by one team without coordinating releases with others.
- A **distributed monolith** is several services that still share a database and are deployed together. The complexity of microservices without their benefits.

## Problem { #problem }

When Docker and Compose appear, you want to "cut up" services: users separately, news separately, analysis separately, each in its own container with its own database. On a diagram it looks neat. In practice a function call becomes a network request that can take 5 seconds or not arrive at all. A transaction in one database becomes coordination between three. One deployment becomes five, which have to be released in the right order.

Microservices solve problems of **organization and scale**, and you pay for that with the complexity of a **distributed system**. This page is about how to recognize when the price is justified. It is also about BFF, a pattern that saves a client from making several requests to different services, and about why News Hub stays a monolith with several processes.

## Mental model { #mental-model }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph M["modular monolith"]
        direction TB
        M1["one image, one deploy"]
        M2["modules with boundaries:<br>function calls"]
        M3[("one database")]
        M1 --- M2 --- M3
    end
    subgraph D["distributed monolith"]
        direction TB
        D1["several services"]
        D2["synchronous chains,<br>deployed together"]
        D3[("shared database")]
        D1 --- D2 --- D3
    end
    subgraph S["microservices"]
        direction TB
        S1["service = team,<br>own deploy"]
        S2["API contract,<br>events"]
        S3[("database per service")]
        S1 --- S2 --- S3
    end
    M -->|"boundaries became<br>organizational"| S
    M -.->|"split by code,<br>not by boundaries"| D

    class M1,M2,M3 success
    class D1,D2,D3 error
    class S1,S2,S3 step
```

A microservice is not "a small application in a container". It is a part of a system that **is deployed separately**, has **its own data** and is changed by one team without coordinating a release with others. If services share a database or are always deployed together, you have got a **distributed monolith**: the complexity of microservices without their benefits.

??? question "Think: Taras cut News Hub into three containers, but all three go to one PostgreSQL database and read the `news` table. What happens when the "news" service renames a column?"
    The two other services break, and they find out only after the deployment, because their tests work with their own code, not with somebody else's migration. To avoid this you would have to release all three services together, in one order. That is the **distributed monolith**: three deployments instead of one, network calls instead of functions, and none of the independence that it was all done for. In real microservices only the "news" service sees the `news` table, and the others ask it through an API.

## What you get and what you pay { #tradeoffs }

Every benefit of microservices has its price, and the price is always technical, while the benefits are mostly organizational:

| You get | You pay |
|---|---|
| independent deployment: a team releases its service when it is ready | API contracts between services, their versions and backward compatibility |
| independent scaling: 10 copies of search, 1 copy of the admin panel | the network: latency, timeouts, retries, partial failures |
| failure isolation: analysis is down, the feed works | distributed data: no `JOIN` and no transactions across services |
| different technologies where it is really needed | observability: a request goes through 5 logs, tracing is needed |
| boundaries of team responsibility | infrastructure: N images, N pipelines, N monitorings, an orchestrator |

Availability multiplies too, as you saw [in the output above](#plain-python): 0.999³ ≈ 99.7%, that is, 26 hours of downtime a year instead of 9.

??? question "Think: "failure isolation: analysis is down, the feed works". Isn't it like that in a monolith?"
    A monolith can do it too: News Hub already works without an LLM key: analysis answers `503`, and the news feed lives on ([step 11: external services](../tutorials/11_compose_deploy/external_services.md)). Failure isolation is a property of the **code** (timeouts, fallback responses, `None` instead of a client), not of the number of containers. Microservices add isolation only from things that kill the whole process: a memory leak, an endless loop, a crash because of one dependency.

## When a monolith, when services { #when }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"do several teams block<br>each other's releases?"}
    Q2{"does a part have very different<br>load or requirements?"}
    Q3{"are module boundaries stable<br>and already clean in code?"}
    MM["modular monolith:<br>boundaries in code, one deploy"]
    P["a separate process from the<br>same image: worker, bot"]
    FIX["first draw the boundaries<br>in the monolith"]
    MS["extract a service:<br>own data, contract"]
    Q1 -- "no" --> Q2
    Q2 -- "no" --> MM
    Q2 -- "yes" --> P
    Q1 -- "yes" --> Q3
    Q3 -- "no" --> FIX --> Q3
    Q3 -- "yes" --> MS

    class Q1,Q2,Q3 decision
    class MM,P success
    class FIX warning
    class MS step
```

- **Start with a monolith** with clear modules: `parser`, `repository`, `llm`, `bot` do not reach into each other's tables and do not import each other's details. Boundaries that turn out to be wrong are fixed in a monolith by a day of refactoring. Between services it is a data migration and API versions.
- **A different load does not mean a different service.** Heavy computing, background tasks and the bot are moved into a **separate process from the same image** with a different start command. It scales separately, but the code, tests and deployment are shared.
- **A service is extracted when the boundary is already stable** and there is a reason outside the code: a separate team, a separate release cycle, separate security or availability requirements (payments, personal data).

??? question "Think: the News Hub team is Dmytro and Taras. What answer does the diagram give to the first question?"
    "No": two people in a shared repository do not block each other so much that separate deployments would solve anything. Then the second question: is there a part with a different load? Yes: the bot with long polling and the background news collection. The diagram's answer is a **separate process from the same image**. That is exactly how News Hub is built ([below](#news-hub)).

## A network call is not a function call { #network }

Plain Python showed the price of one call. But a page usually needs data from **several** services. The example [`examples/docker_ci/bff/bff_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/bff/bff_demo.py): three "services" (`users`, `orders`, `recs`) are separate FastAPI applications with delays of 0.30, 0.40 and 0.25 s. They work in one process through `httpx.ASGITransport` (the request is passed to the application directly, without a network), so the figures show only the delays of the services themselves.

??? question "Think: the page needs all three responses. How long does the request take if you ask the services one after another? And if at the same time?"
    One after another it is the sum: 0.30 + 0.40 + 0.25 = 0.95 s. At the same time it is the slowest one: 0.40 s. Let's check:

```text
$ python bff/bff_demo.py
затримки сервісів: {'users': 0.3, 'orders': 0.4, 'recs': 0.25}
1. послідовно (сума затримок)                0.97 с
2. asyncio.gather (найповільніший)           0.40 с

сервіс recs «завис»: відповідає за 5 с
3. gather + тайм-аут 0.5 с для recs          0.50 с
   recs: {'recommended': [], 'degraded': True}
4. gather без тайм-ауту                      5.00 с
```

The output lines say: "service delays"; "1. sequentially (sum of delays)"; "2. asyncio.gather (the slowest)"; "the recs service is hung: answers after 5 s"; "3. gather + a 0.5 s timeout for recs"; "4. gather without a timeout".

- **Sequential calls add up**: 0.30 + 0.40 + 0.25 ≈ 0.97 s. Independent requests go concurrently (`asyncio.gather`), and then the slowest one decides: 0.40 s.
- **Without a timeout the slowest service sets the response time for everyone.** One hung `recs` turned 0.4 s into 5 s. And if it had not answered at all, the request would hang until the nginx timeout fired.
- **Required and optional.** Without the user there is no page, and an error of `users` is an error of the request. Recommendations are decoration: after 0.5 s they are replaced with an empty list marked `degraded`.
- Retries, a circuit breaker and concurrency limits for external calls: [reliable LLM calls](../09_integrations/llm_reliability.md#circuit-breaker). Every call between services needs the same techniques.

??? question "Think: why does `recs` get a timeout with a fallback response, while `users` does not?"
    Because the question "what to show if a service is silent" is decided by the **product**, not the code. A page without recommendations is a normal page. A "My account" page without the user's name and profile is an error, and it is more honest to return `503` than an empty profile. So for every call between services you have to know whether it is required or decoration.

## BFF: Backend for Frontend { #bff }

Back to Taras's question: "So I'd have to go to three places?"

**The task.** The "My account" page in the mobile app shows the profile, the orders and the recommendations. Without a BFF the phone makes three requests to three services, over a mobile network, and assembles the response itself. And a web page needs different fields in a different shape.

??? question "Think: what is bad about the phone going to three services itself?"
    - **A mobile network is slow and unstable.** Three requests from a phone are three chances of a break and three delays of 100–300 ms, even in parallel.
    - **The logic of assembling the page is in the client.** If where the recommendations come from changes, you have to release a new version of the app and wait until users update.
    - **The services are open to the outside.** Each has to be protected from the internet separately.

A **BFF** is a separate backend for a **particular client**: one request from the client, concurrent requests to services that are close to it, a response in exactly the shape the screen needs. Essentially it is a "waiter": you make one order, and they go to the kitchen, the bar and the pastry chef.

```python title="examples/docker_ci/bff/bff_demo.py (fragment)"
async def resilient(user_id: int) -> dict[str, Any]:
    users, orders, recs = await asyncio.gather(
        fetch("users", user_id),                                    # without the user there is no page
        fetch("orders", user_id),
        with_fallback("recs", user_id, timeout=0.5, fallback={"recommended": []}),   # optional
    )
    return {"users": users, "orders": orders, "recs": recs}


bff = FastAPI(title="bff")


@bff.get("/dashboard/{user_id}")
async def dashboard(user_id: int) -> dict[str, Any]:
    return await resilient(user_id)
```

```text
BFF: GET /dashboard/7 (один запит клієнта)  0.41 с
   200 {'users': {'user_id': 7, 'name': 'Олена'}, 'orders': {'user_id': 7, 'orders': [101, 102]}, 'recs': {'user_id': 7, 'recommended': ['новини дня']}}
```

The first line of this output says "one client request"; `Олена` is Olena, and `новини дня` means "news of the day".

```mermaid
sequenceDiagram
    participant C as Mobile client
    participant B as BFF (FastAPI)
    participant U as users
    participant O as orders
    participant R as recs
    C->>B: GET /dashboard/7
    par in parallel
        B->>U: GET /7
        B->>O: GET /7
        B->>R: GET /7 (timeout 0.5 s)
    end
    U-->>B: profile
    O-->>B: orders
    R-->>B: recommendations or nothing
    B-->>C: one response shaped for the screen
```

BFF is often confused with an API Gateway. The difference is in what each knows about the domain:

| | API Gateway | BFF |
|---|---|---|
| what it does | routes requests to services, TLS, limits, authentication | collects and transforms data for one client |
| logic | infrastructure, without knowledge of the domain | knows what the screen needs |
| how many | usually one | one per client type: web, mobile, partner API |
| examples | nginx, Traefik, a cloud gateway | a FastAPI application with `httpx` and `asyncio.gather` |

??? question "Think: does News Hub, with its one service, need a BFF?"
    No. **A BFF makes sense when there are already several services.** It is not needed on top of a monolith: the monolith can serve a `/dashboard` endpoint itself, with one SQL query instead of three network calls. One request is already enough for Taras in News Hub.

## Synchronously or with events { #communication }

There are two ways services "talk". The first is a **synchronous request**, like a phone call: you wait on the line until you get an answer. The second is an **event**, like a letter in a mailbox: you drop "a news item was saved" and go on, and who reads it and when is not your business.

| | Synchronous request (HTTP) | Event (queue, broker) |
|---|---|---|
| when | you need the answer now: "show the profile" | "something happened", no answer needed: "a news item was saved" |
| coupling | the caller depends on the service being available | the sender does not know who is listening |
| the receiver fails | an error in the request | the event waits in the queue |
| price | timeouts, retries, chains of latency | a broker (RabbitMQ, Kafka, Redis Streams), retries, idempotency, ordering |

??? question "Think: the "news" service saved a news item to the database and wants to send a "new news item" event to a broker so that the bot notifies subscribers. The process crashed exactly between the two lines. What does the system see?"
    The news item is in the database, but there is no event: the bot will never learn about it. Swapping the lines does not help: then the event goes out, the news item is not saved, and the bot sends a link to nowhere. "Save to the database" and "send an event" are **two** operations in **two** systems, and they have no shared transaction.

This trap is solved by the **outbox** pattern: the event is written into an `outbox` table in **the same transaction** as the news item. Either both the news item and the event are saved, or neither. A separate process reads `outbox`, sends the event to the broker and marks it as sent. If it crashes after sending but before marking, the event goes out a second time. So event handlers must be **idempotent**: a repeat of the same event breaks nothing. Retries and idempotent handlers: [background tasks](../06_middleware_cache_jobs/background_jobs.md#idempotency).

## In News Hub { #news-hub }

News Hub is a **modular monolith with several processes**. One image, one `requirements.txt`, one CI and different start commands in [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/docker-compose.yml):

| Process | Command | Why separate |
|---|---|---|
| `api` | `uvicorn news_hub.api:app` (the image's CMD) | HTTP; scaled with `--scale api=N` |
| `migrate` | `alembic upgrade head` | once before the API, not in every copy |
| `bot` (profile `polling`) | `python -m news_hub.bot` | Telegram long polling is a separate loop; with a webhook the bot works inside `api` |
| `twin` (profile `twin`) | `python -m tests.telegram_twin` | a Telegram twin for development |

Alongside are `postgres`, `redis` and `nginx`. The boundaries between the parts run **in the code**: `parser.py` returns `RawNews` and knows nothing about the database, `repository.py` holds all the SQL, `llm.py` hides the providers behind `LLMClient`, the bot is in the `bot/` package. External systems that really live separately (Gemini/Claude, Telegram, rbc.ua) are called with timeouts and a circuit breaker ([step 7](../tutorials/07_llm_api/index.md)), and in such a way that their failure does not stop the API from starting ([step 11](../tutorials/11_compose_deploy/external_services.md)). These are the same techniques as for a call between microservices.

Cutting News Hub into "news", "analysis" and "bot" services makes no sense now. There is one team, the load is small, and analysis and the bot are already moved to where they do not get in the way: into background tasks and a separate process. The first candidate for a separate **process** (not a service) would be news collection and analysis, if there gets to be a lot of it. Then a queue with separate workers from the same image replaces `BackgroundTasks` ([background tasks: a queue](../06_middleware_cache_jobs/background_jobs.md#queue)).

??? question "Think: what do you answer Taras?"
    "We already have boundaries, in the code: `parser`, `repository`, `llm`, `bot`. The bot is a separate process anyway, and collection and analysis are background tasks. It is worth cutting into services when a separate team or separate requirements appear, payments for example. Then the boundary will already be there, and we will take the module out together with its tables instead of starting from scratch." This is not "no forever" but "not now and not like that".

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| microservices from day one | the boundaries are wrong, and fixing them means migrations between services | a modular monolith; extract when a boundary is stable |
| a shared database for "different" services | a distributed monolith: a schema change breaks everyone | a database (or schema) per service, access only through an API |
| a chain of synchronous calls A → B → C → D | latencies add up, availability multiplies | concurrent calls, events, a cache, shorter chains |
| a network call in a loop | N requests of a millisecond instead of one | a batch endpoint ("give me these 50") or `gather` |
| a call without a timeout | one hung service hangs all requests | a timeout on every call, a fallback response for optional ones |
| retries without idempotency | double orders, double emails | an idempotency key, a handler that is safe to repeat |
| "save + send an event" without an outbox | the event is lost on a crash between the steps | an outbox in the same transaction |
| a BFF with business logic | two copies of the rules in two BFFs | the rules live in services; a BFF only collects and transforms |

## Debugging { #debugging }

- **One request identifier across all services.** The BFF accepts or creates an `X-Request-ID` and passes it in every call, and every service writes it into its log. News Hub already does this at the entrance ([middleware](../06_middleware_cache_jobs/middleware.md#news-hub)).
- **Distributed tracing** (OpenTelemetry) shows how much time a request spent in each service. Without it, "slow" in a system of five services is searched for at random.
- **For every call between services, the log has the time and the result**: a timeout, an error, a fallback response (`degraded`).
- **`/health/ready` does not check other services.** If A's readiness depends on B, then B going down makes everyone "not ready", and the orchestrator restarts healthy containers.

## Security { #security }

- **The network is not a boundary of trust.** Services authenticate each other: a service token, signed requests (like HMAC in the News Hub webhook, [step 8](../tutorials/08_security/index.md)), mTLS in large systems.
- **Network segmentation**: the external gateway sees only the BFF and public services; databases are reachable only by their own service ([Compose networks](compose.md#networks)).
- **A BFF does not trust the client**: it checks authentication itself and passes on the user's identity, not "I am an admin" from a client header.
- **Every service is a separate attack surface**: its own dependencies, image, CVEs, secrets. The more services, the more there is to update.

## Questions { #questions }

1. How many times slower is a service call on `127.0.0.1` than a function call in the example? Why will it be even worse on a real network?
2. Which two kinds of failure did plain Python show that a function call does not have?
3. How does a microservice differ from "an application in a separate container"?
4. What is a distributed monolith, and by which signs do you recognize it?
5. Why do three services with 99.9% availability give less than 99.9% for a request that passes through all three?
6. Why did `gather` in the demo take 5 s without a timeout and 0.5 s with one?
7. How does a BFF differ from an API Gateway?
8. Is a BFF needed on top of a monolith?
9. What problem does an outbox solve, and why must event handlers still be idempotent?
10. Why is the `bot` in News Hub a separate process and not a separate service?

??? success "Answers"

    1. About 7000 times (0.2 µs against 1.4 ms). Between machines, network latency, TLS and load balancers are added.
    2. The service is not running (`Connection refused`) and the service hangs (no response; only the client's timeout saves you).
    3. A microservice is deployed independently, has its own data and is changed by one team without coordinating releases; a container is only a way of running.
    4. Several services that share a database, call each other in synchronous chains and are deployed together.
    5. The request succeeds only if all three succeed: 0.999 × 0.999 × 0.999 ≈ 0.997.
    6. `gather` waits for the slowest; without a timeout that is the hung `recs` (5 s), with a timeout its response is replaced with the fallback after 0.5 s.
    7. A gateway routes and protects (TLS, limits) without knowledge of the domain; a BFF collects and transforms data for a particular client.
    8. Usually not: the monolith can serve the needed endpoint itself with one database query.
    9. Losing an event when a process crashes between writing to the database and sending to the broker: the event is written in the same transaction. But the process that forwards `outbox` can send an event twice (if it crashed between sending and marking), so a repeat must be safe.
    10. It needs a separate long polling loop, but the code, image, tests, database and deployment are shared with the API; a separate service would add contracts and deployments without any gain.

## What's next { #next }

This is the last page of Part X. A short summary of the architecture and a checklist before deployment: [reference: architecture and production](../reference/architecture.md#checklist). The full path of News Hub from an image to CI/CD: [step 10](../tutorials/10_docker/index.md), [step 11](../tutorials/11_compose_deploy/index.md), [step 12](../tutorials/12_ci_cd/index.md). Next in the menu is [News Hub Deep Dive](../deep_dive/README.md): the final version of the application, taken apart into modules, with the theory of all ten parts behind you.

## Reference { #reference }

- **Microservice** = a separate deployment + its own data + one team. A shared database or a shared deployment means a distributed monolith.
- **A call over the network**: on `127.0.0.1` ≈ 1.4 ms against 0.2 µs in a function; the failures "not running" and "hung"; a timeout on every call.
- **Availability of a chain** = the product: 0.999ⁿ.
- **Concurrently**: `asyncio.gather` takes the time of the slowest; for optional parts, `asyncio.timeout` + a fallback response.
- **BFF** is a backend for one type of client; a **Gateway** is routing and protection without a domain.
- **Events**: an outbox in the same transaction + idempotent handlers.
- **News Hub**: a modular monolith; `api`, `migrate`, `bot`, `twin` are processes from one image.

**Sources:** Martin Fowler — [Microservices](https://martinfowler.com/articles/microservices.html), [MonolithFirst](https://martinfowler.com/bliki/MonolithFirst.html), [Microservice Prerequisites](https://martinfowler.com/bliki/MicroservicePrerequisites.html); Sam Newman — [Backends For Frontends](https://samnewman.io/patterns/architectural/bff/); Chris Richardson — [microservices.io](https://microservices.io/patterns/) (the patterns "API Gateway / Backends for Frontends", "Database per service", "Transactional outbox"); HTTPX — [Transports: ASGI](https://www.python-httpx.org/advanced/transports/); [OpenTelemetry Python](https://opentelemetry.io/docs/languages/python/).

**Official documentation:** [Deployment Concepts](https://fastapi.tiangolo.com/deployment/concepts/) — HTTPS, restarts, several processes; [Bigger Applications](https://fastapi.tiangolo.com/tutorial/bigger-applications/) — `APIRouter` and several files; [Docker Compose](https://docs.docker.com/compose/) — several services together.

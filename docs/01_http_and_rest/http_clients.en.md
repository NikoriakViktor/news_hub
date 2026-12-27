---
title: "HTTPX vs Requests vs AIOHTTP: Python HTTP Clients"
description: "HTTPX vs requests vs aiohttp with examples: a GET request, timeouts, retries, connection pools, many requests at once and how to test an HTTP client in Python."
---

# HTTPX vs Requests vs AIOHTTP: Python HTTP Clients

**In short.** Take `requests` for a simple script, `httpx` for an async FastAPI application, and `aiohttp` also fits a large number of simultaneous requests. Always set a timeout with any client: `requests` has none by default, and the program can wait for an answer forever.

> **What you will take away from this page.** So far our server has only answered. Now it will go to other people's servers itself. You will see what hides behind the single line `requests.get(url)`, where exactly a request can hang or fail, and how to prevent it. You will be able to choose between `requests`, `httpx` and `aiohttp` and write a client that will not let News Hub down at night.

## Story: a collector that is sometimes slow and sometimes endless { #problem }

Dmytro is writing a news collector for News Hub. It has to fetch pages from someone else's news site. For now there are seven pages, but Dmytro wants twenty, and later hundreds.

Dmytro's first version is an ordinary loop:

```python
pages = []
for url in urls:
    pages.append(requests.get(url).json())
```

On the laptop everything works. And then strange things begin:

1. **Slow.** Twenty pages, each answers in half a second, and the collection takes ten seconds.
2. **Endless.** One day the site "got lost in thought", and the collection never finished at all. It did not fail with an error, it just stood there until Dmytro restarted the server.
3. **Silently wrong.** One page disappeared from the site, and the program crashed with `KeyError: 'title'` somewhere far from the request.

Dmytro asks programmers he knows. One advises: "Take `asyncio.gather`, send all the requests at the same time." Another says: "Just add retries." A third: "`requests` is outdated, take `httpx`. Or `aiohttp`?"

Which of them is right, and what exactly has to change? Someone else's server promises nothing: it may not answer at all, answer one byte at a time, return `503`, redirect, send text in Windows-1251 or a 200 MB file. We will reproduce all these cases on a local server, without the internet. And [at the end](#solution) you will build a collector yourself that survives all of them.

## The idea at a high level: a courier with a letter { #mental-model }

In [An HTTP Request and Response from the Inside](http_anatomy.md) we agreed: an HTTP request is a letter. An HTTP client is a **courier service** that delivers this letter and brings back the answer.

??? question "Think: what does a courier have to do to deliver a letter and come back with the answer? Where can they get stuck?"
    Roughly these steps:

    1. **Take a car from the garage.** If all the cars are busy, wait until one comes back.
    2. **Drive to the addressee.** Find the address on the map, drive along the road, show an ID at the entrance. The addressee may not be at home, and the road may be closed.
    3. **Hand over the letter.**
    4. **Wait for the answer.** The addressee may take an hour to write it. Or dictate it one word a minute.
    5. **Bring the answer back and read it.** It may be a refusal ("there is no such thing here") or written in an unfamiliar language.

    Each step needs its own rule for "how long to wait". And each has its own kind of failure.

A real HTTP client does the same five steps. Each has its own timeout and its own exception:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph K1["1. take a connection from the pool"]
        direction LR
        P1["client.get('/news')"] --> P2{"a free<br>connection?"}
        P2 -- no --> P3["wait for the pool<br>PoolTimeout"]
    end
    subgraph K2["2. connect: DNS → TCP → TLS"]
        direction LR
        C1["127.0.0.1:8741"] --> C2["ConnectError<br>ConnectTimeout, SSLError"]
    end
    subgraph K3["3. send the request"]
        direction LR
        W1["GET /news HTTP/1.1<br>headers, body"] --> W2["WriteTimeout"]
    end
    subgraph K4["4. wait for and read the response"]
        direction LR
        R1["status + headers<br>body in chunks"] --> R2["ReadTimeout<br>between bytes"]
    end
    subgraph K5["5. parse"]
        direction LR
        D1{"raise_for_status():<br>2xx?"} -- yes --> D2["bytes → str → json()"]
        D1 -- no --> D3["HTTPStatusError"]
    end
    K1 --> K2 --> K3 --> K4 --> K5

    class P1,C1,W1,R1 step
    class P2,D1 decision
    class P3,W2,R2 warning
    class C2,D3 error
    class D2 success
```

A few new words:

- **DNS** turns a site name into an IP address. Like finding the address on a map.
- **TCP** is a reliable channel between two programs. It is set up with a "handshake": three messages back and forth.
- **TLS** is the encryption for `https`. One more handshake, during which the client checks the server's certificate. Like the ID at the entrance.
- **Connection pool** is the client's "garage": already open connections that the client keeps and gives to the next requests.

What to remember from this diagram:

- **Only a client with a pool has step 1.** `requests.Session`, `httpx.Client`, `aiohttp.ClientSession` keep connections open. If there already is a connection, step 2 does not happen at all.
- **Step 2 is the most expensive.** A new connection means DNS, a TCP handshake and, for `https`, a TLS handshake too: several round trips before the first byte of the request.
- **Steps 4 and 5 are separate.** The status arrives before the body. A library can return the response while the body is still travelling over the network.
- **`404` or `503` is not an exception.** The request happened, the answer arrived. There will be an exception only after `raise_for_status()` (step 5 of the diagram).

Now you can see why `requests.get(url)` only **looks** like a function call. In fact it is DNS, TCP, TLS, waiting, reading the body and decoding. Something can go wrong at every step. And then either the program hangs forever, or one failure brings down the whole collection, or a retry creates a duplicate order. We will see all three scenarios live.

The three libraries Dmytro is choosing between are three courier services with different characters. The main difference between them is the **working model**. While a synchronous client waits for the answer, it holds the whole thread: that thread does nothing else. An asynchronous client hands control to the event loop while it waits, and the loop has time to serve other tasks.

| | `requests` | `httpx` | `aiohttp` |
|---|---|---|---|
| model | synchronous: the thread waits for the answer | synchronous (`Client`) and asynchronous (`AsyncClient`), the same interface | asynchronous only (`ClientSession`) |
| client with a pool | `requests.Session` | `httpx.Client` / `httpx.AsyncClient` | `aiohttp.ClientSession` |
| in FastAPI `async def` | blocks the event loop ([measurements](../tutorials/01_fastapi_basics/async_measurements.md)) | `AsyncClient` — yes | yes |

The other differences (timeouts, redirects, encodings, exceptions) are smaller, but they are the ones that bite. You will see them at every step.

## Step 1. The first request with three libraries { #basics }

The code is in [`examples/http_clients`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/http_clients). Each script starts "someone else's site", [`server.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/server.py), in a background thread by itself. It is FastAPI + uvicorn on `127.0.0.1:8741` with addresses for every occasion: `/news`, `/slow`, `/flaky`, `/old-news`, `/cp1251`, `/big` and so on.

Let's start with the simplest thing: ask for the list of news and for one news item that does not exist.

```python title="basics.py (fragment)"
response = requests.get(f"{BASE}/news", timeout=5)
print(response.status_code, response.headers["content-type"], response.json())
missing = requests.get(f"{BASE}/news/42", timeout=5)
print("404 без винятку:", missing.status_code, missing.ok, missing.json())
missing.raise_for_status()                                   # → requests.HTTPError

with httpx.Client(base_url=BASE) as client:                  # base_url: from here on, only paths
    client.get("/news/42").raise_for_status()                # → httpx.HTTPStatusError

async with aiohttp.ClientSession(base_url=BASE) as session:
    async with session.get("/news") as resp:                 # the response is a context manager
        print(resp.status, resp.content_type, await resp.json())   # the body is read with await
```

Line by line:

- `requests.get(...)` is a synchronous call: the program stands still until the answer arrives.
- `httpx.Client(base_url=BASE)` is a client that remembers the beginning of the address. From then on we write only paths.
- `aiohttp.ClientSession` is an asynchronous client. Here both the response itself and reading the body go through `async with` and `await`.
- `raise_for_status()` means "if the status is not 2xx, raise an exception".

??? question "Think: the server answered `404`. Will `requests.get` raise an exception or return a response?"
    It will return a response. Here is the output:

    ```text
    --- requests (синхронний)
    200 application/json [{'id': 1, 'title': 'Ціни на пальне'}, {'id': 2, 'title': 'Погода в Києві'}]
    404 без винятку: 404 False {'detail': 'новину 42 не знайдено'}
    raise_for_status → HTTPError — 404 Client Error: Not Found for url: http://127.0.0.1:8741/news/42
    User-Agent: python-requests/2.34.2
    params= → http://127.0.0.1:8741/echo?district=%D0%9F%D0%BE%D0%B4%D1%96%D0%BB&limit=5
    json= → application/json 49 b'{"title": "\\u041f\\u0440\\u0438\\u0432\\u0456\\u0442"}'
    --- httpx.Client (синхронний)
    200 HTTP/1.1 [{'id': 1, 'title': 'Ціни на пальне'}, {'id': 2, 'title': 'Погода в Києві'}]
    raise_for_status → HTTPStatusError 404 {'detail': 'новину 42 не знайдено'}
    User-Agent: python-httpx/0.29.0
    json= → application/json 24 b'{"title":"\xd0\x9f\xd1\x80\xd0\xb8\xd0\xb2\xd1\x96\xd1\x82"}'
    --- httpx.AsyncClient
    200 [{'id': 1, 'title': 'Ціни на пальне'}, {'id': 2, 'title': 'Погода в Києві'}]
    --- aiohttp.ClientSession
    200 application/json [{'id': 1, 'title': 'Ціни на пальне'}, {'id': 2, 'title': 'Погода в Києві'}]
    raise_for_status → ClientResponseError 404 Not Found
    User-Agent: Python/3.12 aiohttp/3.14.5
    ```

    **No library raises an exception on `404`.** From the courier's point of view all is well: the letter was delivered, the answer was brought back. That the answer says "there is no such thing" is your business. `missing.ok` is `False`, and the body holds `{'detail': ...}`, not a news item (in the output, `без винятку` means "without an exception" and `новину 42 не знайдено` means "news item 42 not found"). The exception appears only after `raise_for_status()`.

This already explains Dmytro's third trouble. The program did not check the status, took `{'detail': ...}` for a news item and crashed with a `KeyError` somewhere else. We will [get to the bottom](#practice) of this case later.

There are a few more useful details in the output:

- **`params=`** encodes the query string by itself. The Cyrillic text became UTF-8 bytes written with `%`. No need to glue `?district=` together by hand.
- **The default `User-Agent`** names the library and its version. Some sites turn such clients away, so your own client should introduce itself (see [In News Hub](#news-hub)).
- **`response.headers`** is case-insensitive: `headers["Content-Type"]` and `headers["content-type"]` give the same thing.

??? question "Think: `requests` and `httpx` sent the same dictionary with the title `Привіт` (Hello) through `json=`. Why is one body 49 bytes and the other 24?"
    Look at the bytes themselves in the output above. `requests` escapes Cyrillic: every letter becomes a sequence like `\u041f` (6 characters). `httpx` writes UTF-8 as it is: every Cyrillic letter is 2 bytes.

    Both variants are correct JSON. The server will read them the same way. And both libraries set the `Content-Type: application/json` header by themselves.

Every library has its own exception names. But the logic is the same: the exception names the **step of the diagram** where the courier got stuck. Nobody at the address: step 2. No answer in time: step 4. The answer arrived but it is `4xx`/`5xx`: step 5, and only after `raise_for_status()`. Every library has a **common ancestor** of all its exceptions. That is the one you catch when you want "any network problem".

| What happened | `requests` | `httpx` | `aiohttp` |
|---|---|---|---|
| common ancestor | `RequestException` | `HTTPError` (network: `TransportError`) | `ClientError` |
| nobody at the address | `ConnectionError` | `ConnectError` | `ClientConnectorError` |
| could not connect in time | `ConnectTimeout` | `ConnectTimeout` | `ConnectionTimeoutError` |
| could not read in time | `ReadTimeout` | `ReadTimeout` | `SocketTimeoutError`; `total` — `TimeoutError` |
| TLS failure: certificate, protocol | `SSLError` | `ConnectError` | `ClientConnectorCertificateError`, `ClientConnectorSSLError` |
| 4xx/5xx after `raise_for_status()` | `HTTPError` | `HTTPStatusError` | `ClientResponseError` |
| body is not JSON | `JSONDecodeError` | `json.JSONDecodeError` | `ContentTypeError` (wrong `Content-Type`) |

On a `total` timeout `aiohttp` raises `asyncio.TimeoutError`. Since Python 3.11 it is the same class as `TimeoutError`; in 3.10 it is a separate one, so News Hub catches both (`except (aiohttp.ClientError, asyncio.TimeoutError)`).

## Step 2. How long to wait: timeouts { #timeouts }

Now Dmytro's second trouble: the collection that stood forever.

### Without a timeout: forever { #no-timeout }

[`timeouts.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/timeouts.py) runs `requests.get` without `timeout` against a page that answers in 30 s, and checks after 3 s whether the request is still waiting.

??? question "Think: how long does `requests` wait if you did not give a `timeout`? And `httpx` and `aiohttp`?"
    ```text
    --- без тайм-ауту
    requests.get(url) без timeout: через 3 с ще чекає? True
    тайм-аути за замовчуванням: httpx Timeout(timeout=5.0) | aiohttp ClientTimeout(total=300, connect=None, sock_read=None, sock_connect=30, ceil_threshold=5)
    ```

    The output says: without a timeout the request was still waiting after 3 s (`ще чекає? True`), and then come the default timeouts of the other two libraries.

    - **`requests` has no timeout at all.** It waits until the operating system closes the connection, and that can take hours.
    - **`httpx`** gives 5 s for each phase: connect, read, write, pool.
    - **`aiohttp`** gives `total=300` (5 minutes for the whole request) and `sock_connect=30`.

    And here is the reason for Dmytro's "endless" collection: `requests.get(url)` without `timeout`.

| Library | Default timeout |
|---|---|
| `requests` | **none**: waits until the OS closes the connection, and that can take hours |
| `httpx` | 5 s for each phase: connect, read, write, pool |
| `aiohttp` | `total=300` (5 minutes for the whole request), `sock_connect=30` |

And it is not only this request that hangs. The synchronous worker, the thread or the Celery task stands still along with it. A few such "endless" requests, and all the workers are busy although the server is doing nothing.

### Connect, read, total { #timeout-kinds }

Back to the courier. "I cannot get there" and "I got there, and the addressee is taking a long time to write the answer" are two different problems. So the timeouts are different too:

- **connect**: how long to wait for the connection to be set up (step 2 of the diagram);
- **read**: how long to wait for the answer (step 4);
- **total**: the ceiling for the whole request from start to end.

??? question "Think: there is no server on the port at all. Will it be a connect timeout or something else? How long will it take?"
    ```text
    --- сервер не відповідає (read)
    requests timeout=1, /slow?delay=3            ReadTimeout                  за 1.0 с
    httpx за замовчуванням (5 с), /slow?delay=3  відповідь 200                за 3.0 с
    httpx за замовчуванням (5 с), /slow?delay=8  ReadTimeout                  за 5.0 с
    --- немає кому відповісти (connect)
    requests, закритий порт 8799                 ConnectionError              за 0.0 с
    httpx, закритий порт 8799                    ConnectError                 за 0.0 с
    httpx connect=1, переповнена черга з'єднань  ConnectTimeout               за 1.0 с
    ```

    (The times are from one run, yours may differ a little. In the output, `за 1.0 с` means "in 1.0 s", and the last connect line is a server whose connection queue is full.)

    **A closed port is an instant refusal, not a timeout.** The operating system answers at once: "nobody is listening here". Like a door with a "Closed" sign: there is nothing to wait for.

    **`ConnectTimeout`** happens when the connection packets go into the void: the server is overloaded, a firewall silently drops them, the address is unreachable. Like a road from which nobody comes back. The script reproduces this with a socket that listens on a port but never accepts connections.

Timeouts are set separately because connecting has to be fast, while an answer can take long:

- `requests.get(url, timeout=(3, 10))`: 3 s to connect and 10 to read;
- `httpx.Timeout(10, connect=3)`;
- `aiohttp.ClientTimeout(total=15, sock_connect=3)`.

### The read timeout is between bytes, not for the whole answer { #read-timeout }

This is the least obvious trap on this page. The address `/drip` starts answering at once, but sends the body one byte every 0.5 s: 6 bytes in 3 s.

??? question "Think: `requests.get(url, timeout=1)`. The answer takes 3 seconds. Will there be a `ReadTimeout` after 1 s or not?"
    ```text
    --- тіло капає по байту раз на 0.5 с, 6 байтів (≈ 3 с)
    requests timeout=1                           відповідь 6                  за 3.0 с
    httpx timeout=1                              відповідь 6                  за 3.0 с
    aiohttp sock_read=1                          відповідь 6                  за 3.0 с
    aiohttp total=1                              TimeoutError                 за 1.0 с
    httpx timeout=1 + asyncio.timeout(1)         TimeoutError                 за 1.0 с
    ```

    There will not. The request took 3 s, and there is no exception (in the output, `відповідь 6` means "answer of 6 bytes"). `timeout=1` in `requests` and `httpx` means "no more than 1 s of **silence** between two chunks", not "the whole answer within 1 s". Every new byte resets the timer:

    ```mermaid
    sequenceDiagram
        participant C as client, read timeout = 1 s
        participant S as /drip
        C->>S: GET /drip
        S-->>C: 200 OK, headers
        Note over C: 1 s timer started
        S-->>C: "." after 0.5 s
        Note over C: timer reset
        S-->>C: "." after 0.5 s
        Note over C: timer reset
        S-->>C: ... 4 more bytes
        Note over C,S: 3 s instead of 1 s, no exception
    ```

Imagine an addressee who dictates the answer to the courier one word a minute. The courier has a rule: "leave if the addressee is silent for more than two minutes". The rule is never broken, and the courier stands there all day. A server that trickles bytes slowly (broken or on purpose) holds the client for as long as it likes.

This is how you put a ceiling on the **whole** request:

- `aiohttp.ClientTimeout(total=...)`: available out of the box;
- `httpx.AsyncClient`: `async with asyncio.timeout(15):` around the request (Python 3.11+; in 3.10 use `asyncio.wait_for`);
- synchronous `requests` and `httpx.Client` have no overall ceiling. You get it only from a ceiling on the body size (see [Large responses](#streaming)) or from a separate thread or process with its own timeout.

## Step 3. Don't build the road every time: the connection pool { #pooling }

Dmytro's first trouble is slowness. Let's start with what happens between two requests to the same site.

```mermaid
sequenceDiagram
    participant C as client
    participant S as server :443
    Note over C,S: first request: a new connection
    C->>S: TCP: SYN
    S-->>C: SYN-ACK
    C->>S: ACK
    C->>S: TLS: the ciphers I support
    S-->>C: certificate, key
    Note over C: checks the certificate
    C->>S: GET /news
    S-->>C: 200 OK + JSON
    Note over C,S: second request through the same client
    C->>S: GET /news/1
    S-->>C: 200 OK + JSON
```

The second request goes straight to `GET`: the connection from the pool has already been through TCP and TLS. The courier does not return to the garage after every letter, but stays on the road that is already built.

How can you see whether a connection is new? [`pooling.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/pooling.py) prints the port the client came from (`request.client.port` on the server). Every new TCP connection gets a new port.

??? question "Think: three `requests.get(...)` calls in a row and three calls through one `requests.Session`. How many different ports will the server see in each case?"
    ```text
    --- порт клієнта, який бачить сервер (новий порт = нове з'єднання)
    requests.get × 3:    [48446, 48458, 48468]
    Session × 3:         [48480, 48480, 48480]
    httpx.Client × 3:    [48486, 48486, 48486]
    aiohttp session × 3: [48498, 48498, 48498]
    ```

    (The first line reads "the client port the server sees (a new port = a new connection)".)

    `requests.get(...)` is a temporary `Session` for one request: the connection is opened and closed every time. Three requests, three ports. One client (`Session`, `httpx.Client`, an `aiohttp` session) reuses the same connection: the port does not change.

??? question "Think: 200 requests. What will be the slowest: `requests.get` every time, one `Session`, a new `httpx.Client` for every request, or one `httpx.Client`?"
    ```text
    --- 200 запитів
    requests.get щоразу:           0.36 с
    одна requests.Session:         0.16 с
    httpx.Client на кожен запит:   3.05 с
    один httpx.Client:             0.16 с
    ```

    The lines are, in order: `requests.get` every time, one `requests.Session`, an `httpx.Client` for every request, one `httpx.Client`. (The times depend on the machine; in three runs an `httpx.Client` per request took 2.5–5 s.)

    - **One client** is twice as fast even on `127.0.0.1`. Over the internet with HTTPS the difference is bigger: there every new connection also means a TLS handshake.
    - **An `httpx.Client` for every request is the slowest.** Each time the constructor creates an SSL context and loads certificates (≈15 ms in this environment), even for `http://`. Two hundred times 15 ms is already 3 seconds.

A client keeps not only connections but also **shared settings**: `base_url`, headers (you give the token once), timeout, limits.

That is why you create **one client per application** (or per large operation) and close it at the end. FastAPI has `lifespan` for this: code that runs when the application starts and when it stops:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    async with httpx.AsyncClient(timeout=10, headers={"User-Agent": "news_hub/1.0"}) as client:
        app.state.http = client               # endpoints and dependencies take it from request.app.state
        yield                                 # when the application stops, the client is closed
```

Lifespan dependencies are explained in detail in [step 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md) and in the [section on dependency lifetime](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps). An unclosed `aiohttp.ClientSession` prints the warning `Unclosed client session`, and unclosed connections hold sockets until the garbage collector removes them.

## Step 4. Many pages at the same time { #concurrency }

The pool made every request faster. But Dmytro still waits for the pages one after another. This is where the first friend's advice about `gather` comes in.

??? question "Think: 20 pages, each answers in 0.5 s. What is the program doing during those 10 seconds when it requests them one by one: computing or waiting?"
    Waiting. The processor does almost nothing: the request has gone, and the program stands while the answer travels back over the network. And you can wait for all the answers **at once**.

    That is the whole idea of asynchrony: instead of one courier who goes round one after another, send several.

[`concurrency.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/concurrency.py) requests 20 pages of 0.5 s each. The server counts how many requests it is handling at the same time.

```python title="concurrency.py (fragment)"
async def fetch(client: httpx.AsyncClient, n: int) -> dict:
    response = await client.get(f"/page/{n}")
    response.raise_for_status()
    return response.json()

async def limited(limit: int) -> list[dict]:
    semaphore = asyncio.Semaphore(limit)         # no more than `limit` requests at a time

    async def fetch_limited(client: httpx.AsyncClient, n: int) -> dict:
        async with semaphore:
            return await fetch(client, n)

    async with httpx.AsyncClient(base_url=BASE) as client:
        return await asyncio.gather(*(fetch_limited(client, n) for n in range(PAGES)))
```

Line by line:

- `fetch` is one request: get the page, check the status, parse the JSON.
- `asyncio.gather(...)`: start all the coroutines together and wait for all of them.
- `asyncio.Semaphore(limit)` is a "turnstile" with `limit` places. `async with semaphore:` lets no more than `limit` tasks in, the rest wait in line.
- All the tasks share **one** `httpx.AsyncClient`, that is, one connection pool.

??? question "Think: how long will 20 pages take through `gather` without limits? And with `Semaphore(5)`? How many simultaneous requests will the server see?"
    ```text
    по черзі, httpx.Client                    10.1 с   сервер бачив одночасно: 1
    ThreadPoolExecutor(5), httpx.Client        2.1 с   сервер бачив одночасно: 5
    gather, httpx.AsyncClient                  0.6 с   сервер бачив одночасно: 20
      порядок результатів = порядок задач: [0, 1, 2, 3, 4, 5] …
    gather + Semaphore(5)                      2.1 с   сервер бачив одночасно: 5
    gather + httpx.Limits(max_connections=5)   2.0 с   сервер бачив одночасно: 5
    gather + aiohttp limit_per_host=5          2.0 с   сервер бачив одночасно: 5
      сторінки по 1 с, 2 з'єднання, pool=0.5: ['Response', 'Response', 'PoolTimeout', 'PoolTimeout', 'PoolTimeout', 'PoolTimeout']
    ```

    (The times are from one run, yours may differ a little. In the output, `по черзі` means "one by one", `сервер бачив одночасно` means "the server saw at once", and the last line is pages of 1 s, 2 connections, `pool=0.5`.)

    ```mermaid
    flowchart TD
        classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
        classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
        classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
        classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
        classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

        subgraph SEQ["one by one: 20 × 0.5 = 10 s"]
            direction LR
            S1["0.0–0.5<br>page 0"] --> S2["0.5–1.0<br>page 1"] --> S3["…<br>9.5–10.0 page 19"]
        end
        subgraph ALL["gather: 0.5 s, 20 at once"]
            direction LR
            G1["20 requests<br>at 0.0"] --> G2["20 responses<br>at 0.5"]
        end
        subgraph LIM["gather + Semaphore(5): 4 waves × 0.5 = 2 s"]
            direction LR
            L1["0–4<br>0.0–0.5"] --> L2["5–9<br>0.5–1.0"] --> L3["10–14<br>1.0–1.5"] --> L4["15–19<br>1.5–2.0"]
        end
        SEQ --> ALL --> LIM

        class S1,S2,S3 warning
        class G1 step
        class G2 error
        class L1,L2,L3,L4 success
    ```

    `gather` takes 0.5 s, but the server got **20 requests at the same time**. `Semaphore(5)` lets through no more than five: 4 waves of 0.5 s = 2 s.

??? question "Think: `gather` is the fastest. Why not send 1000 requests to someone else's site at once?"
    To someone else's site, 1000 simultaneous requests from one address look like an attack. The result is blocking and `429 Too Many Requests` answers. And you yourself will run out of the limit of open files (`Too many open files`): every connection is an open file in the system.

    So the friend with `gather` is only half right. Concurrency is needed, but **with a limit**.

Pool limits give the same result as a `Semaphore`: `httpx.Limits(max_connections=5)` and `aiohttp.TCPConnector(limit_per_host=5)`. The difference is this: a semaphore also limits the work around the request (parsing, writing to the database), while a pool limit limits only connections. There are limits by default, but they are large: `httpx` has 100 connections, `aiohttp` has 100 in total and no per-host limit.

??? question "Think: the last line of the output is 6 pages of 1 s, a pool of 2 connections, `pool=0.5`. The server was working fine. Where do four `PoolTimeout` come from?"
    `pool` is the timeout of the **queue for a free connection**, step 1 of our diagram. Two requests took both connections for 1 s. The other four waited for a "car in the garage" for more than 0.5 s and gave up.

    The server has nothing to do with it: the client was waiting for itself. **Rule:** with a pool limit, set the `pool` timeout no lower than the time the tasks really spend in the queue.

Two more things from the output:

- **Threads** (`ThreadPoolExecutor`) also work for a synchronous client: while a thread waits for the network, it releases the GIL, and other threads run. That is enough for dozens of requests; for hundreds and thousands use async.
- **`gather` returns results in the order of the tasks**, not in the order of the answers (`[0, 1, 2, 3, 4, 5] …`).

??? question "Think: one page out of twenty returned `503`, and `raise_for_status()` raised an exception. What will `gather` return for the other 19 pages?"
    Nothing. Without `return_exceptions=True` the first exception flies out of `gather`, and you do not get the results of the other tasks. One bad page, and the whole collection is lost.

    That is why News Hub catches errors inside `fetch_one` and returns them as data: the result of every page has an `error` field, and the other pages survive.

## Step 5. Retries with a pause { #retries }

Sometimes someone else's server is unavailable for a short while: a restart, overload, a rate limit. Then it makes sense to repeat the request. This is the second friend's advice. But you have to retry by the rules.

??? question "Think: the server answered `503`. The client retries at once, and again, and again. Now imagine that a thousand clients do this at the same time. How does a server that is trying to get back on its feet feel?"
    It gets a wave of requests exactly when it is weakest. Retries without a pause finish the server off.

    So the pause between attempts grows: 0.2 s, 0.4 s, 0.8 s. This is **exponential backoff**. It has an upper limit (`cap`), so that you do not wait for minutes.

    But even that is not enough. If a thousand clients failed at the same moment, then with equal pauses they will also retry at the same moment, in a wave. So a random share is added to the pause: **jitter**. The clients spread out in time.

This is what it looks like in code, [`retries.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/retries.py):

```python title="retries.py (fragment)"
RETRY_STATUSES = {429, 502, 503, 504}           # "try later"; other 4xx are errors in the request, a retry will not help
SAFE_TO_RETRY = {"GET", "HEAD", "OPTIONS", "PUT", "DELETE"}   # idempotent methods


def request_with_retry(client: httpx.Client, method: str, url: str, *,
                       attempts: int = 4, base: float = 0.2, cap: float = 2.0, **kwargs) -> httpx.Response:
    if method not in SAFE_TO_RETRY:
        attempts = 1                             # POST/PATCH: a retry may create a duplicate
    for attempt in range(1, attempts + 1):
        try:
            response = client.request(method, url, **kwargs)
            if response.status_code not in RETRY_STATUSES or attempt == attempts:
                return response
            reason = str(response.status_code)
            retry_after = response.headers.get("Retry-After")
        except httpx.TransportError as error:   # ConnectError, ReadTimeout, …
            if attempt == attempts:
                raise
            reason, retry_after = type(error).__name__, None
        pause = min(cap, base * 2 ** (attempt - 1)) * random.uniform(0.5, 1)    # backoff + jitter
        if retry_after and retry_after.isdigit():
            pause = max(pause, float(retry_after))                              # the server said how long to wait
        print(f"  спроба {attempt}: {reason}, чекаю {pause:.2f} с")
        time.sleep(pause)
```

What matters here:

- `RETRY_STATUSES`: only the "try later" statuses. Connection errors and timeouts (`httpx.TransportError`) are retried too.
- `SAFE_TO_RETRY`: only the methods that are safe to repeat. More on this below.
- `base * 2 ** (attempt - 1)`: the pause limit doubles, `min(cap, ...)` caps it from above, `random.uniform(0.5, 1)` adds jitter.
- `Retry-After` is a header in which the server itself says how long to wait (with `429` or `503`; see [HTTP Status Codes for REST APIs: List and When to Use](status_codes.md)). If it is there, the pause is not shorter than it says: retrying earlier means getting the same refusal.

??? question "Think: `/flaky` answers `503` three times, and `200` the fourth time. How long will the request take? And if the server sends `Retry-After: 1`? And what happens with `404`?"
    ```text
    --- GET /flaky: три 503, потім 200
      спроба 1: 503, чекаю 0.13 с
      спроба 2: 503, чекаю 0.27 с
      спроба 3: 503, чекаю 0.62 с
    200 {'ok': True, 'attempt': 4} за 1.0 с
    --- те саме, але сервер надсилає Retry-After: 1
      спроба 1: 503, чекаю 1.00 с
      спроба 2: 503, чекаю 1.00 с
    200 {'ok': True, 'attempt': 3} за 2.0 с
    --- GET /news/42: 404 не повторюємо
    404
    ```

    (The pauses are random because of jitter: they differ in every run. In the output, `спроба 1: 503, чекаю 0.13 с` means "attempt 1: 503, waiting 0.13 s".)

    ```mermaid
    flowchart TD
        classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
        classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
        classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
        classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
        classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

        subgraph A1["attempt 1: limit 0.2 s"]
            direction LR
            A1R["GET /flaky"] --> A1S["503"] --> A1W["0.2 × random(0.5, 1)<br>wait 0.13 s"]
        end
        subgraph A2["attempt 2: limit 0.4 s"]
            direction LR
            A2R["GET /flaky"] --> A2S["503"] --> A2W["0.4 × random(0.5, 1)<br>wait 0.27 s"]
        end
        subgraph A3["attempt 3: limit 0.8 s"]
            direction LR
            A3R["GET /flaky"] --> A3S["503"] --> A3W["0.8 × random(0.5, 1)<br>wait 0.62 s"]
        end
        subgraph A4["attempt 4"]
            direction LR
            A4R["GET /flaky"] --> A4S["200<br>attempt: 4"] --> A4W["return response"]
        end
        A1 --> A2 --> A3 --> A4

        class A1R,A2R,A3R,A4R step
        class A1S,A2S,A3S error
        class A1W,A2W,A3W warning
        class A4S,A4W success
    ```

    **`404` is not retried:** "there is no such news item" will not turn into `200` within a second. You retry only what can pass: `429`, `502`, `503`, `504`, connection errors and timeouts.

### Why POST is not retried { #retry-post }

`POST /orders` creates an order on the server, but answers in 1.5 s. The client timeout is 1 s. The client naively retries "because of the timeout".

??? question "Think: three attempts, all ended with `ReadTimeout`. How many orders are on the server?"
    ```text
    --- POST /orders: сервер відповідає за 1.5 с, тайм-аут 1 с
      ReadTimeout — повторюю
      ReadTimeout — повторюю
      ReadTimeout — повторюю
    замовлень на сервері: 3
    ```

    Three (`повторюю` means "retrying", `замовлень на сервері` means "orders on the server"). A timeout means "the answer did not arrive in time", not "the server did nothing". The courier did not wait for the receipt, but the addressee got the letter and transferred the money. Every attempt created an order: three timeouts, three duplicates.

**Rule:** retry automatically only **idempotent** methods (`GET`, `HEAD`, `PUT`, `DELETE`), the ones whose repetition does not change the result. `POST` needs protection on the server: a unique key or `Idempotency-Key` ([HTTP Methods](http_methods.md#mental-model)).

### Built-in retries { #builtin-retries }

`httpx` has a ready-made retry parameter. Does it replace the function above?

??? question "Think: `httpx.HTTPTransport(retries=2)` and `/flaky`, which answers `503`. What will the client return?"
    ```text
    --- вбудовані повтори httpx: лише помилки з'єднання
    GET /flaky з retries=2: 503
    закритий порт: ConnectError після повторів, 0.50 с
    ```

    `503` came back as it is (the lines say: "built-in httpx retries: only connection errors", and for the closed port "ConnectError after the retries"). The built-in `httpx` retries repeat **only a failed connection** (`ConnectError`, `ConnectTimeout`). That is safe even for `POST`, because the request has not gone yet: the courier did not get there, the letter is still with them.

Retries by status you write yourself, as above, or you take a library: `tenacity`; in `requests` it is `urllib3.Retry` through `HTTPAdapter(max_retries=...)`. Provider SDKs often have their own: `anthropic.AsyncAnthropic(max_retries=2)`.

## Step 6. Large responses: as a stream and with a ceiling { #streaming }

Without special settings a library reads the **whole body into memory** and only then gives it to you. For a news page this does not matter. For a 200 MB file it does.

The way out is to read it as a stream: chunk by chunk, processing each one and throwing it away. [`streaming.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/streaming.py):

```python title="streaming.py (fragment)"
with requests.get(f"{BASE}/big", params={"mb": 50}, stream=True, timeout=5) as response:
    for chunk in response.iter_content(chunk_size=64 * 1024):
        total += len(chunk)                     # here: write to a file or parse in chunks

with httpx.Client() as client, client.stream("GET", f"{BASE}/big", params={"mb": 50}) as response:
    for chunk in response.iter_bytes():
        total += len(chunk)

async for chunk in resp.content.iter_chunked(64 * 1024):      # aiohttp
    body += chunk
    if len(body) > max_bytes:
        raise ValueError(f"відповідь більша за {max_bytes} байт — далі не читаємо")
```

??? question "Think: the process started with 64 MB of memory. How much memory will it take to read 50 MB as a stream? And 200 MB without `stream=True`?"
    ```text
    пам'ять процесу на старті: 64 МБ
    requests stream=True: 50 МБ частинами за 0.0 с, пік пам'яті 65 МБ
    httpx client.stream: 50 МБ, пік пам'яті 67 МБ
    aiohttp: Content-Length = None
    aiohttp: відповідь більша за 5242880 байт — далі не читаємо
    requests без stream, 200 МБ: len(content) = 200 МБ, пік пам'яті 474 МБ
    ```

    (Memory is the `ru_maxrss` of the process on Linux; the server runs in the same process. In the output: "process memory at the start", "50 MB in chunks, peak memory", "the response is bigger than 5242880 bytes, we stop reading", "requests without stream, 200 MB".)

    - **As a stream**, 50 MB passed through the process, and the memory hardly grew: at any moment it holds only one chunk.
    - **Without `stream=True`**, a 200 MB body cost more than 400 MB at the peak: the bytes themselves and gluing them together.

??? question "Think: why not check the size once by the `Content-Length` header and not read as a stream at all?"
    Because the header may be missing. In the output, `aiohttp: Content-Length = None`: the server sends the body in chunks and does not say in advance how many there will be.

    So the size ceiling is checked **while reading**, not only by the header. That is what `_read_limited` does in `safe_fetch`: someone else's URL can send a gigabyte and bring the server down.

A response that is read as a stream has to be closed (`with` / `async with`). Otherwise the connection does not go back to the pool.

## Step 7. Your own client for someone else's API { #api-client }

Now Dmytro can do everything: timeouts, a pool, limited concurrency, retries. But if requests to one API are scattered around the code, the address, the token, the timeout, the status check and the retries are repeated in every place.

??? question "Think: how can you arrange it so that the rest of the program does not even know that the data is fetched over HTTP?"
    Gather all the HTTP into **one client class**. The rest of the program calls its methods (`news()`, `one(42)`) and gets data or **its own** exceptions (`NotFound`). Like a personal secretary: you say "bring me news item 42", and how they get there, how long they wait and what they do when the road is closed is their concern.

[`api_client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/api_client.py):

```python title="api_client.py (fragment)"
class NewsAPIError(Exception):
    """Any error of someone else's news API."""


class NotFound(NewsAPIError):
    pass


class NewsAPIClient:
    def __init__(self, base_url: str, *, token: str | None = None, timeout: float = 5,
                 retries: int = 3, pause: float = 0.2, transport: httpx.BaseTransport | None = None) -> None:
        headers = {"User-Agent": "news_hub/1.0 (+https://github.com/NikoriakViktor/news_hub)"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._http = httpx.Client(base_url=base_url, timeout=timeout, headers=headers, transport=transport)
        self._retries = retries
        self._pause = pause

    def _request(self, method: str, path: str, **kwargs) -> dict | list:
        attempts = self._retries if method == "GET" else 1       # POST is not retried: it could create a duplicate
        for attempt in range(1, attempts + 1):
            try:
                response = self._http.request(method, path, **kwargs)
            except httpx.TransportError as error:
                if attempt == attempts:
                    raise NewsAPIError(f"{method} {path}: {type(error).__name__}") from error
            else:
                if response.status_code < 500 or attempt == attempts:
                    break
            time.sleep(self._pause * 2 ** (attempt - 1))

        if response.status_code == 404:
            raise NotFound(response.json()["detail"])
        if response.is_error:
            raise NewsAPIError(f"{method} {path}: HTTP {response.status_code}")
        return response.json()

    def news(self) -> list[dict]:
        return self._request("GET", "/news")

    def one(self, news_id: int) -> dict:
        return self._request("GET", f"/news/{news_id}")
```

Line by line:

- `NewsAPIError` and `NotFound` are **domain** exceptions. The application code catches them instead of `httpx.HTTPStatusError`.
- The constructor gathers everything shared once: `User-Agent`, the token in the `Authorization` header, the timeout, one `httpx.Client`.
- `transport` is a "hook" for tests: you can plug a fake transport in there.
- `_request` retries only `GET`, only on `5xx` and connection errors, with a doubling pause.
- `raise NewsAPIError(...) from error` keeps the real cause in `__cause__`.
- At the end the codes turn into exceptions: `404` → `NotFound`, other errors → `NewsAPIError`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    APP["application logic<br>api.one(42)"] --> CL["NewsAPIClient<br>address, token, timeout"]
    CL --> RT["retries only for GET<br>pause × 2"]
    RT --> HX["httpx.Client<br>connection pool"]
    HX -- "TCP / TLS" --> SRV{"someone else's API"}
    SRV -- "status + JSON" --> MAP["codes → exceptions<br>404 → NotFound"]
    MAP --> APP

    class APP success
    class CL,HX step
    class RT,MAP warning
    class SRV decision
```

??? question "Think: what will the application code see in four cases: the ordinary list, news item 42, `/flaky`, a closed port?"
    ```text
    ['Ціни на пальне', 'Погода в Києві']
    NotFound: новину 42 не знайдено
    flaky після повторів: {'ok': True, 'attempt': 3}
    NewsAPIError: GET /news: ConnectError | причина: ConnectError
    ```

    Not a single word `httpx` in the exceptions the application sees. But the real cause is not lost: `| причина: ConnectError` ("cause: ConnectError") is `__cause__`, and you can see it in the log. The first line is the two titles, `Ціни на пальне` (fuel prices) and `Погода в Києві` (weather in Kyiv); the third one reads "flaky after retries".

What such a layer gives you:

- **One place for settings.** The timeout, the token from an environment variable, the number of retries are in the constructor, not in every call.
- **Your own exceptions.** The application code catches `NotFound` and knows nothing about `httpx`. Replacing `httpx` with `aiohttp` is a change in one class.
- **Retries are decided once and correctly:** `GET` yes, `POST` no.
- **Easy to test:** the `transport` parameter lets you plug in `httpx.MockTransport` (see [below](#testing)).

This is how official SDKs are built (Telegram, Gemini, Anthropic): HTTP inside, methods and exceptions outside. The LLM layer in News Hub is the same thing one level higher: an `LLMClient` with `LLMUnavailable` and `CircuitOpen` instead of the exceptions of two different SDKs ([step 7](../tutorials/07_llm_api/llm_client.md)).

## Step 8. Testing clients { #testing }

Tests should not go to the internet: it is slow, unreliable, and someone else's site can change at any time. So the "other side" has to be replaced.

??? question "Think: what exactly can you replace? Remember the courier's five steps. Where can you "cut" the path so that the client code does not notice the swap?"
    There are three places, starting from the cheapest:

    1. **A function instead of the network.** `httpx.MockTransport(handler)`: the request goes nowhere, `handler` returns a ready response. All the client code is checked, but not the network.
    2. **Your own FastAPI application in the same process instead of the network.** `httpx.ASGITransport(app=...)`: the request goes straight into the application, bypassing sockets.
    3. **Your own site on `127.0.0.1` instead of someone else's.** A real server, real connections, real bytes. All the examples on this page are built this way.

[`test_clients.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/test_clients.py):

```python title="test_clients.py (fragment)"
def test_mock_transport_returns_canned_json() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=[{"id": 1, "title": "Тест"}])

    with httpx.Client(transport=httpx.MockTransport(handler), base_url="http://news.test") as client:
        assert titles(client) == ["Тест"]
    assert seen[0].url == "http://news.test/news"                 # we check the request itself too


def test_asgi_transport_calls_fastapi_app_in_process() -> None:
    async def run() -> list[str]:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/news")
            return [item["title"] for item in response.json()]

    assert asyncio.run(run()) == ["Ціни на пальне", "Погода в Києві"]
```

```text
....                                                                     [100%]
4 passed in 0.68s
```

In the first test `handler` not only answers but also remembers the request. So the test checks both the response and **what exactly** the client sent.

??? question "Think: the mock returns `httpx.Response(200, json=...)`. Will such a test catch a problem with the Windows-1251 encoding or a read timeout on a dripping body?"
    No. A mock answers with what it was told, with a ready object. There are no bytes on a network, so it does not check anything between the bytes and the string (decoding, timeouts, headers on the wire).

    For that you need a real server on `127.0.0.1`. That is exactly how News Hub found a `UnicodeDecodeError` in the scraper ([step 5](../tutorials/05_api_testing/fake_server.md)).

The three ways side by side:

| Way | What really runs | What does not | When |
|---|---|---|---|
| `httpx.MockTransport(handler)` | all the client code; the request can be checked | the network, byte decoding, timeouts | logic around the response: statuses, retries, exceptions (`handler` can raise `httpx.ConnectTimeout`) |
| `httpx.ASGITransport(app=...)` | the whole FastAPI application, in the same process | the network; you have to run `lifespan` yourself | tests of your own API ([step 5](../tutorials/05_api_testing/index.md)) |
| local server (`aiohttp.test_utils.TestServer`, uvicorn in a thread) | everything: connections, headers, bytes, timeouts | only someone else's site is replaced with your own | parsing, encodings, timeouts; this is how News Hub found a `UnicodeDecodeError` ([step 5](../tutorials/05_api_testing/fake_server.md)) |

The libraries `respx` (for `httpx`) and `aioresponses` (for `aiohttp`) do the same as `MockTransport`: you register "answer `GET /news` like this", and they intercept the requests without changing the code. A mock answers with what it was told, so it does not check anything between the bytes and the string: for that you need a real server on `127.0.0.1`.

## The story solved { #solution }

Let's go back to Dmytro's collector and the three pieces of advice from the people he knows.

??? question "Think: why was the collection slow, why did it hang, and why did it crash with a `KeyError`? Which of the friends' advice is right?"
    - **Slow**, because the pages were requested one by one, and every `requests.get` opened a new connection. The cure is one client with a pool ([step 3](#pooling)) and simultaneous requests ([step 4](#concurrency)).
    - **Endless**, because `requests.get(url)` without `timeout` waits as long as it takes ([step 2](#timeouts)). The cure is a timeout always, and for a slow "dripping" server, a ceiling on the whole request.
    - **`KeyError`**, because `404` is not an exception, and `{'detail': ...}` went on as a news item ([step 1](#basics)). The cure is `raise_for_status()` or an explicit status check.

    The friends' advice:

    - "Take `gather`": yes, but **with a limit** (a `Semaphore` or a pool limit) and with errors as data, so that one page does not bring down the collection.
    - "Add retries": yes, but only for `GET`, only on `429` / `5xx` / network errors, with backoff, jitter and `Retry-After`.
    - "Take `httpx` or `aiohttp`": yes, if the collector works inside a FastAPI `async def`. There a synchronous `requests` will block the event loop ([measurements](../tutorials/01_fastapi_basics/async_measurements.md)).

This is how Dmytro chooses a library:

| Situation | What to take |
|---|---|
| a script, a CLI, a synchronous worker | `requests` or `httpx.Client` |
| inside a FastAPI `async def` | `httpx.AsyncClient` or `aiohttp` |
| you need both synchronous and asynchronous code with one interface | `httpx` |
| tests of your own FastAPI application | `httpx` with `ASGITransport` |

And in News Hub itself the rbc.ua scraper is built on `aiohttp`. One `ClientSession` per collection, `gather`, `ClientTimeout(total=15)` per page, `raise_for_status()`, a page error goes into `PageResult.error`, its own `User-Agent`. That is, everything you have just arrived at yourself. The details are in the [Reference](#news-hub).

## Traps: little detective cases { #practice }

### Case 1. Two mistakes in three lines { #find-the-bug }

Here is a function that looks like Dmytro's first version:

```python
def news_title(news_id: int) -> str:
    response = requests.get(f"{BASE}/news/{news_id}")
    return response.json()["title"]


print(news_title(2))
print(news_title(42))
```

```text
Погода в Києві
KeyError: 'title'
```

??? question "Think: for news item 2 it works, for 42 there is a `KeyError`. There are two problems here: one is visible in the output, the other will show up on the day the server hangs. Which ones?"
    1. **The status is not checked.** On `404` the server returned `{"detail": ...}`, and the program crashed with `KeyError: 'title'`, which says nothing about the real cause. You need `response.raise_for_status()` before `.json()`.
    2. **There is no `timeout`.** If the server hangs, `requests` will wait forever, and whoever called the function will hang with it.

    ```python
    def news_title(news_id: int) -> str:
        response = requests.get(f"{BASE}/news/{news_id}", timeout=5)
        response.raise_for_status()
        return response.json()["title"]
    ```

    Now for 42 there will be `HTTPError: 404 Client Error: Not Found for url: …`.

**Rule:** the status first, then `.json()`. And `timeout=` in every request.

A similar trap: `json()` does not look at the status. For a `502` from a proxy with an HTML page it raises `JSONDecodeError`. First the status and `Content-Type`, then `json()`.

### Case 2. The code moved from requests to httpx and gets nothing { #redirects }

Dmytro replaced `requests` with `httpx`. The address `/old-news` has long answered `301` ("moved permanently") to `/news`. Before, everything worked, and now instead of news there is an empty body. [`redirects_encodings.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/redirects_encodings.py):

??? question "Think: what does each library return on `301`: the redirect itself or the page it points to? And what happens if the redirects go in a circle?"
    ```text
    --- 301 /old-news → /news
    requests: 200 http://127.0.0.1:8741/news history: [301]
    httpx:    301 location: /news | next: http://127.0.0.1:8741/news
    httpx follow_redirects=True: 200 http://127.0.0.1:8741/news [301]
    aiohttp:  200 http://127.0.0.1:8741/news history: [301]
    aiohttp /loop: TooManyRedirects 5 перенаправлень
    requests /loop: TooManyRedirects — Exceeded 30 redirects.
    ```

    `requests` and `aiohttp` follow the redirect by themselves. **`httpx` does not:** it returns the `301` response itself with an empty body and a `location` header. The next request is already prepared in `response.next_request`, and `follow_redirects=True` turns on the familiar behaviour.

    A redirect loop is cut off by a `TooManyRedirects` exception, not by hanging (`перенаправлень` in the output means "redirects").

| | `requests` | `httpx` | `aiohttp` |
|---|---|---|---|
| by default | follows the redirect | **does not follow**: returns `301`/`302` | follows |
| turn on / off | `allow_redirects=False` | `follow_redirects=True` | `allow_redirects=False` |
| limit | 30 (`Session.max_redirects`) | 20 (`max_redirects`) | 10 (`max_redirects=`) |
| chain | `response.history` | `response.history` | `resp.history` |

What follows from this:

- **`httpx` without `follow_redirects=True` returns the `301` response itself.** Code ported from `requests` suddenly sees an empty body and `location` instead of data. The next request is already prepared in `response.next_request`.
- **`response.url`** is the last address, not the one you asked for. Relative links on the page are counted from it.
- **When the server decides by itself where to go**, redirects are turned off and every new address is checked. `safe_fetch` sets `allow_redirects=False` and passes every `Location` through the same SSRF checks ([step 8](../tutorials/08_security/ssrf.md#redirects)).

**Rule:** when you port code from `requests` to `httpx`, add `follow_redirects=True` where redirects are expected.

### Case 3. Gibberish instead of news { #body }

**Bytes** travel over the network. The library turns them into text using the encoding (`charset`) that the server gives in `Content-Type`. There are three levels of access:

- `response.content` (`await resp.read()` in `aiohttp`): the bytes as they are;
- `response.text` (`await resp.text()`): the bytes decoded by `charset`;
- `response.json()`: the text parsed as JSON.

An old Ukrainian site sends text in Windows-1251. Sometimes with `charset` in the header, sometimes without.

??? question "Think: there is no `charset` in the header. Which encoding will `requests` take? And `httpx`?"
    ```text
    --- тіло: bytes і str
    content[:12]: b'\xcd\xee\xe2\xe8\xed\xe8: \xf6\xb3\xed\xe8'
    charset з заголовка: windows-1251 → Новини: ціни на пальне, погода
    без charset: requests.encoding = ISO-8859-1 → Íîâèíè: ö³íè íà ïàëüíå, ïîãîäà
      apparent_encoding = windows-1251
      encoding = 'cp1251' → Новини: ціни на пальне, погода
    без charset: httpx.encoding = utf-8 → ������: ���� �� ������, ������
    ```

    (The Ukrainian sentence in the output means "News: fuel prices, weather". `без charset` means "without charset", `з заголовка` means "from the header".)

    - **With `charset`**, all three libraries decode correctly, even Windows-1251.
    - **Without `charset`**, each one guesses in its own way. For `text/*` `requests` takes ISO-8859-1 (that is what the old HTTP/1.1 standard said) and gives "Íîâèíè". `httpx` takes UTF-8 and replaces everything with "�".

    Guessing by content (`apparent_encoding`, the charset-normalizer library) hit `windows-1251` this time. But on a short text it is unreliable: for the same body charset-normalizer 3.5.2 named the Korean `johab`, and 3.5.3 named `windows-1251`.

**Rule:** if you know the site's encoding, set it explicitly: `response.encoding = "cp1251"`.

### Case 4. One byte that brought down the whole collection { #broken-byte }

The server promises UTF-8, but the body holds the byte `0xff`, which cannot exist in UTF-8.

??? question "Think: what will `requests`, `httpx` and `aiohttp` do with such a byte? And will `except aiohttp.ClientError` catch it?"
    ```text
    --- битий байт: сервер обіцяє UTF-8, а в тілі 0xff
    requests: 'года �'
    httpx:    'года �'
    aiohttp cp1251: windows-1251 → Новини: ціни на пальне, погода
    aiohttp broken: text() → UnicodeDecodeError invalid start byte
    aiohttp broken: text(errors='replace') → 'года �'
    ```

    (The first line reads: "a broken byte: the server promises UTF-8, but the body has 0xff".)

    `requests` and `httpx` replace the broken byte with "�". But `text()` in `aiohttp` **raises `UnicodeDecodeError`**. It is not a `ClientError`, so `except aiohttp.ClientError` does not catch it.

    This is exactly how one page with one byte brought down the whole collection in News Hub ([step 5](../tutorials/05_api_testing/fake_server.md#finding)). The fix is `resp.text(errors="replace")`.

**Rule:** on the bytes of someone else's site in `aiohttp`, write `text(errors="replace")` or catch `UnicodeDecodeError` as well.

## Common mistakes { #mistakes }

All the traps of this page in one table: what is done wrong, how it ends, and how to do it right.

| Mistake | Consequence | The right way |
|---|---|---|
| `requests.get(url)` without `timeout` | the request, the worker and the thread wait forever | always `timeout=`; connect and read separately |
| the read timeout is taken for a ceiling on the whole answer | a slow server holds the client as long as it likes | `aiohttp` `total=`; `asyncio.timeout` around `httpx`; a size ceiling |
| `.json()` without checking the status | `KeyError` or `JSONDecodeError` far from the cause | `raise_for_status()` or an explicit `status_code` check before `.json()` |
| a new client for every request | a new connection every time; with `httpx.Client` also a new SSL context | one client per application (`lifespan`) |
| `requests` in `async def` | the event loop stands still, all requests to the server wait | `httpx.AsyncClient` / `aiohttp`, or a `def` endpoint |
| retrying `POST` after a timeout | duplicates | retry only idempotent ones; for `POST`, `Idempotency-Key` |
| retries without a pause and jitter | a wave of requests finishes the server off | backoff with a cap, jitter, `Retry-After` |
| retrying `4xx` | useless requests, the same result | retry `429`, `502`–`504`, connection errors |
| `requests` code ported to `httpx` | `301`/`302` instead of data | `follow_redirects=True` |
| `response.text` without `charset` in the header | "Íîâèíè" or "������" | `response.encoding = "cp1251"` or `content.decode(...)` |
| `aiohttp` `text()` on the bytes of someone else's site | `UnicodeDecodeError` brings down `gather` | `text(errors="replace")`; catch `UnicodeDecodeError` too |
| a large body without `stream` | the whole response in memory | `stream=True` / `client.stream` / `iter_chunked` with a ceiling |
| `gather` over thousands of URLs without a limit | the site blocks you, `Too many open files` | `Semaphore`, `Limits`, `limit_per_host` |
| an unclosed session or streamed response | `Unclosed client session`, connections do not return to the pool | `with` / `async with` |

## Debugging { #debugging }

When a client behaves strangely, do not guess in the code. Look at what really went over the network and at which step of the diagram the courier got stuck.

- **What was really sent**: `response.request.headers` (`requests`, `httpx`) and `resp.request_info` (`aiohttp`). Or a temporary endpoint that returns `request.headers`, like `/echo` in the example or `/inspect` in [An HTTP Request and Response from the Inside](http_anatomy.md#wire).
- **Where exactly it hangs**: the type of the exception. `ConnectTimeout` (could not connect), `ReadTimeout` (connected, the server is silent), `PoolTimeout` (waited for your own connection; the server has nothing to do with it).
- **The library log**: `logging.basicConfig(level=logging.DEBUG)` shows the lines of `httpx` / `httpcore` and `urllib3` (`requests`): new connections, reuse, redirects.
- **Compare with `curl -v URL`**: if `curl` gets the data and Python does not, the difference is in the headers (`User-Agent`, `Accept`) or in a proxy from environment variables (`HTTP_PROXY`, `HTTPS_PROXY`), which all three libraries read by themselves (`aiohttp` with `trust_env=True`).
- **Gibberish**: look at `response.headers["content-type"]` and `response.encoding`, then at the first bytes of `response.content`.

## Security { #security }

A client that goes to other people's servers is also an attack surface. Here are the rules that protect both you and those you visit.

- **`verify=False` is not a solution.** On `SSLError: certificate verify failed` people often advise turning the check off. The connection stays encrypted, but nobody knows with whom: anyone in the middle can offer their own certificate and read the token. Fix the cause: update the certificates, for a corporate proxy give its CA (`verify="ca.pem"`).
- **No tokens in the code or in the URL.** Take the API key from an environment variable and send it in the `Authorization` header. The query string (`?token=...`) ends up in the logs of servers and proxies ([The server log](http_anatomy.md#access-log)).
- **Do not log client errors as they are.** `str(error)` for `HTTPStatusError` contains the full URL, including `?key=...` if the key was sent that way.
- **Someone else's URL from a user means SSRF.** The server will go wherever it is told: `localhost`, Redis, the cloud metadata at `169.254.169.254`. You have to check the IP after DNS and every redirect: `safe_fetch` in [step 8](../tutorials/08_security/ssrf.md). `requests` and `httpx` drop `Authorization` when redirected to another host, but they do not check where exactly the redirects lead.
- **A size ceiling and a timeout** are protection too: without them one slow or huge responder holds a worker and memory.
- **An honest `User-Agent` and moderate concurrency** are the rules of a polite client. Sites block those who arrive with hundreds of requests a second.

## In News Hub { #news-hub }

A FastAPI server can be a client too. News Hub downloads rbc.ua pages ([step 1](../tutorials/01_fastapi_basics/scrape_endpoint.md)) and the RSS of the admin's sources through `safe_fetch` ([step 8](../tutorials/08_security/ssrf.md)), calls Gemini and Anthropic ([step 7](../tutorials/07_llm_api/index.md)), and the tests call the API through `httpx` ([step 5](../tutorials/05_api_testing/fake_server.md)).

| Where | Library | What from this page | Step |
|---|---|---|---|
| `scraper.py`: 7 rbc.ua pages | `aiohttp` | one `ClientSession` per collection; `gather`; `ClientTimeout(total=15)` per page; `raise_for_status()`; a page error goes into `PageResult.error`, the other pages survive; its own `User-Agent` and `Accept-Language` | [1](../tutorials/01_fastapi_basics/scrape_endpoint.md) |
| `scraper.py`: a broken byte | `aiohttp` | `resp.text(errors="replace")` instead of `UnicodeDecodeError` | [5](../tutorials/05_api_testing/fake_server.md#finding) |
| API tests | `httpx.AsyncClient` + `ASGITransport` | a client without a network; `lifespan` is started by hand | [5](../tutorials/05_api_testing/index.md) |
| scraper tests | `aiohttp` against `TestServer` | real HTTP, your own site | [5](../tutorials/05_api_testing/fake_server.md) |
| `safe_fetch`: RSS from an address given by the admin | `aiohttp` | `ClientTimeout(total=10)`; `allow_redirects=False` and manual redirects (≤ 3); a 2 MB ceiling checked chunk by chunk; XML types only; `trust_env=False` | [8](../tutorials/08_security/ssrf.md) |
| `llm.py`: Gemini, Anthropic | SDKs on top of `aiohttp` / `httpx` | `LLM_TIMEOUT=30`; `max_retries=2` in Anthropic; the network errors of both libraries are `NETWORK_ERRORS` | [7](../tutorials/07_llm_api/index.md) |
| Telegram bot | `aiogram` on top of `aiohttp` (`AiohttpSession`) | | [9](../tutorials/09_telegram_bot/index.md) |

The scraper headers from [`steps/02_typing_pydantic/news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/scraper.py):

```python
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; EduScraper/1.0; +educational)",
    "Accept-Language": "uk,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml",
}
```

In the scraper a `ClientSession` is created for every call of `scrape_all_async` and closed after it: one collection is seven requests through one pool. There are seven pages, so a `Semaphore` is not needed: the default `aiohttp` limit (100) is never reached. If there are hundreds of sources, a concurrency limit (`limit_per_host`) goes into `TCPConnector`, and the session moves into `lifespan`.

## Summary { #summary }

1. **`requests.get(url)` is five steps:** take a connection, connect, send, wait for the answer, parse. Each has its own timeout and its own exception.
2. **A timeout is always needed.** By default `requests` has none at all. The read timeout counts the silence between bytes, not the whole answer, so a ceiling on the whole request is set separately.
3. **One client per application.** It keeps the connection pool and the shared settings. A new client for every request is slow.
4. **At the same time, but with a limit.** `gather` + a `Semaphore` or a pool limit; errors of individual pages as data.
5. **`404` is not an exception, and a timeout does not mean "nothing happened".** Check the status; retry only idempotent requests and only what can pass.

## Check yourself { #questions }

1. Why is `requests.get(url)` without `timeout` a mistake? What are the default timeouts in `httpx` and `aiohttp`?
2. The server started answering at once, but sends the body one byte every half second. Will `timeout=1` in `requests` fire? How do you limit the time of the whole answer?
3. A colleague creates `httpx.Client()` inside a function that is called 200 times a minute. Why is one client per application faster than a new client (or `requests.get`) for every request? What additionally slows down `httpx.Client` in particular?
4. What does `requests.get` return for `404`: an exception or a response? And `httpx.get` for `301`?
5. Which responses and errors make sense to retry? Why can't you automatically retry `POST /orders` after a `ReadTimeout`?
6. Why is jitter added to the exponential pause?
7. The server sent text in Windows-1251 without `charset` in the header. What will `requests` and `httpx` show, and how do you fix it?
8. 20 pages of 0.5 s each: how long will they take one by one, with `gather`, and with `Semaphore(5)`? Why is `gather` without a limit dangerous, for example on 1000 pages of one site?
9. How does `httpx.MockTransport` differ from a local test server? What will a mock not check?

??? success "Answers"

    1. If the server hangs, the request (and the worker with it) will wait forever. `httpx`: 5 s for each phase; `aiohttp`: `total=300`, `sock_connect=30`.
    2. No: the read timeout counts the silence between chunks, and every byte resets it. An overall ceiling is `aiohttp.ClientTimeout(total=...)` or `asyncio.timeout` around an `httpx.AsyncClient` request; for synchronous clients, a size ceiling or a separate thread with a timeout.
    3. The client reuses the open connection: no new TCP and TLS handshakes. When created, `httpx.Client` also builds an SSL context and loads certificates: in the example 200 requests took 3.05 s that way instead of 0.16 s. The client is created once, in `lifespan`.
    4. A response with `status_code == 404`; an exception only after `raise_for_status()`. By default `httpx` does not follow the redirect and returns the `301` response itself.
    5. `429`, `502`, `503`, `504`, connection errors and timeouts, and only for idempotent methods. A timeout does not mean the server did nothing: the order may have been created, and a retry will create a duplicate (in the example three timeouts gave three orders). For `POST`, protection on the server (`Idempotency-Key`, a unique key).
    6. So that clients that failed at the same moment do not also retry at the same moment, in a wave that brings the server down again.
    7. `requests` decodes it as ISO-8859-1 ("Íîâèíè"), `httpx` as UTF-8 ("������"). Set the encoding explicitly: `response.encoding = "cp1251"` or `response.content.decode("cp1251")`.
    8. About 10 s, 0.5 s and 2 s. `gather` without a limit opens as many connections as there are tasks: to someone else's site it looks like an attack (blocking, `429`), and on your side you hit the file limit. Use a `Semaphore`, `httpx.Limits(max_connections=...)` or `limit_per_host` instead, and page errors as data.
    9. A mock answers with a ready object without a network: the client code runs, but the connection, the headers on the wire, byte decoding and timeouts do not. A local server checks all of this for real.

### Try it yourself: `Retry-After` in the client { #practice-retry-after }

Teach `NewsAPIClient._request` to retry `GET` on `429` and `503`, taking `Retry-After` into account.

**Acceptance criteria:**

- on `/flaky?fail=2&retry_after=1` the client returns `{'ok': True, 'attempt': 3}` and spends at least 2 s;
- without `Retry-After` the pause still doubles, as before;
- `404` and `POST` get one attempt;
- a `Retry-After` larger than a reasonable limit (for example, 30 s) is not waited for: the client raises `NewsAPIError`.

### Try it yourself: the titles of several news items at once { #practice-many }

Write an asynchronous function `titles(ids)` that requests `/news/{id}` for every id **at the same time** and returns a dictionary `{id: title}`. For a news item that does not exist the value is `None`.

**Acceptance criteria:**

- `titles([1, 2, 42])` returns `{1: 'Ціни на пальне', 2: 'Погода в Києві', 42: None}` (the titles mean "Fuel prices" and "Weather in Kyiv");
- the requests go at the same time (`httpx.AsyncClient` + `gather`), through **one** client, with a timeout;
- no more than 5 requests at the same time;
- `404` is handled, while other errors (`5xx`, no connection) fly out as an exception.

??? tip "Hint"
    A coroutine for one id returns a pair `(id, title)`; `dict(await asyncio.gather(...))` builds a dictionary out of the pairs. Check `response.status_code == 404` **before** `raise_for_status()`. For the server use `from server import start_server` from the example.

## Reference { #reference }

Copies of the tables for quick lookup, once the idea is clear. The explanation of each one is in the main text above. Common mistakes are in the [table](#mistakes).

### Three libraries side by side { #comparison }

| | `requests` | `httpx` | `aiohttp` |
|---|---|---|---|
| model | synchronous: the thread waits for the answer | synchronous (`Client`) and asynchronous (`AsyncClient`), the same interface | asynchronous only (`ClientSession`) |
| client with a pool | `requests.Session` | `httpx.Client` / `httpx.AsyncClient` | `aiohttp.ClientSession` |
| in FastAPI `async def` | blocks the event loop ([measurements](../tutorials/01_fastapi_basics/async_measurements.md)) | `AsyncClient` — yes | yes |
| default timeout | **none**: waits until the OS closes the connection, and that can take hours | 5 s for each phase: connect, read, write, pool | `total=300` (5 minutes for the whole request), `sock_connect=30` |
| separate timeouts | `timeout=(3, 10)` | `httpx.Timeout(10, connect=3)` | `aiohttp.ClientTimeout(total=15, sock_connect=3)` |

### Exceptions { #exceptions }

| What happened | `requests` | `httpx` | `aiohttp` |
|---|---|---|---|
| common ancestor | `RequestException` | `HTTPError` (network: `TransportError`) | `ClientError` |
| nobody at the address | `ConnectionError` | `ConnectError` | `ClientConnectorError` |
| could not connect in time | `ConnectTimeout` | `ConnectTimeout` | `ConnectionTimeoutError` |
| could not read in time | `ReadTimeout` | `ReadTimeout` | `SocketTimeoutError`; `total` — `TimeoutError` |
| TLS failure: certificate, protocol | `SSLError` | `ConnectError` | `ClientConnectorCertificateError`, `ClientConnectorSSLError` |
| 4xx/5xx after `raise_for_status()` | `HTTPError` | `HTTPStatusError` | `ClientResponseError` |
| body is not JSON | `JSONDecodeError` | `json.JSONDecodeError` | `ContentTypeError` (wrong `Content-Type`) |

On a `total` timeout `aiohttp` raises `asyncio.TimeoutError`. Since Python 3.11 it is the same class as `TimeoutError`; in 3.10 it is a separate one, so News Hub catches both (`except (aiohttp.ClientError, asyncio.TimeoutError)`).

### Redirects { #redirects-table }

| | `requests` | `httpx` | `aiohttp` |
|---|---|---|---|
| by default | follows the redirect | **does not follow**: returns `301`/`302` | follows |
| turn on / off | `allow_redirects=False` | `follow_redirects=True` | `allow_redirects=False` |
| limit | 30 (`Session.max_redirects`) | 20 (`max_redirects`) | 10 (`max_redirects=`) |
| chain | `response.history` | `response.history` | `resp.history` |

### Ways of testing { #testing-table }

| Way | What really runs | What does not | When |
|---|---|---|---|
| `httpx.MockTransport(handler)` | all the client code; the request can be checked | the network, byte decoding, timeouts | logic around the response: statuses, retries, exceptions (`handler` can raise `httpx.ConnectTimeout`) |
| `httpx.ASGITransport(app=...)` | the whole FastAPI application, in the same process | the network; you have to run `lifespan` yourself | tests of your own API ([step 5](../tutorials/05_api_testing/index.md)) |
| local server (`aiohttp.test_utils.TestServer`, uvicorn in a thread) | everything: connections, headers, bytes, timeouts | only someone else's site is replaced with your own | parsing, encodings, timeouts; this is how News Hub found a `UnicodeDecodeError` ([step 5](../tutorials/05_api_testing/fake_server.md)) |

## What's next { #next }

The page is downloaded; now you have to get the data out of it. First look at it the way the browser sees it: [Chrome DevTools Network Tab Explained for Web Scraping](browser_devtools.md): the inspector, the page source, the console and Network. Then [Python BeautifulSoup Tutorial: find_all and CSS Selectors](html_parsing.md): the tree, selectors, text and addresses on the real News Hub parser, and after that [Is Web Scraping Legal? robots.txt and Polite Scraping](scraping_responsibly.md).

You know how to call other people's APIs. The next question is what an API looks like when **you** are the one being called, when clients already use its first version, and it has flaws: [REST API Refactoring Example: Migrating from v1 to v2](legacy_case.md): what was wrong in the first version of the Meteo API, what the second one changed, and how to move the clients over without breaking anyone.

**Sources:** requests — [Quickstart](https://requests.readthedocs.io/en/latest/user/quickstart/), [Advanced Usage](https://requests.readthedocs.io/en/latest/user/advanced/) (Session Objects, Timeouts, Body Content Workflow); httpx — [QuickStart](https://www.python-httpx.org/quickstart/), [Clients](https://www.python-httpx.org/advanced/clients/), [Timeouts](https://www.python-httpx.org/advanced/timeouts/), [Resource Limits](https://www.python-httpx.org/advanced/resource-limits/), [Transports](https://www.python-httpx.org/advanced/transports/), [Async Support](https://www.python-httpx.org/async/), [Requests Compatibility](https://www.python-httpx.org/compatibility/); aiohttp — [Client Quickstart](https://docs.aiohttp.org/en/stable/client_quickstart.html), [Advanced Client Usage](https://docs.aiohttp.org/en/stable/client_advanced.html), [Testing](https://docs.aiohttp.org/en/stable/testing.html); [RFC 9110 — HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110) (§9.2 safe and idempotent methods, §15.4 redirection, §10.2.3 `Retry-After`); [MDN — Retry-After](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Retry-After); Python — [`asyncio.timeout`](https://docs.python.org/3/library/asyncio-task.html#asyncio.timeout), [`asyncio.Semaphore`](https://docs.python.org/3/library/asyncio-sync.html#asyncio.Semaphore).

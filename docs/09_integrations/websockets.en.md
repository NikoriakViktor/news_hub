---
title: "FastAPI WebSocket Example: Chat, Authentication, Redis"
description: "A FastAPI WebSocket example: a simple echo and a chat, authentication, the Origin check, broadcasting, several workers with Redis Pub/Sub, and tests."
---

# FastAPI WebSocket Example: Chat, Authentication, Redis

**In short.** A WebSocket is a connection that stays open, so the server can write to the client by itself, without a new request. In FastAPI it is declared with `@app.websocket("/ws")`: first `await websocket.accept()`, then `receive_text()` and `send_text()` in a loop. Several workers need Redis Pub/Sub.

> **What you will take away from this chapter.** You will see why a chat over ordinary HTTP makes the client ask the server again and again, and how WebSocket replaces those questions with one long connection into which the server writes on its own. We start with polling in plain Python, then the simplest WebSocket in FastAPI in ten lines. Then comes what breaks when the chat goes to production: a foreign site in the user's browser, a token in logs, permissions that change mid-conversation, a slow client and two workers that do not hear each other. Code: [`ws_basics_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/ws_basics_demo.py) (basics), [`ws_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/ws_app.py) (a chat of rooms), [`ws_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/ws_demo.py) (two real uvicorn servers), [`test_ws.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/test_ws.py). Versions: FastAPI 0.168.1, websockets 17.4, uvicorn 0.57. The program output is in Ukrainian, so the text around it explains what you see.

## Story: a chat about the news { #story }

Dmytro writes the News Hub backend. Olena and Taras ask for a chat: they live in different cities and want to discuss news in the room `newsroom` as soon as it appears. Taras, who is also building a mobile client, asks a simple question: "How will my app find out that Olena wrote something?"

In ordinary HTTP the client always starts the conversation: it sends a request, the server answers, and that is all. The server cannot "call" the client on its own.

??? question "Think: how will Olena find out about a new message from Taras if she has only HTTP?"
    In only one way: by asking the server herself, again and again: "Is there anything new?" This is called **polling**. Let us try and see what it costs.

## First, plain Python { #plain-python }

No framework and no network: the "server" is a list of messages, and `get_messages(after)` does what `GET /messages?after=N` would do. Olena asks every 0.3 seconds, and Taras writes 0.35 seconds after the start:

```python title="ws_basics_demo.py (plain Python)"
MESSAGES: list[str] = []          # the "server": a list of chat messages


def get_messages(after: int) -> list[str]:
    """What GET /messages?after=N would do: return everything that appeared after N."""
    return MESSAGES[after:]


async def olena_polls(interval: float, duration: float) -> None:
    requests = empty = 0
    seen = 0
    while time.perf_counter() - START < duration:
        requests += 1
        new = get_messages(seen)
        if new:
            seen += len(new)
            print(f"   t={time.perf_counter() - START:.2f} с  Олена побачила {new}")
        else:
            empty += 1
        await asyncio.sleep(interval)
    print(f"   запитів: {requests}, з них порожніх: {empty}")
```

```text
--- 1. простий Python: Олена питає сервер кожні 0.3 с упродовж 1.5 с
   t=0.35 с  Тарас надіслав повідомлення
   t=0.60 с  Олена побачила ['Тарас: Привіт']
   запитів: 5, з них порожніх: 4
```

In this output, Olena asks the server every 0.3 s for 1.5 s; at `t=0.35` Taras sends a message, at `t=0.60` Olena sees it; 5 requests, 4 of them empty.

??? question "Think: what hurts here? Look at two numbers: the delay and the number of empty requests."
    **Delay.** Taras wrote at 0.35 s, and Olena saw it at 0.60 s, when her turn to ask came. In the worst case the delay equals the whole interval.

    **Empty work.** Four requests out of five brought nothing. Each one means a connection, headers, authentication, a database query. Now multiply: a hundred readers in a chat, each asking every second, means a hundred requests per second, almost all empty.

    Shorten the interval, and the delay drops but there are even more empty requests. Lengthen it, and the opposite happens. Polling cannot win both.

## The problem { #problem }

Polling is a compromise that satisfies nobody:

1. **Lateness.** A message waits until the client asks. For a chat, a second is already noticeable.
2. **Empty requests.** Most answers are "nothing new", and the server spends resources on each.
3. **The server cannot go first.** Something happened on the server (a news item was collected, a member was removed), and there is no way to tell the client until it asks.

We need a channel into which **the server can write on its own** when something happens, without a new request from the client.

## The idea in simple words: HTTP versus WebSocket { #http-vs-ws }

HTTP is **exchanging letters**: the client sends a letter, the server answers, and the conversation is over. To get news you have to write a new letter.

WebSocket is a **phone call**: the client dials once, the server picks up, and from then on both talk when they have something to say, until someone hangs up.

Technically, the call starts as an ordinary HTTP `GET` request with the header `Upgrade: websocket`, meaning "let us switch to another protocol". This is the **handshake**. The server answers `101 Switching Protocols`, and from that moment the same TCP connection is no longer HTTP but a WebSocket channel. Data in it travels in **frames**: text, binary and control (ping, close).

```mermaid
sequenceDiagram
    participant O as Olena's browser
    participant S as server
    participant A as Taras's browser

    Note over O,S: HTTP: ask every second
    O->>S: GET /messages?after=41
    S-->>O: [] (nothing new)
    A->>S: POST /messages «Привіт»
    O->>S: GET /messages?after=41
    S-->>O: [42: «Привіт»] (late)

    Note over O,A: WebSocket: one connection, the server writes on its own
    O->>S: GET /ws/rooms/newsroom + Upgrade: websocket
    S-->>O: 101 Switching Protocols
    A->>S: {"text": "Привіт"}
    S-->>O: {"type": "message", "text": "Привіт"} (at once)
    S-->>A: {"type": "message", "text": "Привіт"}
```

(`Привіт` means "Hi".) Polling makes hundreds of empty requests and is still late. WebSocket keeps one connection per tab, and the server writes as soon as there is something to say. The price is thousands of open connections: a thread for each will not cope, you need an event loop (ASGI, uvicorn). If data flows only from the server, SSE is simpler: [comparison](../01_http_and_rest/api_styles.md#sse).

??? question "Think: if WebSocket is so convenient, why have ordinary HTTP endpoints at all? Why not do everything through it?"
    Because an HTTP request is short and independent: it is easy to cache, retry, balance between servers, protect with middleware and a rate limit. A long connection is state that the server has to keep for hours, and checks that have to be spread over time (the whole second half of this page is about that). Use WebSocket only where you really need messages both ways and without delay: chat, collaborative editing, games.

## How FastAPI solves it { #solution }

In FastAPI a WebSocket route is declared as simply as an HTTP route, only the decorator differs: `@app.websocket` instead of `@app.get`. The smallest possible example is an "echo": the server sends every message back.

```python title="ws_basics_demo.py (fragment)"
@app.websocket("/ws/echo")
async def echo(websocket: WebSocket) -> None:
    await websocket.accept()                                   # answer the handshake: "yes, switching"
    LOG.append("accept")
    try:
        while True:
            text = await websocket.receive_text()              # wait for the client's next message
            LOG.append(f"отримав {text!r}")
            await websocket.send_text(f"ехо: {text}")          # reply into the same connection
    except WebSocketDisconnect as error:                       # the client closed the connection
        LOG.append(f"клієнт пішов, код {error.code}")
```

Line by line:

- **`websocket: WebSocket`** is the connection object. FastAPI passes it by its type, like `Request` in an ordinary route.
- **`await websocket.accept()`**: the server "picks up the phone" and answers the handshake with `101`. Before `accept()` you can still refuse, which we will need for the `Origin` check [below](#origin).
- **`while True`**: the function lives as long as the connection does. An ordinary endpoint returns a response and ends; a WebSocket endpoint is a loop.
- **`receive_text()`** waits for the next frame from the client; `send_text()` writes into the same connection. There are also `receive_json()` / `send_json()`, the same with JSON.
- **`WebSocketDisconnect`** is the exception raised when the client closed the connection. It has a `code`, the **close code** (more on codes [below](#auth)).

FastAPI's `TestClient` can open a WebSocket without a server or a network, through the whole FastAPI/Starlette stack:

```python title="ws_basics_demo.py (fragment)"
client = TestClient(app)
with client.websocket_connect("/ws/echo") as ws:
    for text in ["привіт", "як справи?"]:
        ws.send_text(text)
        print(f"   надіслали {text!r:<14} → отримали {ws.receive_text()!r}")
print(f"   журнал сервера: {LOG}")
```

??? question "Think: the `with` block ended, so the client closed the connection. What will the last line of the server log be? And what will an ordinary `GET /ws/echo` answer?"
    ```text
    --- 2. найпростіший WebSocket: ехо
       надіслали 'привіт'       → отримали 'ехо: привіт'
       надіслали 'як справи?'   → отримали 'ехо: як справи?'
       журнал сервера: ['accept', "отримав 'привіт'", "отримав 'як справи?'", 'клієнт пішов, код 1000']
       звичайний GET на /ws/echo → 404
    ```

    The output shows the two messages (`привіт`, "hi", and `як справи?`, "how are you?") sent and echoed back, the server log ending with "the client left, code 1000", and `404` for an ordinary `GET`. Leaving `with` closed the connection with code `1000` ("normal closure"), `receive_text()` on the server raised `WebSocketDisconnect`, and the loop ended. An ordinary `GET` does not see a WebSocket route: `@app.websocket` registers the route only for WebSocket handshakes, so for HTTP it is `404`.

### The server writes on its own, parameters work as in HTTP { #server-push }

Now what HTTP cannot do: the client asks for nothing, and the server sends events. Path and query parameters work as in ordinary routes, with `Annotated` and validation:

```python title="ws_basics_demo.py (fragment)"
@app.websocket("/ws/rooms/{room}")
async def room_feed(websocket: WebSocket, room: str, limit: Annotated[int, Query(ge=1, le=10)] = 3) -> None:
    await websocket.accept()
    for number in range(1, limit + 1):                        # the client asks for nothing: the server writes on its own
        await websocket.send_json({"room": room, "event": number})
    await websocket.close(code=1000)                          # 1000: normal closure
```

??? question "Think: what will the client get for `?limit=2`? And for `?limit=99`, since there is no `422` in WebSocket?"
    ```text
    --- 3. сервер пише сам; шлях і Query перевіряються, як у HTTP
       отримали: {'room': 'newsroom', 'event': 1}
       отримали: {'room': 'newsroom', 'event': 2}
       далі: WebSocketDisconnect, код 1000
       limit=99 → WebSocketDisconnect, код 1008
    ```

    Two events without any request from the client, then a normal closure `1000`. And `limit=99` did not pass `le=10`: FastAPI checked the parameter **before** calling the function, as for HTTP, but it can no longer answer `422`. Instead it closes the connection with code `1008` ("policy violation").

Dependencies (`Depends`) work in WebSocket routes too; you raise errors there not with `HTTPException` but with `WebSocketException` and a close code. A chat example with a token in `Depends`, and why a naive broadcast in a loop fails on the first client that vanishes, are in [What Kinds of API There Are: WebSocket](../01_http_and_rest/api_styles.md#websocket).

## What breaks in production { #production }

The echo works. But Dmytro launches a real chat, and it turns out that the simplest example is silent about the main things:

- a connection lives for hours, and permissions change: a member was removed from the room, but their tab goes on reading and writing;
- any site open in a member's browser can connect to the chat on their behalf: the cookie travels along with the request;
- a token in the URL ends up in access logs;
- with two uvicorn workers, members on different processes do not hear each other;
- one slow client slows the broadcast for everyone;
- how to test all of this without a browser.

Next we take them one by one, from the connection to several processes.

## Mental model: the checks are spread over time { #mental-model }

An HTTP request is checked once. A WebSocket is **one handshake and then a long life**, so the checks are spread over time:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph H["1. handshake: GET + Upgrade"]
        direction LR
        h1{"Origin in the<br>allow list?"} -- no --> h2["close before accept<br>HTTP 403"]
    end
    subgraph A["2. first message, 5 s"]
        direction LR
        a1{"token<br>valid?"} -- no --> a2["close 4401"]
    end
    subgraph M["3. access to the room"]
        direction LR
        m1{"a member?"} -- no --> m2["close 4403"]
    end
    subgraph L["4. every message and every event"]
        direction LR
        l1{"still a member?"} -- no --> l2["close 4403"]
        l1 -- yes --> l3["Pydantic ChatIn"] --> l4["hub.publish"]
    end
    H -- yes --> A
    A -- yes --> M
    M -- yes --> L

    class h1,a1,m1,l1 decision
    class h2,a2,m2,l2 error
    class l3 step
    class l4 success
```

The code is [`examples/integrations/ws_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/ws_app.py): a chat of rooms in FastAPI. The demo [`ws_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/ws_demo.py) starts **real uvicorn servers** on `127.0.0.1` and connects with the `websockets` client; the tests are in [`test_ws.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/test_ws.py).

## The handshake and `Origin` { #origin }

Let us start with the first check. When a browser opens a WebSocket, it adds the **`Origin`** header to the handshake by itself: the address of the page the connection comes from (`https://news.example`).

??? question "Think: on the page `evil.example` a script runs `new WebSocket("wss://news.example/ws/…")`. For `fetch` the browser would apply CORS. And here?"
    WebSocket **is not subject to CORS**: the browser lets the page `evil.example` open a connection to another site, and the `news.example` session cookie travels with the handshake. If the server authenticates by cookie, a foreign site reads the chat on behalf of the user. This is **Cross-Site WebSocket Hijacking** (CSWSH). The browser sets the `Origin` header itself, and a page cannot forge it. So the server has to check it.

```python title="ws_app.py (fragment)"
ALLOWED_ORIGINS = frozenset({"https://news.example", "http://localhost:8000", "http://127.0.0.1:8000"})


@app.websocket("/ws/rooms/{room}")
async def room_ws(websocket: WebSocket, room: str) -> None:
    # 1. From where. The browser always sets the page's Origin, and the page cannot forge it.
    origin = websocket.headers.get("origin")
    if origin not in ALLOWED_ORIGINS:
        logger.warning("відхилено Origin %r", origin)
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)   # before accept → HTTP 403
        return
    await websocket.accept()
```

The demo connects to a real uvicorn with three different `Origin` values:

```text
--- 1. рукостискання: Upgrade → 101; чужий Origin → 403 ще до WebSocket
   https://news.example                 101 Switching Protocols, Upgrade: websocket
   перше повідомлення від сервера       {'type': 'hello', 'user': 'olena', 'room': 'newsroom'}
   https://evil.example                 HTTP 403
   https://news.example.evil.com        HTTP 403
```

In this output, the good origin gets `101 Switching Protocols` and a first message from the server, and the two foreign ones get `HTTP 403` before any WebSocket exists.

??? question "Think: why does the code say `origin not in ALLOWED_ORIGINS`, and not the shorter `origin.startswith("https://news.example")`?"
    Look at the last line of the output: `https://news.example.evil.com` **starts** with `https://news.example`, but it is a subdomain of the foreign domain `evil.com`, which an attacker can buy. `startswith` would let it through; an exact match against a set does not.

Rules for `Origin`:

- **An exact match against an allow list**, not `startswith` or `in`: `https://news.example.evil.com` starts with `https://news.example`. It is the same mistake as `endswith` for domains in [step 5](../tutorials/05_api_testing/index.md).
- **No `Origin` is a refusal too** (the test with `None`). A browser always sends it; its absence means a non-browser client.
- **`Origin` protects the browser, it is not authentication.** A script on `websockets` can send any `Origin` (the demo does exactly that). It protects the user from a foreign page, not the server from an attacker: that is the token's job.
- **`close()` before `accept()`**: uvicorn answers the handshake with `403`, and the connection never opens. The browser does not see the HTTP code: for `onclose` it is `1006`, like a network drop.

## Authentication { #auth }

`Origin` says **where** the connection came from. Now, **who** it is. In an HTTP request the token goes in the `Authorization` header. But the browser's `WebSocket` cannot set an `Authorization` header. The options:

| How | Pros | Cons |
|---|---|---|
| session cookie | nothing to do on the client | needs an `Origin` check (CSWSH) |
| token in the query (`?token=…`) | simple; an example is in [What Kinds of API There Are](../01_http_and_rest/api_styles.md#websocket) | the URL is written to nginx and uvicorn access logs |
| a short one-time ticket in the query | a token in the log is worth nothing any more | a separate endpoint to issue the ticket |
| **the first message** | the token is neither in the URL nor in the log | the connection is open before the check, so you need a timeout |

??? question "Think: "the first message" means the server has already called `accept()` and is waiting. What if the client sends nothing?"
    Then the connection hangs open without authentication and holds server resources. A thousand such "silent ones", and the server is busy with empty connections. So waiting for the first message is limited with a **timeout**: `asyncio.wait_for(…, 5)`, five seconds, and the connection is closed.

`ws_app.py` takes the first message with a timeout:

```python title="ws_app.py (fragment)"
# 2. Who. The token is the first message, not in the URL: addresses are written to access logs.
try:
    first = await asyncio.wait_for(websocket.receive_json(), AUTH_TIMEOUT)
    user = TOKENS[first["token"]]
except (asyncio.TimeoutError, KeyError, TypeError, ValueError):
    await websocket.close(code=CLOSE_UNAUTHORIZED, reason="unauthorized")
    return
# 3. Is this room allowed.
if not is_member(room, user):
    await websocket.close(code=CLOSE_FORBIDDEN, reason="not a member")
    return
```

```text
   чужий токен                          закрито: 4401 unauthorized
   bob не в кімнаті                     закрито: 4403 not a member
```

The output shows a wrong token closed with `4401 unauthorized`, and `bob`, who is not in the room, closed with `4403 not a member`.

**Close codes.** After the handshake a WebSocket has no HTTP status any more; instead there is a Close frame with a numeric code and a reason. `1000`–`2999` are defined by the protocol (`1000` normal, `1008` policy violation, `1006` a drop without a Close frame); `4000`–`4999` are for the application ([RFC 6455, §7.4.2](https://www.rfc-editor.org/rfc/rfc6455#section-7.4.2)). Here `4401` and `4403` repeat the HTTP codes, so that the client can tell "wrong token" from "no access". The client uses them to decide whether to reconnect:

| Code | What the client should do |
|---|---|
| `1000`, `1001` | nothing: closed on purpose |
| `4000`–`4999` | **do not** reconnect: the application refused; show the reason |
| `1006` and others | reconnect with backoff and jitter, limit the number of attempts |

??? question "Think: Taras's mobile client reconnects a second after any closure. What will happen to a user who is not let into a room (`4403`)?"
    Without telling the codes apart, a refused client reconnects forever, and every attempt goes through the handshake, authentication and a refusal. So `4000`–`4999` means "do not retry", and `1006` (a network drop) means "retry with a pause". **Backoff** is a pause that grows with every attempt; **jitter** is a random part of the pause, so that a thousand clients do not come back at the same instant. The same mechanisms are used for LLM retries ([LLM Errors: Timeouts and Retries](llm_reliability.md#retry)).

## Permissions on every message { #per-message }

A check at connection time says that the user **was** a member. An hour later they may be removed, and the tab is still open.

??? question "Think: Taras was removed from the room with an HTTP `DELETE` request. His tab is open. What can he still do: write, read, or both?"
    If permissions are checked only at connection time, both, for hours. So two separate things are needed: a check on every incoming message (so that he cannot **write**) and a "removed" event (so that he cannot **read**).

```python title="ws_app.py (fragment)"
async def pump() -> None:
    """Hub → this socket. The event "I was removed" closes the connection without waiting for my message."""
    async for event in events:
        if event["type"] == "member.removed" and event["user"] == user:
            await websocket.close(code=CLOSE_FORBIDDEN, reason="removed")
            return
        await websocket.send_json(event)

...
while True:
    raw = await websocket.receive_text()
    # 4. Permissions on EVERY message: the connection lives for hours, and membership changes.
    if not is_member(room, user):
        await websocket.close(code=CLOSE_FORBIDDEN, reason="not a member")
        return
```

1. **A check on every incoming message**: the removed member cannot write.
2. **A "removed" event from whoever changed the permissions**: the removed member stops **reading** at once, not when they write something. The HTTP endpoint that removes a member publishes an event into the same hub:

```python title="ws_app.py (fragment)"
@app.delete("/rooms/{room}/members/{user}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(room: str, user: str) -> None:
    """HTTP changes permissions, and open WebSockets learn about it at once, through the same hub."""
    if not is_member(room, user):
        raise HTTPException(404, "немає такого учасника")
    app.state.members[room].discard(user)
    await hub.publish(room, {"type": "member.removed", "user": user})
```

Notice the structure: every connection has **two** concurrent jobs. The `while True` loop reads what the client writes. The task `pump()` (created with `asyncio.create_task`) reads events from the hub (about the hub [below](#hub)) and forwards them to the client. That is why the "removed" event closes the connection even if the client is silent.

If the permissions are stored in a database, publish the event **after COMMIT**: otherwise a connection that receives the event may reread the database and see the old membership.

### Every message goes through a model { #validation }

Messages from a WebSocket are input data from the client just like the body of a `POST`. And they are checked the same way, with a Pydantic model:

```python title="ws_app.py (fragment)"
class ChatIn(BaseModel):
    """Every incoming message goes through Pydantic, like a POST body."""
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=500)
```

??? question "Think: the client sent `{"text": "привіт", "admin": true}`. Close the connection or answer with an error?"
    Answer with an error into the same socket. The test `test_invalid_message_is_an_error_not_a_disconnect` (it passes, see [the test run](#tests)) checks exactly this:

    ```python title="test_ws.py (fragment)"
    olena.send_text('{"text": "привіт", "admin": true}')   # one error: Pydantic may change the order of several
    assert olena.receive_json() == {"type": "error", "detail": "extra_forbidden"}
    olena.send_text('{"text": ""}')
    assert olena.receive_json() == {"type": "error", "detail": "string_too_short"}
    ```

An invalid message gets the reply `{"type": "error", …}` into the same socket, not a dropped connection: one mistake by a client must not throw them out of the chat. The server limits the frame size too: uvicorn accepts messages up to `--ws-max-size` bytes, 16 MiB by default. That is too much for a chat, and `max_length` in the model takes effect only after the 16 MiB have been read into memory.

## Broadcasting: the hub { #hub }

Olena wrote, and the message has to reach everyone in the room. The route should not know how messages reach other connections. Between them is a **hub** (a junction where roads meet) with two operations: `publish`, "announce an event in the room", and `subscribe`, "listen to the room".

An analogy is a radio station: the host speaks into the microphone (`publish`), and every listener has their own receiver (`subscribe`). The host does not walk from flat to flat.

```python title="ws_app.py (fragment)"
class Hub(Protocol):
    async def publish(self, room: str, event: dict[str, Any]) -> None: ...

    def subscribe(self, room: str) -> contextlib.AbstractAsyncContextManager[AsyncIterator[dict[str, Any]]]: ...


class MemoryHub:
    """A queue per connection, in the memory of ONE process. A second worker knows nothing about these queues."""

    async def publish(self, room: str, event: dict[str, Any]) -> None:
        for queue in list(self.rooms[room]):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:                     # a slow client does not stop delivery to the others
                logger.warning("кімната %s: черга клієнта повна, подію пропущено", room)
```

`Hub` is a `Protocol`: a description of "what a hub can do", without an implementation. `MemoryHub` is one implementation (in memory), `RedisHub` is the second ([below](#workers)). The route works with either.

??? question "Think: there are two clients in a room. The first one's queue is full to the brim (100 events): they are on slow mobile internet. What happens to a new event for the second?"
    It gets there. `put_nowait` on a full queue raises `QueueFull`, `publish` catches it for **this** client, writes a warning to the log and goes on to the next queue. The test `test_full_queue_of_one_client_does_not_stop_broadcast` fills one queue and checks the sizes after `publish`: `[1, 100]`, the fast client got the event, the full one stayed full.

Step by step, with the same data as in the test:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph P1["1. publish to room r"]
        direction LR
        a1["queues of room r:<br>slow (100), fast (0)"]
    end
    subgraph P2["2. the slow queue"]
        direction LR
        b1{"put_nowait:<br>queue full?"} -- yes --> b2["QueueFull → log,<br>the event is skipped"]
    end
    subgraph P3["3. the fast queue"]
        direction LR
        c1{"put_nowait:<br>queue full?"} -- no --> c2["the event is queued"]
    end
    subgraph P4["4. the result"]
        direction LR
        d1["queue sizes<br>[1, 100]"]
    end
    P1 --> P2 --> P3 --> P4

    class a1 step
    class b1,c1 decision
    class b2 warning
    class c2,d1 success
```

Why this is better than a `ConnectionManager` with a list of sockets:

- **The broadcast does not write into sockets itself.** Every connection has its own queue and its own `pump()` task that reads from it. A vanished client does not raise an exception into the delivery to others: the problem of the naive `broadcast` from [What Kinds of API There Are](../01_http_and_rest/api_styles.md#websocket) disappears by construction.
- **A slow client does not slow down the others.** The queue is bounded (`maxsize=100`); when it is full, the event is skipped for that client and the rest get it (the test `test_full_queue_of_one_client_does_not_stop_broadcast`). The alternative is to close such a client: let it reconnect and read the history from the database.
- **Unsubscribing is guaranteed.** `subscribe` is a context manager (`async with`): the queue leaves the room in `finally`, however the connection ended.

## Several workers: Redis Pub/Sub { #workers }

In production uvicorn is started with several **workers**: `uvicorn --workers 2` means two processes, each with its own memory and its own `MemoryHub`. The demo starts two uvicorn servers on different ports in one process (a shared dictionary of members plays the role of the database), with Olena on worker A and Taras on worker B.

??? question "Think: Olena on worker A writes `привіт` ("hi"). Taras is on worker B. The hub is `MemoryHub`, one per worker. Will Taras hear it? And what if `DELETE taras` then arrives at worker A?"
    ```text
    --- 2. два воркери, MemoryHub у кожного свій
       olena (A) отримала                   {'type': 'message', 'user': 'olena', 'text': 'привіт з воркера A'}
       taras (B) отримав                    нічого за 1.5 с
       DELETE taras на воркері A            204
       з'єднання taras на воркері B         нічого за 1.5 с
       taras пише після вилучення           закрито: 4403 not a member
    ```

    No. The output shows that Olena got her message, Taras received nothing in 1.5 s and nothing after the `DELETE`, and his next message was closed with `4403`. The event went into the queues of worker A, while Taras's queue is in the memory of worker B. The "removed" event did not arrive either. But the check on every message worked: the permissions are in the shared "database", so Taras could no longer write.

We need a place that **all** processes see. That is Redis with its **Pub/Sub** mechanism (publish/subscribe): a process sends a message into a **channel** (`PUBLISH chat:newsroom …`), and Redis forwards it to everyone subscribed to that channel, in any process.

```python title="ws_app.py (fragment)"
class RedisHub:
    """Redis Pub/Sub: subscribers in all processes see PUBLISH chat:<room>. JSON only: Python objects will not pass."""

    async def publish(self, room: str, event: dict[str, Any]) -> None:
        await self.redis.publish(f"chat:{room}", json.dumps(event, ensure_ascii=False))

    @contextlib.asynccontextmanager
    async def subscribe(self, room: str) -> AsyncIterator[AsyncIterator[dict[str, Any]]]:
        pubsub = self.redis.pubsub()
        await pubsub.subscribe(f"chat:{room}")
        ...
```

The same scenario with `RedisHub`:

```text
--- 3. два воркери, RedisHub (справжній Redis redis://127.0.0.1:16399/0)
   olena (A) отримала                   {'type': 'message', 'user': 'olena', 'text': 'привіт з воркера A'}
   taras (B) отримав                    {'type': 'message', 'user': 'olena', 'text': 'привіт з воркера A'}
   DELETE taras на воркері A            204
   з'єднання taras на воркері B         закрито: 4403 removed
   taras пише після вилучення           ConnectionClosedError
```

(This block is a run with `REDIS_URL` and Redis 7 in a container; without `REDIS_URL` the demo uses fakeredis, and the result is the same.)

- **`MemoryHub`**: Taras did not hear Olena, and the "removed" event did not reach him. But the check on every message worked: the permissions are in the shared "database", so Taras could no longer write. Checking permissions and delivering events are **different** mechanisms, and you need both.
- **`RedisHub`**: subscribers in all processes see `PUBLISH chat:newsroom`: the message arrived, and Taras's connection was closed right after the `DELETE` on the other worker.

The route did not change by a single line: only the `Hub` implementation passed into `create_app` changed. This is why the hub is behind an interface.

What is worth knowing about Pub/Sub:

| Property | Consequence |
|---|---|
| "fire and forget": a message reaches only those subscribed **now** | a client that was reconnecting missed messages → history comes from the database by the `id` of the last one received |
| order holds within one channel | a channel per room, not one for everyone |
| a channel carries only bytes | events are JSON; no ORM objects (a test on `MemoryHub` will not catch this, so run the tests with Redis too) |
| a subscription is a separate Redis connection for every `pubsub()` | a thousand WebSockets means a thousand subscriptions; for large numbers, use one subscription per process and distribute into queues inside |

If you need guaranteed delivery and "read what you missed", use Redis Streams (`XADD`/`XREAD` with ids) instead of Pub/Sub.

## Testing WebSocket { #tests }

`TestClient.websocket_connect` goes through the whole FastAPI/Starlette stack without a server or a network: you have already seen it in the [echo example](#solution). The chat tests:

```python title="test_ws.py (fragment)"
@pytest.mark.parametrize("origin", ["https://evil.example", "https://news.example.evil.com", None])
def test_foreign_origin_is_rejected_before_accept(client: TestClient, origin: str | None) -> None:
    headers = {"origin": origin} if origin else {}
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect("/ws/rooms/newsroom", headers=headers):
            pass
    assert error.value.code == 1008


def test_removed_member_is_disconnected_at_once(client: TestClient) -> None:
    olena, taras = join(client, "t-olena"), join(client, "t-taras")
    olena.receive_json()
    taras.receive_json()
    assert client.delete("/rooms/newsroom/members/taras").status_code == 204
    with pytest.raises(WebSocketDisconnect) as error:
        taras.receive_json()
    assert error.value.code == CLOSE_FORBIDDEN
    assert olena.receive_json() == {"type": "member.removed", "user": "taras"}     # the others learn who left
```

```text
test_ws.py::test_foreign_origin_is_rejected_before_accept[https://evil.example] PASSED [ 11%]
test_ws.py::test_foreign_origin_is_rejected_before_accept[https://news.example.evil.com] PASSED [ 22%]
test_ws.py::test_foreign_origin_is_rejected_before_accept[None] PASSED   [ 33%]
test_ws.py::test_bad_token_closes_with_4401 PASSED                       [ 44%]
test_ws.py::test_non_member_closes_with_4403 PASSED                      [ 55%]
test_ws.py::test_message_reaches_every_member PASSED                     [ 66%]
test_ws.py::test_invalid_message_is_an_error_not_a_disconnect PASSED     [ 77%]
test_ws.py::test_removed_member_is_disconnected_at_once PASSED           [ 88%]
test_ws.py::test_full_queue_of_one_client_does_not_stop_broadcast PASSED [100%]
============================== 9 passed in 0.42s ===============================
```

??? question "Think: the test of the `Origin` refusal expects code `1008`, while the uvicorn demo showed `HTTP 403`. Which one is right?"
    Both. The server called `close(1008)` **before** `accept()`. `TestClient` passes this to the test as `WebSocketDisconnect` with the code from `close()`, `1008`. A real uvicorn answers the handshake of the same refusal with HTTP `403`, as in the demo. And the browser sees only `1006` in `onclose`.

- **Several clients in one test**: two `websocket_connect` calls with one `TestClient`.
- **A refusal before `accept`** in `TestClient` is a `WebSocketDisconnect` with the code from `close()` (`1008`); a real uvicorn answers the same refusal with HTTP `403`, as in the demo.
- **What `TestClient` does not check:** several processes, a proxy, a real network. For that there is `ws_demo.py` with two uvicorn servers, and `REDIS_URL` for Redis.
- **`receive_json()` without a reply waits forever.** Checking that "nothing arrived" is hard with `TestClient`; in the `websockets` demo it is `asyncio.wait_for(ws.recv(), timeout)`.

## In News Hub { #news-hub }

News Hub has no WebSocket, and this is a deliberate decision: news appears once per collection, and it is enough for a client to ask for the feed ([What Kinds of API There Are: in News Hub](../01_http_and_rest/api_styles.md#news-hub)). If a "live" feed appeared, News Hub would take **SSE**: data flows only from the server. What from this page would be needed there too:

| Idea | News Hub already has | For a "live" feed |
|---|---|---|
| an event after COMMIT | invalidation of the `news:version` cache after COMMIT ([step 4](../tutorials/04_middleware_redis/index.md)) | `PUBLISH news` after collection |
| Redis between processes | the rate limit and the breaker in Redis are shared by workers | Pub/Sub for events |
| notifying only about new items | `RETURNING` of the inserted rows for the Telegram broadcast ([step 9](../tutorials/09_telegram_bot/subscriptions_notify.md#when)) | the same rows become an event in the feed |
| an `Origin` check | CORS for browser requests ([FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md)) | `Origin` at connection time |

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| cookie authentication without an `Origin` check | a foreign site reads the chat on behalf of the user | an `Origin` allow list, exact match |
| `origin.startswith(ALLOWED)` | `news.example.evil.com` gets through | exact match against a set |
| permissions only at connection time | a removed member reads and writes for hours | a check on every message + a "removed" event |
| a long-lived token in the query | the token is in access logs | the first message or a short-lived ticket |
| waiting for the first message without a timeout | open unauthenticated connections hold resources | `asyncio.wait_for(…, 5)` |
| the broadcast writes into all sockets in one loop | a vanished or slow client stops delivery | a queue per connection, bounded size |
| `MemoryHub` with `--workers 2` | clients of different processes do not hear each other | Redis Pub/Sub |
| a permission change event before COMMIT | the connection sees old permissions in the database | publish after COMMIT |
| an ORM object in an event | works in memory, breaks with Redis | only JSON-compatible values |
| the client reconnects on `4403` | endless attempts | `4000`–`4999`: do not reconnect |
| an invalid message → `close()` | one mistake throws the user out of the chat | `{"type": "error"}` into the same socket |

## Debugging { #debugging }

- **DevTools → Network → WS → Messages**: frames in both directions and the close code.
- **`403` on the handshake?** Look at the server log: `відхилено Origin '…'` ("Origin rejected"). Locally, a page from `http://localhost:5173` is a different `Origin` from `http://localhost:8000`.
- **`1006` in the browser**: the connection did not open or dropped without a Close frame: a refused handshake, a proxy without `Upgrade`, an idle timeout on a proxy.
- **`404` on `/ws/...`**: an ordinary `GET` (an address in the browser, `curl` without `Upgrade`) does not see a WebSocket route, as in the [echo example](#solution). Connect with a WebSocket client.
- **Behind nginx**: `proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade";` ([What Kinds of API There Are: debugging](../01_http_and_rest/api_styles.md#debugging)) and a `proxy_read_timeout` longer than the ping interval (in uvicorn `--ws-ping-interval` is 20 s by default).
- **Messages do not reach another worker?** `redis-cli PUBSUB CHANNELS 'chat:*'` and `PUBSUB NUMSUB chat:newsroom` show how many subscribers Redis sees; `redis-cli SUBSCRIBE chat:newsroom` shows what is published.

## Security { #security }

- **The order of checks:** where from (`Origin`) → who (token) → may they be here (room) → may they still (every message, the removal event) → what another client sees (escaping on the browser side: `<b>` in a text is text, not a tag).
- **Resource limits:** message size (`--ws-max-size`, `max_length`), number of connections per user, an authentication timeout, closing inactive ones.
- **A rate limit per message**: WebSocket bypasses an HTTP middleware rate limit: after the handshake there are no more requests, only frames.
- **`wss://`** in production: without TLS, a token in the first message is as visible on the network as one in the URL.

## Check yourself { #questions }

1. Why is a WebSocket with cookie authentication vulnerable to a foreign site, and how does the `Origin` check close this?
2. Why does `Origin` not replace a token?
3. What does the client get if the server called `close()` before `accept()`: a real uvicorn, `TestClient`, a browser?
4. Why check permissions on every message if they were checked at connection time? And why is that alone not enough?
5. What is wrong with a broadcast that writes into all sockets in one loop, and what does a queue per connection change?
6. What will clients on two workers see with `MemoryHub` and with `RedisHub`?
7. Why should a client not reconnect after code `4403`, but should after `1006`?
8. What does Pub/Sub not guarantee, and how does a client catch up on what it missed?

??? success "Answers"

    1. The browser sends the cookie to our site from any page, and CORS does not apply to WebSocket: a foreign page opens a connection on behalf of the user. The browser sets `Origin`, a page cannot forge it; the server lets in only its own addresses.
    2. A non-browser client sends any `Origin`. It protects the user from a foreign page, not the server from an attacker.
    3. uvicorn: HTTP `403` to the handshake; `TestClient`: `WebSocketDisconnect` with the code from `close()` (`1008`); the browser: `onclose` with `1006`.
    4. A connection lives for hours, and permissions change. But a per-message check does not stop **reading**: that needs a "removed" event that closes the connection.
    5. A vanished client raises an exception and stops delivery to the rest, a slow one slows everyone down. With queues, the broadcast only puts the event into the queues and every connection writes by itself; a full queue means a skip for that client only.
    6. `MemoryHub`: only the clients of its own process; the "removed" event does not reach the other worker. `RedisHub`: all clients of the room in all processes.
    7. `4000`–`4999` is a refusal by the application: a retry gets the same refusal. `1006` is a drop, the network may have recovered; retry with backoff and jitter.
    8. Delivery to those not subscribed at the moment of `PUBLISH`. After reconnecting, the client asks the database for history after the `id` of the last message received (or uses Redis Streams).

## What's next { #next }

[LLM API in Python: Messages and Structured JSON Output](llm_api.md) is the next external system: your application calls a language model itself and checks what it answered. How to run several workers and Redis side by side is in [Part X. Docker and CI/CD](../10_docker_and_ci/README.md).

**Sources:** FastAPI: [WebSockets](https://fastapi.tiangolo.com/advanced/websockets/), [Testing WebSockets](https://fastapi.tiangolo.com/advanced/testing-websockets/); [Starlette: WebSockets](https://starlette.dev/websockets/); [uvicorn: Settings](https://uvicorn.dev/settings/); [websockets: asyncio client](https://websockets.readthedocs.io/en/stable/reference/asyncio/client.html); [RFC 6455: The WebSocket Protocol](https://www.rfc-editor.org/rfc/rfc6455) (§10.2 Origin, §7.4 close codes); [OWASP WebSocket Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/WebSocket_Security_Cheat_Sheet.html); Redis: [Pub/Sub](https://redis.io/docs/latest/develop/interact/pubsub/), [Streams](https://redis.io/docs/latest/develop/data-types/streams/).

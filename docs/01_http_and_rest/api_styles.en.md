---
title: "Types of APIs: REST vs GraphQL vs gRPC vs WebSocket"
description: "Types of APIs on the same data: REST, GraphQL, gRPC, WebSocket, SSE and webhooks, how they differ, when to choose each one and the traps of each."
---

# Types of APIs: REST vs GraphQL vs gRPC vs WebSocket

**In short.** Take REST for ordinary requests. GraphQL is convenient when clients want different sets of fields, gRPC for fast exchange between services. If the server has to send data by itself, choose SSE, for a two-way conversation choose WebSocket, and to tell another server about an event use a webhook.

> **What you will take away from this chapter.** You will see six API styles on the same data and understand which problem each one solves and where it loses. You will learn to choose a style by two questions: who starts the conversation and how many messages it has. And you will know the traps of WebSocket, SSE and webhooks that people run into in their very first project.

## Story: four requests in a week { #problem }

Dmytro maintains Meteo API, a service with observations from weather stations. It is built in the REST style: an address for every resource, `GET` for reading, JSON in the response. In one week four requests come to him.

1. **Taras, the mobile app.** "On one screen I need the station name and a few of the latest temperatures. Right now I make two requests and get twelve fields each, but show three. On mobile internet this is slow".
2. **The forecasting team.** "Our service calls yours a thousand times per second. Parsing JSON is expensive, and it is easy to make a mistake in a field name".
3. **The duty forecaster.** "I want new observations to appear on the dashboard by themselves. Right now the page asks the server every minute "is there anything new?", and almost always the answer is no".
4. **A partner.** "Notify our server when a new observation arrives. We do not want to poll you around the clock".

REST is not the only way to hand out data. Every other API style solves one of these problems, and loses in others. To choose, you need to see them side by side on the same data. At the end of the chapter you will pick a style for each request yourself; [the solution](#solution) comes later.

## Idea: six ways to talk { #idea }

Let's forget about code for a minute. People also communicate in different ways, depending on the task.

??? question "Think: how do a letter to a government office, a phone call, the radio and a courier who brings a parcel to you differ? Who starts in each case, and how many messages does the conversation have?"
    - **A letter to an office with a request form.** You ask, you get one answer. The office decides the format of the answer. This is **REST**.
    - **An order in a restaurant from a menu.** You list exactly what you want and get exactly that, on one tray. This is **GraphQL**.
    - **An internal phone line between departments with a table of codes.** Fast, short, everyone knows the codes by heart. An outsider cannot call on this line. This is **gRPC**.
    - **A phone call.** The line is open, and both sides speak when they want. This is **WebSocket**.
    - **The radio.** You tune to a station once, then the station talks by itself and you only listen. This is **SSE**.
    - **A courier.** You left your address in advance. When the parcel is ready, the courier comes to you. This is a **webhook**.

    Notice what separates these ways: **who starts** the conversation and **how many messages** it has. These two questions are what choose the API style.

## Step 1. The two questions that choose the style { #mental-model }

The main question is **who starts the conversation and how many messages it has**. Let's unfold it into a decision tree:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;

    Q1{"Who starts?"} -->|the client| Q2{"How many answers?"}
    Q1 -->|"the server, when an event happens"| Q3{"Does the client keep a connection?"}
    Q2 -->|one| Q4{"Who is the client?"}
    Q2 -->|"a stream from the server"| SSE["SSE"]
    Q2 -->|"a stream both ways"| WS["WebSocket"]
    Q4 -->|"anyone, a public API"| REST["REST"]
    Q4 -->|"a frontend with different screens"| GQL["GraphQL"]
    Q4 -->|"your own service, speed matters"| GRPC["gRPC"]
    Q3 -->|"yes: a browser"| SSE
    Q3 -->|"no: another server"| WH["webhook"]

    class Q1,Q2,Q3,Q4 decision
    class SSE,WS,REST,GQL,GRPC,WH success
```

Let's walk through the tree in words:

- **The client asks and waits for one answer.** This is REST, GraphQL or gRPC. You choose between them by **who the client is**. Anyone on the internet means REST, because everything understands it. A frontend with many different screens means GraphQL, because each screen describes what it needs. Your own internal service, where speed matters, means gRPC.
- **The client asks once, and then the server sends a stream.** If the stream goes only from the server, SSE. If both sides send whenever they like, WebSocket.
- **The server starts, when an event happens.** If the client is a browser that keeps a connection open, SSE. If the client is another server that does not keep a connection, the server goes to it itself: a webhook.

Now the same picture in a table. A few words in it are worth explaining:

- **Transport** is what physically carries the data: ordinary HTTP with JSON, a binary format or a permanent connection.
- **Contract** is a description of which requests exist and what they return. For REST it is OpenAPI (FastAPI builds `/docs` from it).
- **protobuf** is a compact binary data format in which the type and number of every field are known in advance.

| Style | Transport | Who starts | Contract | Support in FastAPI 0.166 |
|---|---|---|---|---|
| REST | HTTP, JSON | client | OpenAPI | the main purpose |
| GraphQL | one `POST /graphql`, JSON | client | GraphQL schema | none; the Strawberry library (`GraphQLRouter`) |
| gRPC | HTTP/2, binary protobuf | client; streams both ways | a `.proto` file | none; a separate `grpcio` server |
| WebSocket | one TCP connection after `Upgrade` | anyone, any time | no standard one | `@app.websocket`, from Starlette |
| SSE | an ordinary HTTP response `text/event-stream` | server, after one request | no standard one | `EventSourceResponse` from `fastapi.sse` (since 0.135) |
| webhook | an ordinary `POST` from the server | server, to the client's address | an agreement; in OpenAPI, `webhooks` | `app.webhooks` (description only) |

## Step 2. The same data in different styles { #same-data }

Comparing styles on different tasks is unfair. So [`examples/meteo_api`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/meteo_api) serves the same weather station observations in every style: REST is in `app.py`, the rest in `api_types.py` and `grpc_meteo.py`. The script [`api_styles_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/api_styles_demo.py) takes the same observation of station 34504 (Dnipro) in every way.

Before you look at the result, try to predict it.

??? question "Think: REST returns the whole observation, and GraphQL only the fields the client asked for. Which of them will send more bytes? And how does GraphQL report an error in a query if all its requests go to one address?"
    Running `python api_styles_demo.py`:

    ```text
    --- REST GET /api/v1/stations/34504/observations → 200, 371 байтів
    {"station": "34504", "time": "2024-09-02T18:00Z", "temperature": 25.1, "dew_point": 12.9, "relative_humidity": 47, "wind_dir": 110, "wind_speed": 6, "pressure": 998.9, "sea_level_pressure": 1015.1, "max_temperature": 33.0, "min_temperature": null, "telegram": "AAXX 02181 34504 32975 51106 10251 20129 39989 40151 52027 80001 333 10330="}
    --- REST ?fields=time,temperature → 103 байтів
    {"time": "2024-09-02T18:00Z", "temperature": 25.1}
    --- GraphQL POST /graphql → 200, 133 байтів
    {"data": {"station": {"name": "Дніпро", "observations": [{"time": "2024-09-02T18:00Z", "temperature": 25.1}]}}}
    --- GraphQL неіснуюче поле → 200
    Cannot query field 'altitude' on type 'Station'.
    --- WebSocket /ws/observations
    [{"time": "2024-09-02T18:00Z", "temperature": 25.1}, {"done": true}]
    --- WebSocket невідома станція
    {'error': 'станцію 00000 не знайдено'} → закрито з кодом 1008
    --- SSE GET /events/observations → text/event-stream; charset=utf-8
    event: observation
    data: {"time": "2024-09-02T18:00Z", "temperature": 25.1}

    event: done
    data: {}
    --- webhook → {'delivered': 1, 'subscribers': 1}
    одержувач отримав {'event': 'observation.created', 'station': '34504', 'time': '2024-09-02T18:00Z', 'temperature': 25.1}, підпис вірний: True
    --- gRPC GetLatest → 44 байтів protobuf
    station: "34504", time: "2024-09-02T18:00Z", temperature: 25.1, pressure: 998.9
    --- gRPC невідома станція
    StatusCode.NOT_FOUND станцію 00000 не знайдено
    ```

    The Ukrainian words in the output: `байтів` is "bytes", `Дніпро` is "Dnipro", `неіснуюче поле` is "non-existent field", `невідома станція` is "unknown station", `станцію 00000 не знайдено` is "station 00000 not found", `закрито з кодом` is "closed with code", `одержувач отримав` is "the receiver got", `підпис вірний` is "the signature is valid".

    REST sent 371 bytes, GraphQL 133, although GraphQL also added the station name. And the GraphQL error came with the code **`200`**.

What we can see from this:

- **REST** returns everything the server decided on (371 bytes). `?fields=` makes the response smaller, but only down to the fields the server has provided for, and only for one resource.
- **GraphQL** gave the station name and nested observations in one request. The client described the shape of the response. The error in the query came with the code **`200`** and an `errors` list in the body. Monitoring that counts only `4xx`/`5xx` codes will not see it.
- **WebSocket**: the client sent `{"subscribe": "34504"}`, and from then on the server sends by itself. An error shows in the close code (`1008` means a policy violation), not in an HTTP code.
- **SSE** is an ordinary `GET`, but the response does not end: the server keeps appending `event:`/`data:` events, separated by an empty line.
- **Webhook**: the server started the conversation: it made a `POST` to the receiver's address and signed the body with HMAC. The receiver checked the signature.
- **gRPC** is 44 bytes of binary protobuf instead of JSON. The method is called like a function (`stub.GetLatest(...)`), and an error is a gRPC status `NOT_FOUND`, not an HTTP code.

Now we will take each style separately: what it does, what it costs and what it looks like in code.

## REST { #rest }

REST is the "letter to an office": the client asks a specific address, the server answers once. It is the default style for public APIs. Browsers, `curl`, proxies, caches and every programming language understand it. FastAPI builds OpenAPI and `/docs` from it. The rest of this part of the book is about it.

??? question "Think: why does REST lose for Taras with his "station name + latest temperatures" screen?"
    In REST the server decides the shape of the response. Taras gets the whole observation (371 bytes), although he shows two fields. And the station name is another resource, `/api/v1/stations/34504`, so a second request is needed. `?fields=` helps a little, but only within one resource and only for fields the server has provided for.

## GraphQL { #graphql }

GraphQL is the "order from a menu". It has one address: `POST /graphql`. The client sends a query in the GraphQL language, essentially a list of the fields it needs, and gets exactly those fields, with any nesting. What can be ordered is described by a **schema with types**. Here it is in Meteo API (the Strawberry library):

```python title="meteo_api/api_types.py (fragment)"
@strawberry.type
class Station:
    wmo: str
    name: str
    lat: Optional[float]
    lon: Optional[float]

    @strawberry.field
    def observations(self, last: int = 3) -> List[Observation]:
        return [to_observation(o) for o in repo.list_observations(self.wmo)[-last:]]

app.include_router(GraphQLRouter(strawberry.Schema(query=Query)), prefix="/graphql")
```

- `@strawberry.type` declares a type of the schema. Its fields are what a client can ask for.
- `@strawberry.field` is a field computed by a function. `observations` goes to the storage only when the client asked for this field.
- `GraphQLRouter` connects the whole schema to FastAPI under one address, `/graphql`.

??? question "Think: in REST the response to `GET /stations/34504` can be cached in a proxy. Will that work with GraphQL?"
    No. All GraphQL requests are `POST`s to one and the same address. The HTTP cache tells responses apart by method and address, and does not cache `POST` at all. To it all the requests look the same.

??? question "Think: a client asks for all stations, and for each one its observations. How many times will the `observations` function be called?"
    As many times as there are stations: a field function is called for each station separately. A hundred stations mean a hundred database queries plus one for the list of stations. This is called the **N+1 query** problem. The solution is a DataLoader: it gathers these calls into one database query.

The price of GraphQL's flexibility:

- **The HTTP cache does not work**: all requests are `POST`s to one address.
- **Errors are in the body with `200`**, as seen above.
- **The client decides how much work the server will do.** A deeply nested query (stations → observations → stations → …) can bring the database down. You need limits on query depth and complexity.
- **N+1 database queries**: the `observations` field is called for each station separately. The solution is a DataLoader, which gathers these calls into one query.

## gRPC { #grpc }

gRPC is the "internal phone with a table of codes". The contract is described in a `.proto` file. Server and client code for any language is generated from it:

```protobuf title="meteo_api/meteo.proto"
service Meteo {
  rpc GetLatest (StationRequest) returns (Observation);
  rpc StreamObservations (StationRequest) returns (stream Observation);
}
```

- `service Meteo` is a set of methods that can be called remotely (RPC is remote procedure call, "calling a function on another computer").
- `GetLatest` takes a `StationRequest` and returns one `Observation`, like an ordinary function.
- `StreamObservations` returns `stream Observation`, a stream of messages from the server.

gRPC works over HTTP/2 and sends binary protobuf. It is more compact and faster than JSON: 44 bytes instead of 371 in the example above. The type of every field is known in advance and written into the generated code, so a mistake in the name or type of a field shows up at once instead of silently giving an empty value. There are streams in both directions.

??? question "Think: then why not serve a public API for browsers through gRPC too?"
    A browser cannot call gRPC directly, it needs a gRPC-Web proxy. And `curl` and DevTools show only bytes: you cannot read the response with your eyes, as you can JSON. So gRPC is for communication between your own services, not for a public API.

FastAPI has nothing to do with gRPC. It is a separate `grpcio` server on a separate port ([`grpc_meteo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/grpc_meteo.py)), which can use the same business logic (`repo`) as FastAPI.

## WebSocket { #websocket }

WebSocket is the "phone call". The client makes an ordinary HTTP request with the header `Upgrade: websocket`, "let's switch to another protocol". The server answers `101 Switching Protocols`. After that it is no longer HTTP but a single connection over which both sides send messages whenever they like. It suits chat, collaborative editing, games, when messages go both ways often.

The example is [`examples/realtime/realtime_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/realtime/realtime_app.py), a chat with authentication and broadcasting:

```python title="realtime_app.py (fragment)"
async def ws_user(token: Annotated[str | None, Query()] = None) -> str:
    """A browser WebSocket cannot send an Authorization header: the token comes in the query or as the first message."""
    if token not in TOKENS:
        raise WebSocketException(code=status.WS_1008_POLICY_VIOLATION, reason="invalid token")
    return TOKENS[token]


@app.websocket("/ws/chat")
async def chat(websocket: WebSocket, user: Annotated[str, Depends(ws_user)]) -> None:
    await manager.connect(websocket)
    try:
        while True:
            text = await websocket.receive_text()
            await manager.broadcast(f"{user}: {text}")
    except WebSocketDisconnect:
        manager.disconnect(websocket)
```

Line by line:

- `ws_user` is a dependency that checks the token. A browser WebSocket cannot send an `Authorization` header, so the token comes in the query parameter `?token=...`.
- `@app.websocket("/ws/chat")` declares a WebSocket route instead of the usual `@app.get`.
- `manager.connect` accepts the connection and adds it to the list of active ones.
- The `while True` loop waits for a message from the client and sends it to everyone.
- `WebSocketDisconnect` is the exception raised when the client has closed the connection. Then it is removed from the list.

??? question "Think: the token is invalid. In an ordinary route you would raise `HTTPException(401)`. Why is `WebSocketException` raised here?"
    Because there will be no HTTP response any more: the conversation goes over the WebSocket protocol. It has no HTTP status codes, it has connection **close codes**. `1008` means "policy violation". So `Depends` in WebSocket works the same as in ordinary routes, but `HTTPException` will not help here. Use `WebSocketException` with a close code instead.

    ```text
    --- WebSocket без токена
    закрито: 1008 invalid token
    --- WebSocket з токеном, два клієнти
    телефон отримав: admin: привіт | ноутбук отримав: admin: привіт
    ```

    (`без токена` is "without a token", `закрито` is "closed", `з токеном, два клієнти` is "with a token, two clients", and the last line says "the phone got: admin: hi | the laptop got: admin: hi".)

### Broadcasting when a client is gone

The server learns that a connection has broken only when it tries to read from it or write to it. The typical `ConnectionManager` from textbooks sends to everyone in a row:

```python
async def broadcast_naive(self, message: str) -> None:
    for websocket in self.active:
        await websocket.send_text(message)       # the first dead socket stops the broadcast for the rest
```

??? question "Think: the list has three clients, `a`, `dead`, `c`. The second one has already disconnected. Who gets the message and what stays in the list?"
    ```text
    --- розсилка, коли один клієнт зник
    broadcast_naive: виняток RuntimeError('Cannot call send once a close message has been sent')
    broadcast_naive: отримали ['a'], лишились ['a', 'dead', 'c']
    broadcast: отримали ['a', 'c'], лишились ['a', 'c']
    ```

    (`розсилка, коли один клієнт зник` is "broadcast when one client is gone", `виняток` is "exception", `отримали` is "received", `лишились` is "remaining".)

    The naive version: sending to the dead socket raised an exception, and the loop stopped. Client `c` got nothing, and the dead socket stayed in the list and will break the next broadcast too. The correct `broadcast` catches the error on each socket separately and removes the dead ones:

    ```python title="realtime_app.py (fragment)"
    async def broadcast(self, message: str) -> int:
        dead = []
        for websocket in list(self.active):
            try:
                await websocket.send_text(message)
            except Exception:                                  # the client is gone and we have not noticed yet
                dead.append(websocket)
        for websocket in dead:
            self.disconnect(websocket)
        return len(self.active)
    ```

??? question "Think: the server runs with two uvicorn workers, two processes. Olena connected to the first, Taras to the second. Will Taras see Olena's messages?"
    No. `ConnectionManager` is a list in the memory of a process. Each worker has its own list and knows nothing about the other process's clients. This is the same problem as with [state in memory](rest_principles.md#stateless). Broadcasting between processes is done through Redis Pub/Sub.

## SSE { #sse }

Server-Sent Events are the "radio". A one-way stream from the server over ordinary HTTP: the client makes one `GET`, and the server does not finish the response but keeps appending events to it. Each event is several `field: value` lines, with an empty line between events.

The browser has a built-in `EventSource` for SSE. It reconnects by itself after a break and sends a `Last-Event-ID` header with the number of the last event received, so as to get only what was missed. SSE suits feeds, notifications, the progress of a long task, streaming LLM output: cases when data goes only from the server.

Since FastAPI 0.135 SSE is built in:

```python title="realtime_app.py (fragment)"
from fastapi.sse import EventSourceResponse, ServerSentEvent

@app.get("/events/news", response_class=EventSourceResponse)
async def news_events(last_event_id: Annotated[int, Header()] = 0) -> AsyncIterator[ServerSentEvent]:
    yield ServerSentEvent(comment="потік новин", retry=3000)          # retry: after how many ms to reconnect
    for item in NEWS:
        if item["id"] > last_event_id:
            yield ServerSentEvent(data=item, event="news", id=str(item["id"]))
```

- `response_class=EventSourceResponse` tells FastAPI: the response is a stream of events with the type `text/event-stream`.
- The function is an asynchronous generator: every `yield` sends one event without closing the response.
- The first event is a comment (`потік новин` means "news stream") and `retry=3000`: "if the connection breaks, reconnect after 3 seconds".
- `last_event_id` is read from the `Last-Event-ID` header. The server returns only news with a greater `id`.
- Every event has `event` (the type), `data` (the content) and `id` (the number for reconnecting).

??? question "Think: the browser received events 1, 2, 3, and the connection broke. `EventSource` reconnects with `Last-Event-ID: 3`. What will it get?"
    ```text
    --- SSE GET /events/news
    200 text/event-stream; charset=utf-8
    : потік новин
    retry: 3000

    event: news
    data: {"id": 1, "title": "\u041d\u043e\u0432\u0438\u043d\u0430 1"}
    id: 1
    ...
    --- SSE з Last-Event-ID: 3
    ['id: 4', 'id: 5']
    ```

    Only events 4 and 5: what was missed, without repeats. (`Новина 1` is "News item 1", `з` is "with".)

??? question "Think: look at the `data` of the first event. Where did the Cyrillic in the word `Новина` ("news item") go?"
    A `dict` in `data` goes through `json.dumps`, and Cyrillic turns into `\u...`. A client will parse this correctly, but it is awkward to read by eye. A Pydantic model is serialized without this. For it there is a separate route, `/events/plain`, which yields `News` objects:

    ```text
    --- SSE з yield моделі
    data: {"id":1,"title":"Новина 1"}

    data: {"id":2,"title":"Новина 2"}
    ```

    (`з yield моделі` is "with a model yielded".)

Two more details:

- If the generator yields nothing for a long time, FastAPI itself sends a `: ping` comment every 15 seconds, so that a proxy does not close a "silent" connection.
- `meteo_api` builds these lines by hand through `StreamingResponse(..., media_type="text/event-stream")`. You can do it that way too, but then `id`, `retry`, escaping of line breaks and ping are on you.

## Webhook { #webhook }

A webhook is the "courier". Technically it is an ordinary `POST`, but the direction is reversed: the **server** sends a request to the **client** when an event happens. The client registers its address in advance. This is how payment systems, GitHub and Telegram work. The alternative is to poll the server every minute "is there anything new?", which means useless requests and delay.

In Meteo API the sender looks like this:

```python title="meteo_api/api_types.py (fragment)"
def sign(body: bytes) -> str:
    """Signature of the webhook body: HMAC-SHA256, the receiver checks that the letter is from us."""
    return hmac.new(WEBHOOK_SECRET, body, hashlib.sha256).hexdigest()
```

```python title="meteo_api/api_types.py (fragment)"
                response = await client.post(url, content=body, headers={
                    "Content-Type": "application/json", "X-Meteo-Signature": sign(body)})
```

**HMAC** is a signature that can be made only if you know a shared secret. The sender computes it from the body and puts it into the `X-Meteo-Signature` header. The receiver computes it from the received body and compares. In the output above this is the line `підпис вірний: True` ("the signature is valid").

??? question "Think: the address of a webhook receiver is public, since it has to be reachable for the sender from the internet. What can an outsider do with it?"
    Send their own `POST` with a made-up event to it: "the payment went through". So the receiver **must** check the signature. And senders repeat a delivery if they did not get a `2xx` in time, so the same event can arrive twice.

What a webhook receiver must do:

- **Check the signature**: the address is public, and anyone can send a `POST` to it. The sender signs the body with HMAC and a shared secret, the receiver checks it (`hmac.compare_digest`).
- **Protect against replays**: a timestamp in the signature and a log of received ids. Senders repeat a delivery if they did not get a `2xx` in time, so one event can arrive twice.
- **Answer quickly**: accept, record, answer `2xx`, and process in the background. Otherwise the sender decides that the delivery failed and repeats it.

### Describing webhooks in OpenAPI

FastAPI can **describe** a webhook that your server sends in the OpenAPI documentation:

```python
@app.webhooks.post("news-published")
def news_published(body: News) -> None:
    """This request is made by OUR server to the client's address when a news item appears. There is no /news-published route."""
```

??? question "Think: will a `/news-published` route appear after this? And will anything be sent?"
    ```text
    --- OpenAPI
    paths: ['/events/news', '/events/plain']
    webhooks: {'news-published': ['post']}
    SSE у схемі: ['text/event-stream']
    ```

    (`SSE у схемі` is "SSE in the schema".)

    Neither. `app.webhooks` sends nothing and creates no route: it is only the `webhooks` section in OpenAPI 3.1, so that the client knows the format of the body. Sending is the job of your code (`httpx`; in `meteo_api` it is `fire_test_event`).

    Notice one more thing: `/ws/chat` is not in `paths`. OpenAPI does not describe WebSocket, so `/docs` knows nothing about it.

## The solution to the story { #solution }

??? question "Think: which style suits each of the four requests to Dmytro?"
    Walk through the tree from [step 1](#mental-model):

    1. **Taras, a screen with different data.** The client starts, one answer, the client is a frontend with different screens: **GraphQL**. One request gave the station name and temperatures, 133 bytes instead of 371.
    2. **The forecasting team, thousands of calls per second.** The client starts, the client is your own service, speed matters: **gRPC**. 44 bytes, types from `.proto`.
    3. **The forecaster's dashboard.** Data goes only from the server to the browser: **SSE**. `EventSource` even reconnects by itself. WebSocket is unnecessary here: the forecaster sends nothing back.
    4. **The partner.** The server starts, the client is another server without an open connection: a **webhook** with an HMAC signature.

    And for all the other clients, whom Dmytro does not know, **REST** remains: anyone understands it. The styles do not replace one another, they live side by side over the same logic (`repo`).

## Traps { #mistakes }

### Case 1: monitoring does not see the errors

Dmytro added GraphQL. Monitoring counts the share of `4xx`/`5xx` responses, and the graph is flat: zero errors. But clients are complaining.

??? question "Think: why is monitoring silent?"
    Remember the output above: `GraphQL неіснуюче поле → 200` ("GraphQL non-existent field → 200"). GraphQL errors come with the code `200` and an `errors` list in the body. **Rule:** for GraphQL count the `errors` in the body, not HTTP codes.

### Case 2: WebSocket for a feed

For the forecaster's dashboard Dmytro made a WebSocket "just in case, what if two-way communication is needed".

??? question "Think: what did he get along with WebSocket that he would not have had with SSE?"
    His own message protocol, his own reconnection (in SSE `EventSource` does it), and a requirement that proxies support `Upgrade`. **Rule:** if data goes only from the server, use SSE.

The other typical mistakes:

| Mistake | Consequence | The right way |
|---|---|---|
| WebSocket where data goes only from the server | more complex than SSE: your own protocol, your own reconnection, proxies must support `Upgrade` | SSE |
| broadcasting without a `try` on every socket | one vanished client stops the broadcast for the rest | catch the error on each one, remove the dead |
| `ConnectionManager` in memory with several workers | clients of different processes do not see each other's messages | Redis Pub/Sub |
| `HTTPException` in a WebSocket route | the client gets no understandable reason | `WebSocketException(code=1008, reason=...)` |
| a WebSocket token in the query without HTTPS and with a long lifetime | the token ends up in access logs ([HTTP Request Structure Explained: Headers, Body, Cookies](http_anatomy.md)) | a short-lived token only for connecting, or a first message |
| a webhook without signature checking | anyone can trigger your processing | HMAC + time + a log of ids |
| long processing inside a webhook | the sender did not wait for the answer and repeats | `2xx` at once, processing in the background |
| `sse-starlette` in new code on FastAPI ≥ 0.135 | an unnecessary dependency | `fastapi.sse.EventSourceResponse` |
| GraphQL without depth limits | one query brings the database down | depth and complexity limits, DataLoader |
| monitoring GraphQL by HTTP codes | errors come with `200` | count `errors` in the body |

## Debugging { #debugging }

Each style is debugged with its own tools, because not all of them are ordinary HTTP:

- **WebSocket**: DevTools → Network → WS filter → Messages tab. Close codes: `1000` is normal, `1006` is a break without a close (often a proxy), `1008` is a policy violation.
- **WebSocket behind nginx** requires `proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade";`, otherwise the connection will not be established.
- **SSE**: `curl -N http://localhost:8000/events/news`. `-N` turns off buffering. If events arrive in a batch at the end, a proxy is buffering: in nginx use `proxy_buffering off` or the `X-Accel-Buffering: no` header.
- **gRPC**: `grpcurl` instead of `curl`; the variables `GRPC_VERBOSITY=debug` and `GRPC_TRACE` for the client log.
- **Webhook**: a local server has no public address. Use a tunnel (`ngrok`, `cloudflared`) or a demo like the one in `api_styles_demo.py`: the receiver on `127.0.0.1` in the same process.

## Security { #security }

??? question "Think: thanks to CORS, a browser does not let a third-party site read the responses of your REST API. Does CORS protect WebSocket the same way?"
    No. WebSocket does not check CORS. The browser will let a third-party site open a WebSocket to your API, and the cookies will go along with the request.

- **WebSocket does not check CORS.** The browser will let a third-party site open a WebSocket to your API, and the cookies will go along with the request. If authentication is through cookies, check the `Origin` header on connection.
- **WebSocket and SSE hold connections**: a thousand clients mean a thousand open connections. Limit the number per user and close inactive ones.
- **A webhook is incoming data from the internet.** Signature, time, replay protection ([step 8](../tutorials/08_security/index.md)). And when **you** send a webhook to an address the client specified, that is SSRF (server-side request forgery, a request forged in the server's name): the address may lead into your internal network.
- **GraphQL introspection** (`__schema`) reveals the whole schema. In production it is often turned off.

## Summary { #summary }

1. An API style is chosen by two questions: **who starts the conversation** and **how many messages it has**.
2. REST, GraphQL and gRPC are "question and answer". REST is for everyone, GraphQL for a frontend with different screens, gRPC for your own services where speed matters.
3. SSE is a stream only from the server over ordinary HTTP, with automatic reconnection. WebSocket is a two-way channel after `Upgrade`, with its own close codes.
4. A webhook means the server itself makes a `POST` to the client. The receiver checks the signature, protects itself against replays and answers quickly.
5. Every style except REST pays with something: GraphQL with the cache and `200` on errors, gRPC with the browser, WebSocket with complexity and state in memory.

## Check yourself { #questions }

1. How does SSE differ from WebSocket? When is SSE enough?
2. What will a GraphQL client get if it asked for a non-existent field? What HTTP code?
3. Why is gRPC not used for a public API that a browser works with?
4. What happens to the naive broadcast if the second of three clients has vanished?
5. What does `@app.webhooks.post(...)` do, and what does it not do?
6. How does a browser get only the missed events after an SSE break?
7. How should a FastAPI app close a WebSocket with an invalid token?

??? success "Answers"

    1. SSE is a one-way stream from the server over ordinary HTTP, with automatic reconnection in the browser; WebSocket is a two-way channel after `Upgrade`. SSE is enough when the client only listens: a feed, notifications, progress.
    2. `200` with an `errors` list in the body: "Cannot query field 'altitude' on type 'Station'".
    3. A browser cannot call gRPC directly (it needs gRPC-Web and a proxy), and you cannot look at binary protobuf in DevTools or `curl`.
    4. Sending to the second raises an exception, and the third gets nothing; the dead socket stays in the list.
    5. It adds a description of the webhook to the `webhooks` section of OpenAPI. It sends nothing and creates no route.
    6. The server gives every event an `id`; on reconnecting `EventSource` sends `Last-Event-ID`, and the server returns only the events after it.
    7. `raise WebSocketException(code=status.WS_1008_POLICY_VIOLATION, reason=...)`, in a dependency or in the route itself.

## Reference { #reference }

| Style | Transport | Who starts | Contract | Support in FastAPI 0.166 |
|---|---|---|---|---|
| REST | HTTP, JSON | client | OpenAPI | the main purpose |
| GraphQL | one `POST /graphql`, JSON | client | GraphQL schema | none; the Strawberry library (`GraphQLRouter`) |
| gRPC | HTTP/2, binary protobuf | client; streams both ways | a `.proto` file | none; a separate `grpcio` server |
| WebSocket | one TCP connection after `Upgrade` | anyone, any time | no standard one | `@app.websocket`, from Starlette |
| SSE | an ordinary HTTP response `text/event-stream` | server, after one request | no standard one | `EventSourceResponse` from `fastapi.sse` (since 0.135) |
| webhook | an ordinary `POST` from the server | server, to the client's address | an agreement; in OpenAPI, `webhooks` | `app.webhooks` (description only) |

| WebSocket close code | Meaning |
|---|---|
| `1000` | normal closure |
| `1006` | a break without a close (often a proxy) |
| `1008` | policy violation (`status.WS_1008_POLICY_VIOLATION`) |

### In News Hub { #news-hub }

News Hub is a REST API. It does have webhooks, but in the opposite direction: it is the **receiver**.

| Webhook | Who sends it | How it is checked | Step |
|---|---|---|---|
| `POST /api/webhooks/scrape` | an external scheduler | HMAC of the body + time + a replay log | [8](../tutorials/08_security/index.md) |
| `POST /api/telegram/webhook` | Telegram | a secret in the `X-Telegram-Bot-Api-Secret-Token` header | [9](../tutorials/09_telegram_bot/index.md) |

News Hub has no WebSocket or SSE: news appears once per collection run, and it is enough for a client to request the feed. The bot receives updates from Telegram through a webhook instead of holding a connection.

The output in this chapter was obtained on 2026-12-09 with FastAPI 0.166 (`python api_styles_demo.py` in `examples/meteo_api`, `python realtime_demo.py` in `examples/realtime`).

## What's next { #next }

The webhook showed that a server can also be a client: it goes to other servers itself. How to make such requests properly (timeouts, a connection pool, retries, encodings) you have already seen in [HTTP Clients](http_clients.md). The next deeper dive is a real API with the flaws of a first version: [REST API Refactoring Example: Migrating from v1 to v2](legacy_case.md): what was wrong, what the second version changed and how to move clients over without breaking anyone.

**Sources:** FastAPI — [WebSockets](https://fastapi.tiangolo.com/advanced/websockets/), [Server-Sent Events](https://fastapi.tiangolo.com/tutorial/server-sent-events/), [OpenAPI Webhooks](https://fastapi.tiangolo.com/advanced/openapi-webhooks/); [Starlette — WebSockets](https://starlette.dev/websockets/); [HTML Living Standard — Server-sent events](https://html.spec.whatwg.org/multipage/server-sent-events.html); [RFC 6455 — The WebSocket Protocol](https://www.rfc-editor.org/rfc/rfc6455) (§7.4 close codes); [GraphQL — Specification](https://spec.graphql.org/), [Strawberry — FastAPI](https://strawberry.rocks/docs/integrations/fastapi); [gRPC — Introduction](https://grpc.io/docs/what-is-grpc/introduction/), [gRPC — Python quick start](https://grpc.io/docs/languages/python/quickstart/); [OpenAPI 3.1 — webhooks](https://spec.openapis.org/oas/v3.1.0#oasWebhooks).

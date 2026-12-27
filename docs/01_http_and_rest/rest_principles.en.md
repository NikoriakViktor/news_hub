---
title: "REST API Principles Explained with Examples"
description: "The six REST API principles with examples: client and server, statelessness, caching with ETag and 304, a uniform interface, and what real APIs skip."
---

# REST API Principles Explained with Examples

**In short.** REST is a set of six rules for building an API: the client is separate from the server, the server does not remember previous requests, responses can be cached, the interface is uniform, the system is layered, and code on demand is optional. JSON over HTTP alone does not make an API truly REST.

> **What you will take away from this chapter.** You will know what REST really is: six constraints from Roy Fielding's dissertation, not "any JSON over HTTP". You will understand which of them modern JSON APIs follow strictly, because without them they break, and which they skip on purpose. You will see in real runs what happens without statelessness and how the HTTP cache works with `ETag` and `304`.

## Story: a counter that cannot make up its mind { #story }

Dmytro opens the notes API to the first users. For now the notes live in the `NOTES` dictionary, in the memory of the process. So that the server can handle more requests, he adds `--workers 2` to uvicorn: "two processes instead of one, twice the power".

Olena opens Taras's app, creates her first note, `Купити молоко` ("Buy milk"), and sees "1 note". She pulls the screen down to refresh: "0 notes". Again: "1". Again: "0". She calls Taras: "The note is there, then it isn't".

Taras writes to Dmytro: "The server returns random numbers". Dmytro checks the code: there is not a single `random` in it. The code had not changed; only the number of workers had.

This riddle is a direct violation of one of the REST principles. By the end of the chapter you will know which one, and you will [solve it](#solution) yourself. Along the way you will also understand what the other principles are for.

## Step 1. The idea: the rules of a large postal service { #idea }

Today people call almost any JSON over HTTP a "REST API". But REST is a specific **architectural style**. Roy Fielding described it in his dissertation in 2000. An architectural style is a set of **constraints**: rules that a system takes on voluntarily in order to get certain benefits. REST has six constraints.

Picture the post office with letters again. While the post office is small, with one window and one clerk, no rules are needed. The clerk remembers every customer by face. But when the post office becomes a network with a hundred branches, sorting centers and thousands of clerks, everything falls apart without rules.

??? question "Think: what rules would a huge postal network have to introduce so that any clerk in any branch can handle any letter?"
    Roughly these:

    1. **The sender and the post office are separate.** The post office does not decide what to write in a letter; the sender does not sort letters. Each can change without getting in the other's way.
    2. **Every letter is self-sufficient.** The clerk sees you for the first time. So the letter must contain everything: who you are, your order number, what you need. "But you remember, I came by yesterday" will not work.
    3. **The reply says how long it is valid.** Then you can keep the opening hours at home and not ask every day.
    4. **The same form for all letters.** The address in the same place, the same words for "hand out", "accept", "destroy".
    5. **A letter may travel through intermediate centers.** The sender does not care how many sorting centers are between them and the addressee.
    6. (Optional.) **The post office may send you instructions** that you carry out yourself.

    These are almost word for word the six constraints of REST. Next we will go through them precisely.

## Step 2. The six constraints and what people do with them in practice { #mental-model }

Here are Fielding's constraints, one by one, together with how modern JSON APIs treat them. Some are followed strictly, because without them an API breaks under load. Others are skipped by almost everyone on purpose. To design APIs, rather than copy other people's addresses, you need to know which is which.

| Fielding's constraint | What it means | In JSON APIs in practice |
|---|---|---|
| client — server | the interface and the data are separated and evolve separately | **yes**: a frontend, a mobile app and a bot are separate clients of one API |
| statelessness (stateless) | every request carries everything needed to process it; the server does not remember a "conversation" | **yes**, and it is a requirement for scaling: a token in every request, data in a database, not in process memory |
| cacheability | a response says whether it may be cached | **partly**: `Cache-Control` and `ETag` are set for public data, the rest is often not cached at all |
| uniform interface | resources with addresses, actions through standard methods, self-descriptive messages | **yes** for resources and methods; **no** for hypermedia (HATEOAS) |
| layered system | there may be proxies, a load balancer, a CDN between the client and the server | **yes**: nginx in front of the API, a CDN in front of static files |
| code on demand (optional) | the server may send the client code to run | **no** for JSON APIs (that is the world of browsers and JavaScript) |

Let's walk through the table slowly:

- **Client — server.** The notes API has several clients: Taras's mobile app, the `/docs` page, any `curl`. They all talk to the same API. The server does not know how a client draws the screen, and the client does not know how the server stores data.
- **Statelessness.** The most important constraint for this chapter. [Step 3](#stateless) is about it.
- **Cacheability.** The response itself says whether it may be stored and for how long. We cover it in [step 4](#caching).
- **Uniform interface.** The largest constraint: it consists of four parts (below).
- **Layered system.** There may be intermediate nodes between the client and the server: a proxy (nginx), a load balancer, a CDN (a network of servers that hands out static files closer to the user). The client does not know about them and does not need to.
- **Code on demand.** The server may send the client a program. This is exactly how a browser gets JavaScript. JSON APIs do not use it.

??? question "Think: why is statelessness called a requirement for scaling? What do server memory and the number of servers have in common?"
    Scaling means running several copies of the server to handle more requests. If each copy **remembers** something about a client in its own memory, the next request, which lands on another copy, will not find it. So either every request carries everything it needs itself (a token), or the data lives in a shared place (a database), not in process memory. Can you already guess what happened in the story?

The uniform interface consists of four parts. This is where the difference between "REST" according to Fielding and a "RESTful JSON API" in practice is biggest:

| Part | Is it used? |
|---|---|
| identification of resources: `/notes/42` | yes |
| actions through representations: the client sends JSON, the server changes the resource | yes |
| self-descriptive messages: the method, the code and `Content-Type` say what is going on | yes: [methods](http_methods.md), [codes](status_codes.md) |
| hypermedia as the engine of application state (HATEOAS): the client learns about the next actions from links in the response | almost never |

Let's decode this:

- **Identification of resources.** Every thing the API talks about has its own address. Note 42 is `/notes/42`.
- **Actions through representations.** The client does not change a resource directly. It sends a **representation** of it, for example JSON with new fields, and the server changes the resource accordingly.
- **Self-descriptive messages.** The letter itself makes clear what is happening: the method says what to do, the code says how it went, `Content-Type` says what format the body is in. You have already learned this in the two previous chapters.
- **HATEOAS** (Hypermedia As The Engine Of Application State). The client does not know the addresses in advance; it learns about the next possible actions from links in the response. Why almost nobody does this is explained in [step 5](#hateoas).

## Step 3. Statelessness: what happens without it { #stateless }

The first seven chapters of the notes route keep the notes in process memory, in a dictionary. For a single uvicorn process this works. And here is what Dmytro ran in the story: two processes. The code is [`examples/http_anatomy/memory_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_anatomy/memory_app.py):

```python title="memory_app.py (fragment)"
NOTES: dict[int, dict] = {}                                    # memory of THIS process


@app.post("/notes", status_code=201)
def create_note(note: NoteCreate) -> Count:
    NOTES[len(NOTES) + 1] = note.model_dump()
    return Count(count=len(NOTES))


@app.get("/notes/count")
def count_notes() -> Count:
    return Count(count=len(NOTES))
```

```bash
uvicorn memory_app:app --port 8017 --workers 2
curl -X POST localhost:8017/notes -H 'content-type: application/json' -d '{"title": "Milk"}'
for i in 1 2 3 4 5 6 7 8; do curl -s localhost:8017/notes/count; echo -n " "; done
```

Let's read the commands:

1. Start two workers. A **worker** is a separate operating system process. Each has its own memory, and they cannot see each other's memory.
2. Create a note once.
3. Ask eight times how many notes there are.

??? question "Think: the note was created once. What will eight counter requests show?"
    ```text
    {"count":1}
    {"count":0} {"count":1} {"count":1} {"count":1} {"count":0} {"count":0} {"count":1} {"count":0}
    ```

    The note went into one worker, and only that worker "knows" about it. Each following request goes to whichever worker picks it up. So the client sees `0` one time and `1` the next. The same happens with several containers behind a load balancer. (On your machine the order of zeros and ones will differ: the operating system decides which worker takes a request.)

## The solution to the story { #solution }

??? question "Think: which REST constraint did the notes API break, and how can it be fixed without giving up the two workers?"
    **Statelessness.** The server remembered data in the process that had handled the previous request (the one that created the note). The next request, which landed in another process, did not have that data.

    The fix is to move the state out of the process into a shared store. The same `memory_app.py` has a second pair of addresses, `/db/notes`: it puts notes into an SQLite file, one for both processes. The same two workers, the same eight requests:

    ```text
    {"count":1}
    {"count":1} {"count":1} {"count":1} {"count":1} {"count":1} {"count":1} {"count":1} {"count":1}
    ```

    This is exactly how the notes API develops:

    - from [chapter 8](../notes_tutorial/08_raw_sql.md) on, notes live in a database;
    - in chapters [13](../notes_tutorial/13_cache.md) and [14](../notes_tutorial/14_rate_limit.md) the cache and the rate limit counters live in Redis;
    - from [chapter 15](../notes_tutorial/15_auth.md) on, the user identifies themselves with a JWT in every request, not with a session in the server's memory.

    Then it does not matter which worker got the request: they all see the same database.

Note that **"stateless" does not mean "without data".** State exists: notes, counters, users. But it lives in a shared store, not in the process that handled the previous request. "Statelessness" is about the server process between requests.

**Later, in the news.** The same mistake is waiting in the bigger project too: the first steps of News Hub keep the news in process memory (`NewsStore` in `app.state`), and with `--workers 2` the counter shows `0` news items one time and `168` the next. The cure is the same: a database from [step 3](../tutorials/03_sqlalchemy_alembic/index.md), Redis from [step 4](../tutorials/04_middleware_redis/index.md), JWT from [step 8](../tutorials/08_security/index.md).

## Step 4. Cacheability: the HTTP cache and the server cache { #caching }

The word "cache" means two different things. People mix them up all the time, so let's separate them first.

Imagine that every morning you find out the train timetable.

- **First way:** you keep a printout of the timetable at home. While it is fresh, you do not go to the station at all. This is the **HTTP cache**: the copy sits with the client (the browser) or on the way (a proxy, a CDN).
- **Second way:** at the station the ticket clerk keeps the timetable at hand instead of running to the control room every time. You still go to the station, but you get the answer faster. This is the **server cache**: the copy sits next to the server (in the notes API, [in Redis](../notes_tutorial/13_cache.md)).

| | HTTP cache (REST) | Server cache (notes, chapter 13) |
|---|---|---|
| where it lives | in the browser, a proxy, a CDN | in Redis next to the API |
| who decides | the client, based on the `Cache-Control` and `ETag` headers | the server code |
| what it saves | the request never reaches the server, or the body is not sent | the server does not go to the database |
| does FastAPI do it for you | no | no |

The REST constraint "cacheability" is about the **HTTP cache**. The server's response itself must say whether it may be cached. There are two headers for this:

- **`Cache-Control`** holds the caching rules. `public, max-age=60` means: "anyone (the browser and a shared proxy) may store this response and not ask the server for 60 seconds". `private, no-store` means: "do not keep it in a shared cache, and do not keep it at all".
- **`ETag`** is a "fingerprint" of the current version of a resource, like the issue number of a newspaper. When the resource changes, the `ETag` changes too.

??? question "Think: 60 seconds have passed. The client has an old copy and its `ETag`. How can it find out whether the copy is still current without downloading the whole resource again?"
    By asking: "I have issue number such-and-such, is there a newer one?". In HTTP the client sends the saved `ETag` in the `If-None-Match` header. If the version is the same, the server answers **`304 Not Modified`** with no body: "your copy is fresh, use it". If it has changed, the answer is a normal `200` with a new body and a new `ETag`.

    What you save this way is not the request itself but the transfer of the body. For large responses the difference is noticeable.

FastAPI does not do this by itself. So in [`examples/http_anatomy/cache_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_anatomy/cache_app.py) it is written by hand. The example is a note opened to everyone by a link: Olena shared her borsch recipe, `GET /shared/1`. Many people read it, and it is the same for all of them:

```python title="cache_app.py (fragment)"
etag = '"' + hashlib.sha256(body).hexdigest()[:16] + '"'
headers = {"ETag": etag, "Cache-Control": "public, max-age=60"}
if if_none_match == etag:
    return Response(status_code=304, headers=headers)
```

Line by line:

1. `etag` is the first 16 characters of the SHA-256 hash of the note's body, in quotes (the `ETag` format requires them). The same body gives the same hash, a changed one gives a different hash.
2. `headers` are the headers for both cases: the fingerprint and the permission to cache for 60 seconds.
3. `if_none_match` is a parameter that FastAPI took from the `If-None-Match` header (remember how [`_` becomes `-`](http_anatomy.md#unpack)?). If it matches the current `ETag`, the client has a fresh copy.
4. Then the answer is `304` and no body at all.

`cache_demo.py` makes four requests. Try to predict each one.

??? question "Think: request 1 is the first one, without `If-None-Match`. Request 2 carries the `ETag` from the first response. Then the note is changed, and request 3 sends the same old `ETag`. What will each one get?"
    ```text
    1 → 200 "17a39b5b962bd762" public, max-age=60 42 байтів
    2 → 304 "17a39b5b962bd762" 0 байтів
    3 → 200 "82a969f9cf273a5c" {'id': 1, 'title': 'Рецепт борщу (з пампушками)'}
    /users/me → private, no-store
    ```

    In the output, `байтів` means "bytes", and the title in line 3 is "Borsch recipe (with pampushky, small garlic buns)".

    1. The first request gets the full body, an `ETag` and the permission to cache for 60 seconds.
    2. The repeat with the same `ETag` gets `304` and 0 bytes of body: the client uses its saved copy.
    3. After the note changes, the `ETag` is different. The old fingerprint did not match, so it is `200` with a new body again.
    4. Personal data (`/users/me`) is `private, no-store`: it must not be put into a shared cache.

??? question "Think: why is `public` not allowed for `/users/me`? What happens if there is a shared proxy between the users?"
    `public` allows shared caches to store the response too: a corporate proxy, a CDN. The proxy will store the first user's `/users/me` response and give it to the **next** one who asks for `/users/me`. The second user will see someone else's data. So everything that depends on the user is `private` or `no-store`. The `/notes` list too: everyone has their own.

And for the list of notes itself the HTTP cache is not used: it is personal and changes with every write. A server cache in Redis with invalidation (reset) after a write ([chapter 13](../notes_tutorial/13_cache.md)) gives more control: the server decides itself when a copy is out of date. The news project does the same: the feed changes with every collection run, so its cache is in Redis too ([step 4](../tutorials/04_middleware_redis/index.md)).

## Step 5. HATEOAS: why people skip it { #hateoas }

According to Fielding, a client should not know the addresses beforehand. It starts at the root of the API and follows links from the responses, like a person on a website who does not remember a single address and just clicks links.

??? question "Think: who writes JSON API clients, a person who clicks links or a programmer? And where does the programmer get the addresses?"
    A programmer. They read the documentation and write code in which the addresses are already known. What is more, clients are often **generated** from the **OpenAPI** schema ([Part II](../03_fastapi_core/openapi.md)), a machine-readable description of all the addresses and formats of an API.

    So the contract is fixed by the schema, not by links in every response. Separate format standards with mandatory `links` (JSON:API, HAL) have not caught on much.

Still, it is worth keeping a little hypermedia. These are the places where the address **cannot be known** in advance:

- `201 Created` + the `Location` header: where the created resource lives ([HTTP methods](http_methods.md#in-practice));
- `202 Accepted` + a status address, for work that takes a long time; the notes have nothing like that, but in News Hub `POST /api/scrape/jobs` returns a `job_id`, and the status is at `GET /api/scrape/jobs/{job_id}` ([step 4](../tutorials/04_middleware_redis/index.md));
- `next`/`prev` in pagination, if it is cursor-based.

## Step 6. Resources and addresses { #resources }

You already know the main rule: a resource is a noun, an action is a method ([HTTP methods](http_methods.md#design)). The rest is convention. The standard does not dictate it, so one thing matters: keep it **the same** across the API.

| Question | Common choice | In the notes | Later, in News Hub |
|---|---|---|---|
| plural or singular | plural for collections: `/items`, `/items/{id}` | `/notes`, `/notes/{note_id}` | `/api/news`, `/api/news/{id}` |
| trailing slash | without it; the main thing is to be consistent everywhere | without it | without it |
| an action that is not CRUD | `POST` to a sub-resource named with a verb | `POST /notes/{note_id}/pin` (if pinning were ever needed) | `POST /api/scrape`, `POST /api/news/{id}/analyze` |
| nesting | no deeper than one level | `/notes/{note_id}/pin` | `/api/news/{id}/analyze` |

??? question "Think: the route is declared as `/notes/`, and the client asks for `/notes`. What will it get: data, `404` or `405`?"
    None of these: a `307` with a redirect to `/notes/`. You saw this in [the HTTP request and response](http_anatomy.md#not-reached). A client that does not follow redirects will get an empty response. So the trailing slash matters more than it seems.

## Traps { #mistakes }

### Case 1: verbs in addresses { #verbs-in-urls }

An API has the addresses `/getNotes` and `/deleteNote?id=1`, both through `GET`.

??? question "Think: what is wrong here, if you remember the promises of the methods?"
    The address has taken over the role of the method. `GET /deleteNote?id=1` changes state, although `GET` promises to be safe. Caches may store the response, and bots may "click" the link. The right way: `GET /notes`, `DELETE /notes/1`.

### Case 2: one model for input and output { #same-model }

??? question "Think: the `Note` model with an `id` field is used both for creating and for the response. What can a client do?"
    Set its own `id` or internal fields when creating. The right way is separate models, like `NoteCreate` (input) and `Note` (output) in the notes ([HTTP methods](http_methods.md#security)).

### All the traps together { #mistakes-summary }

| Mistake | Consequence | The right way |
|---|---|---|
| state in process memory (a dictionary, a global variable, a session) | with several workers or containers, different answers to the same request | a database, Redis, a token in the request |
| `Cache-Control: public` on personal data | a CDN or a corporate proxy will hand one person's data to others | `private, no-store` for everything that depends on the user |
| thinking a Redis cache is "REST caching" | clients and proxies do not know what may be cached | the HTTP cache through headers, the server cache separately |
| verbs in addresses instead of methods: `/getNotes`, `/deleteNote?id=1` | bypasses method semantics, breaks caches and the safety of `GET` | `GET /notes`, `DELETE /notes/1` |
| the same model for creating and responding | a client can set `id` or internal fields | separate input and output models: `NoteCreate` and `Note` ([HTTP methods](http_methods.md#security)) |

## Security { #security }

The REST principles have direct consequences for security:

- **A cache is a leak channel.** Any response with user data gets `Cache-Control: private` or `no-store`. A mistake here hands other people's data to everyone who goes through the same proxy.
- **Statelessness on the server is a plus for session security.** There is no session table that can be stolen or filled up. But the token in every request must be short-lived and sent only over HTTPS ([Part VIII](../08_security/README.md)).
- **A layered system means that only the first layer sees the client's IP.** An API behind nginx receives nginx's address. It takes the real client address from `X-Forwarded-For`, and that header can be trusted only when it comes from your own proxy ([step 11](../tutorials/11_compose_deploy/index.md)).

## Summary { #summary }

1. **REST is Fielding's six constraints**, not "JSON over HTTP". Modern JSON APIs follow most of them but skip HATEOAS and code on demand.
2. **Statelessness is a requirement for scaling.** State lives in a shared store (a database, Redis) or in the request itself (a token), not in process memory.
3. **The HTTP cache and the server cache are different things.** The first is controlled by the `Cache-Control` and `ETag` headers and lives in the client or a proxy; the second is server code.
4. **Instead of HATEOAS there is the OpenAPI schema**, but `Location`, the status address after `202` and pagination links are worth keeping.

## Check yourself { #questions }

1. Which REST constraints do modern JSON APIs follow, and which do they not?
2. Why does the notes API with a dictionary in memory and `--workers 2` show `0` notes one time and `1` the next?
3. How does the HTTP cache differ from the cache of the notes list in Redis?
4. What will the server return for a request with an `If-None-Match` that matches the current `ETag`, and how many bytes of body?
5. What replaced HATEOAS in most JSON APIs? What minimum of hypermedia is worth keeping?

??? success "Answers"

    1. They follow: client — server, statelessness, resources and methods, the layered system; caching partly. They skip: HATEOAS and code on demand.
    2. Each worker is a separate process with its own `NOTES` dictionary; the note went into only one of them.
    3. The HTTP cache lives in the client or a proxy and is controlled by response headers. The Redis cache is on the server and is controlled by code.
    4. `304 Not Modified`, 0 bytes of body.
    5. Documentation and the OpenAPI schema. The minimum: `Location` after `201`, a status address after `202`, pagination links.

## Reference { #reference }

Copies of the chapter's tables for quick lookup.

### REST constraints { #constraints-table }

| Constraint | In JSON APIs |
|---|---|
| client — server | yes |
| statelessness | yes (a requirement for scaling) |
| cacheability | partly |
| uniform interface | yes for resources and methods; no for HATEOAS |
| layered system | yes |
| code on demand | no |

### HTTP cache versus server cache { #cache-table }

| | HTTP cache | Server cache |
|---|---|---|
| where it lives | browser, proxy, CDN | Redis next to the API |
| who decides | the client, by `Cache-Control`, `ETag` | the server code |
| what it saves | the request or the body transfer | a trip to the database |

### Address conventions { #resources-table }

| Question | Common choice |
|---|---|
| plural or singular | plural for collections |
| trailing slash | without it, the same everywhere |
| an action that is not CRUD | `POST` to a sub-resource named with a verb |
| nesting | no deeper than one level |

The outputs of `cache_demo.py` and `memory_app.py` were obtained on 2026-12-24 with FastAPI 0.168.4, uvicorn 0.58.

## What's next { #next }

You know how to name a resource and its collection. But after a few years Olena may have thousands of notes. How do you hand them out in parts, with filters and sorting, without opening a security hole? That is the subject of [REST API Pagination: Offset vs Cursor, Filters, Sorting](collections.md).

**Sources:** [Roy Fielding — Architectural Styles and the Design of Network-based Software Architectures, ch. 5 (REST)](https://ics.uci.edu/~fielding/pubs/dissertation/rest_arch_style.htm); [RFC 9111 — HTTP Caching](https://www.rfc-editor.org/rfc/rfc9111); [RFC 9110 — §8.8.3 ETag, §13.1.2 If-None-Match](https://www.rfc-editor.org/rfc/rfc9110); [MDN — HTTP caching](https://developer.mozilla.org/en-US/docs/Web/HTTP/Caching); [FastAPI — Server Workers](https://fastapi.tiangolo.com/deployment/server-workers/).

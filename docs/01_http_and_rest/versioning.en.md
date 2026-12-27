---
title: "API Versioning Best Practices with FastAPI Examples"
description: "API versioning with FastAPI examples: which change needs a new version, v1 and v2 in the URL with APIRouter, a header version, and how to retire the old one."
---

# API Versioning Best Practices with FastAPI Examples

**In short.** A new API version is needed only for an incompatible change: when a field is removed, renamed or changes its type. In FastAPI the simplest way is to keep the version in the address, `/v1` and `/v2`, with a separate `APIRouter` for each. The old version is first marked as deprecated and then switched off on an announced date.

> **What you will take away from this chapter.** You will learn to tell a change that breaks nobody from a change that breaks someone else's app. You will see how to keep two versions of an API side by side on the same data in FastAPI. And you will know how to honestly warn clients that the old version will soon be switched off.

## Story: the field that disappeared { #problem }

A note in Dmytro's API looks like this:

```text
{'id': 1, 'title': 'Купити молоко', 'done': False}
```

(`Купити молоко` means "Buy milk".)

Olena asks for a third state: "I have already ordered the milk but have not picked it up yet. That is neither done nor not done". So "yes or no" is not enough. Dmytro replaces the `done` field with `status`: `new`, `in_progress` or `done`. For his code it is an hour of refactoring. The tests are green, and he deploys the change.

That same evening Taras's mobile app crashes for all users. Its code did what it had always done: it took `done` from the response to draw a checkmark. Here is what it gets now:

```text
{'id': 1, 'title': 'Купити молоко', 'status': 'in_progress'}
Traceback (most recent call last):
    print(data["done"])
          ~~~~^^^^^^^^
KeyError: 'done'
```

Taras can release an update within an hour. But the app store will review it for several days, and some people do not update for months. Besides Taras, there is someone's bot and someone's script that Dmytro does not even know about.

Dmytro cannot "just not change the API": the third state really is needed. Taras cannot update all the phones overnight. How do you change an API and break nobody? You will solve this yourself; [the solution](#solution) comes later in the chapter.

## Idea: the second edition of a textbook { #idea }

Picture a textbook that teachers refer to: "open page 42, exercise 3". The publisher wants to rework the book.

??? question "Think: which changes in a textbook can be made quietly, and which will break all the references like "page 42, exercise 3"?"
    You can quietly **add** something at the end: a new chapter, an appendix with answers. The old references lead to the same place as before.

    But if you renumber the pages, rename sections or remove an exercise, the teacher will open page 42 and find something else there. So the publisher releases a **second edition**. The first stays in the library. It gets an "outdated" label, and later it is written off.

    An API works the same way:

    | In a textbook | In an API |
    |---|---|
    | the reference "page 42, exercise 3" | client code that reads the `done` field |
    | a new chapter at the end | a new optional field, a new endpoint |
    | renumbering the pages | a renamed or removed field, a different type |
    | a second edition next to the first | `/api/v2` next to `/api/v1` |
    | an "outdated" label, then writing off | the `Deprecation` and `Sunset` headers, then `410 Gone` |

Hence the first rule: a version is created only for an **incompatible** change. A **contract** is the agreement between the server and the client: which addresses exist, which fields come back, what types they have. An incompatible change is one after which a client that was correct yesterday breaks today.

## Step 1. Which change needs a new version { #mental-model }

??? question "Think: Dmytro adds a new field `created_at` to the response. Will Taras's code, which reads only `id`, `title` and `done`, crash?"
    It will not, if the client **ignores unknown fields**. Almost all JSON clients do exactly that: they take what they need from the dictionary and do not notice the rest. So a new optional field in a response is a compatible change. It is made in the current version.

??? question "Think: and if Dmytro makes a new field in the request required?"
    Then an old client that does not know this field will get a `422`. A required field in a request or a stricter check is an incompatible change, just like the renaming in the story above.

The full table:

| Change | Compatible? | What to do |
|---|---|---|
| a new optional field in the response | yes (if clients ignore unknown fields) | in the current version |
| a new endpoint, a new optional parameter | yes | in the current version |
| remove or rename a field, change its type | **no** | a new version |
| a new required field in the request, a stricter check | **no** | a new version |
| a different error format, different pagination | **no** | a new version |

The second question: **how does the client say which version it wants?** An HTTP request has three places where a version number can go:

- into the **path**: `/api/v1/notes/1`;
- into a **header**: `X-API-Version: 1` or `Accept: application/vnd.app.v1+json`;
- into a **query parameter**: `/notes/1?version=1`.

Each place has its price. A version in the path is visible everywhere the address is visible: in server logs, in links, in a `curl` command. A header is not visible in the browser or the log, but the resource keeps a single address. A query parameter is the easiest to add, but it stands next to filters like `?limit=10` and is easy to forget. Two more drawbacks, the OpenAPI documentation and the cache, will become clear in step 3, when you see them in real output.

| Way | Example | Pros | Cons |
|---|---|---|---|
| in the path | `/api/v1/notes/1` | visible in logs, links, curl; each version has separate operations in OpenAPI; cached without tricks | "the same resource" has several addresses |
| in a header | `X-API-Version: 1` or `Accept: application/vnd.app.v1+json` | the resource has one address | invisible in the browser and logs; needs `Vary`; OpenAPI sees only "one of two schemas" |
| in a query parameter | `/notes/1?version=1` | simple to add | mixes the version with filters; easy to forget; OpenAPI is the same as with a header |

For most JSON APIs people choose the **path**: it is the simplest both for clients and for FastAPI. We will try all three ways on the same data, and you will check every row of this table yourself.

## Step 2. Versions in the path with `APIRouter` { #path }

The code is in [`examples/versioning`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/versioning). There is one set of data in it and two contracts: `NoteV1` with the old `done` and `NoteV2` with the new `status`. Until now the addresses in the notes had no prefix, just `/notes`: while there is one version, you do not need it. Here it appears for the first time.

```python title="versioning_app.py (fragment)"
class NoteV1(BaseModel):          # old contract: done or not
    id: int
    title: str
    done: bool


class NoteV2(BaseModel):          # new contract: three states instead of two
    id: int
    title: str
    status: Status                # Literal["new", "in_progress", "done"]


v1 = APIRouter(prefix="/v1", tags=["v1"], deprecated=True)     # deprecated → a mark in OpenAPI and /docs
v2 = APIRouter(prefix="/v2", tags=["v2"])


@v1.get("/notes/{note_id}")
def get_note_v1(note_id: int, response: Response) -> NoteV1:
    response.headers["Deprecation"] = "@1793491200"     # RFC 9745: deprecated since 2026-11-01 (unix time)
    response.headers["Sunset"] = "Thu, 01 Jul 2027 00:00:00 GMT"   # RFC 8594: when it will be switched off
    response.headers["Link"] = f'</api/v2/notes/{note_id}>; rel="successor-version"'
    return to_v1(load(note_id))


@v2.get("/notes/{note_id}")
def get_note_v2(note_id: int) -> NoteV2:
    return NoteV2(**load(note_id))


api = APIRouter(prefix="/api")
api.include_router(v1)
api.include_router(v2)
app = FastAPI(title="Нотатки")
app.include_router(api)
```

What happens here, step by step:

1. **Two Pydantic models.** Each describes what a note looks like in its version.
2. **Two routers.** An `APIRouter` is a group of routes with a common prefix. The `v1` router adds `/v1` to all its addresses, the `v2` router adds `/v2`.
3. **Two functions** read the same data through `load()`. The only difference is which model it is wrapped in. The `to_v1()` function turns `status` into `done`: done is true only when the status is `done`.
4. **The `api` router** with the `/api` prefix collects both versions. Routers nest, so the full address consists of three parts: `/api` + `/v1` + `/notes/{note_id}`.

??? question "Think: what will a client get for `/api/v1/notes/1`, `/api/v2/notes/1` and `/api/v3/notes/1`?"
    Running `python versioning_demo.py`:

    ```text
    Шлях:
      /api/v1/notes/1    200 {'id': 1, 'title': 'Купити молоко', 'done': False}
      /api/v2/notes/1    200 {'id': 1, 'title': 'Купити молоко', 'status': 'in_progress'}
      /api/v3/notes/1    404 {'detail': 'Not Found'}
      заголовки v1: {'deprecation': '@1793491200', 'sunset': 'Thu, 01 Jul 2027 00:00:00 GMT', 'link': '</api/v2/notes/1>; rel="successor-version"'}
    ```

    (In the output, `Шлях` is "Path" and `заголовки v1` is "v1 headers".)

    The old client gets the old shape, the new one gets the new shape. There is no `v3` version, so it is a `404`.

??? question "Think: why not have one `Note` model and just "tweak it a little" for v2?"
    Then any edit to the model will change v1 too. The old version will "drift" unnoticed, and Taras's client will crash again. When `NoteV1` is a separate model, nobody touches it while `NoteV2` appears.

    The logic stays **one**: both versions read the same data through `load()`. A version is a format adapter at the boundary of the API, not a copy of the app.

What is common to a version is set once on its router: tags, `deprecated`, and also `dependencies=[...]`, for example an access check ([dependency levels](../03_fastapi_core/dependencies.md#levels)).

### How to warn that a version is deprecated

Look at the headers of the v1 response above. A deprecated version is marked **twice**: for people and for programs.

- **For people**: `deprecated=True` on the router. In `/docs` the v1 operations will be struck through.
- **For programs**: three headers:
    - `Deprecation: @1793491200` is the moment since which the version is deprecated (RFC 9745). The number is unix time, that is, seconds since the start of 1970; here it is 2026-11-01.
    - `Sunset: Thu, 01 Jul 2027 00:00:00 GMT` is when it will be switched off (RFC 8594).
    - `Link: </api/v2/notes/1>; rel="successor-version"` says where to move.

A client can read these headers and write a warning to its own log. That way the client's developer learns about the shutdown in advance, not on the day of the outage.

### Trap: a slash in the prefix

??? question "Think: Dmytro writes the prefix `/v1/`, with a slash at the end. What happens?"
    FastAPI will not even let you create the router:

    ```text
    >>> APIRouter(prefix="/v1/")
    AssertionError: A path prefix must not end with '/', as the routes will start with '/'
    ```

    The reason is in the text of the error: the routes already start with `/`, so you would get `/v1//notes`. **Rule:** write a prefix without a slash at the end.

## Step 3. A version in a header or a parameter { #header-query }

Now let's try it differently: one address, and the client names the version in a header.

```python title="versioning_app.py (fragment)"
@app.get("/notes/{note_id}", tags=["header"])
def get_note_by_header(
    note_id: int,
    response: Response,
    x_api_version: Annotated[Literal["1", "2"], Header()] = "2",
) -> NoteV1 | NoteV2:
    response.headers["Vary"] = "X-API-Version"          # a cache must tell responses apart by this header
    note = load(note_id)
    return to_v1(note) if x_api_version == "1" else NoteV2(**note)
```

- `x_api_version` is read from the `X-API-Version` header (FastAPI replaces `_` with `-`).
- `Literal["1", "2"]` allows only these two values. Without the header, `"2"` is used.
- The response type is `NoteV1 | NoteV2`: the function returns one of two shapes.
- A version in a query parameter (`/q/notes/1?version=1`) is done the same way, only with `Query()` instead of `Header()`.

??? question "Think: what comes back without the header, with `X-API-Version: 1` and with `X-API-Version: 3`?"
    ```text
    Заголовок:
      {}                         200 {'id': 1, 'title': 'Купити молоко', 'status': 'in_progress'}  vary=X-API-Version
      {'X-API-Version': '1'}     200 {'id': 1, 'title': 'Купити молоко', 'done': False}  vary=X-API-Version
      {'X-API-Version': '3'}     422 {'detail': [{'type': 'literal_error', 'loc': ['header', 'x-api-version'], 'msg': "Input should be '1' or '2'", ...}]}
    Параметр:
      /q/notes/1?version=1   {'id': 1, 'title': 'Купити молоко', 'done': False}
      /q/notes/1             {'id': 1, 'title': 'Купити молоко', 'status': 'in_progress'}
    ```

    (`Заголовок` is "Header", `Параметр` is "Parameter".)

    Without the header you get v2, with `1` you get v1. For `3` FastAPI answered `422` before calling the function: `Literal` did not let the extra value through, and `loc` points at the header.

It works. So why is the path usually chosen for FastAPI? The answer is in the documentation that FastAPI builds by itself.

??? question "Think: OpenAPI is the description of an API from which `/docs` is built and clients are generated. What will it say about the response of `/notes/{note_id}` if the function returns `NoteV1 | NoteV2`?"
    ```text
    OpenAPI:
      /api/v1/notes/{note_id}  deprecated=True  200 → #/components/schemas/NoteV1
      /api/v2/notes/{note_id}  deprecated=False 200 → #/components/schemas/NoteV2
      /notes/{note_id}         deprecated=False 200 → {'anyOf': [{'$ref': '#/components/schemas/NoteV1'}, {'$ref': '#/compon
      /q/notes/{note_id}       deprecated=False 200 → {'anyOf': [{'$ref': '#/components/schemas/NoteV1'}, {'$ref': '#/compon
    ```

    Versions in the path are two separate operations, and each has an exact schema. The old one is also marked as deprecated.

    A version in a header or a parameter is one operation with `anyOf`: "either `NoteV1` or `NoteV2`". The documentation does not show which version returns which schema. It is also impossible to mark only one version as deprecated. A client generator will get a union type, and the client's developer will have to guess what will come back.

??? question "Think: there is a cache (a proxy or a CDN) between the client and the server. A v2 client requested `/notes/1`, and the cache remembered the response. Then a v1 client requests the same address. What will it get?"
    Without extra instructions a cache tells responses apart only by address. The address is the same, so the v1 client will get the cached v2 response, without `done`.

    That is why the code above sets `Vary: X-API-Version`. This header tells the cache: "the response also depends on the `X-API-Version` header, keep a separate copy for each of its values". A version in the path does not need `Vary`: different versions have different addresses anyway.

Now you have seen every drawback from the table of ways in [step 1](#mental-model) in real output: `anyOf` in OpenAPI instead of an exact schema, and a mandatory `Vary` for the cache. That is why in FastAPI the version goes into the path.

## Step 4. Separate documentation for each version { #mount }

Sometimes the versions are very different, or different teams maintain them. Then each one is made a **separate FastAPI app** and mounted under its own prefix. Mounting means: "hand all requests that start with `/api/v1` over to a completely different app".

```python
v1 = FastAPI(title="API v1", version="1.0")
v2 = FastAPI(title="API v2", version="2.0")
app = FastAPI()
app.mount("/api/v1", v1)
app.mount("/api/v2", v2)
```

??? question "Think: does the main `app` see the routes of the mounted apps in its documentation?"
    ```text
    v1 API v1 ['/notes/{note_id}'] [{'url': '/api/v1'}]
    v2 API v2 ['/notes/{note_id}'] [{'url': '/api/v2'}]
    /docs v1: 200 | головний openapi paths: []
    ```

    (`головний openapi paths` is "main openapi paths".)

    It does not: the main app has an empty `paths` list. In return, each version has its own `/api/v1/docs` and `/api/v1/openapi.json` with the correct `servers`.

    The price of this independence: the main app does not see them, so shared middleware and `lifespan` have to be connected deliberately.

## The solution to the story { #solution }

??? question "Think: how can Dmytro replace `done` with `status` without breaking Taras's app?"
    Do not change the old address, open a new one **next to it**:

    - `/api/v1/notes/1` still returns `{'id': 1, 'title': 'Купити молоко', 'done': False}`. Taras's old app works.
    - `/api/v2/notes/1` returns `{'id': 1, 'title': 'Купити молоко', 'status': 'in_progress'}`. The new version of the app moves here.
    - Data and logic are shared. Only the `NoteV1` and `NoteV2` models differ.
    - The v1 responses carry `Deprecation`, `Sunset` and `Link`. Taras sees in them the shutdown date and the address of the successor.

    Dmytro's mistake was not that he changed a field. He changed the **contract** and gave the clients no time to move.

## Step 5. The life cycle of a version { #lifecycle }

A second edition does not mean that the first will live forever. Every live version is code, tests and fixes that have to be maintained. The old version is retired according to a plan:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:2px,color:#1a1a1a;

    A["v2 launched<br>v1 works"] --> B["v1 deprecated<br>Deprecation, Sunset, Link"]
    B --> C["monitoring:<br>who still calls v1"]
    C --> D["Sunset has come<br>v1 → 410 Gone"]

    class A success
    class B,C warning
    class D error
```

1. The new version appears **next to** the old one, and the old one keeps working.
2. The old one is marked as deprecated: `deprecated=True` in the documentation, `Deprecation` and `Sunset` headers in responses, messages to clients.
3. Logs show who still calls the old version. You write to these clients personally.
4. After the `Sunset` date the old version answers `410 Gone` with a link to the new one.

??? question "Think: why is it better, after switching v1 off, to answer `410 Gone` rather than just delete the routes and return `404`?"
    `404 Not Found` means "there is no such thing here". The client's developer will start looking for a mistake in their address. `410 Gone` means "it was here, but it has been removed for good". Together with a link to the new version it explains what to do next. A version should not silently disappear with a `404`.

## Traps { #mistakes }

### Case 1: an internal field in the old version

The note's ORM object has grown: it now has `owner_id` (whose note it is) and `spam_score` (the spam filter's rating). The v1 endpoint returns this object, and `response_model=NoteV1` has stayed the old one.

??? question "Think: will the new fields reach v1 clients?"
    Let's check on a minimal app where the function returns a dictionary with extra fields:

    ```python
    @app.get("/api/v1/notes/{note_id}", response_model=NoteV1)
    def get_note(note_id: int):
        return {"id": 1, "title": "Купити молоко", "done": False, "owner_id": 7, "spam_score": 0.02}
    ```

    ```text
    {'id': 1, 'title': 'Купити молоко', 'done': False}
    ```

    They will not: `response_model` lets through only the model's fields. **Rule:** a separate response model for each version is also a filter, not only documentation.

### Case 2: a version for every little thing

Dmytro, frightened by the story above, creates a new version for every new field.

??? question "Think: why is this bad if every version works?"
    Every live version has to be tested and fixed. In a year there are a dozen of them, and a security fix has to be carried into all of them. **Rule:** make compatible changes in the current version, and create a new one only for incompatible changes.

The other typical mistakes:

| Mistake | Consequence | The right way |
|---|---|---|
| an incompatible change without a new version | old clients crash without warning | a new version next to the old one |
| a new version for every little thing | a dozen versions to maintain | compatible changes go into the current version |
| one Pydantic model for all versions, "tweaked a little" | the old version changes its contract unnoticed | a separate model per version; regression tests for the old version |
| `prefix="/v1/"` | `AssertionError` at startup | `prefix="/v1"` |
| a version in a header without `Vary` | the cache hands one version to clients of another | `Vary: X-API-Version` |
| `if version == ...` all over the code | the logic sprawls, the documentation is inaccurate | the version in the path, format adapters at the boundary |
| the old version was simply deleted | clients get `404` with no explanation | `Deprecation` → `Sunset` → `410 Gone` |

## Security { #security }

??? question "Think: Dmytro added an access check to the `v2` router. And `v1` is still alive. Where will an attacker go?"
    To `v1`, where the check was forgotten. The old version is the same attack surface as the new one.

- **Attach access checks to the common `/api` router or to the app**, not only to `/api/v2`.
- **Security fixes go into all live versions at once.** That is why there should be few versions.
- **New internal fields must not leak into old contracts.** A separate `response_model` for each version will filter out the extra ones, even if the ORM object has grown (see case 1 in the [traps](#mistakes)).

## Summary { #summary }

1. A version is created only for an **incompatible** change: removing, renaming, changing a type, tightening the requirements for a request.
2. In FastAPI the simplest place to keep versions is **the path**: a separate `APIRouter` and a separate model per version, shared logic underneath.
3. A version in a header or a parameter works, but OpenAPI sees only "one of two schemas", and the cache needs `Vary`.
4. The old version is retired according to a plan: `deprecated` and the `Deprecation`, `Sunset`, `Link` headers, then `410 Gone`.
5. Access checks are placed above all versions, because the old version is attacked just like the new one.

## Check yourself { #questions }

1. Which change needs a new version: a new optional field in the response or renaming a field?
2. Why in a FastAPI project is the version usually put into the path and not into a header?
3. What happens with `APIRouter(prefix="/v1/")`?
4. Why is `Vary: X-API-Version` needed when the version is in a header?
5. How do you tell clients that v1 will be switched off, and what should it answer after the shutdown?
6. Where should you attach an access check so that it cannot be bypassed through an old version?

??? success "Answers"

    1. Renaming is incompatible, a new version is needed. A new optional field is a compatible change.
    2. Each version has separate operations with exact schemas in OpenAPI, and the old one can be marked `deprecated`; the version is visible in logs and links; caching works without `Vary`.
    3. `AssertionError: A path prefix must not end with '/'`: the app does not start.
    4. The address is the same for all versions; without `Vary` the cache will give one version's response to a client of another.
    5. `deprecated=True` in the documentation, the `Deprecation`, `Sunset`, `Link` headers; after `Sunset`, `410 Gone`.
    6. On the common router (`/api`) or on the app, not on the router of one version.

## Reference { #reference }

| What | How in FastAPI / HTTP |
|---|---|
| a group of routes of a version | `APIRouter(prefix="/v1", tags=["v1"])`, then `api.include_router(v1)` |
| a "deprecated" mark in `/docs` | `deprecated=True` on a router or a route |
| since when it is deprecated | the `Deprecation: @<unix time>` header (RFC 9745) |
| when it will be switched off | the `Sunset: <HTTP date>` header (RFC 8594) |
| where to move | `Link: </api/v2/...>; rel="successor-version"` |
| the version is switched off | `410 Gone` with a link to the new one |
| a version in a header | <code>Annotated[Literal["1", "2"], Header()]</code> + `Vary: X-API-Version` |
| separate documentation per version | `app.mount("/api/v1", FastAPI(...))` |

| Way | Example | Pros | Cons |
|---|---|---|---|
| in the path | `/api/v1/notes/1` | visible in logs, links, curl; each version has separate operations in OpenAPI; cached without tricks | "the same resource" has several addresses |
| in a header | `X-API-Version: 1` or `Accept: application/vnd.app.v1+json` | the resource has one address | invisible in the browser and logs; needs `Vary`; OpenAPI sees only "one of two schemas" |
| in a query parameter | `/notes/1?version=1` | simple to add | mixes the version with filters; easy to forget; OpenAPI is the same as with a header |

### In the notes and later, in the news { #news-hub }

There are no versions in the notes route: the `content` field and the owner appear as compatible changes, and Taras's client grows together with the server. Here `/api/v1` and `/api/v2` are an exercise for the case when a change is incompatible.

The bigger project, News Hub, has no versions either: all addresses are `/api/...`. Its only clients (Swagger, Postman, the bot, the tests) live in the same repository and change together with the API. A version will be needed when an external client appears that cannot be updated at the same time as the server. Then today's `/api` will become `/api/v1` through one `APIRouter(prefix="/v1")`, not by editing every route.

An example of a real move from v1 to v2 (a different data model, different addresses) is in the Meteo API case: `examples/meteo_api/meteo_api/legacy/` and `examples/meteo_api/meteo_api/app.py`. The chapter [REST API Refactoring Example: Migrating from v1 to v2](legacy_case.md) works through it.

The output in this chapter was obtained on 2026-12-24 with FastAPI 0.168.4, Pydantic 2.14.4 (`python versioning_demo.py`).

## What's next { #next }

You have learned to change the shape of successful responses without breaking clients. But a client also reads error responses, and they have a contract too. What should it be so that the client can process it: [REST API Error Handling: Problem Details (RFC 9457)](errors.md).

**Sources:** FastAPI — [Bigger Applications — Multiple Files](https://fastapi.tiangolo.com/tutorial/bigger-applications/), [Sub Applications — Mounts](https://fastapi.tiangolo.com/advanced/sub-applications/), [Path Operation Configuration — deprecated](https://fastapi.tiangolo.com/tutorial/path-operation-configuration/#deprecate-a-path-operation); [RFC 9745 — The Deprecation HTTP Response Header Field](https://www.rfc-editor.org/rfc/rfc9745); [RFC 8594 — The Sunset HTTP Header Field](https://www.rfc-editor.org/rfc/rfc8594); [RFC 9110 — §12.5.5 Vary, §15.5.11 410 Gone](https://www.rfc-editor.org/rfc/rfc9110).

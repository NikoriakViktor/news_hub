---
title: "FastAPI Cheat Sheet: Routes, Depends, Responses, Tests"
description: "A FastAPI cheat sheet with checked examples: running, routes, parameters, status codes, Depends, lifespan, middleware, APIRouter, background tasks and tests."
---

# FastAPI Cheat Sheet: Routes, Depends, Responses, Tests

**In short.** The essentials: `@app.get("/items/{id}")` creates a route, the type of an argument checks the data, `Depends` gives shared dependencies, `HTTPException` returns an error, and `TestClient` tests all this without a server. For development run `fastapi dev`. Every example below was really run.

All snippets are from [`examples/reference/cheatsheet_check.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/reference/cheatsheet_check.py):
the script runs each one through `TestClient`, and the "→" lines below are its output (FastAPI 0.166, Pydantic 2.14; checked on 2026-12-09).

```bash
cd examples/reference
pip install -r requirements.txt
python cheatsheet_check.py
```

## The application and running it { #app }

| What | How | In detail |
|---|---|---|
| create the application | `app = FastAPI(title="…", lifespan=lifespan)` | [What Is FastAPI Used For? Explained in Simple Words](../03_fastapi_core/what_is_fastapi.md) |
| install | `pip install "fastapi[standard]"`: FastAPI, the `fastapi` command and the uvicorn server | [step 0](../tutorials/00_first_api/first_app.md#run) |
| run for development | `fastapi dev` from the step folder: it takes the application address from `pyproject.toml` (`[tool.fastapi] entrypoint = "news_hub.api:app"`) | [step 0](../tutorials/00_first_api/first_app.md#run) |
| without `pyproject.toml` | `fastapi dev news_hub/api.py`: the path to the file explicitly | [step 0](../tutorials/00_first_api/first_app.md#wrong-folder) |
| run without restarting on changes | `fastapi run` (listens on `0.0.0.0:8000`) | [step 0](../tutorials/00_first_api/first_app.md#run) |
| run in a container | `uvicorn news_hub.api:app --host 0.0.0.0 --port 8000` | [step 10](../tutorials/10_docker/index.md) |
| documentation | `/docs` (Swagger UI), `/redoc`, `/openapi.json` | [OpenAPI](../03_fastapi_core/openapi.md) |

## Routes { #routes }

| What | How | In detail |
|---|---|---|
| method and path | `@app.get` / `post` / `put` / `patch` / `delete("/api/news/{news_id}")` | [FastAPI Path vs Query Parameters, with Examples](../03_fastapi_core/path_and_query.md) |
| success code | `status_code=status.HTTP_201_CREATED` | [HTTP Status Codes for REST APIs: List and When to Use](../01_http_and_rest/status_codes.md) |
| response model | `response_model=NewsOut` or the annotation `-> NewsOut` | [Response and Errors](../03_fastapi_core/responses_and_errors.md#response-model) |
| description for `/docs` | `tags=["news"]`, `summary="…"`, `responses={404: {"description": "…"}}` | [OpenAPI](../03_fastapi_core/openapi.md) |
| a dependency without a value | `dependencies=[AdminDep]` | [Dependencies](../03_fastapi_core/dependencies.md#levels) |
| order | specific paths (`/api/news/search`) go **before** `/api/news/{news_id}` | [Route order](../03_fastapi_core/path_and_query.md#route-order) |
| trailing slash | `/api/news/` for the route `/api/news` → `307` to the address without `/` | [An HTTP Request and Response](../01_http_and_rest/http_anatomy.md) |

## Parameters { #params }

FastAPI decides where a value comes from by the type and the marker: a simple type named in the path template is a path parameter, any other simple
type is a query parameter, a Pydantic model is the JSON body.

| From | Declaration | Error in `loc` |
|---|---|---|
| path | `item_id: Annotated[int, Path(ge=1)]` | `["path", "item_id"]` |
| query string | <code>q: Annotated[str &#124; None, Query(max_length=50)] = None</code> | `["query", "q"]` |
| a list in the query string | `tags: Annotated[list[str], Query()] = []` → `?tags=a&tags=b` | `["query", "tags", 0]` |
| all query parameters as one model | `filters: Annotated[Filters, Query()]` | `["query", "sort"]` |
| header | <code>x_token: Annotated[str &#124; None, Header()] = None</code> → the `X-Token` header | `["header", "x-token"]` |
| cookie | <code>session: Annotated[str &#124; None, Cookie()] = None</code> | `["cookie", "session"]` |
| JSON body | `body: NewsIn` | `["body", "title"]` |
| one field of the body | `score: Annotated[int, Body(embed=True, ge=1, le=5)]` → `{"score": 5}` | `["body", "score"]` |
| form | `username: Annotated[str, Form()]`: needs `python-multipart` | `["body", "username"]` |
| file | `file: Annotated[UploadFile, File()]`: also `python-multipart` | `["body", "file"]` |
| the whole request | `request: Request` (`request.app.state`, `request.headers`, `await request.body()`) | — |

```python
class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")      # an unknown query parameter → 422
    lang: Literal["uk", "ru"] = "uk"
    limit: int = Field(20, ge=1, le=100)


@app.get("/items/{item_id}")
def read_item(
    item_id: Annotated[int, Path(ge=1)],
    q: Annotated[str | None, Query(max_length=50)] = None,
    tags: Annotated[list[str], Query()] = [],
    x_token: Annotated[str | None, Header()] = None,          # the X-Token header
    session: Annotated[str | None, Cookie()] = None,
) -> dict[str, object]:
    return {"item_id": item_id, "q": q, "tags": tags, "x_token": x_token, "session": session}


@app.get("/news")
def list_news(filters: Annotated[Filters, Query()]) -> Filters:
    return filters
```

The output is below. The labels mean: `query-модель` is "query model", `тіло` is "body", `модель` is "model", `коротке поле` is "a too short field"; `неправильні дані` means "invalid data", `Заголовок новини` "News headline".

```text
path + query + header + cookie     → 200 {'item_id': 7, 'q': 'ai', 'tags': ['a', 'b'], 'x_token': 't', 'session': 's1'}
path ge=1                          → 422 {'detail': 'неправильні дані', 'fields': ['path.item_id']}
query-модель                       → 200 {'lang': 'ru', 'limit': 5}
query-модель, extra=forbid         → 422 {'detail': 'неправильні дані', 'fields': ['query.sort']}
тіло: модель                       → 201 {'title': 'Заголовок новини', 'category': 'Новини', 'id': 1}
тіло: коротке поле                 → 422 {'detail': 'неправильні дані', 'fields': ['body.title']}
Body(embed=True)                   → 200 {'score': 5}
Form                               → 200 {'username': 'admin'}
File                               → 200 {'filename': 'a.txt', 'size': 5}
```

The format of `422` is changed here by a custom handler ([below](#exception-handlers)); the standard one is `{"detail": [{"type",
"loc", "msg", "input"}]}`, see [`ValidationError`](../02_typing_and_pydantic/validation_error.md).

- `x_token` → `X-Token`: an underscore in the parameter name becomes a hyphen. By default nginx drops a header `X_Token` with an underscore
  ([An HTTP Request and Response](../01_http_and_rest/http_anatomy.md#reference)).
- `str | None` without `= None` is a **required** parameter that may be `null`
  ([type annotations](../02_typing_and_pydantic/type_hints.md)).

## Responses and codes { #responses }

| What | How |
|---|---|
| JSON | return a `dict`, a list or a model; `response_model` filters out extra fields |
| `201`, `202`, `204` | `status_code=` in the decorator; for `204`, `return Response(status_code=204)` with no body |
| error | `raise HTTPException(status.HTTP_404_NOT_FOUND, detail="…", headers={…})` |
| your own header | a parameter `response: Response` → `response.headers["X-Cache"] = "MISS"` |
| a ready JSON string | `Response(content=payload, media_type="application/json")`: this is how the News Hub cache returns a `HIT` |
| your own code and body | `JSONResponse({"status": "unavailable"}, status_code=503)`: `/health/ready` |
| `422` in new code | `status.HTTP_422_UNPROCESSABLE_CONTENT` or just `422` (`…_ENTITY` is deprecated) |

```python
@app.post("/news", status_code=status.HTTP_201_CREATED, response_model=NewsOut)
def create_news(body: NewsIn) -> dict[str, object]:
    return {"id": 1, **body.model_dump(), "secret": "не потрапить у відповідь"}


@app.delete("/news/{news_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_news(news_id: int) -> Response:
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/headers")
def with_headers(response: Response) -> dict[str, bool]:
    response.headers["X-Cache"] = "MISS"
    return {"ok": True}
```

In the output, `новини 99 немає` means "there is no news item 99" and `204 без тіла` means "204 without a body".

```text
HTTPException 404                  → 404 {'error': 'новини 99 немає'}
204 без тіла                       → 204 b''
заголовок через Response           → 200 X-Cache=MISS
```

All the codes News Hub returns are in [Response Codes](http_status_codes.md).

## `Depends` { #depends }

| What | How | In detail |
|---|---|---|
| a dependency | a function with parameters, like a route: `Annotated[dict, Depends(pagination)]` | [Dependencies](../03_fastapi_core/dependencies.md) |
| with cleanup | `yield` in the function; the code after `yield` runs after the endpoint | [`yield`](../03_fastapi_core/dependencies_lifecycle.md#yield-timing) |
| cleanup before the response | `Depends(get_db, scope="function")` (FastAPI ≥ 0.121); the default `"request"` is after the response | [a session per request, step 3](../tutorials/03_sqlalchemy_alembic/session_per_request.md#scope) |
| alias | `SessionDep = Annotated[AsyncSession, Depends(get_db, scope="function")]` | `steps/12_ci_cd/news_hub/api.py` |
| once for the whole application | `Depends(get_pool, scope="lifespan")` (FastAPI ≥ 0.166): before `yield` at startup, after it at shutdown | [lifespan dependencies](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps) |
| no more than N at once | `Depends(get_session, max_concurrency=5)` (FastAPI ≥ 0.163); the limit is on the `Depends` object, so use one alias for all routes | [a concurrency limit](../03_fastapi_core/dependencies_lifecycle.md#max-concurrency) |
| for a route, router, application | `dependencies=[…]` in the decorator, `APIRouter(…)`, `FastAPI(…)` | [Where to attach](../03_fastapi_core/dependencies.md#levels) |
| replacing in tests | `app.dependency_overrides[get_llm_client] = lambda: FakeLLM()`; then `.clear()` | [step 7](../tutorials/07_llm_api/endpoints_and_tests.md) |
| cache per request | the same dependency twice in one request means one call (`use_cache=False` calls it anew each time) | below |

```python
def pagination(skip: int = 0, limit: Annotated[int, Query(le=100)] = 20) -> dict[str, int]:
    CALLS.append("pagination")
    return {"skip": skip, "limit": limit}


def get_db() -> Iterator[str]:
    CALLS.append("db: open")
    try:
        yield "session"
    finally:
        CALLS.append("db: close")


Page = Annotated[dict[str, int], Depends(pagination)]
Db = Annotated[str, Depends(get_db, scope="function")]       # cleanup BEFORE the response


@app.get("/deps")
def deps(page: Page, again: Page, db: Db) -> dict[str, object]:
    return {"page": page, "same_object": page is again, "db": db}
```

In the output, `дві однакові залежності` means "two identical dependencies" and `виклики` means "calls".

```text
дві однакові залежності            → 200 {'page': {'skip': 0, 'limit': 20}, 'same_object': True, 'db': 'session'}
виклики: ['pagination', 'db: open', 'db: close']
```

`Depends(get_db)` has no parentheses after `get_db`: `Depends(get_db())` calls the function once at import.

## `lifespan` { #lifespan }

Resources for the whole life of the process: a connection pool, a Redis client, an LLM HTTP client, a bot. Before `yield` is startup,
after it is shutdown. `@app.on_event("startup")` is deprecated (`DeprecationWarning: on_event is deprecated, use lifespan dependencies instead.`).
Since FastAPI 0.166 the same resource can be declared as a dependency `Depends(..., scope="lifespan")`: [lifespan dependencies](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps).

```python
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.store = {"1": "перша новина"}      # a resource for the whole life of the server
    EVENTS.append("startup")
    yield
    EVENTS.append("shutdown")                    # close the pool, the client, the connections


app = FastAPI(title="cheatsheet", lifespan=lifespan)
```

A route takes the resource from `request.app.state.store`. In detail: [`lifespan`](../03_fastapi_core/dependencies_lifecycle.md#lifespan),
in News Hub [step 4](../tutorials/04_middleware_redis/cache.md) (the Redis client, which middleware needs too). A resource used only by endpoints is simpler as
a lifespan dependency `Depends(get_store, scope="lifespan")`: [step 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md).

## Middleware { #middleware }

| What | How | In detail |
|---|---|---|
| a function around every request | `@app.middleware("http")` or `app.middleware("http")(fn)`; `response = await call_next(request)` | [step 4](../tutorials/04_middleware_redis/middleware.md) |
| a Starlette class | `app.add_middleware(CORSMiddleware, allow_origins=[…], …)` | [FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md) |
| order | the one registered **last** is outermost: it sees the request first and the response last | below |
| a response without `call_next` | `return JSONResponse(status_code=429, …)`: the endpoint is not called | [rate limit](../tutorials/04_middleware_redis/rate_limit.md) |

```python
@app.middleware("http")
async def inner(request: Request, call_next):
    ORDER.append("inner ←")
    response = await call_next(request)
    ORDER.append("inner →")
    return response


@app.middleware("http")
async def outer(request: Request, call_next):
    ORDER.append("outer ←")                     # registered last, so outermost
    response = await call_next(request)
    response.headers["X-Process"] = "ok"
    ORDER.append("outer →")
    return response
```

In the output, `порядок middleware` means "middleware order".

```text
порядок middleware: ['outer ←', 'inner ←', 'inner →', 'outer →'] | X-Process: ok
```

## Exception handlers { #exception-handlers }

| What to catch | Class | When it fires |
|---|---|---|
| your own domain exception | `@app.exception_handler(LLMError)` | `raise LLMError` in a route or dependency |
| request validation errors | `fastapi.exceptions.RequestValidationError` | `422` from parameters and body |
| all HTTP errors | `starlette.exceptions.HTTPException` | both `raise HTTPException` and the router's `404`/`405` |
| only `raise HTTPException` | `fastapi.HTTPException` | does **not** catch the router's `404`/`405` |

```python
@app.exception_handler(LLMError)
async def llm_error(request: Request, error: LLMError) -> JSONResponse:
    return JSONResponse(status_code=502, content={"detail": f"провайдер недоступний: {error}"})


@app.exception_handler(StarletteHTTPException)      # also the 404/405 of the router, not only raise HTTPException
async def http_error(request: Request, error: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(status_code=error.status_code, content={"error": error.detail},
                        headers=error.headers)
```

In the output, `невідомий шлях` means "unknown path", `метод не той` "wrong method", `свій виняток` "your own exception", `провайдер недоступний` "provider unavailable".

```text
невідомий шлях (handler)           → 404 {'error': 'Not Found'}
метод не той (handler)             → 405 {'error': 'Method Not Allowed'}
свій виняток → 502                 → 502 {'detail': 'провайдер недоступний: timeout'}
```

`headers=error.headers` is there so that `WWW-Authenticate` and `Retry-After` are not lost. In detail:
[Error Format](../01_http_and_rest/errors.md); in News Hub `LLMError` → `502`/`503`:
[step 7](../tutorials/07_llm_api/endpoints_and_tests.md).

## `APIRouter` { #router }

```python
admin = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(verify_token)])


@admin.get("/stats")
def admin_stats() -> dict[str, int]:
    return {"total": 1}


app.include_router(admin)
```

In the output, `без токена` means "without a token", `з токеном` "with a token".

```text
router без токена                  → 422 {'detail': 'неправильні дані', 'fields': ['header.x-token']}
router з токеном                   → 200 {'total': 1}
dependency_overrides               → 200 {'total': 1}
APIRouter(prefix='/v1/') → AssertionError: A path prefix must not end with '/', as the routes will start with '/'
```

Without the header you get `422`, not `401`: a required `Header()` is checked before the dependency code. That is why News Hub
takes the token through `HTTPBearer(auto_error=False)` and answers `401` with `WWW-Authenticate` itself
([step 8](../tutorials/08_security/admin_jwt.md)). API versions with routers: [API Versioning Best Practices with FastAPI Examples](../01_http_and_rest/versioning.md).

## `BackgroundTasks` { #background }

```python
@app.post("/notify", status_code=status.HTTP_202_ACCEPTED)
def start_notify(background: BackgroundTasks) -> dict[str, int]:
    background.add_task(notify, "нова новина")      # after the response is sent
    return {"queued": len(SENT)}
```

In the output, `після відповіді` means "after the response".

```text
BackgroundTasks                    → 202 {'queued': 0}
після відповіді SENT = ['нова новина']
```

The task runs in the same process after the response: a server restart loses it. `TestClient` waits for
background tasks, a real server does not. News Hub uses `202` + `job_id` and the status in Redis
([step 4](../tutorials/04_middleware_redis/background_jobs.md)).

## Testing { #testing }

| What | How | In detail |
|---|---|---|
| a synchronous client | `with TestClient(app) as client:`: `with` runs `lifespan` | [step 1](../tutorials/01_fastapi_basics/checkpoint.md#mistakes) |
| an asynchronous client | `httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")` | [step 5](../tutorials/05_api_testing/async_client.md) |
| `lifespan` for `AsyncClient` | `async with app.router.lifespan_context(app):` | below |
| replacing a dependency | `app.dependency_overrides[dep] = fake` → `.clear()` in a fixture | [Dependencies](../03_fastapi_core/dependencies.md#mistakes) |
| markers | `pytest -m unit`, `-m integration`, `-m llm`, `-m docker` | [FastAPI Commands: fastapi dev, pytest, Alembic, Docker](commands.md#tests) |

```python
async def async_check() -> None:
    async with app.router.lifespan_context(app):         # ASGITransport does not run lifespan itself
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            show("AsyncClient", await client.get("/news/1"))
```

In the output, `після старту` means "after startup", `після with` "after with".

```text
events після старту: ['startup']
...
events після with: ['startup', 'shutdown']
AsyncClient                        → 200 {'title': 'перша новина'}
```

## `async def` or `def` { #async-def }

| Endpoint | Where it runs | When |
|---|---|---|
| `async def` + `await` | the event loop | async libraries: `httpx`, `aiohttp`, `asyncpg`, `redis.asyncio` |
| `def` | the thread pool (40 by default) | blocking libraries |
| `async def` + a blocking call | the event loop, and it stands still | never |

Measurements: [Architecture](architecture.md#endpoint-types) and [step 1](../tutorials/01_fastapi_basics/async_measurements.md).

## What's next { #next }

- [Pydantic v2 Cheat Sheet: Field, Validators, ConfigDict](pydantic_cheatsheet.md): the models behind parameters and responses.
- [FastAPI Basics: Endpoints, Parameters, Pydantic, Depends](../03_fastapi_core/README.md): the same with explanations.

**Official documentation:** [Tutorial — User Guide](https://fastapi.tiangolo.com/tutorial/): the official order of topics; [Reference](https://fastapi.tiangolo.com/reference/): all classes and parameters.

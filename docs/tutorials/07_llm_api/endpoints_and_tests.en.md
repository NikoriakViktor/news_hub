---
title: "Testing an LLM App in Python: FakeLLM, No Paid Calls"
description: "FastAPI endpoints with a language model and their tests: one dependency replaced by a FakeLLM, 502 and 503 errors, batch analysis and a contract test."
---

# Testing an LLM App in Python: FakeLLM, No Paid Calls

**In short.** In tests replace only the model call itself with a scripted fake, and leave the cache, the database and the breaker real. Then the tests are free and check almost everything. Turn model errors into `502` or `503` in one handler. And keep one test that contacts the real API.

> Step 7 · chapter 7 of 7. Code: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/api.py), [`news_hub/jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/jobs.py), tests: [`tests/integration/test_analyze_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/integration/test_analyze_api.py), [`tests/live/test_llm_live.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/live/test_llm_live.py).
> Example: [`examples/llm_api/api_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/api_demo.py).
> Theory: [Dependencies](../../03_fastapi_core/dependencies.md), [`lifespan` and lifespan dependencies](../../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps), [Part VII. Testing an API](../../07_testing/README.md).

> **What you will take away from this chapter.** You will bring everything from the previous chapters into the API: analysis of one news item, batch analysis in the background, filters and statistics. You will turn the exceptions of the LLM layer into clear HTTP codes with one handler, without a single `try` in the endpoints. And you will see how tests replace **one** dependency and leave the breaker, the cache and the database real, and why you need one test that does go to Google, without a key and without money.

## The task { #task }

Everything from the previous chapters has to come out in the API: analysis of one news item, batch analysis in the background, filters and statistics by topic and sentiment. LLM errors must become clear HTTP codes, not `500`. And all of it comes with tests that do not go to the network and do not spend the quota.

## Plain Python first { #plain-python }

How do you handle a model error in an endpoint? The first thing that comes to mind is a `try` right inside it:

```python
@app.post("/api/news/{news_id}/analyze")
async def analyze(...):
    try:
        result = await analyze_news(row.title, llm, cache)
    except CircuitOpen as error:
        raise HTTPException(503, str(error), headers={"Retry-After": str(error.retry_after)})
    except InvalidLLMOutput as error:
        raise HTTPException(502, f"невалідна відповідь моделі: {error}")
    except LLMUnavailable as error:
        raise HTTPException(502, f"провайдер LLM недоступний: {error}")
    ...
```

??? question "Think: in step 9 the same analysis will also be called from the batch endpoint and the bot. What happens to this `try`?"
    It gets copied. Three times. And then someone adds a new exception (say, `InvalidLLMOutput` from a Claude refusal) and updates only one copy, and one of the places starts returning `500`. The rule "how to turn an exception into HTTP" belongs to the **application**, not to a single endpoint. FastAPI has an exception handler for this.

## The idea: a dispatch office { #idea }

In a taxi company a driver does not write to every client separately about why they are late. The driver reports a short code to the dispatch office: "traffic jam", "broken down", "cannot find the address". The office knows what to answer the client for each code.

| The taxi company | News Hub |
|---|---|
| the driver reports an event code | `analyze_news` raises `LLMUnavailable`, `InvalidLLMOutput`, `CircuitOpen` |
| a dispatch office with a table of answers | `@app.exception_handler(LLMError)` |
| "the car will be there in 10 minutes" | `503` + `Retry-After` |
| training a new driver on a simulator | tests with `FakeLLM` |
| one real ride before the shift | a contract test against the real API |

## Change 1: the endpoints { #endpoints }

| Request | Response |
|---|---|
| `POST /api/news/{news_id}/analyze` | `200` `AnalyzeOut`: `source` (`db` / `cache` / `llm`), `model`, tokens, `analysis`; `404`, `429`, `502`, `503` |
| `POST /api/news/{news_id}/analyze?force=true` | analyze anew |
| `POST /api/analyze/jobs` `{"limit": 20}` | `202` + `job_id`: unanalyzed news in the background, one at a time; `limit` from 1 to 200 |
| `GET /api/analyze/jobs/{job_id}` | `queued` → `running` → `done` / `failed`; `news_found`, `news_analyzed`, `news_failed`; `404` for an unknown job or a scrape job |
| `GET /api/news?ai_category=Політика&sentiment=негативна` | filters by analysis; a value outside the list → `422` |
| `GET /api/news/stats` | + `ai_category`, `sentiment` (analyzed items only) |

In the filter example, `Політика` is "politics" and `негативна` is "negative".

```python title="news_hub/api.py (fragment)"
class AnalyzeOut(BaseModel):
    news_id: int = Field(description="id новини, яку аналізували")
    source: Literal["db", "cache", "llm"] = Field(description="db — уже був у базі; cache — з Redis; llm — новий виклик")
    model: str | None = Field(description="яка модель відповіла (None — без виклику)")
    input_tokens: int = Field(default=0, description="токенів у запиті до моделі; 0 — моделі не викликали")
    output_tokens: int = Field(default=0, description="токенів у відповіді моделі")
    analyzed_at: datetime = Field(description="коли зроблено аналіз")
    analysis: NewsAnalysis = Field(description="результат: summary, category, sentiment, keywords")


class AnalyzeJobRequest(BaseModel):
    limit: int = Field(20, ge=1, le=200, description="скільки неаналізованих новин обробити")
```

The `description` strings in this code are Ukrainian; they say what each field means (for example, `source`: `db` was already in the database, `cache` comes from Redis, `llm` is a new call).

`NewsAnalysis` works a third time here: in the request to the model (the schema), in the check of the response, and in the response of our API (`/docs` shows the same schema).

The filters are ordinary query parameters with `Annotated`, and the type is the same `Literal` as in the schema for the model:

```python title="news_hub/api.py — GET /api/news (fragment)"
    ai_category: Annotated[Topic | None, Query(description="тема за аналізом LLM")] = None,
    sentiment: Annotated[Sentiment | None, Query(description="тональність за аналізом LLM")] = None,
```

## Change 2: the LLM client, two dependencies { #deps }

```python title="news_hub/api.py (fragment)"
def get_llm_client(request: Request) -> LLMClient:
    """The provider client from lifespan. Tests override exactly this dependency (FakeLLM)."""
    llm: LLMClient | None = request.app.state.llm
    if llm is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="LLM не налаштовано: задай GEMINI_API_KEY (або LLM_PROVIDER=claude + "
                                   "ANTHROPIC_API_KEY)")
    return llm


def get_llm(client: Annotated[LLMClient, Depends(get_llm_client)], redis: RedisDep) -> LLMClient:
    """Any client, only through the breaker."""
    return GuardedLLM(client, CircuitBreaker(redis))


LLMDep = Annotated[LLMClient, Depends(get_llm)]
```

- **`get_llm_client`** takes the client from `app.state.llm`, where `lifespan` put it ([chapter 1](llm_client.md#make-llm)). No client means `503` at once, even before the endpoint.
- **`get_llm`** wraps it in the breaker. Endpoints ask only for `LLMDep`.

Why is the client in `app.state` and not in a lifespan dependency, like the storage of step 1? The `start_analyze_job` endpoint passes the client to a **background task** that runs after the response and outside `Depends`. So the client has to live for the whole run of the application, and be created and closed in the `lifespan` function. `Depends(get_llm_client)` only takes it from there, and that is enough for tests to replace the client in one line.

??? question "Think: a test can override either `get_llm_client` or `get_llm`. Which one should you choose, and why?"
    `get_llm_client`. Then `FakeLLM` stands **on the boundary** with the provider, and everything between the boundary and the response (`GuardedLLM`, the real `CircuitBreaker` on a test Redis, the cache, the database) stays real. The test `test_breaker_opens_503_with_retry_after` checks the real breaker, not an imitation of it. Overriding `get_llm` would switch the breaker off, and such a test would only check that the fake answers.

## Change 3: LLM errors → HTTP with one handler { #errors }

```python title="news_hub/api.py (fragment)"
@app.exception_handler(LLMError)
async def llm_error_handler(request: Request, error: Exception) -> JSONResponse:
    """LLM errors → HTTP: an open breaker is 503 with Retry-After; a provider failure or an invalid answer is 502."""
    if isinstance(error, CircuitOpen):
        return JSONResponse(status_code=503, headers={"Retry-After": str(error.retry_after)},
                            content={"detail": str(error)})
    reason = "невалідна відповідь моделі" if isinstance(error, InvalidLLMOutput) else "провайдер LLM недоступний"
    return JSONResponse(status_code=502, content={"detail": f"{reason}: {error}"})
```

The handler is registered for the **base** class `LLMError`, so it catches all three subclasses.

| Exception | Code | Why |
|---|---|---|
| `LLMUnavailable` | `502 Bad Gateway` | the server we called did not answer or answered with an error |
| `InvalidLLMOutput` | `502 Bad Gateway` | it answered, but twice not by the schema, refused or cut the answer off |
| `CircuitOpen` | `503` + `Retry-After` | we are not calling now; the client knows when to retry |
| no client (`get_llm_client`) | `503` | the LLM is not configured |

??? question "Think: why is none of them `500 Internal Server Error`?"
    `500` means that **our** code broke. Here our code did the right thing: the external service did not answer (`502`, "the gateway got a bad response from the server behind it"), or we deliberately do not call it (`503`, "temporarily unavailable"). Different codes give the client different actions: on `503` with `Retry-After`, wait; on `500`, write to the developers.

A run where the model twice answered not by the schema (`api_demo.py`):

```text
--- двічі невалідна відповідь → 502 ---
WARNING news_hub: fake: невалідна відповідь (1 помилок) — повтор
502 {'detail': 'невалідна відповідь моделі: fake: відповідь не пройшла перевірку двічі: 4 помилок'}
```

The heading says "twice an invalid answer → 502", and the `detail` says "invalid model answer: … the answer failed the check twice: 4 errors".

The endpoints know nothing about these exceptions: they simply fly out of `analyze_news` and `get_llm_client`.

## The path of one request { #flow }

```mermaid
sequenceDiagram
    participant C as client
    participant M as middleware
    participant E as analyze()
    participant DB as database
    participant R as Redis
    participant B as GuardedLLM
    participant G as Gemini API

    C->>M: POST /api/news/7/analyze
    M->>R: INCR rate:analyze:address
    M->>E: request (limit not used up)
    E->>DB: SELECT news WHERE id = 7
    alt analyzed_at is set
        E-->>M: 200 source=db
    else not analyzed yet
        E->>R: GET llm:analysis:hash
        alt in the cache
            E->>DB: UPDATE news (analyzed_at, …)
        else miss
            E->>B: generate(prompt, system, NewsAnalysis)
            B->>R: TTL cb:llm:open
            B->>G: generate_content (model 1, 2, …)
            G-->>B: JSON
            B-->>E: LLMReply
            E->>E: NewsAnalysis.model_validate_json
            E->>R: SET llm:analysis:hash EX 7 days
            E->>DB: UPDATE news (analyzed_at, …)
        end
        E-->>M: 200 source=llm or cache
    end
    M->>R: INCR news:version (after COMMIT)
    M-->>C: 200
```

The last step is the invalidation of the feed cache from step 4: the path `/api/news/{news_id}/analyze` starts with `/api/news`, so after a successful `POST` the `invalidate_cache` middleware increments `news:version`, and `GET /api/news` already shows the analysis (the test `test_analyze_invalidates_list_cache`).

## Change 4: batch analysis in the background { #job }

```python title="news_hub/jobs.py (fragment)"
async def run_analyze_job(job_id: str, llm: LLMClient, limit: int, redis: Redis,
                          session_factory: async_sessionmaker[AsyncSession]) -> None:
    """Analyzes up to `limit` news items without analysis, one at a time (the free Gemini quota is a few requests per minute).

    Each news item is committed separately: a failure on the 30th does not undo 29 analyses already paid for.
    An open breaker stops the task: the remaining news items would get 503 anyway.
    """
    jobs, cache = JobStore(redis), AnalysisCache(redis)
    await jobs.update(job_id, status="running")
    analyzed = failed = 0
    try:
        async with session_factory() as session:
            repo = NewsRepository(session)
            rows = await repo.find_unanalyzed(limit)
            await jobs.update(job_id, news_found=len(rows))
            for row in rows:
                try:
                    result = await analyze_news(row.title, llm, cache)
                except CircuitOpen:
                    raise
                except LLMError as error:                  # one news item failed: we move on
                    failed += 1
                    logger.warning("analyze job %s: новина %s — %s", job_id, row.id, error)
                    continue
                await repo.save_analysis(row, result.analysis)
                await session.commit()
                analyzed += 1
                await jobs.update(job_id, news_analyzed=analyzed, news_failed=failed)
        await jobs.update(job_id, status="done", news_analyzed=analyzed, news_failed=failed, finished_at=_now())
    except Exception as error:
        logger.exception("analyze job %s failed", job_id)
        await jobs.update(job_id, status="failed", news_analyzed=analyzed, news_failed=failed,
                          error=f"{type(error).__name__}: {error}", finished_at=_now())
    finally:
        if analyzed:
            await NewsCache(redis).invalidate()            # the feed and statistics now include the analysis
```

- **Its own session** (`session_factory`), as in the background scrape of step 4: the request's session is already closed.
- **`COMMIT` after every news item**: a failure in the middle does not undo analyses already paid for.
- **One news item failed** (`LLMUnavailable`, `InvalidLLMOutput`): `news_failed += 1`, and on we go.
- **`CircuitOpen` stops the task**: the remaining news items would be refused anyway.
- `JobStatus.kind` is `"analyze"` or `"scrape"`: `GET /api/analyze/jobs/{job_id}` answers `404` for a scrape job.

??? question "Think: the provider is down, `limit=20`. How many times will the task call the model, and how will it end?"
    The task when the provider is down (`api_demo.py`: a `FakeLLM` with five `LLMUnavailable`; the exception traceback is shortened to its last line):

    ```text
    --- фонова задача, коли провайдер лежить ---
    WARNING news_hub: analyze job ff4739198410: новина 1 — моделі Gemini зараз недоступні
    WARNING news_hub: analyze job ff4739198410: новина 2 — моделі Gemini зараз недоступні
    WARNING news_hub: analyze job ff4739198410: новина 3 — моделі Gemini зараз недоступні
    WARNING news_hub: analyze job ff4739198410: новина 4 — моделі Gemini зараз недоступні
    ERROR news_hub: breaker: відкрито після 5 збоїв на 300 с
    WARNING news_hub: analyze job ff4739198410: новина 5 — моделі Gemini зараз недоступні
    ERROR news_hub: analyze job ff4739198410 failed
    news_hub.llm.CircuitOpen: LLM тимчасово вимкнено після серії збоїв; спробуй через 300 с
    {'status': 'failed', 'news_found': 20, 'news_analyzed': 0, 'news_failed': 5, 'error': 'CircuitOpen: LLM тимчасово вимкнено після серії збоїв; спробуй через 300 с'}
    provider calls: 5
    ```

    The heading says "a background task while the provider is down"; each warning says "news item N: the Gemini models are unavailable right now". Five times. Five news items failed, at the sixth the breaker was already open: the task is `failed`, and the model never saw 15 news items (the sixth and 14 more). Without a breaker the task would have walked the whole pool for each of the 20 news items.

## The result: the whole scenario over HTTP { #result }

The server of the step with `LLM_PROVIDER=fake`, SQLite after `alembic upgrade head`, Redis 7:

```text
$ curl -X POST localhost:8000/api/scrape -H 'content-type: application/json' -d '{"source":"snapshot"}'
{"source":"snapshot","mode":"async","total_time":0.0,"pages":[],"news_found":168,"news_valid":168,"news_saved":168,"news_total":168,"rejected":[]}
$ curl -X POST localhost:8000/api/news/1/analyze
{"news_id":1,"source":"llm","model":"fake","input_tokens":11,"output_tokens":24,"analyzed_at":"2026-12-16T11:10:29.635618Z","analysis":{"summary":"Реформа ЗСУ","category":"Інше","sentiment":"нейтральна","keywords":["реформа"]}}
$ curl -X POST localhost:8000/api/analyze/jobs -H 'content-type: application/json' -d '{"limit":5}'
{"job_id":"aa1ffd0e089c","kind":"analyze","status":"queued","source":"db","mode":"fake","news_found":0,"news_saved":0,"news_analyzed":0,"news_failed":0,"error":null,"created_at":"2026-12-16T11:10:29+00:00","finished_at":null}
$ curl localhost:8000/api/analyze/jobs/aa1ffd0e089c
{"job_id":"aa1ffd0e089c","kind":"analyze","status":"done","source":"db","mode":"fake","news_found":5,"news_saved":0,"news_analyzed":5,"news_failed":0,"error":null,"created_at":"2026-12-16T11:10:29+00:00","finished_at":"2026-12-16T11:10:29+00:00"}
$ curl localhost:8000/api/news/stats
{"total":168,"category":{"Новини":168},"lang":{"ru":138,"uk":30},"source":{"rbc.ua":167,"auto.rbc.ua":1},"ai_category":{"Інше":6},"sentiment":{"нейтральна":6}}
$ curl -G localhost:8000/api/news --data-urlencode "sentiment=дуже погана"
{"detail":[{"type":"literal_error","loc":["query","sentiment"],"msg":"Input should be 'позитивна', 'нейтральна' or 'негативна'","input":"дуже погана","ctx":{"expected":"'позитивна', 'нейтральна' or 'негативна'"}}]}
```

- News item 1 was analyzed separately, and the task took the next 5 without analysis, so the statistics show `6`.
- In the job status, `mode` is the provider name (`llm.name`) and `source` is `"db"`: the news being analyzed come from the database.
- The `sentiment` filter has the type `Sentiment`, so a value outside the list is `422` before any query to the database.
- A `FakeLLM` without a script answers `Інше` / `нейтральна` ("Other" / "neutral"), so that the endpoints, the frontend and the bot can be developed without a key or a network. With `GEMINI_API_KEY` the same request returns a real analysis.

## Tests: what is real and what is replaced { #tests }

| Layer | File | Tests | What is replaced | What it checks |
|---|---|---:|---|---|
| unit | `tests/unit/test_llm.py` | 44 | the HTTP call of the SDK (`client.aio.models`, `messages`) | the model pool, error codes, retry of an overloaded model, timeouts, what goes into the request, Claude (`stop_reason`, short reasons); the breaker on fakeredis |
| unit | `tests/unit/test_analysis.py` | 20 | `FakeLLM` | the response check, retry, prompt injection, cache, `PROMPT_VERSION` |
| integration | `tests/integration/test_analyze_api.py` | 16 | `FakeLLM` through `dependency_overrides[get_llm_client]` | API, database, cache, breaker → `503`, rate limit, background task |
| live | `tests/live/test_llm_live.py` | 2 | nothing | a real provider; only `pytest -m llm` |

A fixture replaces the client and gives the test a script:

```python title="tests/integration/conftest.py (fragment)"
@pytest.fixture
def fake_llm() -> Iterator[FakeLLM]:
    """Step 7: the LLM client for the API is a FakeLLM with a script: fake_llm.replies.extend([...]); the calls are in fake_llm.calls."""
    fake = FakeLLM()
    app.dependency_overrides[get_llm_client] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_llm_client, None)
```

And the `client` fixture, after the application starts, sets `app.state.llm = FakeLLM()`: even with `GEMINI_API_KEY` in the environment, an ordinary run makes not a single paid call.

```python title="tests/integration/test_analyze_api.py (fragment)"
def test_breaker_opens_503_with_retry_after(client: TestClient, fake_llm: FakeLLM) -> None:
    news_id = create(client)
    fake_llm.replies.extend([LLMUnavailable("503")] * 5)
    statuses = [client.post(f"/api/news/{news_id}/analyze").status_code for _ in range(6)]
    assert statuses == [502] * 5 + [503]
    blocked = client.post(f"/api/news/{news_id}/analyze")
    assert 0 < int(blocked.headers["Retry-After"]) <= 300
    assert len(fake_llm.calls) == 5                               # after it opens, the provider is left alone
```

`pytest.ini` excludes `llm` from the ordinary run:

```ini title="pytest.ini (fragment)"
markers =
    unit: швидкі тести однієї функції чи класу — без бази, Redis і мережі
    integration: API разом з базою й Redis
    llm: справжні виклики LLM (потрібен ключ, витрачає квоту) — лише pytest -m llm
addopts = -m "not llm"
```

The marker descriptions say: `unit`, fast tests of one function or class without a database, Redis or network; `integration`, the API together with a database and Redis; `llm`, real LLM calls (needs a key, spends quota), only `pytest -m llm`.

```text
$ pytest -q -p no:cacheprovider
........................................................................ [ 37%]
........................................................................ [ 74%]
.................................................                        [100%]
193 passed, 2 deselected in 7.29s
$ mypy --strict news_hub
Success: no issues found in 15 source files
```

`2 deselected` are the two tests in `tests/live/`. Step 6 had 113 tests, now there are 193: +44 `test_llm.py`, +20 `test_analysis.py`, +16 `test_analyze_api.py`.

## The contract with the provider { #contract }

`FakeLLM` checks **our** code, but not whether the provider accepts **our request**. A fake will take any schema and any parameters.

??? question "Think: how can you check that Google accepts our request without having a key and without paying?"
    Use the order of checks on Google's side: it checks the **structure** of the request before the key. A wrong schema gives a `400` about the request; a correct one gives `400 API key not valid`. So an invalid key is a free way to learn that the rest of the request is correct.

```python title="tests/live/test_llm_live.py (fragment)"
@pytest.mark.asyncio
async def test_gemini_accepts_request_shape(caplog: pytest.LogCaptureFixture) -> None:
    """An invalid key → the request reached the key check, so Google accepted the schema and the parameters.

    The text of Google's answer is only in the log: the exception (and further on the API and the bot) carries a short reason with a code."""
    client = GeminiClient(api_key="invalid-key-for-contract-test", models=["gemini-2.5-flash"])
    with pytest.raises(LLMUnavailable) as error:
        try:
            await client.generate(build_prompt("Нацбанк знизив облікову ставку"), system=SYSTEM_PROMPT,
                                  schema=NewsAnalysis)
        finally:
            await client.aclose()                                # otherwise the aiohttp session outlives the event loop
    assert "API key not valid" in caplog.text and str(error.value) == "gemini відхилив запит (400)"
```

The test checks two things: Google got as far as checking the key (the **log** has "API key not valid"), and only a short reason went outward (the **exception** says `gemini відхилив запит (400)`, "gemini rejected the request").

Without a key but with a network, the contract test passes, and the test of a real answer is skipped:

```text
$ pytest -q -p no:cacheprovider -m llm
1 passed, 1 skipped, 193 deselected, 1 warning in 2.19s
```

The log of the contract test (`-o log_cli=true`):

```text
WARNING  news_hub:llm.py:159 gemini gemini-2.5-flash → 400 за 0.2 с: API key not valid. Please pass a valid API key.
```

With a key, `test_real_model_answers_valid_analysis` analyzes three headlines of the snapshot and checks not the text (it is different every time) but the contract: the answer passes `NewsAnalysis`, and the tokens are greater than zero. Why a contract test is needed: ["Find the mistake"](checkpoint.md#find-bug).

## Minimum dependency versions { #min-versions }

```text title="requirements.txt (new and changed)"
typing-extensions>=4.16  # Pydantic 2.14 вимагає 4.16 (anthropic 1.x — 4.14)
aiohttp>=3.10.10       # крок 7: google-genai звертається до aiohttp.ClientConnectorDNSError (з 3.10.10)
google-genai>=1.39     # крок 7: Gemini (client.aio + aclose, response_json_schema)
anthropic>=2.19        # крок 7: Claude (LLM_PROVIDER=claude: Haiku 5.5, output_config.effort) — перевірено з 2.19.0
httpx>=0.28.1          # HTTP-клієнт у прикладах (google-genai потребує ≥ 0.28.1)
httpx2>=2.0            # TestClient у Starlette 1.x (старіші версії беруть httpx); клієнт anthropic 1.x
```

The comments in this file say, in order: Pydantic 2.14 requires typing-extensions 4.16 (anthropic 1.x, 4.14); step 7: google-genai uses `aiohttp.ClientConnectorDNSError` (since 3.10.10); step 7: Gemini (`client.aio` + `aclose`, `response_json_schema`); step 7: Claude (`LLM_PROVIDER=claude`: Haiku 5.5, `output_config.effort`), checked from 2.19.0; the HTTP client in the examples (google-genai needs ≥ 0.28.1); `TestClient` in Starlette 1.x (older versions take httpx), and the anthropic 1.x client.

Each bound was found by a run on the minimum versions:

| Bound | What broke below it |
|---|---|
| `google-genai>=1.39` | before 1.22 there is no `response_json_schema` in `GenerateContentConfig`; before 1.39, no `client.aio.aclose()` (closing the HTTP session in `lifespan`) |
| `aiohttp>=3.10.10` | `google-genai` refers to `aiohttp.ClientConnectorDNSError` on a request error: with aiohttp 3.10.0–3.10.9 an `AttributeError` flew out instead of `LLMUnavailable`. The **contract test** on the minimum versions found it: with `FakeLLM` and an SDK mock you never get to this code |
| `anthropic>=2.19` | the version on which the Claude client was checked (`output_config` with `effort`) |
| `httpx>=0.28.1`, `typing-extensions>=4.16` | requirements of the libraries themselves: `httpx` for `google-genai`, `typing-extensions` for Pydantic 2.14. A lower bound in the file is not an installation error but an untruth: `uv` will install what the library requires anyway |

Minimum versions in CI are in [step 12](../12_ci_cd/index.md).

## Typical mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `try`/`except` in every endpoint | the copies drift apart, somewhere there is a `500` | one `exception_handler(LLMError)` |
| overriding `get_llm` in tests | the breaker is not checked | override `get_llm_client` |
| tests with `GEMINI_API_KEY` in the environment going to the network | paid calls in CI | `app.state.llm = FakeLLM()` in the fixture, `addopts = -m "not llm"` |
| trusting only the fake | a request that Google rejects passes all the tests | a contract test |
| batch analysis in one transaction | a failure on the 30th item undoes 29 paid ones | `COMMIT` after each |

## The rule { #rule }

!!! tip "Rule"
    In tests, replace an external service at the boundary (one dependency, `get_llm_client`), and keep everything between the boundary and the response (breaker, cache, database, rate limit) real. Turn the service's errors into HTTP in one handler (`502` / `503`, not `500`). And keep at least one contract test against the real API: a fake accepts any request.

## Summary { #summary }

1. **Three new endpoints** + filters and statistics; `NewsAnalysis` is both in the schema for the model and in the API response.
2. **`get_llm_client` → `get_llm`:** the client from `app.state` (because the background task needs it too), wrapped in a breaker.
3. **One `LLMError` handler:** `502` for "did not answer / answered the wrong thing", `503` + `Retry-After` for an open breaker.
4. **Batch analysis:** its own session, a `COMMIT` per news item, a stop on `CircuitOpen`.
5. **Tests:** 80 new ones, not a single paid call; the contract test needs no key, only a network.

## Check yourself { #check }

1. Why is the handler registered for `LLMError` and not for each subclass separately?
2. What happens to the batch task if one news item gets `InvalidLLMOutput`?
3. Why does `GET /api/analyze/jobs/{job_id}` answer `404` for a scrape job?
4. What does the contract test prove if it gets no model answer at all?

??? success "Answers"

    1. One handler catches all subclasses; a new subclass needs no new registration.
    2. `news_failed += 1`, the task goes on; only `CircuitOpen` stops it.
    3. The handler checks `job.kind != "analyze"`: it is a different type of job.
    4. That Google accepted the structure of the request (schema, parameters) and got as far as checking the key; otherwise the `400` would have been about the request.

**Next:** [Checkpoint](checkpoint.md).

**Official documentation:** [Testing Dependencies with Overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/), `dependency_overrides`; [Background Tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/), work after the response.

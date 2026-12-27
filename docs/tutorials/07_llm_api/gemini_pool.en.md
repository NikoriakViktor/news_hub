---
title: "Gemini API in Python: Async Client and Fallback Models"
description: "How to call the Gemini API asynchronously in FastAPI: client.aio, one client per application, a fallback model after 429 and 503, which errors not to retry."
---

# Gemini API in Python: Async Client and Fallback Models

**In short.** In FastAPI call Gemini through the asynchronous `client.aio`, otherwise one request stops the whole server. After errors `404`, `429` or `5xx` try the next model in the list. Do not retry `400`, `401` and `403`: this is a mistake in the request or the key, and a second attempt gives the same.

> Step 7 · chapter 2 of 7. Code: [`news_hub/llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/llm.py) (`GeminiClient`, `AnthropicClient`), tests: [`tests/unit/test_llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/unit/test_llm.py).
> Examples: [`examples/llm_api/blocking_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/blocking_demo.py), [`examples/llm_api/pool_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/pool_demo.py).
> Theory: [Part IV. Async](../../04_async/README.md), [LLM API: choosing a model](../../09_integrations/llm_api.md#model-choice).

> **What you will take away from this chapter.** You will see on a stopwatch why a synchronous call to a model stops the whole server, and you will replace it with the asynchronous client `client.aio`, one for the whole application. You will learn to read a provider error by its **code** and to decide: try another model, retry this one, or give up at once. And you will see how the Claude client implements the same interface.

## The task { #task }

A call to a model takes seconds. While it is going on, the server has to answer other requests: Dmytro is scrolling the feed, the bot is asking for news, a background task is saving a scrape. And when the model does not answer (quota, overload, timeout), it is worth trying another one: every Gemini model has its **own** quota.

But not always. If the fault is in **our** request or key, another model gets the same thing and answers the same way. Walking through the pool then only adds delay.

## Plain Python first { #plain-python }

The starter code of the bot called the synchronous SDK in a thread and created a new client every time:

```python title="ai_service.py (starter code, shortened)"
text = await asyncio.to_thread(_call_gemini_sync, model, conversation, sys_prompt)

def _call_gemini_sync(model: str, prompt: str, system_prompt: str) -> str:
    client = genai.Client(api_key=config.GEMINI_API_KEY,
                          http_options=genai_types.HttpOptions(timeout=_HTTP_TIMEOUT_MS))
    response = client.models.generate_content(model=model, contents=prompt, config=...)
    return response.text
```

Why a thread here? Because without it the synchronous call would stop the **whole** event loop. Let us check on a stopwatch: three simultaneous "requests to a model" of 0.5 s each, with `sleep` imitating the model, [`blocking_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/blocking_demo.py):

```python title="examples/llm_api/blocking_demo.py (fragment)"
async def blocking_call() -> None:
    time.sleep(0.5)                 # a synchronous SDK: the event loop stands still


async def async_call() -> None:
    await asyncio.sleep(0.5)        # client.aio: while we wait, the loop serves others


async def thread_call() -> None:
    await asyncio.to_thread(time.sleep, 0.5)   # the starter code: a synchronous SDK in a thread
```

??? question "Think: how long will three simultaneous calls take in each of the three variants?"
    ```text
    $ python examples/llm_api/blocking_demo.py
    time.sleep у корутині:  1.50 с
    asyncio.to_thread:      0.50 с
    await asyncio.sleep:    0.50 с
    ```

    In the output, `у корутині` means "in a coroutine". A synchronous call in a coroutine runs the requests **one after another**: 3 × 0.5 s. All that time the server answers nobody, not even `/health`. A thread saves the situation, but at the price of a separate OS thread for every call. An asynchronous call gives the same result without threads: while we wait for the network, the event loop serves others.

## The problem { #problem }

The starter code has two separate pains:

1. **A thread where it is not needed.** `google-genai` has an asynchronous client (`client.aio`). A thread is only a workaround, with its own price (the thread pool is limited).
2. **A new client for every call.** Each `genai.Client(...)` is a new HTTP connection: a TCP handshake and TLS every time. And nobody ever closes the client.

The third pain is about failures: the starter code recognized an error by the **words** in the exception text. The provider may change the text at any time; the code, no.

## The idea: a queue to see a doctor { #idea }

Imagine a clinic with four general practitioners. You are booked with the first one, but:

- their **office hours are over** (quota, `429`): you go to the next one, who has their own schedule;
- there is **a queue in the corridor** (overload, `503`): you go to the next one; and if all are busy, you may look in at the first once more, the queue may have cleared;
- **the doctor has moved** to another hospital (the model was removed, `404`): on to the next;
- you **have no passport** (an invalid key, `400`/`401`/`403`): no doctor will see you. Going to all four is a waste of time.

| The clinic | `GeminiClient` |
|---|---|
| the list of doctors in order | `MODEL_POOL` or `GEMINI_MODELS` |
| "office hours are over", "a queue", "moved" | `429`, `5xx`, `404` → the next model |
| "the queue may have cleared" | `503` / `504` → one retry of the first overloaded model after a pause |
| "no passport" | `400` / `401` / `403` → `LLMUnavailable` at once |
| the phone number of the front desk, not a new registration every time | one `genai.Client` per application |

## Change 1: `client.aio` and one client per application { #aio }

```python title="news_hub/llm.py (fragment)"
# Fast models first: each has its own quota, so when one has used up its limit (429) or is overloaded (503),
# the next one may still answer. Models age: gemini-2.0-* already return 404 (checked on 10.12.2026).
# Google itself moves the "-latest" aliases to a fresh model, so the pool ages more slowly.
# Override without changing the code: GEMINI_MODELS=model1,model2.
MODEL_POOL: list[str] = ["gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.5-flash", "gemini-2.5-flash"]
```

```python title="news_hub/llm.py — GeminiClient.__init__"
class GeminiClient:
    name = "gemini"

    def __init__(self, api_key: str, models: Iterable[str] = MODEL_POOL, timeout: float = LLM_TIMEOUT,
                 max_tokens: int = LLM_MAX_TOKENS) -> None:
        self.models = list(models)
        self.max_tokens = max_tokens
        self.timeout = timeout
        # One client for the whole application: it keeps a pool of HTTP connections
        # api_version is explicit: google-genai 3.0 changed the default version from v1beta to v1, and the book (structured
        # output with response_json_schema, the model pool) was checked on v1beta
        self._client = genai.Client(api_key=api_key,
                                    http_options=genai_types.HttpOptions(api_version="v1beta",
                                                                         timeout=int(timeout * 1000)))
```

- **The client is created once**, in `make_llm()`, which `lifespan` calls. It keeps a pool of HTTP connections and reuses them.
- **The timeout in `HttpOptions` is in milliseconds:** `LLM_TIMEOUT=30` seconds → `30000`.
- **`api_version="v1beta"` is explicit:** a new SDK version changed the default API version. An explicit value protects you from a library update quietly changing the behavior.

The call itself:

```python title="news_hub/llm.py — GeminiClient.generate (the main part)"
                response = await self._client.aio.models.generate_content(model=model, contents=prompt,
                                                                          config=config)
            ...
            usage = response.usage_metadata
            reply = LLMReply(
                text=response.text or "", model=model,
                input_tokens=(usage.prompt_token_count or 0) if usage else 0,
                # the model's "thoughts" (thinking) are billed as output tokens
                output_tokens=((usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0))
                if usage else 0,
            )
```

- `await self._client.aio.models.generate_content(...)` does not block the event loop, so `asyncio.to_thread` is not needed.
- `response.text or ""`: a blocked or cut-off answer has `text=None`. An empty string will later fail `NewsAnalysis`, and that will be visible ([chapter 3](json_schema.md)), not a "quiet `None`".
- `output_tokens` = candidates + "thoughts" (*thinking*): modern models "think" before answering, and those tokens are on the bill too.

The client lives as long as the application: on shutdown `lifespan` calls `await app.state.llm.aclose()`, like `redis.aclose()` in step 4:

```python title="news_hub/llm.py — GeminiClient.aclose"
    async def aclose(self) -> None:
        await self._client.aio.aclose()
```

??? question "Think: what happens if you do not close the client on shutdown?"
    The unclosed aiohttp session of the SDK "outlives" the event loop, and Python 3.10 prints `RuntimeError: Event loop is closed` on exit. That is also why the contract test ([chapter 7](endpoints_and_tests.md#contract)) closes the client in `finally`. The test `test_clients_close_http_sessions` checks that `aclose` of both clients really closes their HTTP sessions.

## Change 2: which error, which action { #errors }

We recognize an error by its **code** (`APIError.code`), not by the words in the exception text:

```python title="news_hub/llm.py (fragment)"
# Codes after which it is worth trying another model: 404 means the model was removed, 429 quota, 5xx overload
RETRY_NEXT_MODEL = {404, 408, 429, 500, 502, 503, 504}
# 503/504 mean the model is overloaded "right now": a moment later it often answers. So before giving up,
# we try the first overloaded model again: once, after a short pause, and only if it fits into the timeout.
RETRY_SAME_MODEL = {503, 504}
RETRY_BACKOFF = 1.0                                             # seconds of pause before the retry
```

| Code | What happened | Action |
|---|---|---|
| `404` | the model was removed or renamed | the next model of the pool |
| `408` | a timeout on the provider's side | the next one |
| `429` | the model's quota is used up | the next one: each model has its own quota |
| `500`, `502` | a provider error | the next one |
| `503`, `504` | the model is overloaded "right now" | the next one; if the pool did not help, **one** retry of the first such model after a pause |
| timeout, broken connection | the network | the next one |
| `400`, `401`, `403` | **our** request: an invalid schema, the key, access | `LLMUnavailable` at once: another model would get the same request and the same key |

The loop that implements the table:

```python title="news_hub/llm.py — GeminiClient.generate (the loop of attempts)"
        failures: list[str] = []
        attempts = list(self.models)          # the queue of attempts: the retry of an overloaded model is appended at the end
        retried = False
        began = time.monotonic()
        for index, model in enumerate(attempts):
            if index >= len(self.models):     # this is the retry: pause, but within the budget of one timeout
                if time.monotonic() - began + RETRY_BACKOFF > self.timeout:
                    break
                await asyncio.sleep(RETRY_BACKOFF)
            start = time.perf_counter()
            try:
                response = await self._client.aio.models.generate_content(model=model, contents=prompt,
                                                                          config=config)
            except genai_errors.APIError as error:
                failures.append(f"{model}: {error.code}")
                logger.warning("gemini %s → %s за %.1f с: %s", model, error.code, time.perf_counter() - start,
                               error.message)
                if error.code not in RETRY_NEXT_MODEL:
                    # the provider's details go only to the log; outward, a short reason
                    raise LLMUnavailable(f"gemini відхилив запит ({error.code})") from error
                if error.code in RETRY_SAME_MODEL and not retried:
                    attempts.append(model)
                    retried = True
                continue
            except NETWORK_ERRORS as error:                 # a timeout, a broken connection
                failures.append(f"{model}: {type(error).__name__}")
                logger.warning("gemini %s → %s", model, type(error).__name__)
                continue
            ...                                              # success: LLMReply, a line in the log, return
        # The list of models and codes is for a person reading the log, not for a user of the bot
        logger.warning("gemini: жодна модель не відповіла: %s", ", ".join(failures))
        raise LLMUnavailable("моделі Gemini зараз недоступні")
```

Let us read the three decisions hidden in the loop:

- **`attempts` is a queue that can grow.** The first overloaded model (`503`/`504`) is appended at the end once (`retried`). So a pool of 4 models gives no more than 5 attempts.
- **The retry does not go beyond the timeout.** Before retrying we check whether it fits into `self.timeout` counted from the start of the call. No time left means we give up at once.
- **Details go to the log, a short reason goes outward.** The text of the provider's error (`error.message`) and the list of models go only to the log. The exception, and with it the API response and the bot's message, says briefly: `gemini відхилив запит (400)` ("gemini rejected the request") or `моделі Gemini зараз недоступні` ("the Gemini models are unavailable right now"). A user does not need to know model names and Google's internal messages.

Step by step, two requests with different failures:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph A1 ["request A, attempt 1: gemini-3.5-flash-lite"]
        direction LR
        a1["503 overload"] --> a1r["in RETRY_NEXT_MODEL<br>→ next"]
    end
    subgraph A2 ["request A, attempt 2: gemini-flash-lite-latest"]
        direction LR
        a2["429 quota"] --> a2r["→ next"]
    end
    subgraph A3 ["request A, attempt 3: gemini-3.5-flash"]
        direction LR
        a3["200 JSON"] --> a3r["LLMReply<br>model = gemini-3.5-flash"]
    end
    subgraph B1 ["request B, attempt 1: gemini-3.5-flash-lite"]
        direction LR
        b1["400 API key not valid"] --> b1r["our request is wrong<br>LLMUnavailable, no walk through the pool"]
    end

    A1 --> A2 --> A3
    A3 ~~~ B1

    class a1,a2 warning
    class a1r,a2r step
    class a3,a3r success
    class b1,b1r error
```

## The result: scenarios without a network { #result }

A real `GeminiClient`, but its `client.aio.models` is replaced with an object that raises the errors we give it; the tests in `test_llm.py` do the same. The pause before the retry is switched off in the demo (`RETRY_BACKOFF = 0`), [`pool_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/pool_demo.py):

```text
$ python examples/llm_api/pool_demo.py
MODEL_POOL: ['gemini-3.5-flash-lite', 'gemini-flash-lite-latest', 'gemini-3.5-flash', 'gemini-2.5-flash']

===== 503, 429, ok =====
WARNING news_hub: gemini gemini-3.5-flash-lite → 503 за 0.0 с: provider says 503
WARNING news_hub: gemini gemini-flash-lite-latest → 429 за 0.0 с: provider says 429
INFO news_hub: gemini gemini-3.5-flash: 120+55 токенів за 0.0 с
reply: gemini-3.5-flash 120 55
tried: ['gemini-3.5-flash-lite', 'gemini-flash-lite-latest', 'gemini-3.5-flash']
```

`120+55`: the fake response has `prompt_token_count=120`, `candidates_token_count=40`, `thoughts_token_count=15`; the "thoughts" were added to the output tokens. In the logs, `токенів за … с` means "tokens in … s".

??? question "Think: the first model answered `400`, and the second would certainly answer `200`. How many models will the client try?"
    One:

    ```text
    ===== 400 — наш запит хибний =====
    WARNING news_hub: gemini gemini-3.5-flash-lite → 400 за 0.0 с: provider says 400
    LLMUnavailable: gemini відхилив запит (400)
    tried: ['gemini-3.5-flash-lite']
    ```

    The scenario is headed "400, our request is wrong". `400` is an error in the request or the key. The second model would get the same request with the same key. The idea that "the second would certainly answer" in the demo scenario is artificial; in real life it would answer `400` too.

When all the models have used up their quota (the scenario heading says "all busy"):

```text
===== усі зайняті (429) =====
WARNING news_hub: gemini gemini-3.5-flash-lite → 429 за 0.0 с: provider says 429
WARNING news_hub: gemini gemini-flash-lite-latest → 429 за 0.0 с: provider says 429
WARNING news_hub: gemini gemini-3.5-flash → 429 за 0.0 с: provider says 429
WARNING news_hub: gemini gemini-2.5-flash → 429 за 0.0 с: provider says 429
WARNING news_hub: gemini: жодна модель не відповіла: gemini-3.5-flash-lite: 429, gemini-flash-lite-latest: 429, gemini-3.5-flash: 429, gemini-2.5-flash: 429
LLMUnavailable: моделі Gemini зараз недоступні
tried: ['gemini-3.5-flash-lite', 'gemini-flash-lite-latest', 'gemini-3.5-flash', 'gemini-2.5-flash']
```

The log knows everything: which model refused and with which code. The last lines say "gemini: no model answered" and, in the exception, "the Gemini models are unavailable right now". The exception says it briefly.

??? question "Think: why is there no retry of the same model on `429`, but there is one on `503`?"
    `429` means "the quota is used up". A second later it will not be back: quotas are counted per minute and per day. `503` means "overloaded right now": a moment later the model often answers. The run (the heading says "the first is overloaded, the rest 429, retry of the first"):

    ```text
    ===== перша перевантажена (503), решта 429, повтор першої =====
    WARNING news_hub: gemini gemini-3.5-flash-lite → 503 за 0.0 с: provider says 503
    WARNING news_hub: gemini gemini-flash-lite-latest → 429 за 0.0 с: provider says 429
    WARNING news_hub: gemini gemini-3.5-flash → 429 за 0.0 с: provider says 429
    WARNING news_hub: gemini gemini-2.5-flash → 429 за 0.0 с: provider says 429
    INFO news_hub: gemini gemini-3.5-flash-lite: 120+55 токенів за 0.0 с
    reply: gemini-3.5-flash-lite 120 55
    tried: ['gemini-3.5-flash-lite', 'gemini-flash-lite-latest', 'gemini-3.5-flash', 'gemini-2.5-flash', 'gemini-3.5-flash-lite']
    ```

    The fifth attempt is the same first model, and this time it answered. There is only one retry: the test `test_gemini_retry_only_once` checks that even when all the answers are `503`, there are exactly "pool + 1" attempts.

A network timeout is also a reason to move on (the heading says "network timeout, then ok"):

```text
===== тайм-аут мережі, потім ok =====
WARNING news_hub: gemini gemini-3.5-flash-lite → TimeoutError
INFO news_hub: gemini gemini-flash-lite-latest: 120+55 токенів за 0.0 с
reply: gemini-flash-lite-latest 120 55
tried: ['gemini-3.5-flash-lite', 'gemini-flash-lite-latest']
```

And this is what the real Gemini API looks like with a deliberately invalid key (the server of the step with `GEMINI_API_KEY=invalid-demo-key`):

```text
$ curl -X POST localhost:8000/api/news/7/analyze
{"detail":"провайдер LLM недоступний: gemini відхилив запит (400)"}
# журнал сервера
11:17:42 WARNING news_hub: gemini gemini-3.5-flash-lite → 400 за 0.2 с: API key not valid. Please pass a valid API key.
```

The answer says "the LLM provider is unavailable: gemini rejected the request (400)", and the comment in the output means "server log". Gemini answers an invalid key with code **400** (`INVALID_ARGUMENT`), not `401`. So the decision "move on or not" is made by code, and the table of codes is checked against the provider's real responses, not memory. The contract test `test_gemini_accepts_request_shape` ([chapter 7](endpoints_and_tests.md#contract)) checks exactly this answer.

## Network failures: which exception exactly { #network }

The SDK goes to the network through `aiohttp` if it is installed (in `news_hub` it is, because of the scraper from step 2), otherwise through `httpx` (google-genai 1.x–2.x) or `httpx2` (google-genai 3.x: a fork of `httpx` with the same exception classes). So a "timeout" comes as different exceptions:

```python title="news_hub/llm.py (fragment)"
# Network failures: the SDK goes through aiohttp if it is installed (it is, in our case), otherwise through httpx
# (google-genai < 3) or httpx2 (google-genai 3.x: a fork of httpx with the same exception classes).
# The aiohttp timeout is TimeoutError (in 3.10, asyncio.TimeoutError, a separate class).
try:
    import httpx2
    _HTTPX2_ERRORS: tuple[type[BaseException], ...] = (httpx2.TransportError,)
except ImportError:                                  # google-genai < 3 and no httpx2
    _HTTPX2_ERRORS = ()
NETWORK_ERRORS: tuple[type[BaseException], ...] = (TimeoutError, asyncio.TimeoutError, aiohttp.ClientError,
                                                    httpx.TransportError, *_HTTPX2_ERRORS)
```

A check against the real API with a timeout of 1 ms (the key is invalid, and the request has no time to arrive anyway):

```text
>>> await GeminiClient("invalid-key", models=["gemini-2.5-flash", "gemini-flash-lite-latest"], timeout=0.001).generate(...)
WARNING news_hub: gemini gemini-2.5-flash → TimeoutError
WARNING news_hub: gemini gemini-flash-lite-latest → TimeoutError
WARNING news_hub: gemini: жодна модель не відповіла: gemini-2.5-flash: TimeoutError, gemini-flash-lite-latest: TimeoutError
LLMUnavailable: моделі Gemini зараз недоступні
```

??? question "Think: the first version of this code caught only `httpx.TransportError`. The tests with a mocked SDK were green. What would happen on a real timeout?"
    The `TimeoutError` from aiohttp would fly past the `except`, all the way to a `500 Internal Server Error` for the API client. The SDK mock would not show it: a mock raises the exception **you** gave it, not the one the real library raises. Only a run against the real API found it. Now the test `test_gemini_network_error_falls_back` checks all four variants: `TimeoutError`, `asyncio.TimeoutError`, `aiohttp.ServerDisconnectedError`, `httpx.ReadTimeout`.

The list of models changes: models are retired (`gemini-2.0-*` already answer `404`), so `404` also means "the next model". The test `test_model_pool_is_current` makes sure no outdated models are left in the pool and that there is at least one `-latest` alias. The pool can be set without changing the code: `GEMINI_MODELS=gemini-3.5-flash-lite,gemini-2.5-flash`. Current names are on the [Gemini models](https://ai.google.dev/gemini-api/docs/models) page.

## The same interface: Claude { #anthropic }

`AnthropicClient` implements the same protocol through the official `anthropic` SDK. It serves two values of `LLM_PROVIDER`: `claude` (the default model is `claude-haiku-5-5`, `effort: low`) and `anthropic` (the model comes only from `ANTHROPIC_MODEL`).

```python title="news_hub/llm.py — AnthropicClient (fragment)"
class AnthropicClient:
    """Claude through the official `anthropic` SDK (AsyncAnthropic). No temperature/top_p/top_k and no prefill:
    Haiku 5.5 answers 400 to them; the depth of the answer is set by `output_config.effort`."""

    name = "anthropic"

    def __init__(self, api_key: str, model: str, timeout: float = LLM_TIMEOUT,
                 max_tokens: int = LLM_MAX_TOKENS, effort: Effort | None = None, name: str = "anthropic") -> None:
        self.model = model
        self.max_tokens = max_tokens
        self.effort = effort
        self.name = name
        # the SDK itself retries on 429/5xx and a broken connection (max_retries), so there is no retry loop of our own;
        # timeout applies to one attempt, as with Gemini (LLM_TIMEOUT)
        self._client = anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout, max_retries=2)

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel]) -> LLMReply:
        # structured outputs: the answer is JSON by schema (transform_schema adapts the Pydantic schema);
        # this does not cancel the Pydantic check after the answer: that is the trust boundary
        output_config: OutputConfigParam = {"format": {"type": "json_schema",
                                                       "schema": anthropic.transform_schema(schema)}}
        if self.effort is not None:
            output_config["effort"] = self.effort
        try:
            response = await self._client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config=output_config,
            )
        # from specific to general: each class gets its own conclusion (and its own line in the log)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
            raise self._unavailable(error, f"ключ не прийнято ({error.status_code})") from error
        except anthropic.RateLimitError as error:
            raise self._unavailable(error, "ліміт запитів (429)") from error
        except anthropic.InternalServerError as error:                 # 5xx, including 529 "overloaded"
            raise self._unavailable(error, f"сервіс перевантажений ({error.status_code})") from error
        except anthropic.APIStatusError as error:                      # 400, 404 (no such model) and others
            raise self._unavailable(error, f"відхилив запит ({error.status_code})") from error
        except anthropic.APIConnectionError as error:                  # network, timeout (APITimeoutError)
            raise self._unavailable(error, "немає з'єднання") from error
        # stop_reason comes before reading the text: a refusal or cut-off JSON is not an answer
        if response.stop_reason == "refusal":
            raise InvalidLLMOutput(f"{self.name}: модель відмовилась відповідати")
        if response.stop_reason == "max_tokens":
            raise InvalidLLMOutput(f"{self.name}: відповідь обрізано (max_tokens)")
        text = "".join(block.text for block in response.content if block.type == "text")
        return LLMReply(text=text, model=response.model, input_tokens=response.usage.input_tokens,
                        output_tokens=response.usage.output_tokens)
```

The ideas are the same, but with the tools of another SDK:

- **The SDK does the retries** (`max_retries=2` on `429`, `5xx` and a broken connection), so there is no loop of our own.
- **Typed exceptions instead of codes.** `anthropic` has a separate class for each category of error; `except` goes from specific to general, and every branch gives a short reason outward and the details to the log (`_unavailable`).
- **`stop_reason` before reading the text.** If the model refused (`refusal`) or the answer was cut off at `max_tokens`, the text is not complete JSON. That is `InvalidLLMOutput` (the model **answered**, just not what was needed), not `LLMUnavailable`.

??? question "Think: why is a model's refusal `InvalidLLMOutput` and not `LLMUnavailable`? Isn't it all the same?"
    No, and it matters for the breaker ([chapter 5](circuit_breaker.md)). `LLMUnavailable` means "the provider did not answer", and the breaker counts such failures so that after a series of them it stops bothering a service that is down. A refusal is an **answer**: the service works. Switching analysis off because the model refused to analyze one odd headline would be a mistake. The test `test_claude_stop_reason_is_invalid_output` checks both `stop_reason` values.

| | Gemini | Claude |
|---|---|---|
| system instruction | `system_instruction=` in `GenerateContentConfig` | `system=` |
| content | `contents=prompt` | `messages=[{"role": "user", "content": prompt}]` |
| response schema | `response_json_schema=schema.model_json_schema()` | `output_config={"format": {"type": "json_schema", …}}` |
| failure | model pool, decision by code, one retry of an overloaded model | the SDK retries itself (`max_retries=2`), then `LLMUnavailable` with a short reason |
| refusal, cut-off answer | empty `text` → fails `NewsAnalysis` | `stop_reason` → `InvalidLLMOutput` at once |
| tokens | `usage_metadata.prompt_token_count`, `candidates_token_count + thoughts_token_count` | `usage.input_tokens`, `usage.output_tokens` |

The difference between providers stays inside the class. The rest of `news_hub` does not see it. You switch with variables: `LLM_PROVIDER=claude ANTHROPIC_API_KEY=…`.

## Typical mistakes { #mistakes }

| Mistake | Symptom | The right way |
|---|---|---|
| a synchronous SDK in `async def` | the server "freezes" for the time of the model call | `client.aio` |
| a new client for every call | new TCP+TLS connections, unclosed sessions | one client in `lifespan`, `aclose()` on shutdown |
| recognizing an error by its text | the logic breaks when the provider changes the text | by code (`error.code`) or exception class |
| walking the pool on `400`/`401` | 4× the delay, the same result | `LLMUnavailable` at once |
| catching only one class of network errors | a timeout → `500` | `NETWORK_ERRORS` with all the classes |
| the provider's message in the `detail` of the response | the user sees Google's internal details | details to the log, a short reason outward |

## The rule { #rule }

!!! tip "Rule"
    An asynchronous SDK means one client per application, created in `lifespan` and closed there. Sort out a provider error by its **code** (or exception class): "try another model" only when another model really can answer (quota, overload, network); an error in your request or key is an exception at once. Details go to the log, a short reason goes outward.

## Summary { #summary }

1. **A synchronous call in a coroutine stops the whole server**; `client.aio` does not, and no threads are needed.
2. **One client per application**, closed in `lifespan`.
3. **The error code decides the action:** `404`/`408`/`429`/`5xx`/network → the next model; `503`/`504` → also one retry after a pause within the timeout; `400`/`401`/`403` → an exception at once.
4. **Claude follows the same protocol:** the SDK does the retries, exception classes instead of codes, `stop_reason` before the text.

## Check yourself { #check }

1. Why does `asyncio.to_thread` "work" and yet is worse than `client.aio`?
2. A pool of 4 models, all answering `503`. How many attempts will there be and why?
3. Why does the `detail` of the API response not contain the text "API key not valid", although Google sent it?
4. Why is there no retry of the same model on `429`?

??? success "Answers"

    1. Every call takes an OS thread from a limited pool; an asynchronous call only waits for the network in the event loop, without threads.
    2. Five: the four models of the pool and one retry of the first overloaded one (`RETRY_SAME_MODEL`), if it fits into the timeout.
    3. The provider's details go only to the log; the exception (and with it `detail`) contains the short reason `gemini відхилив запит (400)`.
    4. A quota does not come back in a second; a retry would only waste time. `503` is a temporary overload, which is why it is retried.

**Next:** [LLM Structured Output with Pydantic: Schema and Retry](json_schema.md): how to make the model answer with exactly four fields, and what to do when it still answers wrongly.

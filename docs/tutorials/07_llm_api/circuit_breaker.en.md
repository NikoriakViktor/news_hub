---
title: "Circuit Breaker in Python: Example with Redis and FastAPI"
description: "What a circuit breaker is and how to build one in Python: a failure counter in Redis with INCR, a pause, 503 with Retry-After and a wrapper for a client."
---

# Circuit Breaker in Python: Example with Redis and FastAPI

**In short.** A circuit breaker is a fuse: after several failures in a row the application stops calling the service for a while and answers `503` with `Retry-After` at once. Keep the counter in Redis and increase it with `INCR`: other workers cannot see process memory, and a `GET` plus `SET` pair loses failures.

> Step 7 · chapter 5 of 7. Code: [`news_hub/llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/llm.py) (`CircuitBreaker`, `GuardedLLM`), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/api.py) (`get_llm`, the `LLMError` handler).
> Examples: [`examples/llm_api/breaker_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/breaker_demo.py), [`examples/llm_api/api_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/api_demo.py).
> Theory: [Part VI. Middleware, cache, background tasks](../../06_middleware_cache_jobs/README.md); rate limit on `INCR`, [step 4](../04_middleware_redis/rate_limit.md#two-commands).

!!! tip "Interactive diagram"
    [LLM analysis of a news item: provider, response check, circuit breaker](../../interactive/llm_analysis_flow.html){ target=_blank }

> **What you will take away from this chapter.** You will understand why retries and a model pool do not help when the provider is down for minutes, and you will put in a "breaker": after a series of failures the application leaves the provider alone for a few minutes and answers `503` with `Retry-After` at once. You will see why a counter in the process memory is not good enough, why `GET` + `SET` loses failures on a real Redis, and how to wrap any client in a breaker without changing the code that calls it.

## The task { #task }

The model pool and the retries from [chapter 2](gemini_pool.md) save you from a **short** failure: one model is busy, another answers. But if Gemini is down entirely, every analysis request will walk the whole pool: 4 models + a retry, each attempt with a timeout of up to 30 s. Clients wait, the server holds connections, and the provider, which is overloaded already, gets even more requests. A background task over 20 news items will walk the whole pool 20 times.

A **circuit breaker** stops calling the provider for a few minutes after a series of failures and answers `503` at once. When the pause is over, it tries again.

## The idea: the breaker in the fuse box { #idea }

The fuse box of a house has an automatic breaker. While all is well, it is **closed**: the current flows. When there is a short circuit, the breaker **trips**: no current, and the appliances do not burn. After a while you try switching it on again, and if the problem is fixed, the light is back.

| The fuse box | The breaker in News Hub |
|---|---|
| the breaker is closed, the current flows | there is no key `cb:llm:open`, we call the provider |
| several short circuits in a row and it trips | 5 failures (`LLMUnavailable`) within 300 s → `SET cb:llm:open EX 300` |
| while tripped, the appliances get no current | `CircuitOpen` → `503` without calling the provider |
| a sign "try again in 5 minutes" | the `Retry-After` header |
| switching it on again | the TTL has expired, the key vanished by itself, the next request goes to the provider |

The breaker itself does not know what appliances are plugged in. In the same way the breaker does not know whether Gemini or Claude is behind it.

## Plain Python first { #plain-python }

The first idea is a counter in the process memory. Here is such a "switch": [`breaker_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/breaker_demo.py):

```python title="examples/llm_api/breaker_demo.py (fragment)"
class MemoryBreaker:
    """The first idea: a counter in the process memory."""

    def __init__(self, threshold: int = 5, cooldown: float = 300) -> None:
        self.failures, self.threshold, self.cooldown, self.open_until = 0, threshold, cooldown, 0.0

    def allowed(self) -> bool:
        return time.monotonic() >= self.open_until

    def failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.open_until, self.failures = time.monotonic() + self.cooldown, 0
```

In production the application runs as several processes (uvicorn workers, and in step 11 several containers). Let us model two processes and six failures spread randomly between them:

??? question "Think: six failures in a row with a threshold of 5. Will the switch open?"
    ```text
    $ python examples/llm_api/breaker_demo.py
    --- лічильник у пам'яті: два процеси застосунку ---
    6 збоїв, по 3 на процес → A відкритий: False | B відкритий: False
    ```

    The output says "a counter in memory: two application processes" and "6 failures, 3 per process → A open: False | B open: False". No. Each process saw only three of the six failures. The provider is down, and both processes keep pestering it. Even worse: after a restart the counter is reset.

The conclusion: the state of the switch has to be **shared** by all processes and survive a restart. News Hub already has Redis for this.

## The problem: a counter in Redis can be broken too { #incr }

Let us move the counter into Redis. The starter code of the bot did this: read (`GET`), add one, write (`SETEX`). Let us check on a real Redis 7: 20 coroutines "record a failure" at the same time, some with `GET` + `SET`, others with `INCR`:

```python title="examples/llm_api/breaker_demo.py (fragment)"
    async def get_then_set() -> None:
        value = int(await redis.get("demo:getset") or 0)
        await redis.set("demo:getset", value + 1, ex=60)

    await asyncio.gather(*(get_then_set() for _ in range(20)))
    await asyncio.gather(*(redis.incr("demo:incr") for _ in range(20)))
```

??? question "Think: 20 failures. What will each counter show?"
    ```text
    $ REDIS_URL=redis://localhost:6379/5 python examples/llm_api/breaker_demo.py
    --- гонка лічильника --- справжній Redis
    20 одночасних збоїв → GET, потім SET: 3
    20 одночасних збоїв → INCR:           20
    ```

    The output says "the race of the counter, a real Redis", "20 simultaneous failures → GET then SET: 3" and "→ INCR: 20". Between `GET` and `SET` there is a network. 20 coroutines read almost the same number and wrote the same "+1". A threshold of "5 failures" on such a counter would trigger around the 30th failure, not the 5th, exactly when the provider is down and requests pour in together.

    `INCR` is a single command that Redis executes atomically: read, add and write without interruption. No failure is lost. The same principle as in the rate limit of [step 4](../04_middleware_redis/rate_limit.md#two-commands).

On fakeredis you cannot see the difference: it does not give up control between commands, so the race does not happen:

```text
$ python examples/llm_api/breaker_demo.py
--- гонка лічильника --- fakeredis
20 одночасних збоїв → GET, потім SET: 20
20 одночасних збоїв → INCR:           20
```

So the test `test_breaker_counts_concurrent_failures` checks the property (`"20"` and a TTL within `window`) rather than reproducing the race.

## Change 1: the state in Redis { #breaker }

```python title="news_hub/llm.py — CircuitBreaker"
class CircuitBreaker:
    """N failures in a row (within `window` seconds) → "open" for `cooldown` seconds: the provider is not called.

    Closed ─N failures→ Open ─TTL expired→ Closed (the key vanished by itself). A success resets the counter.
    The counter is INCR (atomic): with simultaneous failures none is lost.
    """

    def __init__(self, redis: Redis, name: str = "llm", threshold: int = 5, window: int = 300,
                 cooldown: int = 300) -> None:
        self._redis = redis
        self.threshold, self.window, self.cooldown = threshold, window, cooldown
        self.failures_key, self.open_key = f"cb:{name}:failures", f"cb:{name}:open"

    async def retry_after(self) -> int:
        """0 means closed (calls allowed); >0 means open, that many seconds left."""
        try:
            ttl: int = await self._redis.ttl(self.open_key)
        except RedisError:
            logger.warning("breaker: Redis недоступний — вважаємо закритим")
            return 0                              # Redis went down: we do not switch the LLM off for that
        return max(ttl, 0)

    async def record_failure(self) -> None:
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(self.failures_key)
                pipe.expire(self.failures_key, self.window, nx=True)     # the window starts at the first failure
                failures, _ = await pipe.execute()
            if failures >= self.threshold:
                await self._redis.set(self.open_key, 1, ex=self.cooldown)
                await self._redis.delete(self.failures_key)             # after the pause, count from scratch
                logger.error("breaker: відкрито після %s збоїв на %s с", failures, self.cooldown)
        except RedisError:
            logger.warning("breaker: Redis недоступний — збій не записано")

    async def record_success(self) -> None:
        try:
            await self._redis.delete(self.failures_key)
        except RedisError:
            pass
```

| Parameter / key | Value | What it means |
|---|---|---|
| `threshold` | `5` | this many failures open the breaker |
| `window` | `300` s | the TTL of the counter, from the **first** failure (`EXPIRE … NX`) |
| `cooldown` | `300` s | how long the breaker stays open |
| `cb:llm:failures` | a number | the failure counter |
| `cb:llm:open` | `1` with a TTL | "open"; the `TTL` of the key is `Retry-After` |

Let us read the key lines:

- **`pipeline(transaction=True)`**: `INCR` and `EXPIRE` go as one transaction (`MULTI … EXEC`). If the process dies between them, no counter without a TTL is left to live forever.
- **`expire(..., nx=True)`**: the TTL is set only if there is none yet. The window is counted from the **first** failure and is not extended by each new one.
- **`retry_after()` is just `TTL cb:llm:open`.** No key means Redis returns `-2`, and `max(ttl, 0)` gives `0`: closed.

There is no separate "half-open" state: when the TTL of `cb:llm:open` has expired, the key vanishes by itself, and the next request goes to the provider. A failure makes the counter grow from zero again; a success makes `record_success` delete it.

| Before (the starter code) | After | Why |
|---|---|---|
| `failures = int(await redis.get(key) or 0) + 1`, then `SETEX` | `INCR` + `EXPIRE … NX` in one transaction | simultaneous failures are not lost |
| the breaker is inside `ask()` | `GuardedLLM(inner, breaker)`, the same interface | one breaker for any provider |
| an open breaker is the string `AI сервіс тимчасово недоступний` | `CircuitOpen(retry_after)` → `503` + `Retry-After` | the client knows when to retry |

## Change 2: `GuardedLLM`, a breaker as a wrapper { #guarded }

The breaker could live inside `GeminiClient`. But then for Claude you would have to write it a second time. Instead there is a wrapper with the same interface:

```python title="news_hub/llm.py (fragment)"
class GuardedLLM:
    """Any LLMClient + breaker: the same interface, so the calling code does not change."""

    def __init__(self, inner: LLMClient, breaker: CircuitBreaker) -> None:
        self.inner, self.breaker = inner, breaker
        self.name = inner.name

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel]) -> LLMReply:
        if wait := await self.breaker.retry_after():
            raise CircuitOpen(wait)
        try:
            reply = await self.inner.generate(prompt, system=system, schema=schema)
        except LLMUnavailable:
            await self.breaker.record_failure()
            raise
        await self.breaker.record_success()
        return reply

    async def aclose(self) -> None:
        await self.inner.aclose()
```

`GuardedLLM` is itself an `LLMClient`, so `analyze_news` does not know whether there is a breaker. This is the **decorator** pattern: the same interface, added behavior. In the API every client is wrapped by a dependency:

```python title="news_hub/api.py (fragment)"
def get_llm(client: Annotated[LLMClient, Depends(get_llm_client)], redis: RedisDep) -> LLMClient:
    """Any client, only through the breaker."""
    return GuardedLLM(client, CircuitBreaker(redis))


LLMDep = Annotated[LLMClient, Depends(get_llm)]
```

??? question "Think: the breaker counts only `LLMUnavailable`, not `InvalidLLMOutput`. Why?"
    `LLMUnavailable` means the provider **did not answer**. A series of such failures means the service is down, and it is pointless to bother it further.

    `InvalidLLMOutput` means the provider **answered**, even if badly (twice not by the schema, a refusal, a cut-off answer). The service works. Switching analysis off for everyone because of one odd news item is wrong.

    Note: a `400` from Gemini (an invalid key) is `LLMUnavailable` too, so a wrong key will open the breaker after five requests. That is for the best: five hundred requests with the same bad key would give nothing. The test `test_claude_failures_count_in_breaker` checks that the breaker counts a Claude failure the same way as a Gemini one.

Step by step: a threshold of 5, the provider does not answer:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph Q1 ["requests 1–4"]
        direction LR
        c1["TTL cb:llm:open<br>-2: no key"] --> g1["provider:<br>LLMUnavailable"] --> f1["INCR failures<br>1 → 4"] --> r1["502"]
    end
    subgraph Q5 ["request 5"]
        direction LR
        c5["no key"] --> g5["provider:<br>LLMUnavailable"] --> f5["INCR → 5 = threshold<br>SET open EX 300"] --> r5["502"]
    end
    subgraph Q6 ["request 6"]
        direction LR
        c6["TTL cb:llm:open<br>300"] --> r6["CircuitOpen<br>503, Retry-After: 300"]
    end
    subgraph Q7 ["after 300 s"]
        direction LR
        c7["the key vanished by itself<br>TTL"] --> r7["the provider is<br>called again"]
    end

    Q1 --> Q5 --> Q6 --> Q7

    class c1,c5,c7,f1 step
    class g1,g5,r1,r5 error
    class f5,c6,r6 warning
    class r7 success
```

## The result { #result }

`GuardedLLM(FakeLLM([LLMUnavailable(…)] * 5), CircuitBreaker(redis))`, six calls in a row; after each one, the state of the Redis keys (`breaker_demo.py`):

```text
--- GuardedLLM + CircuitBreaker: провайдер лежить ---
threshold/window/cooldown: 5 300 300 cb:llm:failures cb:llm:open
1 LLMUnavailable | failures = 1 | open TTL = -2
2 LLMUnavailable | failures = 2 | open TTL = -2
3 LLMUnavailable | failures = 3 | open TTL = -2
4 LLMUnavailable | failures = 4 | open TTL = -2
ERROR news_hub: breaker: відкрито після 5 збоїв на 300 с
5 LLMUnavailable | failures = None | open TTL = 300
6 CircuitOpen 300 | LLM тимчасово вимкнено після серії збоїв; спробуй через 300 с
provider calls: 5
```

`TTL = -2` means there is no key. After the fifth failure the counter is deleted, `cb:llm:open` lives for 300 s, and the sixth call never reached the provider (`provider calls: 5`). The log lines say "breaker: opened after 5 failures for 300 s" and "the LLM is temporarily disabled after a series of failures; try again in 300 s".

??? question "Think: what will the API client see on the sixth request, and will anything change in the database?"
    The same scenario through the API: [`api_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/api_demo.py): the real application of the step (`TestClient`), `FakeLLM` through `dependency_overrides[get_llm_client]`. The columns are the request number, the status, the `Retry-After` header and `detail`:

    ```text
    $ python examples/llm_api/api_demo.py
    --- провайдер лежить: шість запитів поспіль ---
    1 502 None провайдер LLM недоступний: моделі Gemini зараз недоступні
    2 502 None провайдер LLM недоступний: моделі Gemini зараз недоступні
    3 502 None провайдер LLM недоступний: моделі Gemini зараз недоступні
    4 502 None провайдер LLM недоступний: моделі Gemini зараз недоступні
    ERROR news_hub: breaker: відкрито після 5 збоїв на 300 с
    5 502 None провайдер LLM недоступний: моделі Gemini зараз недоступні
    6 503 300 LLM тимчасово вимкнено після серії збоїв; спробуй через 300 с
    provider calls: 5
    analyzed_at: None
    ```

    The heading says "the provider is down: six requests in a row"; the `detail` of the first five means "the LLM provider is unavailable: the Gemini models are unavailable right now". The sixth request is `503` with `Retry-After: 300` and an answer within milliseconds. The news item stayed without analysis (`analyzed_at: None`): nothing was written to the database.

## Two deliberate decisions { #decisions }

- **Redis is down: the breaker lets calls through.** `retry_after()` returns `0`, and `record_failure` only writes to the log. The cache and the breaker are protection, not a condition of operation; without Redis analysis works, just without protection:

    ```text
    --- Redis недоступний ---
    WARNING news_hub: breaker: Redis недоступний — збій не записано
    WARNING news_hub: breaker: Redis недоступний — вважаємо закритим
    retry_after: 0
    ```

    The log lines say "Redis unavailable: the failure was not recorded" and "Redis unavailable: we treat it as closed".

- **The state is in Redis, not in the process memory.** Several processes or containers of the application (step 11 scales by the number of containers) see the same breaker, and a restart does not reset it.

??? question "Think: why not do the opposite: Redis is down, so switch analysis off “not to take risks”?"
    Because then a failure of an **auxiliary** service (Redis) switches off the **main** function, although the LLM provider may be perfectly healthy. A protective mechanism must not become a new point of failure. Without Redis we simply lose the protection against a series of failures, and we write that to the log.

Further reading: [Martin Fowler, CircuitBreaker](https://martinfowler.com/bliki/CircuitBreaker.html).

## Typical mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| a counter in the process memory | each process counts its own failures, a restart resets them | Redis |
| `GET` + `SET` | simultaneous failures are lost, the threshold triggers late | `INCR` + `EXPIRE … NX` in a transaction |
| counting `InvalidLLMOutput` as a failure | one odd news item switches analysis off for everyone | only `LLMUnavailable` |
| the breaker inside the Gemini client | another copy for Claude | the `GuardedLLM` wrapper |
| `503` without `Retry-After` | the client retries at once and endlessly | `Retry-After` = the TTL of the key |

## The rule { #rule }

!!! tip "Rule"
    An external service that may be down for minutes goes behind a circuit breaker: N failures → a pause → `503` with `Retry-After`. The counter is atomic (`INCR` + `EXPIRE … NX` in one transaction), the state is shared by all processes (Redis). The breaker is a wrapper with the same interface, not code inside the client.

## Summary { #summary }

1. **Retries save you from a failure of a second, the breaker from one of minutes.**
2. **The state is in Redis:** shared by processes and surviving a restart.
3. **The counter is `INCR`:** on a real Redis `GET` + `SET` loses 17 failures out of 20.
4. **`GuardedLLM` is a decorator:** the same `LLMClient`, so `analyze_news` does not change.
5. **The breaker counts only "did not answer"**, and a Redis that is down does not switch analysis off.

## Check yourself { #check }

1. Why can the breaker state not be kept in a class attribute?
2. What is `nx=True` in `expire` for?
3. Where does the value of `Retry-After` come from?
4. Why is the `GET` + `SET` race not visible on fakeredis?

??? success "Answers"

    1. Each application process has its own memory: failures are spread between processes and do not add up; a restart resets the counter.
    2. So that the window is counted from the first failure: without `nx` each new failure would extend the TTL, and with rare failures the counter could live forever.
    3. It is the `TTL` of the key `cb:llm:open`: how many seconds are left until it "closes" automatically.
    4. fakeredis executes commands in the same process and does not give up control between them, so coroutines do not interleave between `GET` and `SET`.

**Next:** [LLM Cache with Redis: How to Reduce LLM API Costs](db_cache_cost.md): how to make the model see every text only once.

**Official documentation:** [Claude: Errors](https://platform.claude.com/docs/en/api/errors), error codes and retries.

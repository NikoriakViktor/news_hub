---
title: "Python LLM Wrapper: One Client for Gemini and Claude"
description: "How to write one interface for several language models in Python: Protocol, choosing the provider by an environment variable, exceptions and a FakeLLM."
---

# Python LLM Wrapper: One Client for Gemini and Claude

**In short.** Describe a shared interface with `Protocol` and one method `generate`, and make separate classes with this method for Gemini, Claude and tests. Choose the provider by an environment variable in one place. Return a failure as an exception, not as a string, otherwise the error text gets into the database as an answer.

> Step 7 · chapter 1 of 7. Code: [`news_hub/llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/llm.py).
> Examples: [`examples/llm_api/plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/plain_python_demo.py), [`examples/llm_api/client_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/client_demo.py).
> Theory: [LLM API](../../09_integrations/llm_api.md) in [Part IX](../../09_integrations/README.md).

> **What you will take away from this chapter.** You will see why the function "ask the model and return a string" quietly spoils the database, and you will replace it with an `LLMClient` protocol with its own reply `LLMReply` and its own exceptions. You will learn to choose the provider with an environment variable in one place (`make_llm`), and you will get `FakeLLM`, a model that answers by a script and lets you develop and test without a key or a network.

## The task { #task }

News analysis has to work with Gemini (a free key), with Claude (a different provider in the same role) and **without any provider at all**, in tests and during development. The endpoint, the background task and the bot (step 9) must not know who exactly is answering.

Taras gave Dmytro the starter code of his Telegram bot. It already has a function `ask(messages, system_prompt, redis_client)`, for Gemini only. It returns a string. And a failure it **also** returns as a string: `AI сервіс тимчасово недоступний…` ("The AI service is temporarily unavailable…"). Dmytro just wants to call it from a new analysis endpoint.

## Plain Python first { #plain-python }

Dmytro's scenario in miniature, without FastAPI and without an SDK: [`plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/plain_python_demo.py):

```python title="examples/llm_api/plain_python_demo.py (fragment)"
def ask(title: str, provider_up: bool) -> str:
    """The old function: the model's answer is a string; a failure is a string TOO."""
    if not provider_up:
        return "AI сервіс тимчасово недоступний, спробуйте пізніше"
    return json.dumps({"sentiment": "позитивна"}, ensure_ascii=False)

    ...
    database: dict[int, str] = {}
    for news_id, up in ((1, True), (2, False)):
        answer = ask("заголовок", provider_up=up)
        database[news_id] = answer                    # nothing stops us from saving it
```

??? question "Think: the provider went down on the second news item. What will end up in the “database”?"
    Both "answers". The run:

    ```text
    --- ask(): збій виглядає як відповідь ---
    новина 1: збережено '{"sentiment": "позитивна"}'
    новина 2: збережено 'AI сервіс тимчасово недоступний, спробуйте пізніше'
    у «базі»: {1: '{"sentiment": "позитивна"}', 2: 'AI сервіс тимчасово недоступний, спробуйте пізніше'}
    ```

    In the output, `новина 1: збережено …` means "news item 1: saved …" and `у «базі»` means "in the database". The type of both is `str`. Neither mypy, nor an `if`, nor Dmytro himself a month later will tell a failure from an answer. News item 2 is now "analyzed" with a text about an unavailable service, and nobody will ever analyze it again.

## The problem { #problem }

The `ask` function has three pains, and all of them grow from the fact that it speaks "the language of Gemini" and returns "just a string":

1. **A failure cannot be told from an answer.** The string about an unavailable service is of the same type as the JSON from the model.
2. **The provider is hard-wired inside.** To switch to Claude or to run a test without the network, you have to rewrite the function or patch the SDK.
3. **You do not know how much it cost or who answered.** A string carries neither the model name nor the number of tokens.

## The idea: a socket and a plug { #idea }

On the wall there is a socket of a standard shape. A kettle, a laptop and a vacuum cleaner are very different inside, but each has a plug of the same shape. The socket does not care what the device is; the device does not care where the current comes from.

| The socket | In News Hub |
|---|---|
| the standard shape of the socket | the `LLMClient` protocol: the method `generate(prompt, *, system, schema) → LLMReply` |
| different devices with the same plug | `GeminiClient`, `AnthropicClient`, `FakeLLM`, `GuardedLLM` |
| the switch "which device is plugged in" | `make_llm()` according to the `LLM_PROVIDER` variable |
| a fuse that blows instead of "quietly overheating" | the exceptions `LLMUnavailable`, `InvalidLLMOutput`, `CircuitOpen` instead of a string |

## What a call to an LLM API looks like { #anatomy }

Before building the socket, let us look at what actually travels down the wire. A request to a model is an ordinary HTTP POST with JSON; the SDK only wraps it in Python. Here is that very request, built with the standard library (but not sent): [`examples/integrations/llm_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/llm_plain_demo.py):

```text
$ python examples/integrations/llm_plain_demo.py
--- 1. запит — звичайний HTTP POST з JSON
   POST https://api.anthropic.com/v1/messages
   тіло: {'model': 'demo-model', 'max_tokens': 300, 'system': 'Аналізуй новину. Поверни JSON з полями summary і category.', 'messages': [{'role': 'user', 'content': '<news>НБУ знизив облікову ставку до 13%</news>'}]}
```

The output shows the request as an ordinary HTTP POST with JSON: the system instruction says "Analyze the news item. Return JSON with the fields summary and category", and the news item inside `<news>` says "The National Bank lowered the key rate to 13%".

The parts of a request are the same with all providers, only the names differ:

| Part of the request | What it is | In `news_hub` |
|---|---|---|
| model | a name: `gemini-3.5-flash-lite`, `claude-haiku-5-5` and so on; models appear and disappear | `MODEL_POOL`, `GEMINI_MODELS`, `CLAUDE_MODEL`, `ANTHROPIC_MODEL` |
| system instruction | the role and the rules, apart from the data | `SYSTEM_PROMPT` |
| content (`contents` / `messages`) | what we analyze | `build_prompt(title)` |
| response format | `application/json` + JSON Schema: the model answers in exactly that structure | `NewsAnalysis` |
| `max_output_tokens` / `max_tokens`, `temperature` | the ceiling of the answer; randomness (0 means almost the same every time) | `LLM_MAX_TOKENS=2048`; `temperature=0.2` in Gemini |

A **token** is a piece of text (part of a word). The provider bills you for input and output tokens, and quota limits are also counted in tokens and requests per minute. Cyrillic splits into smaller tokens than English: the same content costs more.

An **API key** is a secret that confirms who is paying. Only an environment variable, never in code or git.

## Change 1: a protocol instead of a function { #protocol }

Let us start with what is returned. Instead of a string, our own reply and our own exceptions:

```python title="news_hub/llm.py (fragment)"
class LLMError(Exception):
    """Base error of the LLM layer."""


class LLMUnavailable(LLMError):
    """The provider did not answer (all models of the pool, or a request error) → the API returns 502."""


class InvalidLLMOutput(LLMError):
    """The model's answer is unusable: it failed the schema twice, or the model refused or cut the answer off → 502.

    Does not count as a provider failure in the breaker: the model did answer, just not what was needed.
    """


class CircuitOpen(LLMError):
    """The breaker is open: we do not call the provider until retry_after seconds have passed → 503."""

    def __init__(self, retry_after: int) -> None:
        super().__init__(f"LLM тимчасово вимкнено після серії збоїв; спробуй через {retry_after} с")
        self.retry_after = retry_after


@dataclass(frozen=True)
class LLMReply:
    """The model's answer + what the log and the bill need: which model, how many tokens."""
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
```

Now a "failure" and an "answer" are different **types**. A failure cannot be saved by accident: it flies out as an exception, and the code after `await llm.generate(...)` simply does not run.

Next comes the "shape of the socket":

```python title="news_hub/llm.py (fragment)"
class LLMClient(Protocol):
    """Any provider: a prompt + a system instruction + a response schema → JSON text."""

    name: str

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel]) -> LLMReply: ...

    async def aclose(self) -> None:
        """Close the client's HTTP connections (the lifespan does it when the application stops)."""
```

A **`Protocol`** (the `typing` module) is a description of the "shape" of an object for mypy. A class **does not inherit** from `LLMClient`: it is enough to have `name`, `generate` and `aclose` with these signatures. This is "duck typing" checked by mypy: `mypy --strict` compares the shape wherever a client is passed as an `LLMClient`.

??? question "Think: why does `generate` take `system` and `schema` as separate parameters rather than one ready prompt string?"
    Because providers pass them in **different fields**: in Gemini the system instruction is `system_instruction` in the configuration, in Claude it is the `system` field; the schema is `response_json_schema` or `output_config`. If you glued everything into one string, each client would have to take it apart again. Also, a separate channel for the instruction is part of the protection against prompt injection ([chapter 4](prompt_injection.md)).

| Before (`ask()` in the starter code) | After (`llm.py`) | Why |
|---|---|---|
| a function for Gemini only | the `LLMClient` protocol: `generate(prompt, *, system, schema) → LLMReply` | Gemini, Claude and the fake are interchangeable; the rest of the code knows nothing about the provider |
| the answer is a string | `LLMReply`: text, model, input and output tokens | you can see who answered and how much it cost |
| a failure is also a string | the exceptions `LLMUnavailable`, `InvalidLLMOutput`, `CircuitOpen` | a failure cannot be confused with an answer and saved as one |
| the breaker is inside `ask()` | `GuardedLLM` wraps any client | the breaker is the same for all providers ([chapter 5](circuit_breaker.md)) |

The implementations of the protocol:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    AN["analyze_news()<br>api.py, jobs.py"] --> P["LLMClient<br>generate(prompt, system, schema)"]
    P -.-> G["GeminiClient<br>model pool"]
    P -.-> A["AnthropicClient<br>claude or anthropic"]
    P -.-> F["FakeLLM<br>tests, LLM_PROVIDER=fake"]
    P -.-> GU["GuardedLLM<br>breaker + any client"]
    GU --> G

    class P decision
    class G,A success
    class F warning
    class GU,AN step
```

The hierarchy of exceptions is part of the contract too: everything that flies out of the LLM layer is a subclass of `LLMError`. The API catches it with one handler and turns it into `502` or `503` ([chapter 7](endpoints_and_tests.md#errors)).

## Change 2: `make_llm`, the provider from environment variables { #make-llm }

The switch "which device is in the socket" is a single function:

```python title="news_hub/llm.py (fragment)"
def make_llm(provider: str | None = None) -> LLMClient | None:
    """A client according to the environment variables; None means there is no key (the API will answer 503 "LLM is not configured")."""
    provider = provider or os.getenv("LLM_PROVIDER", "gemini")
    if provider == "fake":
        return FakeLLM()
    if provider == "gemini":
        if not (key := os.getenv("GEMINI_API_KEY")):
            return None
        models = [m.strip() for m in os.getenv("GEMINI_MODELS", "").split(",") if m.strip()] or MODEL_POOL
        return GeminiClient(key, models)
    if provider == "claude":                 # Claude: the default model is a simple and cheap one
        if not (key := os.getenv("ANTHROPIC_API_KEY")):
            return None
        effort = os.getenv("CLAUDE_EFFORT", "").strip() or CLAUDE_EFFORT       # empty in .env counts as not set
        if effort not in EFFORTS:
            raise ValueError(f"CLAUDE_EFFORT: {effort!r} — одне з {', '.join(EFFORTS)}")
        return AnthropicClient(key, os.getenv("CLAUDE_MODEL", "").strip() or CLAUDE_MODEL,
                               effort=EFFORTS[EFFORTS.index(effort)], name="claude")
    if provider == "anthropic":              # step 7: the model comes only from ANTHROPIC_MODEL
        key, model = os.getenv("ANTHROPIC_API_KEY"), os.getenv("ANTHROPIC_MODEL")
        return AnthropicClient(key, model) if key and model else None
    raise ValueError(f"невідомий LLM_PROVIDER: {provider!r} (gemini, claude, anthropic або fake)")
```

Let us read the branches:

- `fake`: always `FakeLLM`, no key.
- `gemini`: without `GEMINI_API_KEY` it returns `None`; the model pool can be overridden with `GEMINI_MODELS`.
- `claude`: without a key, `None`; the model and the "effort" (`effort`) have sensible defaults (`claude-haiku-5-5`, `low`), and a wrong `CLAUDE_EFFORT` is an error right away.
- `anthropic`: the older variant: the model comes **only** from `ANTHROPIC_MODEL`, without it there is no client.
- anything else: `ValueError`.

`make_llm()` is called **once** in `lifespan`, and the client lives in `app.state.llm`, like Redis from step 4:

```python title="news_hub/api.py — lifespan (fragment)"
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    app.state.redis = make_redis()       # the migration creates the tables: alembic upgrade head
    app.state.llm = make_llm()           # None means no key: analysis will answer 503
    yield
    if app.state.llm is not None:
        await app.state.llm.aclose()     # the HTTP session of the LLM client
    await app.state.redis.aclose()       # after shutdown, close the Redis connection
    await engine.dispose()               # and the database connection pool
```

Why not a lifespan dependency, like the storage in step 1? The LLM client is passed to the **background task** of batch analysis, which runs after the response and outside `Depends`. So it has to live for as long as the application runs, and it sits in `app.state`; the endpoints get it through the `get_llm_client` dependency ([chapter 7](endpoints_and_tests.md#deps)). The rule for choosing is in [step 1](../01_fastapi_basics/depends_and_lifespan.md#lifespan-function).

## The result { #result }

What `make_llm` returns with different variables: [`client_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/client_demo.py) (the keys are not real: when created, the clients only store the key and go nowhere):

```text
$ python examples/llm_api/client_demo.py
--- make_llm ---
без змінних: None
LLM_PROVIDER=fake: FakeLLM name='fake' 
gemini + ключ: GeminiClient name='gemini' ['gemini-3.5-flash-lite', 'gemini-flash-lite-latest', 'gemini-3.5-flash', 'gemini-2.5-flash']
claude + ключ: AnthropicClient name='claude' claude-haiku-5-5
anthropic без ANTHROPIC_MODEL: None
ValueError: невідомий LLM_PROVIDER: 'openai' (gemini, claude, anthropic або fake)
```

In the output, `без змінних` means "no variables", `ключ` means "key", and the last line says "unknown LLM_PROVIDER".

??? question "Think: “no key” is `None`, while “unknown provider” is an exception. Why the difference?"
    Because the consequences are different.

    **No key: the application starts.** The feed, search and scraping work, and analysis answers `503` with a hint about which variable to set. This is a normal state for a frontend developer who does not need analysis.

    **Unknown provider: the application does not start.** A mistake in the name (`LLM_PROVIDER=gemeni`) is a typo, and it is better to learn about it at startup than from the first analysis request a week later.

This is what "no key" looks like from the client's side (the server of the step was started without `GEMINI_API_KEY` and without `LLM_PROVIDER`):

```text
$ curl -i -X POST localhost:8000/api/news/50/analyze
HTTP/1.1 503 Service Unavailable
x-ratelimit-limit: 10
x-ratelimit-remaining: 9

{"detail":"LLM не налаштовано: задай GEMINI_API_KEY (або LLM_PROVIDER=claude + ANTHROPIC_API_KEY)"}
$ curl localhost:8000/health
{"status":"ok"}
```

The message says "LLM is not configured: set GEMINI_API_KEY (or LLM_PROVIDER=claude + ANTHROPIC_API_KEY)". And this is a typo in the provider name (`LLM_PROVIDER=gemeni fastapi dev`, lines from the startup log):

```text
INFO:     Waiting for application startup.
ValueError: невідомий LLM_PROVIDER: 'gemeni' (gemini, claude, anthropic або fake)
ERROR:    Application startup failed. Exiting.
```

## `FakeLLM`: a provider without a network { #fake-llm }

`FakeLLM` implements the same protocol. It answers **by a script**, strings and exceptions in turn, and remembers all the prompts:

```python title="news_hub/llm.py (fragment)"
class FakeLLM:
    """Answers by a script: FakeLLM(['{…}', LLMUnavailable('…')]), one after another; an empty queue → demo_reply.

    `calls` holds all the prompts the client received: a test checks what exactly would go to the model and how many times.
    """

    name = "fake"

    def __init__(self, replies: Iterable[str | Exception] = (),
                 fallback: Callable[[str], str] = demo_reply) -> None:
        self.replies: deque[str | Exception] = deque(replies)
        self.fallback = fallback
        self.calls: list[str] = []
        self.systems: list[str] = []

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel]) -> LLMReply:
        self.calls.append(prompt)
        self.systems.append(system)
        reply = self.replies.popleft() if self.replies else self.fallback(prompt)
        if isinstance(reply, Exception):
            raise reply
        return LLMReply(text=reply, model="fake", input_tokens=len(prompt) // 4, output_tokens=len(reply) // 4)
```

??? question "Think: the script is `FakeLLM([OK, LLMUnavailable("503")])`, and there are three calls in a row. What will each one return?"
    The first gives `OK`, the second an exception, the third (the queue is empty) `demo_reply`. The run of `client_demo.py`:

    ```text
    --- FakeLLM: відповідь, збій, далі без сценарію ---
    1 LLMReply(text='{"summary": "НБУ знизив облікову ставку.", "category": "Економіка", "sentiment": "позитивна", "keywords": ["НБУ", "облікова ставка"]}', model='fake', input_tokens=18, output_tokens=33)
    2 LLMUnavailable: 503
    3 LLMReply(text='{"summary": "Нацбанк знизив облікову ставку до 13%", "category": "Інше", "sentiment": "нейтральна", "keywords": ["нацбанк", "знизив", "облікову", "ставку"]}', model='fake', input_tokens=18, output_tokens=39)
    calls: 3
    systems однакові: True
    ```

    The first line of the output means "a reply, a failure, then no script left", and `systems однакові` means "the systems are the same".

- The fake counts tokens as `len(text) // 4`: rough, but enough for a test to check that the tokens of **both** attempts are added up ([chapter 3](json_schema.md#retry)).
- When the script has ended, `demo_reply` answers: `Інше` / `нейтральна` ("Other" / "neutral"), and the keywords are the long words of the headline. The test `test_demo_reply_is_valid_for_every_snapshot_title` checks that such an answer passes `NewsAnalysis` for each of the 168 headlines of the snapshot. So `LLM_PROVIDER=fake` is good for developing a frontend or a bot without a key.
- `calls` and `systems` are a "black box recorder": a test sees what exactly would go to the model and how many times.

## When to use an LLM and when ordinary code { #when-llm }

An LLM is not a replacement for all rules. In `news_hub` the language and the source remain rules (`NewsItem` derives them from the URL): there a model would only add cost and mistakes.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"can the answer be<br>computed by a rule?"}
    Q2{"is a mistake in the<br>answer expensive?"}
    Q3{"can the answer be<br>checked by a schema?"}
    R1["ordinary code<br>language from URL, domain, date"]
    R2["LLM + schema + Pydantic<br>topic, sentiment, summary"]
    R3["LLM only as a hint<br>a person decides"]
    R4["LLM with limited output<br>lists, length, retry"]

    Q1 -- yes --> R1
    Q1 -- no --> Q2
    Q2 -- yes --> R3
    Q2 -- no --> Q3
    Q3 -- yes --> R2
    Q3 -- no --> R4

    class Q1,Q2,Q3 decision
    class R1,R2 success
    class R3 warning
    class R4 step
```

??? question "Think: is it worth letting the model detect the language of a news item?"
    No. The language is written in the URL (`/rus/`, `/ukr/`): a rule that gives the right answer in 100% of cases, instantly and for free. A model could only make a mistake here and cost money. An LLM is for what a rule cannot compute: topic, sentiment, summary.

## Typical mistakes { #mistakes }

| Mistake | What happens | The right way |
|---|---|---|
| returning a failure as a string | the string about the failure is saved as an analysis | an exception (`LLMUnavailable`) |
| creating the SDK client in every endpoint | a new connection for every request, and nobody closes it | one client in `lifespan`, `aclose()` on shutdown |
| the key in code or in `.env` in git | the key ends up in the repository and in other people's hands | only an environment variable |
| silently replacing an unknown `LLM_PROVIDER` with the fake | the "analysis" in production comes from `FakeLLM` | `ValueError` at startup |

## The rule { #rule }

!!! tip "Rule"
    Hide an external model behind your own interface: one method, your own reply (`LLMReply`), your own exceptions. The provider is chosen with an environment variable in one place (`make_llm` in `lifespan`). A failure is always an exception, never a string that looks like an answer.

## Summary { #summary }

1. **A string for a failure is a trap:** it has the same type as an answer and quietly gets into the database.
2. **`LLMClient` is the shape of the socket:** `generate(prompt, *, system, schema) → LLMReply` and `aclose()`; Gemini, Claude, the fake and the breaker have the same shape.
3. **`make_llm` is the single switch:** `None` without a key (the application works, analysis is `503`), `ValueError` on a typo (the application does not start).
4. **`FakeLLM` answers by a script** and records the prompts: the basis of tests without a network.

## Check yourself { #check }

1. Why is `LLMReply` better than a string, even when the provider answered successfully?
2. Why does the `GeminiClient` class not inherit from `LLMClient`, and yet mypy accepts it where an `LLMClient` is expected?
3. `LLM_PROVIDER=anthropic`, the key is there, but `ANTHROPIC_MODEL` is not set. What will `make_llm()` return, and what will the API client see?
4. Why is the LLM client kept in `app.state` and not in a lifespan dependency?

??? success "Answers"

    1. It carries the model name and the number of tokens: you can see who answered and how much it cost. And a failure is no longer an `LLMReply` at all, but an exception.
    2. `LLMClient` is a `Protocol`: mypy checks the shape (the `name` attribute, the methods `generate` and `aclose` with the same signatures), not inheritance.
    3. `None`. The application starts, and `POST /api/news/{news_id}/analyze` answers `503` `LLM не налаштовано` ("LLM is not configured").
    4. The client is needed by the background task of batch analysis, which runs outside `Depends` and after the response. So it lives for the whole run of the application, in `lifespan` + `app.state`; the endpoints get it through the `get_llm_client` dependency.

**Next:** [Gemini API in Python: Async Client and Fallback Models](gemini_pool.md): how `GeminiClient` talks to Google without blocking the server, and what to do when a model is busy.

**Official documentation:** [Claude: Messages API](https://platform.claude.com/docs/en/build-with-claude/working-with-messages), request and response; [Gemini API](https://aistudio.google.com/docs/text-generation), text generation.

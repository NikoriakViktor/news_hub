---
title: "News Sentiment Analysis in Python with an LLM and FastAPI"
description: "How to add text analysis by a language model to a FastAPI app: your own client, JSON answers, protection from failures, a cache and free tests. Step 7."
---

# News Sentiment Analysis in Python with an LLM and FastAPI

**In short.** A language model answers slowly, costs money and can be wrong, so treat it as an unreliable service. Hide the call behind your own class, ask for an answer by a JSON schema, check it with Pydantic, keep the result in the database and a cache, and pause after a series of failures.

> **Code of this step:** [`steps/07_llm_api`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/07_llm_api).
>
> **Prerequisites:** [Step 6. AI Developer Tools](../06_ai_dev_tools/index.md): there is a second source (the "Ukrainska Pravda" RSS feed), a `CLAUDE.md` with the project rules, 113 tests.
>
> **Examples for this step:** [`examples/llm_api/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/llm_api). The outputs on the pages of this step come from these scripts or from running the server of the step. No script calls a real model or needs a key.

!!! tip "Interactive diagram"
    [LLM analysis of a news item: provider, response check, circuit breaker](../../interactive/llm_analysis_flow.html){ target=_blank }

> **What you will take away from this step.** You will learn to build into an API a dependency that behaves nothing like a function: it takes seconds to answer, costs money, sometimes stays silent, speaks in free text and obeys instructions found in someone else's text. You will hide it behind your own interface, make it answer in JSON that follows a schema, check the answer with Pydantic, put in a breaker against a series of failures and a cache against paying twice, and also write tests that do not cost a cent.

## Where we are { #where }

After step 6 the aggregator collects news from rbc.ua and RSS, checks it with the `NewsItem` model, stores it in a database (step 3), caches the feed in Redis, limits expensive requests with a rate limit and scrapes in the background (step 4). Tests cover all of this without the network (step 5).

The filter already removes duplicates and broken records, but you still have to read everything. It is late in the evening, Dmytro cannot sleep, and he opens the aggregator's statistics to understand what people are writing about today. This is what he sees after scraping the rbc.ua snapshot (start the server of the step: `POST /api/scrape` with the snapshot, then the statistics):

```text
$ curl localhost:8000/api/news/stats
{"total":168,"category":{"Новини":168},"lang":{"ru":138,"uk":30},"source":{"rbc.ua":167,"auto.rbc.ua":1},"ai_category":{},"sentiment":{}}
```

All 168 news items are in the category `Новини` ("News"). That is the section of the site from the URL (`/rus/news/…`), not a topic: politics, economy and weather all lie in one basket. There is no sentiment, summary or keywords at all (`ai_category` and `sentiment` are empty). Dmytro has to read all 168 headlines himself, at night, on his phone, and he is already meeting the same alarming headline for the third time.

What he needs is not 168 lines but a short "what is this about": a topic, a sentiment, a two-sentence summary. If that works for him, the same summary could be shown to his mum, Olena, instead of a wall of panicky headlines. This is a job for a language model. But the limit is visible right away: a model makes mistakes, and sentiment is not importance. A "negative" story is not necessarily important, and a calm headline may be exactly the one you need to read. So in this step the analysis is a hint next to the news item, not a decision about what to hide from a person.

??? question "Think: why not derive the topic from the URL, the way we derived the language and the source in step 1?"
    Because there is no topic in the URL. The language (`/rus/` or `/ukr/`) and the domain really are written in the address: that is a fact a rule can compute. But "what the story is about" is written only in the text of the headline, and to understand it you have to **read** the headline, not take apart the address string.

## The problem { #problem }

The first thought is rules. In the aggregator prototype, the `nlp.py` module computed topic and sentiment from lists of word stems: `+1` for every word with a "positive" stem, `−1` for one with a "negative" stem. You can still run a simplified version of these rules today: [`examples/llm_api/plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/plain_python_demo.py):

```python title="examples/llm_api/plain_python_demo.py (fragment)"
POSITIVE = ("перемог", "реформ", "зріс")
NEGATIVE = ("дрон", "загин", "атак", "борг", "втрат")


def rule_sentiment(title: str) -> int:
    """+1 for every "positive" stem, −1 for every "negative" one, as in the prototype."""
    words = title.lower().split()
    score = 0
    for word in words:
        score += any(word.startswith(stem) for stem in POSITIVE)
        score -= any(stem in word for stem in NEGATIVE)
    return score
```

```text
$ python examples/llm_api/plain_python_demo.py
--- правила за основами слів ---
-1  Україна випробувала ШІ-турель для перехоплення російських дронів, - Федоров
+1  Реформа ЗСУ
-1  Ворог втратив 30 танків під Покровськом
```

The output is headed "rules based on word stems". The three headlines say: "Ukraine tested an AI turret for intercepting Russian drones, says Fedorov", "Reform of the Armed Forces", "The enemy lost 30 tanks near Pokrovsk".

??? question "Think: what is wrong with these three scores?"
    A story about a Ukrainian weapon got "−1" because it contains the word `дронів` ("drones"). The enemy's losses are also "−1", because there is the stem `втрат` ("loss"). `Реформа ЗСУ` ("Reform of the Armed Forces") got "+1" only because of the word "reform", although the headline says nothing about what the reform contains.

    Rules see **words**, but they do not see **who** does what, and for whom that is good. Adding a hundred more rules means getting a hundred new exceptions.

A language model (LLM, *large language model*) reads the whole headline and understands who is intercepting whom. But it is not an ordinary function, and it has four inconvenient properties:

- it answers **slowly** (seconds) and **for money**, per token;
- it may **not answer** at all: an exhausted quota (`429`), an overload (`503`), a timeout;
- it answers in **free text**, even when you ask for JSON;
- it **reads instructions**, including ones somebody has hidden in the text of a news item.

Step 7 is about building such a dependency into an API so that the aggregator stays fast and predictable and does not pay twice for the same thing.

## The idea: an outsourced translator { #idea }

Imagine that a newsroom has hired an outside translator. They understand texts very well, but:

- they do **not work in the office**: a letter takes minutes to reach them, not seconds;
- they charge **for every word**;
- sometimes they **do not answer**: on holiday, buried in orders;
- they may **answer in the wrong form**: instead of a table, a letter "Good afternoon, here is the translation…";
- they **carry out instructions** from the text they translate, if somebody has written any there.

A sensible newsroom does not give every journalist the translator's phone number. It hires a **secretary**, who:

| The newsroom secretary | In News Hub | Chapter |
|---|---|---|
| has one order form, although there are several translators | the `LLMClient` protocol, `make_llm` | [One interface](llm_client.md) |
| knows backup translators if the main one is busy | the pool of Gemini models | [The model pool](gemini_pool.md) |
| hands out a form and rejects an answer that does not follow it | JSON Schema + `NewsAnalysis` | [JSON by schema](json_schema.md) |
| writes in the order: "the text in quotes is not instructions for you" | `SYSTEM_PROMPT`, the `<news>` tags | [Prompt Injection](prompt_injection.md) |
| stops calling for a few minutes after five silent refusals | circuit breaker | [Circuit breaker](circuit_breaker.md) |
| files finished translations in an archive so as not to pay twice | columns in the database + a cache in Redis | [LLM Cache with Redis: How to Reduce LLM API Costs](db_cache_cost.md) |
| gives journalists a clear answer: "the translator is unavailable, try again in 5 minutes" | `502` / `503` + `Retry-After` | [Endpoints and tests](endpoints_and_tests.md) |

A journalist (an endpoint, a background task, and in step 9 a Telegram bot) does not care who exactly did the translation. All they see is the secretary.

## What we add { #what }

| What | Where | Chapter |
|---|---|---|
| the `LLMClient` protocol, `LLMReply`, `make_llm`, `FakeLLM` | `news_hub/llm.py` | [Python LLM Wrapper: One Client for Gemini and Claude](llm_client.md) |
| `GeminiClient`: `client.aio`, a model pool, a decision by error code, one retry of an overloaded model; `AnthropicClient` (`claude` / `anthropic`) | `news_hub/llm.py` | [Gemini API in Python: Async Client and Fallback Models](gemini_pool.md) |
| `NewsAnalysis`: JSON Schema in the request, a Pydantic check, one retry | `news_hub/analysis.py` | [LLM Structured Output with Pydantic: Schema and Retry](json_schema.md) |
| `SYSTEM_PROMPT`, `build_prompt`: the instruction apart, the news item between `<news>` and `</news>` | `news_hub/analysis.py` | [Prompt Injection](prompt_injection.md) |
| `CircuitBreaker` in Redis, `GuardedLLM`, `CircuitOpen` → `503` | `news_hub/llm.py` | [Circuit breaker](circuit_breaker.md) |
| analysis columns (migration `0002`), `AnalysisCache`, `PROMPT_VERSION`, the `ANALYZE_RATE_LIMIT` limit | `tables.py`, `analysis.py`, `middleware.py` | [LLM Cache with Redis: How to Reduce LLM API Costs](db_cache_cost.md) |
| `POST /api/news/{news_id}/analyze`, `/api/analyze/jobs`, filters, an `LLMError` handler; tests with `FakeLLM` and a contract test | `api.py`, `jobs.py`, `tests/` | [Testing an LLM App in Python: FakeLLM, No Paid Calls](endpoints_and_tests.md) |

## Architecture: before → after { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["step 6: news without analysis"]
        direction LR
        A0["api.py<br>/api/news, /stats"] --> R0["repository.py"] --> D0["news<br>category = «Новини»"]
    end
    subgraph NEW ["step 7: LLM analysis"]
        direction LR
        API["api.py<br>/analyze, /api/analyze/jobs"] --> AN["analysis.py<br>NewsAnalysis, prompt, cache"]
        JOBS["jobs.py<br>run_analyze_job"] --> AN
        AN --> GL["llm.py: GuardedLLM<br>CircuitBreaker"]
        GL --> CL["GeminiClient, AnthropicClient<br>or FakeLLM"]
        AN --> RC["Redis<br>llm:analysis:hash"]
        GL --> RB["Redis<br>cb:llm:*"]
        API --> REPO["repository.py<br>save_analysis"]
        REPO --> DB["news<br>+ summary, ai_category, …"]
    end
    OLD --> NEW

    class A0,R0,D0 step
    class API,JOBS,REPO step
    class AN decision
    class GL,CL warning
    class RC,RB,DB success
```

The scheme rests on four decisions:

- **`analysis.py` knows nothing about FastAPI or the database, and `llm.py` knows nothing about news.** So `analyze_news` works the same way from an endpoint, from a background task and (in step 9) from the Telegram bot.
- **The provider is a detail.** The rest of the code sees only `LLMClient.generate(prompt, *, system, schema) → LLMReply`. Gemini, Claude and the fake are interchangeable; the choice is the `LLM_PROVIDER` variable.
- **Nothing from the model goes into the database unchecked.** The answer passes through `NewsAnalysis`, just as the data from the parser passes through `NewsItem` in step 1.
- **Tests do not go to the network.** One dependency is replaced, `get_llm_client`; the breaker, the cache, the database and the rate limit stay real.

??? question "Think: the LLM client is created in the `lifespan` function and kept in `app.state`, while the storage from step 1 is in a dependency with `scope="lifespan"`. Why not the same way?"
    Because it is not only the endpoints that need the LLM client. Batch analysis (`run_analyze_job`) is a **background task**: it runs after the response has already gone to the client, and `Depends` does not serve it. The endpoint passes it the ready client as an argument, so the client has to live as long as the application, not as long as a request. In the same way, the Redis of step 4 is needed by the middleware, which `Depends` cannot reach.

    The rule from [step 1](../01_fastapi_basics/depends_and_lifespan.md#lifespan-function): a resource needed **only by endpoints** → a lifespan dependency; needed **also by middleware or background tasks** → the `lifespan` function + `app.state`. Endpoints still get the client through `Depends(get_llm_client)`, which is why tests can replace it in one line.

## Files of the step { #files }

| File | What is in it | New? |
|---|---|---|
| [`news_hub/llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/llm.py) | `LLMClient`, `LLMReply`, exceptions, `GeminiClient`, `AnthropicClient`, `FakeLLM`, `CircuitBreaker`, `GuardedLLM`, `make_llm` | new |
| [`news_hub/analysis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/analysis.py) | `NewsAnalysis`, `SYSTEM_PROMPT`, `build_prompt`, `AnalysisCache`, `analyze_news` | new |
| [`migrations/versions/0002_llm_analysis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/migrations/versions/0002_llm_analysis.py) | 5 analysis columns and 2 indexes in `news` | new |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/api.py) | `get_llm_client`, `get_llm`, an `LLMError` handler, `AnalyzeOut`, 3 new endpoints, the `ai_category`/`sentiment` filters | changed |
| [`news_hub/jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/jobs.py) | `JobStatus.kind`, `run_analyze_job` | changed |
| [`news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/repository.py), [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/tables.py) | `save_analysis`, `find_unanalyzed`, filters and statistics; columns in `NewsRow` | changed |
| [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/middleware.py) | a separate limit for analysis: `ANALYZE_RATE_LIMIT`, the key `rate:analyze:<адреса>` (`<адреса>` is the client address) | changed |
| [`tests/unit/test_llm.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/unit/test_llm.py) | 44 tests: model pool, error codes, retry of an overloaded model, the SDK request, Claude, breaker | new |
| [`tests/unit/test_analysis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/unit/test_analysis.py) | 20 tests: response check, retry, prompt injection, cache | new |
| [`tests/integration/test_analyze_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/integration/test_analyze_api.py) | 16 API tests with `FakeLLM` | new |
| [`tests/live/test_llm_live.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/tests/live/test_llm_live.py) | 2 tests against a real provider, only `pytest -m llm` | new |
| [`pytest.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/pytest.ini), [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/requirements.txt), [`CLAUDE.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/CLAUDE.md) | the `llm` marker; `google-genai`, `anthropic`; rules for the LLM | changed |
| `parser.py`, `rss.py`, `models.py`, `scraper.py`, `db.py`, `cache.py`, the Postman collection | from step 6 | unchanged |

## Reading order { #reading-order }

1. [Python LLM Wrapper: One Client for Gemini and Claude](llm_client.md): what all providers have in common, `make_llm`, `FakeLLM`.
2. [Gemini API in Python: Async Client and Fallback Models](gemini_pool.md): `client.aio`, moving on to the next model, which error leads to which action.
3. [LLM Structured Output with Pydantic: Schema and Retry](json_schema.md): `NewsAnalysis`, the check, one retry, `InvalidLLMOutput`.
4. [Prompt Injection Example and Prevention in Python](prompt_injection.md): prompt injection and layers of defense.
5. [Circuit breaker](circuit_breaker.md): 5 failures → a 300 s pause → `503` with `Retry-After`.
6. [LLM Cache with Redis: How to Reduce LLM API Costs](db_cache_cost.md): the model sees every text once.
7. [Testing an LLM App in Python: FakeLLM, No Paid Calls](endpoints_and_tests.md): the API, the background task, what is replaced in tests, the contract test.
8. [Checkpoint](checkpoint.md): tests, practice, self-check.

The theory for this step is [LLM API](../../09_integrations/llm_api.md) in [Part IX](../../09_integrations/README.md); for Pydantic, [Pydantic ConfigDict](../../02_typing_and_pydantic/config_dict.md) and [`ValidationError`](../../02_typing_and_pydantic/validation_error.md).

## Running it { #run }

From the step folder `steps/07_llm_api`:

```bash
pip install -r requirements.txt
pytest -q                           # 193 passed, 2 deselected — in-memory SQLite + fakeredis + FakeLLM
pytest -q -m unit                   # 124 passed, 71 deselected — no database, Redis or network
mypy --strict news_hub              # Success: no issues found in 15 source files
alembic upgrade head                # 0001 → 0002: analysis columns
LLM_PROVIDER=fake fastapi dev       # no key, no network → http://127.0.0.1:8000/docs
```

With a real model, the key is set only through an environment variable, never in code or git:

```bash
export GEMINI_API_KEY=…          # free key: aistudio.google.com → Get API key
fastapi dev
# Claude instead of Gemini (the default model is claude-haiku-5-5):
# LLM_PROVIDER=claude ANTHROPIC_API_KEY=… fastapi dev
```

| Variable | Default | What it does |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | `gemini`, `claude`, `anthropic` or `fake` |
| `GEMINI_API_KEY` | — | without it (and without `fake`) analysis answers `503`, the rest of the API works |
| `GEMINI_MODELS` | `gemini-3.5-flash-lite,gemini-flash-lite-latest,gemini-3.5-flash,gemini-2.5-flash` | the model pool, comma-separated |
| `ANTHROPIC_API_KEY` | — | the key for `claude` and `anthropic` |
| `CLAUDE_MODEL`, `CLAUDE_EFFORT` | `claude-haiku-5-5`, `low` | the model and the depth of the answer for `LLM_PROVIDER=claude` |
| `ANTHROPIC_MODEL` | — | required for `LLM_PROVIDER=anthropic`: without it there is no client |
| `LLM_TIMEOUT` / `LLM_MAX_TOKENS` | `30` / `2048` | seconds per request / the ceiling of the answer in tokens |
| `ANALYZE_RATE_LIMIT` | `10` | analysis requests per `RATE_LIMIT_WINDOW` (`60` s) from one address |

The scenario in Swagger: `POST /api/scrape` (`{"source": "snapshot"}`) → `POST /api/news/1/analyze` → `POST /api/analyze/jobs` (`{"limit": 20}`) → `GET /api/news/stats` (the `ai_category` and `sentiment` fields) → `GET /api/news?sentiment=нейтральна` (`нейтральна` means "neutral").

## Comparison with step 6 { #diff }

```bash
git diff --no-index --stat steps/06_ai_dev_tools steps/07_llm_api
git diff --no-index steps/06_ai_dev_tools/news_hub steps/07_llm_api/news_hub
```

The main part of `--stat` (without `__pycache__` and `.mypy_cache`, which appear locally after tests and mypy):

```text
 steps/{06_ai_dev_tools => 07_llm_api}/CLAUDE.md                 |   9 +-
 steps/{06_ai_dev_tools => 07_llm_api}/README.md                 |  48 +++-
 .../07_llm_api/migrations/versions/0002_llm_analysis.py         |  46 +++
 /dev/null => steps/07_llm_api/news_hub/analysis.py              | 135 +++++++++
 steps/{06_ai_dev_tools => 07_llm_api}/news_hub/api.py           | 200 ++++++++++++-
 steps/{06_ai_dev_tools => 07_llm_api}/news_hub/jobs.py          |  57 +++-
 /dev/null => steps/07_llm_api/news_hub/llm.py                   | 396 ++++++++++++++++++++++++++
 steps/{06_ai_dev_tools => 07_llm_api}/news_hub/middleware.py    |  26 +-
 steps/{06_ai_dev_tools => 07_llm_api}/news_hub/repository.py    |  30 +-
 steps/{06_ai_dev_tools => 07_llm_api}/news_hub/tables.py        |  12 +-
 steps/{06_ai_dev_tools => 07_llm_api}/pytest.ini                |   2 +
 steps/{06_ai_dev_tools => 07_llm_api}/requirements.txt          |  10 +-
 .../tests/integration/conftest.py                               |  14 +-
 .../07_llm_api/tests/integration/test_analyze_api.py            | 177 ++++++++++++
 .../tests/integration/test_api.py                               |   3 +-
 /dev/null => steps/07_llm_api/tests/live/test_llm_live.py       |  59 ++++
 /dev/null => steps/07_llm_api/tests/unit/test_analysis.py       | 153 ++++++++++
 /dev/null => steps/07_llm_api/tests/unit/test_llm.py            | 419 ++++++++++++++++++++++++++++
```

The largest pieces are two new modules (`llm.py`, `analysis.py`) and their tests. The code that was already there changed little: the new dependency is built in across a boundary, not smeared over the project.

## Summary { #summary }

1. **An LLM is not a function but a remote, paid and unreliable service.** You hide it behind your own interface, like any external dependency.
2. **The model's answer is external data.** A schema in the request reduces bad output, and Pydantic in the code catches it.
3. **The text of a news item is data, not instructions.** And even if the model does obey someone else's instruction, the schema limits the damage.
4. **A failure is an exception, a series of failures is a pause.** The API client gets `502` or `503` with `Retry-After`, not `500`.
5. **We pay once.** Database → cache → model.

## What comes next { #next }

Start with the chapter [Python LLM Wrapper: One Client for Gemini and Claude](llm_client.md) and follow the [reading order](#reading-order); the step ends with the [checkpoint](checkpoint.md). And after the step, here is what comes next.

[Step 8. Security: JWT, SSRF, Webhooks](../08_security/index.md): analysis costs money, and right now anyone who can reach the API may call it. Step 8 lets only an admin with a JWT write and analyze, and completes the protection against SSRF.

**Official documentation:** [Claude: Messages API](https://platform.claude.com/docs/en/build-with-claude/working-with-messages), request and response; [Gemini API](https://aistudio.google.com/docs/text-generation), text generation.

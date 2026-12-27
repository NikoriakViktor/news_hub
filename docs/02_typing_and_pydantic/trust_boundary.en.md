---
title: "Input Validation in Python: Where to Check External Data"
description: "Input validation in Python with Pydantic: the request body, scraped HTML, an LLM answer, Redis, environment variables, webhooks, and what to do with bad data."
---

# Input Validation in Python: Where to Check External Data

**In short.** Check data once, where it enters the application: the request body, another site, a language model's answer, Redis, environment variables, a webhook. After that pass a model instead of a dictionary and do not check it again. The reaction depends on the source: `422` for a client, a fresh query for an old cache.

> **What you will take away from this chapter.** You will know why all data from outside has to be checked **once, at the entrance**, and why you no longer doubt it further inside. You will walk through all the "doors" of News Hub (HTML of another site, a request body, an LLM answer, its own Redis, environment variables, a webhook) and see in real runs what is checked at each boundary and with what. And you will learn to decide what to do with data that did not pass: it depends on whose fault that is.

## Story: a week of small breakdowns { #problem }

A more complex project begins here. In the notes, data almost always came through one door: the request. News Hub collects news from other people's sites by itself and asks an LLM, so there are many doors.

Dmytro runs News Hub alone. On Monday he opens the incident log for the past week. There are five entries, and none looks like another.

1. **Monday.** There is half as much news on the dashboard. Dmytro did not notice until Olena asked why the feed was so poor. It turned out that a site had changed its markup.
2. **Tuesday.** A topic "Фінанси" ("Finance") appeared in the statistics. News Hub has no such topic. The LLM invented it.
3. **Wednesday.** After an update every analysis request answered `500`. Redis held records in the old format, and the code failed on them.
4. **Thursday.** The admin panel in production "switched itself off". The password hash in `.env` got cut off, and the code decided that the admin panel was simply not configured.
5. **Friday.** The log shows thousands of requests to the webhook from unknown senders. Each of them got a detailed `422` with a description of the model.

Data gets into the application through many doors: HTML of another site, a request body from a client, JSON from an LLM, a row from Redis, an environment variable, a webhook from a scheduler. None of these sources promises that the data is correct. A site changes its markup, a client makes a mistake or attacks, a model wraps JSON in Markdown, a record in the old format sits in the cache, somebody typed the word "five" instead of `5` into `.env`.

If you check data "where it is needed", the checking gets smeared over the whole code, slightly different in every place. The typical result is a `KeyError` ten calls away from the place where the data came in. A trust boundary is a different approach: check **once, at the entrance**, turn the data into a typed model, and do not doubt it further inside.

A step-by-step implementation of this idea for news from the parser is on the page [Step 2 → Filtering Out Bad Data](../tutorials/02_typing_pydantic/trust_boundary.md). Here is the same idea for all the doors of News Hub at once: what is checked at each boundary, with what, and what happens to whatever did not pass. You will get the answer to Dmytro's week [at the end](#solution).

## The idea: airport security { #idea }

You can get into an airport through several entrances: from the car park, from the railway station, from the bus stop. But everyone gets onto a plane through **one** checkpoint. Documents and luggage are checked there.

After the checkpoint you are in the "clean zone". The café, the shop and the boarding gate do not check you again. They trust the checkpoint: if you are here, you have already been checked.

And what happens to someone who did not pass? It depends on the reason:

- **A passenger forgot their passport.** They are told what exactly is wrong, and they can fix it.
- **The airline issued a ticket with a mistake.** It is not the passenger's fault. Nobody tells them "fix your ticket"; the matter is sorted out with the airline.
- **Someone forces their way through a staff door without a pass.** Nobody explains to them how the checks work. They are simply not let in.

??? question "Think: what happens if an airport removes the central checkpoint and checks documents "where needed": in the café, in the shop, at the gate?"
    The checking gets smeared. The café checks only the ticket, the shop only the passport, and at the gate they are in a hurry and check nothing. Someone without documents will get far, and it will be noticed only on the plane. And nobody will say at which entrance they should have been stopped.

    In code it looks like this: a `KeyError` ten calls away from the place where the bad data came in. The checkpoint at the entrance is the **trust boundary**.

## The mental model { #mental-model }

Here are all the doors of News Hub and one boundary:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OUT ["from outside: raw data"]
        direction TB
        H["HTML rbc.ua"] ~~~ B["request body"] ~~~ L["LLM answer"] ~~~ K["Redis"] ~~~ E["environment<br>variables"]
    end
    subgraph EDGE ["the boundary: one check"]
        direction TB
        V{"a model<br>or a loader"}
    end
    subgraph IN ["inside: only types"]
        direction TB
        T["NewsItem, ScrapeRequest,<br>NewsAnalysis, AdminSettings"]
    end
    OUT --> V
    V -- "yes" --> T
    V -- "no" --> R["refusal: Rejected, 422, 502,<br>cache miss, failed startup"]

    class H,B,L,K,E step
    class V decision
    class T success
    class R error
```

Three rules:

1. **Raw means strings and dictionaries without guarantees.** The type of raw data says so too: `RawNews` (all fields `str`), the `bytes` of a body, the `str` of an LLM answer, the `Mapping[str, str]` of the environment.
2. **The check is at the boundary, once.** After it functions accept `NewsItem`, not `dict`. `mypy --strict` makes sure that raw data does not slip past the boundary, and Pydantic that the data matches the model. One does not replace the other: mypy checks the code before it runs, Pydantic checks the data while it runs.
3. **What to do with a refusal depends on whose fault it is.**

A few words from these rules:

- **Raw data** is what came from outside and has not been checked yet. Its type honestly says "I am only a string".
- **`mypy --strict`** is a program that reads the code **before it runs** and checks the types. If a function expects a `NewsItem` and is given a `dict`, mypy will notice.
- **Pydantic** checks the **data** while the program runs: whether the string really holds an address, whether the time really is within a day.

The third rule is like at the airport: the reaction depends on whose mistake it is.

| Boundary | Whose fault is bad data | Reaction | Step |
|---|---|---|---|
| HTML → `NewsItem` | the site or the parser | put into `Rejected` with reasons, keep the rest | [2](../tutorials/02_typing_pydantic/index.md) |
| request body → model | the client | `422` with `loc` and `msg` | [1](../tutorials/01_fastapi_basics/index.md), [2](../tutorials/02_typing_pydantic/newsitem_in_api.md), [3](../tutorials/03_sqlalchemy_alembic/index.md) |
| LLM answer → `NewsAnalysis` | the model | one retry, then `502` | [7](../tutorials/07_llm_api/index.md) |
| Redis → `NewsAnalysis`, `JobStatus` | an older version of our own code | a cache miss, not an error | [4](../tutorials/04_middleware_redis/index.md), [7](../tutorials/07_llm_api/index.md) |
| environment → settings | whoever deploys | a crash at startup with an explanation | [8](../tutorials/08_security/index.md), [9](../tutorials/09_telegram_bot/index.md) |
| webhook → `ScrapeRequest` | the sender or an attacker | first the signature (`401`), then the model (`422`) | [8](../tutorials/08_security/index.md) |

The client gets `4xx` because it can fix its request. The client is not responsible for a mistake of the LLM, hence `502`. The administrator is responsible for a bad `.env`, and it is better for them to learn about it at startup than from the first user.

??? question "Think: why is it `502` and not `500` for an LLM answer? Both mean "the server is at fault"."
    `500` means "something broke in our code". `502 Bad Gateway` means "we called another service, and it answered badly". This is exactly the second case: our code works, but the LLM returned the wrong thing. Different codes help to find the cause in the log faster.

Now we will go through all the doors one by one.

## HTML → `NewsItem` { #html }

!!! tip "Interactive diagram"
    [From HTML to NewsItem: checked news and rejected](../interactive/parser_validation_flow.html){ target=_blank }

The parser checks nothing: it only pulls strings out of the markup. `NewsItem` does the checking, and `validate_news` splits the result into two piles ([`models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/models.py), step 2):

```python
from news_hub.models import validate_news
from news_hub.parser import parse_rbc_news

html = """
<div class="newsline">
  <div class="newsline__item">
    <a class="newsline__item-title" href="/ukr/news/2024/1234/">Уряд затвердив новий бюджет на 2024 рік</a>
    <time class="newsline__item-date">10:30</time>
  </div>
  <div class="newsline__item">
    <a class="newsline__item-title" href="https://evil.example/ukr/news/x/">Клікни, щоб отримати виплату</a>
    <time class="newsline__item-date">99:99</time>
  </div>
</div>"""
raw = parse_rbc_news(html)
valid, rejected = validate_news(raw)
```

There are two news items in the markup. The first is real, from rbc.ua, with the time `10:30`; its title says "The government approved a new budget for 2024". The second is suspicious: a foreign domain `evil.example`, the time `99:99`, and the title "Click to get a payment".

??? question "Think: what will the parser return for the second item, an error or an ordinary record? And what will `validate_news` do with it?"
    The parser returns an ordinary record. For it `99:99` is just as much a string as `10:30`. And `validate_news` puts it into `rejected` with two reasons:

    ```text
    RawNews : {'title': 'Уряд затвердив новий бюджет на 2024 рік', 'url': 'https://www.rbc.ua/ukr/news/2024/1234/', 'category': '', 'description': '', 'datetime': '10:30'}
    RawNews : {'title': 'Клікни, щоб отримати виплату', 'url': 'https://evil.example/ukr/news/x/', 'category': '', 'description': '', 'datetime': '99:99'}
    NewsItem: NewsItem(title='Уряд затвердив новий бюджет на 2024 рік', url=HttpUrl('https://www.rbc.ua/ukr/news/2024/1234/'), source='rbc.ua', lang='uk', category='Новини', published_time=datetime.time(10, 30))
    Rejected: ['url: Value error, очікуємо новину з rbc.ua', 'published_time: Input should be in a valid time format, hour value is outside expected range of 0-23']
    ```

    (The reasons mean: `url: we expect news from rbc.ua`, and the hour of `published_time` is outside the range 0–23.)

Compare the `RawNews` and `NewsItem` lines for the first item:

- **Before the boundary: strings.** `datetime: '10:30'` and `'99:99'` are the same for the parser: both are `str`.
- **After the boundary: types and guarantees.** `url` is a real `HttpUrl` from the rbc.ua domain, `lang` is only `"uk"` or `"ru"`, `published_time` is a `time` or `None`. The model derived `source`, `lang` and `category` from the URL by itself (`model_validator(mode="before")`).
- **What was rejected does not vanish.** `Rejected` keeps the raw row and all the reasons. If the site changes its markup, this is visible at once: the rejected count grows in the collection report, instead of the number of news quietly dropping.

The relative address `/ukr/news/2024/1234/` became the full `https://www.rbc.ua/...`: the parser did that. And `HttpUrl` is a Pydantic type for web addresses: it checks that the string really is an address and splits it into parts (`url.host` is the domain).

How this is built and how the snapshot file is checked (`TypeAdapter(list[RawNews])`) is explained on the page [Step 2 → Filtering Out Bad Data](../tutorials/02_typing_pydantic/trust_boundary.md#validate-news).

## The request body { #request-body }

Data from a client is checked in two ways. **A model in the signature of a route** is checked by FastAPI before the function is even called. **A model inside the route** is checked by your code, when the raw body has to go through the same model as data from another source. Both ways appear in step 7 ([`api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/api.py)):

```python title="steps/07_llm_api/news_hub/api.py (fragment)"
class ScrapeRequest(BaseModel):                      # from step 2: the model in the signature of POST /api/scrape
    source: Literal["live", "snapshot"] = Field("live", ...)
    mode: Literal["async", "sequential"] = Field("async", ...)
    pages: list[HttpUrl] | None = Field(None, max_length=20, ...)
    # only_rbc: field_validator: the server downloads only rbc.ua pages


class NewsCreate(BaseModel):
    """The body of POST /api/news: like a raw row of the parser; NewsItem checks it."""
    title: str
    url: str
    published_time: str = ""


@app.post("/api/news", ...)
async def create_news(body: NewsCreate, repo: RepoDep) -> NewsRow:
    try:
        item = NewsItem.from_raw({"title": body.title, "url": body.url, "category": "",
                                  "description": "", "datetime": body.published_time})
    except ValidationError as error:
        raise HTTPException(422,
                            detail=error.errors(include_url=False, include_context=False)) from error
    ...
```

Block by block:

1. **`ScrapeRequest`** is the command "collect the news". `Literal["live", "snapshot"]` means that **only** these two strings are allowed. `pages` is up to 20 page addresses, and the validator `only_rbc` lets through only rbc.ua.
2. **`NewsCreate`** is the body for adding a news item by hand. It deliberately has only strings, without checks.
3. **`create_news`**: the check itself happens inside: `NewsItem.from_raw(...)`. If it fails, the `ValidationError` is turned into `HTTPException(422, ...)`.

??? question "Think: why make `NewsCreate` "raw" and check through `NewsItem`, instead of writing the same rules into `NewsCreate`?"
    So that the rules of a news item live in **one** place. A news item from the parser and one added by hand pass through the same `NewsItem` model. If a rule changes, it changes for both doors at once. Two copies of the rules will sooner or later drift apart.

Requests through `TestClient` with the test database of step 7:

```text
POST /api/scrape  pages=example.com     422 [('value_error', ['body', 'pages'], 'Value error, сервер завантажує лише сторінки rbc.ua, а не example.com')]
POST /api/scrape  source=file://...     422 [('literal_error', ['body', 'source'], "Input should be 'live' or 'snapshot'")]
POST /api/news    поганий                422 [('string_too_short', ['title'], 'String should have at least 10 characters'), ('value_error', ['url'], 'Value error, очікуємо новину з rbc.ua, pravda.com.ua або epravda.com.ua')]
POST /api/news    добрий                 201 {'id': 1, 'source': 'rbc.ua', 'lang': 'uk', 'category': 'Новини', 'published_time': '10:30:00'}
PATCH /api/news/1 title=null             422 [('value_error', ['body', 'title'], 'Value error, поле не може бути null; не хочеш міняти — не передавай його')]
```

(The lines labelled `поганий` and `добрий` are the "bad" and the "good" body. The messages mean: "the server downloads only rbc.ua pages, not example.com", "we expect news from rbc.ua, pravda.com.ua or epravda.com.ua", and "the field cannot be null; if you do not want to change it, do not send it".)

`TestClient` is the FastAPI client for tests: it sends requests to the application directly in memory, without a network.

- **`ScrapeRequest` is the boundary for a command to the server.** `pages` will become addresses that the server downloads by itself. So the domain is checked before even one outgoing request appears. `Literal` on `source` rejects everything except two known values.
- **`NewsCreate` is "raw" on purpose**: strings, as in the parser. The real check is the same `NewsItem`, so a news item added by hand passes the same rules as one from a site. You can also see the difference in `loc`: `['title']` without `body`, because it was not FastAPI that checked but `NewsItem`.
- **A manual boundary needs `try`.** Without it a `ValidationError` inside a route becomes a `500` ([`ValidationError` in your code](validation_error.md#inside-route)).
- **`PATCH` with `null`**: <code>str &#124; None = None</code> means "may be left out", not "may be erased". The validator `not_null` tells one from the other ([`ConfigDict`](config_dict.md#news-hub)).

The second error in the `поганий` line shows that in step 7 there are already three sources: rbc.ua, pravda.com.ua, epravda.com.ua. The model is the same, only the list of allowed sites changed.

## The LLM answer { #llm }

An LLM is the least reliable source: it answers with text, and the text only *looks like* JSON that follows a schema. News Hub checks the answer with the same model that it passes to the LLM as a JSON Schema ([`analysis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/analysis.py), step 7):

```python title="steps/07_llm_api/news_hub/analysis.py (fragment)"
class NewsAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    summary: str = Field(min_length=5, max_length=300)
    category: Topic                    # Literal["Політика", "Економіка", …, "Інше"] (politics, economy, …, other)
    sentiment: Sentiment               # Literal["позитивна", "нейтральна", "негативна"] (positive, neutral, negative)
    keywords: list[str] = Field(max_length=5)


def _parse(reply: LLMReply) -> NewsAnalysis:
    return NewsAnalysis.model_validate_json(reply.text)
```

What each line of the model means:

- **`extra="forbid"`**: extra fields are forbidden. **`str_strip_whitespace=True`**: spaces at the ends of strings are removed.
- **`summary`**: a short summary, from 5 to 300 characters.
- **`category`** and **`sentiment`**: only values from a list (`Literal`): the topic and the sentiment of the news.
- **`keywords`**: up to 5 keywords.
- **`_parse`**: checks the text of the answer directly as JSON: `model_validate_json`.

A **JSON Schema** is a machine-readable description of the structure of JSON. News Hub builds it from `NewsAnalysis` and sends it to the LLM together with the prompt: "answer in this shape". But the model may not obey.

Two typical "almost right" answers, and `analyze_news` with a `FakeLLM` that answers by a script:

`FENCED` is correct JSON wrapped in a Markdown code block marked `json`, the way chat models like to answer. `WRONG` is correct JSON with the invented topic `"Фінанси"`, the English `"neutral"` and the extra field `confidence`. `GOOD` is a correct answer. `FakeLLM` is a fake LLM client for tests: it returns answers from a given list, one after another.

??? question "Think: how many errors will `WRONG` give? And what will `analyze_news` do if `WRONG` comes first and `GOOD` second?"
    Three errors: two `literal_error` and one `extra_forbidden`. And `analyze_news` makes **one** retry and adds the text of the errors to the prompt. The second answer passes:

    ```text
    --- 1. що буває у відповіді моделі
       FENCED: [('json_invalid', ())]
       WRONG: [('literal_error', ('category',)), ('literal_error', ('sentiment',)), ('extra_forbidden', ('confidence',))]
    --- 2. analyze_news: одна повторна спроба
       WRONG, GOOD → Економіка нейтральна | викликів: 2
       у другому промпті: Попередня відповідь не пройшла перевірку: category: Input should be 'Політика', 'Економіка', 'Суспільство' …
       FENCED, WRONG → InvalidLLMOutput: fake: відповідь не пройшла перевірку двічі: 3 помилок
    ```

Let us take the output apart (its headings mean "what happens in a model answer" and "analyze_news: one retry"; `викликів` is "calls", `у другому промпті` is "in the second prompt: the previous answer did not pass validation", and the last line says "the answer failed validation twice: 3 errors"):

- **`FENCED`**: `json_invalid` with an empty `loc`: the text is not JSON at all, because it starts with a Markdown marker. The error is about the whole text, not a field.
- **`WRONG`**: the JSON is correct, but the values are not from the list, and there is an extra field.
- **`WRONG, GOOD`**: the second attempt worked. In the second prompt the model got an explanation of what exactly was wrong.
- **`FENCED, WRONG`**: both attempts are bad. `InvalidLLMOutput` is News Hub's own exception for "the model answered off schema twice".

Step by step for `WRONG, GOOD`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. first answer: WRONG"]
        direction LR
        A1["category: Фінанси (finance)<br>sentiment: neutral"] --> A2{"model_validate_json"}
        A2 -- "no" --> A3["3 errors:<br>extra, literal, literal"]
    end
    subgraph S2 ["2. retry with the error text"]
        direction LR
        B1["prompt +<br>“did not pass validation: …”"]
    end
    subgraph S3 ["3. second answer: GOOD"]
        direction LR
        C1["category: Економіка (economy)<br>sentiment: нейтральна (neutral)"] --> C2{"model_validate_json"}
        C2 -- "yes" --> C3["NewsAnalysis<br>calls: 2"]
    end
    subgraph S4 ["4. if the second one had failed too"]
        direction LR
        D1["InvalidLLMOutput"] --> D2["502<br>invalid model answer"]
    end
    S1 --> S2 --> S3
    S3 -. "FENCED, WRONG" .-> S4

    class A1,C1 step
    class A2,C2 decision
    class A3 error
    class B1 warning
    class C3 success
    class D1,D2 error
```

Through the API it goes the same way, only the final result becomes an HTTP code:

```text
POST /api/news/1/analyze (LLM двічі не так) 502 {'detail': 'невалідна відповідь моделі: fake: відповідь не пройшла перевірку двічі: 2 помилок'}
```

(The line says "LLM wrong twice", and the message is "invalid model answer: the answer failed validation twice: 2 errors".)

The number at the end is the number of errors in the **second** answer: its check is the one that failed last.

- **`extra="forbid"`**: an answer with a field we did not ask for means that the model is not answering our question. This is not an answer you can "trim a little".
- **`Literal`** cuts off invented topics and English values that do not exist in the database and the statistics.
- **One retry with the text of the errors**, no more: every attempt is paid tokens. A second failure is `InvalidLLMOutput` → `502`. It is not the client's fault, so not `422`.
- **Without the boundary** the invented topic `"Фінанси"` would get into the database, into the `?ai_category=` filter and into the statistics, and maybe only a reader would notice.

A **token** here is a unit of text that you pay the LLM provider for. More attempts mean a bigger bill.

LLM reliability in a wider sense (timeouts, a breaker, prompt injection) is on the page [LLM Errors: Timeouts and Retries](../09_integrations/llm_reliability.md#contract).

## Your own Redis is also "outside" { #own-storage }

The data in your own cache was written by your code, but perhaps by an *older version* of your code, with a different schema. So News Hub reads from Redis through a model too:

```python title="steps/07_llm_api/news_hub/analysis.py (fragment)"
async def get(self, title: str) -> NewsAnalysis | None:
    try:
        raw = await self._redis.get(f"llm:analysis:{text_hash(title)}")
    except RedisError:
        return None                               # the cache is a speed-up, not a condition for working
    try:
        return NewsAnalysis.model_validate_json(raw) if raw else None
    except ValidationError:                       # a record in the old format is just a cache miss
        return None
```

A **cache** is a fast store of ready results, so that you do not compute them again. A **cache miss** is the situation "this is not in the cache": then the result is computed anew.

Line by line:

1. **`self._redis.get(...)`**: read the record by its key. The key is built from a hash of the title.
2. **`except RedisError: return None`**: Redis is unavailable? No harm: the cache only speeds up the work, and without it everything works, just slower.
3. **`model_validate_json(raw)`**: check the record with a model, like any data from outside.
4. **`except ValidationError: return None`**: the record did not pass? Treat it as if it were not there.

??? question "Think: Redis holds the record `{"summary": "старий формат", "topic": "Економіка"}`: the field was called `topic`, and now it is `category`. What will `get` return?"
    ```text
    --- 3. Redis — теж дані ззовні
       кеш зі старим форматом → None
    ```

    (The output says: "Redis is data from outside too", "cache with the old format → None".)

    `None`: a cache miss. Not a `500` and not a model with an empty topic.

The record `{"summary": "старий формат", "topic": "Економіка"}` ("old format", "Economy") did not pass `NewsAnalysis`, and the cache returned "nothing", not an error. The consequence is one extra LLM call, not a `500` on every request until the record expires. In the same way `JobStore.get` in step 4 returns `JobStatus.model_validate(data)`, not a raw dictionary from Redis. And `PROMPT_VERSION` in the cache key makes old records invisible as soon as the prompt or the schema changes.

"The record expires": every record in the cache has a **TTL** (time to live). When it runs out, Redis deletes the record by itself.

## Environment variables { #env }

Settings are data from outside too: a person types them, Compose substitutes `$variables`, CI passes secrets. News Hub does not use `pydantic-settings`; it checks the environment with loader functions that accept `env: Mapping[str, str]` and are called at startup (`lifespan`) ([`security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/security.py), [`webhooks.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/webhooks.py), [`bot/settings.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/bot/settings.py), step 12):

`lifespan` is a FastAPI function that runs once at application startup (and once at shutdown). Whatever breaks in it stops the startup.

??? question "Think: `load_admin_settings` gets an empty dictionary. Then a short `JWT_SECRET`. Then a cut-off hash `$2b$12`. What happens in each case: `None`, settings or an error?"
    ```text
    load_admin_settings({}) → None
    load_admin_settings({'JWT_SECRET': 'secret', 'ADMIN_PASSWORD_HASH': 'x'}) → RuntimeError: JWT_SECRET має бути не коротшим за 32 символи; згенеруй: python -m news_hub.security
    load_admin_settings({'JWT_SECRET': 'ssssssssssssssssssssssssssssssssssssssss', 'ADMIN_PASSWORD_HASH': '$2b$12'}) → RuntimeError: ADMIN_PASSWORD_HASH — bcrypt-хеш ($2b$12$ + 53 символи), а не пароль і не обрізаний рядок; у .env для Compose — в одинарних лапках; згенеруй: python -m news_hub.security
    load_admin_settings({'BOT_ADMIN_IDS': '1001, @olena'}) → RuntimeError: BOT_ADMIN_IDS — числові id Telegram через кому, наприклад 1001,2002
    load_webhook_secret({'WEBHOOK_SECRET': '123'}) → RuntimeError: WEBHOOK_SECRET має бути не коротшим за 32 символи
    load_bot_settings({'BOT_TOKEN': '1:x', 'TELEGRAM_WEBHOOK_URL': 'http://bot.example'}) → RuntimeError: TELEGRAM_WEBHOOK_URL: Telegram надсилає webhook лише на https://
    ```

    (The messages mean, in order: `JWT_SECRET` must be at least 32 characters, generate one with the command; `ADMIN_PASSWORD_HASH` must be a bcrypt hash, not a password and not a cut-off string, and in the `.env` for Compose it goes in single quotes; `BOT_ADMIN_IDS` are numeric Telegram ids separated by commas; `WEBHOOK_SECRET` must be at least 32 characters; Telegram sends webhooks only to `https://`.)

    An empty dictionary gives `None`. Everything else gives a `RuntimeError` with an explanation.

- **Three states, not two.** Nothing is set: `None`, the feature is off, the endpoints answer `503`. Set correctly: `AdminSettings`. Set **incorrectly**: a crash at startup. "Incorrect" does not silently turn into "off".
- **The message explains what to do** and does not contain the value of the secret.
- **`$2b$12` instead of a hash** is not made up: Compose substitutes `$variables` in an unquoted `.env` and cuts the bcrypt hash. Without a check at startup this would be a `500` at the first login ([`$` in `.env`](settings.md#dollar)).

`503 Service Unavailable` means "the service is not available right now". Here: the admin panel is not configured, so the write endpoints say honestly that they do not work.

Numeric settings in News Hub are read more simply, and their boundary is weaker:

```text
$ RATE_LIMIT_REQUESTS="п'ять" python -c "import news_hub.middleware"
  File "news_hub/middleware.py", line 43, in <module>
    RATE_LIMIT_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", "5"))
                          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
ValueError: invalid literal for int() with base 10: "п'ять"
```

(`п'ять` is the word "five".)

The application does not start here either, and that is right. But the message does not say which variable is at fault, and a negative or zero value would pass without an error. `pydantic-settings` gives all fields types, limits (`Field(gt=0)`) and a `ValidationError` with the name of the variable at once. The two approaches are compared on the page [Settings](settings.md#news-hub).

## Webhook: first the signature, then the model { #webhook }

A **webhook** is a request that another service sends to your server by itself when something happens. For example, every hour a scheduler sends "time to collect the news". The body of a webhook is raw `bytes` from anyone on the internet. The order of the checks in `POST /api/webhooks/scrape` (step 8) is part of the boundary:

```python title="steps/12_ci_cd/news_hub/api.py (fragment)"
body = await request.body()
try:
    delivery = verify_signature(secret, request.headers, body)      # 1. who sent it and when
except WebhookRejected as error:
    raise HTTPException(error.status_code, detail=str(error)) from error
try:
    scrape_request = ScrapeRequest.model_validate_json(body or b"{}")   # 2. what they sent
except ValidationError as error:         # include_input=False: raw bytes cannot be serialized into the JSON response
    raise HTTPException(422, detail=error.errors(include_url=False, include_context=False,
                                                  include_input=False)) from error
```

A **signature** is a short code that the sender computes from the request body and a shared secret. The server computes the same and compares. They match, so the request was sent by someone who knows the secret, and the body was not changed on the way.

??? question "Think: why the signature first and the model second? What is lost if you swap them?"
    The signature is computed over the **raw bytes**. If you parse the JSON first, an unknown sender gets a `422` with a full description of the model: which fields there are, which values are allowed. That is a hint for an attack. And checking the signature is cheap and cuts off all strangers at once, with a short `401`.

The signature is computed over the **raw bytes**, so they are checked before parsing: an unknown sender does not even get a `422` with a description of the model. After that comes the same `ScrapeRequest` as for `POST /api/scrape`: one model for one action, whichever door the request came through. More in [Webhook Signature Verification in Python with HMAC](../08_security/webhooks_and_signatures.md#raw-body).

## The answer to the story { #solution }

Back to Dmytro's incident log.

??? question "Think: at which boundary should each of the five incidents have stopped, and what should have happened instead of a quiet breakage?"
    1. **Half as much news**: the boundary HTML → `NewsItem`. News should not have vanished silently: `Rejected` with reasons and a growing `news_found − news_valid` in the collection report would have shown the changed markup on the very first day.
    2. **The topic "Фінанси"**: the boundary of the LLM answer. `Literal` in `NewsAnalysis` rejects an invented topic, then comes one retry, then `502`. It does not get into the database.
    3. **`500` because of Redis**: your own cache is also "outside". A record in the old format must become a cache miss (`None`), not a crash.
    4. **The admin panel "switched off"**: the boundary of the environment. Three states: "not set" is `None`, "set incorrectly" is a `RuntimeError` at startup. The cut-off hash would have stopped the startup with an explanation.
    5. **Strangers' webhooks**: first the signature (`401`), only then the model. A stranger does not see the description of the model.

## In News Hub { #news-hub }

| Boundary | Raw data | Model / check | Refusal | File, step |
|---|---|---|---|---|
| feed HTML | `list[RawNews]` | `NewsItem` through `validate_news` | `Rejected` with reasons | `models.py`, 2 |
| snapshot file | JSON | `TypeAdapter(list[RawNews])` | `ValidationError` at loading | `snapshot.py`, 2 |
| news collection | body of `POST /api/scrape` | `ScrapeRequest` | `422` | `api.py`, 2 |
| new news item | `NewsCreate` (strings) | `NewsItem.from_raw` in `try` | `422` without `body` in `loc` | `api.py`, 3 |
| change of a news item | body of `PATCH` | `NewsPatch` + `not_null` | `422` | `api.py`, 3 |
| job state | JSON from Redis | `JobStatus.model_validate` | — | `jobs.py`, 4 |
| LLM analysis | `reply.text` | `NewsAnalysis.model_validate_json` | retry → `InvalidLLMOutput` → `502` | `analysis.py`, 7 |
| analysis cache | JSON from Redis | `NewsAnalysis.model_validate_json` | cache miss | `analysis.py`, 7 |
| RSS source | URL from an admin | `check_url` when adding, `safe_fetch` when downloading (SSRF) | `400` "forbidden address" | `safe_fetch.py`, `api.py`, 8 |
| collection webhook | `bytes` + headers | signature → `ScrapeRequest` | `401` / `409` / `422` | `webhooks.py`, `api.py`, 8 |
| Telegram update | JSON + a secret in a header | secret → `Update.model_validate` | `401` / `400` | `api.py`, 9 |
| environment | `os.environ` | `load_admin_settings`, `load_webhook_secret`, `load_bot_settings` | `RuntimeError` at startup | `security.py`, `webhooks.py`, `bot/settings.py`, 8–9 |

A few rows that have not appeared in the chapter yet:

- **RSS source.** An administrator adds the addresses of RSS feeds. `check_url` and `safe_fetch` do not let the server download an internal address. **SSRF** (Server-Side Request Forgery) is an attack in which the server is made to download an address chosen by the attacker.
- **Collection webhook: a repeat.** A repeat of the same delivery (the same `X-Webhook-Delivery`) does not start a second collection. In the code of steps 8–12 it is answered with `200` and the same job, not with `409`: a sender that did not wait for the answer sees success and does not repeat in a loop. `409` happens only in one narrow case: the repeat arrived while the first delivery had not yet managed to create a job.
- **Telegram update.** A message from Telegram for the bot. First the secret in the header, then the `Update` model.

The boundary works on the way out too: `response_model=NewsOut` lets into the response only the described fields, even if `NewsRow` has more ([`from_attributes`](config_dict.md#from-attributes)).

## Traps { #traps }

Each trap here is a hole in the trust boundary. Try to predict the consequence.

### Case 1: checking "where it is needed" { #trap-scattered }

The statistics function checks that `category` is not empty. The bot function checks that `url` starts with `https`. The database function checks nothing.

??? question "Think: where will a news item without a `url` fail?"
    You cannot know in advance: where a `url` is first needed. Most likely it is a `KeyError` in the database, ten calls away from the place where the news item came in. And the rules differ from place to place.

    **Rule:** one model at the entrance, and after that only it.

### Case 2: `dict` after the boundary { #trap-dict }

There is a boundary, but the functions inside accept `dict[str, Any]`.

??? question "Think: what will mypy be unable to notice?"
    That raw data got past the check. For mypy a raw dictionary and `NewsItem.model_dump()` are equally a `dict`.

    **Rule:** functions inside accept models.

### Case 3: `except: continue` { #trap-continue }

Bad news items are just skipped: `try: ... except: continue`.

??? question "Think: how will Dmytro learn that a site changed its markup?"
    He will not, until somebody notices that there is less news. This is Dmytro's first incident.

    **Rule:** `Rejected` with reasons, a counter in the report.

### Case 4: "but we gave it a schema" { #trap-llm-schema }

The LLM got a JSON Schema, so the answer is "surely correct", and it goes into the database without a check.

??? question "Think: what gets into the database if the model answers with the topic `"Фінанси"`?"
    An invented topic: into the database, into the filter and into the statistics. A schema in a prompt is a request, not a guarantee.

    **Rule:** `model_validate_json` + `extra="forbid"` + `Literal`.

### Case 5: `422` for the server's data { #trap-422 }

An LLM answer or a database row did not pass the model, and the handler returns `422`.

??? question "Think: what will the client do after getting `422`?"
    It will try to "fix the request", although the request is correct. The server is at fault.

    **Rule:** `5xx` for the server's data, `422` only for the client's data.

### Case 6: your own Redis is trusted { #trap-redis }

The code reads from Redis with `json.loads(raw)` and takes `data["category"]` right away.

??? question "Think: what happens after an update that renamed a field?"
    Every request that takes data from the cache is a `500` until the old records expire. This is Dmytro's third incident.

    **Rule:** read through a model; invalid is a miss.

### Case 7: "incorrect" = "off" { #trap-disabled }

A settings loader returns `None` both when the variables are absent and when they are bad.

??? question "Think: what will the administrator see after deploying with a cut-off hash?"
    Nothing. The application starts, and the admin panel silently does not work. This is the fourth incident.

    **Rule:** set incorrectly means a crash at startup.

### Case 8: the model before the signature { #trap-signature }

A webhook first parses the body with a model and then checks the signature.

??? question "Think: what will a stranger with a bad body get?"
    A `422` with a description of the model's fields. They should have got only a `401`.

    **Rule:** first the signature of the raw bytes, then the model.

### All the traps together { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| checking "where it is needed" | different rules in different places; a `KeyError` far from the cause | one model at the entrance, and after that only it |
| `dict` / `Any` in signatures after the boundary | mypy does not see that raw data got past the check | functions inside accept models |
| `try: … except: continue` for bad records | the parser broke and nobody knows | `Rejected` with reasons, a counter in the report |
| trusting JSON from an LLM "because we gave a schema" | invented values in the database and statistics | `model_validate_json` + `extra="forbid"` + `Literal` |
| `ValidationError` from an LLM or the database → `422` | the client is told "fix your request", but the server is at fault | `5xx` for the server's data, `422` only for the client's data |
| treating your own Redis as trusted | after a schema change every request from the cache is a `500` | read through a model; invalid is a miss |
| a wrong `.env` → "the feature is off" | the admin panel silently does not work in production | set incorrectly means a crash at startup |
| parsing the webhook body before checking the signature | a stranger sees the model and the errors | first the signature of the raw bytes, then the model |

## Debugging { #debugging }

When a boundary rejected something, here is where to look for the reason:

- **How much did the boundary reject?** For the parser: `news_found` and `news_valid` in the report of `POST /api/scrape`, the first reasons in `rejected`. A difference that suddenly grew is a sign of a changed markup of the site.
- **Why was it rejected?** `error.errors()`: `type` and `loc` say which rule and which field ([the structure of a `ValidationError`](validation_error.md#structure)).
- **The LLM part answers `502`**: the log has `невалідна відповідь (N помилок) — повтор` ("invalid answer (N errors), retrying"). Check the same text directly: `NewsAnalysis.model_validate_json(reply_text)`.
- **The cache "does not work"** after an update: records in the old format quietly become misses. This is expected, they disappear with the TTL. If there are too many misses, check `PROMPT_VERSION` and the schema.
- **The application does not start**: read the last line of the traceback: the News Hub loaders name the variable and explain what is wrong with it. For `int(os.getenv(...))` look at the line of code above the `ValueError`.

## Security { #security }

- **The boundary is the first line, not the whole defence.** `NewsItem` checks the domain, but `endswith("rbc.ua")` lets through `fakerbc.ua` ([the boundary is not perfect yet](../tutorials/02_typing_pydantic/trust_boundary.md#not-yet)). A rule at the boundary has to be tested the same way as any access check.
- **Validation does not make data safe for every context.** A checked title still has to be escaped in the bot's HTML and must not be glued into SQL as a string. Pydantic guarantees the shape and the type, not the absence of `<script>` or of instructions for an LLM.
- **An LLM answer is an untrusted source** (OWASP LLM05, Improper Output Handling): only the listed values, no "do what the model said".
- **Data from other people's APIs is a boundary too** (OWASP API10, Unsafe Consumption of APIs): RSS, ogimet and Telegram are checked the same way as a client.
- **`input` in a validation error** is raw data, including passwords and tokens. Do not return it to the client and do not write it into the log ([`ValidationError`: security](validation_error.md#security)).
- **Expensive checks come after cheap ones.** The signature and the body size before `model_validate_json`, the domain before the outgoing request.

**OWASP** is an open community for web application security. Its "Top 10" lists name the most common vulnerabilities; two of them are mentioned here: for APIs and for applications with LLMs.

## Summary { #summary }

1. **Everything from outside is raw**: HTML, a request body, an LLM answer, records of your own Redis, environment variables, a webhook.
2. **Check once, at the boundary.** After that functions accept models, not dictionaries. mypy watches the code, Pydantic watches the data.
3. **The reaction to a refusal depends on whose fault it is**: the site gives `Rejected`, the client `422`, the LLM a retry and `502`, the old cache a miss, the administrator a crash at startup, a stranger `401`.
4. **What was rejected does not vanish silently.** You see it in a report, in a log or in a message at startup.
5. **The boundary is the first line, not the whole defence.** Its rules need tests too, and checked data has to be escaped in every context.

## Check yourself { #questions }

1. Why does `RawNews` have all fields of type `str`, while `NewsItem` has `HttpUrl`, `Literal`, `time`?
2. What does News Hub do with a news item that did not pass `NewsItem`, and why does it not skip it silently?
3. Why does the `loc` of an error have no `body` in `POST /api/news`, but has it in `POST /api/scrape`?
4. An LLM answer failed `NewsAnalysis` twice. Which code does the client get, and why not `422`?
5. Why check data from your own Redis?
6. How does "the variable is not set" differ from "the variable is set incorrectly" in `load_admin_settings`?
7. Why is the webhook signature checked before `model_validate_json`?

??? success "Answers"

    1. `RawNews` describes what really is in the HTML: strings without guarantees. `NewsItem` describes what is guaranteed after the check. The difference of the types shows where the boundary is, and mypy will not let you pass one instead of the other.
    2. It puts it into `Rejected` together with the raw data and the reasons. A silent skip hides a broken parser: there is just less news, and nobody knows why.
    3. `ScrapeRequest` is checked by FastAPI, and it adds the source (`body`). `NewsCreate` is raw strings, and `NewsItem.from_raw` checks them in the route code, so `loc` is a path inside `NewsItem`.
    4. `502`: the data is bad through the model's fault, and the client can fix nothing in its request.
    5. The record may have been written by an older version of the code with another schema. An invalid record must become a cache miss, not a `500`.
    6. Not set: `None`, the feature is off (`503`). Set incorrectly: a `RuntimeError` at startup, so that the mistake is seen at once and not in production.
    7. The signature is computed over the raw bytes; until it is checked, you do not know who the sender is. A stranger's request should not even reach JSON parsing.

## Reference { #reference }

Copies of the tables of this chapter for quick lookup.

### Whose fault it is and what to do { #reference-reaction }

| Boundary | Whose fault is bad data | Reaction | Step |
|---|---|---|---|
| HTML → `NewsItem` | the site or the parser | put into `Rejected` with reasons, keep the rest | [2](../tutorials/02_typing_pydantic/index.md) |
| request body → model | the client | `422` with `loc` and `msg` | [1](../tutorials/01_fastapi_basics/index.md), [2](../tutorials/02_typing_pydantic/newsitem_in_api.md), [3](../tutorials/03_sqlalchemy_alembic/index.md) |
| LLM answer → `NewsAnalysis` | the model | one retry, then `502` | [7](../tutorials/07_llm_api/index.md) |
| Redis → `NewsAnalysis`, `JobStatus` | an older version of our own code | a cache miss, not an error | [4](../tutorials/04_middleware_redis/index.md), [7](../tutorials/07_llm_api/index.md) |
| environment → settings | whoever deploys | a crash at startup with an explanation | [8](../tutorials/08_security/index.md), [9](../tutorials/09_telegram_bot/index.md) |
| webhook → `ScrapeRequest` | the sender or an attacker | first the signature (`401`), then the model (`422`) | [8](../tutorials/08_security/index.md) |

### All the boundaries of News Hub { #reference-news-hub }

| Boundary | Raw data | Model / check | Refusal | File, step |
|---|---|---|---|---|
| feed HTML | `list[RawNews]` | `NewsItem` through `validate_news` | `Rejected` with reasons | `models.py`, 2 |
| snapshot file | JSON | `TypeAdapter(list[RawNews])` | `ValidationError` at loading | `snapshot.py`, 2 |
| news collection | body of `POST /api/scrape` | `ScrapeRequest` | `422` | `api.py`, 2 |
| new news item | `NewsCreate` (strings) | `NewsItem.from_raw` in `try` | `422` without `body` in `loc` | `api.py`, 3 |
| change of a news item | body of `PATCH` | `NewsPatch` + `not_null` | `422` | `api.py`, 3 |
| job state | JSON from Redis | `JobStatus.model_validate` | — | `jobs.py`, 4 |
| LLM analysis | `reply.text` | `NewsAnalysis.model_validate_json` | retry → `InvalidLLMOutput` → `502` | `analysis.py`, 7 |
| analysis cache | JSON from Redis | `NewsAnalysis.model_validate_json` | cache miss | `analysis.py`, 7 |
| RSS source | URL from an admin | `check_url` when adding, `safe_fetch` when downloading (SSRF) | `400` "forbidden address" | `safe_fetch.py`, `api.py`, 8 |
| collection webhook | `bytes` + headers | signature → `ScrapeRequest` | `401` / `409` / `422` | `webhooks.py`, `api.py`, 8 |
| Telegram update | JSON + a secret in a header | secret → `Update.model_validate` | `401` / `400` | `api.py`, 9 |
| environment | `os.environ` | `load_admin_settings`, `load_webhook_secret`, `load_bot_settings` | `RuntimeError` at startup | `security.py`, `webhooks.py`, `bot/settings.py`, 8–9 |

### Typical mistakes { #reference-mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| checking "where it is needed" | different rules in different places; a `KeyError` far from the cause | one model at the entrance, and after that only it |
| `dict` / `Any` in signatures after the boundary | mypy does not see that raw data got past the check | functions inside accept models |
| `try: … except: continue` for bad records | the parser broke and nobody knows | `Rejected` with reasons, a counter in the report |
| trusting JSON from an LLM "because we gave a schema" | invented values in the database and statistics | `model_validate_json` + `extra="forbid"` + `Literal` |
| `ValidationError` from an LLM or the database → `422` | the client is told "fix your request", but the server is at fault | `5xx` for the server's data, `422` only for the client's data |
| treating your own Redis as trusted | after a schema change every request from the cache is a `500` | read through a model; invalid is a miss |
| a wrong `.env` → "the feature is off" | the admin panel silently does not work in production | set incorrectly means a crash at startup |
| parsing the webhook body before checking the signature | a stranger sees the model and the errors | first the signature of the raw bytes, then the model |

The output of the examples was checked again on 2026-12-10 with Pydantic 2.14.4 and FastAPI 0.166 (steps 1, 7 and 12): it matches what is shown in the chapter.

## What is next { #next }

[Part IV. Async and Concurrency](../04_async/README.md): what the server does while it waits for the network and the database. To return to how FastAPI turns models into request checking, `422` and OpenAPI, see [FastAPI Basics: Endpoints, Parameters, Pydantic, Depends](../03_fastapi_core/README.md). Everything from Part III on a real project is in [Step 2. Types and Pydantic](../tutorials/02_typing_pydantic/index.md).

**Sources:** Pydantic — [Models — Validating data](https://docs.pydantic.dev/latest/concepts/models/#validating-data), [JSON — JSON parsing](https://docs.pydantic.dev/latest/concepts/json/#json-parsing), [Type Adapter](https://docs.pydantic.dev/latest/concepts/type_adapter/), [Validators](https://docs.pydantic.dev/latest/concepts/validators/), [Configuration — extra](https://docs.pydantic.dev/latest/api/config/#pydantic.config.ConfigDict.extra); FastAPI — [Request Body](https://fastapi.tiangolo.com/tutorial/body/), [Handling Errors](https://fastapi.tiangolo.com/tutorial/handling-errors/), [Response Model](https://fastapi.tiangolo.com/tutorial/response-model/); [OWASP API Security Top 10 — API10:2023 Unsafe Consumption of APIs](https://owasp.org/API-Security/editions/2023/en/0xaa-unsafe-consumption-of-apis/); [OWASP Top 10 for LLM Applications — LLM05:2025 Improper Output Handling](https://genai.owasp.org/llmrisk/llm052025-improper-output-handling/); [The Twelve-Factor App — III. Config](https://12factor.net/config).

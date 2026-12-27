---
title: "FastAPI with Pydantic Models: Replace dict in Your API"
description: "How to move FastAPI endpoints from dictionaries to Pydantic models: response_model, checks before saving, HttpUrl in the request body, fields in /docs."
---

# FastAPI with Pydantic Models: Replace dict in Your API

**In short.** To move from dictionaries to a model, check the data before saving it and set `response_model=list[NewsItem]` on the endpoint. Then `/docs` shows the fields, the response contains only what is described, and `HttpUrl` checks the addresses in a request. The endpoint addresses themselves do not change.

> Step 2 · chapter 4 of 4. Code: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/api.py), [`news_hub/store.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/store.py).
> Theory: [FastAPI Response Model, Status Codes and HTTPException](../../03_fastapi_core/responses_and_errors.md), [FastAPI Request Body: Pydantic BaseModel and 422 Errors](../../03_fastapi_core/request_body.md).

> **What you will take away from this chapter.** You will connect the `NewsItem` model to the service from step 1 and see how each of the five pains is closed: junk is rejected with a reason, a `KeyError` is impossible, `/docs` knows the fields, the language is taken from a parsed URL, and body errors have one format. The endpoints and addresses will not change — only what flows between them will.

## The Task { #task }

Remember Taras's five complaints from [step 1](../01_fastapi_basics/pains.md). We already have everything to close them: the model `NewsItem` ([chapter 2](newsitem_model.md)) and `validate_news` ([chapter 3](trust_boundary.md)). But so far they live apart from the service: `GET /api/news` returns the same dictionaries.

??? question "Think: in which places of the service from step 1 should models appear? Name at least three."
    1. **Between the scraper and the store** — `validate_news`: only `NewsItem` objects get into the store.
    2. **At the output of `GET /api/news`** — `response_model=list[NewsItem]`: FastAPI knows the shape of the response.
    3. **In the body of `POST /api/scrape`** — `pages: list[HttpUrl]` with a validator instead of a check by hand.

    And two smaller ones: the scrape report and the statistics become the models `ScrapeReport` and `Stats`, so that `/docs` describes them too.

## The Idea: A Description of the Dish on the Plate { #idea }

In step 1 the waiter (FastAPI) checked the **order form** flawlessly, but did not look at what the cook put on the plate. Now a **description of the dish** appears in the kitchen: which ingredients, within what limits, what to do with defects.

- A defect does not go on the plate. It is put aside with a report: "the headline is too short", "the time 25:99". This is `validate_news` and `rejected`.
- The description of the dish is posted in the menu: the client knows what they will get before ordering. This is the `NewsItem` schema in `/docs`.
- The waiter compares the plate with the description before serving. This is `response_model`: FastAPI checks and filters the response with the model.

## Change 1: The Store Holds `NewsItem`, Scraping Checks { #store }

!!! tip "Interactive diagram"
    [From HTML to NewsItem: checked news and rejected](../../interactive/parser_validation_flow.html){ target=_blank }

The store now accepts only models. Nothing has to be guessed: the language, source and category are fields of the model, derived from the parsed URL ([`derive_from_url`](newsitem_model.md)).

```diff title="news_hub/store.py: step 1 → step 2"
-        self._items: dict[str, dict] = {}
+        self._items: dict[str, NewsItem] = {}
 ...
-                 if (not category or item["category"] == category)
-                 and (not source or guess_source(item) == source)
-                 and (not lang or guess_lang(item) == lang)]
+                 if (not category or item.category == category)
+                 and (not source or item.source == source)
+                 and (not lang or item.lang == lang)]
```

`guess_lang` and `guess_source` are gone. `item.category` instead of `item["category"]` is not just another notation: mypy knows the field exists, and a `KeyError` is impossible here in principle.

And in `scrape` the trust boundary now stands between the scraper and the store:

```python title="news_hub/api.py (fragment)"
    valid, rejected = validate_news(outcome.news)
    saved = store.add_many(valid)
    return ScrapeReport(
        source=request.source, mode=request.mode, total_time=outcome.total_time, pages=outcome.pages,
        news_found=len(outcome.news), news_valid=len(valid), news_saved=saved, news_total=store.count(),
        rejected=[f"{r.raw['url']}: {'; '.join(r.errors)}" for r in rejected[:5]],
    )
```

??? question "Think: the same fake scraper as in step 1 "found" a budget item, `Коротко` and a news item with the time `25:99`. What will the report say now, and what will Taras see?"
    ```text
    {'news_found': 3, 'news_valid': 1, 'news_saved': 1, 'news_total': 1}
    https://www.rbc.ua/ukr/news/short-2.html: title: String should have at least 10 characters
    https://www.rbc.ua/ukr/news/bad-time-3.html: published_time: Input should be in a valid time format, hour value is outside expected range of 0-23
    {'title': 'Уряд затвердив новий бюджет на рік', 'url': 'https://www.rbc.ua/ukr/news/budget-1.html', 'source': 'rbc.ua', 'lang': 'uk', 'category': 'Новини', 'published_time': '10:30:00'}
    ```

    Three were found, one passed the check. The two rejected ones are in the report, each with the address and the exact reason. Taras got one news item, and it has `source`, `lang`, `category` and a real time `10:30:00`.

The report counts `news_found` and `news_valid` separately. If tomorrow rbc.ua changes its layout and the parser starts pulling junk, you will see it at once: `news_valid` is much smaller than `news_found`, and the reason is in `rejected`. Nothing is lost silently.

## Change 2: `response_model` — A Response with a Description { #docs }

```diff title="news_hub/api.py: GET /api/news"
-@app.get("/api/news", tags=["news"], summary="Список новин", description=LIST_NEWS_DOC)
+@app.get("/api/news", response_model=list[NewsItem], tags=["news"], summary="Список новин", description=LIST_NEWS_DOC)
 async def list_news(
     ...
-) -> list[dict]:
+) -> list[NewsItem]:
```

One line, and three consequences:

1. **`/docs` knows the fields.** The response schema is a reference to `NewsItem`, not "an object with any fields".
2. **The JSON is built by the model.** `HttpUrl` becomes a string, `time` becomes the string `"HH:MM:SS"`, `None` becomes `null`.
3. **The response is checked and filtered.** If the function returns something that does not match the model, FastAPI will not send it to the client but fails with an error on the server. Extra fields that are not in the model do not get into the response.

??? question "Think: what does `/openapi.json` say now about the response of `GET /api/news`? Compare with step 1: `{'type': 'array', 'items': {'type': 'object', 'additionalProperties': True}}`."
    ```text
    {'type': 'array', 'items': {'$ref': '#/components/schemas/NewsItem'}, 'title': 'Response List News Api News Get'}
    ['title', 'url', 'source', 'lang', 'category', 'published_time'] ['title', 'url', 'source', 'lang', 'category']
    ```

    An element of the array is a reference to the `NewsItem` schema. It has six fields, five of them required: `published_time` may be `null`. Taras now knows from the description that `category` is always there, and in step 1 this was exactly the knowledge he lacked.

In `/docs` this is visible at once. In the **Schemas** section, `NewsItem`, `ScrapeReport`, `Stats` and `PageResult` have appeared:

![Swagger UI of step 2: in Schemas there are NewsItem, PageResult, ScrapeReport, ScrapeRequest, Stats](img/swagger_models.png)

And the example of the `200` response is built from the model: instead of `"additionalProp1": {}` from step 1 you see a news item with all its fields.

![GET /api/news in the Swagger UI of step 2: a response with source, lang, category, published_time and an example response by the NewsItem model](img/swagger_models_try.png)

## Change 3: The Report and the Statistics Are Models { #report }

`POST /api/scrape` and `GET /api/news/stats` returned a `dict` in step 1. Now each has its own model with field descriptions:

```python title="news_hub/api.py (fragment)"
class ScrapeReport(BaseModel):
    source: str = Field(description="live — сайт; snapshot — знімок")
    mode: str = Field(description="async — сторінки одночасно; sequential — по черзі")
    total_time: float = Field(description="скільки секунд тривав збір")
    pages: list[PageResult] = Field(description="кожна сторінка: час, кількість новин, помилка; для snapshot — []")
    news_found: int = Field(description="усього новин на сторінках (без дублікатів)")
    news_valid: int = Field(description="пройшли перевірку NewsItem")
    news_saved: int = Field(description="нових у сховищі")
    news_total: int = Field(description="у сховищі після збору")
    rejected: list[str] = Field(description="перші 5 причин відхилення")


class Stats(BaseModel):
    total: int = Field(description="усього новин", examples=[168])
    category: dict[str, int] = Field(description="категорія → кількість новин")
    lang: dict[str, int] = Field(description="мова → кількість новин")
    source: dict[str, int] = Field(description="джерело (домен) → кількість новин")
```

`Field(description=...)` gets into `/docs` next to every field. Now Taras does not have to ask what `news_valid` is: the description is in the schema. The descriptions in the code are in Ukrainian; they say what each counter means, for example "passed the `NewsItem` check" for `news_valid`.

??? question "Think: the statistics of the snapshot in step 1 said `category: {'': 168}`. What will they say now?"
    ```text
    {'total': 168, 'category': {'Новини': 168}, 'lang': {'ru': 138, 'uk': 30}, 'source': {'rbc.ua': 167, 'auto.rbc.ua': 1}}
    ```

    The category is derived from the section in the path (`/ukr/news/…` → `Новини`, "News"). In the snapshot all the news is from one section, so there is one category, but now it is a real one and not an empty string.

??? question "Think: why does `rejected` in the report hold only the first 5 reasons and not all the rejected news?"
    A report is the answer to one action, and it has to stay small. If rbc.ua changes its layout, all 168 items may be rejected, and the report would turn into a megabyte of repeats of one reason. Five are enough to see the problem; the counters `news_found` and `news_valid` show its scale.

## Change 4: `HttpUrl` in the Body Instead of a Check by Hand { #pages }

In step 1 the addresses in `pages` were checked by a loop with `urlsplit` and `HTTPException`. Now the rule lives in the body model:

```python title="news_hub/api.py (fragment)"
class ScrapeRequest(BaseModel):
    source: Literal["live", "snapshot"] = Field("live", description="live — сайт; snapshot — збережений знімок")
    mode: Literal["async", "sequential"] = Field("async", description="сторінки одночасно чи по черзі")
    pages: list[HttpUrl] | None = Field(None, max_length=20, description="порожньо — стандартний список сторінок")

    @field_validator("pages")
    @classmethod
    def only_rbc(cls, pages: list[HttpUrl] | None) -> list[HttpUrl] | None:
        for url in pages or []:
            if not (url.host or "").endswith("rbc.ua"):
                raise ValueError(f"сервер завантажує лише сторінки rbc.ua, а не {url.host}")
        return pages
```

- `list[HttpUrl]` — every element must be a real `http(s)://…` address.
- `@field_validator("pages")` — our rule for the field. Pydantic calls it **after** the type check; a `ValueError` becomes an ordinary `422` error with `loc`.

??? question "Think: the same three requests as in step 1: `not a url`, `ftp://www.rbc.ua/x`, `https://example.com/admin`. What will the server answer now?"
    ```text
    422 ['body', 'pages', 0] Input should be a valid URL, relative URL without a base
    422 ['body', 'pages', 0] URL scheme should be 'http' or 'https'
    422 ['body', 'pages'] Value error, сервер завантажує лише сторінки rbc.ua, а не example.com
    ```

    All three are a `422` in one format, with a `loc` down to the number of the list element. `ftp://` no longer reaches the scraper: the `HttpUrl` type checks the scheme. And `not a url` got the right explanation, "not an address", and not "not rbc.ua". The `only_rbc` validator is reached only by real addresses. The last message says "the server loads only rbc.ua pages, not example.com".

## The Pains of Step 1 Are Closed { #closed }

| Pain of step 1 | What closed it | Output now |
|---|---|---|
| junk reaches the client | `validate_news` between the scraper and the store | `news_valid: 1` of 3; two reasons in `rejected` |
| `KeyError` on a missing key | the store holds `NewsItem`; with `RawNews`, mypy sees a missing key before the run | the filter `?category=Економіка` → `200` |
| `/docs` does not know the fields | `response_model=list[NewsItem]`, `ScrapeReport`, `Stats` | `{'$ref': '#/components/schemas/NewsItem'}` |
| the language from a piece of a string | `derive_from_url`: `urlsplit` and the first segment of the path | `/rus/news/ukr/1.html` → `ru rbc.ua Новини` |
| the body checked by hand | `list[HttpUrl]` + `@field_validator` | three errors, one format with `loc` |

The tests of step 1 named `test_pain_*` are turned around here: `test_docs_know_news_fields` checks that the schema has all the fields of `NewsItem`, and `test_lang_from_parsed_url_not_substring` checks that the address `/rus/news/ukr/1.html` gives `ru`.

## Rule { #rule }

!!! tip "Rule"
    Check data from outside with a model once, at the boundary, before the store. Describe the response with a model (`response_model`), and the body with a model that has types and validators. Then `/docs`, the check and the error format come from one place and do not drift apart.

## Summary { #summary }

1. **`validate_news` between the scraper and the store** — only `NewsItem` objects get into the store; defects go to the report with a reason.
2. **`response_model=list[NewsItem]`** — the news schema is in `/docs`, the JSON is built by the model, the response is checked and filtered.
3. **The report and the statistics are models with `Field(description=...)`**: their fields are described in `/docs`.
4. **`list[HttpUrl]` and `@field_validator` in the body** replace the check by hand: one `422` format, the scheme of the address is checked.
5. **The endpoints and addresses did not change.** What flows between them changed: dictionaries became models.

## Check Yourself { #self-check }

1. You removed `response_model=list[NewsItem]` but left the annotation `-> list[NewsItem]`. What changes in `/docs`?
2. The report says `news_found: 168, news_valid: 0`. What happened, and where do you look for the cause?
3. Why did `ftp://www.rbc.ua/x` reach the scraper in step 1 and does not now?
4. Why is `item.category` in the store of step 2 more reliable than `item["category"]` in step 1, if the value is the same?

??? success "Answers"

    1. Nothing: if `response_model` is not set, FastAPI takes the shape of the response from the return annotation. Here they say the same.
    2. All the news was rejected: most likely the site changed its layout and the parser is pulling the wrong things. The reasons are in the `rejected` of the report: the first five will say which field does not pass.
    3. In step 1 only the domain was checked, not the scheme. The `HttpUrl` type checks the scheme too: only `http` and `https` are allowed.
    4. `NewsItem` guarantees that the field exists, and mypy knows its type. `item["category"]` on a dictionary without this key is a `KeyError` and a `500` at run time.

**Next:** [Checkpoint](checkpoint.md) — check that the step works, practice, and an honest list of what Pydantic will not solve.

**Official documentation:** [Response Model](https://fastapi.tiangolo.com/tutorial/response-model/) — the response type and field filtering; [Pydantic: Models](https://pydantic.dev/docs/validation/latest/concepts/models/) — validation and serialization.

---
title: "aiogram Bot Commands: Add One Backed by a FastAPI API"
description: "How to add a command to an aiogram Telegram bot: a pure function, a FastAPI endpoint, a client method, an HTML-escaped screen, a menu line and tests."
---

# aiogram Bot Commands: Add One Backed by a FastAPI API { #lab-05 }

**In short.** A new bot command has five parts: a function that counts, an API endpoint, a client method, the text of the answer and an aiogram handler. The server must do the counting, and the bot only checks the argument and shows the result. Then an app gets the same answer too. Escape the words from a language model before showing them.

| | |
|---|---|
| Starting point | [step 9](../tutorials/09_telegram_bot/index.md) — `steps/09_telegram_bot` |
| What it trains | the bot as an API client: a new endpoint, a `UserApi` method, an aiogram screen and command; a pure function separate from Telegram and the database; escaping text from an LLM; checking an argument; guard tests that force you to make a decision |
| Difficulty | ★★☆ |
| Estimated time | 2–3 hours |

## Story { #story }

Evening. Olena opens the News Hub bot to understand in a minute what happened today. `/digest` shows summaries of
the news, but to see the **main topics of the day** you have to read the whole list. Olena writes to the bot «що в тренді?» ("what is trending?") and gets
an answer to a question about the news: a long one and beside the point.

Yet the data for the answer already exists. After the LLM analysis every news item has up to five keywords (`NewsRow.keywords`). If you
count how many news items mention each word, you get a list of topics: «нбу — 3, інфляція — 2» ("NBU, the National Bank, 3; inflation, 2"). Olena could
subscribe straight from it: `/subscribe нбу`.

The first wish is to write an SQL query in a bot handler and count everything there. But in step 9 the bot is a **frontend** of our
API: it has no SQL of its own. In this lab you will walk the whole path of a new feature: from a pure function through an API endpoint
to a command in the Telegram menu.

## Goal { #goal }

**Problem.** Olena needs a command that shows the main topics of the latest news. The server has to count the topics: then
the bot, the Mini App and any other client will get the same answer, and the same API checks and
limits will apply to all of them.

**Change.** Five parts, each in its own layer:

1. **Logic** — a pure function `top_keywords(keyword_lists, limit)` in `news_hub/analysis.py`. It knows nothing about
   Telegram or about the database.
2. **API** — `GET /api/news/keywords?limit=N`: takes the 50 latest news items, keeps the analyzed ones, counts the topics. It does **not**
   call the LLM, it only reads the database.
3. **Client** — the method `UserApi.top_keywords(limit)` in `news_hub/bot/client.py`.
4. **Screen** — `top_view(data)` in `news_hub/bot/views.py`: the text of the answer, every word through `esc`.
5. **Command** — `cmd_top` in `news_hub/bot/handlers.py`, the aliases `/top` and «теми» ("topics") in `parsing.ALIASES`, a line in
   the menu (`COMMANDS`) and in `HELP`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph B1["1. the bot: Act('top')"]
        direction LR
        A1["«/top 3»<br>or «теми 3»"] --> A2{"is 3 a number<br>from 1 to 10?"}
        A2 -->|no| A3["Usage:<br>/top [1–10]"]
    end
    subgraph B2["2. the client: UserApi"]
        direction LR
        C1["GET /api/news/keywords<br>?limit=3"]
    end
    subgraph B3["3. the API: news_keywords"]
        direction LR
        D1["repo.latest(50)<br>only analyzed ones"] --> D2["top_keywords(…, 3)"]
    end
    subgraph B4["4. the bot: top_view"]
        direction LR
        E1["esc(word)<br>for each topic"] --> E2["🔥 Topics…<br>in Telegram"]
    end
    A2 -->|yes| B2
    B2 --> B3 --> B4

    class A1,C1,D1,D2,E1 step
    class A2 decision
    class A3 warning
    class E2 success
```

**Result.**

```text
🔥 Теми останніх новин (проаналізовано 3)
1. «нбу» — 3
2. «інфляція» — 2
3. «ставка» — 1

Стежити за темою: /subscribe <слово>
```

The bot speaks Ukrainian. The message says: "Topics of the latest news (analyzed 3)", then the words with their counts, and "To follow a topic: /subscribe <word>".

**Rule.** Write the logic as a pure function and test it separately. The server counts, the bot only checks the argument and shows
the answer. Escape everything that came from outside: the model wrote the keywords, so for the bot they are just as external
a text as a user's name or a headline.

## Where we start { #start }

```bash
cp -r steps/09_telegram_bot lab_05 && cd lab_05
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q
```

```text
600 passed, 2 deselected in 41.87s
```

Reread how the bot of step 9 is built:

- [The bot is a client of our API](../tutorials/09_telegram_bot/bot_structure.md#client) and
  [`news_hub/bot/client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/client.py)
  (`UserApi.stats` is the simplest method to copy from);
- [One action: a command, a button or a word](../tutorials/09_telegram_bot/bot_structure.md#parsing) and
  [`news_hub/bot/parsing.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/parsing.py)
  (`ALIASES`);
- [`news_hub/bot/handlers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/handlers.py)
  (`cmd_news`, `build_router`: the order of registration) and
  [`news_hub/bot/views.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/views.py)
  (`stats_view`, `HELP`);
- [HTML in the bot's replies](../tutorials/09_telegram_bot/html_replies.md#escape) (`esc`) and the Telegram twin (a test double)
  (["Telegram" without Telegram](../tutorials/09_telegram_bot/bot_structure.md#twin)).

## Requirements { #requirements }

1. **`top_keywords(keyword_lists: list[list[str]], limit: int) -> list[tuple[str, int]]`** (`news_hub/analysis.py`):
    - words are compared ignoring case and surrounding spaces (`strip().casefold()`) and are returned in this form;
    - one news item gives a word at most one vote, even if the model repeated it twice;
    - empty words are skipped;
    - order: more news first; on a tie, alphabetically, so that the answer does not depend on the order of rows in the database.
2. **`GET /api/news/keywords`** (`news_hub/api.py`, tag `news`):
    - `limit: Annotated[int, Query(ge=1, le=10)] = 5`;
    - the response is `{"analyzed": K, "keywords": [{"keyword": "нбу", "count": 3}, …]}`, where `K` is how many of the 50 latest
      news items (`NewsRepository.latest(50)`) have already been analyzed (`analyzed_at is not None`);
    - public (it only reads the database, like `GET /api/news/stats`) and declared **before** `/api/news/{news_id}`.
3. **Client.** `UserApi.top_keywords(limit)` returns the `TopKeywords` model from `client.py` (only the fields that the bot
   reads).
4. **Screen.** `top_view(data)`:
    - no topics at all → `Ще немає проаналізованих новин — спершу /digest.` ("No analyzed news yet — start with /digest.");
    - otherwise the first line is `🔥 <b>Теми</b> останніх новин (проаналізовано K)`, then `place. «word» — count`,
      an empty line and the hint `Стежити за темою: /subscribe &lt;слово&gt;`. Every word goes through `esc`.
5. **Command.** `/top [N]`: `N` from 1 to 10, default 5. Anything else (`0`, `11`, `багато` ("many"), `²`) gives
   `Використання: /top [1–10]` ("Usage: …") without a request to the API. The words «теми 3» work the same as `/top 3`.
6. **Registration:** `"/top"` and `"теми"` in `ALIASES` (with an argument), `Act("top")` in `build_router` **before**
   `F.text`, `BotCommand(command="top", …)` in `COMMANDS`, a mention of `/top [N]` in `HELP`.
7. **Existing tests** change in exactly two places, and both are guard tests of the endpoint list:
   `PUBLIC` in `tests/integration/test_admin_api.py` and the set of paths in `test_openapi_lists_endpoints`
   (`tests/integration/test_api.py`). A new public endpoint is a deliberate decision, and these tests must know about it.

## Acceptance criteria { #acceptance }

```python title="tests/unit/test_top_keywords.py"
"""Lab 5: counting topics for /top — a pure function, without a database or Telegram."""
from news_hub.analysis import top_keywords


def test_counts_case_insensitively_once_per_news() -> None:
    lists = [["НБУ", "облікова ставка"], ["нбу", "НБУ", "інфляція"], [" Інфляція ", "НБУ"], []]
    assert top_keywords(lists, 5) == [("нбу", 3), ("інфляція", 2), ("облікова ставка", 1)]


def test_ties_alphabetical_and_limit() -> None:
    lists = [["б", "в"], ["а", "в"], ["а", "б"]]
    assert top_keywords(lists, 2) == [("а", 2), ("б", 2)]


def test_blank_keywords_are_ignored() -> None:
    assert top_keywords([["", "  "], ["бюджет"]], 5) == [("бюджет", 1)]
```

```python title="tests/integration/test_bot_top.py"
"""Lab 5: /top — the topics of the latest news. The API counts (GET /api/news/keywords), the bot only shows."""
import httpx
import pytest

from news_hub.analysis import NewsAnalysis
from news_hub.bot.factory import COMMANDS
from news_hub.models import NewsItem
from news_hub.repository import NewsRepository

from .conftest import BotHarness

pytestmark = pytest.mark.asyncio

NO_TOPICS = ["Ще немає проаналізованих новин — спершу /digest."]


async def add_analyzed(telegram: BotHarness, *keyword_lists: list[str], plain: int = 0) -> None:
    """News with an analysis (keywords as from an LLM) and `plain` news without an analysis."""
    async with telegram.factory() as session:
        repo = NewsRepository(session)
        for number, keywords in enumerate(keyword_lists, 1):
            row = await repo.create(NewsItem.model_validate(
                {"title": f"Проаналізована новина номер {number}", "url": f"https://www.rbc.ua/ukr/news/a-{number}.html"}))
            await repo.save_analysis(row, NewsAnalysis(summary="Підсумок новини.", category="Економіка",
                                                       sentiment="нейтральна", keywords=keywords))
        for number in range(plain):
            await repo.create(NewsItem.model_validate(
                {"title": f"Новина без аналізу номер {number}", "url": f"https://www.rbc.ua/ukr/news/p-{number}.html"}))
        await session.commit()


# --- API: the server counts --------------------------------------------------

async def test_api_counts_only_analyzed(telegram: BotHarness, aclient: httpx.AsyncClient) -> None:
    assert (await aclient.get("/api/news/keywords")).json() == {"analyzed": 0, "keywords": []}
    await add_analyzed(telegram, ["НБУ", "ставка"], ["нбу", "інфляція"], ["Інфляція", "НБУ"], plain=2)
    response = await aclient.get("/api/news/keywords", params={"limit": 2})
    assert response.status_code == 200
    assert response.json() == {"analyzed": 3, "keywords": [{"keyword": "нбу", "count": 3},
                                                           {"keyword": "інфляція", "count": 2}]}


@pytest.mark.parametrize("limit", ["0", "11", "багато"])
async def test_api_bad_limit_is_422_about_limit(aclient: httpx.AsyncClient, limit: str) -> None:
    response = await aclient.get("/api/news/keywords", params={"limit": limit})
    assert response.status_code == 422
    # the error is in limit, not in news_id: the route is declared before /api/news/{news_id}
    assert [error["loc"] for error in response.json()["detail"]] == [["query", "limit"]]


# --- the bot: checks the argument and shows ----------------------------------

async def test_top_without_analysis(telegram: BotHarness) -> None:
    assert await telegram.say("/top") == NO_TOPICS
    await add_analyzed(telegram, plain=3)
    assert await telegram.say("/top") == NO_TOPICS


async def test_top_counts_and_orders(telegram: BotHarness) -> None:
    await add_analyzed(telegram, ["НБУ", "ставка"], ["нбу", "інфляція"], ["Інфляція", "НБУ"], plain=2)
    [reply] = await telegram.say("/top")
    assert reply.splitlines() == [
        "🔥 <b>Теми</b> останніх новин (проаналізовано 3)",
        "1. «нбу» — 3",
        "2. «інфляція» — 2",
        "3. «ставка» — 1",
        "",
        "Стежити за темою: /subscribe &lt;слово&gt;",
    ]
    [short] = await telegram.say("теми 1")                  # the word works the same way as the command
    assert "1. «нбу» — 3" in short and "інфляція" not in short


async def test_keywords_from_llm_are_escaped(telegram: BotHarness) -> None:
    """The model wrote the keywords — for the bot it is external text. The twin rejects invalid HTML."""
    await add_analyzed(telegram, ["<script>", "A&B"])
    [reply] = await telegram.say("/top")
    assert "«&lt;script&gt;» — 1" in reply and "«a&amp;b» — 1" in reply


@pytest.mark.parametrize("args", ["0", "11", "багато", "²"])
async def test_top_bad_argument(telegram: BotHarness, args: str) -> None:
    await add_analyzed(telegram, ["НБУ"])
    assert await telegram.say(f"/top {args}") == ["Використання: /top [1–10]"]


async def test_top_is_in_menu_and_help(telegram: BotHarness) -> None:
    assert "top" in [command.command for command in COMMANDS]
    [help_text] = await telegram.say("/help")
    assert "/top [N]" in help_text
```

The `telegram` and `aclient` fixtures come from `tests/integration/conftest.py` of step 9: the bot talks to the Telegram twin and
takes data from the same app through `httpx.ASGITransport`, on the same test database.

**Before the change.** The unit test cannot be collected (there is no `top_keywords`):

```text
E   ImportError: cannot import name 'top_keywords' from 'news_hub.analysis' (…/news_hub/analysis.py)
=========================== short test summary info ============================
ERROR tests/unit/test_top_keywords.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
2 deselected, 1 error in 2.54s
```

The integration test on its own (`pytest tests/integration/test_bot_top.py`) is collected, but all 12 checks fail.
The API answers `/api/news/keywords` with an error about `news_id`, and the bot answers `/top` with the "I did not understand" hint
(output shortened):

```text
E       AssertionError: assert [['path', 'news_id']] == [['query', 'limit']]
E         At index 0 diff: '🤔 Не зрозумів «/top».\nСкористайся кнопками внизу або напиши, наприклад: «новини 5», «пошук бюджет» чи питання зі знаком «?» — «Що з курсом гривні?»' != 'Ще немає проаналізованих новин — спершу /digest.'
E       AssertionError: assert 'top' in ['start', 'news', 'digest', 'search', 'ask', 'subscriptions', ...]
12 failed in 2.44s
```

**After the code, but before updating the guards** (requirement 7):

```text
E         Extra items in the left set:
E         ('GET', '/api/news/keywords')
E         Extra items in the left set:
E         '/api/news/keywords'
FAILED tests/integration/test_admin_api.py::test_every_other_endpoint_requires_admin
FAILED tests/integration/test_admin_api.py::test_anonymous_gets_401[GET-/api/news/keywords]
FAILED tests/integration/test_api.py::test_openapi_lists_endpoints - Assertio...
3 failed, 613 passed, 2 deselected
```

**After** the reference solution:

```text
$ pytest -q
615 passed, 2 deselected
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

**The lab is done when:**

- [ ] both test files are in the project unchanged and green together with all the tests of the step;
- [ ] in the existing tests only `PUBLIC` and the set of OpenAPI paths are changed, and you can explain why they **had to** fail;
- [ ] the bot has not a single SQL query for `/top`: everything goes through `UserApi`;
- [ ] `mypy --strict news_hub` is clean.

## Think before you write code { #think }

??? question "Think: why not count the topics right in a bot handler, through `NewsRepository`?"
    Technically you can: the bot process has access to the database. But then News Hub gets two copies of the "what is the topic
    of the day" logic: in the bot and (sooner or later) in the Mini App. They will drift apart, and the API's cache, limits and checks will not touch the bot.
    In step 9 the rule is different: the bot is a client of the HTTP API, like Swagger or Postman. The server counts, the bot only checks the argument
    and draws the screen. That is why the lab starts with an endpoint and not with a handler.

??? question "Think: why is the argument checked with `isdecimal()` and not `isdigit()`?"
    Because `isdigit()` lets through characters that `int()` cannot turn into a number. A run:

    ```python
    print("²".isdigit(), "²".isdecimal())
    int("²")
    ```

    ```text
    True False
    ValueError: invalid literal for int() with base 10: '²'
    ```

    With `isdigit()` the message `/top ²` would end with an exception in the handler and the reply «Щось пішло не так» ("Something went wrong"). That is why
    `test_top_bad_argument` includes `²` too. `news_count` in `parsing.py` checks its argument the same way.

??? question "Think: the words came from our own database. Why escape them?"
    The model wrote them into the database, and the model repeats what it read in a headline. If the word `<script>` gets into
    a reply as it is, Telegram will refuse to parse it. The Telegram twin in the tests behaves the same way. This is what the log
    shows if you remove `esc` from `top_view`:

    ```text
    aiogram.exceptions.TelegramBadRequest: Telegram server says - Bad Request: can't parse entities: unsupported start tag "script" at byte offset 52
    ```

    Instead of the topics the user would get «😕 Щось пішло не так» ("Something went wrong"). Hence the rule of step 9: everything external goes through `esc`.

??? question "Think: why do old tests have to change for a new endpoint?"
    `test_every_other_endpoint_requires_admin` lists **all** endpoints without a token, `test_openapi_lists_endpoints` lists
    all the API paths. A new endpoint breaks both, and that is good: a public endpoint appears only when somebody has
    deliberately added it to `PUBLIC` with a comment explaining why no token is needed. Without such tests an admin endpoint without
    `AdminDep` would also pass unnoticed.

## Hints { #hints }

??? tip "One vote per news item"

    A set inside the loop: `{k.strip().casefold() for k in keywords if k.strip()}`. Then `["нбу", "НБУ"]` in one
    news item gives one word.

??? tip "Sorting with ties"

    `sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))`: the minus before the count gives descending order, and the second field
    resolves a tie alphabetically. Without the second field the order of equal topics would depend on the order in which the news
    came from the database.

??? tip "Where to declare the endpoint"

    Next to `GET /api/news/stats`, that is, above `@app.get("/api/news/{news_id}")`. Otherwise `"keywords"` goes into
    `news_id: int`, and `test_api_bad_limit_is_422_about_limit` will see `['path', 'news_id']` instead of
    `['query', 'limit']`.

??? tip "The model in the client is not the same as in the API"

    `client.py` describes only the fields that the bot reads, and inherits `Model` with `extra="ignore"`. If the API one day adds a field,
    the bot will not break. So do not import the response model from `api.py`: the bot depends on the HTTP contract, not on the server's
    code.

??? tip "A command, a button or a word is one action"

    `Act("top")` fires both on `/top 3` and on «теми 3», if `ALIASES` has `"/top": ("top", True)` and
    `"теми": ("top", True)`. `True` means "an argument may follow the word". The handler receives the argument in the parameter
    `args`.

## Approach to the solution { #solution }

??? success "Approach to the solution"

    `news_hub/analysis.py`:

    ```python
    def top_keywords(keyword_lists: list[list[str]], limit: int) -> list[tuple[str, int]]:
        """How many news items mention each keyword: case-insensitive, one news item is one vote."""
        counts: dict[str, int] = {}
        for keywords in keyword_lists:
            for keyword in {k.strip().casefold() for k in keywords if k.strip()}:
                counts[keyword] = counts.get(keyword, 0) + 1
        return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:limit]
    ```

    `news_hub/api.py` (import `top_keywords` from `.analysis`; the block goes right after `news_stats`):

    ```python
    TOP_NEWS = 50                      # among how many of the latest news we count topics


    class KeywordCount(BaseModel):
        keyword: str = Field(description="ключове слово аналізу LLM, малими літерами", examples=["нбу"])
        count: int = Field(description="у скількох новинах воно є", examples=[3])


    class TopKeywords(BaseModel):
        analyzed: int = Field(description=f"скільки з {TOP_NEWS} останніх новин уже проаналізовано", examples=[12])
        keywords: list[KeywordCount]


    @app.get("/api/news/keywords", response_model=TopKeywords, tags=["news"], summary="Головні теми",
             description=TOP_KEYWORDS_DOC)
    async def news_keywords(
        repo: RepoDep,
        limit: Annotated[int, Query(ge=1, le=10, description="скільки тем віддати")] = 5,
    ) -> TopKeywords:
        """Declared BEFORE `/api/news/{news_id}`: otherwise "keywords" would go into news_id and get 422."""
        analyzed = [row for row in await repo.latest(TOP_NEWS) if row.analyzed_at is not None]
        top = top_keywords([row.keywords or [] for row in analyzed], limit)
        return TopKeywords(analyzed=len(analyzed),
                           keywords=[KeywordCount(keyword=word, count=count) for word, count in top])
    ```

    `TOP_KEYWORDS_DOC` is the description for `/docs`, as in the neighboring endpoints: what it counts, among how many news items, what it returns
    when there are no analyses yet.

    `news_hub/bot/client.py`:

    ```python
    class KeywordCount(Model):
        keyword: str
        count: int


    class TopKeywords(Model):
        analyzed: int
        keywords: list[KeywordCount]

    # inside the UserApi class, next to stats():
        async def top_keywords(self, limit: int) -> TopKeywords:
            return TopKeywords.model_validate(await self._call("GET", "/api/news/keywords", params={"limit": limit}))
    ```

    `news_hub/bot/views.py` (and `TopKeywords` in the import from `.client`):

    ```python
    NO_TOPICS = "Ще немає проаналізованих новин — спершу /digest."


    def top_view(data: TopKeywords) -> Screen:
        """«🔥 Теми» (topics): the model wrote the keywords — for the bot it is external text, hence esc."""
        if not data.keywords:
            return Screen(NO_TOPICS)
        lines = [f"🔥 <b>Теми</b> останніх новин (проаналізовано {data.analyzed})"]
        lines += [f"{place}. «{esc(item.keyword)}» — {item.count}" for place, item in enumerate(data.keywords, 1)]
        lines += ["", "Стежити за темою: /subscribe &lt;слово&gt;"]
        return Screen("\n".join(lines))
    ```

    In `HELP` the last line becomes:

    ```python
        "/unsubscribe &lt;слово&gt;, /top [N] — головні теми останніх новин (до 10), /cancel — скасувати введення."
    ```

    `news_hub/bot/handlers.py` (`top_view` in the import from `.views`):

    ```python
    TOP_DEFAULT, TOP_MAX = 5, 10           # how many topics /top shows


    async def cmd_top(message: Message, args: str, api: UserApi) -> None:
        """Topics of the latest news — GET /api/news/keywords. The bot only checks the argument and shows the answer."""
        count = TOP_DEFAULT
        if args:
            if not (args.isascii() and args.isdecimal()) or not 1 <= int(args) <= TOP_MAX:
                await message.answer(f"Використання: /top [1–{TOP_MAX}]")
                return
            count = int(args)
        await show(message, top_view(await api.top_keywords(count)))

    # build_router — among the actions, before F.text:
        router.message(Act("top"))(cmd_top)
    ```

    `news_hub/bot/parsing.py`, in `ALIASES`:

    ```python
        "/top": ("top", True), "теми": ("top", True),
    ```

    `news_hub/bot/factory.py`, in `COMMANDS`:

    ```python
        BotCommand(command="top", description="Головні теми останніх новин"),
    ```

    The guards: one line each:

    ```diff title="tests/integration/test_admin_api.py"
         ("GET", "/api/news/stats"), ("GET", "/api/news/{news_id}"),
    +    ("GET", "/api/news/keywords"),                  # lab 5: topics — only reads the database, like /api/news/stats
    ```

    ```diff title="tests/integration/test_api.py"
    -                          "/api/news/{news_id}", "/api/news/search", "/api/scrape/jobs", "/api/scrape/jobs/{job_id}",
    +                          "/api/news/{news_id}", "/api/news/search", "/api/news/keywords", "/api/scrape/jobs", "/api/scrape/jobs/{job_id}",
    ```

    API errors (`429`, `503`…) need no separate handling: `on_api_error` already catches them for all handlers.

## Check it yourself { #self-check }

- Remove `esc` in `top_view` and run `pytest tests/integration/test_bot_top.py -k escaped`. What did you see in the log, and
  what would the user have received at that moment?
- Register `Act("top")` **after** `router.message(F.text)(unknown)`. In the reference run 7 tests fail: all the
  bot scenarios except the menu and `/help`, while the four API checks stay green. Why, and why does `/help` still work?
- Move the endpoint **below** `/api/news/{news_id}`. In the reference run there are also 7 red ones, but different ones: four
  API checks and three bot scenarios that call the API. Why did `test_top_bad_argument` stay green?
- `/top` counts topics among the 50 **latest** news items, not for the last day. What has to change in `NewsRepository` to count
  "for 24 hours" (`scraped_at`), and why is that better for the user?
- `/api/news/stats` is cached in Redis, `/api/news/keywords` is not. Is it worth caching the topics? What should reset that cache then?
- The words «НБУ» and «Нацбанк» ("National Bank") are one topic, but `top_keywords` counts them separately. Where should such merging live: in the LLM prompt,
  in `top_keywords` or in a separate dictionary of synonyms? Which of these can be covered by a test without the network?

**Official documentation:** [aiogram](https://docs.aiogram.dev/en/latest/) — handlers and routers; [Telegram Bot API](https://core.telegram.org/bots/api) — all bot methods.

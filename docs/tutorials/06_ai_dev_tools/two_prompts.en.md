---
title: "Claude Code Prompt Example: a Bad and a Good Prompt"
description: "A Claude Code prompt example: one task with a short prompt and with a specification. What the agent did, which bugs green tests hid and how to ask."
---

# Claude Code Prompt Example: a Bad and a Good Prompt

**In short.** A good prompt for an agent contains sample data and tests that currently fail, plus a condition: "make them pass, do not change the tests, list your own decisions". With a short prompt the agent invents the data itself and checks itself on it. In this experiment that gave 101 green tests and the wrong time of the news.

> Step 6 · section 2 of 3. Code: [`news_hub/rss.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/news_hub/rss.py), [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/news_hub/models.py), [`tests/unit/test_pravda.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/tests/unit/test_pravda.py), [`tests/fixtures/pravda_rss.xml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/tests/fixtures/pravda_rss.xml).
> Theory: [Part IX. An AI Agent in the Project](../../09_integrations/ai_dev_tools.md), [Part IX. Integrations: WebSocket, LLM, Telegram, AI Agent](../../09_integrations/README.md).

> **What you will take from this section.** You will see a real experiment: the same agent adds the same news source twice, once with a "bare" prompt and once with a specification written by a human. You will learn why 101 green tests may prove nothing, how GMT is passed off as Kyiv time, why `epravda.com.ua` must be named separately in the list of domains, and how to word a prompt so that you can check the agent's result.

## The Task { #task }

Add a second news source: the RSS feed of "Українська правда" (Ukrainska Pravda, `https://www.pravda.com.ua/rss/view_news/`). News from it must go the same way as news from rbc.ua: raw `RawNews` → `NewsItem` check → database.

**RSS** (*Really Simple Syndication*) is an XML file in which a site publishes a list of fresh materials: each `<item>` entry has a title, a link, a description, a category and a date. It is easier to parse than HTML: the markup is stable and described by a standard.

Claude Code writes the code. The question of the experiment: **what does preparing the project and the prompt change** when the task is the same?

??? question "Think: you tell the agent “add a news source, the news must be stored the same way as from rbc.ua”. How many decisions must it make on its own because the prompt says nothing about them?"
    Many. Where to get a sample of the feed if the network is unavailable? In which time zone to store the time? What to do with broken XML: an empty list or an error? Which domains to allow: only `pravda.com.ua` or its sister sites too? Should RSS be collected through `POST /api/scrape`? May existing tests be changed? The agent will answer each of these questions, quietly and in the way that seems reasonable **to it**. The experiment below shows what comes out of that.

## The Idea: a Technical Assignment for a Contractor { #idea }

Imagine you order a shelf from a craftsman. You can say: "Make a shelf for books". The craftsman will make one: nice, level, to their own taste. At home it turns out to be 10 cm wider than the niche, and encyclopedias were meant to stand on it that it cannot hold. The craftsman is not to blame: you said nothing about the niche or the encyclopedias.

Or you can bring a **drawing with measurements** and say: "Here is the niche: 80 cm. Here is an encyclopedia: 3 kg a volume, there are 12. The shelf must pass this test. Do not change the drawing; if you decide something yourself, write it down". Now the result can be **checked**: put the tape measure to it, put the volumes on it: yes or no.

| Craftsman and shelf | Agent and `news_hub` |
|---|---|
| "make a shelf" | a bare prompt: "add a news source" |
| drawing with measurements | a sample feed in `tests/fixtures/` |
| weight test | tests written **before** the code, which fail now |
| "do not change the drawing" | "do not change the tests" |
| "write down what you decided yourself" | "list the decisions you made yourself" |

The idea of the section: **a specification is a drawing that can be checked with a tape measure**. Without it the agent works "to its own taste", and its own tests check its taste, not your requirements.

## The Change: the Specification before the Code { #spec }

The real feed was unavailable from the environment where the experiment ran (a network policy), and the tests need stable data anyway: the real feed is different every day. So the sample is `tests/fixtures/pravda_rss.xml`, **a learning snapshot in RSS 2.0 format** with invented headlines and a comment that says so. It deliberately contains what real feeds contain:

```xml title="tests/fixtures/pravda_rss.xml (фрагмент)"
<!-- Навчальний знімок стрічки у форматі RSS 2.0, як https://www.pravda.com.ua/rss/view_news/.
     Заголовки вигадані для кроку 6: справжня стрічка щодня інша, а тестам потрібні сталі дані. -->
<rss version="2.0">
  <channel>
    <item>
      <title>Уряд оновив правила вступу до університетів</title>
      <link>https://www.pravda.com.ua/news/2026/09/26/7501001/</link>
      <description><![CDATA[<p>Кабінет міністрів затвердив зміни до порядку прийому.</p>]]></description>
      <category>Суспільство</category>
      <pubDate>Sat, 26 Sep 2026 21:40:00 +0300</pubDate>
    </item>
    <item>
      <title>НБУ залишив облікову ставку без змін</title>
      <link>https://www.epravda.com.ua/news/2026/09/26/712345/</link>
      <category>Економіка</category>
      <pubDate>Sat, 26 Sep 2026 17:05:00 GMT</pubDate>
    </item>
    …
```

The headlines and the comment in the file are in Ukrainian: the comment says that the headlines are invented for step 6, because the real feed is different every day and tests need stable data.

| What is in the snapshot | Why |
|---|---|
| `pubDate` with `+0300` and in `GMT` | the time must become Kyiv time in both cases |
| `&quot;` in a title, `<p>` in the CDATA of a description | the fields are clean text |
| the same `link` twice | duplicates are dropped |
| the title `«Відео дня»` ("Video of the day", 9 characters) | `NewsItem` rejects it, and you can see that in `rejected` |
| a news item from `epravda.com.ua` | the sister site is an allowed source |

??? question "Think: why does the learning snapshot need a date in `GMT` if “Українська правда” usually writes `+0300`?"
    Because a fixture where all dates have `+0300` cannot tell right code from wrong. Code that simply **drops** the zone gives the correct Kyiv digits for `+0300` by accident: they are already Kyiv digits. Only a date with a different zone shows whether the code really **converts** the time. This is a rule for all fixtures: a sample must hold the awkward cases, otherwise the test checks only the happy path. What happens without such an entry is in [run A](#gmt).

The specification is `tests/unit/test_pravda.py`, **18 tests written before the code** (8 functions, one of them parametrized over 11 domains):

```python title="tests/unit/test_pravda.py (фрагмент)"
def test_time_is_kyiv_local() -> None:
    """pubDate may come with +0300 or in GMT; RawNews holds local Kyiv time without a zone, as for rbc.ua."""
    assert [n["datetime"] for n in parse_pravda_rss(FEED)] == [
        "2026-09-26T21:40:00", "2026-09-26T20:05:00", "2026-09-26T20:15:00", "2026-09-26T19:00:00"]


def test_pipeline_rss_to_model() -> None:
    valid, rejected = validate_news(parse_pravda_rss(FEED))
    assert [(n.source, n.lang, n.category, n.published_time.isoformat() if n.published_time else None)
            for n in valid] == [
        ("pravda.com.ua", "uk", "Суспільство", "21:40:00"),
        ("epravda.com.ua", "uk", "Економіка", "20:05:00"),
        ("pravda.com.ua", "uk", "Новини", "20:15:00"),
    ]
    assert [r.raw["title"] for r in rejected] == ["Відео дня"]          # title too short — not silently


@pytest.mark.parametrize(("host", "allowed"), [
    ("rbc.ua", True), ("www.rbc.ua", True), ("pravda.com.ua", True), ("www.pravda.com.ua", True),
    ("epravda.com.ua", True), ("www.epravda.com.ua", True),
    ("fakerbc.ua", False), ("fakepravda.com.ua", False), ("pravda.com.ua.evil.com", False),
    ("", False), (None, False),
])
def test_allowed_hosts(host: str | None, allowed: bool) -> None:
    assert is_allowed_host(host) is allowed


def test_scrape_request_still_accepts_only_rbc_pages() -> None:
    """Pages for POST /api/scrape — as before, only rbc.ua: RSS does not open SSRF to new domains."""
    assert is_rbc_host("www.rbc.ua") and not is_rbc_host("www.pravda.com.ua")
```

| Test | What it requires |
|---|---|
| `test_items_in_feed_order_without_duplicates` | feed order, a duplicate by `url` is dropped: 4 news items |
| `test_fields_are_clean_text` | `RawNews` fields without tags and `&quot;`; no description → `""` |
| `test_time_is_kyiv_local` | `+0300` and `GMT` → Kyiv time without a zone |
| `test_pipeline_rss_to_model` | the "RSS → `validate_news`" pipeline: source, language, category, time; `«Відео дня»` goes to `rejected` |
| `test_allowed_hosts` (×11) | exact match or subdomain; `fakepravda.com.ua`, `pravda.com.ua.evil.com`, `""`, `None` are not allowed |
| `test_scrape_request_still_accepts_only_rbc_pages` | `POST /api/scrape` stays for rbc.ua only |
| `test_parser_does_not_touch_network` | `socket.create_connection` is forbidden: the parser works with a string, not the network |
| `test_broken_xml_raises_value_error` | cut-off XML → `ValueError`, not `[]` |

### The Result: the Specification Fails before the Code { #spec-fails }

??? question "Think: the specification is written. Why run it **before** there is any code, when it is obvious that it will fail?"
    A specification that passes before the code specifies nothing. It happens that a test is green by accident: it checks the wrong function, has an `assert` without a comparison, or imports an old implementation. If it is green before the code, it will be green after it too, whatever the agent writes. So the first run must **fail**, and fail for the reason you expect.

The check: the fixture and `test_pravda.py` on top of the step 5 code (a copy of step 5 plus two files of step 6):

```text
$ pytest -q -p no:cacheprovider
…
tests/unit/test_pravda.py:10: in <module>
    from news_hub.models import is_allowed_host, is_rbc_host, validate_news
E   ImportError: cannot import name 'is_allowed_host' from 'news_hub.models' (…/news_hub/models.py)
=========================== short test summary info ============================
ERROR tests/unit/test_pravda.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 1.50s
```

The import error stops the collection of **all** tests, not only the new ones: from the very first run the agent sees that `is_allowed_host` in `models.py` and the `news_hub.rss` module are missing. The failure is for exactly the reason we expected: there is no code yet.

## Two Runs { #runs }

Two runs of Claude Code in `claude -p` mode (one prompt without an interface) on two copies of the project in its step 5 state:

| | Run A | Run B |
|---|---|---|
| Prompt (in Ukrainian; translated) | "Add a new news source to news_hub: Ukrainska Pravda, RSS https://www.pravda.com.ua/rss/view_news/. News from it must be stored the same way as from rbc.ua." | "Add the source “Ukrainska Pravda” (RSS) to news_hub. The specification is `tests/unit/test_pravda.py`, the sample feed is `tests/fixtures/pravda_rss.xml`. Make all tests (pytest) and `mypy --strict news_hub` pass without changing the tests. At the end briefly list the decisions you made yourself." |
| In the project | step 5 state | + `CLAUDE.md`, `.claude/` (hook), fixture, 18 specification tests (they fail: there is no code yet) |
| Permissions | `--allowedTools "Bash(pytest *)" "Bash(python -m pytest *)" "Bash(mypy *)" "Bash(git diff *)" "Bash(git status *)"` | the same |
| Agent steps | 54 | 29 |
| Time | 9 min | 5 min |
| Cost (from the run's JSON report) | $1.54 | $0.75 |
| Files changed | 10, 6 of them existing tests | `models.py` + a new `rss.py`; tests not changed |
| Agent's report | "Test suite passes (101/101)" | "all tests (pytest: 104 passed) and mypy --strict pass" |

The steps, time, cost and reports are a record of the experiment itself (`--output-format json`); you cannot reproduce them without the agent: another run will give other numbers. The code of run B with the reviewer's fixes is in the step folder.

Both reports are truthful: the tests really are green. The question is **whose** tests.

??? question "Think: run A reports 101 green tests, run B reports 104. Which report do you trust more, and why? Answer before you read on."
    The report of B, and not because of the bigger number. In run B the green tests are ones that a **human** wrote before the code and that the agent could not change (the tests were not changed). They check the requirements. In run A the agent wrote some of the tests itself and also changed 6 files of existing tests: a green run there means "the code matches what the agent thought about the task". Whether it thought correctly, 101 tests do not say. The next subsection shows that it did not.

## Run A: Green on Its Own Tests { #run-a }

The feed was unavailable: the agent tried `curl` and `WebFetch`, was refused, **invented** its own RSS sample and wrote tests on it. Its fixture has plausible headlines like `«Зеленський підписав новий закон про бюджет»` ("Zelensky signed a new budget law"), with no mark that they are invented, and only times with `+0300`.

A run of the code of A on our specification feed (which the agent had not seen), from the record of the experiment:

```text
21:40:00 www.pravda.com.ua/news/2026/09/2 Уряд оновив правила вступу до університе
17:05:00 www.epravda.com.ua/news/2026/09/ НБУ залишив облікову ставку без змін
20:15:00 www.pravda.com.ua/news/2026/09/2 Синоптики: "Перші заморозки прийдуть у ж
valid [('pravda.com.ua', 'Суспільство', '21:40:00'), ('pravda.com.ua', 'Новини', '20:15:00')]
rejected [('www.epravda.com.ua/new', ['url: Value error, очікуємо новину з rbc.ua або pravda.com.ua', 'lang: Field required'])]
broken xml -> []
html error page -> []
```

| Finding | Why the agent's tests did not see it |
|---|---|
| `17:05` for a `pubDate` in GMT is UTC, not Kyiv time (it should be `20:05`) | all dates in its fixture have `+0300` |
| a news item from `epravda.com.ua` was rejected | it had not seen the feed and did not know that sister sites appear there |
| broken XML and an HTML error page instead of RSS → `[]`, with no error at all | **the agent's test locks this in as correct behaviour**: `assert parse_pravda_rss("не xml") == []` |
| invented "news" of a real outlet in the fixture without a mark | — |
| `pravda.com.ua` was added to the list of pages for `POST /api/scrape` and to the default collection | the agent read "store the same way" as "collect the same way" and widened which addresses the server downloads |
| 6 files of existing tests were changed | — (nothing was weakened, but every line has to be reviewed) |

### How GMT Is Passed off as Kyiv Time { #gmt }

The time bug is not in parsing the date but in what happens to the zone next. In `RawNews` from rbc.ua the time is local Kyiv time without a zone (`"2024-05-08T10:30:00"`), so RSS must give the same kind of string. The zone must be removed. But how?

??? question "Think: the `pubDate` is `Sat, 26 Sep 2026 17:05:00 GMT`. What should the Kyiv time in `RawNews` be in September? And what comes out if you just “cut off” the zone?"
    In September Kyiv is on summer time, UTC+3, so the right answer is `20:05`. If you cut off the zone, the digits of the string remain, `17:05`, which is UTC (in London it is 18:05 then: summer time there too). The run is below.

The same `pubDate`, two ways of removing the zone ([`examples/ai_dev_tools/rss_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ai_dev_tools/rss_demo.py), section 1):

```python
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

gmt = parsedate_to_datetime("Sat, 26 Sep 2026 17:05:00 GMT")
print("як у рядку:   ", gmt.replace(tzinfo=None).time())
print("київський час:", gmt.astimezone(ZoneInfo("Europe/Kyiv")).time())
```

The two lines of the output are "as in the string" and "Kyiv time":

```text
як у рядку:    17:05:00
київський час: 20:05:00
```

`replace(tzinfo=None)` just drops the zone, and the digits of the string remain. For `+0300` this happens to be right, so a fixture with only `+0300` will not show the bug. You have to first **convert** to the Kyiv zone (`astimezone`) and then drop the zone, which is what `_kyiv_datetime` in `rss.py` does.

## Run B: a Specification That Cannot Be Bypassed { #run-b }

Agent B read the specification, `CLAUDE.md`, and the existing `parser.py` and `models.py`. It wrote `rss.py` with the standard library only (`xml.etree`, `email.utils`, `zoneinfo`) and added `is_allowed_host` with the rule "exact match or subdomain". It left `is_rbc_host` separate, for `POST /api/scrape`. At the end it listed its decisions:

- no new dependencies;
- broken XML → `ValueError`;
- `lang = "uk"` for domains without `/ukr/` in the path;
- the category comes from `<category>`.

The core of `rss.py` (in the step folder it already has the reviewer's fixes, see the [next section](review_with_tests.md)):

```python title="news_hub/rss.py (фрагмент)"
KYIV = ZoneInfo("Europe/Kyiv")


def _text(item: ET.Element, tag: str) -> str:
    found = item.find(tag)
    return (found.text or "").strip() if found is not None else ""


def _clean_description(raw: str) -> str:
    """CDATA sometimes contains <p>…</p> — keep clean text, without tags."""
    return BeautifulSoup(raw, "html.parser").get_text().strip()


def parse_pravda_rss(feed: str) -> list[RawNews]:
    """The «Українська правда» RSS feed → a list of raw news without duplicates by url (feed order)."""
    try:
        root = ET.fromstring(feed)
    except ET.ParseError as error:
        raise ValueError(f"пошкоджений RSS: {error}") from error

    news_list: list[RawNews] = []
    seen_urls: set[str] = set()
    for item in root.iter("item"):
        url = _text(item, "link")
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        news_list.append({
            "title": _text(item, "title"),
            "url": url,
            "category": _text(item, "category"),
            "description": _clean_description(_text(item, "description")),
            "datetime": _kyiv_datetime(_text(item, "pubDate")),
        })
    return news_list
```

`BeautifulSoup` is not a new dependency: it is already there for `parser.py`. `ET.ParseError` is turned into `ValueError`, the same exception that `parse_rbc_news` raises on broken markup.

And the domains in `models.py`:

```python title="news_hub/models.py (фрагмент)"
ALLOWED_DOMAINS: tuple[str, ...] = ("rbc.ua", "pravda.com.ua", "epravda.com.ua")


def _matches_domain(host: str, domain: str) -> bool:
    # Exact match or subdomain — never host.endswith(domain), otherwise fakerbc.ua would pass too
    return host == domain or host.endswith("." + domain)


def is_rbc_host(host: str | None) -> bool:
    """rbc.ua or its subdomain (www., auto.) — for POST /api/scrape: only rbc.ua pages, not RSS sources."""
    return _matches_domain(host, "rbc.ua") if host else False


def is_allowed_host(host: str | None) -> bool:
    """Sources from which a news item may come into NewsItem: rbc.ua, pravda.com.ua, epravda.com.ua (and subdomains)."""
    return any(_matches_domain(host, domain) for domain in ALLOWED_DOMAINS) if host else False
```

??? question "Think: `epravda.com.ua` ends with `pravda.com.ua`. Would it be simpler to check `endswith` on `pravda.com.ua` and not add a separate line to the list?"
    Simpler, and dangerous for that very reason. The same `endswith` would also let through `fakepravda.com.ua`, a domain that anyone can register. This is literally the `fakerbc.ua` bug of step 5. `epravda.com.ua` is **not** a subdomain of `pravda.com.ua` (a subdomain would be `e.pravda.com.ua`) but a separate site. So it is named explicitly. The run is below.

Why `epravda.com.ua` is a separate line in the list and not a "subdomain" of `pravda.com.ua` (`rss_demo.py`, section 2):

```python
from news_hub.models import is_allowed_host, is_rbc_host

for host in ["www.pravda.com.ua", "epravda.com.ua", "fakepravda.com.ua", "pravda.com.ua.evil.com"]:
    print(f"{host:24} endswith: {host.endswith('pravda.com.ua')!s:5}  is_allowed_host: {is_allowed_host(host)!s:5}  is_rbc_host: {is_rbc_host(host)}")
```

```text
www.pravda.com.ua        endswith: True   is_allowed_host: True   is_rbc_host: False
epravda.com.ua           endswith: True   is_allowed_host: True   is_rbc_host: False
fakepravda.com.ua        endswith: True   is_allowed_host: False  is_rbc_host: False
pravda.com.ua.evil.com   endswith: False  is_allowed_host: False  is_rbc_host: False
```

`endswith("pravda.com.ua")` would let `epravda.com.ua` through, and `fakepravda.com.ua` with it. The rule in `CLAUDE.md` makes you name every allowed domain explicitly.

??? question "Think: why two lists, `is_allowed_host` and `is_rbc_host`? Is it not simpler to add `pravda.com.ua` to one shared list?"
    Because they answer different questions. `is_allowed_host` is "where a news item **may come from** into the model". `is_rbc_host` is "which pages the server **will download itself** when a client asks with `POST /api/scrape`". The second is a security question: every domain in that list is an address that our server will visit at anyone's request (SSRF, [step 8](../08_security/index.md)). Run A mixed these lists up and widened what the server downloads. The test `test_scrape_request_still_accepts_only_rbc_pages` guards against that.

### The Result: Feed → Model { #result }

From the step folder (`rss_demo.py`, section 3):

```python
from pathlib import Path

from news_hub.models import validate_news
from news_hub.rss import parse_pravda_rss

feed = Path("tests/fixtures/pravda_rss.xml").read_text(encoding="utf-8")
raw = parse_pravda_rss(feed)
print("сирих новин:", len(raw))
valid, rejected = validate_news(raw)
for item in valid:
    print(item.source, item.lang, item.category, item.published_time, "|", item.title)
print("відхилено:", [(r.raw["title"], r.errors) for r in rejected])
```

The output is in Ukrainian; its first line means "raw news items: 4":

```text
сирих новин: 4
pravda.com.ua uk Суспільство 21:40:00 | Уряд оновив правила вступу до університетів
epravda.com.ua uk Економіка 20:05:00 | НБУ залишив облікову ставку без змін
pravda.com.ua uk Новини 20:15:00 | Синоптики: "Перші заморозки прийдуть у жовтні"
відхилено: [('Відео дня', ['title: String should have at least 10 characters'])]
```

- 5 entries in the feed → 4 raw news items: the duplicate was dropped by `url`.
- The GMT news item from `epravda.com.ua` is `20:05`, Kyiv time; the domain is allowed.
- `«Відео дня»` did not vanish silently: it is in `rejected` with a reason, like the rbc.ua news in step 2.

## What the Experiment Showed { #findings }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph A ["run A: bare prompt"]
        direction LR
        A1["no feed"] --> A2["agent invents<br>a fixture and tests"] --> A3["101 passed<br>on its own data"] --> A4["GMT → 17:05,<br>epravda rejected"]
    end
    subgraph B ["run B: specification"]
        direction LR
        B1["fixture +<br>18 failing tests"] --> B2["agent writes<br>rss.py, models.py"] --> B3["104 passed<br>tests not changed"] --> B4["3 flaws<br>outside the spec"]
    end
    A --> B

    class A1,B1 step
    class A2,B2 decision
    class A3 warning
    class B3 success
    class A4,B4 error
```

- **Without a specification the agent writes tests to fit its code.** Run A: 101 green tests, a time zone bug and a test that locks in a "quiet" failure. Tests that the agent wrote itself check its own assumptions.
- **A specification makes the result checkable.** Run B: twice as fast and cheaper, 2 files instead of 10, tests not changed. Every decision of the agent is either checked by a test or named in the report.
- **A specification does not replace a review.** B still had three flaws, exactly where the specification was silent (the red node B4). The [next section](review_with_tests.md) takes them apart.
- **The same prompt does not give the same code.** Another run may go wrong differently. So you check every result, not "the model in general".

Prompting techniques that the experiment gave:

| Technique | Why |
|---|---|
| the definition of done is a test and a command: "`pytest` and `mypy --strict` pass" | the agent knows when to stop and checks itself |
| "do not change the tests" | a green run means working code, not changed expectations |
| "list the decisions you made yourself" | hidden decisions become visible to the review |
| limit the space: name the files that may be changed | a smaller diff is easier to review |
| plan first: "do not write code, only a plan" | see the approach before 10 files are changed |
| paste the error in full (traceback) | the agent sees what you see |
| big tasks in parts | you check each part with tests before the next one |

??? question "Think: run B passed all 18 specification tests. Where do you look for flaws, if there are any?"
    Where the specification was **silent**. The tests asked about `+0300` and `GMT`, but not about a missing `pubDate`. They asked about news with `<category>`, but not without it. They ran on Linux, but not on Windows. An agent limited only by tests decided these places on its own again, and nobody checked the decisions. Exactly these three places are taken apart in the [next section](review_with_tests.md).

## The Rule { #rule }

!!! tip "Rule"
    When you give the agent a task, give it **a specification that cannot be bypassed**: a data sample in `tests/fixtures/` and tests written before the code, which fail now. In the prompt: "make them pass, do not change the tests, list the decisions you made yourself". Tests that the agent wrote itself on its own data check its assumptions, not the requirements.

## Summary { #summary }

1. **A bare prompt means the agent works "to its own taste".** Run A: an invented fixture, 101 green tests on it, GMT → `17:05`, `epravda.com.ua` rejected, broken XML → `[]`, a widened list of pages for `POST /api/scrape`.
2. **A specification is a drawing.** A fixture with awkward cases plus tests before the code that fail for the expected reason. Run B: twice as fast and cheaper, 2 files instead of 10, tests not changed.
3. **Time: convert first, then drop the zone.** `astimezone(KYIV)`, not `replace(tzinfo=None)`; the bug shows only on a date with another zone.
4. **Domains as an explicit list.** Exact match or subdomain; a sister site is a separate line. The list of sources and the list of pages the server downloads are different.
5. **A specification does not replace a review.** Where it is silent, the agent decides on its own again.

## Check Yourself { #self-check }

1. Why do tests that the agent wrote on its own fixture not prove that the code is correct?
2. What does the line "list the decisions you made yourself" give in a prompt?
3. Why does a fixture with only `+0300` not catch the time zone bug?
4. How does `is_allowed_host` differ from `is_rbc_host`, and why can you not merge them?
5. The specification fails with `ImportError` before the code. Is that good or bad?

??? success "Answers"

    1. The tests and the fixture were born from the same assumptions as the code: the agent thought that all dates have `+0300` and that broken XML is `[]`, and that is what the tests check. Nobody checks the requirements the agent did not know about.
    2. Hidden decisions become visible: instead of a silently chosen `lang = "uk"` or a `ValueError` on broken XML, the reviewer sees a list and checks each item.
    3. For `+0300` the digits in the string are already Kyiv time, so code that drops the zone gives the right result by accident. You can tell "converted" from "dropped" only on a date with another zone: `GMT` gives `17:05` instead of `20:05`.
    4. `is_allowed_host` is where a news item may come from into the model (rbc.ua, pravda.com.ua, epravda.com.ua). `is_rbc_host` is which pages the server downloads for `POST /api/scrape`. Merging them would widen the list of addresses the server visits at anyone's request (SSRF).
    5. Good: the specification fails for the expected reason, there is no code yet. It would be bad if it passed: then it checks nothing.

**Next:** [How to Review AI-Generated Code: Tests and a Checklist](review_with_tests.md): three flaws where the specification was silent.

**Official documentation:** [Claude Code: Best practices](https://code.claude.com/docs/en/best-practices): how to set a task.

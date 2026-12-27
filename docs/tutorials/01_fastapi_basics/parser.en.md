---
title: "Python News Scraper Example with BeautifulSoup"
description: "How to write a news scraper in Python: finding cards and links in HTML, a fallback strategy, dates and full URLs, removing duplicates and offline tests."
---

# Python News Scraper Example with BeautifulSoup

**In short.** A news scraper takes the HTML of a page, finds the news cards in it and extracts the title, address and time. The markup of someone else's site changes, so keep a list of selectors and a fallback: a search by links. The parser only extracts strings; a Pydantic model checks them later.

> Step 1 · section 3 of 7. Code: [`news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/parser.py), [`tests/test_parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/tests/test_parser.py).
> Theory: [Python BeautifulSoup Tutorial: find_all and CSS Selectors](../../01_http_and_rest/html_parsing.md), [Is Web Scraping Legal? robots.txt and Polite Scraping](../../01_http_and_rest/scraping_responsibly.md).

> **What you will take away from this section.** There is a storage, but where does the news in it come from? It is given by `parse_rbc_news`, the starter parser the project began with. You will go through it line by line on a real fragment of the rbc.ua feed, run it from Python and see how it chooses between two strategies, where it takes the headline, address and time from, and where it makes mistakes. After this, `POST /api/scrape` in the next section will stop being a black box.

## The task { #task }

In [section 2](depends_and_lifespan.md) the endpoints got a storage through `Depends`. It will be filled by `POST /api/scrape` ([section 4](scrape_endpoint.md)): the scraper downloads rbc.ua pages, and the news is taken out of the HTML by `parse_rbc_news(html) -> list[dict]`.

This parser was written before FastAPI, and it stays in the project until the end of the book. Before building an API over it, you need to understand what exactly it returns and when it may return the wrong thing. How to look at the feed in the browser before writing such a parser is shown in [Chrome DevTools Network Tab Explained for Web Scraping](../../01_http_and_rest/browser_devtools.md).

??? question "Think: the parser got an rbc.ua page. What must it find on it to make one news item? Where can this data lie in the HTML?"
    The headline (the text of a link or of an `h2`/`h3` heading), the address (the `href` attribute), the category (some `span` with a class like `category`), a short description (`p`) and the time (a `<time>` tag or the text "14:19"). All of this lies inside the block of one news item. The main question is how to find that block when you do not control its class.

## Idea: a mail sorter { #idea }

Imagine a sorter at the post office. Most letters come in standard envelopes with the fields "to", "address", "postcode": the sorter handles them by the fields. But sometimes a letter arrives in a homemade envelope with everything written in one line. The sorter does not throw it away, but reads it as it is and pulls out at least the address.

`parse_rbc_news` works the same way:

| Post office | Parser |
|---|---|
| standard envelopes with fields | **containers**: news blocks with known CSS classes (`ITEM_SELECTORS`), with category, description, time |
| a list of known envelope formats | `ITEM_SELECTORS`: several layout variants |
| a homemade envelope, one line | **links**: any `<a href="…/news/…">` with the text "21:24 Headline" |
| the same letter is not registered twice | `seen_urls`: the address of a news item already seen is skipped |

## The file and running it { #files }

The whole parser is one file, 130 lines: [`news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/parser.py). We will work with two saved pages on which the tests will run in [step 5](../05_api_testing/html_fixtures.md):

| File | What is there |
|---|---|
| [`steps/05_api_testing/tests/fixtures/rbc_newsline_item.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/rbc_newsline_item.html) | a real fragment of the rbc.ua feed from the browser inspector: `div.item > a > span.time` |
| [`steps/05_api_testing/tests/fixtures/demo_newsline.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/demo_newsline.html) | demo markup with containers `div.newsline__item` and a `<time datetime>` tag |

How the examples of this page were run: from the folder `steps/01_fastapi_basics`, Python 3.12 and a virtual environment from the step's `requirements.txt` (beautifulsoup4 4.15.0). Each fragment is a separate file run as `python - < file.py`, so that the `news_hub` package from the current folder is found without installing it.

The first run is the whole parser on the real fragment:

```python
from pathlib import Path

from news_hub.parser import parse_rbc_news

FIXTURES = Path("../05_api_testing/tests/fixtures")
html = (FIXTURES / "rbc_newsline_item.html").read_text(encoding="utf-8")
for news in parse_rbc_news(html):
    print(news)
```

```text
{'title': 'США хочуть підкупити кубинців безплатним інтернетом, - AP', 'url': 'https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html', 'category': '', 'description': '', 'datetime': '02:06'}
```

One news item, five string keys. There is no category or description, the time is "02:06". Where exactly this came from is shown next.

## Change 1: the tree and the choice of strategy { #strategy }

The function where everything starts is at the end of the file:

```python title="news_hub/parser.py (fragment)"
def parse_rbc_news(html: str) -> list[dict]:
    """HTML of an rbc.ua page → a list of raw news items."""
    soup = BeautifulSoup(html, "html.parser")
    seen_urls: set[str] = set()
    # Strategy 2: if there are no containers or they gave nothing
    return _parse_containers(soup, seen_urls) or _parse_links(soup, seen_urls)
```

Let us read it:

- `BeautifulSoup(html, "html.parser")` builds a **tree** of tags from the string. `"html.parser"` is the parser built into Python; why this one is explained in [Parsing HTML → which parser](../../01_http_and_rest/html_parsing.md#parsers).
- `seen_urls` is one set for both strategies: the addresses of news items that are already in the result.
- `A or B` returns `A` if it is "truthy", otherwise `B`. An empty list is falsy, so the fallback strategy is called only when the containers gave nothing.

The container strategy starts by looking for news blocks:

```python title="news_hub/parser.py (fragment)"
ITEM_SELECTORS: list[tuple[str, str]] = [
    ("div", "newsline__item"),
    ("li", "newsline__item"),
    ("div", "news-feed__item"),
    ("div", "news-item"),
    ("article", "news-item"),
    ("article", "article-item"),
]
...
def _parse_containers(soup: BeautifulSoup, seen_urls: set[str]) -> list[dict]:
    """Strategy 1: specific CSS classes of news containers."""
    items: list[Tag] = []
    for tag, cls in ITEM_SELECTORS:
        found = [t for t in soup.find_all(tag, class_=cls) if isinstance(t, Tag)]
        if found:
            items = found
            break
```

`soup.find_all("div", class_="newsline__item")` is all `div`s whose classes include `newsline__item`. The first pair that finds something wins. What does each pair find on the real fragment?

```python
from pathlib import Path

from bs4 import BeautifulSoup

from news_hub.parser import ITEM_SELECTORS

html = Path("../05_api_testing/tests/fixtures/rbc_newsline_item.html").read_text(encoding="utf-8")
soup = BeautifulSoup(html, "html.parser")
print(type(soup).__name__, "| перший тег:", soup.find(True).name)
for tag, cls in ITEM_SELECTORS:
    print(f"find_all({tag!r}, class_={cls!r}) →", len(soup.find_all(tag, class_=cls)))
```

??? question "Think: in the rbc.ua fragment a news block is `div.item`. How many containers will the list find?"
    ```text
    BeautifulSoup | перший тег: html
    find_all('div', class_='newsline__item') → 0
    find_all('li', class_='newsline__item') → 0
    find_all('div', class_='news-feed__item') → 0
    find_all('div', class_='news-item') → 0
    find_all('article', class_='news-item') → 0
    find_all('article', class_='article-item') → 0
    ```

    None. The class `item` is not in the list, so `_parse_containers` returns `[]`, and the real rbc.ua markup is parsed by the **fallback** strategy. The second word of the first output line means "first tag": `soup.find(True)` is the first **tag**, and the comment at the start of the file is not a tag.

## Change 2: the fallback strategy, links { #links }

```python title="news_hub/parser.py (fragment)"
def _parse_links(soup: BeautifulSoup, seen_urls: set[str]) -> list[dict]:
    """Strategy 2: a direct scan of /news/ links (the text "21:24 Headline")."""
    news_list: list[dict] = []
    for a in soup.find_all("a", href=True):
        if not isinstance(a, Tag):
            continue
        href = str(a.get("href") or "")
        if "/news/" not in href:
            continue

        raw_text = a.get_text(separator=" ", strip=True)
        title = re.sub(r"^\d{1,2}:\d{2}\s*", "", raw_text).strip()
        if len(title) < 10:
            continue

        full_url = _absolute(href)
        if full_url in seen_urls:
            continue
        seen_urls.add(full_url)

        time_match = re.match(r"^(\d{1,2}:\d{2})", raw_text)
        news_list.append({"title": title, "url": full_url, "category": "", "description": "",
                          "datetime": time_match.group(1) if time_match else ""})
    return news_list
```

Let us walk through it by hand on the same fragment:

```python
import re
from pathlib import Path

from bs4 import BeautifulSoup

from news_hub.parser import _absolute

html = Path("../05_api_testing/tests/fixtures/rbc_newsline_item.html").read_text(encoding="utf-8")
soup = BeautifulSoup(html, "html.parser")
links = soup.find_all("a", href=True)
print("посилань з href:", len(links))
a = links[0]
href = str(a.get("href") or "")
print("'/news/' in href:", "/news/" in href)
raw_text = a.get_text(separator=" ", strip=True)
print("raw_text:", repr(raw_text))
title = re.sub(r"^\d{1,2}:\d{2}\s*", "", raw_text).strip()
print("title:   ", repr(title), "| довжина:", len(title))
print("url:     ", _absolute(href))
print("час:     ", re.match(r"^(\d{1,2}:\d{2})", raw_text).group(1))
```

```text
посилань з href: 1
'/news/' in href: True
raw_text: '02:06 США хочуть підкупити кубинців безплатним інтернетом, - AP'
title:    'США хочуть підкупити кубинців безплатним інтернетом, - AP' | довжина: 57
url:      https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html
час:      02:06
```

The labels in the output mean: `посилань з href` is "links with href", `довжина` is "length", `час` is "time". Line by line:

- `find_all("a", href=True)`: only links that **have** an `href`. `<a name="top">` without an address does not get here.
- `"/news/" not in href`: filters out the menu, ads, links to sections. rbc.ua news items have `/news/` in the path.
- `get_text(separator=" ", strip=True)`: the text of the link and of all its descendants: the time in `<span class="time">` and the headline next to it. `strip=True` removes the indents of each piece, and `separator=" "` puts a space between them. Without it you would get `02:06США` ([`get_text` in detail](../../01_http_and_rest/html_parsing.md#get-text)).
- `re.sub(r"^\d{1,2}:\d{2}\s*", "", …)`: cuts off the time **at the start** of the string. The regular expression here works with ready text, not with HTML.
- `len(title) < 10`: a short link (`Ще` "More", `Усі новини` "All news") is not considered a news item.
- `_absolute(href)`: the full address; `seen_urls`: no duplicates.
- `datetime`: only "HH:MM" from the start of the text. There is no date in the link feed.

## Change 3: a container, field by field { #containers }

Now the demo markup, where there are containers:

```python
from pathlib import Path

from news_hub.parser import parse_rbc_news

html = Path("../05_api_testing/tests/fixtures/demo_newsline.html").read_text(encoding="utf-8")
for news in parse_rbc_news(html):
    print(news)
```

```text
{'title': 'Уряд затвердив новий бюджет на 2024 рік', 'url': 'https://www.rbc.ua/ukr/news/2024/1234/', 'category': 'Економіка', 'description': '', 'datetime': '2024-05-08T10:30:00'}
{'title': 'Збірна України перемогла у фіналі', 'url': 'https://www.rbc.ua/ukr/news/2024/5678/', 'category': 'Спорт', 'description': '', 'datetime': '2024-05-08T09:15:00'}
```

Here there is a category and a full date. Inside each container the parser looks for tags through two small functions:

```python title="news_hub/parser.py (fragment)"
def _classes(tag: Tag) -> str:
    return " ".join(tag.get_attribute_list("class"))


def _find_tag(item: Tag, match: Callable[[Tag], bool]) -> Tag | None:
    found = item.find(match)
    return found if isinstance(found, Tag) else None
```

- `_classes`: all the classes of a tag in one string. `class` in HTML is multi-valued (`class="title big"` is two classes), and BeautifulSoup gives it as a list.
- `_find_tag`: `item.find(function)`, the first descendant for which the function returned `True`, or `None`.

And here are the fields:

```python title="news_hub/parser.py (fragment)"
        title_tag = (
            _find_tag(item, lambda t: t.name == "a" and "title" in _classes(t))
            or _find_tag(item, lambda t: t.name in ("h2", "h3"))
            or _find_tag(item, lambda t: t.name == "a")
        )
        ...
        href = _item_href(title_tag, item)
        if not href:                          # a card without any link: there is nowhere to lead the news item
            continue
        ...
        cat_tag = _find_tag(item, lambda t: t.name in ("span", "div", "a") and any(
            key in _classes(t) for key in ("categor", "rubric", "section")))
        ...
        desc_tag = _find_tag(item, lambda t: t.name == "p") or _find_tag(
            item, lambda t: t.name == "div" and any(k in _classes(t) for k in ("desc", "lead", "anons", "text")))
        ...
        time_tag = _find_tag(item, lambda t: t.name == "time")
        if time_tag:
            dt = str(time_tag.get("datetime") or "") or time_tag.get_text(strip=True)
```

What each lambda finds in the first container of the demo markup:

```python
from pathlib import Path

from bs4 import BeautifulSoup

from news_hub.parser import _classes, _find_tag, _item_href

html = Path("../05_api_testing/tests/fixtures/demo_newsline.html").read_text(encoding="utf-8")
soup = BeautifulSoup(html, "html.parser")
item = soup.find_all("div", class_="newsline__item")[0]

title_tag = _find_tag(item, lambda t: t.name == "a" and "title" in _classes(t))
print("title_tag:", title_tag.name, title_tag.get_attribute_list("class"), "→", repr(title_tag.get_text(strip=True)))
print("href:     ", repr(_item_href(title_tag, item)))
cat_tag = _find_tag(item, lambda t: t.name in ("span", "div", "a") and any(
    key in _classes(t) for key in ("categor", "rubric", "section")))
print("cat_tag:  ", cat_tag.name, cat_tag.get_attribute_list("class"), "→", repr(cat_tag.get_text(strip=True)))
print("desc_tag: ", _find_tag(item, lambda t: t.name == "p"))
time_tag = _find_tag(item, lambda t: t.name == "time")
print("time_tag: ", repr(time_tag.get("datetime")), "| текст:", repr(time_tag.get_text(strip=True)))
```

```text
title_tag: a ['newsline__item-title'] → 'Уряд затвердив новий бюджет на 2024 рік'
href:      '/ukr/news/2024/1234/'
cat_tag:   span ['newsline__item-category'] → 'Економіка'
desc_tag:  None
time_tag:  '2024-05-08T10:30:00' | текст: '08 травня 2024, 10:30'
```

- **Headline**: three attempts in turn through `or`: a link with "title" in its class, then `h2`/`h3`, then any link. `"title" in _classes(t)` is a **substring** search: `newsline__item-title` fits, although there is no class `title` there.
- **Address**: `_item_href`: if the headline is a link itself, `href` is taken from it; if it is an `h2`/`h3`, from the `<a href>` inside the heading, and if there is none there either, from the first `<a href>` of the container. A container without any link is skipped. A walkthrough on three cards is in the theory: [the address of a news item](../../01_http_and_rest/html_parsing.md#item-href).
- **Category**: a tag whose classes contain `categor`, `rubric` or `section`. The substring `categor` catches both `category` and `categories`.
- **Description**: a `p`, or a `div` with `desc`/`lead`/`anons`/`text` in its class. The demo markup has none: `description` is `""`. If the description is word for word the same as the headline, the parser also puts `""`.
- **Time**: first the `datetime` attribute (a machine format), and only if it is missing, the text of the tag. `08 травня 2024, 10:30` ("08 May 2024, 10:30") would have to be parsed with a month name, while `2024-05-08T10:30:00` is ready. `dt[:19]` cuts off the time zone and fractions of a second when writing.

## Result: all the steps on one diagram { #trace }

Here is the path of the real fragment through `parse_rbc_news`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1. tree"]
        direction LR
        A1["rbc_newsline_item.html"] --> A2["BeautifulSoup<br>html.parser"]
    end
    subgraph S2["2. _parse_containers"]
        direction LR
        B1["6 ITEM_SELECTORS pairs"] --> B2["all → 0<br>returns []"]
    end
    subgraph S3["3. _parse_links"]
        direction LR
        C1["find_all('a', href=True)<br>1 link"] --> C2{"'/news/' in href?"}
        C2 -- yes --> C3["raw_text: '02:06 США…'"]
    end
    subgraph S4["4. fields"]
        direction LR
        D1["title: 'США хочуть…'<br>57 characters"] --> D2["datetime: '02:06'<br>url: full"]
    end
    S1 --> S2 --> S3 --> S4

    class A1,A2,B1,C1 step
    class B2 error
    class C2 decision
    class C3 warning
    class D1,D2 success
```

How these dictionaries then become checked `NewsItem`s or rejected ones is shown in an interactive diagram:

!!! tip "Interactive diagram"
    [From HTML to NewsItem: checked news and rejected](../../interactive/parser_validation_flow.html){ target=_blank }

### The snapshot: what the parser collected from the real site { #snapshot }

The file `data/rbc_news_snapshot.json` holds 168 news items that `parse_rbc_news` once collected from the live rbc.ua. Let us look at them more closely:

```python
import json
import re
from pathlib import Path

news = json.loads(Path("data/rbc_news_snapshot.json").read_text(encoding="utf-8"))
tail = [n for n in news if re.search(r"\d{2}\.\d{2}\.\d{4}, \d{2}:\d{2}$", n["title"])]
print(len(news), "новин, з датою в кінці заголовка:", len(tail))
print(tail[0]["title"], "| datetime:", repr(tail[0]["datetime"]))
```

??? question "Think: in all 168 news items `category` is an empty string. Which strategy collected them? And what happens to a headline where the date is not at the start but at the end?"
    Links: only that one always sets `category: ""`. The `ITEM_SELECTORS` list found no containers on rbc.ua pages.

    ```text
    168 новин, з датою в кінці заголовка: 11
    Під молоток. Чому Зеленський вимагає негайної приватизації "Сенс Банку" Сб 09.05.2026, 08:00 | datetime: ''
    ```

    The first line says "168 news items, with a date at the end of the headline: 11". The regular expression cuts off the time only **at the start** of the text. Here the date is at the end, so it stayed in the headline, and `datetime` is empty. 11 out of 168 is not a bug in the code but the limit of a simple rule. The parser will not say a word about it: for it this is an ordinary string longer than 10 characters.

This is the first hint of the pain that [step 2](../02_typing_pydantic/index.md) will start from: nobody checks what lies in a dictionary from the parser.

## Parser tests { #tests }

In step 1 the parser has two tests, one per strategy ([`tests/test_parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/tests/test_parser.py)): `test_containers_strategy` on demo markup in a string (and on two cards `div.news-feed__item > h3 > a`: each has its own address) and `test_links_strategy_splits_time` on one link `14:19 У Путіна заявили…` ("14:19 Putin's side said…").

```bash
pytest tests/test_parser.py -q
```

```text
2 passed in 0.06s
```

The HTML in these tests is strings that the test author wrote themselves. Why this is not enough and how the tests will move to saved pages is shown in [step 5: saved pages instead of strings](../05_api_testing/html_fixtures.md).

!!! note "The beautifulsoup4 version"
    `requirements.txt` allows `beautifulsoup4>=4.12`. On 4.12 `get_attribute_list("class")` for a tag without a class returns `[None]`, and `_classes` of this step crashes with `TypeError`. The examples of this page were run on 4.15.0, where `[]` is returned for such a tag. A test run on the minimum versions in [step 5](../05_api_testing/min_versions.md) will find and fix this.

## Where the parser is weak { #limits }

The parser does its job, but its limits are worth knowing in advance. Each of them is taken apart in the theory:

| Limit | What happens | Where it is discussed |
|---|---|---|
| the site renamed the container class | the news is there, but without category and time: the fallback strategy worked | [the fallback strategy](../../01_http_and_rest/html_parsing.md#fallback) |
| `"title" in _classes(t)` is a substring | it may grab `subtitle-link` | [a filter function](../../01_http_and_rest/html_parsing.md#function-filter) |
| `_absolute` knows only the root of the site | `//cdn…`, `../x.html`, `x.html` give a broken address | [relative addresses](../../01_http_and_rest/html_parsing.md#urls) |
| the date is not at the start of the text | the date is in the headline, `datetime` is empty | [time](../../01_http_and_rest/html_parsing.md#time) |
| parsing inside a coroutine | on heavy pages the event loop stands still | [parsing is processor work](../../01_http_and_rest/html_parsing.md#cpu) |
| a dictionary without checking | garbage from the site goes further | [the trust boundary](../../01_http_and_rest/html_parsing.md#trust-boundary), [step 2](../02_typing_pydantic/trust_boundary.md) |

## The rule { #rule }

!!! tip "Rule"
    A parser of someone else's site knows several markup variants (`ITEM_SELECTORS`) and has a fallback strategy, because nobody promised the layout. It only extracts strings: the address full and without duplicates, the time from the `datetime` attribute if there is one. Checking them is not its job.

## Summary { #summary }

1. **`parse_rbc_news` = a tree + two strategies.** First the containers from the `ITEM_SELECTORS` list, and if there are none, links with `/news/`.
2. **The real rbc.ua markup is parsed by the fallback strategy:** in the snapshot all 168 news items have no category.
3. **The fields in a container are searched by functions** (`_find_tag`) by substrings in classes: flexible, but imprecise.
4. **Time: first the `datetime` attribute, then the text;** in links only "HH:MM" from the start.
5. **The result is dictionaries with strings.** The parser does not know what in them is true.

## Check yourself { #self-check }

1. Why does `parse_rbc_news` write `_parse_containers(...) or _parse_links(...)` instead of calling both and gluing the results together?
2. Will the link `<a href="/ukr/news/1.html">Ще</a>` (the text means "More") get into the result? Why?
3. What will the `datetime` field be if a container has a `<time>` without a `datetime` attribute and with the text "10:30"?
4. The same news item is on the page twice: first without a time, then with a time. What will be in the result?
5. Why is `category` empty in all 168 news items of the snapshot?

??? success "Answers"

    1. Containers give fuller data (category, description, time), and links are only a fallback. If both worked, the link strategy would add to the result everything with `/news/` outside the containers: the "Top stories" block, the menu, recommendations. Links inside containers would be filtered out by the shared `seen_urls`, but that is extra work.
    2. No: the headline `Ще` is shorter than 10 characters.
    3. `"10:30"`: there is no attribute, so `get_text(strip=True)` is taken.
    4. Only the first one, without a time: the address is already in `seen_urls`, the second mention is skipped.
    5. They were collected by the link strategy, and it does not know categories: rbc.ua pages have no containers from the `ITEM_SELECTORS` list.

## Errors and problems { #pitfalls }

**The address from the heading tag.** It seems natural to take `href` from the same tag that gave the headline. But a headline may be an `<h3>` without `href`: then every card gets the address `https://www.rbc.ua`, and `seen_urls` keeps only the first news item, without any error. That is why the address is looked up by a separate function `_item_href` (see [Change 3](#containers)), and `test_containers_strategy` checks two `h3 > a` cards with different addresses. More [in the theory](../../01_http_and_rest/html_parsing.md#pitfalls).

**Next:** [Collecting through the API](scrape_endpoint.md): `POST /api/scrape`. Now you know what the parser does; it is time to give Taras a "refresh" button that runs the scraper and the parser on an HTTP request.

**Official documentation:** [Beautiful Soup](https://www.crummy.com/software/BeautifulSoup/bs4/doc/): searching HTML.

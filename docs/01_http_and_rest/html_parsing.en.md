---
title: "Python BeautifulSoup Tutorial: find_all and CSS Selectors"
description: "A Python BeautifulSoup tutorial: find, find_all and CSS selectors, text and attributes, relative links, and what to do when a site changes its markup."
---

# Python BeautifulSoup Tutorial: find_all and CSS Selectors

**In short.** BeautifulSoup turns HTML into a tree that is easy to search. Create `soup = BeautifulSoup(html, "html.parser")`, find elements with `soup.select("a.title")` or `find_all`, take the text with `get_text()` and links from the `href` attribute. What you found still has to be checked.

> **What you will take away from this chapter.** The HTTP client has brought a page. Now you need to get the news out of that string: title, address, category, time. You will see HTML the way a parser sees it, as a tree, and you will learn to walk that tree with BeautifulSoup: search with `find`/`find_all` and CSS selectors, read text and attributes, turn relative addresses into full ones. You will also understand why the News Hub parser has two ways of looking for news, why parsing is processor work that stops the event loop, and why everything the parser gives you still has to be checked.
>
> All examples run on the real News Hub parser ([`steps/01_fastapi_basics/news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/parser.py)) and on saved pages from [`steps/05_api_testing/tests/fixtures/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/05_api_testing/tests/fixtures). No network is needed. The output is real: Python 3.12, beautifulsoup4 4.15.0, lxml 6.2.1, html5lib 1.1, aiohttp 3.14.5; the examples were run from the repository root (those that import `news_hub`, from the step's folder).

## Story: the feed that got thinner overnight { #problem }

Dmytro maintains the News Hub collector. Yesterday it brought news from rbc.ua with a category and a publication time. This morning the news is there, but the categories are empty and the time is gone. There are no errors in the log, the tests are green.

One more oddity: the feed snapshot has the title «Під молоток. Чому Зеленський вимагає негайної приватизації "Сенс Банку" Сб 09.05.2026, 08:00» (roughly: "Under the hammer. Why Zelensky demands the immediate privatisation of Sense Bank, Sat 09.05.2026, 08:00"). The date has stuck to the title, and the `datetime` field is empty.

One programmer friend says: "The site changed its layout, rewrite the parser." Another: "Take a different parser, `lxml` is faster." A third: "Just run a regular expression over the HTML."

What actually happened, and what should be done about it? To answer, you first have to see the page through the parser's eyes. [At the end](#trace) you will follow `parse_rbc_news` step by step and understand both oddities.

## The high-level idea: HTML is a tree { #mental-model }

A browser does not read HTML as text from left to right. It builds a **tree** out of it: every tag is a node, nested tags are its children, text is in the leaves. This tree is called the DOM (Document Object Model). You see it in the browser inspector (F12 → Elements).

Here is a real fragment of the rbc.ua feed, copied from the inspector ([`rbc_newsline_item.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/rbc_newsline_item.html)):

```html title="tests/fixtures/rbc_newsline_item.html"
<!-- Фрагмент стрічки rbc.ua: розмітка скопійована з інспектора браузера.
     Шлях у DOM: #app > div > div.left-col > div.newsline > div > div.nano-content > div.item -->
<html><body><div id="app"><div class="left-col"><div class="newsline"><div><div class="nano-content">
<div class="item">
                        <a href="https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html">
                            <span class="time">02:06</span>
                            США хочуть підкупити кубинців безплатним інтернетом, - AP                                                  </a>
                    </div>
</div></div></div></div></div></body></html>
```

<!-- en-only -->
The comment in the file says: a fragment of the rbc.ua feed, the markup was copied from the browser inspector, followed by the path in the DOM. The headline means "The US wants to bribe Cubans with free internet, - AP".

<!-- /en-only -->
And this is how the parser sees it:

```mermaid
graph TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    D["[document]<br>BeautifulSoup"] --> H["html"] --> B["body"] --> APP["div#app"]
    APP --> LC["div.left-col"] --> NL["div.newsline"] --> DV["div"] --> NC["div.nano-content"]
    NC --> IT["div.item<br>one news item"]
    IT --> A["a href=…/rus/news/…html<br>link to the news item"]
    A --> W1["spaces and a line break<br>NavigableString"]
    A --> SP["span.time"]
    A --> T2["'США хочуть підкупити…'<br>title text"]
    SP --> T1["'02:06'"]

    class D,H,B,APP,LC,NL,DV,NC step
    class IT,A warning
    class W1 error
    class SP,T1,T2 success
```

Three things in this diagram will be useful later:

- **A news item is a subtree.** Everything that belongs to the item lies under `div.item`. Once you have found the node of a news item, you search inside it, not across the whole page.
- **Text consists of separate nodes.** `<a>` has three children: a string of spaces, the `span` tag and a string with the title. The time and the title are neighbours, not one whole.
- **Whitespace is nodes too.** Line breaks and indentation from the markup become strings in the tree. Because of them the "next sibling" often turns out to be emptiness ([below](#navigation)).

## First, plain Python { #plain-python }

The standard library has `html.parser.HTMLParser`. It does not build a tree: it reads the markup from left to right and calls your methods for every opening tag, piece of text and closing tag. Let's get the link and its text out of the fragment:

```python title="plain_links.py"
from html.parser import HTMLParser
from pathlib import Path

html = Path("steps/05_api_testing/tests/fixtures/rbc_newsline_item.html").read_text(encoding="utf-8")


class NewsLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_link = False
        self.href = ""
        self.parts: list[str] = []
        self.news: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.in_link, self.href, self.parts = True, dict(attrs).get("href", ""), []

    def handle_data(self, data):
        if self.in_link:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.in_link:
            self.in_link = False
            self.news.append((self.href, " ".join(p.strip() for p in self.parts if p.strip())))


parser = NewsLinks()
parser.feed(html)
for href, text in parser.news:
    print(repr(text))
    print(href)
```

```text
'02:06 США хочуть підкупити кубинців безплатним інтернетом, - AP'
https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html
```

The output line is the time followed by the headline (in Ukrainian), then the address.

It works. But that is three methods, three state variables and an `in_link` flag, only to take the text of one tag.

??? question "Think: now you need only the links inside `div.item`, and the time separately, from `span.time`. What will you have to add to this class?"
    A stack of open tags: push a tag on every `handle_starttag`, pop it on every `handle_endtag`, and check each time whether there is a `div` with the class `item` among the ancestors. One more flag for "we are now inside `span.time`". Separately, parsing of the `class` attribute, because `class="item active"` is two classes. And if someone forgot to close a tag in the markup, the stack drifts away from the real nesting, and everything falls apart.

    Every new field means more state and more checks. The code grows faster than the number of fields.

## The problem { #pain }

A streaming parser sees HTML as a **sequence of events**, but we need **relations**: "a link inside a news item", "the time next to the title", "the nearest container above". Building a tree by hand in every scraper is expensive and fragile. Regular expressions are even worse: they know nothing about nesting, quotes in attributes, comments and unclosed tags.

What is needed is a library that builds the tree once (even from broken markup) and gives convenient ways to walk it.

## How BeautifulSoup solves it { #bs4-solution }

BeautifulSoup (the `beautifulsoup4` package, imported as `bs4`) takes markup, hands it to a parser, builds a tree of Python objects from the result and gives you search methods. The same task:

```python
from pathlib import Path

from bs4 import BeautifulSoup

html = Path("steps/05_api_testing/tests/fixtures/rbc_newsline_item.html").read_text(encoding="utf-8")
soup = BeautifulSoup(html, "html.parser")
for link in soup.select("div.item > a[href]"):
    print(repr(link.get_text(" ", strip=True)))
    print(link["href"])
    print("час:", link.select_one("span.time").get_text())
```

```text
'02:06 США хочуть підкупити кубинців безплатним інтернетом, - AP'
https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html
час: 02:06
```

The word `час` in the output means "time": it is the label that our `print` adds.

One line of search instead of a class with state, and a new criterion ("only inside `div.item`", "the time separately") is a change of selector, not new logic.

The four types of objects you will work with:

| Object | What it is | Example from the fragment |
|---|---|---|
| `BeautifulSoup` | the whole document, the root of the tree | `soup` |
| `Tag` | a tag with a name, attributes and children | `<a href="…">`, `<span class="time">` |
| `NavigableString` | a text node | `'02:06'`, `'\n'` |
| `Comment` | an HTML comment (a subclass of `NavigableString`) | `<!-- Фрагмент стрічки … -->` |

Next, step by step, from the bytes off the network to a ready dictionary of a news item.

## Step 1. Bytes, text and encoding { #encoding }

What comes over the network is **bytes**. To get an HTML string you have to decode them, and for that you need the encoding. The server reports it in the `Content-Type: text/html; charset=…` header, or the page itself does in `<meta charset="…">`.

In News Hub this is done by `aiohttp`: `fetch_one` in [`scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/scraper.py) calls `await resp.text()` and passes a ready string to the parser. What happens if a site sends text in Windows-1251? A local server returns the same page twice: with `charset` in the header and without it.

??? question "Think: there is no `charset` in the header. What will `resp.text()` do? And the same call with `errors='replace'`?"
    ```text
    --- 1. aiohttp resp.text()
    with-charset | Content-Type: text/html; charset=windows-1251 | get_encoding(): cp1251
       text(): Уряд затвердив новий бюджет
       text(errors='replace'): Уряд затвердив новий бюджет
    no-charset | Content-Type: text/html | get_encoding(): utf-8
       text(): UnicodeDecodeError invalid continuation byte
       text(errors='replace'): ���� ��������� ����� ������
    ```

    With `charset` everything is right. Without it aiohttp 3.14 takes UTF-8, and on Windows-1251 bytes `text()` fails with `UnicodeDecodeError`. `errors="replace"` saves you from the exception, but not from garbled text: every Cyrillic character became "�". The parser will get a string without a single word. (The Ukrainian sentence in the output means "The government approved a new budget".)

BeautifulSoup can also accept **bytes**. Then it determines the encoding itself: it looks for `<meta charset>`, and if there is none, it guesses from the content (the `UnicodeDammit` module, with charset-normalizer installed, version 3.5.3 in this environment). The detected encoding is in `soup.original_encoding`:

```text
--- 2. BeautifulSoup з байтів
байти без meta           original_encoding=windows-1251   → Уряд затвердив новий бюджет
байти + from_encoding    original_encoding=windows-1251   → Уряд затвердив новий бюджет
байти з <meta charset>   original_encoding=windows-1251   → Уряд затвердив новий бюджет
рядок (str)              original_encoding=None           → Уряд затвердив новий бюджет
```

The labels on the left mean: bytes without meta, bytes plus `from_encoding`, bytes with `<meta charset>`, a string (`str`).

It guessed right. But guessing is statistics, and on short text it makes mistakes. The same with a single word:

```python
d = "<p>Ціни</p>".encode("cp1251")
print(BeautifulSoup(d, "html.parser").original_encoding, BeautifulSoup(d, "html.parser").p.get_text())
```

```text
big5 硈膻
```

A Chinese encoding instead of Cyrillic. So an encoding that you know is set explicitly:

- in aiohttp: `await resp.text(encoding="cp1251")`;
- in BeautifulSoup: `BeautifulSoup(raw_bytes, "html.parser", from_encoding="cp1251")`;
- if the string is already decoded, `from_encoding` is ignored: `original_encoding` for a `str` is `None`.

!!! note "What News Hub chose"
    rbc.ua sends `Content-Type: text/html; charset=utf-8`, so `resp.text()` decodes correctly. But one broken byte in UTF-8 crashed `text()` together with the whole collection run, so from step 5 on the scraper writes `resp.text(errors="replace")` ([step 5](../tutorials/05_api_testing/fake_server.md#finding), [HTTP clients → garbled text](http_clients.md#body)).

**Rule:** the parser gets either a correctly decoded string, or bytes with a known `from_encoding`. Do not rely on guessing for short pages.

## Step 2. Which parser: `html.parser`, `lxml`, `html5lib` { #parsers }

BeautifulSoup does not parse HTML itself. It takes a **parser** and builds a tree from its result. The second argument of the constructor is exactly the choice of parser:

| Parser | How to get it | Strengths | Weaknesses |
|---|---|---|---|
| `"html.parser"` | built into Python | nothing to install | slower than `lxml` |
| `"lxml"` | `pip install lxml` (a C library) | very fast | an external dependency with C code |
| `"html5lib"` | `pip install html5lib` | parses the way a browser does (the HTML5 algorithm) | very slow |

On correct HTML all three give the same tree. The difference shows on **broken** HTML. The BeautifulSoup documentation shows it on the smallest example, `<a></p>`:

```text
--- 1. <a></p>
html.parser  <a></a>
lxml         <html><body><a></a></body></html>
html5lib     <html><head></head><body><a><p></p></a></body></html>
```

`html.parser` simply threw away the extra `</p>`. `lxml` did too, but it also added `html` and `body`. `html5lib` did what a browser does: it saw a `</p>` without a pair and created an empty `<p>`.

Now closer to real life: a feed where someone forgot to close `<a>` and `<li>`:

```python
broken = ('<ul><li class="newsline__item"><a href="/ukr/news/1.html">Перша новина дня'
          '<li class="newsline__item"><a href="/ukr/news/2.html">Друга новина дня</ul>')
for name in ("html.parser", "lxml", "html5lib"):
    soup = BeautifulSoup(broken, name)
    items = soup.find_all("li", class_="newsline__item")
    print(f"{name:12} li: {len(items)} | перший li: {items[0].get_text(' | ', strip=True)!r}")
```

The titles mean "First news of the day" and "Second news of the day".

??? question "Think: how many `li` elements will each parser find? And what will be in the text of the first one?"
    ```text
    html.parser  li: 2 | перший li: 'Перша новина дня | Друга новина дня'
    lxml         li: 2 | перший li: 'Перша новина дня | Друга новина дня'
    html5lib     li: 2 | перший li: 'Перша новина дня'
    ```

    All of them found two `li`. But `html.parser` and `lxml` put the second `li` **inside** the first: the unclosed `<a>` "ate" everything up to the end of the list. `html5lib` closed the first `li` when it saw the second one, like a browser.

What does this turn into for News Hub? The real `parse_rbc_news` (it uses `html.parser`) on this markup:

```text
Перша новина дняДруга новина дня → https://www.rbc.ua/ukr/news/1.html
Друга новина дня → https://www.rbc.ua/ukr/news/2.html
```

And the container strategy of the same parser on a tree from `html5lib`:

```text
Перша новина дня → https://www.rbc.ua/ukr/news/1.html
Друга новина дня → https://www.rbc.ua/ukr/news/2.html
```

The first news item got the titles of two items glued together. No error at all: just a different tree.

So why does News Hub take `html.parser`? The rbc.ua markup is correct (the browser inspector shows the same tree), and `html.parser` needs no dependency with C code. Speed on a real feed page (https://www.rbc.ua/ukr/news, saved on 19.12.2026, 125 KB, the best of five runs) is not a problem either:

```text
html.parser      9 мс
lxml             6 мс
html5lib        21 мс
parse_rbc_news    10 мс, новин 32
```

In the last line `новин 32` means "32 news items", and `мс` is "ms".

**Rule:** choose the parser on purpose and **write it explicitly**: `BeautifulSoup(html, "html.parser")`. Without the second argument BeautifulSoup takes the best of those installed: in this environment `BeautifulSoup("<a></p>")` silently gave `<html><body><a></a></body></html>`, that is, it took `lxml`, and beautifulsoup4 4.15.0 did not warn with a single word. On a machine without `lxml` the same code will take `html.parser`, and the tree will come out different. If a site sends broken markup, take `html5lib` (like a browser) or `lxml` (fast) and check it with a test on a saved page.

## Step 3. Searching: `find`/`find_all` or `select` { #find-and-select }

BeautifulSoup has two search languages. The first is methods with arguments:

- `find(name, attrs, …)`: the first match or `None`;
- `find_all(name, attrs, …)`: a list of all matches (empty if there are none);
- `class_="…"`: search by class (with an underscore, because `class` is a reserved word in Python);
- `href=True`: "the attribute is present, with any value".

The second is **CSS selectors**, as in a stylesheet or `document.querySelector` in a browser:

- `select(css)`: a list of all matches;
- `select_one(css)`: the first match or `None`.

Selectors are parsed by the soupsieve package, which is installed together with beautifulsoup4.

Demo markup with containers, [`demo_newsline.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/demo_newsline.html):

```html title="tests/fixtures/demo_newsline.html"
<!-- Демо-розмітка стрічки: контейнери newsline__item -->
<html><body>
  <div class="newsline">
    <div class="newsline__item">
      <a class="newsline__item-title" href="/ukr/news/2024/1234/">
        Уряд затвердив новий бюджет на 2024 рік
      </a>
      <span class="newsline__item-category">Економіка</span>
      <time class="newsline__item-date" datetime="2024-05-08T10:30:00">
        08 травня 2024, 10:30
      </time>
    </div>
    <div class="newsline__item">
      <a class="newsline__item-title" href="/ukr/news/2024/5678/">
        Збірна України перемогла у фіналі
      </a>
      <span class="newsline__item-category">Спорт</span>
      <time class="newsline__item-date" datetime="2024-05-08T09:15:00">
        08 травня 2024, 09:15
      </time>
    </div>
  </div>
</body></html>
```

<!-- en-only -->
The comment says "demo feed markup: `newsline__item` containers". The two titles mean "The government approved a new budget for 2024" and "Ukraine's national team won the final"; the categories are "Economy" and "Sport".

<!-- /en-only -->
The same thing in both languages:

```python
print(len(soup.find_all("div", class_="newsline__item")), len(soup.select("div.newsline__item")))
print(soup.find("a", class_="newsline__item-title")["href"], "|", soup.select_one("a.newsline__item-title")["href"])
print([t["datetime"] for t in soup.select("div.newsline__item > time[datetime]")])
print(soup.select_one("div.newsline__item:nth-of-type(2) span").get_text(strip=True))
print(soup.find("article"), soup.select_one("article"), soup.find_all("article"), soup.select("article"))
```

```text
2 2
/ukr/news/2024/1234/ | /ukr/news/2024/1234/
['2024-05-08T10:30:00', '2024-05-08T09:15:00']
Спорт
None None [] []
```

The last line is the main trap: `find` and `select_one` return `None` if they found nothing. A following `.get_text()` on `None` gives an `AttributeError` somewhere in the middle of a loop. That is why the News Hub parser checks every result (`if title_tag is None: continue`).

The selectors you will meet most often:

| Selector | What it finds | The same with `find_all` |
|---|---|---|
| `a` | all `a` tags | `find_all("a")` |
| `.time` | tags with the class `time` | `find_all(class_="time")` |
| `div.item` | a `div` with the class `item` | `find_all("div", class_="item")` |
| `#app` | the tag with `id="app"` | `find_all(id="app")` |
| `a[href]` | `a` tags that have an `href` | `find_all("a", href=True)` |
| `time[datetime]` | `time` with a `datetime` attribute | `find_all("time", datetime=True)` |
| `a[href*="/news/"]` | `href` contains `/news/` | `find_all("a", href=re.compile("/news/"))` |
| `a[href^="https://"]` | `href` starts with `https://` | a filter function |
| `div.item a` | an `a` anywhere inside `div.item` | `div.find_all("a")` for every `div` |
| `div.item > a` | an `a` that is a direct child of `div.item` | `div.find_all("a", recursive=False)` |
| `span.time + a` | an `a` right after `span.time` | `find_next_sibling("a")` |
| `li:nth-of-type(2)` | the second `li` among siblings | `find_all("li")[1]` (if all siblings are `li`) |

### A filter function: how `_find_tag` searches { #function-filter }

The third way is to pass a **function** to `find`. BeautifulSoup calls it for every tag and returns the first one for which it gave `True`. This is how the News Hub parser searches:

```python title="news_hub/parser.py (fragment)"
def _classes(tag: Tag) -> str:
    return " ".join(tag.get_attribute_list("class"))


def _find_tag(item: Tag, match: Callable[[Tag], bool]) -> Tag | None:
    found = item.find(match)
    return found if isinstance(found, Tag) else None

...
        title_tag = (
            _find_tag(item, lambda t: t.name == "a" and "title" in _classes(t))
            or _find_tag(item, lambda t: t.name in ("h2", "h3"))
            or _find_tag(item, lambda t: t.name == "a")
        )
```

- `_classes` joins all the classes of a tag into a string: `"newsline__item-title"`.
- `"title" in _classes(t)` is a search for a **substring**, not for a class. That is why the parser finds both `newsline__item-title` and `card-title` without knowing the exact name.
- `isinstance(found, Tag)` is for mypy: `find` is declared so that it can return a text node too.

??? question "Think: the substring "title" is flexible. What will it find in a link with the class `subtitle-link`?"
    ```text
    <a class="newsline__item-title">x</a>      _classes='newsline__item-title'     'title' in: True  | клас 'title': False
    <a class="subtitle-link">x</a>             _classes='subtitle-link'            'title' in: True  | клас 'title': False
    <a class="title big">x</a>                 _classes='title big'                'title' in: True  | клас 'title': True
    ```

    In the output, `клас` means "class": the last column checks for the exact class `title`.

    `subtitle-link` also contains "title". A substring search is a compromise: it survives renaming `newsline__item-title` to `feed-title`, but it can grab the wrong tag. An exact class is checked like this: `"title" in tag.get_attribute_list("class")`, or `class_="title"`, or the selector `.title`.

**How to choose:** use `select` when the structure can be described with one selector (`div.item > a[href]`): it is short, and you can check the same selector in the browser console (`document.querySelectorAll("div.item > a[href]")`). Use `find`/`find_all` with a function when the condition does not fit into CSS: "a substring in the class", "text longer than 10 characters", "any of several tags".

### The address of a news item: `_item_href` { #item-href }

The title and the address are different tasks. The title may be found as `<h2>`/`<h3>`, while an `href` exists only on `<a>`. So the parser looks for the address separately, from the title to the whole card:

```python title="news_hub/parser.py (fragment)"
def _item_href(title_tag: Tag, item: Tag) -> str:
    """The news link: the title <a> itself, otherwise an <a href> inside the title, otherwise the first <a href> of the card.

    The title is often found as <h2>/<h3>: it has no href, the link sits inside it or next to it.
    """
    for link in (title_tag, title_tag.find("a", href=True), item.find("a", href=True)):
        if isinstance(link, Tag) and link.name == "a" and link.get("href"):
            return str(link.get("href"))
    return ""

...
        href = _item_href(title_tag, item)
        if not href:                          # a card without any link: the news item leads nowhere
            continue
        full_url = _absolute(href)
```

Let's check it on three `div.news-feed__item > h3` cards: two with a link in the title, one without a link:

```python
from bs4 import BeautifulSoup

from news_hub.parser import _item_href, parse_rbc_news

html = """
<div class="news-feed__item"><h3><a href="/ukr/news/budget-1.html">Уряд затвердив новий бюджет</a></h3></div>
<div class="news-feed__item"><h3><a href="/ukr/news/final-2.html">Збірна України перемогла у фіналі</a></h3></div>
<div class="news-feed__item"><h3>Заголовок картки без посилання</h3></div>"""
soup = BeautifulSoup(html, "html.parser")
for item in soup.find_all("div", class_="news-feed__item"):
    heading = item.find("h3")
    print("h3 href:", repr(heading.get("href")), "→ _item_href:", repr(_item_href(heading, item)))
for news in parse_rbc_news(html):
    print(news["title"], "|", news["url"])
```

```text
h3 href: None → _item_href: '/ukr/news/budget-1.html'
h3 href: None → _item_href: '/ukr/news/final-2.html'
h3 href: None → _item_href: ''
Уряд затвердив новий бюджет | https://www.rbc.ua/ukr/news/budget-1.html
Збірна України перемогла у фіналі | https://www.rbc.ua/ukr/news/final-2.html
```

The third card's title means "A card title without a link".

- `<h3>` has no `href` attribute: `get("href")` gives `None`. The address comes from the `<a>` inside the title.
- `link.name == "a"`: we take the address only from a link, even if some other tag has an `href` attribute.
- The parser skips a card without any `<a href>`: a news item without an address leads nowhere, and it cannot be told apart from others by `url`.

## Step 4. The site will change its markup: a list of selectors and a fallback strategy { #fallback }

Nobody promised you the markup of someone else's site. The editors rename a class, and the selector `div.newsline__item` stops finding anything. So the News Hub parser protects itself twice.

**The first protection is a list of known containers.** `ITEM_SELECTORS` holds (tag, class) pairs that appeared on the site in different versions of the layout. The first pair that found something is used:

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
    for tag, cls in ITEM_SELECTORS:
        found = [t for t in soup.find_all(tag, class_=cls) if isinstance(t, Tag)]
        if found:
            items = found
            break
```

Note that `class_="newsline__item"` compares **a whole single class**. It finds `<div class="newsline__item">` and `<div class="newsline__item active">`, but not `<span class="newsline__item-category">`. It is not a substring, as in `_classes`.

**The second protection is a fallback strategy.** If no container was found (or they gave zero news items), `parse_rbc_news` takes all links that have `/news/` in the address:

```python title="news_hub/parser.py (fragment)"
def parse_rbc_news(html: str) -> list[dict]:
    """HTML of an rbc.ua page → a list of raw news items."""
    soup = BeautifulSoup(html, "html.parser")
    seen_urls: set[str] = set()
    # Strategy 2: if there are no containers or they gave nothing
    return _parse_containers(soup, seen_urls) or _parse_links(soup, seen_urls)
```

`or` returns the first "truthy" operand: an empty list is falsy, so `_parse_links` is called only when the containers gave nothing.

Three pages: the real rbc.ua fragment, the demo markup with containers, and the same demo markup where the container class is renamed to `feed-item`:

??? question "Think: which strategy will work on each page? And what will the third one lose?"
    ```text
    --- rbc_newsline_item
      збіги ITEM_SELECTORS: немає
      _parse_containers: 0 | _parse_links: 1
       {'title': 'США хочуть підкупити кубинців безплатним інтернетом, - AP', 'url': 'https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html', 'category': '', 'description': '', 'datetime': '02:06'}
    --- demo_newsline
      збіги ITEM_SELECTORS: ['div.newsline__item']
      _parse_containers: 2 | _parse_links: 2
       {'title': 'Уряд затвердив новий бюджет на 2024 рік', 'url': 'https://www.rbc.ua/ukr/news/2024/1234/', 'category': 'Економіка', 'description': '', 'datetime': '2024-05-08T10:30:00'}
       {'title': 'Збірна України перемогла у фіналі', 'url': 'https://www.rbc.ua/ukr/news/2024/5678/', 'category': 'Спорт', 'description': '', 'datetime': '2024-05-08T09:15:00'}
    --- demo, клас перейменовано
      збіги ITEM_SELECTORS: немає
      _parse_containers: 0 | _parse_links: 2
       {'title': 'Уряд затвердив новий бюджет на 2024 рік', 'url': 'https://www.rbc.ua/ukr/news/2024/1234/', 'category': '', 'description': '', 'datetime': ''}
       {'title': 'Збірна України перемогла у фіналі', 'url': 'https://www.rbc.ua/ukr/news/2024/5678/', 'category': '', 'description': '', 'datetime': ''}
    ```

    In the output: `збіги ITEM_SELECTORS: немає` means "`ITEM_SELECTORS` matches: none", and `demo, клас перейменовано` means "demo, class renamed".

    The real rbc.ua markup has no container from the list: the fallback strategy parses it. After the class was renamed the news did not disappear, but **the category and time are gone**: a link knows only its address and text, while the category and `<time>` lie in the container next to it.

This is the first oddity from the [story](#problem): "the news is there, the categories are not" means that the containers are no longer found and the fallback strategy kicked in. The degradation is soft, but silent: there is no error. To notice it, the tests run on saved pages ([step 5](../tutorials/05_api_testing/html_fixtures.md)), and the collection report shows the number of rejected news items ([trust boundary](#trust-boundary)).

## Step 5. Walking the tree: parents, children, siblings { #navigation }

Sometimes finding a tag is only half the job: you need its container, its children or a neighbour. Here are all the directions on the real fragment:

```python
item = soup.find("div", class_="item")
link = item.find("a")
for child in link.contents:                      # children: a list
    print(type(child).__name__, repr(child)[:60])

time_tag = soup.find("span", class_="time")
print([p.name + ("." + ".".join(p.get("class")) if p.get("class") else "") for p in time_tag.parents])
print("next_sibling:        ", repr(time_tag.next_sibling)[:70])
print("next_element:        ", repr(time_tag.next_element))
print("find_next_sibling(): ", time_tag.find_next_sibling())
print("previous_sibling:    ", repr(time_tag.previous_sibling))
```

```text
NavigableString '\n'
Tag <span class="time">02:06</span>
NavigableString '\n                            США хочуть підкупити кубинців
['a', 'div.item', 'div.nano-content', 'div', 'div.newsline', 'div.left-col', 'div', 'body', 'html', '[document]']
next_sibling:         '\n                            США хочуть підкупити кубинців безплатни
next_element:         '02:06'
find_next_sibling():  None
previous_sibling:     '\n'
```

What you can see here:

- **`.contents`** is the direct children as a list, **`.children`** is the same as an iterator, **`.descendants`** is all descendants at any depth.
- **`.parent`** is one level up, **`.parents`** is the whole chain to the root. This is the very path written in the fixture's comment: `#app > div > div.left-col > …`.
- **`.next_sibling`** is the next node of the same parent, **any** node: here it is the text node with the title. There are no sibling tags after `span`, so `find_next_sibling()` gives `None`.
- **`.next_element`** is the next node **in the order the document was parsed**. For a tag it is its own first child (`'02:06'`), not a sibling.

### The whitespace trap { #whitespace }

In the demo markup `<a>` is followed by the `<span>` with the category. Is it the sibling?

```python
a = soup.select_one("a.newsline__item-title")
print("next_sibling:       ", repr(a.next_sibling))
print("find_next_sibling():", a.find_next_sibling())
print("find_next_sibling('time'):", a.find_next_sibling("time")["datetime"])
```

```text
next_sibling:        '\n'
find_next_sibling(): <span class="newsline__item-category">Економіка</span>
find_next_sibling('time'): 2024-05-08T10:30:00
```

`.next_sibling` is a string of whitespace between `</a>` and `<span>`. `.next_sibling` and `.next_element` **do not skip** text nodes that hold only whitespace; `find_next_sibling()`, `find_previous_sibling()` and the other `find_*` methods skip them, because they look for tags. So `a.next_sibling.get_text()` is a typical mistake: on a correct page it gives an empty string or an `AttributeError`.

!!! note "How much whitespace is in such a node"
    In this run `html.parser` and `lxml` returned the whitespace node as `'\n'`, while `html5lib` returned it as `'\n      '`, with all the indentation. Do not compare such nodes with a specific string: check `isinstance(node, Tag)` or use `find_next_sibling()`.

## Step 6. Text and attributes { #text-and-attrs }

### `get_text`: `separator` and `strip` { #get-text }

The text of a tag is the text of all its descendants together. Two arguments decide how exactly it is joined:

```python
print("get_text():          ", repr(a.get_text())[:60], "…")
print("strip=True:          ", repr(a.get_text(strip=True)))
print("separator=' ', strip:", repr(a.get_text(separator=" ", strip=True)))
```

??? question "Think: the rbc.ua link has two pieces of text, "02:06" in the `span` and the title. What will `get_text(strip=True)` without `separator` give?"
    ```text
    get_text():           '\n02:06\n                            США хочуть підкупити к …
    strip=True:           '02:06США хочуть підкупити кубинців безплатним інтернетом, - AP'
    separator=' ', strip: '02:06 США хочуть підкупити кубинців безплатним інтернетом, - AP'
    ```

    - `get_text()` gives everything as it is, with line breaks and indentation.
    - `strip=True` trims the whitespace of **each piece** and joins them without a separator: "02:06США".
    - `separator=" "` puts a space between the pieces.

    That is why `_parse_links` writes `a.get_text(separator=" ", strip=True)`: the time and the title are separated by a space, and the regular expression `^\d{1,2}:\d{2}\s*` cuts the time off neatly.

Next, `_parse_links` splits the string into the time and the title:

```python title="news_hub/parser.py (fragment)"
        raw_text = a.get_text(separator=" ", strip=True)
        title = re.sub(r"^\d{1,2}:\d{2}\s*", "", raw_text).strip()
        ...
        time_match = re.match(r"^(\d{1,2}:\d{2})", raw_text)
```

```text
без часу:             'США хочуть підкупити кубинців безплатним інтернетом, - AP'
час:                  02:06
```

The labels mean "without the time" and "time".

A regular expression fits here: it works not on HTML but on **text** that BeautifulSoup has already extracted.

### Attributes: `tag["x"]`, `.get()`, `get_attribute_list()` { #attributes }

```python
t = soup.find("time")
print(t.get("datetime"), t.get("data-id"), repr(t.get("data-id", "")))
print(t["class"], t.get_attribute_list("class"), t.get_attribute_list("data-id"))
t["data-id"]
```

```text
2024-05-08T10:30:00 None ''
['newsline__item-date'] ['newsline__item-date'] []
KeyError: 'data-id'
```

- `tag["x"]` works like a dictionary: no attribute means `KeyError`.
- `tag.get("x")` gives `None` or a default value. `_item_href` in the News Hub parser checks `link.get("href")`: both `None` and an empty `href` mean "there is no address here, keep looking" ([the address of a news item](#item-href)).
- **`class` is a multi-valued attribute.** `t["class"]` is a **list**, because `class="title big"` means two classes. The same goes for `rel`, `headers`, `accept-charset`. But `id` is always a string.
- `get_attribute_list("x")` is always a list, even for a single-valued attribute. For a missing attribute beautifulsoup4 4.15 gives `[]`, while 4.12 gave `[None]`, and `" ".join([None])` failed with `TypeError`. This difference between versions was found by running the tests on minimal dependencies ([step 5](../tutorials/05_api_testing/min_versions.md)); now `_classes` drops empty values.

!!! warning "`str(tag)` is the outer HTML"
    `str(tag)` returns the tag **together** with its own markup: `'<span class="time">02:06</span>'`. The inner markup without the tag itself is `tag.decode_contents()`, the text is `tag.get_text()`. Some references call `str(tag)` "inner HTML"; that is not true.

## Step 7. Relative addresses: `_absolute` and `urljoin` { #urls }

In the demo markup `href="/ukr/news/2024/1234/"` is a **relative** address: it is counted from the address of the page. The News Hub parser completes it like this:

```python title="news_hub/parser.py (fragment)"
BASE_URL = "https://www.rbc.ua"


def _absolute(href: str) -> str:
    return href if href.startswith("http") else BASE_URL + href
```

For an `href` that starts with `/`, this works. But the standard library has `urllib.parse.urljoin(page_address, href)` for this, which applies the rules of RFC 3986. Let's compare them on different forms of `href` from the page `https://www.rbc.ua/ukr/news/`:

??? question "Think: where will `_absolute` get it wrong? Look at `//static…`, `../`, `budget.html` and `http-guide.html`."
    ```text
    /ukr/news/2024/1234/                 _absolute: https://www.rbc.ua/ukr/news/2024/1234/       urljoin: https://www.rbc.ua/ukr/news/2024/1234/
    https://www.rbc.ua/rus/news/x.html   _absolute: https://www.rbc.ua/rus/news/x.html           urljoin: https://www.rbc.ua/rus/news/x.html
    //static.rbc.ua/img/1.jpg            _absolute: https://www.rbc.ua//static.rbc.ua/img/1.jpg  urljoin: https://static.rbc.ua/img/1.jpg
    ../economic/budget.html              _absolute: https://www.rbc.ua../economic/budget.html    urljoin: https://www.rbc.ua/ukr/economic/budget.html
    budget.html                          _absolute: https://www.rbc.uabudget.html                urljoin: https://www.rbc.ua/ukr/news/budget.html
    http-guide.html                      _absolute: http-guide.html                              urljoin: https://www.rbc.ua/ukr/news/http-guide.html
    ?page=2                              _absolute: https://www.rbc.ua?page=2                    urljoin: https://www.rbc.ua/ukr/news/?page=2
    ```

    - `//static.rbc.ua/…` is a "scheme-less" address: the scheme is taken from the page. `_absolute` glued it to the rbc.ua domain.
    - `../economic/…` and `budget.html` are relative to the **current folder** of the page. `_absolute` knows only the site root and glued `rbc.ua` and `budget.html` into one "domain".
    - `http-guide.html` starts with the letters `http`, so `_absolute` decided that the address was already full.

On rbc.ua all feed links are either full or start from the root (`/ukr/news/…`), so `_absolute` is not wrong so far. But this is knowledge about one site, not a rule. For any other source write `urljoin(str(resp.url), href)`: `resp.url` is the address after all redirects, and it is exactly the address the browser counts relative links from (if the page has no `<base href>`).

What happens to `https://www.rbc.uabudget.html` if such an address does appear? The `NewsItem` model will not let it through ([trust boundary](#trust-boundary)): the domain is not rbc.ua.

## Step 8. Duplicates and time { #dedupe-and-time }

### Duplicates by address { #dedupe }

The same news item can appear on a page twice: in the "Top stories" block and in the feed. The parser keeps a `seen_urls` set and skips an address it has already seen:

```python
html = """
<div class="top"><a href="/ukr/news/budget-1.html">Уряд затвердив новий бюджет</a></div>
<div class="feed">
  <a href="https://www.rbc.ua/ukr/news/budget-1.html">14:19 Уряд затвердив новий бюджет</a>
  <a href="/ukr/news/sport-2.html">14:05 Збірна України перемогла у фіналі</a>
</div>"""
for news in parse_rbc_news(html):
    print(news["datetime"] or "—", news["title"], news["url"])
```

```text
— Уряд затвердив новий бюджет https://www.rbc.ua/ukr/news/budget-1.html
14:05 Збірна України перемогла у фіналі https://www.rbc.ua/ukr/news/sport-2.html
```

Two things:

- **Full addresses are compared.** `/ukr/news/budget-1.html` and `https://www.rbc.ua/ukr/news/budget-1.html` are one news item, because the check comes **after** `_absolute`. Compare addresses only in one form.
- **The first one wins.** The first mention had no time, the second one did. The first one stayed, without the time. The order on the page affects the result.

Duplicates between **pages** (the same news item on `/ukr/news/` and on the home page) are removed by the scraper: `_outcome` in `scraper.py` does the same with `seen` by `url`.

### Time: attribute or text { #time }

The publication time comes in two forms:

| Where | Example | What it gives |
|---|---|---|
| the `<time datetime="…">` attribute | `datetime="2024-05-08T10:30:00"` | the machine format ISO 8601: date, time, sometimes a time zone |
| text | `«08 травня 2024, 10:30»` ("08 May 2024, 10:30"), `«02:06»` | for people: the format depends on the site and the language |

The parser takes the attribute if there is one, and only otherwise the text:

```python title="news_hub/parser.py (fragment)"
        time_tag = _find_tag(item, lambda t: t.name == "time")
        if time_tag:
            dt = str(time_tag.get("datetime") or "") or time_tag.get_text(strip=True)
```

The `datetime` attribute exists for exactly this: it is written for programs. The text «08 травня 2024, 10:30» would have to be parsed with the name of the month. The link strategy has no attribute: the time is only the "02:06" at the start of the text.

The second oddity from the [story](#problem) comes from here. The regular expression only knows a time **at the start** of the text. On some rbc.ua pages the date stands at the end: «… "Сенс Банку" Сб 09.05.2026, 08:00». Such a title passes through with the date inside, and `datetime` stays empty. In the snapshot `data/rbc_news_snapshot.json` there are 11 such items out of 168 ([analysis in the tutorial](../tutorials/01_fastapi_basics/parser.md#snapshot)).

Different forms of time are no longer a problem of the parser but of the model: how `NewsItem` turns `"2024-05-08T10:30:00"` and `"02:06"` into a `time` is explained in [step 5](../tutorials/05_api_testing/html_fixtures.md#finding).

## Step 9. Parsing is processor work: `SoupStrainer` and the event loop { #cpu }

Downloading a page is **waiting** for the network: `await` hands the event loop to other tasks. Parsing HTML is **computation**: BeautifulSoup in pure Python goes through every character and creates an object for every node. While it computes, the event loop stands still ([Why the Server Freezes](../04_async/blocking_code.md)).

How much does it cost? The real feed page (125 KB) was parsed in 10 ms: most of it is scripts, and there are not many tags. To see where the limit is, let's take a **synthetic** page: the real `div.item` fragment repeated 200 times (with different addresses) among 3000 ad blocks, 365 KB and 9602 tags.

```python
for label, fn in (
    ("html.parser", lambda: BeautifulSoup(page, "html.parser")),
    ("lxml", lambda: BeautifulSoup(page, "lxml")),
    ("html.parser + SoupStrainer('a')", lambda: BeautifulSoup(page, "html.parser", parse_only=SoupStrainer("a", href=True))),
    ("lxml + SoupStrainer('a')", lambda: BeautifulSoup(page, "lxml", parse_only=SoupStrainer("a", href=True))),
):
    seconds, soup = best(fn)                     # the best of 5 runs
    print(f"{label:34} {seconds * 1000:6.0f} мс | тегів у дереві: {len(soup.find_all(True))}")
```

```text
сторінка: 365 КБ
--- 1. розбір: парсер і SoupStrainer
html.parser                           149 мс | тегів у дереві: 9602
lxml                                   62 мс | тегів у дереві: 9602
html.parser + SoupStrainer('a')        48 мс | тегів у дереві: 400
lxml + SoupStrainer('a')               30 мс | тегів у дереві: 400
parse_rbc_news (html.parser)          177 мс | новин: 200
```

In the output, `сторінка: 365 КБ` means "page: 365 KB", `розбір: парсер і SoupStrainer` means "parsing: parser and SoupStrainer", and `тегів у дереві` means "tags in the tree".

**`SoupStrainer`** tells BeautifulSoup which tags to put into the tree at all. It takes the same arguments as `find_all` and is passed as `parse_only=`. Here only `a` tags with `href` and their children (`span.time`) stayed in the tree: 400 tags instead of 9602. Parsing is three times faster, less memory is used, and the search goes over a small tree.

Limitations of `SoupStrainer`:

- it does not work with `html5lib`: that one rebuilds the tree as it goes and parses the whole document;
- what was filtered out is lost for good. For `_parse_links` the strainer `SoupStrainer("a", href=True)` is enough, but `_parse_containers` looks for `div` and `article`: with such a tree it would find nothing.

Now, what does the rest of the server see? Next to the parsing runs a "heartbeat": a task that goes to sleep every 5 ms and records how much later it woke up.

```python
async def in_loop():
    return parse_rbc_news(page)                          # computation right in the coroutine


async def in_thread():
    return await asyncio.to_thread(parse_rbc_news, page)  # in a separate thread
```

??? question "Think: parsing takes 0.17 s. How long will the heartbeat be delayed in each variant?"
    ```text
    --- 2. цикл подій під час розбору
    parse_rbc_news у циклі               173 мс, новин 200 | найдовша затримка циклу:  173 мс
    asyncio.to_thread(parse_rbc_news)    201 мс, новин 200 | найдовша затримка циклу:   15 мс
    ```

    In the output, `у циклі` means "in the loop" and `найдовша затримка циклу` means "longest loop delay".

    In the loop the heartbeat stood still for the whole parsing time: 173 ms during which the server answered **nobody**. In a thread the loop stays alive: a delay of 15 ms. Not zero, because BeautifulSoup is pure Python and holds the GIL, and the event loop has to take it back ([GIL](../04_async/concurrency_basics.md#gil)). The parsing itself is even a bit longer in a thread.

In News Hub `fetch_one` calls `parse_rbc_news(html)` right in the coroutine. For seven real pages at about 10 ms each this is acceptable. If there are hundreds of pages or they are heavy, parsing is moved to `asyncio.to_thread` (FastAPI has `run_in_threadpool` for the same thing), and under a large load to a process pool ([Why the Server Freezes → processor](../04_async/blocking_code.md#cpu)). How to measure whether it is already needed: [loop lag](../04_async/blocking_code.md#lag).

## Step 10. Parsed is not yet checked: the trust boundary { #trust-boundary }

!!! tip "Interactive diagram"
    [From HTML to NewsItem: checked news and rejected](../interactive/parser_validation_flow.html){ target=_blank }

The parser extracts **strings** from the markup. It does not know whether `"99:99"` is a time, whether an address really leads to rbc.ua, whether a title is not rubbish. Everything it gave is data from someone else's site, and you cannot trust it more than the site itself.

That is why in News Hub the parser returns raw dictionaries (from step 2 on, the type `RawNews`), and the Pydantic model `NewsItem` checks them. `validate_news` splits the result into checked news items and rejected ones with reasons ([The trust boundary](../02_typing_and_pydantic/trust_boundary.md#html)):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    H["HTML<br>someone else's site"] --> P["parse_rbc_news<br>BeautifulSoup"] --> R["RawNews<br>only strings"]
    R --> V{"validate_news<br>NewsItem"}
    V -- yes --> N["NewsItem<br>HttpUrl, time, lang"]
    V -- no --> J["Rejected<br>row + reasons"]

    class H,P step
    class R warning
    class V decision
    class N success
    class J error
```

Two fixtures and the broken address from [step 7](#urls) through the parser and the model of step 2:

```text
02_typing_pydantic: сирих 4 → NewsItem 1, Rejected 3
  NewsItem: США хочуть підкупити кубинців  | ru Новини 02:06:00
  Rejected: https://www.rbc.ua/ukr/news/2024/1234/ ['published_time: Input should be in a valid time format, invalid time separator, expected `:`']
  Rejected: https://www.rbc.ua/ukr/news/2024/5678/ ['published_time: Input should be in a valid time format, invalid time separator, expected `:`']
  Rejected: https://www.rbc.uabudget.html ['url: Value error, очікуємо новину з rbc.ua', 'lang: Field required', 'category: Field required']
```

In this output `сирих 4` means "4 raw items", and `очікуємо новину з rbc.ua` means "we expect a news item from rbc.ua".

And the same with the model of step 5, which can already take the time from an ISO string:

```text
05_api_testing: сирих 4 → NewsItem 3, Rejected 1
  NewsItem: США хочуть підкупити кубинців  | ru Новини 02:06:00
  NewsItem: Уряд затвердив новий бюджет на | uk Економіка 10:30:00
  NewsItem: Збірна України перемогла у фін | uk Спорт 09:15:00
  Rejected: https://www.rbc.uabudget.html ['url: Value error, очікуємо новину з rbc.ua', 'lang: Field required', 'category: Field required']
```

The parser is the same in both cases. The only difference is what the model accepts. And the broken address did not reach the database in either: the trust boundary protects the parser from its own mistakes.

**Rule:** the parser extracts, the model checks. Do not add an "is this a correct time" check to the parser, and do not pass a dictionary from the parser further without a model.

## Step by step: `parse_rbc_news` on the real fragment { #trace }

Let's put it all together. This is what happens when `parse_rbc_news` receives the fragment `rbc_newsline_item.html`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1. BeautifulSoup(html, 'html.parser')"]
        direction LR
        A1["HTML string<br>with a comment"] --> A2["tree: div.item<br>> a > span.time"]
    end
    subgraph S2["2. _parse_containers: ITEM_SELECTORS"]
        direction LR
        B1["div.newsline__item … article.article-item<br>6 pairs"] --> B2{"anything<br>found?"}
        B2 -- no --> B3["items = []<br>returns []"]
    end
    subgraph S3["3. [] or _parse_links(...)"]
        direction LR
        C1["[] is falsy"] --> C2["fallback strategy<br>seen_urls = {}"]
    end
    subgraph S4["4. find_all('a', href=True)"]
        direction LR
        D1["1 link"] --> D2{"'/news/' in href?"}
        D2 -- yes --> D3["take it"]
    end
    subgraph S5["5. text → title and time"]
        direction LR
        E1["get_text(' ', strip=True)<br>'02:06 США хочуть…'"] --> E2["re.sub: 'США хочуть…'<br>57 characters ≥ 10"]
    end
    subgraph S6["6. address and duplicates"]
        direction LR
        F1["_absolute(href)<br>already https://…"] --> F2{"url in seen_urls?"}
        F2 -- no --> F3["add to seen_urls"]
    end
    subgraph S7["7. result"]
        direction LR
        G1["title: 'США хочуть…'<br>url: …1778194920.html"] --> G2["category: '', description: ''<br>datetime: '02:06'"]
    end
    S1 --> S2 --> S3 --> S4 --> S5 --> S6 --> S7

    class A1,A2,B1,C2,D1,E1,F1 step
    class B2,D2,F2 decision
    class B3,C1 error
    class D3,E2,F3 warning
    class G1,G2 success
```

Now both oddities from the [story](#problem) are explained:

- **"The categories and time disappeared"**: the containers from the `ITEM_SELECTORS` list are no longer found (step 2 of the diagram), and the fallback link strategy kicked in, which knows only the address and the text. The fix is to add a new pair to `ITEM_SELECTORS` (and a fixture with the new markup), not to rewrite the parser.
- **"The date in the title"**: the regular expression in step 5 of the diagram only knows a time at the start of the text.

The advice to take `lxml` would not have helped: the markup is correct, the tree is the same. A regular expression over the whole HTML even less.

## How to choose: `select` or `find`, and which parser { #choose }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"is the markup<br>broken?"} -- yes --> P1["html5lib<br>or lxml + a test"]
    Q1 -- no --> Q2{"can you install<br>C dependencies?"}
    Q2 -- yes --> P2["lxml<br>the fastest"]
    Q2 -- no --> P3["html.parser<br>built in"]
    P1 --> Q3
    P2 --> Q3
    P3 --> Q3
    Q3{"can the condition<br>be written in CSS?"} -- yes --> S1["select / select_one"]
    Q3 -- no --> S2["find / find_all<br>with a function"]
    S1 --> Q4{"does the site change<br>its markup?"}
    S2 --> Q4
    Q4 -- yes --> S3["a list of selectors<br>+ a fallback strategy"]
    Q4 -- no --> S4["one selector<br>+ a test on a fixture"]

    class Q1,Q2,Q3,Q4 decision
    class P1 warning
    class P2,P3,S1,S2,S4 step
    class S3 success
```

And whether you need BeautifulSoup at all, or whether the site has RSS or an API, is on the next page: [Responsible scraping → how to choose](scraping_responsibly.md#choose).

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `BeautifulSoup(html)` without a parser | on another machine you get another parser and another tree | always pass the second argument: `"html.parser"`, `"lxml"` |
| `soup.find(...).get_text()` without a check | `AttributeError: 'NoneType'` in the middle of a loop | `tag = soup.find(...)`; `if tag is None: continue` |
| `tag["href"]` | `KeyError` on a tag without the attribute | `tag.get("href")` or `find_all("a", href=True)` |
| `href` from the title tag | `<h3>` has no `href`: all cards get the same address, duplicates are dropped | the address comes from an `<a href>`: the title itself, an `<a>` inside it, the first `<a>` of the card ([`_item_href`](#item-href)) |
| `"title" in tag["class"]` as if it were a string | `tag["class"]` is a list; no substring is searched | `get_attribute_list("class")`; an exact class: `class_=`, `.title` |
| `get_text(strip=True)` on several pieces | "02:06США": the pieces stuck together | `get_text(separator=" ", strip=True)` |
| `tag.next_sibling` as the next tag | a string of whitespace | `find_next_sibling()` |
| `str(tag)` as "text" or "inner HTML" | text with the markup of the tag itself | `get_text()`; the inner HTML is `decode_contents()` |
| `BASE_URL + href` | `rbc.uabudget.html`, `rbc.ua//static…` | `urljoin(str(resp.url), href)` |
| duplicates compared before the address is normalised | a relative and a full address are two "different" news items | compare after `urljoin` |
| guessing the encoding of a short page | `big5` instead of `windows-1251` | `resp.text(encoding=…)`, `from_encoding=` |
| `SoupStrainer` together with `html5lib` | the strainer is ignored, everything is parsed | `html.parser` or `lxml` |
| a regular expression over HTML | breaks on nesting, quotes, comments | a regular expression only over the text the parser gave |
| parsing heavy pages in `async def` | the event loop stands still for the whole parsing time | `asyncio.to_thread` / `run_in_threadpool` |
| a dictionary from the parser straight into the database | rubbish from someone else's site in the API | `RawNews` → `NewsItem`, the rejected go to `Rejected` |

## Debugging { #debugging }

- **First look at the page in DevTools.** How to find a news item in Elements, compare `Ctrl+U` with the tree after JavaScript, check a selector in the console and save a fragment as a fixture: [Chrome DevTools Network Tab Explained for Web Scraping](browser_devtools.md).
- **Look at what the parser received, not at what the browser sees.** Save `html` to a file and open it. The browser inspector shows the tree **after** JavaScript, while the scraper sees what came over the network (`Ctrl+U` in the browser, "view page source").
- **Check the selector in the browser.** `document.querySelectorAll("div.item > a[href]").length` in the DevTools console is the same as `len(soup.select(...))`, if scripts do not change the page.
- **Look at the tree.** `print(tag.prettify())` prints a tag with indentation; `[p.name for p in tag.parents]` is the path to the root.
- **Zero news items without an error**: check in turn whether the page is the right one at all (status, `<title>`), whether at least one container from `ITEM_SELECTORS` was found, whether the links contain `/news/`.
- **News without a category and time** is a sign of the fallback strategy: the containers were not found.
- **Garbled text**: look at `resp.headers["Content-Type"]` and `soup.original_encoding`.

## Security { #security }

- **HTML from someone else's site is untrusted input.** The text the parser extracted can contain anything, even `<script>` inside an attribute. Before showing it in HTML (a site, Telegram) it is escaped ([step 9: escaping](../tutorials/09_telegram_bot/html_replies.md)); before saving, it is checked with a model.
- **A link from a page is not permission to go there.** If a scraper follows an `href` found on someone else's page, the address is checked the same way as an address from a user: scheme, domain, IP after DNS ([SSRF Attack Explained: How to Prevent It in Python](../08_security/ssrf_and_outbound.md)). Otherwise a page can "ask" the server to visit `http://localhost:6379`.
- **Size and time.** BeautifulSoup will put a 200 MB page into memory in full and will compute for minutes. Limit the size of the response before parsing ([HTTP clients → streaming with a ceiling](http_clients.md#streaming)).

## In News Hub { #news-hub }

| Where | What from this page | Step |
|---|---|---|
| `parser.py`: `parse_rbc_news` | `html.parser`; `ITEM_SELECTORS` + the fallback link strategy; `find` with a function (`_find_tag`); the address from `<a href>` (`_item_href`); `get_text(separator=" ", strip=True)`; `seen_urls`; `<time datetime>` before text | [1](../tutorials/01_fastapi_basics/parser.md) |
| `parser.py`: `RawNews` | the raw result of the parser has a type, but it is not checked | [2](../tutorials/02_typing_pydantic/type_hints_typeddict.md) |
| `models.py`: `NewsItem`, `validate_news` | the trust boundary: checked news and `Rejected` | [2](../tutorials/02_typing_pydantic/trust_boundary.md) |
| `tests/fixtures/*.html` | saved pages instead of strings in tests | [5](../tutorials/05_api_testing/html_fixtures.md) |
| `parser.py`: `_classes` | `get_attribute_list` differs between bs4 versions | [5](../tutorials/05_api_testing/min_versions.md) |
| `scraper.py`: `resp.text(errors="replace")` | one broken byte does not crash the collection run | [5](../tutorials/05_api_testing/fake_server.md#finding) |
| `rss.py`: `_clean_description` | `BeautifulSoup(raw, "html.parser").get_text()`: HTML from an RSS description to plain text | [6](../tutorials/06_ai_dev_tools/index.md) |

## Summary { #summary }

1. **HTML is a tree.** Tags are nodes, text and whitespace are nodes too. A news item is a subtree: find the container and search inside it.
2. **The parser is chosen explicitly.** On correct markup they are all the same; on broken markup `html.parser` and `lxml` build a different tree from `html5lib` and the browser.
3. **`select` for structure, `find` with a function for conditions.** `find` and `select_one` return `None`: check for it.
4. **The site will change its markup.** A list of selectors and a fallback strategy give soft degradation; tests on saved pages make it visible.
5. **Text: `get_text(separator, strip)`, attribute: `.get()`, address: `urljoin`.**
6. **Parsing is computation.** It stops the event loop; move heavy work to `asyncio.to_thread`. `SoupStrainer` makes the tree smaller.
7. **The parser extracts, the model checks.**

## Check yourself { #questions }

1. Why is a regular expression a bad replacement for an HTML parser, and yet fits in `_parse_links`?
2. What do `find`, `find_all`, `select_one` and `select` return when nothing is found?
3. How does `class_="newsline__item"` differ from `"newsline__item" in _classes(tag)`?
4. Why did `get_text(strip=True)` glue "02:06США" together? How do you fix it?
5. `tag.next_sibling` returned `'\n'`. Why? What should you write instead?
6. The page `https://example.com/news/today/` contains `href="../archive/1.html"`. What address will `urljoin` give? And `_absolute` with `BASE_URL = "https://example.com"`?
7. Why does News Hub take `html.parser` and not `lxml`? When is it worth taking `html5lib`?
8. Parsing a page takes 0.2 s in `async def`. What will the other clients of the server feel? How do you fix it?
9. The news items no longer have a category, but their number is the same. What happened and where do you look?
10. Why does the parser not check that a time is a real time?

??? success "Answers"

    1. A regular expression does not see nesting and does not understand quotes in attributes, comments or unclosed tags. In `_parse_links` it works with **text** that BeautifulSoup has already extracted: "02:06 Title" is a string, not markup.
    2. `find` and `select_one`: `None`; `find_all` and `select`: an empty list.
    3. `class_=` compares a whole single class: `newsline__item` yes, `newsline__item-category` no. `in _classes(tag)` looks for a substring in the joined classes and finds both.
    4. `strip=True` trims each piece of text and joins them without a separator. Use `get_text(separator=" ", strip=True)`.
    5. The next node is a string of whitespace between the tags; `.next_sibling` does not skip text nodes. Use `find_next_sibling()` or `find_next_sibling("span")`.
    6. `urljoin` gives `https://example.com/news/archive/1.html`. `_absolute` gives `https://example.com../archive/1.html`.
    7. The rbc.ua markup is correct, `html.parser` is built in (no C dependency), and on a real page the difference is 9 ms versus 6 ms. Take `html5lib` when the markup is broken and you need the same tree as in a browser.
    8. The server will answer **nobody** for those 0.2 s: the event loop is busy. Use `await asyncio.to_thread(parse, html)` or `run_in_threadpool`; for a large load, a process pool.
    9. The containers from `ITEM_SELECTORS` are not found, so the fallback link strategy kicked in. Save a fresh page, find the new container class in the inspector, add a pair to `ITEM_SELECTORS` and a fixture to the tests.
    10. Because that is the model's job: the parser extracts strings, `NewsItem` checks them and explains why it rejected one. This way there is one check for all sources (HTML, RSS), and the rejected items are visible in the report.

### Try it yourself: new feed markup { #practice-feed-card }

Imagine that rbc.ua has moved to cards. Save the markup into a fixture `tests/fixtures/feed_card.html` in a copy of step 5:

```html title="tests/fixtures/feed_card.html"
<!-- Вправа: вигадана нова розмітка стрічки — картки article.feed-card, заголовок у h3 > a -->
<html><body>
  <section class="feed">
    <article class="feed-card">
      <h3 class="feed-card__heading"><a href="/ukr/news/2024/4321/">Кабмін ухвалив нову програму житла</a></h3>
      <span class="feed-card__rubric">Суспільство</span>
      <time datetime="2024-05-09T08:05:00">09 травня, 08:05</time>
    </article>
    <article class="feed-card">
      <h3 class="feed-card__heading"><a href="/ukr/news/2024/8765/">Нацбанк залишив облікову ставку без змін</a></h3>
      <span class="feed-card__rubric">Економіка</span>
      <time datetime="2024-05-09T07:40:00">09 травня, 07:40</time>
    </article>
  </section>
</body></html>
```

<!-- en-only -->
The comment says: "Exercise: an invented new feed markup, cards `article.feed-card`, the title in `h3 > a`". The titles mean "The Cabinet approved a new housing programme" and "The National Bank kept the key rate unchanged".

<!-- /en-only -->
Right now `parse_rbc_news` sees only links here:

```text
{'title': 'Кабмін ухвалив нову програму житла', 'url': 'https://www.rbc.ua/ukr/news/2024/4321/', 'category': '', 'description': '', 'datetime': ''}
{'title': 'Нацбанк залишив облікову ставку без змін', 'url': 'https://www.rbc.ua/ukr/news/2024/8765/', 'category': '', 'description': '', 'datetime': ''}
```

There is no category and no time: the familiar sign of the fallback strategy ([step 4](#fallback)): none of the containers from `ITEM_SELECTORS` was found.

**Acceptance criteria:**

- the first news item is `{'title': 'Кабмін ухвалив нову програму житла', 'url': 'https://www.rbc.ua/ukr/news/2024/4321/', 'category': 'Суспільство', 'description': '', 'datetime': '2024-05-09T08:05:00'}` (the category means "Society");
- both cards give two news items with different addresses;
- a new test in `tests/unit/test_parser.py` on the `feed_card` fixture;
- all tests of the step are green (`pytest -q`), `mypy --strict news_hub` reports no errors.

??? tip "Hint"
    One change is enough: a new pair `("article", "feed-card")` in `ITEM_SELECTORS`. The parser can already do the rest: the second lambda (`h2`/`h3`) finds the title, `_item_href` takes the address from the `<a>` inside `h3`, the substring `rubric` in the class `feed-card__rubric` gives the category, the `datetime` attribute gives the time. In a copy of step 5 with this change and one new test: `93 passed`, `mypy --strict`: `Success: no issues found in 12 source files`.

**A harder version: the link wraps the title.** The second version of the cards (`tests/fixtures/feed_card_wrapped.html`): the category is now also a link and comes first, and the news link wraps the `h3`:

```html title="tests/fixtures/feed_card_wrapped.html"
<!-- Вправа: картка, де рубрика — посилання перед заголовком, а посилання новини обгортає h3 -->
<html><body>
  <section class="feed">
    <article class="feed-card">
      <a class="feed-card__rubric" href="/ukr/rubric/society/">Суспільство</a>
      <a class="feed-card__link" href="/ukr/news/2024/4321/"><h3>Кабмін ухвалив нову програму житла</h3></a>
      <time datetime="2024-05-09T08:05:00">09 травня, 08:05</time>
    </article>
    <article class="feed-card">
      <a class="feed-card__rubric" href="/ukr/rubric/society/">Суспільство</a>
      <a class="feed-card__link" href="/ukr/news/2024/8765/"><h3>Уряд продовжив програму «єОселя»</h3></a>
      <time datetime="2024-05-09T07:40:00">09 травня, 07:40</time>
    </article>
  </section>
</body></html>
```

<!-- en-only -->
The comment says: "Exercise: a card where the category is a link before the title, and the news link wraps `h3`". The second title means "The government extended the єОселя programme" (a state mortgage programme).

<!-- /en-only -->
With the pair `("article", "feed-card")` from the first part the parser gives one news item instead of two:

```text
{'title': 'Кабмін ухвалив нову програму житла', 'url': 'https://www.rbc.ua/ukr/rubric/society/', 'category': 'Суспільство', 'description': '', 'datetime': '2024-05-09T08:05:00'}
```

**Acceptance criteria:**

- two news items with the addresses `https://www.rbc.ua/ukr/news/2024/4321/` and `https://www.rbc.ua/ukr/news/2024/8765/`;
- a test on the `feed_card_wrapped` fixture; the test from the first part and the other tests of the step are green, `mypy --strict news_hub` reports no errors.

??? tip "Hint"
    Why is the address the category page? `h3` has no `href`, and there is no link inside it either, so `_item_href` took the first `<a href>` of the card, the category link. The second card got the same address, and `seen_urls` dropped it. The news link here is an **ancestor** of the title: add `title_tag.find_parent("a", href=True)` to the tuple in `_item_href` before `item.find("a", href=True)` ([walking the tree](#navigation)). In a copy of step 5 with both parts: `94 passed`, `mypy --strict`: `Success: no issues found in 12 source files`.

## Reference { #reference }

Copies for quick lookup. The explanations are in the main text. The table of selectors is in [step 3](#find-and-select), the mistakes are in the [table](#mistakes).

### BeautifulSoup methods { #reference-methods }

| What you need | Method | If there is nothing |
|---|---|---|
| the first match | `find(name, attrs, **kw)`, `select_one(css)` | `None` |
| all matches | `find_all(...)`, `select(css)` | `[]` |
| only direct children | `find_all(..., recursive=False)`, `select("x > y")` | `[]` |
| the next / previous sibling **tag** | `find_next_sibling(...)`, `find_previous_sibling(...)` | `None` |
| the nearest ancestor | `find_parent(...)` | `None` |
| any next node | `.next_sibling`, `.next_element` | `None` |
| text | `get_text(separator="", strip=False)` | `""` |
| attribute | `tag["x"]` / `tag.get("x", default)` / `get_attribute_list("x")` | `KeyError` / `default` / `[]` |
| outer / inner HTML | `str(tag)` / `tag.decode_contents()` | |
| parse only a part | `BeautifulSoup(html, parser, parse_only=SoupStrainer(...))` | |

### Parsers { #reference-parsers }

| | `html.parser` | `lxml` | `html5lib` |
|---|---|---|---|
| installation | built in | `pip install lxml` | `pip install html5lib` |
| speed (rbc.ua page, 125 KB) | 9 ms | 6 ms | 21 ms |
| `<a></p>` | `<a></a>` | `<html><body><a></a></body></html>` | `<html><head></head><body><a><p></p></a></body></html>` |
| unclosed `<li><a>` | nests the second `li` in the first | nests the second `li` in the first | closes the first `li`, like a browser |
| `SoupStrainer` | yes | yes | no |

## Errors and problems { #pitfalls }

**`href` from the title tag.** The shortest code is to take the address from the same tag that gave the title: `title_tag.get("href")`. It works as long as the title is a link (`a.newsline__item-title`). But as soon as the title is found as `<h2>`/`<h3>`, it has no `href`: every card gets an empty address, `_absolute("")` turns it into `https://www.rbc.ua`, and `seen_urls` keeps only the first news item. There is no error, the feed just got thinner, down to one item. That is why News Hub looks for the address separately from the title ([`_item_href`](#item-href)): the title `<a>` itself, an `<a href>` inside it, the first `<a href>` of the card; a card without a link is skipped. The test for such markup is two `div.news-feed__item > h3 > a` cards and two news items with different addresses (`test_containers_strategy` in [`tests/unit/test_parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/unit/test_parser.py)).

## What's next { #next }

You can get news out of HTML. But are you allowed to take it from there, how often, and is there a more convenient way? [Is Web Scraping Legal? robots.txt and Polite Scraping](scraping_responsibly.md): robots.txt, the site's terms, the pace of requests, an honest `User-Agent`, caching, RSS and APIs instead of HTML, and what to do when the page is drawn by JavaScript.

**Sources:** [Beautiful Soup Documentation](https://www.crummy.com/software/BeautifulSoup/bs4/doc/) (Differences between parsers, Multi-valued attributes, Going sideways, Searching the tree, CSS selectors, get_text, Encodings, Parsing only part of a document); [Soup Sieve](https://facelessuser.github.io/soupsieve/); Python: [`html.parser`](https://docs.python.org/3/library/html.parser.html), [`urllib.parse.urljoin`](https://docs.python.org/3/library/urllib.parse.html#urllib.parse.urljoin), [`asyncio.to_thread`](https://docs.python.org/3/library/asyncio-task.html#asyncio.to_thread); [RFC 3986 §5 — Reference Resolution](https://www.rfc-editor.org/rfc/rfc3986#section-5); [MDN — `<time>`](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/time); [aiohttp — Client Reference: `ClientResponse.text`](https://docs.aiohttp.org/en/stable/client_reference.html#aiohttp.ClientResponse.text).

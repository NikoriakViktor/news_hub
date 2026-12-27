---
title: "Chrome DevTools Network Tab Explained for Web Scraping"
description: "How to use Chrome DevTools for web scraping: find an element in Elements, test a selector in the Console, and see requests and JSON in the Network tab."
---

# Chrome DevTools Network Tab Explained for Web Scraping

**In short.** Before scraping, open the page in a browser and press F12. Compare the HTML from the network (`Ctrl+U`) with the tree in the Elements tab: if the data you need is missing from the first one, JavaScript added it. Then look for ready JSON in the Network tab, which often replaces scraping altogether.

> **What you will take away from this page.** Before you write a scraper, look at the page the way the browser looks at it, and the way your code will. You will learn to see three different things behind one address: the HTML that came over the network (`Ctrl+U`), the DOM tree after JavaScript (F12 → Elements) and the requests the page makes itself (Network). You will find a news item in the tree, read its path and attributes, check a selector in the console, look at the headers and JSON in the Network tab, save a fragment as a test fixture and make sure that BeautifulSoup finds as many news items in it as the browser does.
>
> Code: [`examples/browser_devtools/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/browser_devtools) — a demo feed drawn by JavaScript, a local server and scripts that do the same things you do by hand in DevTools. No network is needed: the server listens only on `127.0.0.1`, and the fixtures are in [`steps/05_api_testing/tests/fixtures/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/05_api_testing/tests/fixtures). There are no DevTools screenshots here. Instead you get the real output of the scripts: the same JavaScript expressions, run in Chromium through Playwright. Python 3.12, beautifulsoup4 4.15.0, requests 2.34.2, playwright 1.66.0, Chromium 160.

## Story: look first { #problem }

After the 24th of February Dmytro decided that his filter would start with one source he trusts: the rbc.ua feed. It was night, the editor was already open, and his hands were itching to type `soup.select(...)` at random. But he remembered how Taras's bot broke because of a new site design: someone had once written selectors without looking at what they were resting on. So the first thing Dmytro did was open the feed in the browser, press F12 and ask himself three questions: where in the markup does one news item sit, is it in the HTML that comes over the network, and which requests does the page make itself. Ten minutes in DevTools decided what the parser would be.

??? question "Think: Dmytro sees the news on the screen. Why is that not yet enough to write a parser?"
    The screen shows the result: HTML, styles and JavaScript together. A scraper gets only the first part, the HTML that the server sent. The news item on the screen could have:

    - come in the HTML: then BeautifulSoup will see it;
    - appeared later, when a script of the page loaded JSON: then it is not in the HTML;
    - become visible thanks to CSS (capital letters, hidden elements), so the text on the screen does not match the text in the markup.

    To know what the code will get, you have to look at each layer separately. Every browser has developer tools for this.

## The idea at a high level: three views of one page { #mental-model }

One address, three different things:

| View | Where in the browser | What it is | What Python sees of it |
|---|---|---|---|
| **HTML from the network** | `Ctrl+U` or `view-source:` before the address | the bytes the server sent for the `GET` of the page | `requests.get(url).text`, `await resp.text()` in aiohttp |
| **DOM after JavaScript** | F12 → Elements (Inspector in Firefox) | the tree the browser built from the HTML and then changed with scripts | only a real browser: Playwright, Selenium |
| **Requests of the page** | F12 → Network | all requests: the document itself, styles, scripts, JSON | any of them can be repeated with an HTTP client |

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    SRV["site server"] -- "GET /" --> RAW["HTML from the network<br>Ctrl+U: 'Loading…'"]
    RAW --> SCR["requests + BeautifulSoup<br>0 news items"]
    RAW --> JS["the browser runs app.js"]
    JS -- "fetch" --> API["GET api/news.json<br>Network → Fetch/XHR"]
    API --> DOM["DOM after JavaScript<br>Elements: 4 news items"]
    API --> CL["requests.get(json)<br>4 news items without HTML"]

    class SRV,RAW,JS step
    class SCR error
    class API warning
    class DOM,CL success
```

A scraper with an HTTP client sees only the left path: the HTML from the network. The Elements inspector shows the right one: the tree **after** the scripts. If the news is only on the right, BeautifulSoup will not find it in the HTML, whatever selector you write. The numbers in the diagram are the real output of the demo feed below.

## First, plain Python { #plain-python }

You can find out what a scraper will get without a browser too: download the page with the standard library and search the text. The demo page from [`examples/browser_devtools/site/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/browser_devtools/site) runs with `python demo_server.py` (address `http://127.0.0.1:8765/`):

```python title="plain_view.py"
from urllib.request import urlopen

with urlopen("http://127.0.0.1:8765/", timeout=5) as resp:
    print(resp.status, resp.headers["Content-Type"])
    html = resp.read().decode("utf-8")
print(len(html), "символів")
print("news-item__title" in html)
print([line.strip() for line in html.splitlines() if "<li " in line or "<script" in line])
```

```text
200 text/html
460 символів
False
['<li class="feed__loading">Завантаження…</li>', '<script src="app.js"></script>']
```

(`символів` means "characters", `Завантаження…` means "Loading…".)

In the browser this page has four news items. The HTML from the network has 460 characters, one list item "Loading…" and the script `app.js`. There is no news.

??? question "Think: what does this output tell you, and what does it not? What would you do next with only `urlopen` and `print`?"
    It tells you: there is no news in the HTML, and there is a script that probably draws it in.

    It does not tell you: where the script takes the news from, what it will look like in the tree, which classes and attributes it has. Next you would have to download `app.js`, read someone else's JavaScript, find the JSON address in it, download that too. On a real 125 KB page with a dozen scripts that is hours of searching through text.

## The problem { #pain }

A scraper written blind breaks silently: `soup.select(...)` returns `[]`, and it is not clear why. Is the selector wrong? Is the news drawn by JavaScript? Did the page arrive in another encoding? Did the site send a stub page for bots? Checking each guess from Python alone takes long: download, save, read, repeat.

The browser already knows the answers to all these questions: it built the tree, ran the scripts and recorded every request. You only need a way to see it.

## How DevTools solve this { #devtools }

Developer tools are built into every browser. You open them with F12 or `Ctrl+Shift+I` (`Cmd+Option+I` on macOS). Right click on an element → "Inspect" (Chrome and Firefox) opens them right on that element.

For a scraper you need four tabs:

| Tab (Chrome / Firefox) | What it shows | The question it answers |
|---|---|---|
| **Elements** / **Inspector** | the DOM tree right now: tags, classes, attributes | where the news item sits and how to reach it with a selector |
| **Console** | JavaScript in the context of the page | how many elements my selector finds |
| **Network** | all requests of the page, headers, response bodies | what came over the network, where the data came from |
| `Ctrl+U` (a separate tab, not DevTools) | the HTML exactly as the server sent it | is the news item in what the scraper will get |

Next come the same six steps Dmytro took: on a real fragment of the rbc.ua feed and on a demo feed drawn by JavaScript.

## Step 1. Elements: find the news item in the tree { #elements }

Right click on the news headline → "Inspect". The Elements tab opens with the tag highlighted. At the bottom of the panel there is a line of "breadcrumbs", the path from the root to the selected element. For the time of a news item in the rbc.ua feed it ends like this:

```text
div.item > a > span.time
```

That is how the fragment [`rbc_newsline_item.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/rbc_newsline_item.html) appeared: it was copied from the inspector, and the path was written in a comment.

```html title="tests/fixtures/rbc_newsline_item.html (beginning)"
<!-- Фрагмент стрічки rbc.ua: розмітка скопійована з інспектора браузера.
     Шлях у DOM: #app > div > div.left-col > div.newsline > div > div.nano-content > div.item -->
<html><body><div id="app"><div class="left-col"><div class="newsline"><div><div class="nano-content">
<div class="item">
                        <a href="https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html">
                            <span class="time">02:06</span>
```

The comment in the fixture says: "A fragment of the rbc.ua feed: the markup was copied from the browser inspector. Path in the DOM". The headline of this news item, `США хочуть підкупити кубинців безплатним інтернетом`, means "The USA wants to buy off Cubans with free internet".

What to read in Elements when you look at a news item:

- **Tag and classes**: `div.item`, `span.time`. A class is a name that the site developer gave the element. It says **what** this is, and a good selector rests on it.
- **Attributes**: `href` in a link (the address of the news item), `class`, and in markup with a `<time>` tag also `datetime` with the machine-readable time, as in the demo fixture [`demo_newsline.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/demo_newsline.html): `<time class="newsline__item-date" datetime="2024-05-08T10:30:00">`.
- **Nesting**: in rbc.ua the time and the headline lie **inside** one `<a>`: `span.time` and the headline text are siblings. So the parser will have to split the link text into time and headline ([Parsing HTML → text](html_parsing.md#text-and-attrs)).
- **Container**: the nearest ancestor that holds everything about one news item. Here it is `div.item`. Once you have found the container, you search inside it ([HTML is a tree](html_parsing.md#mental-model)).

`Ctrl+Shift+C` (`Cmd+Shift+C` on macOS) turns on element picking with the mouse: you hover over a news item on the page, and Elements shows its tag.

### "Copy selector": handy but fragile { #copy-selector }

Right click on a tag in Elements → Copy → **Copy selector** (in Firefox: Copy → CSS Selector) gives you a ready selector. The browser builds it from what makes the element unique **right now**: the `id`, if there is one, classes, and when they are not enough, the number among siblings (`:nth-child(2)`). Such a selector answers the question "where is this element today", not "what is it".

Let's check it on the demo feed. A positional selector of the second news item against a meaningful one written with classes: on the page as it is, after a new news item arrived at the top, and after a layout developer wrapped the feed in `<main>` ([`04_selectors.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/04_selectors.py)):

```text
--- 1. сторінка як є
  'body > ul > li:nth-child(2) > a': 1 → '07:40 Демо: у місті оновили розклад приміських автобусів'
  'li.news-item > a.news-item__title': 4 новин, перша: '07:05 Демо: синоптики обіцяють сніг у вихідні'
--- 2. згори з'явилась нова новина
  'body > ul > li:nth-child(2) > a': 1 → '07:05 Демо: синоптики обіцяють сніг у вихідні'
  'li.news-item > a.news-item__title': 5 новин, перша: '09:10 Демо: нова новина згори'
--- 3. стрічку обгорнули в <main>
  'body > ul > li:nth-child(2) > a': 0 → нічого
  'li.news-item > a.news-item__title': 5 новин, перша: '09:10 Демо: нова новина згори'
```

(The three blocks are: "the page as it is", "a new news item appeared at the top", "the feed was wrapped in `<main>`"; `новин` means "news items", `перша` means "the first", `нічого` means "nothing".)

After the new news item the positional selector **quietly** pointed to a different one, and after the wrapping, to nothing. The meaningful one survived both changes.

The long path from the fixture comment is positional too. On the fixture itself, where the wrappers are shortened, it already finds nothing (output of [`03_console.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/03_console.py)):

```text
> document.querySelectorAll("#app > div > div.left-col > div.newsline > div > div.nano-content > div.item").length
  0
> document.querySelectorAll("#app > div.left-col > div.newsline > div > div.nano-content > div.item").length
  1
> document.querySelectorAll("div.item > a[href]").length
  1
```

One extra `div` in the chain, and you get zero. The short `div.item > a[href]` depends only on the container class and on the link being its direct child.

??? question "Think: "Copy selector" gave `#feed > li:nth-child(3) > a`. It finds the news item you need. What will happen to it tomorrow morning?"
    A news feed is a list to which items are constantly added at the top. Tomorrow a different item will be third, and the selector will return a different news item. There will be no error: just the wrong one.

    A copied selector is good as a **hint** of which tag and class to start from. What goes into the code is a selector written by meaning: `li.news-item > a.news-item__title`, "the headline link in a news item", without numbers.

**Rule:** the parser gets a selector by classes and attributes, not by position. A number among siblings (`nth-child`) and long chains from `#app` are signs of a selector that will break at the first change of the page.

## Step 2. `Ctrl+U` against Elements: is the news in the HTML or did JavaScript draw it? { #view-source }

Elements shows the tree **right now**: after the scripts of the page have added, removed or changed elements (and after your own edits in the inspector). A scraper with an HTTP client gets something else: the HTML that the server sent. `Ctrl+U` ("View page source") shows it, or the address with `view-source:` in front: `view-source:http://127.0.0.1:8765/`.

The check takes a minute: open `Ctrl+U`, press `Ctrl+F` and search for the headline text you see on the screen.

- **Found**: the news item is in the HTML from the network. BeautifulSoup will see it.
- **Not found**: JavaScript drew it. Go to the Network tab to find where it came from ([step 4](#network)).

Here is what this difference looks like in code. Three views of the demo feed ([`01_raw_vs_dom.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/01_raw_vs_dom.py)):

```python title="01_raw_vs_dom.py (shortened)"
SELECTOR = "li.news-item > a.news-item__title"

resp = requests.get(base, timeout=5)                      # 1. like Ctrl+U
soup = BeautifulSoup(resp.content, "html.parser")
print(len(soup.select(SELECTOR)))

page.goto(base)                                           # 2. like F12 → Elements
page.wait_for_selector(SELECTOR)
print(page.evaluate(f"document.querySelectorAll({SELECTOR!r}).length"))

data = requests.get(base + "api/news.json", timeout=5).json()   # 3. like Network → Fetch/XHR
```

```text
--- 1. Що бачить скрапер: requests + BeautifulSoup (як Ctrl+U)
статус: 200 | Content-Type: text/html
resp.encoding: ISO-8859-1 | resp.text: Ð¡ÑÑÑÑÐºÐ° Ð½Ð¾Ð²Ð¸Ð½ (Ð´Ð
soup.original_encoding: utf-8
soup.select('li.news-item > a.news-item__title'): 0
#feed у сирому HTML: Завантаження…
--- 2. Що бачить браузер: DOM після JavaScript (як F12 → Elements)
document.querySelectorAll('li.news-item > a.news-item__title').length: 4
BeautifulSoup(page.content()).select(...): 4
--- 3. Звідки DOM узяв новини: JSON (як Network → Fetch/XHR)
items: 4
  07:05 Демо: синоптики обіцяють сніг у вихідні → /news/101-snih.html
  07:40 Демо: у місті оновили розклад приміських автобусів → /news/102-avtobusy.html
  08:15 Демо: бібліотека подовжила години роботи взимку → /news/103-biblioteka.html
  08:50 Демо: школярі зібрали обласний турнір із шахів → /news/104-shakhy.html
```

The three headings of the output read: "What the scraper sees", "What the browser sees: the DOM after JavaScript", "Where the DOM got the news: JSON". The four headlines are made-up demo news: snow forecast for the weekend, a new timetable of suburban buses, longer winter hours of a library, a school chess tournament.

The same selector: 0 in the HTML from the network, 4 in the DOM, 4 in the JSON. The selector is right; the place where we looked was wrong.

Look at the second line of the output. The server sent `Content-Type: text/html` **without** `charset`. For `text/*` without an encoding requests takes ISO-8859-1, and `resp.text` turned into gibberish. The browser will not show this: it found `<meta charset="utf-8">` in the page itself. BeautifulSoup, when given **bytes** (`resp.content`), did the same: `original_encoding: utf-8`. So in Network it is worth looking at the `charset` in the response header too ([step 4](#network); [Parsing HTML → encoding](html_parsing.md#encoding), [HTTP clients → gibberish](http_clients.md#body)).

??? question "Think: `BeautifulSoup(page.content())` found 4 news items. Then why not always take the page with Playwright and not bother with Network?"
    You can, but it is the most expensive way. Playwright starts a real browser: a separate process, hundreds of megabytes of memory, loading styles, scripts and everything the page pulls in. Each page takes seconds instead of milliseconds.

    And the data the browser draws the news from is already there in JSON: one request, no HTML and no selector. A headless browser is the last option, when there are no others ([Scraping Responsibly → JavaScript](scraping_responsibly.md#javascript)).

In the rbc.ua feed the news is in the HTML from the network: the real `/ukr/news` page gave `parse_rbc_news` 32 news items without a browser ([Scraping Responsibly → JavaScript](scraping_responsibly.md#javascript)). That is why the News Hub parser works with BeautifulSoup.

!!! tip "Turn JavaScript off"
    In Chrome: DevTools → `Ctrl+Shift+P` (the command menu) → "Disable JavaScript", then reload the page. What is left on the screen is roughly what the scraper will get. In Firefox the same thing is the `javascript.enabled` setting in `about:config`.

## Step 3. Console: check the selector before Python { #console }

The console runs JavaScript **in the context of the page**: it has access to the same tree as Elements. So it is a handy place to check a selector before writing Python.

Below are expressions you type into the console and what they return. They were run in Chromium on the saved rbc.ua fixture and on the demo pages ([`03_console.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/03_console.py)); in the output the values are shown as Python strings (`'…'`).

### How many elements the selector finds { #count }

```text
> document.querySelectorAll("div.item > a[href]").length
  1
> document.querySelector("div.item span.time").textContent
  '02:06'
```

- `document.querySelectorAll(css)`: all the matches (a `NodeList`), `.length` is their number. It corresponds to `soup.select(css)`.
- `document.querySelector(css)`: the first match or `null`. It corresponds to `soup.select_one(css)`.

The DevTools console itself has shortcuts: `$$("div.item")` is the same as `querySelectorAll`, but gives an array right away, `$("div.item")` is `querySelector`, `$0` is the element currently selected in Elements. This is the **Console Utilities API**: it is provided by the console, not by the page. The page code (and Playwright, which runs JavaScript as the page does) does not see them:

```text
> typeof $$
  'undefined'
```

So in the console write as you like, but in code that runs on the page use `document.querySelectorAll`.

### `getAttribute` against the property { #attributes }

```text
> document.querySelector("a.newsline__item-title").getAttribute("href")
  '/ukr/news/2024/1234/'
> document.querySelector("a.newsline__item-title").href
  'file:///ukr/news/2024/1234/'
```

The fixture is opened from disk (`file://`), and that shows the difference:

- `getAttribute("href")` is the value **as written in the markup**: `/ukr/news/2024/1234/`. That is exactly what BeautifulSoup will give: `tag.get("href")`.
- the `.href` property is the address **already resolved** against the address of the page. The browser stuck `file://` onto it. On the site it would be the full address of the site.

If in the console you see a full address through `.href`, and in Python you get a relative one, that is not a Python error. You complete a relative address yourself: `urljoin(page_url, href)` ([Parsing HTML → relative addresses](html_parsing.md#urls)).

The same with the time attribute: `getAttribute("datetime")` gives `'2024-05-08T10:30:00'`, and in Python it is `tag.get("datetime")`.

### `textContent` against `innerText` { #text }

The browser gives the text of an element in two ways, and they differ:

```text
> JSON.stringify(document.querySelector("div.item > a").textContent.slice(0, 75))
  '"\\n                            02:06\\n                            США хочуть п"'
> document.querySelector("div.item > a").textContent.length
  456
> JSON.stringify(document.querySelector("div.item > a").innerText)
  '"02:06 США хочуть підкупити кубинців безплатним інтернетом, - AP"'
> document.querySelector("div.item > a").innerText.length
  63
```

- **`textContent`** is all the text of the descendants, as it is in the markup: with line breaks and indents. 456 characters, of which the headline is less than a hundred.
- **`innerText`** is the text **as a human sees it on the screen**: the browser applied CSS and collapsed the spaces. 63 characters.

`innerText` depends on styles. On the demo feed the source of a news item has `text-transform: uppercase`, and the identifier has `display: none`:

```text
> document.querySelector(".news-item__source").textContent
  'demo.local'
> document.querySelector(".news-item__source").innerText
  'DEMO.LOCAL'
> JSON.stringify(document.querySelector("li.news-item").textContent)
  '"07:05 Демо: синоптики обіцяють сніг у вихідніdemo.localid 101"'
> JSON.stringify(document.querySelector("li.news-item").innerText)
  '"07:05 Демо: синоптики обіцяють сніг у вихідніDEMO.LOCAL"'
```

`innerText` rewrote `demo.local` in capital letters and threw away the hidden `id 101`. Neither of these is in the markup: it is the work of CSS.

??? question "Think: in the console `innerText` gave a clean headline, `02:06 США хочуть…`. Dmytro wrote it down as the expected result of a parser test. What will BeautifulSoup get?"
    BeautifulSoup does not know about CSS and does not work out how the text looks on the screen. Its `get_text()` is closer to `textContent`: all the text with line breaks and indents. To get a clean string, in Python you write `get_text(" ", strip=True)` ([Parsing HTML → get_text](html_parsing.md#get-text)).

    And if the site had `text-transform: uppercase`, a test with a string from `innerText` would expect capital letters that are not in the markup. The reference for tests is taken from the markup (`textContent`, `getAttribute`), not from the screen.

| Browser console | BeautifulSoup | What they share |
|---|---|---|
| `document.querySelectorAll(css).length` | `len(soup.select(css))` | the number of matches |
| `document.querySelector(css)` | `soup.select_one(css)` | the first match or "nothing" (`null` / `None`) |
| `el.getAttribute("href")` | `tag.get("href")` | the attribute as in the markup |
| `el.href` | `urljoin(page_url, tag.get("href"))` | the full address |
| `el.textContent` | `tag.get_text()` | all the text with spaces (almost: see [step 6](#python-check)) |
| `el.innerText` | no counterpart | the text after CSS |
| `$$(css)`, `$(css)`, `$0` | none | only the DevTools console |

## Step 4. Network: which requests the page makes { #network }

You open the Network tab **before** the page loads: it records requests only while it is open. Open DevTools → Network and reload the page (`F5`). Useful switches at the top:

- **Preserve log** (Firefox: "Persist Logs"): do not clear the list when you go to another page;
- **Disable cache**: load everything anew, like a first visitor (works while DevTools are open);
- type filters: **Doc** is the HTML itself, **Fetch/XHR** are the requests made by JavaScript (in Firefox: HTML and XHR);
- **Throttling** ("No throttling" → "Slow 4G" and so on): a slow network.

### The list of requests { #requests }

Here is what the Network tab would record for the demo feed. Playwright subscribed to every response of the page ([`02_network.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/02_network.py)):

```python
responses = []
page.on("response", responses.append)
page.goto(base)
page.wait_for_selector("li.news-item")
for r in responses:
    print(r.request.resource_type, r.url, r.status, r.headers.get("content-type"), r.headers.get("cache-control"))
```

```text
--- 1. Усі відповіді, які отримала сторінка
тип        шлях               статус Content-Type                     Cache-Control
document   /                  200    text/html                        no-cache
stylesheet /style.css         200    text/css                         
script     /app.js            200    text/javascript                  
fetch      /api/news.json     200    application/json                 max-age=60
```

(The heading reads "All the responses the page got"; the columns are type, path, status, `Content-Type`, `Cache-Control`.)

Four lines, the same table as in Network: type, address, status, content type. The line `fetch /api/news.json` answers the question "where does the news come from". Click on it in DevTools: the Preview tab shows the JSON as a tree, Response as text, Headers shows the request and response headers.

The order of the requests in time looks like this:

```mermaid
sequenceDiagram
    participant B as Browser
    participant S as Server 127.0.0.1:8765
    B->>S: GET / (document)
    S-->>B: 200 text/html, Set-Cookie, 'Loading…'
    B->>S: GET /style.css (stylesheet)
    S-->>B: 200 text/css
    B->>S: GET /app.js (script)
    S-->>B: 200 text/javascript
    Note over B: app.js runs
    B->>S: GET /api/news.json (fetch) + Cookie
    S-->>B: 200 application/json, 4 news items
    Note over B: app.js draws 4 li.news-item in the DOM
```

A scraper with an HTTP client makes only the first request. A browser makes all four.

### The document request: headers { #document }

Click on the first line (`document`). The Headers tab shows everything you need to know before writing a scraper:

- **Status Code**: `200`; and if it is `301`/`302`, the page lives at another address ([HTTP Status Codes for REST APIs: List and When to Use](status_codes.md));
- **Content-Type**: the type and `charset`. Here it is `text/html` without `charset`: that is what gave the gibberish in `resp.text` ([step 2](#view-source));
- **Cache-Control**, `ETag`, `Last-Modified`: how often it makes sense to download the page ([Scraping Responsibly → cache](scraping_responsibly.md#caching));
- **Set-Cookie**: the server started a session;
- **Request Headers → User-Agent**: how the browser introduced itself;
- the **Size** column: how many bytes arrived (compressed) and how much the resource takes.

```text
--- 2. Документ: хто питав
User-Agent браузера: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) HeadlessChrome/160.0.8195.19 Safari/537.36
User-Agent requests: python-requests/2.34.2
Set-Cookie у відповіді: demo_session=dmytro-demo-123; Path=/; HttpOnly; SameSite=Lax
```

(The lines say: "the browser's `User-Agent`", "the `User-Agent` of requests", "`Set-Cookie` in the response".)

The browser and requests introduced themselves differently, and the server sees it. So the page you see in the browser and the page the scraper got may differ: some sites send bots different markup or `403`. Putting a browser string into a scraper is disguise; an honest `User-Agent` names the bot and gives a contact ([Scraping Responsibly → `User-Agent`](scraping_responsibly.md#user-agent)).

### The JSON the page draws itself from { #json }

The **Fetch/XHR** filter leaves only the requests made by JavaScript. Here it is `api/news.json`: it already has everything that will later appear in the DOM: time, headline, address, machine-readable time. You can take it with an HTTP client without HTML and without selectors (the output of `01_raw_vs_dom.py` in [step 2](#view-source): `items: 4`).

But this is the **internal** interface of the site. Nobody promised that it will not change tomorrow, and the same rules apply to it as to HTML: terms of use, request rate, an honest `User-Agent` ([Web Scraping: the Rules](scraping_responsibly.md#javascript)).

### "Copy as cURL" and why you must remove the session from it { #copy-as-curl }

Right click on a request → Copy → **Copy as cURL** (in Firefox: Copy Value → Copy as cURL) copies a `curl` command that repeats the request **with all the browser headers**. Handy for reproducing a request in the terminal. Dangerous, because your session is in those headers.

This is what ends up in such a command for the JSON request. It was assembled from the headers Chromium really sent; the string from the DevTools button looks similar:

```text
--- 3. Запит JSON: що скопіює «Copy as cURL»
curl http://127.0.0.1:8765/api/news.json -H 'accept: */*' -H 'accept-encoding: gzip, deflate, br, zstd' -H 'connection: keep-alive' -H 'cookie: demo_session=dmytro-demo-123' -H 'host: 127.0.0.1:8765' -H 'referer: http://127.0.0.1:8765/' -H 'sec-ch-ua: "Chromium";v="160", "HeadlessChrome";v="160", "Not)A;Brand";v="99"' -H 'sec-ch-ua-mobile: ?0' -H 'sec-ch-ua-platform: "Linux"' -H 'sec-fetch-dest: empty' -H 'sec-fetch-mode: cors' -H 'sec-fetch-site: same-origin' -H 'user-agent: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) HeadlessChrome/160.0.8195.19 Safari/537.36'
cookie у запиті JSON: demo_session=dmytro-demo-123
без сесії: curl http://127.0.0.1:8765/api/news.json -H 'accept: */*'
```

(The first line reads "The JSON request: what Copy as cURL will copy"; the last two are "cookie in the JSON request" and "without the session".)

The command contains `cookie: demo_session=…`. On the demo server this is a made-up value. On a real site where you are logged in, your session token is there: with it anyone can act in your name while the session is alive ([Inside an HTTP Request → cookies](http_anatomy.md#cookies)).

??? question "Think: the cookie has the `HttpOnly` flag. Then why did it end up in the `curl` command?"
    `HttpOnly` hides the cookie from **JavaScript on the page**: `document.cookie` will not show it, and someone else's script (XSS) cannot read it. But the browser still adds it to every request to the site: that is what a cookie is for. DevTools shows requests the way they went over the network, so the cookie is visible both in Network and in "Copy as cURL".

    `HttpOnly` protects from a script, not from someone who copied the request themselves and pasted it into code.

Rules for copied requests:

- before you paste the command into code, a discussion or a chat, remove `Cookie`, `Authorization` and other tokens. A scraper of a public feed does not need them: if the request does not work without them, it is no longer public data;
- never commit such commands to a repository: git history remembers them even after the file is deleted;
- if a session did get out, log out of the account on the site (the server usually cancels the session) and change the password if a login token was there;
- the same goes for **HAR files** (Network → "Save all as HAR"): it is a full record of the requests, and it may contain cookies and tokens.

### A slow network and a disabled cache { #throttling }

**Disable cache** and **Throttling** show the page through the eyes of a first visitor on a weak connection. DevTools do this with Chrome DevTools protocol commands, and Playwright can send the same commands:

```python
cdp = page2.context.new_cdp_session(page2)
cdp.send("Network.enable")
cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
cdp.send("Network.emulateNetworkConditions",
         {"offline": False, "latency": 400, "downloadThroughput": -1, "uploadThroughput": -1})
page2.goto(base, wait_until="domcontentloaded")
```

```text
--- 4. Повільна мережа і вимкнений кеш (те, що роблять Throttling і Disable cache)
після DOMContentLoaded: новин 0 | #feed: Завантаження…
після fetch: новин 4 | минуло ≈1651 мс
```

(The lines say: "a slow network and a disabled cache", "after DOMContentLoaded: 0 news items", "after fetch: 4 news items, ≈1651 ms passed". The time depends on the machine.)

When the HTML is already parsed, there is no news yet: the user sees "Loading…" until the JSON arrives. This is the very state in which a scraper without a browser sees the page forever. A slow network is a handy way to see what appears on the page later than the HTML.

## Step 5. Save a fragment as a fixture { #fixture }

Once the news item is found, Dmytro saves its markup to a file: the tests will work on it, without the site and without the network ([step 5: saved pages](../tutorials/05_api_testing/html_fixtures.md)).

In Elements: right click on the news container (`div.item`) → Copy → **Copy outerHTML** (in Firefox: Copy → Outer HTML). The clipboard gets the tag with all its content. You paste it into a file and **at once** add a comment: where the fragment comes from and where it was in the tree. That is how [`rbc_newsline_item.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/rbc_newsline_item.html) appeared: "the markup was copied from the browser inspector", the DOM path in the comment, the indents as in the inspector. The `#app … div.nano-content` wrappers were added by hand so that the fragment has the same nesting as on the site; one of them was left out along the way, which is why the long path from the comment finds nothing on the fixture ([step 1](#copy-selector)).

The same thing done automatically on the demo feed ([`05_save_fixture.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/05_save_fixture.py)):

```python
outer_html = page.locator("#feed").evaluate("el => el.outerHTML")   # Copy outerHTML
OUT.write_text(
    "<!-- Фрагмент демо-стрічки: outerHTML елемента #feed після JavaScript.\n"
    f"     Шлях у DOM: body > ul#feed. Селектор новини: {SELECTOR} -->\n"
    + outer_html + "\n",
    encoding="utf-8",
)
soup = BeautifulSoup(OUT.read_text(encoding="utf-8"), "html.parser")
print("у браузері:", in_browser, "| у BeautifulSoup:", len(soup.select(SELECTOR)))
```

```text
збережено: fixtures/demo_feed.html (1529 байтів)
у браузері: 4 | у BeautifulSoup: 4
  2026-12-19T07:05:00+02:00 | 07:05 Демо: синоптики обіцяють сніг у вихідні | /news/101-snih.html
  2026-12-19T07:40:00+02:00 | 07:40 Демо: у місті оновили розклад приміських автобусів | /news/102-avtobusy.html
  2026-12-19T08:15:00+02:00 | 08:15 Демо: бібліотека подовжила години роботи взимку | /news/103-biblioteka.html
  2026-12-19T08:50:00+02:00 | 08:50 Демо: школярі зібрали обласний турнір із шахів | /news/104-shakhy.html
```

(`збережено` means "saved", `байтів` "bytes", `у браузері` "in the browser".)

!!! warning "outerHTML from Elements is the DOM after JavaScript"
    What you copy from Elements is the tree **right now**, not what came over the network. For rbc.ua it is the same thing: the news is in the HTML from the network. For the demo feed it is not: `fixtures/demo_feed.html` has four news items, but a scraper with requests will get "Loading…". A test on such a fixture will be green, and the scraper on the site will find zero. For pages drawn by JavaScript, the fixture is what your code receives: a saved `resp.text` or the JSON from Network.

??? question "Think: what should you write in a fixture comment so that in six months you understand where it came from?"
    The address of the page, the date it was saved and the way: "Copy outerHTML from Elements" or "`resp.text` from requests", because these are different things. The DOM path and the selector the parser relies on. If something was shortened or changed by hand (like the wrappers in `rbc_newsline_item.html`), write that down too. Without it, the next person who updates the fixture after a site redesign will not know what exactly to compare.

## Step 6. Check in Python: the same selector, the same count { #python-check }

The last step: make sure that the selector from the console works the same way in BeautifulSoup on the saved file. The same files, the same selectors ([`03_console.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/03_console.py)):

```python
soup = BeautifulSoup((FIXTURES / "rbc_newsline_item.html").read_text(encoding="utf-8"), "html.parser")
link = soup.select_one("div.item > a")
print(len(soup.select("div.item > a[href]")))
print(soup.select_one("div.item span.time").get_text())
print(link.get("href"))
print(len(link.get_text()))
print(link.get_text(" ", strip=True))
```

```text
--- BeautifulSoup: ті самі селектори на тих самих файлах
len(soup.select("div.item > a[href]")): 1
soup.select_one("div.item span.time").get_text(): '02:06'
link.get("href"): 'https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html'
len(link.get_text()): 428
link.get_text(" ", strip=True): '02:06 США хочуть підкупити кубинців безплатним інтернетом, - AP'
len(demo.select("div.newsline__item")): 2
demo.select_one("time").get("datetime"): '2024-05-08T10:30:00'
demo.select_one("a.newsline__item-title").get("href"): '/ukr/news/2024/1234/'
```

(The heading reads "BeautifulSoup: the same selectors on the same files".)

| What | Chromium console | BeautifulSoup |
|---|---|---|
| `div.item > a[href]` in the rbc.ua fixture | 1 | 1 |
| time | `'02:06'` | `'02:06'` |
| `href` | the full rbc.ua address | the same |
| `div.newsline__item` in the demo fixture | 2 | 2 |
| `datetime` | `'2024-05-08T10:30:00'` | `'2024-05-08T10:30:00'` |
| length of the link text | `textContent`: 456 | `get_text()`: 428 |

The count, the attributes and the time matched. Only the length of the "raw" text did not: 456 against 428. The difference is the 28 spaces of indent before `<span class="time">`. The browser keeps this text node as it is, while BeautifulSoup with `html.parser` replaces a node that consists only of whitespace and contains a line break with a single `'\n'` (you saw this `'\n'` in [Parsing HTML → walking the tree](html_parsing.md#navigation)). So you compare the number of elements, the attributes and the cleaned text (`get_text(" ", strip=True)`), not the length of the raw text.

**Rule:** a selector is ready for the parser when the browser console and BeautifulSoup on the saved fixture give the same number of elements and the same attributes. After that comes a test on the fixture ([step 5: saved pages](../tutorials/05_api_testing/html_fixtures.md)).

## Step by step: Dmytro looks at the rbc.ua feed { #trace }

All six steps on the fragment `rbc_newsline_item.html`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1. Elements: right click on the headline"]
        direction LR
        A1["span.time '02:06'"] --> A2["path<br>div.item > a > span.time"]
    end
    subgraph S2["2. Ctrl+U, Ctrl+F: headline"]
        direction LR
        B1{"'США хочуть…'<br>in the HTML?"} -- yes --> B2["BeautifulSoup<br>no browser"]
    end
    subgraph S3["3. Console"]
        direction LR
        C1["querySelectorAll<br>div.item > a[href]"] --> C2["length: 1"]
    end
    subgraph S4["4. Network: document"]
        direction LR
        D1["200, text/html<br>charset=utf-8"] --> D2["no cookie needed<br>public feed"]
    end
    subgraph S5["5. Copy outerHTML"]
        direction LR
        E1["div.item"] --> E2["rbc_newsline_item.html<br>+ comment with the path"]
    end
    subgraph S6["6. BeautifulSoup on the fixture"]
        direction LR
        F1["soup.select<br>div.item > a[href]"] --> F2["1, as in the console"]
    end
    S1 --> S2 --> S3 --> S4 --> S5 --> S6

    class A1,C1,E1,F1 step
    class B1 decision
    class A2,C2,D1 warning
    class B2,D2,E2,F2 success
```

`charset=utf-8` in step 4 is the header of the real rbc.ua page ([Parsing HTML → encoding](html_parsing.md#encoding)).

## How to choose: what DevTools tells you about the future scraper { #choose }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"news item<br>in Ctrl+U?"} -- yes --> P1["HTTP client<br>+ BeautifulSoup"]
    Q1 -- no --> Q2{"Network → Fetch/XHR:<br>is there JSON with the news?"}
    Q2 -- yes --> P2["HTTP client for the JSON<br>no cookie, follow the site rules"]
    Q2 -- no --> Q3{"data in script<br>ld+json, __NEXT_DATA__?"}
    Q3 -- yes --> P3["BeautifulSoup<br>+ json.loads"]
    Q3 -- no --> P4["Playwright<br>headless browser"]
    P1 --> R["selector by classes<br>fixture + test"]

    class Q1,Q2,Q3 decision
    class P1,P2,R success
    class P3 step
    class P4 warning
```

Whether you may take this data at all, how often, and whether there is no RSS: [Scraping Responsibly → how to choose](scraping_responsibly.md#choose).

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| the selector is written from the tree in Elements, but JavaScript draws the news | requests gets "Loading…", `select` gives `[]` | first `Ctrl+U` + `Ctrl+F`; if the news is not there, take the JSON from Network |
| "Copy selector" with `nth-child` straight into the parser | after a new item, a different news item; after a redesign, zero, without an error | a selector by classes and attributes: `li.news-item > a.news-item__title` |
| a long path from `#app` | an extra or missing `div`, and you get zero | the shortest selector from the news container |
| the expected text in a test is taken from `innerText` | capital letters or hidden text from CSS that are not in the markup | take the reference from `textContent` / `getAttribute`; in Python `get_text(" ", strip=True)` |
| the address from `el.href` is taken for what Python will give | in Python the address is relative | `getAttribute("href")` in the console; `urljoin` in Python |
| `$$` or `$0` in code that runs on the page | `ReferenceError` / `undefined` | `document.querySelectorAll` |
| "Copy as cURL" with a `Cookie` pasted into code or a repository | a stranger gets your session; git remembers it after deletion | remove `Cookie`, `Authorization`; public data needs no session |
| the fixture is outerHTML from Elements for a JavaScript page | the test is green, the scraper on the site finds zero | the fixture is what the code receives: `resp.text` or JSON |
| a fixture without a comment | in six months nobody knows where it came from and what to update | address, date, way of saving, path and selector in a comment |
| `resp.text` without checking the `charset` | gibberish, although the browser shows everything correctly | look at `Content-Type` in Network; give BeautifulSoup the bytes or set the encoding |
| Network opened after the page loaded | an empty list of requests | open Network, then reload the page; Preserve log |

## Debugging { #debugging }

- **The browser shows the news, the scraper gets zero.** `Ctrl+U` + `Ctrl+F` for the headline. Not there: Network → Fetch/XHR. There: compare the `User-Agent`; perhaps the site sent the scraper a different page; save `resp.text` to a file and open it.
- **The selector finds it in the console, BeautifulSoup does not.** You checked on the DOM, and Python got the HTML from the network. Run the same selector on the saved `resp.text`, not on the live page.
- **The count matches, the text does not.** Look at `textContent`, not `innerText`; in Python use `get_text(" ", strip=True)`.
- **The JSON request is not visible.** Reload the page with the Network tab open; turn on Preserve log if the page redirects; the data may arrive on scroll or on a "more" click.
- **Gibberish.** Network → the document request → `Content-Type`. No `charset`: look for `<meta charset>` in `Ctrl+U` and give BeautifulSoup the bytes.
- **The page in DevTools is not what it was yesterday.** Turn off browser extensions (they change the DOM too) or open the page in an incognito window.

## Security { #security }

- **Cookies and tokens from copied requests.** "Copy as cURL", "Copy as fetch" and HAR files carry your session. Before you share them, remove `Cookie` and `Authorization`. Do not commit them.
- **Do not paste code you do not understand into the console.** The console runs JavaScript in your name on the open site, together with your session. "Paste this into the console to get a bonus" is a classic scam (self-XSS). Chrome warns about it and asks you to type `allow pasting` first.
- **HTML and JSON from someone else's site are untrusted data**, even if everything looks tidy in DevTools. The trust boundary is the model after the parser ([Parsing HTML → trust boundary](html_parsing.md#trust-boundary)).

## In News Hub { #news-hub }

| Where | What from this page |
|---|---|
| [`tests/fixtures/rbc_newsline_item.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/rbc_newsline_item.html) | a fragment copied from the inspector, with the path in a comment |
| `parser.py`: `parse_rbc_news` | the rbc.ua news is in the HTML from the network, so the parser works with BeautifulSoup without a browser ([Step 1 → News Parser](../tutorials/01_fastapi_basics/parser.md)) |
| `scraper.py`: `HEADERS` | the bot names itself instead of copying a browser's `User-Agent` ([Web Scraping: the Rules](scraping_responsibly.md#user-agent)) |
| [`examples/browser_devtools/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/browser_devtools) | a demo feed in JavaScript: the three views, Network, the console, a fixture, a test without a network |

## Summary { #summary }

1. **One address, three views:** the HTML from the network (`Ctrl+U`), the DOM after JavaScript (Elements), the requests of the page (Network). A scraper with an HTTP client sees only the first.
2. **Elements shows what it is and where.** The selector for the parser is written by classes and attributes; "Copy selector" with `nth-child` is only a hint.
3. **`Ctrl+U` + `Ctrl+F` tell you within a minute** whether BeautifulSoup is enough.
4. **The console checks the selector:** `querySelectorAll(...).length` = `len(soup.select(...))`. `getAttribute` and `textContent` are as in the markup; `.href` and `innerText` are after the browser.
5. **Network shows the status, `charset`, `User-Agent`, the cache and the JSON** the page draws itself from. "Copy as cURL" carries your session: remove it.
6. **A fixture is a copy of what the code receives,** with a comment: from where, when, how.
7. **You are done when the console and BeautifulSoup on the fixture give the same result.**

## Check yourself { #questions }

1. Which three different things can you see behind one address, and where is each of them in the browser?
2. How do you check within a minute whether BeautifulSoup will find the news item you see on the screen?
3. Why is `body > ul > li:nth-child(2) > a` worse than `li.news-item > a.news-item__title`, if both find the right news item today?
4. Console: `el.href` gives `https://site/ukr/news/1/`, and BeautifulSoup gives `/ukr/news/1/`. Who is wrong?
5. How does `textContent` differ from `innerText`? Which of them is closer to `get_text()`, and why is the test reference taken from it?
6. What must you do with a command from "Copy as cURL" before pasting it into code? Why does `HttpOnly` not help here?
7. You saved outerHTML from Elements as a fixture, the test is green, but on the site the scraper finds zero. What happened?

??? success "Answers"

    1. The HTML from the network: `Ctrl+U` or `view-source:`; the DOM after JavaScript: F12 → Elements (Inspector); the requests of the page: F12 → Network.
    2. Open `Ctrl+U` and search for the headline text with `Ctrl+F`. There: BeautifulSoup will find it; not there: JavaScript draws the news in, look for JSON in Network → Fetch/XHR.
    3. A positional selector depends on order and nesting: a new item at the top, and it points to a different one; a `<main>` wrapper, and to nothing (output of `04_selectors.py`). A meaningful one rests on classes that mean "news item" and "headline".
    4. Nobody. `.href` is the address resolved by the browser against the page; BeautifulSoup gives the attribute as in the markup, like `getAttribute("href")`. In Python you complete it with `urljoin`.
    5. `textContent` is all the text of the markup with spaces; `innerText` is the text after CSS, as on the screen (capital letters from `text-transform`, without hidden elements). `get_text()` is closer to `textContent`, because BeautifulSoup does not know CSS; so a reference from `innerText` may not match what the parser sees.
    6. Remove `Cookie`, `Authorization` and other tokens, and do not commit it. `HttpOnly` hides the cookie from the page's JavaScript, but the browser adds it to every request, and DevTools shows requests the way they went over the network.
    7. JavaScript draws the elements on the page: Elements showed the DOM after the scripts, while the scraper gets the HTML from the network without the news. The fixture for such a page is a saved `resp.text` or JSON, and the scraper goes to the JSON.

## Errors and problems { #pitfalls }

**The long path from the fixture comment used as a selector.** The comment of `rbc_newsline_item.html` records the path from the inspector: `#app > div > div.left-col > …`. The wrappers in the fixture are shortened, and on it this path gives `0`, while `div.item > a[href]` gives `1`. The path in the comment is a note of "where it was", not a selector for code.

**Raw text of different length.** On the same fragment `textContent` has 456 characters, and `get_text()` has 428: BeautifulSoup with `html.parser` collapses a node made only of spaces and a line break into `'\n'`. Compare the number of elements, the attributes and the cleaned text, not the length.

**Gibberish only in Python.** The demo server (like `python -m http.server`) sends `Content-Type: text/html` without `charset`. The browser takes the encoding from `<meta charset>`, while `requests` takes ISO-8859-1 for `text/*`. The solution is to give BeautifulSoup the bytes (`resp.content`) or to set the encoding explicitly.

## What's next { #next }

You know where the news item sits, whether it is in the HTML and which selector finds it. Now it is time to walk this tree in Python: parsers, `find` and `select`, text, attributes, relative addresses and a fallback strategy for when the layout changes: [Python BeautifulSoup Tutorial: find_all and CSS Selectors](html_parsing.md).

**Sources:** MDN — [What are browser developer tools?](https://developer.mozilla.org/en-US/docs/Learn_web_development/Howto/Tools_and_setup/What_are_browser_developer_tools), [`Document.querySelectorAll()`](https://developer.mozilla.org/en-US/docs/Web/API/Document/querySelectorAll), [`Node.textContent`](https://developer.mozilla.org/en-US/docs/Web/API/Node/textContent) (the section "Differences from innerText"), [`HTMLElement.innerText`](https://developer.mozilla.org/en-US/docs/Web/API/HTMLElement/innerText), [`Element.getAttribute()`](https://developer.mozilla.org/en-US/docs/Web/API/Element/getAttribute), [`HTMLAnchorElement.href`](https://developer.mozilla.org/en-US/docs/Web/API/HTMLAnchorElement/href), [`Set-Cookie`](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie); Chrome DevTools — [View and change the DOM](https://developer.chrome.com/docs/devtools/dom), [Console Utilities API reference](https://developer.chrome.com/docs/devtools/console/utilities), [Inspect network activity](https://developer.chrome.com/docs/devtools/network), [Network features reference](https://developer.chrome.com/docs/devtools/network/reference), [Disable JavaScript](https://developer.chrome.com/docs/devtools/javascript/disable); Firefox DevTools — [Page Inspector](https://firefox-source-docs.mozilla.org/devtools-user/page_inspector/), [Web Console Helpers](https://firefox-source-docs.mozilla.org/devtools-user/web_console/helpers/), [Network Monitor](https://firefox-source-docs.mozilla.org/devtools-user/network_monitor/); [Playwright for Python](https://playwright.dev/python/) (Network events, `CDPSession`); [Requests — Response Content (encoding)](https://requests.readthedocs.io/en/latest/user/quickstart/#response-content); [Beautiful Soup Documentation](https://www.crummy.com/software/BeautifulSoup/bs4/doc/).

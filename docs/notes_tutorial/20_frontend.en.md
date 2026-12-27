---
title: "FastAPI Frontend: Serve an HTML Page, CORS and Login"
description: "How to connect a frontend to FastAPI: why the browser blocks a request because of CORS, a page from the same server with app.frontend, login and the token."
---

# FastAPI Frontend: Serve an HTML Page, CORS and Login { #frontend }

**In short.** The simplest way is to serve the page from the same server as the API: one line, `app.frontend("/", directory="dist")`, and no CORS is needed. If the page lives at another address, the browser hides the answer from it until the server allows that address through CORS.

> Route ["Zero to Hero: Notes"](index.md) · chapter 20 of 24 · [← 19. LLM API in the App](19_llm.md) · [21. TypeScript Client from OpenAPI →](21_client.md)
> Code: [`web_01_frontend`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/web_01_frontend); the main files: [`dist/index.html`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_01_frontend/dist/index.html), [`dist/assets/app.js`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_01_frontend/dist/assets/app.js), the last line of [`notes_app/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_01_frontend/notes_app/main.py), [the tests](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/web_01_frontend/tests/integration/test_frontend.py).
> Theory: [FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md), [a page through the eyes of the browser](../01_http_and_rest/browser_devtools.md), [where to keep a token in the browser](../08_security/authentication.md#browser-storage).

> **What you will take away from this chapter.** The notes will open in an ordinary browser for the first time. You will see how the server answers `200` while the browser hides that answer from the page; why "serve one HTML file from an endpoint" works exactly until the first page reload; and how one line, `app.frontend("/", directory="dist")`, serves the page from the same server as the API. On the way you will run into a fight over the address `/notes/4`, decide where the token lives in the browser and see what risk that carries.

## Where we are { #where }

After [chapter 19](19_llm.md) the API can do everything the notes need: login, the list, search, a cache, limits, an assistant. But you can look at it in only two ways: in Taras's mobile app or in `/docs`. Taras once started a web version, but the app took all his time.

## Story: "And on the laptop?" { #story }

Sunday, the kitchen. Olena pushes the phone away and puts a laptop in front of her.

"I want to write a list for the week. My fingers keep missing on the phone. What's the address?"

"The address of what?" Dmytro does not understand.

"Of the notes. In the browser."

Dmytro opens `/docs` for her. Olena reads aloud, "PATCH, note_id, application/json…", and closes the laptop.

"That's for you," she says. "I need a box, a button and my notes."

In the evening Dmytro writes to Taras: "How long does it take to make a web page?" "A pretty one, a month. For your mum's, a login form, a list and an input box are enough. That's one HTML file and one JavaScript file, without a framework."

Two hours later the page is ready: `index.html` and `app.js`, fewer than a hundred and fifty lines together. One small thing is left: opening it.

??? question "Think: `/docs` is also a page in the browser, and it can make requests to the API. Why is it no good for Olena?"
    `/docs` shows the **API**: addresses, methods, request bodies. It is for the person who writes programs. Olena needs the **notes**: to see them, tick one, add one. The same data and the same requests, but a different person in front of the screen.

## Attempt 1. Just open the file { #naive-file }

In the page's code the API address is written directly: `fetch("http://127.0.0.1:8000" + path)`. Dmytro double-clicks `index.html`. The heading "Мої нотатки" ("My notes") is there, but the login form is not. In the browser console (F12) there is red text:

```text
Access to script at 'file:///…/dist/assets/app.js' from origin 'null' has been blocked by CORS policy: Cross origin requests are only supported for protocol schemes: chrome, chrome-untrusted, data, http, https.
```

(The path to the file is shortened.) For the browser, a page opened from disk has no "home": its origin is `null`. It did not even give it the `app.js` next to it.

All right, a server is needed. Python already has one, and Dmytro runs it on port 5500, next to the API:

```bash
python -m http.server 5500 -d dist
```

The form appears. He types `olena` and the password, clicks "Увійти" ("Log in") and sees `Failed to fetch`. In the browser console:

```text
Access to fetch at 'http://127.0.0.1:8000/token' from origin 'http://127.0.0.1:5500' has been blocked by CORS policy: No 'Access-Control-Allow-Origin' header is present on the requested resource.
```

And in the server console:

```text
──► POST /token   тіло: username=olena&password=***
    ...
    ендпоінт login(username='olena')
    ...
◄── 200 POST /token · 121.5 мс
```

(`тіло` means "body", `ендпоінт` means "endpoint".) The server checked the password and issued a token. `200`. And the page says the request failed.

??? question "Think: who hid the `200` response from the page?"
    The browser. The page came from `127.0.0.1:5500` and the response from `127.0.0.1:8000`. A different port is already a different origin, and without the server's permission the browser does not give the response to the page's code. It is the same CORS rule that we saw in [chapter 12](12_middleware.md#cors). `curl` and Taras's app ignore it, which is why everything worked until now.

You could allow one more address in `CORS_ORIGINS`. But then you always have to run two servers, remember two ports and keep a list of permissions. All of that for a page that talks only to its own API.

??? note "Deeper: it does not work on the allowed port 5173 either"
    Our list already has `http://localhost:5173`. Dmytro checked that one too: the login went through, but the list did not.

    ```text
    Access to fetch at 'http://127.0.0.1:8000/notes' from origin 'http://localhost:5173' has been blocked by CORS policy: Response to preflight request doesn't pass access control check: It does not have HTTP ok status.
    ```

    A request with the `Authorization` header is first agreed on by the browser with `OPTIONS`, and our server answers that question with `400` and the text `Disallowed CORS headers`: `allow_headers` holds only `Content-Type` and `X-Request-ID`. They were written down in chapter 12, when there were no tokens yet. If you ever build a page on a **separate** server, add `Authorization` there. We will not need it now. For the details see [CORS: a simple request and preflight](../06_middleware_cache_jobs/cors.md#preflight) and [CORS in the official tutorial](https://fastapi.tiangolo.com/tutorial/cors/).

## Attempt 2. Serve the HTML from an endpoint { #naive-endpoint }

"Then let the API serve the page itself," Dmytro thinks. "One origin, so there is no permission to ask for."

```python
@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    return FileResponse("dist/index.html")
```

He asks the server about three addresses the page will need:

```text
200 text/html; charset=utf-8  /
404 application/json  /assets/app.js
404 application/json  /my/4
```

The HTML is there, but the script is not: nobody wrote an endpoint for `/assets/app.js`. One could write it. But there is also the third line. Every note has its own address, `/my/4`, so that it can be bookmarked. No such file exists on disk: `/my/4` is understood by `app.js` itself, when it reads the address. For it to read the address, the server has to return the same `index.html` for `/my/4` too.

So what we need is: files by their paths, `index.html` for the other addresses of the page, an honest `404` for a missing script, and none of this may get in the way of the API. That is no longer one endpoint.

## Idea: one door with a doorman { #idea }

Imagine a building where a workshop and a shop share one entrance.

- The **doorman** first looks at the workshop's list. If there is such a room, he takes you there. These are the API endpoints: they always come first.
- **Not on the list**: he looks at the shop's shelves. If there is an item with that name, he hands it over. These are the files from `dist`: `/assets/app.js`.
- **Not on the shelf either, and a person is asking**: he takes them to the shop assistant, who will work out what they meant. This is `index.html` for `/my/4`.
- **Not there, and a courier with a delivery note is asking**: "we have no such thing". This is the `404` for a program.

There is one door, so the question "which building are you from?" (CORS) never comes up.

```mermaid
flowchart TD
    req["GET address"] --> api{"is there such<br>an endpoint?"}
    api -->|yes| json["the API answers<br>/notes/1, /docs"]
    api -->|no| file{"is there such<br>a file in dist?"}
    file -->|yes| static["serve the file<br>/assets/app.js"]
    file -->|no| html{"Accept:<br>text/html?"}
    html -->|yes| page["index.html, 200<br>/my/4"]
    html -->|no| missing["404 Not Found"]
    class req step;
    class api,file,html decision;
    class json,static,page success;
    class missing error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
```

## Step 1. One line { #one-line }

```text
web_01_frontend/
├── dist/
│   ├── index.html          форма входу, список, одна нотатка
│   └── assets/app.js       запити до API
├── notes_app/main.py       + app.frontend("/", directory="dist")
└── tests/integration/test_frontend.py
```

The notes in the tree say: `index.html` holds the login form, the list and a single note; `app.js` holds the requests to the API.

```python title="web_01_frontend/notes_app/main.py (last lines)"
# The page in the browser. Files are looked up only when no endpoint above has matched.
app.frontend("/", directory="dist")
```

`directory` is a folder relative to the place the server is started from, that is, the step's folder. `app.js` no longer needs the API address: `fetch("/notes")` goes to where the page came from.

```bash
alembic upgrade head
fastapi dev
```

The same three addresses, and two more with them (`Accept` is the header with which a client says what it wants to get):

```text
200 text/html; charset=utf-8         Accept: text/html          /
200 text/javascript; charset=utf-8   Accept: text/html          /assets/app.js
200 text/html; charset=utf-8         Accept: text/html          /my/4
404 application/json                 Accept: application/json   /my/4
200 text/html; charset=utf-8         Accept: text/html          /docs
```

`/docs` is still in place. `/my/4` gets the page if a person in a browser is asking, and `404` if a program is asking. In the server console:

```text
──► GET /my/1
  middleware add_request_id: ДО — номер запиту 5f1d8e50
  middleware add_process_time: ДО — запускаємо секундомір
  middleware add_process_time: ПІСЛЯ — 2.6 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 200 GET /my/1 · 3.1 мс   ← FastAPI відповів сам, наш код не викликався
```

(`ДО` is "before", `ПІСЛЯ` is "after"; the last line says "FastAPI answered by itself, our code was not called".) Our middleware works for the page too: it goes through the same application. No endpoint was called: FastAPI served the file.

All the rules are on the official page ["Frontend"](https://fastapi.tiangolo.com/tutorial/frontend/).

??? note "Deeper: why the folder is called `dist` and why git did not see it"
    `dist` is the usual name for a **built** page: React, Vue and other tools put their finished files there. Built files are usually not committed, so most `.gitignore` files have a `dist/` line. Ours does too. But here `dist/` is written by hand, and there is nothing to build it from. So the step's folder has its own `.gitignore` with the line `!dist/`, "do not hide this one". Without it the page would exist only on Dmytro's computer.

??? note "Deeper: there is no `dist` folder"
    Rename `dist` and start the server. `fastapi dev` only warns you and keeps working: you can already write the API, and the page is not built yet.

    ```text
    UserWarning: Frontend directory 'dist' does not exist. Resolved absolute path: …
    ```

    But `fastapi run`, the command for real work, will not start:

    ```text
    RuntimeError: Frontend directory 'dist' does not exist. Resolved absolute path: …
    ```

    This is how `check_dir="auto"`, the default value, behaves. It is better to fail at startup than to show people an empty space. The tests also start the application without `fastapi dev`, so they fail without `dist` too.

??? note "Deeper: why not `StaticFiles`"
    `app.mount("/", StaticFiles(directory="dist", html=True))` serves files too, and it is often recommended. We checked: `/` and `/assets/app.js` give `200`, but `/my/4` gives `404`. It knows nothing about addresses that are not on disk. [`StaticFiles`](https://fastapi.tiangolo.com/tutorial/static-files/) is good for pictures and uploaded files; `app.frontend()` is for a page with its own addresses.

## Step 2. The fight over the address `/notes/4` { #address-conflict }

At first Dmytro gave the notes on the page natural addresses: `/notes/1`, `/notes/4`. He clicked a note and instead of the page he saw:

```text
{"detail":"Not authenticated"}
```

The API already has the address `/notes/1`. Endpoints come first, so the doorman led the browser into the workshop, and there it was asked for a token. The address bar does not send a token: only `app.js` does that, and it has not been loaded yet.

??? question "Think: what if API addresses had priority not always, but 'only when there is a token'?"
    Then one address would mean two different things depending on a header. Taras's app, with an expired token, would get an HTML page with code `200` instead of a clear `401`, and would try to read it as JSON. One address, one meaning.

There are two ways out:

1. move the whole API under `/api`: `/api/notes`, `/api/token`. It is clean, and new projects often start this way. But Taras already has an app with the old addresses, and it is installed on Olena's phone;
2. give the page different addresses.

Dmytro picks the second: `/` is the list, `/my/4` is note 4. The rule is simple: **page addresses do not match API addresses**. The test `test_api_wins_over_page` remembers it.

## Step 3. Login: where the token lives { #token }

The page logs in with the same `POST /token` from [chapter 15](15_auth.md#password-flow), as a form. No new endpoint is needed. But the response has to be kept somewhere, otherwise you would have to type the password after every click:

```javascript title="web_01_frontend/dist/assets/app.js (fragment)"
$("login-form").onsubmit = (event) => {
  event.preventDefault();
  act(async () => {
    const form = new URLSearchParams(new FormData(event.target));       // /token expects a form, not JSON
    const { access_token } = await call("/token", { method: "POST", body: form });
    sessionStorage.setItem(TOKEN, access_token);
  });
};
```

[`sessionStorage`](https://developer.mozilla.org/en-US/docs/Web/API/Window/sessionStorage) is a small box that the browser gives to every tab. It survives a page reload, but not closing the tab. In a new tab you have to log in again. There is also `localStorage`: it is shared between tabs and stays forever. Dmytro chose the box that lives for a shorter time.

Now honestly about the risk. **Any JavaScript on this page can read the box**, not only ours. Where would someone else's come from? For example, from a note's title. Dmytro creates a note with this title:

```text
<img src=x onerror=alert(sessionStorage.notes_token.slice(0,10))>
```

and for a minute changes one word in a copy of `app.js`: `link.innerHTML = note.title` instead of `textContent`. He opens the list, and a window pops up:

```text
eyJhbGciOi
```

This is the beginning of the token. The browser took the title for markup and ran it. Instead of `alert` there could have been a request to someone else's server. Such an attack is called XSS.

With `textContent` the same note is just a strange line in the list:

```javascript title="web_01_frontend/dist/assets/app.js (fragment)"
    link.textContent = note.title;                 // textContent, not innerHTML: a title is text, not markup
```

So the protection here consists of three simple things: we show data only through [`textContent`](https://developer.mozilla.org/en-US/docs/Web/API/Node/textContent), we add no third-party scripts to the page, and the token itself lives for 30 minutes. The first one is guarded by the test `test_script_never_builds_html_from_notes`.

??? note "Deeper: there is a safer place"
    JavaScript cannot read a cookie marked `HttpOnly` at all. On the other hand, the browser adds it to requests by itself, so you need protection from another attack, CSRF, and a separate way of logging in for the page. For mum's notes this is too much; for a bank it is a must. A comparison of all the options is in [where to keep a token in the browser](../08_security/authentication.md#browser-storage).

## Step 4. Olena opens the laptop { #result }

The server runs on Dmytro's computer, and Olena is at another one. By default `fastapi dev` listens only to its own computer. To hear the neighbors on the home network:

```bash
fastapi dev --host 0.0.0.0
```

Olena types the address of Dmytro's computer with the port into the browser: `http://<address>:8000/` (`ipconfig` on Windows or `ip addr` on Linux shows the address).

Here is what the page showed when we went through it with a real browser using the network address (from the same computer, not from two):

| What we did | Address | What is on the page |
|---|---|---|
| opened it | `/` | the login form |
| wrong password | `/` | "Невірне ім'я або пароль" ("Wrong name or password") |
| logged in | `/` | `Купити молоко` (Buy milk) · `Вивчити FastAPI` (Learn FastAPI) · `Подзвонити мамі ✓` (Call mum) |
| clicked "Купити молоко" | `/my/1` | one note |
| reloaded the page | `/my/1` | the same note |
| Taras's note | `/my/4` | "Нотатку 4 не знайдено" ("Note 4 not found") |
| five changes in a minute, then a sixth | `/` | "Забагато змін: не більше 5 за 60 с. Спробуй через 58 с." ("Too many changes: no more than 5 per 60 s. Try again in 58 s.") |

Dmytro likes the last two rows most. The owner rule from [chapter 16](16_owner.md) and the limit from [chapter 14](14_rate_limit.md) work here too, although he did not write them for the page. The page is one more client of the same API.

"It works!" Olena says from the kitchen. "But why can't I tick a sixth box?"

"Because of the limit," Dmytro sighs. "I made up five changes a minute for scripts, not for people."

(The limit is set by the `RATE_LIMIT` variable: `RATE_LIMIT=60 fastapi dev --host 0.0.0.0`.)

??? warning "A home network is not the internet"
    The address starts with `http://`, without the `s`: the password and the token travel over the network as plain text. At home, on your own network, this is tolerable. You must not put a server on the internet like this. How an application lives on a real server with `https` is in [the server in production](../10_docker_and_ci/production_server.md#tls), and the shortest way to an address on the internet is [chapter 22](22_cloud.md).

## The price of a fallback page { #typo }

Taras, as usual, starts with what can break:

"Open `/note` in the browser. Without the 's'."

```text
200 text/html; charset=utf-8         Accept: text/html          /note
```

"Two hundred?" Dmytro is surprised. "There's no such address!"

The server does not know which addresses `app.js` understands. It sees: no endpoint, no file, a person is asking, so I return `index.html` and let the page sort it out. For `/my/4` that is exactly what we need. For a typo it means: **code `200` does not yet say that the address exists**. The same happens with `/assets/none.js` if you type it into the address bar.

So it is the page itself that says "there is no such page": in `app.js`, the last branch of `render()` shows this text for all addresses except `/` and `/my/<number>`.

Programs are not affected: without `Accept: text/html`, `/note` returns `404`, a missing script requested by the page also gets `404`, and so does `POST /note`. Taras's app will see a mistake in an address at once. Both halves are written down in the tests `test_typo_in_browser_is_page_with_200` and `test_missing_file_is_404`.

??? note "Deeper: a different fallback page"
    If `dist` contains `404.html`, FastAPI serves it for unknown addresses, now with code `404`. This is convenient for sites where every page is a separate file. It does not suit us: `/my/4` would also get `404`. To switch the fallback page off completely, use `fallback=None`. The details are in [custom 404 page](https://fastapi.tiangolo.com/tutorial/frontend/#custom-404-page).

> **Checkpoint.** `pytest --cov -q` in `web_01_frontend`: 119 tests passed, 2 skipped (they need a real Redis), 100% coverage. At `http://127.0.0.1:8000/`, `olena` logs in with the password `Sup3r-secret!`.

## What changed { #diff }

```text
web_01_frontend (порівняно з llm_02_prompt_variants):
  + dist/index.html, dist/assets/app.js     сторінка
  + .gitignore                              !dist/ — сторінку комітимо
  notes_app/main.py                         + app.frontend("/", directory="dist")
  + tests/integration/test_frontend.py      9 тестів
```

Compared with the previous step: the page in `dist/` is new, `.gitignore` gets `!dist/` so that the page is committed, `main.py` gets one line, and there are 9 new tests. Not a single router, dependency or model changed.

## The Django version { #django }

Django has no ready-made match for the one line `app.frontend()`; the same thing is put together from two parts:

```python
urlpatterns = [
    path("notes/<int:pk>", ...),                                          # the API goes above
    re_path(r"^.*$", TemplateView.as_view(template_name="index.html")),   # everything else is the page, always last
]
```

We ran this setup on Django 6.1:

| | FastAPI: `app.frontend()` | Django: `staticfiles` + `re_path` |
|---|---|---|
| files `/assets/…` | by itself, from `dist` | `STATICFILES_DIRS`; in `runserver` by itself, on a server [WhiteNoise](https://whitenoise.readthedocs.io/en/stable/django.html) or nginx |
| who comes first | the endpoint, always, wherever it is declared | whoever is higher in `urlpatterns` |
| `/my/4` in the browser | `index.html`, `200` | `index.html`, `200` |
| `/my/4` with `Accept: application/json` | `404` | `index.html`, `200` |
| typo `/note` in the browser | `index.html`, `200` | `index.html`, `200` |
| the usual Django way | — | templates: the server builds the HTML itself, without JavaScript or a token |

The last row matters. In Django, Olena's page could be made with templates and forms, with a session login. `app.frontend()` does not build HTML: it only serves finished files.

## What this does not solve { #limits }

- **It does not render the page on the server.** `index.html` arrives empty, and JavaScript fills in the data. Without JavaScript the page does not work.
- **It does not protect the page itself.** Anyone can download `index.html` and `app.js`, and that is fine: there are no secrets in them. The API protects the data.
- **It does not give you `https`.** A server in front of the application adds it: [the server in production](../10_docker_and_ci/production_server.md#tls).
- **It does not check that the page and the API understand each other.** `app.js` says `note.done`, `schemas.py` says `done`. Nobody checks that they are the same word.

## Check yourself { #questions }

??? question "The server console shows `200`, but the page says `Failed to fetch`. Where do you look for the cause?"
    In the browser console. The server answered, but the page came from another origin, and without CORS permission the browser did not give it the response. The simplest way out for your own page is to serve it from the same server as the API.

??? question "Why does `/my/4` return `index.html` although there is no such file, while a missing `app2.js` on the page gives `404`?"
    When you go to an address, the browser sends the header `Accept: text/html`, but it asks for a script without it. The fallback page helps the first one. It would harm the second: the browser would get HTML where it expected code.

??? question "Dmytro adds an endpoint `GET /my/{note_id}` for statistics. What breaks?"
    The note page. Endpoints always have priority, so after a reload of `/my/4` the browser gets JSON. Page addresses and API addresses must not overlap, whatever order they are declared in.

??? question "Why is a token in `sessionStorage` a risk if the page is ours?"
    Any script that gets onto the page can read it. It is enough to insert data from the database through `innerHTML` once, and a note's title becomes code. Hence `textContent`, no third-party scripts and a short token lifetime.

??? question "Why does `index.html` say `src="/assets/app.js"` and not `src="assets/app.js"`?"
    An address without `/` at the start is counted from the current page. On `/` it would give `/assets/app.js`, but on `/my/4` it would give `/my/assets/app.js`, which does not exist. The test `test_html_links_are_absolute_and_exist` catches exactly this.

## What's next { #next }

**Growth point.** For a week Olena writes notes from the laptop, and everyone is happy. On Friday Dmytro tidies up `schemas.py` and gives the `done` field a name he likes better. The tests are green. And in the evening his mum calls: "Why is everything I've done not done again?" See [chapter 21](21_client.md).

**Official documentation:** [Frontend](https://fastapi.tiangolo.com/tutorial/frontend/) — `app.frontend()`, the fallback page, `check_dir`, a router with a prefix; [CORS](https://fastapi.tiangolo.com/tutorial/cors/) — what an origin is and how to allow another one; [Static files](https://fastapi.tiangolo.com/tutorial/static-files/) — plain files without page addresses; [Simple OAuth2 with Password and Bearer](https://fastapi.tiangolo.com/tutorial/security/simple-oauth2/) — the `POST /token` form; [MDN: sessionStorage](https://developer.mozilla.org/en-US/docs/Web/API/Window/sessionStorage) — how long a tab's box lives.

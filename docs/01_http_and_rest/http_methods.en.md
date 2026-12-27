---
title: "HTTP Methods Explained: PUT vs PATCH and Idempotency"
description: "HTTP methods explained with examples: GET, POST, PUT vs PATCH, DELETE, which methods are idempotent, and how to avoid duplicates when a request is repeated."
---

# HTTP Methods Explained: PUT vs PATCH and Idempotency

**In short.** `GET` reads data, `POST` creates, `PUT` replaces completely, `PATCH` changes a part, `DELETE` removes. `GET`, `PUT` and `DELETE` are idempotent: they can be repeated safely after a failure. A repeated `POST` creates a duplicate unless the server is protected against it.

> **What you will take away from this chapter.** You will know what each HTTP method promises and why these promises decide whether a request can be repeated. You will see in a run how `POST` creates duplicates, while `PUT` and `DELETE` do not. And you will learn to protect even those requests from repeats that the standard does not allow you to repeat.

## Story: two identical notes { #story }

Dmytro and Taras keep working. Now the app can not only read notes but also create them: Taras added an "Add" button that sends `POST /notes`.

Taras is testing the app on the subway. He writes `Купити молоко` ("Buy milk") and presses "Add". The request goes out, but the connection drops and no response comes. The client sees a network error and **repeats** the request. This time a response arrives: `201`.

In the evening Dmytro writes: "There are two identical notes `Купити молоко` on the server. You have a bug in your client, you send everything twice." Taras answers: "I repeat editing (`PUT`) and deleting (`DELETE`) the same way. And there are no duplicates there at all. So the client is right, and the bug is yours."

Both are partly right. To settle it, you need to understand what exactly each method **promises**. You will get the answer [at the end](#solution), and you will reach it on your own.

## Step 1. The idea: the request in the first line of the letter { #idea }

In the [previous chapter](http_anatomy.md#idea) we agreed: an HTTP request is a letter. The first line of the letter says **what to do**. That is the method.

Imagine an assistant who keeps your notes on numbered cards. You talk to them only by letters. Here are four different requests:

1. "Show me what is written on card 1."
2. "Let card 1 say exactly this: `Купити кефір` ("Buy kefir"), with no details."
3. "Throw away card 3."
4. "Add one more card: `Купити молоко`, 2,5 %."

The mail is unreliable. A letter can get lost, or only the reply to it can get lost. You do not know which of the two happened, so you send the letter again.

??? question "Think: which of the four letters can be safely sent twice, and which one will cause a problem?"
    - **Letter 1** changes nothing. Send it ten times and the cards stay the same.
    - **Letter 2** describes what the result should be: "card 1 says this". After the first letter it became so. After the second one it is the same.
    - **Letter 3** also describes a result: "there is no card 3". After the second letter it still does not exist.
    - **Letter 4** is the dangerous one. Each such letter means "one more". Two letters mean two cards.

    In HTTP these four letters are `GET`, `PUT`, `DELETE` and `POST`. You have just discovered the main difference between the methods yourself.

## Step 2. The three promises of a method { #mental-model }

The HTTP standard (RFC 9110) gives each method certain properties. These are **promises**. Browsers, proxies, HTTP libraries and search bots rely on them without asking you. So an endpoint that breaks a promise fails not in your code but in someone else's. There are three properties, from the strictest:

- **Safe.** The client does not ask to change anything, it only reads. So a browser, a search bot or a page prefetch may call such a request at any time.
- **Idempotent.** Repeating the same request leaves the server in the same **state** as one call. The response may be different.
- **Cacheable.** The response can be stored and served again without asking the server.

??? question "Think: is every safe method idempotent? And is every idempotent one safe?"
    Every safe one is, yes. If a request changes nothing, then repeating it changes nothing.

    The reverse is not true. `PUT` and `DELETE` change the state, so they are not safe. But a repeat does not change it **more** than the first call did. So they are idempotent.

Here is how these properties are spread across the methods. One more column is added to the three promises: whether the request has a **body**.

| Method | What it means | Safe | Idempotent | Cacheable | Request body |
|---|---|---|---|---|---|
| `GET` | read a resource | yes | yes | yes | the standard does not define its meaning: do not use |
| `HEAD` | like `GET`, but headers only | yes | yes | yes | — |
| `OPTIONS` | what the resource can do | yes | yes | no | — |
| `POST` | process data: create, start an action | no | **no** | only with explicit freshness headers, in practice no | yes |
| `PUT` | replace a resource **entirely** with what is in the body | no | yes | no | yes |
| `PATCH` | change **part** of a resource (RFC 5789) | no | not guaranteed | no | yes |
| `DELETE` | delete a resource | no | yes | no | its meaning is not defined: do not use |

Let's read the table slowly, row by row:

- **`GET`** is the main method for reading. It is safe, idempotent and cacheable. The standard does not forbid a body in a `GET`, but does not define what it means either. So you cannot rely on it.
- **`HEAD`** is the same `GET`, but the server returns only the headers, without the body. It is handy for checking whether a resource exists and whether it has changed, without downloading it.
- **`OPTIONS`** asks "what can this resource do". It is safe and idempotent, but not cacheable.
- **`POST`** means "process the data": create a resource or start an action. It is neither safe nor idempotent. The standard allows caching its response only with explicit freshness headers, so in practice it is not cached.
- **`PUT`** means "here is the whole new state of the resource". It changes the state, but a repeat gives the same state.
- **`PATCH`** means "change these parts". It is described by a separate standard, RFC 5789. Idempotency is not guaranteed (think about why below).
- **`DELETE`** means delete. It changes the state, but a repeat adds nothing: the resource is just as absent. As with `GET`, a body has no meaning.

??? question "Think: why is `PATCH` "not guaranteed" to be idempotent? Make up a partial change of a resource that must not be repeated."
    It all depends on **what** is written in the body. `{"title": "Купити хліб"}` ("Buy bread") means "become like this", and a repeat changes nothing. But a change like "increase the view counter by 1" means "one more", like `POST`. The `PATCH` standard (RFC 5789) does not forbid such changes, so it does not promise idempotency either.

Now we can write down a rule for a client that did not get a response:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q["the response got lost"] --> A{"method?"}
    A -->|"GET, HEAD"| S["repeat:<br>nothing changes"]
    A -->|"PUT, DELETE"| I["repeat:<br>the state is the same"]
    A -->|"POST, PATCH"| N{"is there protection<br>against repeats?"}
    N -->|"a unique key<br>or Idempotency-Key"| I
    N -->|no| W["a repeat = a second action:<br>a duplicate"]

    class Q step
    class A,N decision
    class S,I success
    class W warning
```

The bottom branch is the most interesting one. By the standard, `POST` must not be repeated. But the server can make its operation safe to repeat **by itself**. You will see exactly how in the answer to the story.

## Step 3. Checking on a real server { #in-practice }

Enough theory. Let's check each promise with a run. The code is [`examples/http_anatomy/methods_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_anatomy/methods_app.py). It is CRUD for notes (create, read, update, delete) over an ordinary dictionary in memory, the same as in [chapter 4 of the notes route](../notes_tutorial/04_crud.md), only `PUT` is added next to `PATCH` so that we can compare them. There is deliberately no database: this way only HTTP is visible.

The example has two input models:

- `NoteCreate` is the **full** state of a note: `title` is required, `done` and `content` have default values (`False` and an empty string). `POST` and `PUT` take it.
- `NoteUpdate` has all fields optional. `PATCH` takes it.

Here are the two key handlers:

```python title="methods_app.py (fragment)"
@app.put("/notes/{note_id}")
def replace_note(note_id: int, note: NoteCreate) -> Note:
    find_note(note_id)
    NOTES[note_id] = {"id": note_id, **note.model_dump()}     # the whole state comes from the body, even skipped fields
    return Note(**NOTES[note_id])


@app.patch("/notes/{note_id}")
def update_note(note_id: int, changes: NoteUpdate) -> Note:
    note = find_note(note_id)
    note.update(changes.model_dump(exclude_unset=True))       # only the fields the client sent
    return Note(**note)
```

Let's read them in plain words:

- `find_note(note_id)`: if there is no such note, answer `404` right away.
- In `PUT` the record is **replaced** entirely: a new dictionary is built from the `id` and everything in the body.
- In `PATCH` the old record is **added to**: `note.update(...)` overwrites only the keys that came in.
- `model_dump(exclude_unset=True)` means "give me only the fields the client really sent". Fields that were not in the JSON do not get here.

The `methods_demo.py` script sends each request twice and shows the server state. First predict the result, then open the answer. In its output, `стан` means "state".

??? question "Think: the client sends `POST /notes` with the same note twice. How many notes will there be on the server?"
    ```text
    POST ×2  → 201 201
      стан:
        {'id': 1, 'title': 'Купити молоко', 'done': False, 'content': '2,5 %'}
        {'id': 2, 'title': 'Купити молоко', 'done': False, 'content': '2,5 %'}
      Location: /notes/3
    ```

    Two identical notes with different `id`s. This is exactly what Dmytro saw. `POST` is not idempotent: every call is a new action.

    Note the `201 Created` and the `Location` header (it is shown for the third note, created by the next request). The server says not only "created" but also **where** the new resource now lives: `/notes/3`.

??? question "Think: note 1 has the text `2,5 %`. The client sends `PUT /notes/1` with the body `{"title": "Купити кефір"}` twice. What happens to the text?"
    ```text
    PUT ×2 /notes/1 {title} →
        {'id': 1, 'title': 'Купити кефір', 'done': False, 'content': ''}
        {'id': 1, 'title': 'Купити кефір', 'done': False, 'content': ''}
    ```

    Both responses are the same: the repeat did not change the state. That is idempotency.

    But `content` became empty. This is not a bug. `PUT` means "here is the **whole** new state of the resource". The client did not send the text, so in the new state the default value applies, an empty string.

??? question "Think: and if we send `PATCH /notes/2` with `{"title": "Купити хліб"}`? Will the text disappear?"
    ```text
    PATCH /notes/2 {title} → {'id': 2, 'title': 'Купити хліб', 'done': False, 'content': '2,5 %'}
    ```

    It will not. `PATCH` changed only `title`, because `model_dump(exclude_unset=True)` returned only the field that was sent. Whoever wants to change one field sends `PATCH`, not `PUT`.

??? question "Think: `DELETE /notes/3` twice. The first time gives `204`. And the second? And does a different response not break idempotency?"
    ```text
    DELETE ×2 /notes/3 → 204 404
      стан:
        {'id': 1, 'title': 'Купити кефір', 'done': False, 'content': ''}
        {'id': 2, 'title': 'Купити хліб', 'done': False, 'content': '2,5 %'}
    ```

    The second time gives `404`: the note is already gone. And no, idempotency is not broken. It promises the same **server state**, not the same response. After the first call and after the second one, note 3 does not exist.

??? question "Think: the client sends `POST /notes` with `{"title": "x", "id": 999, "is_admin": true}`. Will the note get the `id` 999? And what about the `is_admin` field?"
    ```text
    POST з id і is_admin → {'id': 3, 'title': 'x', 'done': False, 'content': ''}
    ```

    No. The `id` and `is_admin` fields were silently dropped (`з id і is_admin` in the output means "with id and is_admin"). The `NoteCreate` model does not have them, and Pydantic ignores unknown fields by default. So the client cannot slip in its own `id` or rights. This attack is called **mass assignment**: the client adds to the request fields that it should not be able to change.

    The silence has a downside too: the client thinks everything was saved. A model with `ConfigDict(extra="forbid")` answers with an error instead of staying silent:

    ```text
    strict  з id         → 422 [(['body', 'id'], 'Extra inputs are not permitted')]
    ```

??? question "Think: `/notes` has a `GET`. What will FastAPI answer to `HEAD /notes`, the same request but for headers only?"
    ```text
    HEAD    /notes → 405 GET
    OPTIONS /notes → 405 GET
    ```

    `405`, and the `allow` header says that only `GET` is allowed here. FastAPI **does not add** `HEAD` to GET routes by itself. Yet RFC 9110 requires supporting `HEAD` everywhere there is a `GET`. If you need `HEAD` (monitoring, link checking), declare it explicitly: `@app.api_route("/notes", methods=["GET", "HEAD"])`.

    Browsers need `OPTIONS` for CORS. `CORSMiddleware` handles it, so you do not have to write a route by hand.

## The answer to the story { #solution }

Let's go back to Dmytro and Taras.

??? question "Think: who is to blame for the two identical notes: the client that repeated a `POST`, or the server?"
    Taras is right that repeating requests after a dropped connection is normal. A mobile network is unreliable, and the client does not know whether its letter arrived. His repeats of `PUT` and `DELETE` really are safe: you saw it in the run.

    But repeating a `POST` **without protection** is not allowed. There are two honest ways out:

    1. **The client does not repeat `POST` automatically.**
    2. **The server makes the operation safe to repeat by itself.** For this it needs a sign by which to recognize "the same" request. It can be a unique field in the database (for example, the user name at registration) or the `Idempotency-Key` header: the client generates a random key once and sends it with every repeat.

    Dmytro should do the second one. Then it does not matter how many times the letter arrives.

??? question "Think: why not simply forbid two notes with the same `title`? Then we already have a unique field."
    Because two notes `Купити молоко` are normal: people buy milk every week. The same text does not mean it is the same **request**. A note has no natural unique field, so we need a separate mark for the request: `Idempotency-Key`.

Here is how it looks in `methods_app.py`. `SEEN_KEYS` is a dictionary "request key → id of the note already created for it":

```python title="methods_app.py (fragment)"
@app.post("/safe-notes", status_code=status.HTTP_201_CREATED)
def create_once(note: NoteCreate, response: Response, idempotency_key: Annotated[str, Header()]) -> Note:
    if idempotency_key in SEEN_KEYS:                          # this letter has come before: return the same note
        return Note(**find_note(SEEN_KEYS[idempotency_key]))
    created = create_note(note, response)
    SEEN_KEYS[idempotency_key] = created.id
    return created
```

Taras sends the same note twice with the same key. Here are the `id`s from the two responses (the second line says "notes on the server: 4"):

```text
Idempotency-Key: 7f3a, POST ×2 → [4, 4]
  нотаток на сервері: 4
```

Both responses are about note 4, and there is no extra fifth one. And if Taras really wants one more note `Купити молоко`, the app will generate a new key. The dictionary here is only for illustration: it disappears on restart and does not see two simultaneous requests. On a real server the keys live in a database with a unique index, or in Redis.

### Later, in the news: collecting again { #scrape-repeat }

In a harder project of the book, News Hub, the server collects news from sites by itself, and there a natural unique sign does exist: the address of a news item. Collecting is `POST /api/scrape`: not idempotent by the standard. But in the database a news item's `url` is unique. Here are two collection runs in a row from [step 3](../tutorials/03_sqlalchemy_alembic/index.md):

```text
{'source': 'snapshot', 'mode': 'async', 'total_time': 0.0, 'news_found': 168, 'news_valid': 168, 'news_saved': 168, 'news_total': 168}
{'source': 'snapshot', 'mode': 'async', 'total_time': 0.0, 'news_found': 168, 'news_valid': 168, 'news_saved': 0, 'news_total': 168}
count: {'count': 168}
```

??? question "Think: what does `news_saved: 0` in the second line mean?"
    The second run found the same 168 news items and saved none. The database cut off the duplicates. The method is not idempotent by the standard, but the operation itself is idempotent in fact. A repeat after a dropped connection will not break anything.

### How each endpoint is protected { #news-hub }

First, the notes. For each endpoint you can see what the method promises and how the server insures itself against repeats:

| Notes endpoint | Method | What protects it from a repeat |
|---|---|---|
| `GET /notes`, `/notes/{note_id}` | safe | — |
| `POST /notes` | not idempotent | nothing: a repeat is a second note; the protection is `Idempotency-Key` |
| `POST /users` ([chapter 15](../notes_tutorial/15_auth.md)) | not idempotent | the same name a second time → `409 Conflict` |
| `PATCH /notes/{note_id}` | partial | `model_dump(exclude_unset=True)` |
| `DELETE /notes/{note_id}` | idempotent | `204`, then `404` |

Look at `POST /users`. Here a duplicate is not silently dropped but gives `409 Conflict`: a person chose the name on purpose, and they should know that it is already taken. What `409` means and how it differs from other codes is in the next chapter.

The same approach is used all over the News Hub API:

| Endpoint | Method | What protects it from a repeat |
|---|---|---|
| `GET /api/news`, `/api/news/{id}` | safe | — |
| `POST /api/scrape` | not idempotent by the standard | a unique `url` in the database: collecting again creates no duplicates |
| `POST /api/news` | not idempotent | the same `url` a second time → `409 Conflict` |
| `PATCH /api/news/{id}` | partial | `model_dump(exclude_unset=True)` |
| `DELETE /api/news/{id}` | idempotent | `204`, then `404` |

`POST /api/news` answers a duplicate the same way `POST /users` does: `409 Conflict`, because the client created the news item on purpose.

## Step 4. Endpoint design { #design }

Now you know what each method promises. From this follows a simple way to design addresses: **the method is the verb, the path is the noun**. The verb is already in the first line of the letter, so the address does not need it. One resource usually needs just two addresses: the collection and the item.

| Request | What it does | Success |
|---|---|---|
| `GET /notes?skip=&limit=` | list; filters and pagination go in the query string | `200` |
| `POST /notes` | create; the body is the full state without `id` | `201` + `Location` |
| `GET /notes/{note_id}` | one resource | `200`, none: `404` |
| `PUT /notes/{note_id}` | replace entirely | `200` (or `204`) |
| `PATCH /notes/{note_id}` | change the fields that were sent | `200` |
| `DELETE /notes/{note_id}` | delete | `204`, none: `404` |

??? question "Think: how would you declare an action "pin a note" or "mark all as done"? It is not creating, not reading and not deleting."
    An action that does not fit into CRUD is a `POST` to a separate address: `POST /notes/{note_id}/pin`, `POST /notes/complete-all`. In the news, collecting will be such an action: `POST /api/scrape`.

    Why not `GET`? Because the action changes the state, and `GET` promises to change nothing. You will see what this threatens in the first trap below.

## Traps { #mistakes }

Every trap here is a broken promise of a method. Try to predict the consequence.

### Case 1: deleting through a link { #get-delete }

Someone made a "convenient" endpoint `GET /notes/1/delete`, to delete just by following a link.

??? question "Think: who else, apart from the user, can "click" this link?"
    Anyone who believes that `GET` is safe:

    - a search bot that walks through all the links;
    - a browser that loads pages in advance;
    - someone else's site with an `<img src=...>` tag pointing to this address. The victim's browser sends the request by itself, together with their cookies.

    **Rule:** change the state only through `POST`, `PUT`, `PATCH`, `DELETE`.

### Case 2: a field that became `null` "by itself" { #lost-field }

The `PATCH` endpoint is written like this: `note.update(changes.model_dump())`. Without `exclude_unset`.

??? question "Think: the client sent only `{"title": "Купити хліб"}`. What happens to `content`?"
    `model_dump()` without `exclude_unset` returns **all** the fields of the model. Those the client did not send get their default values, which in `NoteUpdate` is `None`. So `content` and `done` are wiped out, as in the `PUT` above, and with a value that a note cannot even have.

    The opposite mistake is a `PUT` with a model where all fields are optional. Then `PUT` behaves like `PATCH`, and the client does not know what happens to the skipped fields.

    **Rule:** `PUT` takes a full model; `PATCH` takes a model with optional fields + `model_dump(exclude_unset=True)`.

### Case 3: a body in a `GET` { #get-body }

A client sends list filters in the body of a `GET` request, because "it is easier to pass many parameters that way".

??? question "Think: what will a proxy or a cache that stores `GET` responses do with such a body?"
    The standard does not define what a body in `GET` or `DELETE` means. So proxies and clients may throw it away, and a cache does not take it into account. Two different filters in the body may get the same stored response.

    **Rule:** the parameters of `GET` and `DELETE` go in the path and the query string.

### Case 4: an in-memory database that "loses the table" { #memory-db }

This trap is not about HTTP. But CRUD examples from documentation and chats often fall into it. The example takes an in-memory SQLite (`sqlite:///:memory:`), creates a table at startup, and the endpoints are declared as ordinary `def`.

??? question "Think: the table was created at startup. What does a client get for three `POST`s in a row?"
    Checked on uvicorn: three `POST`s in a row give `500 500 500`, and the log says `sqlite3.OperationalError: no such table: notes`.

    The reason is threads. FastAPI runs `def` endpoints in different threads of a pool. And for `:memory:` SQLAlchemy keeps a separate connection for each thread. A separate connection to `:memory:` is a separate, empty database. The table exists only in the database where it was created.

    **Rule:** for an in-memory database use `poolclass=StaticPool`, or just a SQLite file.

### All the traps together { #mistakes-summary }

Here are these cases, plus one more (repeating a `POST` without protection, from the answer to the story), in one table:

| Mistake | Consequence | The right way |
|---|---|---|
| changing state through `GET` (`GET /notes/1/delete`) | a bot, a prefetch or an `<img src=...>` on someone else's site deletes data | change only with `POST`/`PUT`/`PATCH`/`DELETE` |
| `PUT` with a model where all fields are optional | `PUT` behaves like `PATCH`, the client does not know what happens to skipped fields | `PUT`: a full model; `PATCH`: a model with `None` + `exclude_unset=True` |
| `PATCH` via `model_dump()` without `exclude_unset` | fields that were not sent are overwritten with default values | `model_dump(exclude_unset=True)` |
| repeating a `POST` without protection | duplicate notes, orders, payments | a unique key in the database (`409`) or the `Idempotency-Key` header |
| a body in `GET` or `DELETE` | proxies and clients throw it away, a cache ignores it | parameters go in the path and the query string |
| `sqlite:///:memory:` in an example with `def` endpoints | `500 no such table`: each thread of the FastAPI pool gets its own empty database | `poolclass=StaticPool` for an in-memory database, or a SQLite file |

## Debugging { #debugging }

When something goes wrong, the symptom usually tells you which promise of a method was broken:

- `405` + the `allow` header: the path is right, the method is not. `allow` lists which methods exist.
- Duplicates in the database: look for a `POST` without a unique key and a client with automatic retries (HTTP libraries, queues, a mobile network).
- A field became `null` "by itself" after an update: a `PUT` with an incomplete body or a `PATCH` without `exclude_unset`.

## Security { #security }

The promises of methods are also part of the protection:

- **`GET` must be literally safe.** Any action through `GET` is a ready-made CSRF attack (a request forged from someone else's site): a link or a picture is enough, and the victim's browser sends the request together with their cookies.
- **Separate models for input and output.** The input model has no `id`, `role` or `is_admin`, so the client cannot set them. The output model (`response_model`) has no password hashes or internal fields.
- **`extra="forbid"`** where silently ignoring a field is a risk. Otherwise the client thinks it has changed the rights, while in fact nothing happened.
- **Idempotency also protects against a replay.** Someone intercepted a `POST` and sent it again. Without an idempotency key, the action runs a second time.

## Summary { #summary }

1. **A method is a promise** that browsers, proxies and HTTP libraries rely on: safe, idempotent, cacheable.
2. **Idempotency is about the server state, not about the response.** A second `DELETE` gives `404`, and that is normal.
3. **`PUT` replaces a resource entirely, `PATCH` partially.** A field skipped in a `PUT` becomes empty.
4. **A `POST` can be made safe to repeat** with a unique key in the database or the `Idempotency-Key` header.

## Check yourself { #questions }

1. How does a safe method differ from an idempotent one? Name a method that is idempotent but not safe.
2. A second `DELETE` returns `404`. Does that break idempotency?
3. The client sent `PUT /notes/1` with `{"title": "Купити кефір"}`. What happens to `content`? And with `PATCH`?
4. How do you make a repeated `POST /notes` safe for the data? Why is a unique `title` not suitable for this?
5. What will FastAPI return to a `HEAD` on a GET route, and how can you change that?

??? success "Answers"

    1. A safe method changes nothing. An idempotent one may change things, but a repeat does not change the state more than one call does. `PUT` and `DELETE` are idempotent but not safe.
    2. No. Idempotency is about the server state (the resource is gone), not about an identical response.
    3. With `PUT`, an empty string (the default value), because `PUT` replaces the whole state. With `PATCH` and `exclude_unset=True` the text stays as it was.
    4. The `Idempotency-Key` header: the server remembers the key and returns the same note on a repeat. A unique `title` is not suitable: two identical notes are legitimate. Where there is a natural unique key (a user name, or in News Hub the `url` of a news item), a unique index in the database is enough.
    5. `405 Method Not Allowed`. To change it, declare the route explicitly with `@app.api_route` and `methods=["GET", "HEAD"]`.

## Reference { #reference }

### Methods and their properties { #methods-table }

| Method | What it means | Safe | Idempotent | Cacheable | Request body |
|---|---|---|---|---|---|
| `GET` | read a resource | yes | yes | yes | the standard does not define its meaning: do not use |
| `HEAD` | like `GET`, but headers only | yes | yes | yes | — |
| `OPTIONS` | what the resource can do | yes | yes | no | — |
| `POST` | process data: create, start an action | no | **no** | only with explicit freshness headers, in practice no | yes |
| `PUT` | replace a resource **entirely** with what is in the body | no | yes | no | yes |
| `PATCH` | change **part** of a resource (RFC 5789) | no | not guaranteed | no | yes |
| `DELETE` | delete a resource | no | yes | no | its meaning is not defined: do not use |

### Common mistakes { #mistakes-table }

| Mistake | Consequence | The right way |
|---|---|---|
| changing state through `GET` (`GET /notes/1/delete`) | a bot, a prefetch or an `<img src=...>` on someone else's site deletes data | change only with `POST`/`PUT`/`PATCH`/`DELETE` |
| `PUT` with a model where all fields are optional | `PUT` behaves like `PATCH`, the client does not know what happens to skipped fields | `PUT`: a full model; `PATCH`: a model with `None` + `exclude_unset=True` |
| `PATCH` via `model_dump()` without `exclude_unset` | fields that were not sent are overwritten with default values | `model_dump(exclude_unset=True)` |
| repeating a `POST` without protection | duplicate notes, orders, payments | a unique key in the database (`409`) or the `Idempotency-Key` header |
| a body in `GET` or `DELETE` | proxies and clients throw it away, a cache ignores it | parameters go in the path and the query string |
| `sqlite:///:memory:` in an example with `def` endpoints | `500 no such table`: each thread of the FastAPI pool gets its own empty database | `poolclass=StaticPool` for an in-memory database, or a SQLite file |

### Methods and protection against repeats: notes and News Hub { #news-hub-table }

| Notes endpoint | Method | What protects it from a repeat |
|---|---|---|
| `GET /notes`, `/notes/{note_id}` | safe | — |
| `POST /notes` | not idempotent | nothing: a repeat is a second note; the protection is `Idempotency-Key` |
| `POST /users` ([chapter 15](../notes_tutorial/15_auth.md)) | not idempotent | the same name a second time → `409 Conflict` |
| `PATCH /notes/{note_id}` | partial | `model_dump(exclude_unset=True)` |
| `DELETE /notes/{note_id}` | idempotent | `204`, then `404` |

| Endpoint | Method | What protects it from a repeat |
|---|---|---|
| `GET /api/news`, `/api/news/{id}` | safe | — |
| `POST /api/scrape` | not idempotent by the standard | a unique `url` in the database: collecting again creates no duplicates |
| `POST /api/news` | not idempotent | the same `url` a second time → `409 Conflict` |
| `PATCH /api/news/{id}` | partial | `model_dump(exclude_unset=True)` |
| `DELETE /api/news/{id}` | idempotent | `204`, then `404` |

The output of `methods_demo.py` was obtained on 2026-12-24 with FastAPI 0.168.4 and Pydantic 2.14.4.

## What's next { #next }

In the examples of this chapter the server answered `201`, `204`, `404`, `405`, `422`. It is by this number that a client decides what to do next. So the next question is **what each code means and which one to choose**: [HTTP Status Codes for REST APIs: List and When to Use](status_codes.md). How FastAPI checks parameters and the body: [FastAPI Path vs Query Parameters, with Examples](../03_fastapi_core/path_and_query.md) and [FastAPI Request Body: Pydantic BaseModel and 422 Errors](../03_fastapi_core/request_body.md).

**Sources:** [RFC 9110 — HTTP Semantics, §9 Methods](https://www.rfc-editor.org/rfc/rfc9110#name-methods); [RFC 5789 — PATCH](https://www.rfc-editor.org/rfc/rfc5789); FastAPI: [Body: Updates](https://fastapi.tiangolo.com/tutorial/body-updates/), [Response Status Code](https://fastapi.tiangolo.com/tutorial/response-status-code/); [Pydantic — Extra data](https://docs.pydantic.dev/latest/concepts/models/#extra-data); [SQLAlchemy — Using a Memory Database in Multiple Threads](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html#using-a-memory-database-in-multiple-threads); [MDN — HTTP request methods](https://developer.mozilla.org/en-US/docs/Web/HTTP/Methods).

---
title: "Pydantic HttpUrl, EmailStr and datetime with Timezone"
description: "How to validate a URL, an email and a date in Pydantic: HttpUrl to str, EmailStr, AwareDatetime with a timezone, saving to a database and the SQLite trap."
---

# Pydantic HttpUrl, EmailStr and datetime with Timezone

**In short.** There is `HttpUrl` for an address, `EmailStr` for an email and `AwareDatetime` for a moment with a timezone. `HttpUrl` returns an object, not a string, so write `str(url)` to the database. These types check only the format: they do not know whether the address is safe or the mailbox exists.

> **What you will take away from this chapter.** You will know that a URL, an email and a moment in time are not just strings, and which Pydantic types check their structure. You will see in real runs that `HttpUrl` is not a `str`, why it does not compare equal to a string and does not go into a database, and how SQLite loses the time zone. And you will know what these types do **not** protect you from.

## Story: an address that stopped being a string { #story }

Olena keeps recipes in her notes and asks for a field for a link: "so that I can tap it and open it". Dmytro adds a `link` field to the note, at first an ordinary `str`. A week later anything at all is in there: `"посилання потім"` ("link later"), `"ftp://old.example"`, an empty string.

Dmytro decides to tidy up and changes the field type to `HttpUrl`: "only real http and https addresses". The check works. But within a day three things break:

1. Saving to the database fails with a `ProgrammingError`.
2. The check `if note.link == "https://example.com/"` never fires again, even for that very address.
3. Taras sends `https://Example.COM`, and the database gets `https://example.com/`: "you are changing my data!"

And while he was at it, Dmytro also changed `created_at` to `AwareDatetime`: "only times with a zone". In production with PostgreSQL everything works, but the tests on SQLite give a `500`.

Why did changing a type break code that did nothing with the type? You will get the answer [at the end](#solution), and you will work your way to it yourself.

## Step 1. The idea: a card instead of handwriting { #idea }

Imagine an address written by hand on an envelope: "5 Shevchenka Street, Kyiv". It is just a string. Whether the address is correct, which part is the city and which is the street, you have to guess.

Now imagine that the post office has copied this address onto a **card with fields**: city "Kyiv", street "Shevchenka", house "5". A card is convenient: you see the city at once, and the post office has also written it in a standard form. But a card is no longer a string. You cannot simply "compare" it with the writing on another envelope. And you cannot paste it into a form that has a single "address" line: first you have to write it out as a string again.

Time is even more interesting. "Let us meet at 12:00": 12:00 where? In Kyiv and in London these are different moments. Without a time zone "12:00" is not a moment, only what a clock somewhere shows.

??? question "Think: if Pydantic turns the string `"https://Example.COM"` into a "card" with fields, what does that mean for code that later compares the address with a string or writes it to a database?"
    The code no longer gets a string, it gets an object. A comparison with a string gives `False`, and the database driver will not know what to do with this object. Before comparing and writing, the card has to be turned into a string again: `str(url)`. This is exactly what broke in the story.

## Step 2. A mental model: what each type accepts and returns { #mental-model }

A URL, an email and a moment in time arrive as strings, but they are not strings. A URL has a scheme, a host, a port; an email has a domain that can be checked; a time without a time zone is not a moment but "12:00 somewhere". Pydantic has types for this that check the format and give a structured object. That object is no longer a string. It does not compare equal to a string and does not go into `json.dumps` or an SQLite column. And a database may store a time with a zone without the zone.

A few words you will need:

- **Scheme** is the beginning of an address up to `://`: `http`, `https`, `ftp`, `file`.
- **Host** is the name of the server: `www.recipes.example`. **Port** is the number of the "door" on the server: for `https` it is 443 by default.
- **An aware datetime** is a time with a time zone: `12:00+02:00`. **A naive datetime** has no zone: just `12:00`.
- **Unix time** is the number of seconds since 1 January 1970 in UTC. UTC is the world time with no offset.

Here are the six types this chapter is about:

| Type | Accepts | Returns | In the JSON Schema |
|---|---|---|---|
| `HttpUrl` | only `http`/`https`, with a host; up to 2083 characters | an `HttpUrl` object (not a `str`): `.scheme`, `.host`, `.port`, `.path`, `.query` | `string`, `format: uri` |
| `AnyUrl` | any scheme: `ftp`, `file`, `redis`… | an `AnyUrl` object | `string`, `format: uri` |
| `EmailStr` | an address that the `email-validator` library lets through | `str`, with the domain in lower case | `string`, `format: email` |
| `datetime` | ISO 8601 with or without a zone, Unix time | `datetime`, aware or naive, as it came | `string`, `format: date-time` |
| `AwareDatetime` | only with a zone (`Z`, `+02:00`) or Unix time | aware `datetime` | the same |
| `NaiveDatetime` | only without a zone | naive `datetime` | the same |

Let us read the table by columns:

- **"Accepts"** is what passes the check at the input. `HttpUrl` is stricter than `AnyUrl`: only two schemes. `AwareDatetime` is stricter than `datetime`: only with a zone.
- **"Returns"** is what ends up in the model field. Note that `HttpUrl` returns an **object**, while `EmailStr` returns an ordinary **string**.
- **"In the JSON Schema"** is how the type is described in `/docs`. `format` is a hint for the client about what kind of string it is: a URL, an email, a date.

ISO 8601 is the international format of date and time: `2026-11-11T12:00:00+02:00`.

`EmailStr` needs a separate package: `pip install "pydantic[email]"` (or `email-validator`).

## Step 3. `HttpUrl` and `AnyUrl` { #url }

The example is [`examples/pydantic_v2/types_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/types_demo.py). The script checks eight strings with both types through `TypeAdapter`, a "model without a model" that checks a single type:

```python title="types_demo.py (fragment)"
for value in ("https://Example.COM", "https://example.com/a b?q=1#top", "http://127.0.0.1:8080/admin",
              "http://user:pass@example.com", "ftp://example.com/file", "file:///etc/passwd", "not-a-valid-url",
              "https://пример.укр/"):
    print(f"   {value!r:36} HttpUrl: {check(HttpUrl, value)}")
    print(f"   {'':36} AnyUrl:  {check(AnyUrl, value)}")
```

??? question "Think: which of the eight addresses will pass `HttpUrl`? Will it let through `http://127.0.0.1:8080/admin`, an address "on this very server"? And `file:///etc/passwd`?"
    ```text
    --- 1. HttpUrl і AnyUrl
       'https://Example.COM'                HttpUrl: https://example.com/                   (HttpUrl)
                                            AnyUrl:  https://example.com/                   (AnyUrl)
       'https://example.com/a b?q=1#top'    HttpUrl: https://example.com/a%20b?q=1#top      (HttpUrl)
                                            AnyUrl:  https://example.com/a%20b?q=1#top      (AnyUrl)
       'http://127.0.0.1:8080/admin'        HttpUrl: http://127.0.0.1:8080/admin            (HttpUrl)
                                            AnyUrl:  http://127.0.0.1:8080/admin            (AnyUrl)
       'http://user:pass@example.com'       HttpUrl: http://user:pass@example.com/          (HttpUrl)
                                            AnyUrl:  http://user:pass@example.com/          (AnyUrl)
       'ftp://example.com/file'             HttpUrl: ✗ url_scheme: URL scheme should be 'http' or 'https'
                                            AnyUrl:  ftp://example.com/file                 (AnyUrl)
       'file:///etc/passwd'                 HttpUrl: ✗ url_scheme: URL scheme should be 'http' or 'https'
                                            AnyUrl:  file:///etc/passwd                     (AnyUrl)
       'not-a-valid-url'                    HttpUrl: ✗ url_parsing: Input should be a valid URL, relative URL without a base
                                            AnyUrl:  ✗ url_parsing: Input should be a valid URL, relative URL without a base
       'https://пример.укр/'                HttpUrl: https://xn--e1afmkfd.xn--j1amh/        (HttpUrl)
                                            AnyUrl:  https://xn--e1afmkfd.xn--j1amh/        (AnyUrl)
    ```

    `HttpUrl` rejected only `ftp`, `file` and the string without a scheme. `127.0.0.1` (the address of the server itself) and the address with a login and a password passed.

**The address was normalized**: the host in lower case, a `/` after the host, a space → `%20`, a Cyrillic domain → punycode. `str(url)` may not match what the client sent. This matters if the address is a uniqueness key in the database: `https://Example.COM` and `https://example.com/` become the same, and that is good. But you have to compare addresses that are already normalized.

**Normalization** means bringing an address to one standard form, so that equal addresses are also written equally. **Punycode** is a way of writing a domain with non-Latin letters using Latin letters only: `пример.укр` (a Cyrillic domain, "example" under `.укр`) → `xn--e1afmkfd.xn--j1amh`. This is how the domain travels over the network.

**`HttpUrl` checks the format, not safety.** `http://127.0.0.1:8080/admin` and `user:pass@` passed. If the server itself downloads an address that came from a client, `HttpUrl` does not protect against SSRF: you need to check the host and the IP after DNS (in the bigger project, News Hub, `safe_fetch.py` does this, [step 8](../tutorials/08_security/index.md)). `AnyUrl` also lets `file://` through, so it is not suitable for addresses from users.

**SSRF** (server-side request forgery) is an attack in which an attacker makes the server call an address that the attacker cannot reach: an internal admin panel, a database or the cloud metadata service.

## Step 4. What `HttpUrl` returns { #url-object }

Now let us look at what is in the field after the check. The script validates the address `https://www.recipes.example/soups/borsch.html?utm=1` and prints its parts.

??? question "Think: `isinstance(url, str)`: `True` or `False`? And what will `url == 'https://www.recipes.example/soups/borsch.html?utm=1'` give, a comparison with **the very same** string?"
    ```text
    --- 2. що всередині HttpUrl
       isinstance(url, str)=False scheme=https host=www.recipes.example port=443 path=/soups/borsch.html query=utm=1
       url == 'https://www.recipes.example/soups/borsch.html?utm=1': False | str(url) == ...: True
    ```

    (The heading says "what is inside HttpUrl".)

    It is not a string. And it is not even equal to the same string. But `str(url)` is.

- **It is not a string.** In Pydantic 2.0–2.9 it was `pydantic_core.Url`, since 2.10 it is the class `pydantic.networks.HttpUrl`. In Pydantic 1 `HttpUrl` was a subclass of `str`, so migrated code that did `url.startswith(...)` breaks.
- **The parts of the address are ready attributes**: `url.host`, `url.port` (443 for https, even if not given). So in your own checks compare `url.host`, not the string.
- **`url == "https://..."` is always `False`**, even for the same address. Compare `str(url)`.

## Step 5. Serialization and the database { #serialize }

**Serialization** means turning an object into something that can be stored or sent: a JSON string, a string for a database. The `NoteLink` model has one field, `link: HttpUrl`. The script packs it in different ways, and then tries to write the address into an SQLite table:

```python title="types_demo.py (fragment)"
class NoteRow(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    link: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
```

The `created_at` column is declared "with a time zone": `DateTime(timezone=True)`. The script writes `2026-11-11T12:00:00+02:00` into it and reads it back.

??? question "Think: will `json.dumps(note.model_dump())` work? And `NoteRow(link=note.link)` into the database? And what comes back from SQLite in `created_at`?"
    ```text
    --- 3. серіалізація
       model_dump(): {'link': HttpUrl('https://example.com/')}
       model_dump(mode='json'): {'link': 'https://example.com/'}
       json.dumps(model_dump()): Object of type HttpUrl is not JSON serializable
       json.dumps(..., default=str): {"link": "https://example.com/"}
    --- 4. у базу
       link=note.link: ProgrammingError (sqlite3.ProgrammingError) Error binding parameter 1: type 'HttpUrl' is not supported
       link=str(note.link): 'https://example.com/'; created_at з SQLite: datetime.datetime(2026, 11, 11, 12, 0)
    ```

    (The headings say "serialization" and "into the database"; `з SQLite` means "from SQLite".)

    `json.dumps` and the database both fail on the `HttpUrl` object. And the time came back **without** `+02:00`, although the column is "with a zone".

`default=str` in `json.dumps` means "if you do not know how to write an object, take `str(object)`". It works, but it is easy to forget. Here is where the address goes and how to hand it over:

| Where | How |
|---|---|
| a FastAPI response | nothing to do, FastAPI converts it itself |
| a dictionary for JSON (Redis, a queue) | `model_dump(mode="json")` or `model_dump_json()` |
| a database column | `str(url)`: the driver does not know the type `HttpUrl` |
| code that expects a string (`httpx.get`, logging) | `str(url)` |

A **database driver** is the library that passes values from Python to the database. It knows strings, numbers, dates, but not `HttpUrl`.

**SQLite loses the time zone.** `DateTime(timezone=True)` in SQLite stores a string without a zone. You wrote `12:00+02:00`, you read a naive `12:00`, and nobody knows any more whether that is 12:00 in Kyiv or in UTC. PostgreSQL (`timestamptz`) stores the moment and returns an aware `datetime`: `asyncpg` in UTC, `psycopg` in the time zone of the session.

## The answer to the story: the first three breakages { #solution }

Let us return to Dmytro. The fourth breakage, the `500` on SQLite, we will sort out in [step 8](#aware-response), when we get to time.

??? question "Think: why did changing the type to `HttpUrl` break the database and the comparison, and "change the data" of Taras?"
    There is one reason: `HttpUrl` returns **not a string** but a normalized "card" object.

    1. **The database.** The SQLite driver does not know the type `HttpUrl`, hence `ProgrammingError`. The fix: `NoteRow(link=str(note.link))`.
    2. **The comparison.** An `HttpUrl` object is not equal to any string. The fix: `str(note.link) == "https://example.com/"`, or better, compare the parts: `note.link.host == "example.com"`.
    3. **The "changed" data.** This is normalization: `https://Example.COM` and `https://example.com/` are one and the same address. It is a change for the better: one address will no longer sit in the database as two different records. But both in the code and in the database you have to compare normalized addresses.

So the note model keeps `link: HttpUrl`, and `str(note.link)` goes into the database row.

## Step 6. `EmailStr` { #email }

An email has its own structure: the part before `@` and the domain after it. `EmailStr` checks it with the `email-validator` library. The script tries five addresses.

??? question "Think: what happens to `Olena@Example.COM`? And will the Cyrillic address `олена@приклад.укр` pass?"
    ```text
    --- 5. EmailStr
       'Olena@Example.COM'      Olena@example.com                      (str)
       'olena@localhost'        ✗ value_error: value is not a valid email address: The part after the @-sig
       'not-an-email'           ✗ value_error: value is not a valid email address: An email address must ha
       'olena.@example.com'     ✗ value_error: value is not a valid email address: An email address cannot 
       'олена@приклад.укр'      олена@приклад.укр                      (str)
    ```

    The domain became lower case, but `Olena` did not. The Cyrillic address passed (it reads "olena@example.ukr"). The script cuts the messages to 60 characters.

- It returns an ordinary `str`, unlike `HttpUrl`.
- **The domain is in lower case, and the part before `@` stays as it was.** For unique users this is not enough: `Olena@example.com` and `olena@example.com` are different strings. Usually an email is stored entirely in lower case and compared the same way.
- `localhost` and other special-use domains are rejected. Cyrillic addresses are accepted.
- The error type is the general `value_error`, not a separate code.
- `EmailStr` checks the format, not that the mailbox exists. Only a confirmation letter checks that.

## Step 7. `datetime`, `AwareDatetime`, `NaiveDatetime` { #datetime }

Now time. The script checks four values with three types: a time with the zone `+02:00`, a time with `Z` (UTC), a time without a zone and the Unix time `1700000000`.

??? question "Think: `"2026-11-11T12:00:00"` has no zone. What will each of the three types do with it? And with the Unix time?"
    ```text
    --- 6. datetime, AwareDatetime, NaiveDatetime
       '2026-11-11T12:00:00+02:00'  datetime: 2026-11-11 12:00:00+02:00              (datetime)
                                    Aware:    2026-11-11 12:00:00+02:00              (datetime)
                                    Naive:    ✗ timezone_naive: Input should not have timezone info
       '2026-11-11T12:00:00Z'       datetime: 2026-11-11 12:00:00+00:00              (datetime)
                                    Aware:    2026-11-11 12:00:00+00:00              (datetime)
                                    Naive:    ✗ timezone_naive: Input should not have timezone info
       '2026-11-11T12:00:00'        datetime: 2026-11-11 12:00:00                    (datetime)
                                    Aware:    ✗ timezone_aware: Input should have timezone info
                                    Naive:    2026-11-11 12:00:00                    (datetime)
       1700000000                   datetime: 2023-11-14 22:13:20+00:00              (datetime)
                                    Aware:    2023-11-14 22:13:20+00:00              (datetime)
                                    Naive:    ✗ timezone_naive: Input should not have timezone info
    ```

    A plain `datetime` accepted everything. `AwareDatetime` rejected the time without a zone, `NaiveDatetime` rejected everything with a zone. Unix time is always in UTC, so it is "aware".

- **`datetime` accepts both variants**, and aware and naive values get mixed in the code. Comparing them gives `TypeError: can't compare offset-naive and offset-aware datetimes`.
- **`AwareDatetime` at the input** makes the client state the zone. Unix time is always UTC, so it passes.
- The zone is kept as it arrived (`+02:00`). Before writing and comparing it is handy to convert to UTC: `value.astimezone(timezone.utc)`.

Let us check the first point:

```python
from datetime import datetime

aware = datetime.fromisoformat("2026-11-11T12:00:00+02:00")
naive = datetime.fromisoformat("2026-11-11T12:00:00")
try:
    print(aware < naive)
except TypeError as exc:
    print("TypeError:", exc)
```

```text
TypeError: can't compare offset-naive and offset-aware datetimes
```

Python refuses to compare them: it does not know in which zone the "naive" 12:00 is.

## Step 8. `AwareDatetime` in a response, SQLite in the database { #aware-response }

Now the fourth breakage from the story. The script makes a FastAPI route whose response model has `created_at: AwareDatetime`, and reads the data from SQLite.

??? question "Think: you already know that SQLite returns a time without a zone. What will the client get?"
    ```text
    --- 7. AwareDatetime у відповіді, а в базі SQLite
       500 Internal Server Error
       OpenAPI: {'type': 'string', 'maxLength': 2083, 'minLength': 1, 'format': 'uri', 'title': 'Link'} {'type': 'string', 'format': 'date-time', 'title': 'Created At'}
    ```

    (The heading says "AwareDatetime in the response, SQLite in the database".)

    A `500`. The second line is how these fields look in the OpenAPI schema: `HttpUrl` has length limits and `format: uri`, and the time has `format: date-time`. The schema says nothing about the zone.

A response model with `created_at: AwareDatetime` got a naive `datetime` from SQLite → `ResponseValidationError` → `500`. On PostgreSQL the same code works. So if the tests run on SQLite and production runs on PostgreSQL, people write `created_at: datetime` in the response model: such a response works with both.

This is also the answer to Dmytro's fourth breakage. The error is in the **response**, not in the request, which is why it is a `500` and not a `422`. There are two fixes: `datetime` in the response model, or tests on the same database as production.

## Later, in the news project { #news-hub }

In News Hub, the bigger project of the book, the address is the main field: every news item has a link, and the server downloads pages itself. Here is where each type works in News Hub and how:

| Type | Where | How |
|---|---|---|
| `HttpUrl` | `NewsItem.url` ([step 2](../tutorials/02_typing_pydantic/index.md)), `ScrapeRequest.pages` | validators check `url.host`; into the database goes `str(item.url)` in `repository.py` |
| `DateTime(timezone=True)` | `scraped_at`, `analyzed_at`, `created_at` in `tables.py` ([step 3](../tutorials/03_sqlalchemy_alembic/index.md)) | PostgreSQL `timestamptz`; the database sets the value (`server_default=func.now()`) |
| `datetime` in a response | `NewsOut.scraped_at` | accepts both aware (PostgreSQL) and naive (SQLite in tests) |
| `str` + `max_length` for a source address | `SourceCreate.url` ([step 8](../tutorials/08_security/index.md)) | the check is in `safe_fetch.py`: scheme, host, private IPs after DNS |

Look at the last row. News Hub accepts the address of a source that the server **will download itself** as a `str` and checks it separately. `HttpUrl` here would give a false sense of security.

## Traps { #mistakes }

Every trap here is a type that someone expected more from than it gives. Try to predict the result.

### Case 1: `HttpUrl` as protection { #ssrf }

A service downloads a picture from an address given by a user. The developer thinks: "the field is `HttpUrl`, so the address is safe".

??? question "Think: which addresses from step 3 will pass although they must not be downloaded?"
    `http://127.0.0.1:8080/admin` is the admin panel on the server itself. `http://169.254.169.254/` will pass in the same way: the cloud metadata service, where access keys live. `HttpUrl` checks the format, not where the address leads.

    **Rule:** for addresses the server downloads itself, check the host and the IP after DNS, as `safe_fetch.py` does in News Hub.

### Case 2: `AnyUrl` for a link from a user { #anyurl }

The field "link to your website" is declared as `AnyUrl`, "so as not to restrict anyone".

??? question "Think: what besides websites will `AnyUrl` let through?"
    `file:///etc/passwd`, a local file of the server, and `ftp://`. If something later opens this link, it is a road to reading the server's files.

    **Rule:** for addresses from users use `HttpUrl` + a host check.

### Case 3: two accounts for one mailbox { #email-case }

User uniqueness is checked by the field `email: EmailStr`.

??? question "Think: a user signs up as `Olena@example.com`, and then as `olena@example.com`. How many accounts will there be?"
    Two. `EmailStr` puts only the domain into lower case, and `Olena` stays as it was. For the database these are different strings.

    **Rule:** store the whole email in lower case and compare it the same way.

### Case 4: `EmailStr` without the package { #email-validator }

A developer declared a model with `email: EmailStr` but did not install `email-validator`.

??? question "Think: when exactly will the error appear: on the first request with an email, or earlier?"
    Earlier, when the model is declared, that is, already when the module is imported:

    ```text
    ImportError: email-validator is not installed, run `pip install 'pydantic[email]'`
    ```

    Verified on Pydantic 2.14.4 without the `email-validator` package.

    **Rule:** `pip install "pydantic[email]"`.

### All the traps together { #mistakes-summary }

Here are these cases, plus the traps from the steps above, in one table:

| Mistake | Consequence | The right way |
|---|---|---|
| `HttpUrl` into a database column | `ProgrammingError: type 'HttpUrl' is not supported` | `str(url)` |
| `url == "https://..."` | always `False` | `str(url) == ...` |
| `url.startswith(...)` after migrating from Pydantic 1 | `AttributeError` | `str(url).startswith(...)` or `url.scheme`/`url.host` |
| `json.dumps(model.model_dump())` | `TypeError` on `HttpUrl`, `datetime` | `model_dump(mode="json")` |
| `HttpUrl` as protection against SSRF | `http://127.0.0.1/admin`, `http://169.254.169.254/` pass | check the host and the IP after DNS |
| `AnyUrl` for addresses from users | `file:///etc/passwd` passes | `HttpUrl` + a host check |
| `EmailStr` without `email-validator` | `ImportError` when the model is declared | `pip install "pydantic[email]"` |
| email as a uniqueness key without normalization | two accounts, `Olena@…` and `olena@…` | store in lower case |
| `AwareDatetime` in a response model with SQLite | `500` | `datetime` in the response, or tests on PostgreSQL |
| `datetime` at the input for the time of events | "12:00" without a zone is treated as server time | `AwareDatetime` at the input, UTC in the database |

## Security { #security }

Types check the shape, not trust. Here is what follows from this:

- **Checking the format is not the same as checking trust.** `HttpUrl` does not tell `https://bank.example` from `https://bank.example.evil.com`. For redirects and downloads use a list of allowed hosts and compare `url.host`, not a substring.
- **`user:pass@` in an address** is a set of credentials that will end up in logs. If they are not needed, reject addresses with `url.username`.
- **Normalization helps**: check the already normalized `url.host` (lower case, punycode), not the string from the client. Otherwise `EXAMPLE.com` or a Cyrillic look-alike of a domain will get around the comparison.
- **Time without a zone is a source of mistakes in expiry**: a token that "expires at 12:00" will expire two hours earlier or later depending on the server's zone.

## Summary { #summary }

1. **`HttpUrl` is not a string but a normalized object** with the parts of the address. Compare and write `str(url)` to the database, and check `url.host`.
2. **`HttpUrl` checks the format, not safety.** Only a host and IP check protects against SSRF. `AnyUrl` is not suitable for users.
3. **`EmailStr` is an ordinary `str`** with the domain in lower case. For uniqueness normalize the whole email.
4. **`datetime` mixes times with and without a zone.** At the input use `AwareDatetime`, in the database UTC.
5. **SQLite loses the zone.** A response model with `AwareDatetime` on SQLite gives a `500`.

## Check yourself { #questions }

1. What does `HttpUrl` return in Pydantic 2.14? And in Pydantic 1?
2. Why does `url == "https://example.com/"` give `False`?
3. How do you save an `HttpUrl` into a `String` column of a database?
4. Does `HttpUrl` protect against SSRF? Why?
5. What happens to `created_at: AwareDatetime` in a response model if the database is SQLite?
6. How does `AwareDatetime` differ from `datetime` at the input?
7. What does `EmailStr` change in an address, and what does it keep?

??? success "Answers"

    1. An object of the class `HttpUrl` with the attributes `scheme`, `host`, `port`, `path`, `query` (before 2.10, `pydantic_core.Url`); in Pydantic 1, a subclass of `str`.
    2. An `HttpUrl` object is not equal to a string; you have to compare `str(url)`.
    3. `str(url)`.
    4. No: it checks only the scheme and the format; `127.0.0.1`, private and special addresses pass.
    5. SQLite returns a naive `datetime`, the response check fails, and the client gets a `500`.
    6. `datetime` accepts a time with or without a zone; `AwareDatetime` requires a zone (or Unix time).
    7. It puts the domain into lower case; it leaves the part before `@` as it is.

## Reference { #reference }

Copies of the tables from this chapter for quick lookup.

### Types { #reference-types }

| Type | Accepts | Returns | In the JSON Schema |
|---|---|---|---|
| `HttpUrl` | only `http`/`https`, with a host; up to 2083 characters | an `HttpUrl` object (not a `str`): `.scheme`, `.host`, `.port`, `.path`, `.query` | `string`, `format: uri` |
| `AnyUrl` | any scheme: `ftp`, `file`, `redis`… | an `AnyUrl` object | `string`, `format: uri` |
| `EmailStr` | an address that the `email-validator` library lets through | `str`, with the domain in lower case | `string`, `format: email` |
| `datetime` | ISO 8601 with or without a zone, Unix time | `datetime`, aware or naive, as it came | `string`, `format: date-time` |
| `AwareDatetime` | only with a zone (`Z`, `+02:00`) or Unix time | aware `datetime` | the same |
| `NaiveDatetime` | only without a zone | naive `datetime` | the same |

### Where `HttpUrl` goes and how { #reference-serialize }

| Where | How |
|---|---|
| a FastAPI response | nothing to do, FastAPI converts it itself |
| a dictionary for JSON (Redis, a queue) | `model_dump(mode="json")` or `model_dump_json()` |
| a database column | `str(url)`: the driver does not know the type `HttpUrl` |
| code that expects a string (`httpx.get`, logging) | `str(url)` |

### Common mistakes { #mistakes-table }

| Mistake | Consequence | The right way |
|---|---|---|
| `HttpUrl` into a database column | `ProgrammingError: type 'HttpUrl' is not supported` | `str(url)` |
| `url == "https://..."` | always `False` | `str(url) == ...` |
| `url.startswith(...)` after migrating from Pydantic 1 | `AttributeError` | `str(url).startswith(...)` or `url.scheme`/`url.host` |
| `json.dumps(model.model_dump())` | `TypeError` on `HttpUrl`, `datetime` | `model_dump(mode="json")` |
| `HttpUrl` as protection against SSRF | `http://127.0.0.1/admin`, `http://169.254.169.254/` pass | check the host and the IP after DNS |
| `AnyUrl` for addresses from users | `file:///etc/passwd` passes | `HttpUrl` + a host check |
| `EmailStr` without `email-validator` | `ImportError` when the model is declared | `pip install "pydantic[email]"` |
| email as a uniqueness key without normalization | two accounts, `Olena@…` and `olena@…` | store in lower case |
| `AwareDatetime` in a response model with SQLite | `500` | `datetime` in the response, or tests on PostgreSQL |
| `datetime` at the input for the time of events | "12:00" without a zone is treated as server time | `AwareDatetime` at the input, UTC in the database |

### Later, in the news project { #news-hub-table }

| Type | Where | How |
|---|---|---|
| `HttpUrl` | `NewsItem.url` ([step 2](../tutorials/02_typing_pydantic/index.md)), `ScrapeRequest.pages` | validators check `url.host`; into the database goes `str(item.url)` in `repository.py` |
| `DateTime(timezone=True)` | `scraped_at`, `analyzed_at`, `created_at` in `tables.py` ([step 3](../tutorials/03_sqlalchemy_alembic/index.md)) | PostgreSQL `timestamptz`; the database sets the value (`server_default=func.now()`) |
| `datetime` in a response | `NewsOut.scraped_at` | accepts both aware (PostgreSQL) and naive (SQLite in tests) |
| `str` + `max_length` for a source address | `SourceCreate.url` ([step 8](../tutorials/08_security/index.md)) | the check is in `safe_fetch.py`: scheme, host, private IPs after DNS |

The output of `types_demo.py` was verified on 2026-12-24 with Pydantic 2.14.4, FastAPI 0.168.4 and SQLAlchemy 2.1.10.

## What's next { #next }

In this chapter validation errors appeared as short strings: `url_scheme`, `timezone_aware`, `value_error`. But what is inside each such error, and how do you show it to a person, not only to a program? That is [Pydantic ValidationError: loc, msg, type and How to Handle](validation_error.md).

**Sources:** Pydantic — [Network Types](https://docs.pydantic.dev/latest/api/networks/), [Pydantic Types — AwareDatetime, NaiveDatetime](https://docs.pydantic.dev/latest/api/types/#pydantic.types.AwareDatetime), [Standard Library Types — datetime](https://docs.pydantic.dev/latest/api/standard_library_types/#datetimedatetime), [Changelog v2.10](https://github.com/pydantic/pydantic/releases/tag/v2.10.0); [email-validator](https://github.com/JoshData/python-email-validator); [SQLAlchemy — DateTime](https://docs.sqlalchemy.org/en/20/core/type_basics.html#sqlalchemy.types.DateTime); [OWASP — SSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html).

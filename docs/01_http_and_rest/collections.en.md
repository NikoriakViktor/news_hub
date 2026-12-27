---
title: "REST API Pagination: Offset vs Cursor, Filters, Sorting"
description: "REST API pagination by example: offset vs cursor on a million rows, how to name collection URLs, and how to accept filters and sorting without SQL injection."
---

# REST API Pagination: Offset vs Cursor, Filters, Sorting

**In short.** Return a long list in pages. `offset` is simple, but it is slow on far pages and repeats items when new ones are added. A cursor remembers the last item shown, so it works fast and without repeats, but it can only go forward. Take sort fields only from your own list.

> **What you will take away from this chapter.** You will learn to design a list endpoint: how to name a collection and nested resources, how to accept filters and sorting without opening an SQL injection, and how to return a collection page by page. On a table with a million rows you will see why pages through `offset` "slide" and slow down, while a cursor does not. And you will know when to choose which.

## Story: the note that was shown twice { #story }

There are many notes now, and Taras no longer shows them all at once: the newest are on top, and at the bottom there is a "more" button. Dmytro gave him the endpoint `GET /notes?skip=0&limit=3`. Taras asks for the first page (`skip=0`), then the second (`skip=3`), and so on. All very simple.

In the tests everything is fine. But after the launch two complaints arrive:

1. Olena: "I scroll through the notes, press "more" and see the same note that was last on the previous page."
2. Taras: "As a check, I download all the notes from the server, page by page. Each next page loads longer."

Dmytro checks: the request is right, `skip` is right, there are no duplicates in the database. On his test database with a hundred records nothing of the kind is visible.

The list endpoint is the busiest and the most dangerous one in an API. It returns many rows, takes parameters from the client and grows filters over time. It is easy to make three mistakes here that are invisible on a small database:

- **pages "slide":** the user sees the same note twice or misses one;
- **deep pages slow down:** the further you scroll, the slower it gets;
- **sort parameters become a security hole:** the client puts anything it likes into the query.

The first two are the complaints of Olena and Taras. The third we will find ourselves. You will get [the answer](#solution) once you see how the database runs a query.

## Step 1. The idea: a bookmark instead of counting lines { #idea }

Imagine a thick book of classified ads where new ads are **pasted in at the front**. You read it in portions of three ads a day.

There are two ways to remember where you stopped:

- **Counting.** "I have read the first 3 ads. Tomorrow I will skip 3 and read on."
- **A bookmark.** "I stopped after ad number 999,998. Tomorrow I will start with the one after it."

??? question "Think: overnight one new ad was pasted in at the front of the book. What will the reader who "skips 3" see, and what will the reader with a bookmark see?"
    **The reader who counts** skips the first 3 ads. But now there is a new one among them, and one of the old ones has moved to fourth place. So they read it a second time.

    **The reader with a bookmark** starts right after ad 999,998. It does not matter to them what was pasted in at the front.

??? question "Think: the book has a million ads, and you want to start from number 900,001. How do you do it by counting, and how with a bookmark?"
    **By counting**, you leaf through and count 900,000 ads from the start. The further, the longer.

    **With a bookmark**, you open the book right at the place you need. As in a library with an index: find the number and open the page. The speed does not depend on how far it is.

You have just described two ways of pagination: **`offset`** (counting) and **cursor** (a bookmark). In the notes the counting parameter is called `skip`, as in [chapter 7 of the route](../notes_tutorial/07_project.md); in SQL the word is `OFFSET`, which is why the whole method is called offset pagination. And the "index" of a library is called an **index** in a database too. We will come back to it in [step 4](#pagination).

## Step 2. What a request to a collection is made of { #mental-model }

Before looking at pages, let's look at a full request to a collection. Each of its parts has its own place in the address:

```text
GET /notes?done=false&sort=-id&limit=10&cursor=eyJpZCI6IDk5OTk5OH0=
    └─┬──┘ └────┬───┘ └──┬───┘ └───┬──┘ └──────────────┬─────────────┘
   колекція   фільтр  сортування  розмір      звідки продовжити
```

The labels under the address read, from left to right: collection, filter, sorting, size, where to continue from.

- **The path** names a resource: a collection (`/notes`) or an item (`/notes/42`), sometimes a nested collection (`/notes/42/comments`).
- **The query string** says which part of the collection to return: a filter, an order, a page.
- Filtering, sorting and pagination happen **in the database** (`WHERE`, `ORDER BY`, `LIMIT`), not in Python after a `SELECT *`.

??? question "Think: why are filtering and pages done in the database, instead of reading the whole table into Python and taking `notes[skip:skip + limit]`?"
    While the notes lived in a dictionary, that is what Dmytro did, and it was fine: they were already in memory. With a database it is different: then the **whole** table is read from it on every request. Memory and time grow together with the data. With a hundred records you do not notice it, and with a million the server simply goes down. A database, on the other hand, can take only the rows it needs, especially if there is an index.

## Step 3. Addresses and nested resources { #naming }

Let's start with the path. There are a few conventions here. The standard does not require them, but most APIs follow them, and they have reasons:

| Rule | Example | Why |
|---|---|---|
| a collection is a plural noun | `/notes`, `/users` | the most common convention; the main thing is to be the same across the whole API |
| an item is the collection + id | `/notes/42` | — |
| a nested resource only when it does not exist without its parent | `/notes/42/comments` | a comment belongs to a note |
| no deeper than one level | `/comments/7`, not `/users/1/notes/42/comments/7` | long addresses are fragile and duplicate relations that the data already has |
| the trailing slash: the same everywhere | without it | otherwise a `307` instead of data ([An HTTP Request and Response from the Inside](http_anatomy.md#not-reached)) |

The singular (`/note/42`) also occurs, including in books about FastAPI. English has irregular plurals, and some people choose the singular to avoid them. Both options work. What is bad is mixing them in one API.

Now a trap that is easy to miss. The code is [`examples/pagination/pagination_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pagination/pagination_app.py). There comments are added to the notes: Taras can write something under a shared note. Comment 1 belongs to note 1, comment 2 to note 2.

??? question "Think: a client asks for `GET /notes/1/comments/2`. Comment 2 exists but belongs to note 2. What should the server answer?"
    `404`. The address says "comment 2 **of note 1**", and there is no such thing. But the server answers this way only when it checks **both** ids:

    ```python title="pagination_app.py (fragment)"
    comment = db.scalar(select(CommentRow).where(CommentRow.id == comment_id, CommentRow.note_id == note_id))
    if comment is None:                        # someone else's comment is also a 404, not another note's data
        raise HTTPException(404, f"Коментар {comment_id} не знайдено")
    ```

    ```text
    GET /notes/1/comments/1 → 200 {'id': 1, 'note_id': 1, 'text': 'до нотатки 1'}
    GET /notes/1/comments/2 → 404 {'detail': 'Коментар 2 не знайдено'}
    ```

    In the output, `до нотатки 1` means "for note 1", and `Коментар 2 не знайдено` means "Comment 2 not found".

So **a nested address is not a permission check.** If you searched by `comment_id` only, the second request would return a comment of another note. This is **IDOR** (Insecure Direct Object Reference): access to someone else's object by simply going through ids. The protection is a condition on both the parent's id and the object's own id.

## Step 4. Filtering and sorting { #filter-sort }

The client wants to choose what to sort by. The simplest solution is to accept the field name as a string and put it into the query. First think about what this threatens.

??? question "Think: the parameter `sort_by: str` is put into SQL as text: `f"ORDER BY {sort_by}"`. What will an attacker send?"
    Something like `title; DROP TABLE notes`. Text from the client became part of an SQL command. This is **SQL injection**. The same goes for `getattr(Model, sort_by)`: the client picks any attribute of the model.

    The protection is an **allow list**: the client chooses only from options known in advance, and the code itself turns the choice into a field.

Here is how it is done in the example:

```python title="pagination_app.py (fragment)"
SORT_COLUMNS = {"id": NoteRow.id, "title": NoteRow.title}               # allow list of fields


@app.get("/notes")
def list_notes(
    db: Db,
    done: bool | None = None,
    sort: Literal["id", "-id", "title", "-title"] = "-id",               # "-" means descending
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
) -> list[Note]:
    column = SORT_COLUMNS[sort.lstrip("-")]
    order = column.desc() if sort.startswith("-") else column.asc()
    tiebreak = NoteRow.id.desc() if sort.startswith("-") else NoteRow.id.asc()  # equal titles are ordered by id
    stmt = select(NoteRow).order_by(order, tiebreak).offset(skip).limit(limit)
    if done is not None:
        stmt = stmt.where(NoteRow.done == done)
    return [Note.model_validate(row) for row in db.scalars(stmt)]
```

Let's read it (`NoteRow` is a table row, `Note` is what the client sees, as in [chapter 10 of the route](../notes_tutorial/10_orm.md)):

- `SORT_COLUMNS` is a dictionary "name from the client → real field of the model". The client gets no other fields.
- `sort: Literal[...]`: FastAPI accepts only one of the four values. A minus in front means "descending".
- `skip` and `limit` are the start and the size of the page. `Query(ge=0)` means no less than zero; `Query(ge=1, le=100)` means from 1 to 100.
- `column` is a field from the allow list; `sort.lstrip("-")` removes the minus.
- `order` is the direction: `.desc()` (descending) or `.asc()` (ascending).
- `tiebreak` is the second sort field, `id`, in the same direction. Why it is there is explained below.
- `stmt` is the database query that already has `ORDER BY`, `OFFSET` and `LIMIT`. The `done` filter is added as a `WHERE` only if it was passed. The check is exactly `is not None`: `done=false` is a filter too.

Three decisions in these lines:

- **`Literal` instead of `str`.** FastAPI itself rejects everything that is not in the list, and `/docs` shows the allowed values. A field name from the client never gets into SQL as text.
- **`le=100` on `limit`.** A client cannot ask for a million rows in one request.
- **A second sort field (`id`).** If several notes have the same `title` (`Купити молоко`, "Buy milk", happens every week), the database may return them in a different order from one request to the next. Then rows get lost or repeated at the page border. A unique "tie breaker" makes the order unambiguous.

??? question "Think: what will the endpoint answer to `sort=title; DROP TABLE notes` and to `limit=1000`?"
    ```text
    {'sort': 'title; DROP TABLE notes'} → 422 ["Input should be 'id', '-id', 'title' or '-title'"]
    {'limit': 1000} → 422 ['Input should be less than or equal to 100']
    ```

    Both requests are stopped before the function. They did not reach the database at all.

## Step 5. Pagination: offset or cursor { #pagination }

Now let's go back to the book of ads. Here are the two ways of pagination, compared exactly:

| | `offset` + `limit` | cursor (keyset) |
|---|---|---|
| database query | `ORDER BY id DESC LIMIT 10 OFFSET 900000` | `WHERE id < :last_id ORDER BY id DESC LIMIT 10` |
| go to page N | yes | no, only "next" (and "back", if you build it) |
| speed of deep pages | falls: the database reads and discards `offset` rows | constant: the index leads straight to the right place |
| insert or delete between pages | rows shift: duplicates or gaps | stable |
| total number of pages | easy (`COUNT(*)`) | usually not shown |
| where it fits | admin panels, tables with page numbers, small collections | feeds, infinite scroll, export, large tables |

Compare the queries in the first row with the analogy. `OFFSET 900000` is counting: "skip 900,000". `WHERE id < :last_id` is a bookmark: "start after this id". An index on `id` lets the database find the right place at once.

??? question "Think: a cursor can only go "next". Why can't you simply go to page 50?"
    Because a cursor remembers not the page number but the last record shown. To know which record is last on page 49, you have to go through all the previous ones. So a cursor suits feeds and infinite scroll, and tables with page numbers need `offset`.

The cursor in the example is the [`/notes/feed`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pagination/pagination_app.py) endpoint. The client gets `next_cursor` and passes it in the next request. Inside the cursor is the id of the last record shown, encoded in base64. For example, the cursor from the address in step 2, `eyJpZCI6IDk5OTk5OH0=`, is simply `{"id": 999998}`. But for the client a cursor is an **opaque string**: the client does not have to know what is inside. So the cursor format can be changed without breaking clients.

```python title="pagination_app.py (fragment)"
stmt = select(NoteRow).order_by(NoteRow.id.desc()).limit(limit + 1)     # +1: is there a next page
if cursor:
    stmt = stmt.where(NoteRow.id < decode_cursor(cursor))
rows = list(db.scalars(stmt))
items, more = rows[:limit], len(rows) > limit
return Page(items=[Note.model_validate(row) for row in items],
            next_cursor=encode_cursor(items[-1]) if more else None)
```

Line by line:

1. A "newest first" query that takes **one** row more than asked.
2. If there is a cursor, add the condition "id is less than the last one shown", that is "after the bookmark".
3. Run the query.
4. `items` is exactly `limit` rows for the response. `more` says whether the extra row came. If it did, there is a next page.
5. `next_cursor` is a bookmark on the last record shown, or `None` if this is the last page.

??? question "Think: why `limit + 1`? Can't we simply always return `next_cursor`?"
    Then on the last page the client would get a cursor, make one more request and get an empty list. One extra row answers the question "is there anything more" cheaply, without a separate `COUNT(*)`.

Now an experiment that explains the complaints from the story. `pagination_demo.py` creates an SQLite table with a million notes, as if thousands of people had used the service for several years.

??? question "Think: a client got the first page (the 3 newest notes). Now a new note appears. What will the second page show through `skip=3`, and what through a cursor?"
    ```text
    Таблиця: 1,000,000 нотаток

    1. Нова нотатка між сторінками (новіші першими)
      skip:   сторінка 1 [1000000, 999999, 999998] → сторінка 2 [999998, 999997, 999996]
      cursor: сторінка 1 [1000000, 999999, 999998] → сторінка 2 [999997, 999996, 999995]
    ```

    The output says: "Table: 1,000,000 notes. A new note between pages (newest first)"; `сторінка` means "page".

    While Olena was reading the first page, a new note appeared (for example, she added it herself from a computer). All rows shifted by one position, and `skip=3` showed `999998` again. The cursor continued "after 999998", and it does not care what appeared at the top.

??? question "Think: the same position in the table, the 900,001st note from the end. How long will the request take through `skip=900000` and through a cursor?"
    ```text
    2. Глибока сторінка: та сама позиція, різні способи (найкращий час з п'яти)
      skip=0          12.8 мс  перший id 1000001
      skip=900000     51.4 мс  перший id 100001
      cursor           8.6 мс  перший id 100001
    ```

    The output says: "A deep page: the same position, different ways (best time of five)"; `мс` is "ms" and `перший id` is "first id".

    The same page: through `skip` it takes 51 ms, because the database went through 900,000 rows just to discard them. Through a cursor it takes 9 ms, no longer than the first page. The `skip` time grows with the page number, so it differs between runs (51–110 ms in our three measurements), while the cursor is every time as fast as the first page.

    The absolute numbers depend on the disk, the SQLite version and what else the computer is busy with. Here the database was on a Linux disk (Python 3.12, SQLite 3.45). The same script with the database on a slower file system (a Windows disk opened from WSL) gave 18.0 ms, 12,859.3 ms and 30.7 ms: the deep page waited almost 13 seconds. The pattern is the same in both measurements: `skip` gets more expensive with depth, the cursor does not.

A cursor has one requirement: **a unique, ordered key**. `id` is one. And if you sort by a field that is not unique (the change date, the title)? Then the cursor is a pair `(field, id)`, and the condition is `WHERE (updated_at, id) < (:updated_at, :id)`. The second field tells apart records with the same date, just like `tiebreak` in step 4.

??? question "Think: a client slipped garbage into `cursor` instead of base64. What should the server answer?"
    `decode_cursor` catches the parsing error and raises `HTTPException(400, "недійсний cursor")` (the message means "invalid cursor"). A run (`сміття` means "garbage"):

    ```text
      cursor=сміття → 400
    ```

    This is exactly `400`, not `422`: by the schema it is an ordinary string, and validation passed. What is broken is a rule that a schema cannot describe, [remember](status_codes.md#400-vs-422)?

## The answer to the story { #solution }

??? question "Think: explain both complaints, Olena's and Taras's, and suggest a fix."
    **Complaint 1: a note twice.** A "newest first" list on `skip`. Between page requests new notes appeared, everything shifted down, and the last record of the previous page ended up on the next one. You saw it in experiment 1.

    **Complaint 2: slow deep pages.** `OFFSET N` makes the database go through N rows and discard them. The deeper, the more work. Experiment 2.

    **The fix for both is a cursor.** For a list with a "more" button it is both stable and fast. And such a list does not need page numbers.

    On Dmytro's test database with a hundred records and no new inserts, neither problem showed up. This is why such mistakes live on into production.

## Later, in the news { #news-hub }

In the notes route Dmytro keeps `skip`/`limit`: one person does not have many notes, and the order is by `id` ascending. In a harder project, News Hub, there are far more rows, and the same decisions have to be weighed again.

`GET /api/news` ([step 1](../tutorials/01_fastapi_basics/fastapi_app.md), in SQL from [step 3](../tutorials/03_sqlalchemy_alembic/index.md)):

```python
stmt = select(NewsRow).order_by(NewsRow.id).offset(skip).limit(limit)
```

- filters: `category`, `source`, `lang` (`Literal["uk", "ru"]`), from step 7 also `ai_category`, `sentiment`; all in `WHERE`;
- pagination: `skip`/`limit`, `limit` from 1 to 1000;
- order: by `id` **ascending**: new news items are added at the end, so an insert while scrolling does not shift the page. A shift appears if you reverse the order to "newest first"; then the feed needs a cursor;
- search `q`: `title.icontains(q, autoescape=True)`: `%` and `_` from the client are ordinary characters, not an SQL pattern.

??? question "Think: News Hub uses `offset` (`skip`). Why is there no problem with duplicates there, as in Taras's list?"
    Because the order is by `id` **ascending**. New news items are added at the **end**, not at the start. Pages already shown do not shift.

    A shift will appear if you reverse the order to "newest first". Then the feed needs a cursor.

## Traps { #mistakes }

You have already seen most of the traps in the steps above. Here they are together:

| Mistake | Consequence | The right way |
|---|---|---|
| `select(NoteRow)` of the whole table, then `notes[skip:skip + limit]` in Python | memory and time grow with the size of the table | `OFFSET`/`LIMIT` or a cursor in SQL |
| `limit` without an upper bound | one request downloads the whole table | `Query(ge=1, le=100)` |
| `sort_by: str` put into an SQL string | SQL injection | `Literal[...]` + a dictionary of fields |
| sorting only by a non-unique field | rows get lost and repeated at page borders | a second field, `id` |
| `offset` for a "newest first" feed | duplicates when new records arrive, slow deep pages | a cursor |
| a nested resource is looked up only by its own id | IDOR: access to someone else's by brute force | a condition on both the parent's id and its own |
| the cursor is an open `?last_id=` | clients depend on the format and go through ids | an opaque string; an invalid one: `400` |

??? question "Think: why not make the cursor simply an open parameter `?last_id=999998`? It is the same thing."
    In meaning, yes. But an open parameter becomes part of the contract: clients start putting it together themselves, and then you cannot change the format (for example, to a pair `(date, id)`) without breaking them. Besides, an open id is a direct invitation to go through values. An opaque string tells the client: "just give me back what you got".

## Debugging { #debugging }

- **Is the pagination really in SQL?** `echo=True` in `create_engine` shows the SQL. Look for `LIMIT`/`OFFSET` or `WHERE id <`. If they are not there, pagination happens in Python.
- **A slow deep page?** `EXPLAIN QUERY PLAN` (SQLite) or `EXPLAIN ANALYZE` (PostgreSQL). For a cursor there should be an index search, not a scan of the whole table.
- **Duplicates between pages?** Check whether the order is unambiguous (there is an `id` in `ORDER BY`) and whether the data changed between requests.

## Security { #security }

The list endpoint is a favorite target of attacks, because it takes parameters and returns a lot of data:

- **An upper bound on `limit` is protection against DoS** (denial of service). Without it, a few requests with `limit=1000000` tie up the database and the process memory.
- **An allow list of sort and filter fields.** No `getattr(Model, sort_by)` and no f-strings in SQL.
- **An ownership check in nested resources (IDOR)**: `WHERE id = :id AND note_id = :note_id`, and `404` for someone else's.
- **Search with `LIKE`**: escape `%` and `_` (`autoescape=True`). Otherwise a client can run expensive search patterns over the whole table.

## Summary { #summary }

1. **The path names the collection, the query string says which part of it to return.** Filtering, sorting and pagination happen in the database.
2. **Parameters from the client: only from an allow list and with bounds:** `Literal` for sorting, `le=` for `limit`.
3. **`offset` is counting, a cursor is a bookmark.** `offset` shifts on inserts and slows down on deep pages; a cursor is stable and fast but can only go "next".
4. **A nested address is not a permission check.** Check both the parent's id and the object's own id; someone else's gets `404`.

## Check yourself { #questions }

1. Why are filtering, sorting and pagination done in SQL, not in Python?
2. What will a user see on the second page of `offset` pagination if a new record appeared between the requests (sorting "newest first")? And with a cursor?
3. Why is a deep page slow through `offset` but not through a cursor?
4. Why is `id` needed as the second sort field?
5. Why does `skip`/`limit` not give duplicates when new records arrive, if the order is by `id` ascending (as in the notes and in News Hub)?
6. What should be checked in `GET /notes/{note_id}/comments/{comment_id}`?

??? success "Answers"

    1. Otherwise the whole table is read from the database: memory and time grow together with the data.
    2. With `offset`, the last record of the first page once again (everything shifted by one position). With a cursor, the next records without repeats.
    3. `OFFSET N` makes the database go through N rows and discard them. A cursor, through `WHERE id < :last` and an index, goes straight to the right place.
    4. So that the order is unambiguous when the values of the first field are equal. Otherwise rows get lost and repeated at page borders.
    5. New records go to the end and do not shift the pages already shown.
    6. That the comment belongs to exactly this note: a condition on both `comment_id` and `note_id`; otherwise `404`.

## Reference { #reference }

Copies of the chapter's tables for a quick lookup.

### Addresses { #naming-table }

| Rule | Example |
|---|---|
| a collection is a plural noun | `/notes`, `/users` |
| an item is the collection + id | `/notes/42` |
| a nested resource only when it does not exist without its parent | `/notes/42/comments` |
| no deeper than one level | `/comments/7` |
| the trailing slash: the same everywhere | without it |

### `offset` versus a cursor { #pagination-table }

| | `offset` + `limit` | cursor (keyset) |
|---|---|---|
| database query | `ORDER BY id DESC LIMIT 10 OFFSET 900000` | `WHERE id < :last_id ORDER BY id DESC LIMIT 10` |
| go to page N | yes | no, only "next" |
| deep pages | get slower | constant speed |
| insert between pages | duplicates or gaps | stable |
| total number of pages | easy (`COUNT(*)`) | usually not shown |
| where it fits | admin panels, tables with page numbers | feeds, scrolling, export, large tables |

The output of `pagination_demo.py` was obtained on 2026-12-24 with FastAPI 0.168.4 and SQLAlchemy 2.1.10. The ids and response codes are the same in every run, the times are not (see step 5).

## What's next { #next }

Now the API has resources, methods, codes and convenient collections. But an API lives for years, and clients are not updated at once. How do you change the format of a response without breaking old apps? That is the subject of [API Versioning Best Practices with FastAPI Examples](versioning.md). How `Query`, `Literal` and constraints turn into a `422`: [FastAPI Path vs Query Parameters, with Examples](../03_fastapi_core/path_and_query.md).

**Sources:** [FastAPI — Query Parameters and String Validations](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/); [FastAPI — SQL (Relational) Databases](https://fastapi.tiangolo.com/tutorial/sql-databases/); [SQLAlchemy 2 — ORM Querying Guide](https://docs.sqlalchemy.org/en/20/orm/queryguide/select.html); [SQLite — EXPLAIN QUERY PLAN](https://www.sqlite.org/eqp.html); [OWASP API Security Top 10 — API1:2023 Broken Object Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/).

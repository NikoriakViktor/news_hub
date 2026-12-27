---
title: "FastAPI with SQLite: Database Example without an ORM"
description: "FastAPI with a SQLite database and no ORM: a table, INSERT, SELECT, UPDATE and DELETE, a connection per request, commit, and protection from SQL injection."
---

# FastAPI with SQLite: Database Example without an ORM

**In short.** Data in a Python variable disappears when the server restarts, so it is kept in a database. SQLite is enough to start: the `sqlite3` module comes with Python, and the database is a single file. Open a connection for every request and pass values through `?` to avoid SQL injection.

> Route ["Zero to Hero: Notes"](index.md) · chapter 8 of 24 (part 2, database step 1 of 4) · [← 7+. uv and pyproject.toml](07b_uv_project.md) · [9. SQLAlchemy: Engine and Pool →](09_engine.md)
> Code: [`examples/notes_api/db_01_sqlite_raw`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_01_sqlite_raw) — [`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/db.py), [`notes_app/storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/storage.py), [`sql_injection_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/sql_injection_demo.py).
> Theory: [Part V. Databases](../05_databases/README.md) — the same things for the news aggregator, in an asynchronous version.

> **What you will take away from this chapter.** You will understand why a dictionary in memory is not good enough for a real API, and you will move the notes into an SQLite database file. You will write a table and four SQL commands by hand, open a database connection for every request, and see in the server console every command the database receives, including `BEGIN` and `COMMIT`. You will also see how one badly built SQL string deletes all the notes, and you will remember the rule that protects you from it.

## Where we are { #where-we-are }

After [chapter 7](07_project.md) Dmytro has a real little project: a `notes_app/` package with a router, models, the `NoteStorage` storage and dependencies. There is one storage for the whole time the server runs (`scope="lifespan"`), and inside it is an ordinary dictionary:

```python
self._notes: dict[int, Note] = {1: Note(...), 2: Note(...), 3: Note(...)}
```

The router does not know there is a dictionary inside. It only knows the methods `list`, `get`, `create`, `update`, `delete`. That is exactly what will save us now.

## Story: "Where are my notes?" { #story }

On Monday Taras writes to Dmytro:

— On Friday I created ten notes in the app for testing. I open it today, and all I see is "Купити молоко" ("Buy milk"), "Вивчити FastAPI" ("Learn FastAPI") and "Подзвонити мамі" ("Call mum"). The rest are gone. Did somebody delete them?

Dmytro checks the logs. Nobody deleted anything. But over the weekend he updated the code and restarted the server. On top of that, `fastapi dev` restarts the server by itself every time he saves a file.

??? question "Think: why did a server restart wipe the notes? Where did they go?"
    The notes lived in the `self._notes` dictionary, and the dictionary lived in the **memory of the server process**. While the process is running, the memory belongs to it. The process stopped, the operating system took the memory back, and the dictionary disappeared along with everything in it.

    The new process creates `NoteStorage()` from scratch, with the three starting notes from `__init__`. Nobody deleted anything: the notes simply were never written down anywhere.

Check it yourself on the [`api_12_project`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_12_project) step: create a note in `/docs`, stop the server with `Ctrl+C`, start it again and open `GET /notes`. The note is gone.

Dmytro adds one more line to the news bot idea: the bot also has to remember which news it has already seen, otherwise after every restart it will show the same story a second time. A dictionary in memory will not be enough for that.

## Idea: a notebook in your pocket and a filing cabinet { #idea }

A dictionary in memory is a **notebook in your jacket pocket**. It is always at hand, and writing in it is quick. But the jacket went to the dry cleaner's, and the notebook is gone.

What Dmytro needs is a **filing cabinet** in the office: the cards stay there even when nobody is in the room. To find a card you do not have to go through the whole cabinet, because the drawers are labeled. And if two people take different cards at the same time, they do not get in each other's way.

??? question "Think: why not simply write the dictionary to a JSON file after every change and read it at startup?"
    For one person and a dozen notes that will work. But:

    - to change **one** note, you have to read and rewrite the **whole** file;
    - two requests at the same time will both read the old file, each will add its own note and write the file, and the first one's changes will vanish under the second one's;
    - to find "not done, from the 10th to the 20th", you read everything again;
    - the server crashed in the middle of writing, and the file is half-written and can no longer be read.

    A database is the very cabinet that solves these problems: it changes one row, not the whole file, it keeps **transactions** ("all or nothing"), and it searches by a condition without reading everything.

**SQLite** is a database that lives entirely in one file. You do not need to run a separate database server: the [`sqlite3`](https://docs.python.org/3/library/sqlite3.html) module is already in the Python standard library. If Dmytro has worked with Django, he has already seen SQLite: the `db.sqlite3` file in a Django project is exactly that.

## Theory: table, row, column { #theory-table }

A database stores data in **tables**. A table is like a sheet in a spreadsheet: the **columns** say *what* we store, the **rows** are the records themselves. The note `Note(id=1, title="Купити молоко", done=False)` becomes a row of the `notes` table:

| id | title | done |
|---|---|---|
| 1 | `Купити молоко` | 0 |
| 2 | `Вивчити FastAPI` | 0 |
| 3 | `Подзвонити мамі` | 1 |

```mermaid
erDiagram
    notes {
        INTEGER id PK "number; given by the database, AUTOINCREMENT"
        TEXT title "NOT NULL"
        INTEGER done "0 or 1; DEFAULT 0"
    }
```

A table is described by the `CREATE TABLE` command. Here it is, from [`db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/db.py):

```sql
CREATE TABLE IF NOT EXISTS notes (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,   -- number; given by the database, never repeated
    title TEXT    NOT NULL,                    -- text, required
    done  INTEGER NOT NULL DEFAULT 0           -- 0 or 1: SQLite has no separate bool type
)
```

| In SQL | What it means | How it was in the dictionary |
|---|---|---|
| `PRIMARY KEY` | the **primary key**: the database finds a row by it, and no two are the same | the dictionary key `self._notes[id]` |
| `AUTOINCREMENT` | the database gives the next number itself and never repeats one it has already given out | `max(self._notes) + 1` |
| `NOT NULL` | the column cannot be empty (`NULL`) | a model field without `None` |
| `DEFAULT 0` | no value was passed, so it will be `0` | `done: bool = False` |
| `IF NOT EXISTS` | the table already exists: do nothing | — |

`done` is a number, not `True`/`False`: SQLite has no separate boolean type. When we read a row, Pydantic itself turns `0` into `False` and `1` into `True`. It is the same lax conversion as `"7"` → `7` in path parameters.

## Theory: four SQL commands { #theory-crud }

**SQL** (Structured Query Language) is the language you speak to a database in. For CRUD, four commands are enough:

| Action | SQL | `NoteStorage` method | How it was in the dictionary |
|---|---|---|---|
| read | `SELECT id, title, done FROM notes WHERE id = ?` | `get` | `self._notes.get(note_id)` |
| create | `INSERT INTO notes (title, done) VALUES (?, ?)` | `create` | `self._notes[new_id] = Note(...)` |
| change | `UPDATE notes SET title = ?, done = ? WHERE id = ?` | `update` | `self._notes[id] = ....model_copy(...)` |
| delete | `DELETE FROM notes WHERE id = ?` | `delete` | `del self._notes[note_id]` |

The `?` sign is a **place for a value**. We pass the command itself and the values to the database **separately**: `conn.execute("... WHERE id = ?", (note_id,))`. Why it is done this way and not as a single string is explained in the section [on injection](#injection). For now, just remember the shape.

### Transaction and `COMMIT` { #theory-commit }

When you change data, the database does not write the changes down "forever" right away. It opens a **transaction**: a group of changes that is either saved as a whole or not saved at all. The `COMMIT` command saves it, and `ROLLBACK` cancels it.

The `sqlite3` module opens a transaction by itself (`BEGIN`) before the first command that changes data (`INSERT`, `UPDATE`, `DELETE`). Closing it is **your** job: `conn.commit()`.

??? question "Think: what happens if you do not call `commit()` after `INSERT` and close the connection?"
    The transaction is rolled back: closing a connection without `commit()` is a `ROLLBACK`. The note will not be in the database.

    Verified (a separate database file, the table already created):

    ```text
    у тому ж з'єднанні: 1
    у новому з'єднанні: 0
    ```

    The first line is the number of notes seen "in the same connection", the second is the number seen "in a new connection". Until the transaction is closed, only its own connection sees the change. For an API this is a sneaky bug: `POST` answered `201` with a new id, but the note is not in the database.

For more on transactions, isolation and why "all or nothing" matters for an API, see [SQLAlchemy Transactions: Rollback and Unit of Work](../05_databases/transactions_and_uow.md) (the examples there are async ones from the news aggregator).

## Theory: a connection for every request { #theory-connection }

To talk to a database you need a **connection**. It is like a phone call: you dial, you talk, you hang up. `sqlite3.connect("notes.db")` opens it, `conn.close()` closes it.

In [chapter 7](07_project.md) Dmytro already saw two "lifetimes" of dependencies. Now both of them will come in handy:

| What | How many times | Dependency |
|---|---|---|
| prepare the database: create the table, put in the first notes | **once**, at server startup | `init_db`, `scope="lifespan"` |
| open a connection, run SQL, close it | **for every request** | `get_connection` with `yield` |
| the storage on top of this request's connection | for every request | `get_storage` |

??? question "Think: why not open one connection at startup and use it for all requests?"
    Requests arrive at the same time. FastAPI runs ordinary `def` endpoints in several threads in parallel. One connection means one transaction: the changes of one request would get mixed up with the changes of another, and one request's `commit()` would also save the other's unfinished work. That is why every request gets **its own** connection. In [chapter 9](09_engine.md) connections will become cheaper thanks to a pool, but the rule "your own for each request" will stay.

## Code change: `db.py` { #change-db }

The new file [`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/db.py) holds two dependencies:

```python
def init_db() -> Iterator[str]:                       # ONCE, at server startup
    path = os.environ.get("NOTES_DB", "notes.db")
    with sqlite3.connect(path) as conn:                 # with: COMMIT at the end of the block
        conn.execute(CREATE_TABLE)
        if conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 0:
            conn.executemany("INSERT INTO notes (title, done) VALUES (?, ?)", FIRST_NOTES)
    conn.close()                                        # with in sqlite3 does NOT close the connection, it only does COMMIT
    yield path


DbPathDep = Annotated[str, Depends(init_db, scope="lifespan")]


def get_connection(path: DbPathDep) -> Iterator[sqlite3.Connection]:   # FOR EVERY request
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row                      # a result row works like a dictionary: row["title"]
    try:
        yield conn
    finally:
        conn.close()


ConnectionDep = Annotated[sqlite3.Connection, Depends(get_connection)]
```

Line by line:

| Code | What it does |
|---|---|
| `os.environ.get("NOTES_DB", "notes.db")` | the path to the database file; the tests put in their own temporary file through an environment variable |
| `with sqlite3.connect(path) as conn:` | in `sqlite3` the `with` block **commits** at the end but **does not close** the connection, hence the separate `conn.close()` |
| `executemany(..., FIRST_NOTES)` | one command for several rows of values |
| `scope="lifespan"` | `init_db` runs once, at startup: the table is ready before the first request |
| `get_connection(path: DbPathDep)` | a per-request dependency **depends** on a lifespan dependency: it receives the path to a database that is already prepared |
| `check_same_thread=False` | FastAPI may open the connection in one thread and run the endpoint in another. By default `sqlite3` forbids this and raises `ProgrammingError`. The same setting is in the [official FastAPI tutorial](https://fastapi.tiangolo.com/tutorial/sql-databases/#create-an-engine) |
| `conn.row_factory = sqlite3.Row` | without it a row is a tuple, `(1, 'Купити молоко', 0)`; with it you write `row["title"]` ([`row_factory`](https://docs.python.org/3/library/sqlite3.html#sqlite3-howto-row-factory)) |
| `try: yield conn finally: conn.close()` | the connection will be closed after the response, even if the endpoint raised a `404` |

The dependency chain of one request:

```mermaid
flowchart TD
    subgraph start["Server startup (once)"]
        direction LR
        init["init_db<br>scope=lifespan"] --> table["CREATE TABLE IF NOT EXISTS<br>+ the first notes"]
    end
    subgraph request["Every request"]
        direction LR
        conn["get_connection<br>sqlite3.connect"] --> storage["get_storage<br>NoteStorage(conn)"] --> ep["endpoint<br>routers/notes.py"]
    end
    subgraph after["After the response"]
        direction LR
        close["conn.close()"]
    end
    start --> request --> after
    class init,conn,storage step;
    class table,ep success;
    class close decision;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

## Code change: `storage.py`, the same class with SQL inside { #change-storage }

[`storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/storage.py) is the same `NoteStorage` with the same methods. Only its "insides" have changed:

```python
class NoteStorage:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get(self, note_id: int) -> Note | None:
        row = self.conn.execute("SELECT id, title, done FROM notes WHERE id = ?", (note_id,)).fetchone()
        return row_to_note(row) if row else None

    def create(self, data: NoteCreate) -> Note:
        cursor = self.conn.execute("INSERT INTO notes (title, done) VALUES (?, ?)", (data.title, data.done))
        self.conn.commit()
        return Note(id=cursor.lastrowid, **data.model_dump())

    def update(self, note_id: int, changes: dict) -> Note:
        note = self.get(note_id).model_copy(update=changes)
        self.conn.execute("UPDATE notes SET title = ?, done = ? WHERE id = ?", (note.title, note.done, note_id))
        self.conn.commit()
        return note

    def delete(self, note_id: int) -> None:
        self.conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        self.conn.commit()


def get_storage(conn: ConnectionDep) -> NoteStorage:
    return NoteStorage(conn)
```

| What | What it does |
|---|---|
| `conn.execute(sql, (value,))` | sends the command and, **separately**, the values for the `?` signs; `(note_id,)` is a tuple with one element, and the comma is required |
| `.fetchone()` | the first row of the result or `None`; in that case `get` returns `None`, and the `get_note_or_404` dependency returns `404` |
| `row_to_note(row)` | a table row → a `Note` model; to the outside the storage still gives models, as before |
| `cursor.lastrowid` | the id the database has just given out for the `INSERT` |
| `update`: `model_copy(update=changes)` | the same trick as in chapter 7: take the note, put only the passed fields on top, write both columns |
| `conn.commit()` | after every change: save |

In [`dependencies.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/dependencies.py) one line changed: the storage is now new for every request, on top of that request's connection:

```python
StorageDep = Annotated[NoteStorage, Depends(get_storage)]       # was: Depends(get_storage, scope="lifespan")
```

??? question "Think: `routers/notes.py` did not change by a single character in this step. How is that possible if the data now lives in a completely different place?"
    The router works only with `StorageDep`, `NoteDep`, the models and the methods `storage.list/get/create/update/delete`. It does not know what is inside the storage, a dictionary or a database file. And the names `StorageDep` and `NoteDep` stayed the same.

    This is exactly why storing was moved into a separate class in chapter 7: replacing the storage does not touch the HTTP layer. The `git diff` below confirms it: `routers/notes.py` is not in it.

## Result: SQL in the server console { #result }

From the folder `examples/notes_api/db_01_sqlite_raw`:

```bash
pip install -r requirements.txt
fastapi dev
```

A `notes.db` file will appear next to `notes_app/`: that is the database. And `log_sql(conn)` in [`request_log.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/request_log.py) hooks every connection up to a callback built into `sqlite3`, [`set_trace_callback`](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.set_trace_callback), so the console shows **every** command the database received.

A real log: a fresh database, then `GET /notes?search=мол`, `POST`, `PATCH`, `DELETE`, and a `GET` of a note that does not exist. In the log `залежність` means "dependency", `ендпоінт` is "endpoint", `тіло` is "body", `відкрили з'єднання` is "opened the connection" and `закрили з'єднання` is "closed the connection"; the new note `Купити хліб` is "Buy bread":

```text
INFO:     Waiting for application startup.
    залежність init_db: готуємо базу під час старту сервера
    файл бази(path='notes.db')
    SQL  CREATE TABLE IF NOT EXISTS notes ( id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0 )
    SQL  SELECT COUNT(*) FROM notes
    SQL  BEGIN
    SQL  INSERT INTO notes (title, done) VALUES ('Купити молоко', 0)
    SQL  INSERT INTO notes (title, done) VALUES ('Вивчити FastAPI', 0)
    SQL  INSERT INTO notes (title, done) VALUES ('Подзвонити мамі', 1)
    SQL  COMMIT
INFO:     Application startup complete.

──► GET /notes?search=мол
    залежність get_connection: відкрили з'єднання
    ендпоінт list_notes(page=Pagination(skip=0, limit=10), search='мол', done=None)
    SQL  SELECT id, title, done FROM notes WHERE title LIKE '%мол%' ORDER BY id LIMIT 10 OFFSET 0
◄── 200 GET /notes?search=мол · 39.4 мс
    залежність get_connection: закрили з'єднання

──► POST /notes   тіло: {"title": "Купити хліб"}
    залежність get_connection: відкрили з'єднання
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False))
    SQL  BEGIN
    SQL  INSERT INTO notes (title, done) VALUES ('Купити хліб', 0)
    SQL  COMMIT
◄── 201 POST /notes · 71.2 мс
    залежність get_connection: закрили з'єднання

──► PATCH /notes/4   тіло: {"done": true}
    залежність get_connection: відкрили з'єднання
    залежність get_note_or_404(note_id=4)
    SQL  SELECT id, title, done FROM notes WHERE id = 4
    ендпоінт update_note(changes=NoteUpdate(title=None, done=True), note=Note(id=4, title='Купити хліб', done=False))
    SQL  SELECT id, title, done FROM notes WHERE id = 4
    SQL  BEGIN
    SQL  UPDATE notes SET title = 'Купити хліб', done = 1 WHERE id = 4
    SQL  COMMIT
◄── 200 PATCH /notes/4 · 45.3 мс
    залежність get_connection: закрили з'єднання

──► DELETE /notes/4
    залежність get_connection: відкрили з'єднання
    залежність get_note_or_404(note_id=4)
    SQL  SELECT id, title, done FROM notes WHERE id = 4
    ендпоінт delete_note(note=Note(id=4, title='Купити хліб', done=True))
    SQL  BEGIN
    SQL  DELETE FROM notes WHERE id = 4
    SQL  COMMIT
◄── 204 DELETE /notes/4 · 44.8 мс
    залежність get_connection: закрили з'єднання

──► GET /notes/7
    залежність get_connection: відкрили з'єднання
    залежність get_note_or_404(note_id=7)
    SQL  SELECT id, title, done FROM notes WHERE id = 7
    залежність get_connection: закрили з'єднання
◄── 404 GET /notes/7 · 14.6 мс
```

Your times in milliseconds will be different. What we can see here:

1. **`BEGIN … COMMIT`** around every change is a transaction. `BEGIN` was opened by `sqlite3`, `COMMIT` is our `conn.commit()`.
2. **Reading has no transaction in the log**: for `SELECT`, `sqlite3` does not print `BEGIN`, because it does not open a transaction for reading.
3. **The connection is closed after the response**: the line `закрили з'єднання` ("closed the connection") is **below** `◄──`. This is an ordinary dependency with `yield`: the code after `yield` runs when the response has already gone out. With a `404` it is **above**: the exception passed through `yield` before FastAPI built the response.
4. **`PATCH` reads the note twice**: once in `get_note_or_404`, once in `storage.update`. For a learning step that is fine. But `UPDATE` writes **both** columns, even though the client changed only `done`; the ORM in [chapter 10](10_orm.md) will write only the changed one.
5. **The values are filled into the SQL** (`'Купити хліб'`). `sqlite3` prints it this way to make it easier to read. In fact the command and the values went to the database **separately**, and the next section explains why this is a matter of life and death for your data.

Now for the thing it was all about. We create a note, stop the server, and start it again (`Не забути паспорт` is "Don't forget the passport", and `перезапуск` is "restart"):

```text
{"id":4,"title":"Не забути паспорт","done":false}
--- перезапуск
[{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false},{"id":3,"title":"Подзвонити мамі","done":true},{"id":4,"title":"Не забути паспорт","done":false}]
```

The note is still there. And during the second startup the console shows only `CREATE TABLE IF NOT EXISTS` and `SELECT COUNT(*)`, with no `INSERT`: the table already exists and is not empty, so the first three notes were not added a second time.

```text
    залежність init_db: готуємо базу під час старту сервера
    SQL  CREATE TABLE IF NOT EXISTS notes ( id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0 )
    SQL  SELECT COUNT(*) FROM notes
```

Taras will not lose his test notes again.

## SQL injection: why `?` and not an f-string { #injection }

Dmytro looks at `conn.execute("... WHERE id = ?", (note_id,))` and thinks: "What are these question marks for? An f-string is shorter: `f"... WHERE id = {note_id}"`."

??? question "Think: a function deletes a note by its title: `f"DELETE FROM notes WHERE title = '{title}'"`. What happens if a user sends the title `x' OR '1'='1`?"
    Put the string into the template by hand:

    ```sql
    DELETE FROM notes WHERE title = 'x' OR '1'='1'
    ```

    The quote from the user's text **closed** the string in SQL, and the rest of the text became part of the **command**. The condition `'1'='1'` is true for every row, so all the notes will be deleted.

Let's check: [`sql_injection_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/sql_injection_demo.py) deletes a note by title in two ways, with an f-string (`delete_by_title_bad`) and with a `?` parameter (`delete_by_title_good`), each time on a fresh in-memory database with three notes.

```bash
python sql_injection_demo.py
```

```text
1. Звичайний текст: 'Купити молоко'
   SQL: DELETE FROM notes WHERE title = 'Купити молоко'
   delete_by_title_bad: залишилось нотаток 2 з 3
   SQL: DELETE FROM notes WHERE title = ?  значення: ('Купити молоко',)
   delete_by_title_good: залишилось нотаток 2 з 3

2. Хитрий текст: "x' OR '1'='1"
   SQL: DELETE FROM notes WHERE title = 'x' OR '1'='1'
   delete_by_title_bad: залишилось нотаток 0 з 3
   SQL: DELETE FROM notes WHERE title = ?  значення: ("x' OR '1'='1",)
   delete_by_title_good: залишилось нотаток 3 з 3
```

Part 1 is `Звичайний текст` ("ordinary text"), part 2 is `Хитрий текст` ("tricky text"). `залишилось нотаток 2 з 3` means "2 of 3 notes left", and `значення` means "values".

On ordinary text both functions behave the same, which is why this mistake is so easy to miss. On the tricky text the f-string deleted **everything**, and the parameter deleted nothing: there is simply no such title.

This is **SQL injection**: the user's data became code. With the `?` parameter the database receives the command and the values **separately** and never reads a value as part of the command. Quotes, `OR`, `DROP TABLE` inside a value are just characters of text that get compared with `title`. The test `test_quote_in_title_is_just_text` in this step creates a note titled `x'); DROP TABLE notes; --` and checks that it was simply saved as text.

!!! danger "Rule"
    Values go into SQL **only** through parameters: `?` in `sqlite3`, `:name` in SQLAlchemy ([chapter 9](09_engine.md)). Never through an f-string, `+` or `.format()`. The `sqlite3` documentation says the same: [How to use placeholders to bind values in SQL queries](https://docs.python.org/3/library/sqlite3.html#sqlite3-placeholders).

## Search: building SQL piece by piece { #search }

The `list` method has a search, a filter and a page, and only the conditions that were given are added:

```python
def list(self, search: str = "", done: bool | None = None, skip: int = 0, limit: int = 10) -> list[Note]:
    sql = "SELECT id, title, done FROM notes WHERE title LIKE ?"
    params: list[object] = [f"%{search}%"]          # % in LIKE means "any characters"
    if done is not None:
        sql += " AND done = ?"
        params.append(done)
    sql += " ORDER BY id LIMIT ? OFFSET ?"
    params += [limit, skip]
    return [row_to_note(row) for row in self.conn.execute(sql, params)]
```

??? question "Think: there is an f-string here too: `f"%{search}%"`. Isn't that the same injection?"
    No. This f-string builds the **value of a parameter**, not the text of the command. The command contains `?`, and the string `'%мол%'` travels separately, like any other value. The text of the command is put together only from our own pieces (`" AND done = ?"`), and nothing in them comes from the user.

| Python in the dictionary | SQL here |
|---|---|
| `search.lower() in n.title.lower()` | `title LIKE '%мол%'` |
| `n.done == done` | `done = 1` |
| `result[skip:skip + limit]` | `LIMIT 10 OFFSET 0` |
| the dictionary's insertion order | `ORDER BY id`: without it the database **does not promise** any order of rows |

### Trap: upper and lower case in Cyrillic { #case-trap }

Taras searches for `Мол` with a capital letter (`мол` is the beginning of `молоко`, "milk"). The answers of the same server:

```text
GET /notes?search=мол  →  [{"id":1,"title":"Купити молоко","done":false}]
GET /notes?search=Мол  →  []
```

`LIKE` in SQLite ignores the difference between upper and lower case **only for Latin letters** (ASCII). `fast` will find `FastAPI`, but `Мол` will not find `молоко`. The dictionary in chapter 7 found both variants, because it compared through Python's `.lower()`, which knows Unicode.

??? question "Think: what does this tell us about moving from a dictionary to a database?"
    That it is not "the same thing, only on disk". A database has its own rules: types (there is no `bool`), string comparison, the order without `ORDER BY`. PostgreSQL has `ILIKE`, which works with Cyrillic; in SQLite there are only workarounds (searching in lower case, a separate normalized field). Knowing the limits of your database is part of working with it.

## Summary and rule { #rule }

- Data that has to survive a restart lives **in a database**, not in the memory of the process.
- A table is described with `CREATE TABLE`; CRUD is `SELECT`, `INSERT`, `UPDATE`, `DELETE`.
- Every change happens in a transaction; without `commit()` it will vanish.
- The "database is ready" resource is one per server (`scope="lifespan"`); a connection is its own for every request (`yield`).
- Values go into SQL only as parameters.
- A storage with the same interface let us replace the dictionary with a database without touching the router.

## How Django does it { #django }

| What | Django notes project | Here |
|---|---|---|
| the database file | `db.sqlite3` | `notes.db` |
| where the database is set | `DATABASES` in `settings.py` | `NOTES_DB` or `notes.db` in `db.py` |
| who creates the table | `python manage.py migrate` from `models.py` | `init_db`: `CREATE TABLE` by hand |
| who writes the SQL | the ORM: `Note.objects.filter(...)` | we do: `conn.execute("SELECT ...", (...))` |
| who opens and closes the connection | Django itself, for every request | the `get_connection` dependency with `yield` |
| who does the `COMMIT` | Django itself (autocommit) | we do: `conn.commit()` |
| raw SQL, if you really need it | [`connection.cursor()`, `Note.objects.raw()`](https://docs.djangoproject.com/en/5.2/topics/db/sql/), also with parameters ([Passing parameters into raw()](https://docs.djangoproject.com/en/5.2/topics/db/sql/#passing-parameters-into-raw)) | this whole step looks like that |

Django gives you all of this out of the box: Dmytro never had to write `CREATE TABLE` or `commit()`. FastAPI has no database of its own, so you **choose** one yourself: `sqlite3`, SQLAlchemy, SQLModel, anything. The price of freedom is more code. The next chapters show how libraries take this routine off your hands. How the same thing works in Django is covered in the Django book: [Databases and the ORM](https://nikoriak.dev/notes_chat_app/en/03_database_and_orm/).

## Compared with the previous step { #diff }

```bash
git diff --no-index --stat examples/notes_api/api_12_project/notes_app examples/notes_api/db_01_sqlite_raw/notes_app
```

```text
 .../notes_api/db_01_sqlite_raw/notes_app/db.py     | 65 ++++++++++++++++
 .../notes_app/dependencies.py                      | 12 ++-
 .../notes_app/main.py                              | 33 +++-----
 .../notes_app/request_log.py                       |  8 ++
 .../notes_app/storage.py                           | 91 +++++++++++-----------
 5 files changed, 138 insertions(+), 71 deletions(-)
```

| File | Change |
|---|---|
| `db.py` | **new**: `init_db` (`scope="lifespan"`) and `get_connection` (per request) |
| `storage.py` | dictionary → SQL; the same methods |
| `dependencies.py` | `StorageDep` is now per request |
| `request_log.py` | + `log_sql` |
| `main.py` | only the application's description |
| `routers/notes.py`, `schemas.py` | **no changes**: they are not in the `diff` |

## Try it { #try }

1. Create a note in `/docs`, stop the server, start it again: the note is still there.
2. Comment out `self.conn.commit()` in `create`, create a note (the response will be `201`!), then call `GET /notes`. Where did it go? Put the line back.
3. Open `notes.db` in [DB Browser for SQLite](https://sqlitebrowser.org/) or in your editor's database tool and change a row there. Read it through `GET /notes/{id}`.
4. Run `python sql_injection_demo.py` and come up with your own "tricky" text.
5. Compare `?search=Мол` and `?search=мол`.
6. Delete `notes.db` and restart the server: `init_db` will create the table again.

## Check yourself { #questions }

??? question "Why did the notes disappear after a restart before, and why don't they now?"
    Before, they lived in a dictionary in the memory of the process, which disappears together with the process. Now they are in the `notes.db` file, which isn't going anywhere.

??? question "What will the client see if you forget `commit()` in `create`?"
    A `201` response with a new id, because the code got as far as `return`. But the connection will close without a `COMMIT`, the transaction will be rolled back, and the next `GET` will not find the note.

??? question "Why is a connection opened for every request, while the table is created once?"
    It is enough to create the table before the first request: this is shared preparation (`scope="lifespan"`). A connection, though, is a transaction: every request must have its own, so that the changes of simultaneous requests do not get mixed up.

??? question "Why is `f"%{search}%"` safe, while `f"... WHERE title = '{title}'"` is not?"
    The first builds a **value** that travels as a parameter, separately from the command. The second puts the user's text **into the command itself**, and a quote from that text can change its meaning.

## What's next { #next }

**Growth point.** SQL written by hand is tied to SQLite: `sqlite3.connect`, the `?` signs, `cursor.lastrowid`. But on a server it is usually PostgreSQL. In [chapter 9](09_engine.md) the same SQL will travel through SQLAlchemy: the database address in one string, a connection pool and named parameters.

Documentation: [the `sqlite3` tutorial](https://docs.python.org/3/library/sqlite3.html#sqlite3-tutorial), [transactions in `sqlite3`](https://docs.python.org/3/library/sqlite3.html#sqlite3-controlling-transactions), [dependencies with `yield`](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/), [lifespan dependencies](https://fastapi.tiangolo.com/advanced/lifespan/). SQL for an API (queries, indexes, constraints) is in [SQL Queries for APIs: SELECT, JOIN, GROUP BY, Indexes](../05_databases/sql_for_api.md).

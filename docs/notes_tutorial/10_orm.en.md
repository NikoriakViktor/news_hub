---
title: "SQLAlchemy ORM Tutorial for Beginners: Models and Session"
description: "A SQLAlchemy ORM tutorial with a FastAPI example: a table as a class with Mapped, the session, select, where and order_by, one-column updates, Django compared."
---

# SQLAlchemy ORM Tutorial for Beginners: Models and Session

**In short.** An ORM lets you work with a database through classes: a class is a table, an object is a row, an attribute is a column. In SQLAlchemy you describe a table with `Mapped` and `mapped_column()`, build a query as `select(NoteRow).where(...)`, and the session tracks changes and writes `INSERT` and `UPDATE` for you.

In the previous step you wrote SQL through the Engine. [Trace how an object gets inserted in another project](../05_databases/session_lab.md), then come back to the notes. What will replace the `INSERT` call, and who will now decide when the write happens?

> Route [“Zero to Hero: Notes”](index.md) · chapter 10 of 24 (part 2, database step 3 of 4) · [← 9. SQLAlchemy: Engine and Pool](09_engine.md) · [11. Alembic: Database Migrations →](11_migrations.md)
> Code: [`examples/notes_api/db_03_orm`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_03_orm) — [`notes_app/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/tables.py), [`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/db.py), [`notes_app/storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/storage.py), [`notes_app/schemas.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/schemas.py).
> Theory: [Part V. Databases](../05_databases/README.md#ladder) — the “ladder of abstractions” from `sqlite3` to the ORM; [SQLAlchemy 2.0 async](../05_databases/sqlalchemy_async.md) — the async version for the news aggregator.

> **What you will take away from this chapter.** You will stop writing SQL by hand. The `notes` table will become the class `NoteRow`, rows will become objects with attributes, and queries will become chains like `select(...).where(...).order_by(...)`. You will understand why the project now has two note classes, what a session is, and why SQLAlchemy updates only the changed column on `PATCH`. All of this comes with direct parallels to the Django ORM, which Dmytro already knows.

## Where we are { #where-we-are }

After [chapter 9](09_engine.md) the notes live in a database, and SQLAlchemy is the “translator”: an engine with a pool at startup, a connection from the pool for each request, SQL inside `text(...)` with `:name` parameters. But Dmytro still writes every SQL command himself, and turns every result row into a `Note` by hand with the `row_to_note` function.

## Story: “Add a field, rewrite everything” { #story }

Taras asks: “Could a note have some text too, not just a title?” Dmytro opens `storage.py` and counts what has to change: `CREATE TABLE`, the `SELECT` in `list`, the `SELECT` in `get`, `INSERT ... RETURNING`, `UPDATE`, `row_to_note`. Six places for one field. And in each of them you can make a mistake that you only discover when a request comes in.

??? question "Think: in Django, Dmytro would add the field with one line in `models.py`. How does Django manage without all these SQL commands?"
    A table in Django is a **class**, `class Note(models.Model)`, and the columns are its attributes. From the class, Django itself builds the `CREATE TABLE` and every `SELECT`, `INSERT` and `UPDATE`. And it returns results not as rows but as `Note` **objects** with attributes `note.title`, `note.done`.

    This approach is called **ORM** — Object-Relational Mapping, a “mapping between objects and tables”. SQLAlchemy has its own ORM, and it works in any Python project, not only in Django.

That very step — adding a field — is waiting for us in [chapter 11](11_migrations.md). Here we first move the storage to the ORM, so that a field really can be added with one line.

## Idea: a card cabinet with printed forms { #idea }

In the card cabinet from [chapter 8](08_raw_sql.md#idea), every card is filled in by hand from scratch. An ORM is a **form**: a printed card with the fields “Number”, “Title”, “Done”. Describe the form once, and every new card has the same fields in the same order. And the archivist (SQLAlchemy) knows how to put a form into the cabinet and how to get it back out.

The form is a class. A filled-in form is an object. The drawer is a table.

## Theory: class = table { #theory-model }

[`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/tables.py):

```python
class Base(DeclarativeBase):
    """The common ancestor of all tables: Base.metadata knows about each one."""


class NoteRow(Base):
    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(primary_key=True)          # INTEGER PRIMARY KEY — the database assigns the number
    title: Mapped[str] = mapped_column(String(100))             # VARCHAR(100) NOT NULL: not Optional → NOT NULL
    done: Mapped[bool] = mapped_column(default=False)           # BOOLEAN NOT NULL
```

Next to it, the same thing in Django:

```python
class Note(models.Model):
    title = models.CharField(max_length=100)
    done = models.BooleanField(default=False)
```

| What | Django | SQLAlchemy |
|---|---|---|
| ancestor | `models.Model` | your own `Base(DeclarativeBase)` |
| table name | automatic: `<app>_note` | explicit: `__tablename__ = "notes"` |
| `id` | added for you | written explicitly: `primary_key=True` |
| string up to 100 characters | `CharField(max_length=100)` | `Mapped[str]` + `String(100)` |
| bool with a default | `BooleanField(default=False)` | `Mapped[bool]` + `default=False` |
| may be empty | `null=True` | <code>Mapped[str &#124; None]</code> — the type itself decides `NULL` / `NOT NULL` |

`Mapped[...]` is a type annotation, like in Pydantic. SQLAlchemy reads the column type from it, and whether the column may be `NULL`; and your editor knows that `row.title` is a `str`. In detail: [Declaring Mapped Classes](https://docs.sqlalchemy.org/en/20/tutorial/metadata.html#declaring-mapped-classes). For how the same thing is described in Django, see [Django Models](https://nikoriak.dev/notes_chat_app/en/03_database_and_orm/django_models/) in the Django book.

```mermaid
erDiagram
    notes {
        INTEGER id PK "primary_key=True"
        VARCHAR title "String(100), NOT NULL"
        BOOLEAN done "default=False, NOT NULL"
    }
```

### `NoteRow` ≠ `Note` { #two-classes }

??? question "Think: `schemas.py` already has `Note(BaseModel)` with the same fields `id`, `title`, `done`. Why one more class?"
    Because they do different jobs. `NoteRow` describes how the data **is stored in the database**. `Note` describes what the client **gets in the JSON**. Today the fields match. Tomorrow the table will get a `user_id` or a `password_hash` that the client must not see, and it is exactly the border between the two classes that will keep it from leaking into the response.

| | `NoteRow` (`tables.py`) | `Note` (`schemas.py`) |
|---|---|---|
| library | SQLAlchemy | Pydantic |
| describes | how the data **is stored in the database** | what the client **sees in the JSON** |
| who creates it | the session, when it reads a row from the database | the storage, from a `NoteRow` |
| Django counterpart | a `models.Model` model | a DRF serializer |

The news aggregator does the same with `NewsRow` and `NewsItem` — see the chapter [SQLAlchemy Create Table Example with an Async Engine](../tutorials/03_sqlalchemy_alembic/engine_and_table.md).

## Theory: a table from a class — `create_all` { #theory-create-all }

```python
Base.metadata.create_all(engine)       # CREATE TABLE for every class that is not in the database yet
```

`Base.metadata` is a catalog of all the classes that inherit from `Base`. `create_all` walks through it and runs `CREATE TABLE` for every **missing** table.

??? question "Think: the table already exists, and you added a new field to `NoteRow`. What will `create_all` do?"
    **Nothing.** `create_all` only creates tables that do not exist. It cannot change existing ones: the new column will not appear in the database, and the very first `SELECT` with the new column will fail with the error `no such column`. To change the schema you need **migrations** — [chapter 11](11_migrations.md).

## Theory: the session is a desk with objects on it { #theory-session }

[`db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/db.py):

```python
def get_engine() -> Iterator[Engine]:                          # ONCE, at startup
    engine = create_engine(os.environ.get("DATABASE_URL", "sqlite:///notes.db"))
    Base.metadata.create_all(engine)
    with Session(engine) as session:                           # the first notes, if the table is empty
        if session.scalar(select(func.count()).select_from(NoteRow)) == 0:
            session.add_all([NoteRow(title=title, done=done) for title, done in FIRST_NOTES])
            session.commit()
    try:
        yield engine
    finally:
        engine.dispose()


def get_session(engine: EngineDep) -> Iterator[Session]:      # FOR EVERY request
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
```

A **session** (`Session`) is the “desk” of a single request. You:

- put new objects on it — `session.add(row)`;
- fetch existing ones from the database — `session.get(...)`, `session.scalars(select(...))`;
- change attributes of loaded objects — `row.done = True`;
- mark objects for deletion — `session.delete(row)`;
- and `session.commit()` turns all of this into `INSERT`, `UPDATE`, `DELETE` and saves it **in one transaction**.

If you close the session without `commit()`, everything on the desk gets swept into the trash (a rollback).

The [official FastAPI tutorial](https://fastapi.tiangolo.com/tutorial/sql-databases/#create-a-session-dependency) shows the same structure: one engine, and the session is a dependency with `yield` for every request. The tutorial uses SQLModel, which is SQLAlchemy and Pydantic in one class; `Session`, `select` and `commit` are the same there.

## Theory: queries are methods instead of text { #theory-select }

| Action | Chapter 9: SQL | Chapter 10: ORM | Django ORM |
|---|---|---|---|
| list with search | `SELECT ... WHERE title LIKE :pattern` | `select(NoteRow).where(NoteRow.title.contains(search))` | `Note.objects.filter(title__contains=search)` |
| filter | `AND done = :done` | `.where(NoteRow.done == done)` | `.filter(done=done)` |
| order, page | `ORDER BY id LIMIT :limit OFFSET :skip` | `.order_by(NoteRow.id).offset(skip).limit(limit)` | `.order_by("id")[skip:skip + limit]` |
| one by id | `SELECT ... WHERE id = :id` | `session.get(NoteRow, note_id)` | `Note.objects.get(pk=note_id)` |
| create | `INSERT ... RETURNING` | `session.add(NoteRow(...))` + `commit()` | `Note.objects.create(...)` |
| update | `UPDATE notes SET ...` | `row.done = True` + `commit()` | `note.done = True; note.save()` |
| delete | `DELETE FROM notes WHERE id = :id` | `session.delete(row)` + `commit()` | `note.delete()` |

??? question "Think: is `NoteRow.title.contains(search)` a check in Python that returns `True` or `False`?"
    No. `NoteRow.title` is not a string but a **description of a column**. Operators on it (`==`, `.contains()`, `.desc()`) do not compute a result; they build a **piece of SQL**. So `NoteRow.done == done` does not give `True`/`False`, it gives `notes.done = :done_1`. The query runs only when it is handed to the session: `session.scalars(query)`.

    Django is similar: `Note.objects.filter(...)` does not go to the database right away either — a `QuerySet` is lazy.

For now, two ways to get a result are enough: `session.scalars(query)` gives a list of objects, `session.get(Class, id)` gives one object or `None`. Dmytro looks at the rest below, in ["Going deeper"](#deeper), once the main path already works.

## Code change: `storage.py` { #change-storage }

[`storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/storage.py) is the same class with the same methods, but without a single line of SQL:

```python
class NoteStorage:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list(self, search: str = "", done: bool | None = None, skip: int = 0, limit: int = 10) -> list[Note]:
        query = select(NoteRow).where(NoteRow.title.contains(search))
        if done is not None:
            query = query.where(NoteRow.done == done)
        query = query.order_by(NoteRow.id).offset(skip).limit(limit)
        return [Note.model_validate(row) for row in self.session.scalars(query)]

    def get(self, note_id: int) -> Note | None:
        row = self.session.get(NoteRow, note_id)
        return Note.model_validate(row) if row else None

    def create(self, data: NoteCreate) -> Note:
        row = NoteRow(**data.model_dump())
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return Note.model_validate(row)

    def update(self, note_id: int, changes: dict) -> Note:
        row = self.session.get(NoteRow, note_id)
        for field, value in changes.items():          # changes = {"done": True} — only what the client sent
            setattr(row, field, value)                # row.done = True
        self.session.commit()
        self.session.refresh(row)
        return Note.model_validate(row)

    def delete(self, note_id: int) -> None:
        self.session.delete(self.session.get(NoteRow, note_id))
        self.session.commit()
```

| What | What it does |
|---|---|
| `query = query.where(...)` | the query is built piece by piece, like the SQL string in chapters 8–9, but from methods |
| `session.scalars(query)` | run the query and return `NoteRow` objects |
| `session.get(NoteRow, id)` | find by primary key; if there is none, `None` |
| `NoteRow(**data.model_dump())` | Pydantic model → table object; a new field in both classes will pass through by itself |
| `session.refresh(row)` | after `commit()`, read the row from the database again (the id has already been assigned) |
| `setattr(row, field, value)` | change an attribute — SQLAlchemy remembers exactly what changed |

### `from_attributes`: ORM object → Pydantic model { #from-attributes }

By default Pydantic reads fields from a **dictionary** (`data["title"]`). But a `NoteRow` is an object with attributes (`row.title`). To make `Note.model_validate(row)` work, we turn on `from_attributes` in the model — [`schemas.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/schemas.py) gets one new line:

```python
class Note(BaseModel):
    model_config = ConfigDict(from_attributes=True)     # read fields from the object's attributes: row.id, row.title
    id: int
    title: str
    done: bool
```

Without it, Pydantic refuses:

```text
Input should be a valid dictionary or instance of N [type=model_type, input_value=NoteRow(id=1, title='a', done=False), input_type=NoteRow]
```

Documentation: [Arbitrary class instances](https://docs.pydantic.dev/latest/concepts/models/#arbitrary-class-instances). In DRF the same job is done by `ModelSerializer`: it reads fields from a Django model object.

## Result: SQLAlchemy writes the SQL { #result }

From the folder `examples/notes_api/db_03_orm` (the libraries are the same as in chapter 9):

```bash
fastapi dev
```

The real log of the same requests (in it, `залежність` means “dependency”, `ендпоінт` is “endpoint”, `параметри` are “parameters”, and `тіло` is “body”; the note `"Купити хліб"` is “Buy bread”):

```text
INFO:     Waiting for application startup.
    залежність get_engine: створюємо engine під час старту сервера
    адреса бази(url='sqlite:///notes.db')
    SQL  PRAGMA main.table_info("notes")
    SQL  PRAGMA temp.table_info("notes")
    SQL  CREATE TABLE notes ( id INTEGER NOT NULL, title VARCHAR(100) NOT NULL, done BOOLEAN NOT NULL, PRIMARY KEY (id) )
    SQL  COMMIT
    SQL  SELECT count(*) AS count_1 FROM notes
    SQL  INSERT INTO notes (title, done) VALUES (?, ?) RETURNING id   параметри: ('Купити молоко', 0)
    SQL  INSERT INTO notes (title, done) VALUES (?, ?) RETURNING id   параметри: ('Вивчити FastAPI', 0)
    SQL  INSERT INTO notes (title, done) VALUES (?, ?) RETURNING id   параметри: ('Подзвонити мамі', 1)
    SQL  COMMIT
INFO:     Application startup complete.

──► GET /notes?search=мол
    залежність get_session: відкрили сесію
    ендпоінт list_notes(page=Pagination(skip=0, limit=10), search='мол', done=None)
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE (notes.title LIKE '%' || ? || '%') ORDER BY notes.id LIMIT ? OFFSET ?   параметри: ('мол', 10, 0)
◄── 200 GET /notes?search=мол · 25.0 мс
    залежність get_session: закриваємо сесію

──► POST /notes   тіло: {"title": "Купити хліб"}
    залежність get_session: відкрили сесію
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False))
    SQL  INSERT INTO notes (title, done) VALUES (?, ?)   параметри: ('Купити хліб', 0)
    SQL  COMMIT
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
◄── 201 POST /notes · 53.2 мс
    залежність get_session: закриваємо сесію

──► PATCH /notes/4   тіло: {"done": true}
    залежність get_session: відкрили сесію
    залежність get_note_or_404(note_id=4)
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
    ендпоінт update_note(changes=NoteUpdate(title=None, done=True), note=Note(id=4, title='Купити хліб', done=False))
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
    SQL  UPDATE notes SET done=? WHERE notes.id = ?   параметри: (1, 4)
    SQL  COMMIT
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
◄── 200 PATCH /notes/4 · 32.1 мс
    залежність get_session: закриваємо сесію

──► DELETE /notes/4
    залежність get_session: відкрили сесію
    залежність get_note_or_404(note_id=4)
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
    ендпоінт delete_note(note=Note(id=4, title='Купити хліб', done=True))
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
    SQL  DELETE FROM notes WHERE notes.id = ?   параметри: (4,)
    SQL  COMMIT
◄── 204 DELETE /notes/4 · 28.1 мс
    залежність get_session: закриваємо сесію
```

What we can see here:

1. **`create_all` asks first** whether the table already exists (`PRAGMA table_info`), and only then runs `CREATE TABLE`, built from the `NoteRow` class: `VARCHAR(100)` from `String(100)`, `BOOLEAN` from `Mapped[bool]`, `NOT NULL` because the types have no `None`.
2. **`'мол'` went as a parameter** (it is the start of the Ukrainian word for “milk”): `LIKE '%' || ? || '%'` — SQLAlchemy glues `%` to the parameter in the SQL itself. The ORM protects you from injection on its own, just like the Django ORM.
3. **`POST`: `INSERT`, `COMMIT`, and then a `SELECT`** — that is `session.refresh(row)` reading the row it has just saved.

??? question "Think: in chapters 8–9 a `PATCH` with the body `{"done": true}` gave `UPDATE notes SET title = ?, done = ?`. What is in the log now, and why?"
    `UPDATE notes SET done=? WHERE notes.id = ?` — just one column. The session watches every loaded object and remembers which attributes have changed since loading. We changed only `row.done`, so only `done` ended up in the `UPDATE`. We did not write a single line for this: the ORM itself knows what changed.

The same `PATCH /notes/4` from the log, step by step — what is lying on the session's “desk” at each moment:

```mermaid
flowchart TD
    subgraph S1["session.get(NoteRow, 4)"]
        direction LR
        a1["SELECT ... WHERE<br>notes.id = 4"] --> a2["row: id=4, 'Buy bread'<br>done=False"]
    end
    subgraph S2["setattr(row, 'done', True)"]
        direction LR
        b1["row.done = True"] --> b2["the session remembers:<br>done has changed"]
    end
    subgraph S3["session.commit()"]
        direction LR
        c1["UPDATE notes SET done=?<br>parameters: (1, 4)"] --> c2["COMMIT"]
    end
    subgraph S4["session.refresh(row)"]
        direction LR
        d1["SELECT ... WHERE<br>notes.id = 4"] --> d2["Note(id=4, done=True)<br>→ JSON 200"]
    end
    S1 --> S2 --> S3 --> S4
    class a1,a2,b1,d1 step;
    class b2 warning;
    class c1,c2 step;
    class d2 success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

### Trap: ids without `AUTOINCREMENT` get reused { #id-reuse }

The table from chapter 8 had `INTEGER PRIMARY KEY AUTOINCREMENT`. The table created by `create_all` is just `INTEGER NOT NULL ... PRIMARY KEY (id)`. You can see the difference if you create a note, delete it and create another one (output on a fresh database; chapter 8 with `AUTOINCREMENT` is on the left, chapter 10 without it is on the right):

```text
розділ 8, db_01_sqlite_raw (AUTOINCREMENT):     розділ 10, db_03_orm (без AUTOINCREMENT):
POST   → {"id":4,"title":"Не забути паспорт"}    POST   → {"id":4,"title":"А"}
DELETE /notes/4 → 204                           DELETE /notes/4 → 204
POST   → {"id":5,"title":"Знову"}               POST   → {"id":4,"title":"Б"}
```

Without `AUTOINCREMENT`, SQLite hands out “the largest existing id + 1”, so the number of a just-deleted last note comes back. With `AUTOINCREMENT`, SQLite remembers all the numbers it has given out ([SQLite Autoincrement](https://www.sqlite.org/autoinc.html)). PostgreSQL never repeats numbers.

??? question "Think: why is this dangerous for an API?"
    Taras's client has cached “note 4 — Buy bread”. The note was deleted, another one was created, and now there is a completely different note at `/notes/4`. So you cannot treat an id as a “counter of created notes”, or as a guarantee that this is “the same” note, if the note could have been deleted.

## See it with your own eyes: the `/` page { #debug-page }

Taras looks at the log above and says honestly: “I'm lost. Which part is my request, and which part is SQL? And why does one note take three commands?” The log is correct, but it is a wall of text: to understand one request, you have to read twenty lines.

It is like a supermarket receipt versus a map of the store. The receipt tells you everything, but line by line. On the map you see at once which departments you walked through and where you stopped.

The step's `/` page draws such a map for every request. In the folder [`db_03_orm`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_03_orm) run `fastapi dev` and open http://127.0.0.1:8000/. If the server crashes on Windows with `DLL load failed while importing _cache_key_cy`, the fix and how to run it through WSL are in [chapter 9](09_engine.md#result).

On the left is an ordinary notes app: add, search, filter, mark as done (the checkbox), rename (double click), delete. Every action is a request to the same API as in `/docs`. On the right is **the path of that request**: HTTP request → FastAPI: route → Pydantic: input → Dependencies → Endpoint → Storage → SQLAlchemy → Database → Pydantic: output → JSON. On the page it looks like this:

```text
1 HTTP-запит → 2 FastAPI: маршрут → 3 Pydantic: вхід → 4 Залежності → 5 Ендпоінт → 6 Сховище → SQLAlchemy → 7 База → 8 Pydantic: вихід → JSON
```

The layers the request has passed are green. The layer where it stopped is red. Under the strip there are three panels: ① the request (method, address, body), ② what the server did (dependencies, endpoint, every SQL command with its parameters), ③ the response (status, time, JSON). The block «А що буде, якщо…» (“What happens if…”) sends bad requests by itself, so you can see where they stop.

??? question "Think: a `POST` with an empty title, `{"title": ""}`. Which layer will it reach, and how many SQL commands will it run?"
    It reaches Pydantic: `title` has `min_length=1`, so the endpoint is not called and there is zero SQL. But the session has already been opened: FastAPI prepares the `get_session` dependency before it checks the body. The real steps are below.

The real steps of four requests from the console (the page shows the same; `відкрили сесію` is “opened the session”, `закриваємо сесію` is “closing the session”, and the last line says “not a single step: FastAPI answered by itself”):

```text
201 POST /notes  тіло: {"title": "Купити хліб"}
    залежність get_session: відкрили сесію
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False))
    SQL  INSERT INTO notes (title, done) VALUES (?, ?)   параметри: ('Купити хліб', 0)
    SQL  COMMIT
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
    залежність get_session: закриваємо сесію

422 POST /notes  тіло: {"title": ""}
    залежність get_session: відкрили сесію
    залежність get_session: закриваємо сесію

404 GET /notes/999
    залежність get_session: відкрили сесію
    залежність get_note_or_404(note_id=999)
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (999,)
    залежність get_session: закриваємо сесію

404 GET /nothing
    (жодного кроку: FastAPI відповів сам)
```

What this shows:

| Request | Where it stopped | SQL |
|---|---|---|
| `POST {"title": "Купити хліб"}` | made it to the end | 3: `INSERT`, `COMMIT`, `SELECT` (that is `session.refresh(row)`) |
| `POST {"title": ""}` | Pydantic: `min_length=1` | 0: the session was already open, but the endpoint was not called |
| `GET /notes/999` | the `get_note_or_404` dependency | 1: looked in the database, did not find it → 404 |
| `GET /nothing` | the route | 0: our code was not called at all |

The same four requests the way the page colors them: green means the layer was passed, red means the request stopped here.

```mermaid
flowchart TD
    subgraph R1["201 POST /notes · 'Buy bread'"]
        direction LR
        p1["route"] --> p2["get_session<br>Pydantic: input"] --> p3["create_note"] --> p4["INSERT, COMMIT,<br>SELECT → id=4"]
    end
    subgraph R2["422 POST /notes · ''"]
        direction LR
        q1["route"] --> q2["get_session"] --> q3["Pydantic: input<br>min_length=1"]
    end
    subgraph R3["404 GET /notes/999"]
        direction LR
        r1["route"] --> r2["get_session"] --> r3["get_note_or_404<br>SELECT id=999"]
    end
    subgraph R4["404 GET /nothing"]
        direction LR
        s1["route<br>not found"]
    end
    R1 --> R2 --> R3 --> R4
    class p1,p2,p3,p4,q1,q2,r1,r2 success;
    class q3,r3,s1 error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

??? question "Think: both requests returned 404. How can a client tell “no such address” from “no such note”?"
    By the status, it can't. The difference is in the body: `{"detail": "Not Found"}` comes from FastAPI itself, while `{"detail": "Нотатку 999 не знайдено"}` (“Note 999 not found”) comes from our `get_note_or_404` dependency. On the page you can also tell by the steps: in the first case there are none at all, in the second there is a `SELECT`.

How it is done. `routers/notes.py` did not change by a single line. `request_log.py` was already collecting the steps of a request for the console; now it also remembers the last 50 requests and adds an `X-Trace-Id` header to the response — the request number. `debug_page.py` serves the `/` page and the steps of a request by that number (`/debug/traces/{id}`). You won't see these addresses in `/docs`: this is a tool for you, not part of the notes API.

## Going deeper: sessions and query results { #deeper }

The notes already work through the ORM. If you are reading this for the first time, you can jump to the [limits of the ORM](#limits) and come back here when you run into `sessionmaker` or `execute` in someone else's code.

### Why `PATCH` reads the same note twice { #identity-map }

Taras looks at the [project log](#result) again and finds two identical `SELECT`s in `PATCH /notes/4`, even before the `UPDATE`:

— You've just read note 4. Why ask the database again?

Dmytro is surprised too: he has read that a session remembers loaded objects. That is true. A session has an **identity map** — “one table row = one object”. A repeated `session.get` with the same id returns the same object without SQL. But there is a condition, and Dmytro tests it on SQLAlchemy 2.1.10. First he keeps the row in a variable (“the same object: True”, one `SELECT`); then nobody holds the row (zero objects in the session after the function, two `SELECT`s):

```text
тримаємо рядок у змінній: той самий об'єкт: True | SELECT: 1
об'єктів у сесії після функції: 0
рядок ніхто не тримає | SELECT: 2
```

??? question "Think: `NoteStorage.get` returns `Note.model_validate(row)`. What happens to `row` itself when the method ends?"
    Nobody refers to it anymore. A session holds unchanged objects by a **weak** reference: it remembers an object only while someone else still needs it. The method returned a Pydantic model, `row` disappeared from memory, and the next `session.get` honestly goes to the database.

So the `get_note_or_404` dependency read the row, handed over a `Note` copy and let the row go, and `storage.update` reads it afresh. For the notes API this is a cheap `SELECT` by primary key, and the clean border “only Pydantic models go outside” is worth it. But a changed object that is not saved yet will not be let go: the session holds on to it tightly until `commit()`.

### `sessionmaker`: a session factory { #sessionmaker }

In our step, a session is opened in two places: `get_engine` (the first notes) and `get_session` (every request). Both simply use `Session(engine)`. As long as the session has no settings, that is enough.

But now Dmytro wants objects not to “forget” their attributes after `commit()`: `Session(engine, expire_on_commit=False)`. This has to be added in every place where a session is opened. Forget it in one, and one part of the application behaves differently from the rest.

Remember the coffee shop: the barista does not set up the coffee machine before every cup. The grind and the temperature were set **once**, and then the machine makes as many identical cups as you like. In SQLAlchemy, such a “machine for sessions” is the `sessionmaker` **factory**.

Before changing the project, Dmytro tries the factory in the lab ([`05_sessionmaker.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/05_sessionmaker.py)). The factory is created once, next to the engine, and the dependency takes a new session from it for every request:

=== "Sync"

    ```python
    from sqlalchemy.orm import sessionmaker

    SessionLocal = sessionmaker(sync_engine, expire_on_commit=False)          # the factory: created once


    def get_session() -> Iterator[Session]:
        """A new session for every request; after the response, with closes it (anything unsaved is rolled back)."""
        with SessionLocal() as session:
            yield session


    @app.post("/notes", status_code=201)
    def create_note(data: NoteIn, session: SessionDep) -> NoteOut:
        """Django: Note.objects.create(title=...). After commit() the fields are read from memory."""
        note = Note(title=data.title)
        session.add(note)
        session.commit()
        return NoteOut.model_validate(note)
    ```

=== "Async"

    ```python
    from sqlalchemy.ext.asyncio import async_sessionmaker

    AsyncSessionLocal = async_sessionmaker(async_engine, expire_on_commit=False)


    async def get_async_session() -> AsyncIterator[AsyncSession]:
        async with AsyncSessionLocal() as session:
            yield session


    @app.get("/notes/async")
    async def list_notes_async(session: AsyncSessionDep) -> list[NoteOut]:
        notes = (await session.scalars(select(Note).order_by(Note.id))).all()
        return [NoteOut.model_validate(n) for n in notes]
    ```

For comparison, the same application also has a dependency without a factory, `get_plain_session` with `Session(sync_engine)`, and a helper endpoint `GET /factory` that shows both sessions ([`sessionmaker_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/sessionmaker_sqlite.txt); `SQL-запитів` in the output is the number of SQL queries):

```text
──► GET /factory
◄── 200 · SQL-запитів: 0
    {
      "Session(engine)": "Session",
      "SessionLocal()": "Session",
      "expire_on_commit": {"Session(engine)": true, "SessionLocal()": false}
    }
```

`SessionLocal()` gives an **ordinary** `Session`, the same class as `Session(engine)`. The only difference is in the settings: the session from the factory already has `expire_on_commit` set to `False`.

And what does this setting change for the API? Dmytro creates two notes: the first through the factory session (`POST /notes`), the second through `Session(engine)` (`POST /notes/plain`, the code is the same):

```text
──► POST /notes   тіло: {"title": "Купити молоко"}
    SQL  BEGIN (implicit)
    SQL  INSERT INTO notes (title) VALUES (?)
    SQL  [generated in 0.00011s] ('Купити молоко',)
    SQL  COMMIT
◄── 201 · SQL-запитів: 1
    {"title": "Купити молоко", "id": 1}

──► POST /notes/plain   тіло: {"title": "Вивчити FastAPI"}
    SQL  BEGIN (implicit)
    SQL  INSERT INTO notes (title) VALUES (?)
    SQL  [cached since 0.01511s ago] ('Вивчити FastAPI',)
    SQL  COMMIT
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title 
         FROM notes 
         WHERE notes.id = ?
    SQL  [generated in 0.00014s] (2,)
    SQL  ROLLBACK
◄── 201 · SQL-запитів: 2
    {"title": "Вивчити FastAPI", "id": 2}
```

The response is the same, but the price is different: 1 SQL query versus 2. After `commit()`, a session with `expire_on_commit=True` (the default in `Session(engine)`) marks the object's attributes as stale. `NoteOut.model_validate(note)` reads `note.title`, and the session goes to the database for a fresh row: a new transaction, `SELECT … WHERE notes.id = ?`, and at the end of the request a `ROLLBACK`, because nobody committed after that. A session that was closed without `commit()` ends with a `ROLLBACK`, just like the connection from [chapter 9](09_engine.md#theory-echo).

The async version (`async_sessionmaker`, `async with`, `await`) behaves the same way:

=== "SQLite"

    ```text
    ──► GET /notes/async
        SQL  BEGIN (implicit)
        SQL  SELECT notes.id, notes.title 
             FROM notes ORDER BY notes.id
        SQL  [generated in 0.00034s] ()
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [{"title": "Купити молоко", "id": 1}, {"title": "Вивчити FastAPI", "id": 2}]
    ```

=== "PostgreSQL"

    ```text
    ──► GET /notes/async
        SQL  select pg_catalog.version()
        SQL  [raw sql] ()
        SQL  select current_schema()
        SQL  [raw sql] ()
        SQL  show standard_conforming_strings
        SQL  [raw sql] ()
        SQL  BEGIN (implicit)
        SQL  SELECT notes.id, notes.title 
             FROM notes ORDER BY notes.id
        SQL  [generated in 0.00009s] ()
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [{"title": "Купити молоко", "id": 1}, {"title": "Вивчити FastAPI", "id": 2}]
    ```

The async endpoint sees both notes written by the sync sessions: both engines look at the same database. On PostgreSQL there are three service queries before `BEGIN`: this is the first connection of the async engine, as in [chapter 9](09_engine.md#theory-echo). The news aggregator will need async sessions in [SQLAlchemy 2.0 async](../05_databases/sqlalchemy_async.md).

```mermaid
graph LR
    F["SessionLocal = sessionmaker(engine,<br>expire_on_commit=False)"]
    F -->|"SessionLocal()"| S1["session of request 1<br>expire_on_commit=False"]
    F -->|"SessionLocal()"| S2["session of request 2<br>expire_on_commit=False"]
    F -->|"SessionLocal()"| S3["session for the first notes<br>expire_on_commit=False"]
    class F warning;
    class S1,S2,S3 success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

#### Trap: one name for the factory and the session { #sessionmaker-name }

Dmytro wants to check the database connection right at startup. At module level he writes a “quick check”, and then the dependency. Both lines look neat, because the name is one and the same:

??? question "Think: what will an endpoint that takes its session from this dependency answer?"
    ```python
    session = sessionmaker(sync_engine)
    with quiet(), session() as session:     # “check the connection at startup”; after this line, session is already a session
        pass


    def get_session_module_name() -> Iterator[Session]:
        with session() as s:                # session here is the session from the line above, not the factory
            yield s
    ```

    `quiet()` only turns off SQL printing. The endpoint `GET /a` takes its session from `get_session_module_name`, and it answers **every** request like this (`помилка в ендпоінті` means “error in the endpoint”):

    ```text
    ──► GET /a
        помилка в ендпоінті: TypeError: 'Session' object is not callable
    ◄── 500 · SQL-запитів: 0
        Internal Server Error
    ```

    `with session() as session` took the factory, made a session from it and **put the session under the same name**. The factory is gone, and a session cannot be called like a function. Meanwhile, the application starts without errors: only the dependency fails, when the first request arrives.

And if you rename the variable inside the dependency to that same `session` — `with session() as session: yield session` — the error is different, but it still happens on every request (`GET /b`):

```text
──► GET /b
    помилка в ендпоінті: UnboundLocalError: cannot access local variable 'session' where it is not associated with a value
◄── 500 · SQL-запитів: 0
    Internal Server Error
```

Python sees the assignment `as session` in the function and treats `session` as a **local** variable throughout the function. So the `session()` call refers to a local variable that has not been given a value yet.

```mermaid
flowchart TD
    subgraph A["session = sessionmaker(engine)"]
        direction LR
        a1["session"] --> a2["factory"]
    end
    subgraph B["with session() as session"]
        direction LR
        b1["session()"] --> b2["a new Session"] --> b3["session is<br>now a session"]
    end
    subgraph C["GET /a: session() in the dependency"]
        direction LR
        c1["a Session<br>cannot be called"] --> c2["TypeError<br>→ 500"]
    end
    A --> B --> C
    class a1,a2,b1,b2 step;
    class b3 warning;
    class c1,c2 error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

That is why the factory gets a different name from the session: `SessionLocal`, `session_factory`.

### `execute` or `scalars`: what a query returns { #scalars }

In [chapter 9](09_engine.md) Dmytro ran everything through `execute`. Now the list of notes in `storage.py` is `session.scalars(query)`. Why not the familiar `execute`? Dmytro tests this where a mistake hurts the most: in an endpoint with a `response_model`. The lab ([`08_results.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/08_results.py)) has three notes, and the endpoint promises to return `list[NoteOut]`:

```python
@app.get("/notes/rows")
def notes_rows(session: SessionDep) -> list[NoteOut]:
    rows = session.execute(select(NoteRow)).all()
    show("execute().all()", rows)
    print("    rows[0]:", rows[0], "| тип:", type(rows[0]).__name__, "| rows[0][0]:", rows[0][0])
    return rows                                           # a Row has no id and title → the response will not pass validation
```

`show(...)` prints what Python got in the endpoint, before FastAPI turns it into JSON ([`results_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/results_sqlite.txt); `у Python` is “in Python”, `тип` is “type”). The three notes are `"Купити молоко"` (“Buy milk”), `"Вивчити FastAPI"` (“Learn FastAPI”) and `"Подзвонити мамі"` (“Call Mum”):

```text
──► GET /notes/rows
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done 
         FROM notes
    SQL  [generated in 0.00009s] ()
    у Python (execute().all()): [(NoteRow(id=1, title='Купити молоко'),), (NoteRow(id=2, title='Вивчити FastAPI'),), (NoteRow(id=3, title='Подзвонити мамі'),)]
    rows[0]: (NoteRow(id=1, title='Купити молоко'),) | тип: Row | rows[0][0]: NoteRow(id=1, title='Купити молоко')
    SQL  ROLLBACK
    помилка в ендпоінті: ResponseValidationError: 6 validation errors:
        перша: missing ('response', 0, 'id') — Field required
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

See the comma in `(NoteRow(...),)`? It is a tuple with one element. `execute` always returns **rows** (`Row`), like a table with columns, even when there is only one column. The note lies inside the row, like a letter in an envelope. The SQL worked correctly, but the client got a `500`: Pydantic looked for `id` and `title` in every element and did not find them on the envelope — two errors for each of the three notes, six in total.

`scalars()` opens the envelopes: it takes the **first** element from each row. The endpoint `GET /notes` does this in both ways:

```python
show("execute(...).scalars().all()", session.execute(select(NoteRow).order_by(NoteRow.id)).scalars().all())
notes = session.scalars(select(NoteRow).order_by(NoteRow.id)).all()   # the same, but shorter
```

```text
──► GET /notes
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done 
         FROM notes ORDER BY notes.id
    SQL  [generated in 0.00006s] ()
    у Python (execute(...).scalars().all()): [NoteRow(id=1, title='Купити молоко'), NoteRow(id=2, title='Вивчити FastAPI'), NoteRow(id=3, title='Подзвонити мамі')]
    SQL  SELECT notes.id, notes.title, notes.done 
         FROM notes ORDER BY notes.id
    SQL  [cached since 0.0004487s ago] ()
    у Python (session.scalars(...).all()): [NoteRow(id=1, title='Купити молоко'), NoteRow(id=2, title='Вивчити FastAPI'), NoteRow(id=3, title='Подзвонити мамі')]
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    [
      {"id": 1, "title": "Купити молоко"},
      {"id": 2, "title": "Вивчити FastAPI"},
      {"id": 3, "title": "Подзвонити мамі"}
    ]
```

Now the list holds the notes themselves, and `NoteOut` (with `from_attributes`, see [above](#from-attributes)) reads `id` and `title` from each one. `SQL-запитів: 2` (two SQL queries) is only because the endpoint ran the query twice for comparison.

??? question "Think: what will `session.scalars(select(NoteRow.id, NoteRow.title))` return?"
    Only the first column, and the titles will be silently lost. `scalars` is for queries with **one** column or one class. For several columns use `execute`, or `.mappings()` to get a row as a dictionary. The endpoints `GET /notes/columns` and `GET /notes-mappings` show all three variants:

    ```text
        у Python (execute(select(id, title))): [(1, 'Купити молоко'), (2, 'Вивчити FastAPI'), (3, 'Подзвонити мамі')]
    ```

    ```text
        у Python (scalars(select(id, title))): [1, 2, 3]
    ```

    ```text
        у Python (mappings().first()): {'id': 1, 'title': 'Купити молоко'}
    ```

    Interestingly, `GET /notes/columns` returns exactly the tuples from `execute` and still answers `200`: a row with two columns is a `Row` with attributes `id` and `title`, and `from_attributes` will read them. The envelope got in the way only when a whole object was lying inside it.

Here is what happens to the first row in each of the three queries:

```mermaid
flowchart TD
    subgraph A["execute(select(NoteRow))"]
        direction LR
        a1["Row<br>(NoteRow(id=1),)"] --> a2[".all()"] --> a3["tuples<br>with a note inside"]
    end
    subgraph B["scalars(select(NoteRow))"]
        direction LR
        b1["Row<br>(NoteRow(id=1),)"] --> b2["first<br>element"] --> b3["NoteRow(id=1,<br>title='Buy milk')"]
    end
    subgraph C["scalars(select(NoteRow.id, NoteRow.title))"]
        direction LR
        c1["Row<br>(1, 'Buy milk')"] --> c2["first<br>element"] --> c3["1<br>title is lost"]
    end
    A --> B --> C
    class a1,a2,b1,b2,c1,c2 step;
    class a3 warning;
    class b3 success;
    class c3 error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

It is the same with raw SQL. In `GET /notes/raw-ids`, `execute(text("SELECT id FROM notes ORDER BY id")).all()` gives `[(1,), (2,), (3,)]`, and with `.scalars().all()` the endpoint returns `[1, 2, 3]`.

#### One note: `first`, `one`, `get` { #one-result }

A list is simple. But when you need **one** note, something else matters: what happens if there are zero rows, or several? Here the methods behave differently, and in an API that difference is the difference between a `404` and a `500`. Each method in `08_results.py` has its own endpoint, on the same three notes (“Call Mum” is the only one that is done):

| Method | Request | Response | Django counterpart |
|---|---|---|---|
| `session.scalar(select(func.count()).select_from(NoteRow))` | `GET /notes/count` | `200 {"count": 3}` | `Note.objects.count()` |
| `session.scalars(...).first()` | `GET /notes/first-done` | `200 {"id": 3, "title": "Подзвонити мамі"}` | `.first()` |
| `session.scalars(...).one_or_none()` | `GET /notes/2` | `200 {"id": 2, "title": "Вивчити FastAPI"}` | `.filter(...).first()`: no row — `None`; but with several rows `.one_or_none()` raises an error, while `.first()` takes the first one |
| `.one_or_none()`, no rows | `GET /notes/99` | `None` → the endpoint itself raises `404 {"detail": "Нотатку не знайдено"}` (“Note not found”) | `get_object_or_404` |
| `session.get(NoteRow, 99)` — by primary key | `GET /notes/99/get` | `None` → `404`, the same way | `.filter(pk=99).first()`; together with the `404` — `get_object_or_404(Note, pk=99)` |
| `.one()`, no rows | `GET /notes/99/one` | `NoResultFound: No row was found when one was required` → `500` | `.get(...)` → `Note.DoesNotExist` |
| `.one()`, several rows | `GET /notes-one` | `MultipleResultsFound: Multiple rows were found when exactly one was required` → `500` | `.get(...)` → `MultipleObjectsReturned` |

SQLAlchemy knows nothing about HTTP: it is the endpoint that decides on a `404` when it gets `None`. And an exception from `.one()` that nobody caught becomes a faceless `500` for the client:

```text
──► GET /notes/99/one
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done 
         FROM notes 
         WHERE notes.id = ?
    SQL  [cached since 0.0118s ago] (99,)
    SQL  ROLLBACK
    помилка в ендпоінті: NoResultFound: No row was found when one was required
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

How to choose:

```mermaid
flowchart TD
    Q1{"searching by<br>primary key?"} -->|yes| G["session.get(NoteRow, 99)<br>none → None"]
    Q1 -->|no| Q2{"a single number,<br>like count?"}
    Q2 -->|yes| SC["session.scalar(...)<br>→ 3"]
    Q2 -->|no| Q3{"several rows:<br>is that an error in the data?"}
    Q3 -->|yes| Q4{"zero rows:<br>also an error?"}
    Q4 -->|yes| ONE[".one()<br>NoResultFound / MultipleResultsFound"]
    Q4 -->|no| OON[".one_or_none()<br>→ None"]
    Q3 -->|no| FIRST[".first()<br>the first one or None"]
    class Q1,Q2,Q3,Q4 decision;
    class G,SC,OON,FIRST success;
    class ONE warning;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

In `storage.py` Dmytro uses `session.get`: a note is only ever looked up by id, and the `get_note_or_404` dependency turns `None` for a missing one into a `404`.

## What the ORM does not solve { #limits }

| Pain | Why the ORM won't help | Where the solution is |
|---|---|---|
| a new field in the class, but not in the database | `create_all` does not change existing tables | migrations, [chapter 11](11_migrations.md) |
| a forgotten `commit()` | the session silently rolls the changes back | the rule “whoever changes, commits” (`commit()`) and a test |
| extra queries | the ORM obediently writes SQL, but does not ask whether there is too much of it | look at the log; for relationships — [chapter 11+](11b_whole_project.md#loading) |
| bad data from the client | the database will refuse late and in its own language | Pydantic at the entrance, [chapter 5](05_rules_docs.md) |

## Summary and rule { #rule }

- A table is described by a class (`NoteRow(Base)`), columns by `Mapped[...]` + `mapped_column(...)`.
- The table class (`NoteRow`) and the API model (`Note`) are different classes with different jobs; the bridge between them is `from_attributes=True`.
- `create_all` creates only missing tables.
- One session per request; `commit()` saves the changes, in one transaction. Settings shared by all sessions go in one place, `sessionmaker` (["Going deeper"](#sessionmaker)).
- Objects — `session.scalars(...)`, rows with several columns — `session.execute(...)`; one note by id — `session.get(...)`.
- Queries are `select(...)` with `.where`, `.order_by`, `.offset`, `.limit`; values always go as parameters.
- The router did not change this time either.

## How Django does it { #django }

| What | Django | Here |
|---|---|---|
| table description | `models.py`, `class Note(models.Model)` | `tables.py`, `class NoteRow(Base)` |
| who manages database access | Django manages the connections | `get_session` with `yield` passes the session |
| selecting | `Note.objects.filter(...)` builds a lazy `QuerySet` | `select(NoteRow).where(...)` builds the query, `session.scalars(...)` runs it |
| save a new note | `note.save()` performs the insert | `session.add(row)` schedules the insert, `flush()` performs it |
| update a loaded note | `note.save(update_fields=["done"])` updates the chosen field | the session tracks changes and builds the `UPDATE` during `flush` |
| model → JSON | `ModelSerializer` (DRF) | `Note.model_validate(row)` (`from_attributes`) |
| see the SQL | `print(queryset.query)` | `print(select(...))` |
| create tables | `migrate` | `create_all` (new tables only) → migrations in chapter 11 |

### Active Record and Data Mapper { #patterns }

Dmytro called `note.save()` and got a key. In SQLAlchemy the key appears after `session.flush()`: it sends the `INSERT` but does not `commit` yet. Can each of these inserts be undone? To answer, find out whether the transaction has ended.

| Question | Django ORM | SQLAlchemy |
|---|---|---|
| Who has the method that writes? | In the **Active Record** style, the model itself has it — `note.save()` | **Data Mapper** links the class and the table, and `Session` coordinates the changes as a **Unit of Work** |
| When does the database receive the changes? | During `save()`. With ordinary autocommit, outside a transaction block, a successful insert is also committed | During `flush()`. It can happen automatically before an ORM query. `commit()` first sends the changes that have not been written yet |
| How do you group changes? | `with transaction.atomic():` | `with session.begin():` on a new session, or explicit `commit()` and `rollback()` at the boundary of the operation |
| What happens to dependent rows? | Depends on `on_delete` on the relationship | Depends on the ORM cascades, `passive_deletes` and the database constraints |

[Compare the same two inserts in Django and SQLAlchemy](../05_databases/orm_architecture.md). Try to change the result by moving the transaction boundary, without replacing the ORM.

??? question "Think: Dmytro creates an order and a payment, and then the delivery fails with an error. What stays in the database in Django without `atomic()`, and in SQLAlchemy without `commit()`?"
    In Django, the order and the payment: each `create()` is committed on its own (autocommit). In the SQLAlchemy example, the session closes without committing. The unsaved changes are discarded, and the open database transaction is rolled back. You can see both results in the [infographic](orm_compare.html#tcl).

```mermaid
graph LR
    subgraph DJ["Django, without atomic()"]
        direction TB
        d1["create(title=<br>'Order')"] --> d2["autocommit"] --> d3["create(title=<br>'Payment')"] --> d4["autocommit"] --> d5["RuntimeError:<br>delivery failed"] --> d6["in the database: Order,<br>Payment"]
    end
    subgraph SA["SQLAlchemy, without commit()"]
        direction TB
        s1["add(Note(title=<br>'Order'))"] --> s2["add(Note(title=<br>'Payment'))"] --> s3["RuntimeError:<br>delivery failed"] --> s4["session closes without committing"] --> s5["in the database:<br>nothing"]
    end
    DJ ~~~ SA
    class d1,d3,s1,s2 step;
    class d2,d4 warning;
    class d5,s3 error;
    class d6 error;
    class s4 step;
    class s5 success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Neither result is “right” by itself: an order without a delivery may be exactly what you need. But in SQLAlchemy you get “all or nothing” without a single line of code, and in Django only if you remember about `atomic()`.

Here Dmytro has one table. If you want to see these two characters in a real project, go to [chapter 11+](11b_whole_project.md) and the **infographic [Django ORM and SQLAlchemy](orm_compare.html)**. There, **all** the tables of a Django notes project move to SQLAlchemy — notebooks, tags, M:N, reminders, to-do and shopping lists — and go through the five sublanguages of SQL (DDL, DML, DQL, TCL, DCL) on PostgreSQL. You will also find `Mapped`, `mapped_column()` and `relationship()` there, the column types of both ORMs and what they turn into in the database. Every class, SQL command and database answer comes from a real run. The code is in [`examples/orm_compare`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare). A full overview of the Django ORM is in the Django book: [Django ORM](https://nikoriak.dev/notes_chat_app/en/03_database_and_orm/django_orm_full/).

## Compared with the previous step { #diff }

```bash
git diff --no-index --stat examples/notes_api/db_02_engine_text/notes_app examples/notes_api/db_03_orm/notes_app
```

```text
 .../notes_app/db.py                                |  66 ++++++--------
 .../notes_app/dependencies.py                      |   8 +-
 .../notes_app/main.py                              |  19 ++--
 .../notes_app/schemas.py                           |  10 ++-
 .../notes_app/storage.py                           | 100 ++++++++++-----------
 .../notes_api/db_03_orm/notes_app/tables.py        |  32 +++++++
 6 files changed, 131 insertions(+), 104 deletions(-)
```

| File | Change |
|---|---|
| `tables.py` | **new**: `Base`, `NoteRow` |
| `db.py` | `create_all`; `get_session` instead of `get_connection` |
| `storage.py` | `select()`, `session.get/add/delete/commit` instead of SQL |
| `schemas.py` | `Note`: `from_attributes=True` |
| `routers/notes.py` | **no changes** |

## Try it { #try }

1. Compare `storage.py` in chapters 9 and 10: where did the SQL go? What replaced `row_to_note`?
2. `PATCH` only the `title` — the console shows `UPDATE notes SET title=?`.
3. Add a field `content: Mapped[str] = mapped_column(default="")` to `NoteRow`, restart the server with **the same** `notes.db` and open `GET /notes`. Read the error and put everything back. This is the problem of chapter 11.
4. In a Python console, from the step's folder:

    ```python
    from sqlalchemy import select
    from notes_app.tables import NoteRow
    print(select(NoteRow).where(NoteRow.done == False).order_by(NoteRow.id))
    ```

    Calling `print` on a query shows the SQL it will produce, like `print(queryset.query)` in Django.

## Check yourself { #questions }

??? question "How does `session.execute(select(NoteRow))` differ from `session.scalars(select(NoteRow))`?"
    `execute` returns `Row` rows — tuples `(NoteRow,)`. `scalars` takes the first element from each row and gives the `NoteRow` objects themselves. With several columns, `scalars` keeps only the first one.

??? question "Why use `sessionmaker` if `Session(engine)` works anyway?"
    To set the session settings (for example `expire_on_commit=False`) once, and not in every place where a session is opened. `SessionLocal()` gives an ordinary `Session` with these settings. Don't name the factory `session`: the very first `with session() as session` will overwrite it.

??? question "Why two classes, `NoteRow` and `Note`?"
    `NoteRow` describes the table in the database (SQLAlchemy), `Note` describes what the client sees (Pydantic). While the fields are the same this seems redundant, but it is exactly this border that keeps internal columns out of the response.

??? question "What does `from_attributes=True` do?"
    It lets Pydantic read fields from an object's attributes (`row.title`), not only from a dictionary. Without it, `Note.model_validate(row)` raises `model_type`.

??? question "Why does `PATCH` now update only one column?"
    The session tracks attribute changes of loaded objects and writes only the changed ones into the `UPDATE`. We changed only `done`.

??? question "Why is `create_all` not suitable when the schema changes?"
    It creates only missing tables and does not touch existing ones. It will not add a column that was added to the class to an existing table.

## What's next { #next }

**Growth point.** Taras is still waiting for a field with the note's text. In [chapter 11](11_migrations.md) Dmytro will add it — without deleting the database and without losing a single note — with the help of Alembic migrations.

Documentation: [SQLAlchemy ORM Quick Start](https://docs.sqlalchemy.org/en/20/orm/quickstart.html), [`select`, `where`, `order_by`](https://docs.sqlalchemy.org/en/20/tutorial/data_select.html), [updating and deleting with the ORM](https://docs.sqlalchemy.org/en/20/tutorial/orm_data_manipulation.html), [FastAPI: SQL (relational) databases](https://fastapi.tiangolo.com/tutorial/sql-databases/).

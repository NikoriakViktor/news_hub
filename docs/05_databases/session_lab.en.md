---
title: "SQLAlchemy Session: flush vs commit and rollback"
description: "How a SQLAlchemy 2 Session works: when an object gets its id, flush vs commit, what rollback does, plus Mapped, mapped_column and relationship in practice."
---

# SQLAlchemy Session: flush vs commit and rollback

**In short.** `flush()` sends the `INSERT` to the database and the object gets its `id`, but the row can still be cancelled. `commit()` makes it final, and `rollback()` takes everything back. So having an `id` does not mean the data is saved: another request sees it only after `commit()`.

Dmytro shows Taras the import log. The database gave the first news item number 1. The second one came with the same URL. After the error Taras opened the feed and saw an empty list.

"If the first insert had not happened at all, where did the number come from?"

"And if the number proved that the record was saved, why doesn't the next query see it?"

[Open the interactive diagram](../interactive/session_lab.html){ target=_blank }. First choose "Зберегти" ("Save"). Before every step, decide whether Python has to go to the database. Then repeat the experiment with the "Повторити URL" ("Repeat the URL") button. At which step did the results part ways?

## Who is responsible for what

A newsroom has many news items. Each item is published by one newsroom. Try to write this rule in SQL before you choose Python classes.

```sql
CREATE TABLE sources (
    id INTEGER PRIMARY KEY,
    name VARCHAR NOT NULL
);
CREATE TABLE stories (
    id INTEGER PRIMARY KEY,
    url VARCHAR(500) NOT NULL,
    title VARCHAR NOT NULL,
    summary VARCHAR,
    source_id INTEGER NOT NULL REFERENCES sources(id),
    UNIQUE (url)
);
```

Where should the newsroom's list of items be stored? Look at the columns. Each row of `stories` holds one `source_id` key. To get the list, it is enough to find all rows with that key. Now design the same relationship in Python.

```python
from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

class Base(DeclarativeBase):
    pass

class Source(Base):
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    stories: Mapped[list["Story"]] = relationship(back_populates="source", lazy="raise")

class Story(Base):
    __tablename__ = "stories"
    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(500), unique=True)
    title: Mapped[str]
    summary: Mapped[str | None]
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    source: Mapped[Source] = relationship(back_populates="stories", lazy="raise")
```

| Expression | What decision it sets | What to check |
|---|---|---|
| `DeclarativeBase` | A common base for describing models | `Base.metadata.tables.keys()` holds the names of the two tables |
| `Mapped[str]` | The ORM maps the attribute, the type of the value on an instance is `str` | For `title` the ORM derives the column type and `NOT NULL` |
| `Mapped[Optional[str]]` | Writing it with Optional is equivalent to a union with None. In this model the value can be left out | `Story.__table__.c.summary.nullable` gives `True`. An explicit `nullable=` can change the database rule |
| `mapped_column(...)` | Column details, such as the key, SQL type, uniqueness | Check `Story.__table__.c.url.unique` |
| `ForeignKey("sources.id")` | The target of the reference at schema level | Try a `source_id` that does not exist. In the lab, foreign key checks are turned on for SQLite |
| `relationship(...)` | Moving between objects | `source.stories` gives a collection, `story.source` one object. `back_populates` joins these two sides |

**Why do `Story.title` and `story.title` behave differently?** Think of an ordinary Python descriptor. On the class the ORM gives you a tool for building a SQL expression, on a loaded object the value of a particular row. The ORM can also track an assignment to the attribute.

The title `Рівень води` in the code means "Water level".

```python
from sqlalchemy import select

story = Story(url="/river", title="Рівень води", source_id=1)
print(story.title == "Рівень води")  # True
condition = Story.title == "Рівень води"
print(select(Story.id).where(condition))  # the SELECT text, not executed
```

Don't confuse ORM typing with validation of incoming JSON. In News Hub Pydantic validates the request, `NewsRow` describes the storage, and the database enforces `UNIQUE` even when two clients send the same URL at the same time.

## Why you need both Engine and Session

"If two editors work with the same database, what can they share?"

"The database address, the driver settings and the connection pool. And what happens if one of them presses "cancel" in a shared transaction?"

| Object | Responsibility in this example |
|---|---|
| `AsyncEngine` | Knows the dialect and the driver, manages the pool. Creating the engine does not run any SQL yet |
| `AsyncConnection` | Gives access to a particular connection. Runs SQL within its transaction |
| `async_sessionmaker` | A factory with the same settings for new sessions |
| `AsyncSession` | Watches objects and changes, takes a connection when needed. One session can run several transactions one after another |
| Transaction | Decides which changes we commit or cancel together |

In concurrent tasks use a separate `AsyncSession` for each task. If two inserts must be atomic, run them one after another in one transaction. Two independent sessions do not give such a guarantee by themselves.

## Run the experiment

In the repository root, in an active virtual environment, run

```bash
python -m pip install "sqlalchemy[asyncio]>=2.0.13,<2.2" aiosqlite
python examples/databases/session_lab.py
```

The [full code with checks](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/session_lab.py) creates a separate temporary SQLite file for each scenario. The newsroom is already saved. In the log we follow the first news item. The `before_cursor_execute` event shows an attempt to run a command, so the failed `INSERT` is visible in the log too.

| Action | State of the first item | What you will see |
|---|---|---|
| `Story(...)` | `transient` | There is an ordinary instance without a session identity |
| `session.add(story)` | `pending` | The insert is planned, no SQL yet |
| `await session.flush()` | `persistent` | The `INSERT` has run, `story.id` is available |
| `await session.get(Story, story.id)` | `persistent` | The same instance without a new SELECT, because it is in the identity map and not expired |
| `await session.commit()` | `persistent` | The transaction is committed. Here `expire_on_commit=False` |
| Leaving the session after commit | `detached` | The first item is outside the session. Reading it again in another session gives a different Python object |

**Change the prediction.** Replace `get` with `await session.scalar(select(Story).where(Story.id == story.id))`. Will the same object come back? Will SQL appear? These are two different questions.

??? success "Check your answer"
    An ordinary ORM query runs a `SELECT`. By the key it gets back, the session finds the instance that already exists. For the experiment, also replace the check `assert not statements` with `assert statements[-1].startswith("SELECT")`. The identity map keeps the correspondence between a key and an object, not the results of arbitrary queries.

### Where the first item disappears

In the "Скасувати" ("Cancel") scenario we call `rollback` after `flush`. In the "Повторити URL" ("Repeat the URL") scenario the second `flush` violates `UNIQUE`. SQLAlchemy rolls back the database transaction, and after an error you have to restore the session explicitly with `await session.rollback()` or leave the transaction context with the exception.

In both cases the **new** first news item goes back to the `transient` state. The number in `story.id` may stay. For an object that already existed in the database before this transaction, a rollback works differently. The loaded data of such an object usually becomes expired, even with `expire_on_commit=False`. In async code reload it explicitly with `await session.refresh(obj)` while the object belongs to a session.

### Why the last step shows two SELECTs

```python
stmt = select(Source).options(selectinload(Source.stories))
source = (await reader.scalars(stmt)).one()
print(len(source.stories))
```

The first query reads the newsroom. The second selects the news items for its key. Remove `options(...)`. What happens at `len`? The model has `lazy="raise"`, so accessing a collection that was not loaded raises an error. This way you can find the place where the code is missing an explicit load. Then look at [N+1 and loading strategies](sqlalchemy_async.md#n-plus-one).

## Carry the experiment over to FastAPI

In [step 3 of News Hub](../tutorials/03_sqlalchemy_alembic/session_per_request.md#scope) the repository calls `flush` to get the key. The `get_db` dependency decides the fate of the transaction after `yield`. `Depends(get_db, scope="function")` lets this dependency finish before the response is sent. This way a commit error cannot catch a client who has already received a `201`.

What changes if the repository does a `commit` itself after the first insert? The second operation starts another transaction. Rolling it back will no longer undo the first one. If you need to skip one duplicate in a batch and keep the rest, look at [SAVEPOINT](transactions_and_uow.md#savepoint).

## The next change: a new field in an existing database

Dmytro added `summary: Mapped[str | None]`. A new test database works. Why does yesterday's copy fail on `SELECT`?

Reproduce the [migration with one existing row](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/story_migration.py) in in-memory SQLite.

```bash
python -m pip install alembic
python examples/databases/story_migration.py
```

```text
add_column stories summary
(1, 'Рівень води', None)
```

The first line shows the difference between the metadata and the table after `create_all` is run again. The second shows the data after `op.add_column`. The script uses Alembic operations directly and checks that there are no more differences. It does not create a revision file and does not change the News Hub database.

**How to repeat this with a revision history in your own study project**

1. Run the old version of the model without `summary` and create the tables. Save a row. For this experiment use a separate permanent test file, because the lab deletes its own file every time.
2. Put the field back into the model. `Base.metadata` now knows about it, but `create_all` will not add the column to the existing table.
3. In a project with Alembic set up, check that `target_metadata` points to metadata with the model imported and that the connection leads to this copy. Create a revision with `alembic revision --autogenerate -m "add story summary"`.
4. Review `upgrade()` and `downgrade()`. Expect one nullable column to be added. If you see other tables being deleted, stop and check the metadata and the database address.
5. On the test copy run `alembic upgrade head`. Check that the old row survived and `summary IS NULL`. What will you have to do before requiring `NOT NULL`? [A walk through a migration with data](migrations.md#data-migration).

Next: [SQLAlchemy async, Core and ORM](sqlalchemy_async.md).

Primary sources: [describing columns](https://docs.sqlalchemy.org/en/20/orm/declarative_tables.html), [object states](https://docs.sqlalchemy.org/en/20/orm/session_state_management.html), [the AsyncSession rules](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html) and [what autogenerate can do](https://alembic.sqlalchemy.org/en/latest/autogenerate.html).

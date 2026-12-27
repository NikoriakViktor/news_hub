---
title: "FastAPI Alembic Tutorial: Add a Column without Losing Data"
description: "Alembic migrations in a FastAPI project: alembic init, env.py, autogenerate, upgrade and downgrade, a new column without losing rows, compared with Django."
---

# FastAPI Alembic Tutorial: Add a Column without Losing Data

**In short.** A migration is a file with the steps that change a database schema. After you change a model, run `alembic revision --autogenerate`, read the file it made and apply it with `alembic upgrade head`. The data in the table stays, and the database itself keeps the number of the last migration.

> The [“Zero to Hero: Notes”](index.md) route · chapter 11 of 24 (part 2, database step 4 of 4) · [← 10. SQLAlchemy ORM: Models and Session](10_orm.md) · [11+. Django ORM and SQLAlchemy →](11b_whole_project.md)
> Code: [`examples/notes_api/db_04_alembic`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_04_alembic) — [`migrations/env.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/migrations/env.py), [`migrations/versions/0001_create_notes_table.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/migrations/versions/0001_create_notes_table.py), [`migrations/versions/0002_add_note_content.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/migrations/versions/0002_add_note_content.py), [`notes_app/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/notes_app/tables.py), [`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/notes_app/db.py).
> Theory: [Migrations](../05_databases/migrations.md) — the same thing for the news aggregator, with PostgreSQL and an async `env.py`.

> **What you will take away from this chapter.** You will finally add text (`content`) to a note, without deleting the database and without losing a single note. You will set up Alembic, generate two migrations from the table classes, read them, apply them and roll them back, and understand how a database “remembers” which version of the schema it already has. And all of this is matched exactly to `makemigrations` and `migrate` in Django.

## Where we are { #where-we-are }

After [chapter 10](10_orm.md) the table is the `NoteRow` class, the storage works through an ORM session, and the table is created at startup by `Base.metadata.create_all(engine)`. Taras is still waiting for the note text.

## Story: “Add one field — and everything crashed” { #story }

Dmytro adds one line to `NoteRow`:

```python
content: Mapped[str] = mapped_column(Text, default="")
```

Dmytro restarts the server, and it starts without errors. Then he opens `GET /notes`:

```text
sqlalchemy.exc.OperationalError: (sqlite3.OperationalError) no such column: notes.content
```

??? question "Think: why did the server start, but the first request crashed?"
    At startup `create_all` checked: does the `notes` table exist? It does, so there is nothing to do. It **does not compare** the columns of the class with the columns of the table, and it cannot add a column to an existing table.

    But `select(NoteRow)` now asks the database for `notes.content`, which is not in the `notes.db` file. The class and the database have **drifted apart**.

The simplest way out is to delete `notes.db`, and `create_all` will create the table again, now with `content`. On Dmytro's laptop that takes a second. But what about the server, where Taras and his testers already have hundreds of notes?

??? question "Think: why not just go into the database and run `ALTER TABLE notes ADD COLUMN content TEXT` by hand?"
    You can. But then:

    - on Dmytro's laptop, on a colleague's machine, in the tests and on the server, **everyone** has to remember to run this command, and exactly once;
    - nobody knows which changes have already been run on a particular database, and which have not;
    - a month later nobody remembers where this column came from;
    - rolling the change back, if something goes wrong, is manual work again.

    You need a **log of schema changes** in the code, in order, and every database has to know which page of the log it stopped at.

## Idea: a log of changes { #idea }

Imagine a ship's log. Every change to the equipment is a separate numbered entry: “No. 1: install a card cabinet”, “No. 2: add a 'Text' field to every card”. Every entry has two parts: **what to do** and **how to undo it**. And on every ship in the fleet hangs a little plate: “last completed entry: No. 1”.

A new entry arrives, and every ship carries out everything that comes after its plate, then updates the plate. A new ship starts from zero and goes through all the entries in order.

| Log | Alembic |
|---|---|
| the log of changes | the `migrations/versions/` folder |
| a numbered entry | a **migration** — the file `0002_add_note_content.py` |
| “what to do” / “how to undo it” | the functions `upgrade()` and `downgrade()` |
| the reference “after entry No. 1” | `down_revision = '0001'` |
| the plate on the ship | the `alembic_version` table in the database itself |
| “carry out everything new” | `alembic upgrade head` |

## Theory: how Alembic works { #theory }

**Alembic** is a migration tool for SQLAlchemy, by the same author. SQLAlchemy itself has no migrations, and `create_all` only creates missing tables.

What you need to know:

1. **A migration** is a Python file with `revision` (its own number), `down_revision` (the number of the previous one) and the functions `upgrade()` / `downgrade()`. The numbers form a **chain**: `<base> → 0001 → 0002`. The last one in the chain is `head`.
2. **`alembic_version`** is a table with a single row in your database: the number of the last migration that was run. Alembic itself creates and updates it.
3. **`alembic upgrade head`** reads `alembic_version`, finds all the migrations after it in the chain and runs their `upgrade()` functions in order. An empty database goes through the whole chain.
4. **`--autogenerate`** compares the table classes (`Base.metadata`) with the real database and writes a **draft** migration from the difference. You must always read the draft: autogenerate does not see, for example, a renamed column (it will see “drop the old one, add a new one”), and it does not write data. The full list is in [What does Autogenerate Detect](https://alembic.sqlalchemy.org/en/latest/autogenerate.html#what-does-autogenerate-detect-and-what-does-it-not-detect).
5. **Who creates the tables.** With migrations, **only** Alembic does. We remove `create_all` from the server startup: two sources of truth about the schema will drift apart.

```mermaid
flowchart TD
    subgraph dev["The developer changes the schema"]
        direction LR
        cls["change the class<br>tables.py"] --> gen["alembic revision<br>--autogenerate"] --> read["read<br>and fix the draft"]
    end
    subgraph apply["Every database: your computer, tests, server"]
        direction LR
        ver{"alembic_version<br>= ?"} --> up["upgrade() of every<br>newer migration"] --> set["alembic_version<br>= head"]
    end
    subgraph run["Server"]
        direction LR
        check{"does the notes<br>table exist?"} -->|yes| ok["start"]
        check -->|no| fail["RuntimeError:<br>alembic upgrade head"]
    end
    dev --> apply --> run
    class cls,gen,up,set step;
    class read warning;
    class ver,check decision;
    class ok success;
    class fail error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

## Change 1: `alembic init` and `env.py` { #env }

```bash
pip install alembic
alembic init migrations
```

The command creates `alembic.ini` (settings) and a `migrations/` folder with `env.py` (how to connect to the database), `script.py.mako` (the template for new migrations) and an empty `versions/`.

In the generated `env.py` Dmytro changes three things. In the [code of this step](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/migrations/env.py) they are marked with ★:

```python
import os
from alembic import context
from sqlalchemy import create_engine

from notes_app.tables import Base

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///notes.db")     # ★ 1
target_metadata = Base.metadata                                         # ★ 2


def run_migrations_online() -> None:
    engine = create_engine(DATABASE_URL)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          render_as_batch=True)                         # ★ 3
        with context.begin_transaction():
            context.run_migrations()
```

| ★ | Why |
|---|---|
| 1. `DATABASE_URL` from an environment variable | the same address as in `notes_app/db.py`. Otherwise Alembic migrates one database (from `alembic.ini`) while the server reads another |
| 2. `target_metadata = Base.metadata` | without this `--autogenerate` does not see the classes and generates an empty migration |
| 3. `render_as_batch=True` | SQLite supports only a few kinds of `ALTER TABLE`. For the rest, batch mode rebuilds the table: it creates a new one, copies the data and swaps them ([Running "Batch" Migrations for SQLite](https://alembic.sqlalchemy.org/en/latest/batch.html)) |

??? question "Think: `env.py` imports `notes_app.tables`. Where do you have to run the `alembic` commands from for this import to work?"
    From the `db_04_alembic` folder, where `alembic.ini` and the `notes_app/` package are. Alembic adds this folder to the import paths (the `prepend_sys_path = .` setting in `alembic.ini`). From another folder you will get `No config file 'alembic.ini' found` or `ModuleNotFoundError: notes_app`.

## Change 2: the first migration — a table that was already there { #migration-0001 }

The table from chapter 10 now has to appear through a migration too, so that the log holds the history from the very beginning. On an empty database, with the `NoteRow` class **without** `content`:

```bash
alembic revision --autogenerate -m "create notes table" --rev-id 0001
```

```text
INFO  [alembic.autogenerate.compare] Detected added table 'notes'
```

`--rev-id 0001` is a number instead of a random one (something like `3f2a9c1b7d04`), so that it is easy to read in the book. Here is the generated file, with one block added by hand:

```python
revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None       # the first in the chain


def upgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table('notes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=100), nullable=False),
    sa.Column('done', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    # ### end Alembic commands ###

    # Added by hand: the first notes (autogenerate sees only the schema, it does not write data)
    notes = sa.table('notes', sa.column('title', sa.String), sa.column('done', sa.Boolean))
    op.bulk_insert(notes, [
        {"title": "Купити молоко", "done": False},
        {"title": "Вивчити FastAPI", "done": False},
        {"title": "Подзвонити мамі", "done": True},
    ])


def downgrade() -> None:
    op.drop_table('notes')
```

The columns in `create_table` are the same ones that `create_all` created from `NoteRow`. The first notes, which the server startup added in chapters 8–10, are now part of migration 0001: `"Купити молоко"` ("Buy milk"), `"Вивчити FastAPI"` ("Learn FastAPI") and `"Подзвонити мамі"` ("Call Mum"). This way any new database gets them exactly once.

??? question "Think: why does `bulk_insert` describe a separate `sa.table('notes', ...)` instead of importing `NoteRow`?"
    A migration is an entry in the log, and it must work **the same way forever**. `NoteRow` will change (`content` appears in the very next migration), while migration 0001 describes the table as it was **at the moment of 0001**. If it imported `NoteRow`, then a year later it would be inserting columns that do not exist yet at step 0001.

## Change 3: the second migration — the `content` field { #migration-0002 }

Now for the very change that broke the server in the story. In [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/notes_app/tables.py):

```python
class NoteRow(Base):
    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(100))
    done: Mapped[bool] = mapped_column(default=False)
    content: Mapped[str] = mapped_column(Text, default="", server_default="")    # new field
```

and in [`schemas.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/notes_app/schemas.py) — `content` in `NoteCreate` (`Field("", max_length=1000)`), `NoteUpdate` (<code>str &#124; None = None</code>) and `Note`. On a database with migration 0001:

```bash
alembic revision --autogenerate -m "add note content" --rev-id 0002
```

```text
INFO  [alembic.autogenerate.compare] Detected added column 'notes.content'
```

```python
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'     # after 0001


def upgrade() -> None:
    with op.batch_alter_table('notes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('content', sa.Text(), server_default='', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('notes', schema=None) as batch_op:
        batch_op.drop_column('content')
```

`batch_alter_table` appeared thanks to ★ 3. To simply add a column, SQLite manages with an ordinary `ALTER TABLE`, but to drop one in `downgrade`, batch mode will rebuild the table.

### `default` and `server_default` { #server-default }

??? question "Think: the table already has three notes. The `content` column is `NOT NULL`. What will the database write into this column for the three old rows?"
    Without `server_default`, nothing: SQLite will refuse right at the `ALTER TABLE`:

    ```text
    Cannot add a NOT NULL column with default value NULL
    ```

    `server_default=""` adds `DEFAULT ''` to the schema itself, and the database fills the old rows with an empty string.

| | `default=""` | `server_default=""` |
|---|---|---|
| where it lives | in Python, in SQLAlchemy | in the database schema: `DEFAULT ''` |
| when it fires | an `INSERT` through the ORM without a value | any `INSERT` without a value, and for **existing** rows during `ADD COLUMN` |
| seen by autogenerate | no | yes — it ends up in the migration |

In detail: [Server-invoked DDL-Explicit Default Expressions](https://docs.sqlalchemy.org/en/20/core/defaults.html#server-invoked-ddl-explicit-default-expressions). In Django, `makemigrations` asks the same question interactively: “It is impossible to add a non-nullable field 'content' to note without specifying a default”.

## Change 4: the server no longer creates tables { #change-db }

[`db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/notes_app/db.py) has neither `create_all` nor the first notes. Instead there is a check with a hint (the message says: “There is no notes table in the database. First run this from the db_04_alembic folder: alembic upgrade head”):

```python
def get_engine() -> Iterator[Engine]:
    engine = create_engine(os.environ.get("DATABASE_URL", "sqlite:///notes.db"))
    if not inspect(engine).has_table("notes"):
        raise RuntimeError("У базі немає таблиці notes. Спершу виконай з папки db_04_alembic: alembic upgrade head")
    try:
        yield engine
    finally:
        engine.dispose()
```

`storage.py` and `routers/notes.py` are unchanged from chapter 10: `NoteRow(**data.model_dump())` and `setattr` can already handle the new field, because it is in both `NoteCreate` and `NoteRow`.

## Result: real commands { #result }

From the `examples/notes_api/db_04_alembic` folder, with no `notes.db` file. First, the server without migrations:

```bash
fastapi dev
```

```text
RuntimeError: У базі немає таблиці notes. Спершу виконай з папки db_04_alembic: alembic upgrade head
ERROR:    Application startup failed. Exiting.
```

The server refused to start, and it said what to do. Better this than “it started, but the first request crashed” from the story.

Now the log, step by step (real output; the service lines `INFO  [alembic.runtime.migration] Context impl SQLiteImpl.` and `Will assume non-transactional DDL.` are removed):

```text
$ alembic current

$ alembic upgrade 0001
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, create notes table
$ alembic current
0001
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, add note content
$ alembic history
0001 -> 0002 (head), add note content
<base> -> 0001, create notes table
$ alembic current
0002 (head)
$ alembic downgrade -1
INFO  [alembic.runtime.migration] Running downgrade 0002 -> 0001, add note content
$ alembic current
0001
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, add note content
```

| Command | What it did |
|---|---|
| `current` (empty) | there is no database yet, or it has no `alembic_version` |
| `upgrade 0001` | only the first migration: the table + 3 notes |
| `upgrade head` | everything after the current one: `0001 → 0002` |
| `history` | the chain from the newest down to `<base>` |
| `downgrade -1` | one step back: `downgrade()` of migration 0002 removed `content` |

What is in the database after `upgrade head` (read from `notes.db` with `sqlite3`):

```text
alembic_version: [('0002',)]

CREATE TABLE "notes" (
	id INTEGER NOT NULL, 
	title VARCHAR(100) NOT NULL, 
	done BOOLEAN NOT NULL, content TEXT DEFAULT '' NOT NULL, 
	PRIMARY KEY (id)
)

notes: [(1, 'Купити молоко', 0, ''), (2, 'Вивчити FastAPI', 0, ''), (3, 'Подзвонити мамі', 1, '')]
```

The `alembic_version` plate = `0002`. The `content` column is added at the end with `DEFAULT ''`, and the three old notes got `''`. Not one of them was lost.

### See the SQL without running it { #offline }

Before you migrate the database on the server, it is useful to see what exactly will be run:

```bash
alembic upgrade 0001:0002 --sql
```

```text
-- Running upgrade 0001 -> 0002

ALTER TABLE notes ADD COLUMN content TEXT DEFAULT '' NOT NULL;

UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';
```

This is **offline mode**: Alembic prints the SQL instead of running it ([Generating SQL Scripts](https://alembic.sqlalchemy.org/en/latest/offline.html)). You can see both the change itself and how the “plate” is updated. The Django counterpart is `python manage.py sqlmigrate notes 0002`.

### The server with the new field { #result-server }

```bash
fastapi dev
```

The real log: `GET /notes/1`, a `POST` with text, a `PATCH` of the text only. In the log `тіло` means “body”, `ендпоінт` is “endpoint”, `параметри` is “parameters” and `мс` is “ms”. The new note is `"Купити хліб"` ("Buy bread"); its text is `"Житній, половинку"` ("Rye, half a loaf"), and then `"Житній, цілий"` ("Rye, a whole loaf"):

```text
──► GET /notes/1
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (1,)
    ендпоінт get_note(note=Note(id=1, title='Купити молоко', done=False, content=''))
◄── 200 GET /notes/1 · 36.6 мс
──► POST /notes   тіло: {"title": "Купити хліб", "content": "Житній, половинку"}
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False, content='Житній, половинку'))
    SQL  INSERT INTO notes (title, done, content) VALUES (?, ?, ?)   параметри: ('Купити хліб', 0, 'Житній, половинку')
    SQL  COMMIT
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (4,)
◄── 201 POST /notes · 70.7 мс
──► PATCH /notes/4   тіло: {"content": "Житній, цілий"}
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (4,)
    ендпоінт update_note(changes=NoteUpdate(title=None, done=None, content='Житній, цілий'), note=Note(id=4, title='Купити хліб', done=False, content='Житній, половинку'))
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (4,)
    SQL  UPDATE notes SET content=? WHERE notes.id = ?   параметри: ('Житній, цілий', 4)
    SQL  COMMIT
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (4,)
◄── 200 PATCH /notes/4 · 48.0 мс
```

(the lines about the session are removed). The responses:

```text
{"id":1,"title":"Купити молоко","done":false,"content":""}
{"id":4,"title":"Купити хліб","done":false,"content":"Житній, половинку"}
{"id":4,"title":"Купити хліб","done":false,"content":"Житній, цілий"}
```

The new field travelled the whole way — Pydantic, ORM, SQL — and not a single line changed in `storage.py` or the router. Taras got the note text at last.

### Tests and migrations { #tests }

The tests of this step ([`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/tests/conftest.py)) prepare a temporary database **with the same migrations**: they point `DATABASE_URL` at a temporary file and call `alembic upgrade head` from Python (`command.upgrade(config, "head")`). So the tests check both the code and the log of changes: a broken migration means red tests.

## When the project is bigger: three `env.py` traps { #env-pitfalls }

In our step everything is simple: `Base` and `NoteRow` are in one file, `tables.py`, the driver is synchronous, and `env.py` passes the address straight to `create_engine`.

Half a year went by. Dmytro's project grew: `Base` moved to `database.py`, the models moved to `models.py`, and the app switched to the async driver `asyncpg`. Dmytro rewrote `env.py` for the new layout:

```python
from database import Base
from models import Note  # noqa: F401

config.set_main_option("sqlalchemy.url", settings.DATABASE_URL_asyncpg)
target_metadata = Base.metadata
```

It looks tidy. But there are three lines here, and each has its own trap. None of them shows up while the project is small, so people learn about them on a big project, and usually not at the best moment.

Dmytro does not wait for the traps to catch him on the server: he reproduces them in the lab. All the outputs below come from runs of `alembic` by the script [`examples/engine_basics/19_alembic_env.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/19_alembic_env.py) (SQLAlchemy 2.1.10, Alembic 1.20.1; the files [`alembic_env_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/alembic_env_sqlite.txt) and [`alembic_env_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/alembic_env_pg.txt)). The script itself creates small projects with the same layout: `database.py` with `Base` and the engine, `models.py` with `Note` and `main.py` with a FastAPI app. In each one it runs `alembic init`, writes the same three lines into `env.py` (only with the address itself as a string instead of `settings.DATABASE_URL_asyncpg`), runs the commands, and then runs the app itself: `GET /notes` through `TestClient`. This way you see not only what Alembic said, but also what the API client got afterwards. The revision numbers (`07eb1a04a274` and so on) change from run to run.

The script prints its own labels in Ukrainian: `код виходу` is “exit code”, `застосунок` is “app”, `Base.metadata до import models` is “`Base.metadata` before `import models`”, `Base.metadata у застосунку` is “`Base.metadata` in the app”, and `upgrade() у новій міграції` is “`upgrade()` in the new migration”.

### Trap 1: `env.py` does not import the models → the migration drops the table { #pitfall-import }

A colleague of Dmytro's is cleaning up the code. The line `from models import Note` in `env.py` is not used anywhere: `Note` is never mentioned again in the file. The editor grays it out and offers to remove it. `# noqa: F401` is there precisely to ask the linter to keep quiet about this. The colleague decides it is junk and deletes the line together with the `# noqa`.

??? question "Think: the line does nothing. What could change if you remove it?"
    It does one thing: it **executes** the file `models.py`. `Base.metadata` is a catalog of tables, and a table gets into it at the moment Python executes the line `class Note(Base)`. If `models.py` was not imported, the class was not executed, and the catalog is **empty**. And this catalog is exactly what `--autogenerate` compares with the database.

At first all is well: the first migration created the `notes` table, and the app responds:

```text
$ alembic upgrade head   → код виходу 0
    INFO  [alembic.runtime.migration] Running upgrade  -> 07eb1a04a274, create notes
$ застосунок (main.py, TestClient)
    Base.metadata до import models: []
    Base.metadata у застосунку:     ['notes']
    GET /notes → 200 []
```

The `notes` table is already in the database. The import line has been removed. Dmytro asks for a new draft:

```text
$ alembic revision --autogenerate -m oops   → код виходу 0
    Generating no_models_import/migrations/versions/34da8169f6df_oops.py ...  done
    INFO  [alembic.autogenerate.compare.tables] Detected removed table 'notes'
    upgrade() у новій міграції:
        # ### commands auto generated by Alembic - please adjust! ###
        op.drop_table('notes')
        # ### end Alembic commands ###
```

Exit code 0, not a single error. Alembic compared the catalog (empty) with the database (it has `notes`) and honestly wrote: the table must be dropped. This is why we have the rule “**read** the draft”. Because if you do not read it and just run it:

```text
$ alembic upgrade head   → код виходу 0
    INFO  [alembic.runtime.migration] Running upgrade 07eb1a04a274 -> 34da8169f6df, oops
$ застосунок (main.py, TestClient)
    Base.metadata до import models: []
    Base.metadata у застосунку:     ['notes']
    GET /notes → 500  OperationalError: (sqlite3.OperationalError) no such table: notes
```

`upgrade head` also finished with code 0, but the table with all the notes is already gone. The sneakiest part is the line `Base.metadata у застосунку: ['notes']`. The app itself knows about the table: `main.py` imports `models`. Only `env.py` did not know about it. The error will be seen not by whoever ran the migration, but by the first client who opens the notes and gets a `500`.

```mermaid
flowchart TD
    subgraph E["env.py is executed"]
        direction LR
        e1["from database import Base"] --> e2["models.py<br>not imported"]
    end
    subgraph M["Base.metadata"]
        direction LR
        m1["class Note(Base)<br>was not executed"] --> m2["tables: 0"]
    end
    subgraph C["--autogenerate: classes against the database"]
        direction LR
        c1["in the classes:<br>nothing"] --> c2["in the database:<br>notes"] --> c3["Detected removed<br>table 'notes'"]
    end
    subgraph D["the draft …_oops.py and upgrade head"]
        direction LR
        d1["upgrade():<br>op.drop_table('notes')"] --> d2["upgrade head —<br>the notes are gone"] --> d3["GET /notes<br>→ 500"]
    end
    E --> M --> C --> D
    class e1,c1,c2 step;
    class e2,m1,m2 warning;
    class c3,d1,d2,d3 error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

On PostgreSQL it is the same: `Detected removed table 'notes'` and `op.drop_table('notes')` in the draft, and after `upgrade head` the app crashes with a PostgreSQL error:

```text
    GET /notes → 500  ProgrammingError: (psycopg.errors.UndefinedTable) relation "notes" does not exist
```

??? question "Think: the `db_04_alembic` step has no line `from ... import NoteRow  # noqa`. Why is this trap not there?"
    `env.py` imports `Base` from `notes_app.tables`, and the `NoteRow` class is in the same file. Importing `Base` executes the whole of `tables.py`, so `NoteRow` registers itself. The trap appears as soon as `Base` and the models live in different files. Then you have to import every module with models in `env.py`, or gather them in one `models/__init__.py` and import that.

### Trap 2: an async address in an ordinary `env.py` → `MissingGreenlet` { #pitfall-async }

The app now runs on `asyncpg`, and Dmytro logically gives Alembic the same address: `settings.DATABASE_URL_asyncpg`. But his `env.py` is the one created by the command `alembic init migrations`. It is written for a **synchronous** engine: `engine_from_config(...)` and `with connectable.connect()`, without a single `await`.

Imagine a driver who has been given a car with an automatic gearbox and is feeling around for the clutch with one foot. The car works fine, the driver can drive too, they are just from different worlds. A synchronous `env.py` with an async driver is exactly this case. On SQLite (`sqlite+aiosqlite://…`) and on PostgreSQL (`postgresql+asyncpg://…`) the result is the same:

```text
$ alembic revision --autogenerate -m create notes   → код виходу 1
        raise exc.MissingGreenlet(
    sqlalchemy.exc.MissingGreenlet: greenlet_spawn has not been called; can't call await_() here. Was IO attempted in an unexpected place?
$ застосунок (main.py, TestClient)
    Base.metadata до import models: []
    Base.metadata у застосунку:     ['notes']
    GET /notes → 500  OperationalError: (sqlite3.OperationalError) no such table: notes
```

An async driver can only work inside `await`, and Alembic's synchronous code never invites it there. No migration was created, there is no table, and the app answers `500` again (on PostgreSQL — `relation "notes" does not exist`). On SQLAlchemy 2.0 the error text is slightly different: `can't call await_only() here`. You will meet this error again: in [chapter 11+](11b_whole_project.md#lazy-contains-eager) it appears when a lazy relationship is accessed without `await`.

??? question "Think: the app needs async because it serves hundreds of requests at the same time. What about migrations?"
    They do not. Migrations are run from the terminal, one at a time, and while they are running nothing else happens. There is nothing to wait for “in parallel”, so async gives them nothing. That is why the simplest way out is not to force Alembic to speak async.

Three ways out of the trap, all checked by running them:

| Way | What to do | Result |
|---|---|---|
| **a synchronous address of the same database** | `postgresql+psycopg://…` instead of `+asyncpg`, `sqlite:///…` instead of `+aiosqlite` | ✅ `Detected added table 'notes'`, `upgrade head` went through, the app: `GET /notes → 200 []` |
| **the async template** | `alembic init -t async migrations`: an `env.py` with `async_engine_from_config`, `await connection.run_sync(do_run_migrations)` and `asyncio.run(...)` | ✅ with the same async address, the app: `GET /notes → 200 []` |
| `?async_fallback=True` in the address | in SQLAlchemy 2.0 it works (exit code 0), but with warnings turned on you can see `SADeprecationWarning: The async_fallback dialect argument is deprecated and will be removed in SQLAlchemy 2.1.` | ❌ in 2.1: PostgreSQL — `TypeError: connect() got an unexpected keyword argument 'async_fallback'`; SQLite — the parameter is ignored (`SAWarning: Query string argument(s) 'async_fallback' are not accepted by the pysqlite driver`), and `MissingGreenlet` again |

The row about SQLAlchemy 2.0 comes from the same script, run on SQLAlchemy 2.0.59 ([`alembic_env_pg_sqlalchemy20.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/alembic_env_pg_sqlalchemy20.txt)). By default Python hides `DeprecationWarning` from libraries, so for this case the script runs `alembic` with `PYTHONWARNINGS=default::DeprecationWarning` (the heading in the output says “The same + ?async_fallback=True (with DeprecationWarning turned on)”):

```text
=== 3. Те саме + ?async_fallback=True (з увімкненими DeprecationWarning)
$ alembic revision --autogenerate -m create notes   → код виходу 0
    Generating sync_env_fallback/migrations/versions/8683c28e2359_create_notes.py ...  done
    sync_env_fallback/migrations/env.py:63: SADeprecationWarning: The async_fallback dialect argument is deprecated and will be removed in SQLAlchemy 2.1.
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'notes'
```

Without this flag nobody would see the warning, and after an upgrade to 2.1 the migrations would simply stop working.

The simplest option is a synchronous driver for Alembic and an async one for the app, both built from one address: `settings.DATABASE_URL_psycopg` next to `DATABASE_URL_asyncpg`. If the project has only an async driver installed, use `alembic init -t async`. Do not use `async_fallback` in new projects: it is already gone in SQLAlchemy 2.1.

How to choose:

```mermaid
flowchart TD
    Q0{"address in env.py<br>async: +asyncpg?"} -->|no| OK["the ordinary env.py<br>works"]
    Q0 -->|yes| Q1{"is the sync driver<br>psycopg installed?"}
    Q1 -->|yes| SYNC["DATABASE_URL_psycopg<br>for Alembic"]
    Q1 -->|no| ASYNC["alembic init -t async<br>run_sync(...)"]
    Q0 -->|"yes, and change<br>nothing"| FB["async_fallback=True<br>in the address"]
    FB --> ERR["SQLAlchemy 2.1:<br>TypeError / MissingGreenlet"]
    class Q0,Q1 decision;
    class OK,SYNC,ASYNC success;
    class FB warning;
    class ERR error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

??? question "Think: the app is on `asyncpg`, Alembic is on `psycopg`. Could they end up looking at different databases?"
    No, if both addresses are put together from the same parts: host, port, database name, user. Only the driver name after the `+` differs. That is why in the settings they are made two properties of one class (`DATABASE_URL_asyncpg`, `DATABASE_URL_psycopg`), and not two separate lines in `.env`.

### Trap 3: `set_main_option` and `%` in the password → `ValueError` { #pitfall-percent }

On Dmytro's laptop the migrations run without problems. On the server the administrator gives the database a password with an `@` character: `p@ss`. In a database address the `@` character is already taken: it separates the password from the host. So the password is encoded, and `@` becomes `%40`: `user:p%40ss@127.0.0.1`. `create_engine` understands such an address, but Alembic crashes before it even gets to the database:

```text
$ alembic current   → код виходу 1
        value = self._interpolation.before_set(self, section, option,
        raise ValueError("invalid interpolation syntax in %r at "
    ValueError: invalid interpolation syntax in 'postgresql+psycopg://user:p%40ss@127.0.0.1:1/notes' at position 27
```

??? question "Think: the address is the same as in the app. Why does only Alembic crash?"
    Because of `config.set_main_option("sqlalchemy.url", ...)`. It writes the address into the settings from `alembic.ini`, and those are read by the `configparser` module. For `configparser` the `%` sign is the start of a substitution, like `%(here)s` in `alembic.ini`. It sees `%40`, finds neither `(` nor a second `%` after the `%`, and stops at position 27 — exactly where the `%` is.

The cure: double the `%` before `set_main_option`. `configparser` will read `%%` as a single `%` and hand the address back unchanged:

```python
config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
```

Now Alembic does get as far as the database. In the script there is no database on port 1, so the error is different, and that is a good sign: the address was read correctly.

```text
$ alembic current   → код виходу 1
    psycopg.OperationalError: connection failed: connection to server at "127.0.0.1", port 1 failed: Connection refused
    sqlalchemy.exc.OperationalError: (psycopg.OperationalError) connection failed: connection to server at "127.0.0.1", port 1 failed: Connection refused
```

```mermaid
flowchart TD
    subgraph A["set_main_option(url)"]
        direction LR
        a1["user:p%40ss@..."] --> a2["configparser:<br>%4 — not a substitution"] --> a3["ValueError<br>position 27"]
    end
    subgraph B["set_main_option(url.replace('%', '%%'))"]
        direction LR
        b1["user:p%%40ss@..."] --> b2["configparser:<br>%% → %"] --> b3["create_engine<br>user:p%40ss@..."]
    end
    subgraph C["connecting to the database"]
        direction LR
        c1["password<br>p@ss"] --> c2["127.0.0.1:1<br>Connection refused"]
    end
    A --> B --> C
    class a1,b1 step;
    class a2 warning;
    class a3 error;
    class b2,b3,c1 success;
    class c2 step;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Our `db_04_alembic` avoids this trap in a different way: the address does not go into `config` at all, `env.py` passes it straight to `create_engine(DATABASE_URL)`.

The three traps side by side, so you can recognize them by the symptom:

| Trap | How to spot it | Cure |
|---|---|---|
| models not imported | there is no error; the draft has `op.drop_table` / an empty `upgrade()` | import all the modules with models in `env.py` |
| async address | `MissingGreenlet` | a synchronous driver for migrations or `alembic init -t async` |
| `%` in the address | `ValueError: invalid interpolation syntax` | `.replace("%", "%%")` or the address straight in `create_engine` |

And in Django Dmytro never met any of the three. `migrate` is always synchronous, Django finds the models itself through `INSTALLED_APPS`, and it takes the address from `settings.DATABASES`, without `configparser`. Everything that in Alembic lives in `env.py`, and that you can break there, Django does for you.

## Summary and rule { #rule }

- The database schema is changed **only by migrations**; in an app with migrations, `create_all` is not used.
- Changed a table class → `alembic revision --autogenerate -m "..."` → **read** the draft → `alembic upgrade head`.
- A new `NOT NULL` column in a table with data — only with `server_default`.
- The database remembers its version in `alembic_version`; `upgrade head` runs only what is not there yet.
- `env.py` takes the database address from the same `DATABASE_URL` as the app.
- `env.py` imports **all** the modules with models; migrations get a synchronous driver (or `alembic init -t async`).
- Before migrating the server, use `--sql` to see what will be run.

## How Django does it { #django }

| What | Django | Alembic |
|---|---|---|
| set up the tool | built in | `alembic init migrations` + three ★ in `env.py` |
| where the migrations are | `notes/migrations/0001_initial.py` | `migrations/versions/0001_create_notes_table.py` |
| create a migration from the models | `python manage.py makemigrations` | `alembic revision --autogenerate -m "..."` |
| apply | `python manage.py migrate` | `alembic upgrade head` |
| roll back | `python manage.py migrate notes 0001` | `alembic downgrade 0001` or `downgrade -1` |
| what has been applied | `python manage.py showmigrations` | `alembic current`, `alembic history` |
| show the SQL | `python manage.py sqlmigrate notes 0002` | `alembic upgrade 0001:0002 --sql` |
| where the database remembers the version | the `django_migrations` table (all the applied ones) | the `alembic_version` table (only the last one) |
| reference to the previous one | `dependencies = [("notes", "0001_initial")]` | `down_revision = '0001'` |
| data in a migration | `migrations.RunPython(...)` | `op.bulk_insert(...)`, `op.execute(...)` |
| a new column without a default | `makemigrations` asks interactively | a draft without `server_default` will crash on `upgrade` |

The idea is the same: models → draft migration → apply. The difference is that Django itself knows where the models and the database are, while Alembic has to be told about them in `env.py`.

### What they compare with: files or the live database { #compare-source }

Trap 1 showed that autogenerate looks at the **live database**. An empty catalog of classes against a database with a `notes` table, and the draft suggests `drop_table`.

`makemigrations` in Django looks somewhere else. It takes the migration files (`0001_initial.py`, …), “plays them back” in memory and gets the schema as it **should be** after them. That is what it compares the models with. It needs the database only to check the migration history: without it, it will show a warning, but it will still create the file.

```mermaid
graph LR
    subgraph DJ["makemigrations"]
        direction TB
        dm["models<br>models.py"] --> dc{"compare"}
        df["state from files<br>0001, 0002, ..."] --> dc
        dc --> dr["new migration;<br>no database needed"]
    end
    subgraph AL["alembic revision --autogenerate"]
        direction TB
        am["classes<br>Base.metadata"] --> ac{"compare"}
        ab["live database<br>notes, alembic_version"] --> ac
        ac --> ar["draft;<br>database needed"]
    end
    DJ ~~~ AL
    class dm,df,am,ab step;
    class dc,ac decision;
    class dr success;
    class ar warning;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

??? question "Think: you renamed the column `title` → `name`. Which of the two will sooner notice that this is a rename and not a new column?"
    Django. In its state from the files it sees the column `title`, in the model it sees `name` with the same type, and it asks: “Was … renamed …?”. Alembic sees `title` in the database and `name` in the classes, and generates “drop + add” — together with the column's data. That is why after a rename the Alembic draft is fixed by hand: `op.alter_column('notes', 'title', new_column_name='name')`.

Both experiments, with real outputs and on all the tables of the Django notes project, are in [chapter 11+](11b_whole_project.md#compare-source).

## Compared with the previous step { #diff }

```bash
git diff --no-index --stat examples/notes_api/db_03_orm/notes_app examples/notes_api/db_04_alembic/notes_app
```

```text
 .../{db_03_orm => db_04_alembic}/notes_app/db.py   | 29 ++++++++--------------
 .../{db_03_orm => db_04_alembic}/notes_app/main.py | 19 +++++++-------
 .../notes_app/schemas.py                           |  6 ++++-
 .../notes_app/tables.py                            |  9 +++++--
 4 files changed, 33 insertions(+), 30 deletions(-)
```

| File | Change |
|---|---|
| `alembic.ini`, `migrations/` | **new**: settings, `env.py` (★×3), migrations 0001 and 0002 |
| `tables.py` | + `content` with `server_default=""` |
| `schemas.py` | + `content` in three models |
| `db.py` | no `create_all` and no first notes; a table check with a hint |
| `tests/conftest.py` | a temporary database through `alembic upgrade head` |
| `storage.py`, `routers/notes.py` | **no changes** |

## Try it { #try }

1. `alembic downgrade base` — and `alembic current` becomes empty, and the `notes` table is gone. Then `upgrade head` again.
2. Add the field `pinned: Mapped[bool] = mapped_column(default=False, server_default=sa.false())` to `NoteRow` and generate `0003`. Read the draft before `upgrade`.
3. Remove `server_default` in the `0003` draft and run `upgrade` — read the SQLite error.
4. Rename a column in the class (`title` → `name`) and see what autogenerate suggests. Why can't you apply this draft as it is?
5. `alembic upgrade head --sql` on an empty database — all the SQL of the log as one script.

## Check yourself { #questions }

??? question "Why did the server start after a field was added to the class, but the requests crashed?"
    `create_all` only creates missing tables and does not change existing ones. The class already has `content`, the database file does not, and every `SELECT` asks for a column that does not exist.

??? question "How does `alembic upgrade head` know what to run?"
    From the `alembic_version` table in the database: it holds the number of the last migration that was run. Alembic walks the `down_revision` chain and runs everything after it.

??? question "Why do you need `server_default` if there is already `default`?"
    `default` lives in Python and fires only for new `INSERT`s through the ORM. `server_default` becomes part of the schema, and it is what the database uses to fill existing rows when a `NOT NULL` column is added.

??? question "Which three things do you have to change in `env.py` after `alembic init`?"
    The database address — from the same `DATABASE_URL` as in the app; `target_metadata = Base.metadata`, so that autogenerate sees the classes; `render_as_batch=True` for SQLite.

??? question "`env.py` has the line `from models import Note  # noqa: F401`, which is not used anywhere. Why is it there?"
    The import executes `models.py`, and the `Note` class registers its table in `Base.metadata`. Without it the catalog is empty, and on a database with a `notes` table autogenerate writes a draft with `op.drop_table('notes')`.

??? question "The app is on `asyncpg`. Which address do you give Alembic with an ordinary `env.py`?"
    The synchronous address of the same database: `postgresql+psycopg://…`. With an async address an ordinary `env.py` crashes with `MissingGreenlet`. The other way out is `alembic init -t async`.

??? question "Why do you have to read an autogenerate migration?"
    It is a draft made from the difference between the classes and the database. It does not see renames (it will suggest dropping the column together with its data), does not write data and does not know what to fill existing rows with.

## What's next { #next }

**Growth point.** The notes have come all the way: a dictionary in memory → SQL by hand → SQLAlchemy Core → ORM → migrations. Dmytro compared every step with Django. But that was one table, and Dmytro's Django notes project has twelve of them: notebooks, tags, reminders, lists. Moving the **whole** project to SQLAlchemy and going through it by the five sublanguages of SQL is [chapter 11+](11b_whole_project.md). It is long and meant for those who came from Django; if you want to move on along the route, you can come back to it later and go straight to [chapter 12](12_middleware.md).

After the database, the route goes from what lies under the endpoints to what is around them: what wraps every request — middleware, cache, rate limit ([chapters 12–14](12_middleware.md)); who is making the request — passwords, tokens, your own notes ([chapters 15–16](15_auth.md)); how to prove that everything works — tests ([chapter 17](17_testing.md)); how to hand part of the work to an AI agent ([chapter 18](18_ai_agent.md)) and how to build a language model into the app itself ([chapter 19](19_llm.md)). At the end you will be able to honestly answer the question Dmytro started with: [chapter 23 — Django or FastAPI](django_or_fastapi.md).

Documentation: [Alembic Tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html), [Autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html), [Batch migrations for SQLite](https://alembic.sqlalchemy.org/en/latest/batch.html). Migrations for PostgreSQL, with an async `env.py` and the trap “the migration went through, but the server does not see the table”, are in [Migrations](../05_databases/migrations.md) and in the news aggregator chapter [Alembic](../tutorials/03_sqlalchemy_alembic/alembic.md).

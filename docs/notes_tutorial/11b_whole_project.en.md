---
title: "Django ORM vs SQLAlchemy: One Whole Project Compared"
description: "Django ORM vs SQLAlchemy on one project: models, relationships, migrations, N+1 queries, transactions and the real SQL that both send to PostgreSQL."
---

# Django ORM vs SQLAlchemy: One Whole Project Compared

**In short.** Django ORM and SQLAlchemy describe the same tables with classes and send similar SQL to the database. Django does more on its own, while in SQLAlchemy you open a session, call `commit()` and choose how to load relationships yourself. Below, the whole notes project is shown both ways.

> Route ["Zero to Hero: Notes"](index.md) · chapter 11+ (part 2, after the database steps) · [← 11. Alembic: Database Migrations](11_migrations.md) · [12. Middleware: Code Around a Request →](12_middleware.md)
> Code: [`examples/orm_compare`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare) — [`django_side/hello_app/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/django_side/hello_app/models.py), [`sqlalchemy_side/notes_app/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/notes_app/tables.py), [`five_django.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/django_side/five_django.py), [`five_sqlalchemy.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/five_sqlalchemy.py), [`expected_output/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare/expected_output).
> An infographic with all the tables and SQL logs that you can page through: [Django ORM and SQLAlchemy](orm_compare.html).

> **What you will take away from this chapter.** You will move not one table to SQLAlchemy but the **whole** Django notes project: notebooks, tags, a many-to-many relationship, reminders, to-do lists and shopping lists. You will walk through it along the five sublanguages of SQL — DDL, DML, DQL, TCL, DCL — and for each one you will see which SQL really went to PostgreSQL from Django and from SQLAlchemy. You will learn what `Mapped`, `mapped_column()` and `relationship()` are, how to describe `choices` with `Enum` or `CHECK` and a creation time with a time zone, how Alembic differs from Django migrations, and where SQLAlchemy will not help at all. You will also count how many `SELECT`s go to the database when code touches `notebook.notes`, and take an ORM object through a Pydantic DTO all the way to a JSON response.

## Where we are { #where-we-are }

Over chapters [8](08_raw_sql.md)–[11](11_migrations.md) the `notes` table travelled from hand-written SQL to an ORM class and Alembic migrations. But that is **one** table with three or four columns. The Django notes project Dmytro came from has twelve of them.

## Story: "I have more than one table in Django" { #story }

Dmytro opens `models.py` of the Django project (the note in brackets next to `Tag` says "the link table is created by itself"):

```text
User ──1:1──► UserProfile
User ──1:N──► Notebook, Note, Tag, TodoList, ShoppingList
Notebook ──1:N──► Note         (SET_NULL)
Note ──M:N──► Tag              (таблиця-зв'язка створюється сама)
Note ──1:N──► Reminder         (CASCADE)
TodoList ──1:N──► TodoItem     (CASCADE)
ShoppingList ──1:N──► ShopItem (CASCADE)
```

Taras writes: "We need an API for all of this, not just for the notes. And the analyst should be able to see the notes but not delete anything."

Dmytro lists the unknowns:

1. **Relationships.** In Django, `ForeignKey` and `ManyToManyField` are one line each. How does it work in SQLAlchemy, and who will create the link table for the tags?
2. **Users.** Django has a ready-made `User`. And here?
3. **Cascades.** Delete a note and its reminders are gone. Who does that: Django or the database?
4. **Migrations** for thirteen tables with indexes and constraints.
5. **The analyst's permissions.** How do you do that through an ORM?

??? question "Think: which items on this list are done by SQL itself, not by the ORM?"
    All of them. Tables, keys and cascades are DDL. Writing and reading are DML and DQL. "All or nothing" is TCL. Permissions are DCL. The ORM only **writes SQL for you**. So the most honest way to compare two ORMs is to look at the SQL each of them sent to the database for the same tables.

## Idea: five sublanguages of SQL — who writes them { #idea }

SQL is divided into five sublanguages by role — like workers in a warehouse:

| Sublanguage | Role | SQL | Django | SQLAlchemy + Alembic |
|---|---|---|---|---|
| **DDL** | the architect: builds the rooms | `CREATE` `ALTER` `DROP` | classes → `makemigrations` → `migrate` | classes → Alembic: `revision --autogenerate` → `upgrade` |
| **DML** | the loader: puts things in and moves them around | `INSERT` `UPDATE` `DELETE` | `save()`, `create()`, `delete()` — right away | `session.add()`, `session.delete()` → at `commit()` |
| **DQL** | the camera: only watches | `SELECT` | `Note.objects.filter(...)` | `session.scalars(select(Note).where(...))` |
| **TCL** | the notary: all or nothing | `BEGIN` `COMMIT` `ROLLBACK` `SAVEPOINT` | autocommit; `transaction.atomic()` | the session is always in a transaction |
| **DCL** | the guard: who may do what | `GRANT` `REVOKE` | — | — |

In one sentence: **SQLAlchemy manages the contents of the tables, Alembic manages the history of changes to their structure.** In Django both roles come in one box.

Everything below was produced by running the code on PostgreSQL 16 (Django 5.2.20, SQLAlchemy 2.1.10, Alembic 1.20.1). Why not SQLite: SQLite has no users, so it has no DCL, and there are some `ALTER TABLE` commands it cannot do.

## What we are adding: the architecture before and after { #architecture }

Dmytro does not invent a new schema, but takes the same models (nine of his own plus `User`, which Django provides) and builds them a second time, side by side, in the example [`examples/orm_compare`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare). In the tree below, `models.py` is "how it was", Django models plus migrations 0001 and 0002; `tables.py` holds the same tables with `Mapped`, `mapped_column` and `relationship`; `versions/` holds the Alembic migrations; and the two `five_*.py` files run one scenario through the five sublanguages of SQL, first in Django, then the same one in SQLAlchemy:

```text
orm_compare/
├── django_side/hello_app/models.py        як було: Django-моделі + міграції 0001, 0002
├── sqlalchemy_side/notes_app/tables.py    ті самі таблиці: Mapped, mapped_column, relationship
├── sqlalchemy_side/migrations/versions/   міграції Alembic 0001, 0002
├── django_side/five_django.py             один сценарій за п'ятьма підмовами SQL…
└── sqlalchemy_side/five_sqlalchemy.py     …і той самий на SQLAlchemy
```

Both sides work with one PostgreSQL, each with its own database. Here is what changes on the road from a class to a table:

```mermaid
flowchart TD
    subgraph BEFORE["Before: the Django notes project"]
        direction LR
        Dm["models.py<br>12 models + User"] --> Dmk["makemigrations<br>0001_initial.py"] --> Dmg["migrate"] --> Ddb["PostgreSQL<br>hello_app_* + auth_*"]
        Dorm["note.save()<br>cascade in Python"] --> Ddb
    end
    subgraph AFTER["After: SQLAlchemy + Alembic"]
        direction LR
        Sm["tables.py<br>Base + Mapped"] --> Sal["alembic revision<br>--autogenerate"] --> Sup["alembic<br>upgrade head"] --> Sdb["PostgreSQL<br>notes, users, note_tags…"]
        Sses["Session: add → commit<br>cascade in the database"] --> Sdb
    end
    BEFORE --> AFTER
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class Dm,Dmk,Dmg,Dorm step;
    class Sm,Sal,Sup step;
    class Sses warning;
    class Ddb,Sdb success;
```

There are no endpoints in `orm_compare`: it compares the data layer, scenario by scenario. But Dmytro is not building a script. Dmytro is building a **notes API** for mum and for Taras's app. So every question Taras asks from here on (columns, relationships, number of queries, the API response) Dmytro checks in a small FastAPI application on the same notes tables: [`examples/engine_basics`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/engine_basics), one topic — one file. You do not need to start a server: the script itself sends requests to its own application through `TestClient` and prints three things for each request: **the request → the SQL that went to the database → the response**. The line `──► GET /notebooks` is a request that arrived in FastAPI. The `SQL  …` lines are the `echo=True` log: every SQL statement and its parameters (`[generated in …]` means SQLAlchemy has just built this SQL, `[cached since …]` means it took a ready one from the cache). The line `◄── 200 · SQL-запитів: 4` is the response status and how much SQL this HTTP request cost ("SQL queries: 4"). Below it is the JSON the client received.

The outputs of these applications below are taken word for word from the files in [`expected_output/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/engine_basics/expected_output) next to the scripts (each block comes with its file name and line numbers). Every script runs on SQLite, and with `DATABASE_URL` on PostgreSQL 16; where the databases behave differently, both are shown. An error inside an endpoint looks the way a client of a live server would see it: 500, or 409 / 422 if the application handles it. In that case the "server console" prints a line `помилка в ендпоінті: …` ("error in the endpoint"). Dmytro puts together the page that returns notebooks with their notes as JSON at the [end of the chapter](#dto).

The data is Dmytro's family: the notebooks of Olena, Dmytro's mum, "Робота" ("Work") and "Дім" ("Home"), notes such as "Купити молоко" ("Buy milk") and "Звіт" ("Report"), and Taras has notebooks too. Taras looks at the API as a client: what comes back in the response, and how much does it cost the database?

??? question "Think: the 'after' diagram has a new node, 'cascade in the database'. How is it different from a 'cascade in Python'?"
    In Django, the dependent rows are deleted by Django itself, with separate `DELETE`s. Delete a note without Django, for example in `psql`, and the database will refuse: it has no cascade. In the SQLAlchemy version the `ON DELETE CASCADE` rule is written in the table itself, and the database will follow it no matter who does the deleting. The real SQL of both is in [DDL](#ddl) and [DML](#dml).

## Theory: the anatomy of a class { #anatomy }

In Django a field is one object: `models.CharField(max_length=100, null=True)` is the Python type, the column and the constraint all at once. SQLAlchemy 2 splits this into three parts:

| Part | What it says | Example |
|---|---|---|
| `Mapped[...]` | the type of the attribute in Python and whether `NULL` is allowed | `notebook_id: Mapped[int | None]` |
| `mapped_column(...)` | how the attribute looks in the table: SQL type, key, uniqueness, default value | `mapped_column(ForeignKey("notebooks.id", ondelete="SET NULL"))` |
| `relationship(...)` | a link between Python **objects**; it does not create columns | `notebook: Mapped[Notebook | None] = relationship(back_populates="notes")` |

Here is a note in both ORMs. On the left is the class from the Django project, unchanged (plus the `due_date` field, which we will add with a migration below).

=== "Django"

    ```python
    class Note(models.Model):
        # PRIORITY_LOW … PRIORITY_URGENT and PRIORITY_CHOICES — as in the project, skipped here

        user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notes')
        notebook = models.ForeignKey(
            Notebook, on_delete=models.SET_NULL, null=True, blank=True, related_name='notes'
        )
        tags = models.ManyToManyField(Tag, blank=True, related_name='notes')

        title = models.CharField(max_length=200)
        content = models.TextField(blank=True)
        priority = models.PositiveSmallIntegerField(
            choices=PRIORITY_CHOICES,
            default=PRIORITY_LOW,
            validators=[MinValueValidator(1), MaxValueValidator(4)]
        )
        is_pinned = models.BooleanField(default=False)
        is_archived = models.BooleanField(default=False)
        due_date = models.DateField(null=True, blank=True)
        created_at = models.DateTimeField(auto_now_add=True)
        updated_at = models.DateTimeField(auto_now=True)

        class Meta:
            ordering = ['-is_pinned', '-priority', '-updated_at']
            indexes = [
                models.Index(fields=['user', '-updated_at'], name='cnote_user_updated_idx'),
                models.Index(fields=['user', 'is_pinned'], name='cnote_user_pinned_idx'),
            ]
            constraints = [
                models.CheckConstraint(
                    check=models.Q(priority__gte=1) & models.Q(priority__lte=4),
                    name='cnote_priority_valid_range'
                ),
            ]
    ```

=== "SQLAlchemy"

    ```python
    note_tags = Table(
        "note_tags", Base.metadata,
        Column("note_id", ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True),
        Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
    )


    class Note(Base):
        __tablename__ = "notes"
        __table_args__ = (
            Index("cnote_user_pinned_idx", "user_id", "is_pinned"),
            CheckConstraint("priority >= 1 AND priority <= 4", name="cnote_priority_valid_range"),
        )

        id: Mapped[int] = mapped_column(primary_key=True)
        user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
        notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id", ondelete="SET NULL"))
        title: Mapped[str] = mapped_column(String(200))
        content: Mapped[str] = mapped_column(Text, default="")
        priority: Mapped[int] = mapped_column(default=1)
        is_pinned: Mapped[bool] = mapped_column(default=False)
        is_archived: Mapped[bool] = mapped_column(default=False)
        due_date: Mapped[date | None]
        created_at: Mapped[datetime] = mapped_column(server_default=func.now())                      # auto_now_add
        updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())  # auto_now

        user: Mapped[User] = relationship(back_populates="notes")
        notebook: Mapped[Notebook | None] = relationship(back_populates="notes")
        tags: Mapped[list[Tag]] = relationship(secondary=note_tags, back_populates="notes", passive_deletes=True)
        reminders: Mapped[list["Reminder"]] = relationship(back_populates="note", cascade="all, delete-orphan",
                                                           passive_deletes=True)


    # An index in descending order — after the class, because it needs the column Note.updated_at
    Index("cnote_user_updated_idx", Note.user_id, Note.updated_at.desc())
    ```

What Django gives you ready-made and SQLAlchemy leaves to you:

- **`id`** — Django adds it by itself. Without it SQLAlchemy refuses to build the class: `ArgumentError: Mapper Mapper[TagRow(tags)] could not assemble any primary key columns for mapped table 'tags'`.
- **The M:N link table** — in Django `ManyToManyField` creates it, here you describe `Table(...)` yourself.
- **`User`** — in Django it is `django.contrib.auth`; here it is your own `users` table, and you hash the password yourself.
- **`choices`** — in Django they never reach the database, a form or a serializer checks them. Here you get what you describe: in [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/notes_app/tables.py) `Reminder` and `ShopItem` have a `CheckConstraint`, so it is the database that checks.
- **`Meta.ordering`** — SQLAlchemy has no default order: `.order_by(...)` in every query.

## Columns: what really ends up in the table { #columns }

The class is written, `create_all` went through. Dmytro is ready to move the data over from the old database, but Taras steps in with three questions:

— The time in the Django database is stored with a time zone. And in the new one? Won't the reminders shift by two hours?

— `repeat_pattern` in Django is `choices`. Who will keep `'yearly'` out of the database now?

— And why is your `created_at` with `server_default` copied into four classes?

All three have the same answer: look at the DDL that came out, not at the class that was written. Then send the API a real request and see what reaches the database. That is exactly what Dmytro does: for each of Taras's questions there is a POST or a GET, the SQL that went to the database, and the response that Taras's app will receive.

### Types: what really comes out in PostgreSQL { #types }

The same "product model" in both ORMs. The DDL was generated for PostgreSQL:

| Python | Django → PostgreSQL | SQLAlchemy → PostgreSQL |
|---|---|---|
| `int` | `IntegerField` → `integer` | `Mapped[int]` → `INTEGER` |
| `str` | `CharField(max_length=100)` → `varchar(100)` | `mapped_column(String(100))` → `VARCHAR(100)` |
| `str` without a length | — (`max_length` is required) | `Mapped[str]` → `VARCHAR` |
| long `str` | `TextField` → `text` | `mapped_column(Text)` → `TEXT` |
| `bool` | `BooleanField` → `boolean` | `Mapped[bool]` → `BOOLEAN` |
| `float` | `FloatField` → `double precision` | `Mapped[float]` → `DOUBLE PRECISION` |
| `Decimal` | `DecimalField(10, 2)` → `numeric(10, 2)` | `mapped_column(Numeric(10, 2))` → `NUMERIC(10, 2)` |
| `date` | `DateField` → `date` | `Mapped[date]` → `DATE` |
| `datetime` | `DateTimeField` → `timestamp with time zone` | `Mapped[datetime]` → **`TIMESTAMP WITHOUT TIME ZONE`** |
| `dict` | `JSONField` → **`jsonb`** | `mapped_column(JSON)` → **`JSON`** |
| `uuid.UUID` | `UUIDField` → `uuid` | `Mapped[uuid.UUID]` → `UUID` |
| `bytes` | `BinaryField` → `bytea` | `mapped_column(LargeBinary)` → `BYTEA` |
| `list[str]` | `ArrayField(CharField(max_length=20))` → `varchar(20)[]` | `mapped_column(ARRAY(String(20)))` → `VARCHAR(20)[]` |
| `str | None` | `null=True` → `varchar(100) NULL` | `Mapped[str | None]` → `VARCHAR(100)` |

??? question "Think: Dmytro is moving data from the Django database to the new one. Which two rows of the table can quietly spoil that data?"
    `datetime` and `dict`. Django stores time **with** a time zone, while SQLAlchemy by default stores it **without** one, so `09:00+02:00` may turn into `09:00` of who knows where. And `JSON` instead of `jsonb` lacks the indexes and search operators people are used to in Django.

    That is why our `Base` has:

    ```python
    class Base(DeclarativeBase):
        # Time — with a time zone, as in Django with USE_TZ = True
        type_annotation_map = {datetime: DateTime(timezone=True)}
    ```

    And for `jsonb` use `sqlalchemy.dialects.postgresql.JSONB`.

### The old and the new syntax are not the same thing { #old-new }

Dmytro looks for relationship examples on the internet and sees that half of them look different: `id = Column(Integer, primary_key=True)`, no `Mapped`. This is the SQLAlchemy 1.x style. It still works, so it seems that only the notation differs. Let's check with two classes that look the same:

=== "Old: `Column(...)`"

    ```python
    class UserOld(Base):
        __tablename__ = "users_old"
        id = Column(Integer, primary_key=True)
        name = Column(String(100))
    ```

    ```text
    CREATE TABLE users_old (
    	id SERIAL NOT NULL, 
    	name VARCHAR(100), 
    	PRIMARY KEY (id)
    )
    ```

=== "New: `Mapped`"

    ```python
    class UserNew(Base):
        __tablename__ = "users_new"
        id: Mapped[int] = mapped_column(primary_key=True)
        name: Mapped[str] = mapped_column(String(100))
    ```

    ```text
    CREATE TABLE users_new (
    	id SERIAL NOT NULL, 
    	name VARCHAR(100) NOT NULL, 
    	PRIMARY KEY (id)
    )
    ```

`name` became a `NULL` column in the old class and `NOT NULL` in the new one. `Column(...)` allows `NULL` by default, `Mapped[str]` does not. So when you rewrite old code in the new style, compare `nullable` for every column, otherwise the very first migration will change the table.

### `NULL`: three ways to write the same thing { #nullable }

So where does `NULL` come from in the new style? In other people's code Dmytro sees three different notations and cannot tell whether they are three different columns:

```python
a: Mapped[Optional[int]]                          # the old notation from typing
b: Mapped[int | None]                             # the new notation, Python 3.10+
c: Mapped[int] = mapped_column(nullable=True)     # explicitly in mapped_column
d: Mapped[int]                                    # NOT NULL
```

The DDL that `create_all` sends when the application starts ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L74-L82), lines 74–82):

```text
--- N1
CREATE TABLE n1_nullable (
	id SERIAL NOT NULL,
	a INTEGER,
	b INTEGER,
	c INTEGER,
	d INTEGER NOT NULL,
	PRIMARY KEY (id)
)
```

`Optional[int]` and `int | None` are the same. Variant `c` works too, but it lies: the type says `int`, while `None` will come from the database. Write `Mapped[int | None]`, and the type in Python will match the table.

### A limited set of values: `choices`, `CHECK` or `Enum` { #enum }

Taras's second question: in the Django model `Reminder` the `repeat_pattern` field has `choices`, that is "none", "daily" or "weekly". Who will keep `'yearly'` out of the database in the new version?

`choices` in Django is a drop-down list in a form. It suggests what a person can pick, but it does not lock the door to the database: a raw `INSERT` or another service will write whatever it likes. SQLAlchemy offers the list, the lock, and both together. The one you meet most often in examples is `Mapped[SomeEnum]`, but it is only one of four variants.

??? question "Think: what is better to store in the database for 'every day' — `'daily'` or `'DAILY'`? And does it matter at all?"
    It does if the database already has data. Dmytro's Django database holds the values from `choices`, that is `'daily'`. The new code must read exactly those, otherwise the data transfer will break on the very first reminder. Below you will see that one of the SQLAlchemy variants writes `'DAILY'` by default.

Here are the four variants for `repeat_pattern`. Dmytro turns each one into a reminders table and an endpoint `POST /reminders/r1` … `/r4`, and then sends them a right and a wrong value. Everything was run on PostgreSQL 16 and SQLite ([`06_column_variants.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/06_column_variants.py)):

```python
class RepeatPattern(enum.Enum):
    NONE = "none"
    DAILY = "daily"
    WEEKLY = "weekly"
```

=== "1. String + `CHECK`"

    ```python
    __table_args__ = (CheckConstraint("repeat_pattern IN ('none', 'daily', 'weekly')", name="r1_valid"),)
    repeat_pattern: Mapped[str] = mapped_column(String(10), default="none")
    ```

    DDL for PostgreSQL ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L9-L14), lines 9–14):

    ```text
    CREATE TABLE r1_string_check (
    	id SERIAL NOT NULL,
    	repeat_pattern VARCHAR(10) NOT NULL,
    	PRIMARY KEY (id),
    	CONSTRAINT r1_valid CHECK (repeat_pattern IN ('none', 'daily', 'weekly'))
    )
    ```

    This is how it is done in the project's [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/notes_app/tables.py).

=== "2. `Mapped[Enum]`"

    ```python
    repeat_pattern: Mapped[RepeatPattern] = mapped_column(default=RepeatPattern.NONE)
    ```

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L5-L21), lines 5 and 17–21:

    ```text
    CREATE TYPE repeatpattern AS ENUM ('NONE', 'DAILY', 'WEEKLY')

    CREATE TABLE r2_enum (
    	id SERIAL NOT NULL,
    	repeat_pattern repeatpattern NOT NULL,
    	PRIMARY KEY (id)
    )
    ```

    The shortest notation: SQLAlchemy takes the `Enum` from the annotation by itself. SQLite has no separate type: `repeat_pattern VARCHAR(6) NOT NULL` ([`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L13-L17), lines 13–17), because the longest name, `WEEKLY`, has six letters.

=== "3. `Enum` with values"

    ```python
    repeat_pattern: Mapped[RepeatPattern] = mapped_column(
        Enum(RepeatPattern, values_callable=lambda e: [m.value for m in e], name="repeat_pattern_v"),
        default=RepeatPattern.NONE,
    )
    ```

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L6-L28), lines 6 and 24–28:

    ```text
    CREATE TYPE repeat_pattern_v AS ENUM ('none', 'daily', 'weekly')

    CREATE TABLE r3_enum_values (
    	id SERIAL NOT NULL,
    	repeat_pattern repeat_pattern_v NOT NULL,
    	PRIMARY KEY (id)
    )
    ```

=== "4. `Enum` as `VARCHAR` + `CHECK`"

    ```python
    repeat_pattern: Mapped[RepeatPattern] = mapped_column(
        Enum(RepeatPattern, native_enum=False, create_constraint=True, length=10,
             values_callable=lambda e: [m.value for m in e], name="r4_valid"),
        default=RepeatPattern.NONE,
    )
    ```

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L31-L36), lines 31–36:

    ```text
    CREATE TABLE r4_enum_varchar (
    	id SERIAL NOT NULL,
    	repeat_pattern VARCHAR(10) NOT NULL,
    	PRIMARY KEY (id),
    	CONSTRAINT r4_valid CHECK (repeat_pattern IN ('none', 'daily', 'weekly'))
    )
    ```

=== "Django"

    ```python
    repeat_pattern = models.CharField(max_length=20, choices=REPEAT_CHOICES, default='none')
    ```

    ```text
    "repeat_pattern" varchar(20) NOT NULL
    ```

    `choices` never reach the database: a form or a serializer checks the value.

**What is stored in the database.** Dmytro sends the same body `{"repeat_pattern": "daily"}` to all four endpoints. After `commit()` each endpoint reads the raw row from the table (`SELECT repeat_pattern …`) and returns it next to what Python sees. In the JSON, the key `"у базі"` means "in the database" and `"у Python"` means "in Python"; the word `тіло` in the request line means "body". Here is the full path of a request to variant 2 on PostgreSQL ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L100-L112), lines 100–112):

```text
──► POST /reminders/r2   тіло: {"repeat_pattern": "daily"}
    SQL  BEGIN (implicit)
    SQL  SET TIME ZONE 'Europe/Kyiv'
    SQL  [cached since 0.01271s ago] {}
    SQL  INSERT INTO r2_enum (repeat_pattern) VALUES (%(repeat_pattern)s) RETURNING r2_enum.id
    SQL  [generated in 0.00009s] {'repeat_pattern': 'DAILY'}
    SQL  COMMIT
    SQL  BEGIN (implicit)
    SQL  SELECT repeat_pattern FROM r2_enum WHERE id = %(id)s
    SQL  [generated in 0.00007s] {'id': 1}
    SQL  ROLLBACK
◄── 201 · SQL-запитів: 3
    {"id": 1, "у базі": "DAILY", "у Python": "<RepeatPattern.DAILY: 'daily'>"}
```

The `INSERT` parameter already shows the answer: `{'repeat_pattern': 'DAILY'}`. The responses of all four endpoints ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L84-L140), lines 84–140; SQLite gives the same JSON):

```text
──► POST /reminders/r1   тіло: {"repeat_pattern": "daily"}
    …
◄── 201 · SQL-запитів: 3
    {"id": 1, "у базі": "daily", "у Python": "'daily'"}

──► POST /reminders/r2   тіло: {"repeat_pattern": "daily"}
    …
◄── 201 · SQL-запитів: 3
    {"id": 1, "у базі": "DAILY", "у Python": "<RepeatPattern.DAILY: 'daily'>"}

──► POST /reminders/r3   тіло: {"repeat_pattern": "daily"}
    …
◄── 201 · SQL-запитів: 3
    {"id": 1, "у базі": "daily", "у Python": "<RepeatPattern.DAILY: 'daily'>"}

──► POST /reminders/r4   тіло: {"repeat_pattern": "daily"}
    …
◄── 201 · SQL-запитів: 3
    {"id": 1, "у базі": "daily", "у Python": "<RepeatPattern.DAILY: 'daily'>"}
```

??? question "Think: why did variant 2 write `'DAILY'` and not `'daily'`?"
    By default `Enum` stores the **name** of the member (`DAILY`), not its value (`"daily"`). If names and values are the same (`parttime = "parttime"`), you cannot see the difference, and that is why nobody notices this trap in examples from the internet. Dmytro's Django database holds the values (`'daily'`), so moving the data needs variant 3 or 4 with `values_callable`.

**Who will stop a wrong value.** Now Taras plays a careless client and sends `{"repeat_pattern": "yearly"}`. There are three layers on the way from the request to the table, and Dmytro checks each one separately.

**Layer 1 — Pydantic.** The body schema `ReminderIn` has the field `repeat_pattern: RepeatPattern`. FastAPI answers `422` before the endpoint code even runs, and no `INSERT` goes to the database:

=== "SQLite"

    [`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L130-L144), lines 130–144

    ```text
    === 2. Шар 1 — Pydantic: схема з Enum не пускає 'yearly' (422, INSERT не відправлено)

    ──► POST /reminders/r2   тіло: {"repeat_pattern": "yearly"}
    ◄── 422 · SQL-запитів: 0
        {
          "detail": [
            {
              "type": "enum",
              "loc": ["body", "repeat_pattern"],
              "msg": "Input should be 'none', 'daily' or 'weekly'",
              "input": "yearly",
              "ctx": {"expected": "'none', 'daily' or 'weekly'"}
            }
          ]
        }
    ```

=== "PostgreSQL"

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L142-L160), lines 142–160

    ```text
    === 2. Шар 1 — Pydantic: схема з Enum не пускає 'yearly' (422, INSERT не відправлено)

    ──► POST /reminders/r2   тіло: {"repeat_pattern": "yearly"}
        SQL  BEGIN (implicit)
        SQL  SET TIME ZONE 'Europe/Kyiv'
        SQL  [cached since 0.03948s ago] {}
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 1
        {
          "detail": [
            {
              "type": "enum",
              "loc": ["body", "repeat_pattern"],
              "msg": "Input should be 'none', 'daily' or 'weekly'",
              "input": "yearly",
              "ctx": {"expected": "'none', 'daily' or 'weekly'"}
            }
          ]
        }
    ```

    On PostgreSQL the count is not zero but 1. The `get_session` dependency had time to open a session and send a service command, `SET TIME ZONE` (this is how the application sets the time zone of the database session). FastAPI first runs the dependencies and only then returns 422 for the body. It never gets as far as `INSERT` on either database.

**Layer 2 — the database.** A schema with `repeat_pattern: str` (`ReminderLooseIn`) lets any string through, and `'yearly'` reaches the `INSERT`. The `IntegrityError` / `DataError` handler in the application turns the database's refusal into a `422` with the reason (`"база відмовила"` means "the database refused", `"записано"` means "written"). Here is the full request to variant 1, and for the rest only the request and the response (`…` marks skipped SQL lines):

=== "PostgreSQL"

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L162-L214), lines 162–214

    ```text
    === 3. Шар 2 — база: схема без Enum, рядок 'yearly' доходить до INSERT

    ──► POST /reminders/r1/loose   тіло: {"repeat_pattern": "yearly"}
        SQL  BEGIN (implicit)
        SQL  SET TIME ZONE 'Europe/Kyiv'
        SQL  [cached since 0.0431s ago] {}
        SQL  INSERT INTO r1_string_check (repeat_pattern) VALUES (%(repeat_pattern)s::VARCHAR) RETURNING r1_string_check.id
        SQL  [cached since 0.04093s ago] {'repeat_pattern': 'yearly'}
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "CheckViolation: new row for relation \"r1_string_check\" violates check constraint \"r1_valid\""
        }

    ──► POST /reminders/r2/loose   тіло: {"repeat_pattern": "yearly"}
        …
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "InvalidTextRepresentation: invalid input value for enum repeatpattern: \"yearly\""
        }

    ──► POST /reminders/r3/loose   тіло: {"repeat_pattern": "yearly"}
        …
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "InvalidTextRepresentation: invalid input value for enum repeat_pattern_v: \"yearly\""
        }

    ──► POST /reminders/r4/loose   тіло: {"repeat_pattern": "yearly"}
        …
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "CheckViolation: new row for relation \"r4_enum_varchar\" violates check constraint \"r4_valid\""
        }
    ```

=== "SQLite"

    [`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L146-L178), lines 146–178

    ```text
    === 3. Шар 2 — база: схема без Enum, рядок 'yearly' доходить до INSERT

    ──► POST /reminders/r1/loose   тіло: {"repeat_pattern": "yearly"}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO r1_string_check (repeat_pattern) VALUES (?)
        SQL  [cached since 0.01844s ago] ('yearly',)
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 1
        {"detail": "база відмовила", "error": "IntegrityError: CHECK constraint failed: r1_valid"}

    ──► POST /reminders/r2/loose   тіло: {"repeat_pattern": "yearly"}
        …
    ◄── 201 · SQL-запитів: 1
        {"записано": "yearly"}

    ──► POST /reminders/r3/loose   тіло: {"repeat_pattern": "yearly"}
        …
    ◄── 201 · SQL-запитів: 1
        {"записано": "yearly"}

    ──► POST /reminders/r4/loose   тіло: {"repeat_pattern": "yearly"}
        …
    ◄── 422 · SQL-запитів: 1
        {"detail": "база відмовила", "error": "IntegrityError: CHECK constraint failed: r4_valid"}
    ```

**Layer 3 — nobody but the database.** A raw `INSERT … VALUES ('yearly')` that bypasses Python, like a manual query in `psql` or another program. After it, `GET /reminders/rN` reads the whole table:

=== "PostgreSQL"

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L216-L312), lines 216–312

    ```text
    === 4. Сирий SQL пише 'yearly' в обхід Python, потім GET читає таблицю

    ──► POST /reminders/r1/raw-sql
        SQL  BEGIN (implicit)
        SQL  SET TIME ZONE 'Europe/Kyiv'
        SQL  [cached since 0.05956s ago] {}
        SQL  INSERT INTO r1_string_check (repeat_pattern) VALUES ('yearly')
        SQL  [generated in 0.00007s] {}
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "CheckViolation: new row for relation \"r1_string_check\" violates check constraint \"r1_valid\""
        }

    ──► GET /reminders/r1
        …
    ◄── 200 · SQL-запитів: 2
        ["daily"]

    ──► POST /reminders/r2/raw-sql
        …
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "InvalidTextRepresentation: invalid input value for enum repeatpattern: \"yearly\""
        }

    ──► GET /reminders/r2
        …
    ◄── 200 · SQL-запитів: 2
        ["daily"]

    ──► POST /reminders/r3/raw-sql
        …
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "InvalidTextRepresentation: invalid input value for enum repeat_pattern_v: \"yearly\""
        }

    ──► GET /reminders/r3
        …
    ◄── 200 · SQL-запитів: 2
        ["daily"]

    ──► POST /reminders/r4/raw-sql
        …
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "CheckViolation: new row for relation \"r4_enum_varchar\" violates check constraint \"r4_valid\""
        }

    ──► GET /reminders/r4
        …
    ◄── 200 · SQL-запитів: 2
        ["daily"]
    ```

=== "SQLite"

    [`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L180-L250), lines 180–250

    ```text
    === 4. Сирий SQL пише 'yearly' в обхід Python, потім GET читає таблицю

    ──► POST /reminders/r1/raw-sql
        SQL  BEGIN (implicit)
        SQL  INSERT INTO r1_string_check (repeat_pattern) VALUES ('yearly')
        SQL  [generated in 0.00007s] ()
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 1
        {"detail": "база відмовила", "error": "IntegrityError: CHECK constraint failed: r1_valid"}

    ──► GET /reminders/r1
        …
    ◄── 200 · SQL-запитів: 1
        ["daily"]

    ──► POST /reminders/r2/raw-sql
        …
    ◄── 201 · SQL-запитів: 1
        {"записано": "yearly"}

    ──► GET /reminders/r2
        SQL  BEGIN (implicit)
        SQL  SELECT r2_enum.id, r2_enum.repeat_pattern
             FROM r2_enum ORDER BY r2_enum.id
        SQL  [generated in 0.00007s] ()
        SQL  ROLLBACK
        помилка в ендпоінті: LookupError: 'yearly' is not among the defined enum values. Enum name: repeatpattern. Possible values: NONE, DAILY, WEEKLY
    ◄── 500 · SQL-запитів: 1
        Internal Server Error

    ──► POST /reminders/r3/raw-sql
        …
    ◄── 201 · SQL-запитів: 1
        {"записано": "yearly"}

    ──► GET /reminders/r3
        …
        помилка в ендпоінті: LookupError: 'yearly' is not among the defined enum values. Enum name: repeat_pattern_v. Possible values: none, daily, weekly
    ◄── 500 · SQL-запитів: 1
        Internal Server Error

    ──► POST /reminders/r4/raw-sql
        …
    ◄── 422 · SQL-запитів: 1
        {"detail": "база відмовила", "error": "IntegrityError: CHECK constraint failed: r4_valid"}

    ──► GET /reminders/r4
        …
    ◄── 200 · SQL-запитів: 1
        ["daily"]
    ```

On PostgreSQL the database itself stops the wrong value in all four variants, and the table stays clean: `GET` returns `["daily"]`. On SQLite variants 2 and 3 are just `VARCHAR`. The garbage gets written (`201`), and it is the **reading** that crashes: `GET /reminders/r2` answers `500` with a `LookupError` for the whole list of reminders, not just for the spoiled row. Olena will not see a single reminder because of one row written by somebody else's program.

**A new value six months later.** Taras asks for "monthly". Dmytro adds `MONTHLY` to the classes and `'monthly'` to the `CHECK`, and asks Alembic which migration it would generate. The script calls `compare_metadata`, the same function that `alembic revision --autogenerate` calls: the new classes against a live database that still has the old tables (`змін 0` means "0 changes"):

=== "PostgreSQL"

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L398-L399), lines 398–399

    ```text
    === 6. Через пів року: MONTHLY у класах, 'monthly' у CHECK — що бачить alembic revision --autogenerate
    compare_metadata (класи ↔ база): змін 0 → []
    ```

=== "SQLite"

    [`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L316-L317), lines 316–317

    ```text
    === 6. Через пів року: MONTHLY у класах, 'monthly' у CHECK — що бачить alembic revision --autogenerate
    compare_metadata (класи ↔ база): змін 2 → [[('modify_type', None, 'r2_enum', 'repeat_pattern', {'existing_nullable': False, 'existing_server_default': False, 'existing_comment': None}, VARCHAR(length=6), Enum('NONE', 'DAILY', 'WEEKLY', 'MONTHLY', name='repeatpattern'))], [('modify_type', None, 'r3_enum_values', 'repeat_pattern', {'existing_nullable': False, 'existing_server_default': False, 'existing_comment': None}, VARCHAR(length=6), Enum('none', 'daily', 'weekly', 'monthly', name='repeat_pattern_v'))]]
    ```

    On SQLite autogenerate did see something, but not the right thing. Variants 2 and 3 there are `VARCHAR(6)`, and the longest new name, `MONTHLY`, has seven letters. So Alembic wants to change the column type. The new `'monthly'` in the `CHECK` (variants 1 and 4) went unnoticed here too.

Autogenerate notices neither a new `Enum` value nor a changed `CHECK`. You write this migration by hand:

=== "`Enum` in PostgreSQL"

    ```python
    def upgrade() -> None:
        op.execute("ALTER TYPE repeat_pattern_v ADD VALUE 'monthly'")
    ```

    A check after running it: `SELECT enum_range(NULL::…)` → `{NONE,DAILY,WEEKLY,MONTHLY}`. Removing a value from a PostgreSQL type is no longer that easy: there is no `DROP VALUE`.

=== "`CHECK`"

    ```python
    def upgrade() -> None:
        op.drop_constraint("r1_valid", "reminders", type_="check")
        op.create_check_constraint("r1_valid", "reminders", "repeat_pattern IN ('none', 'daily', 'weekly', 'monthly')")
    ```

| | Django `choices` | 1. `String` + `CHECK` | 2. `Mapped[Enum]` | 3. `Enum` + values | 4. `Enum` as `VARCHAR` + `CHECK` |
|---|---|---|---|---|---|
| in Python | `str` | `str` | an `Enum` member | an `Enum` member | an `Enum` member |
| in the database | value | value | **name** | value | value |
| the database checks (PostgreSQL) | no | yes | yes, its own type | yes, its own type | yes |
| the database checks (SQLite) | no | yes | no | no | yes |
| a new value | no database migration | manual migration | `ALTER TYPE` by hand | `ALTER TYPE` by hand | manual migration |

**What to choose.** For most cases, **variant 4**: an `Enum` member in Python, a plain `VARCHAR` with the values in the database, just like in Django, and a `CHECK` on any database. Pydantic checks the client's input anyway: `repeat_pattern: RepeatPattern` in the schema answers `422` before the database is involved.

```mermaid
flowchart TD
    Q1{"should the database<br>stop a wrong value?"}
    Q1 -- no --> V0["String without CHECK<br>like Django choices"]
    Q1 -- yes --> Q2{"do you need a RepeatPattern<br>member in Python?"}
    Q2 -- no --> V1["1. String + CHECK<br>as in tables.py"]
    Q2 -- yes --> Q3{"a separate ENUM type<br>in PostgreSQL?"}
    Q3 -- no --> V4["4. Enum as VARCHAR + CHECK<br>the value 'daily' on any database"]
    Q3 -- yes --> Q4{"must the database hold<br>the values 'daily'?"}
    Q4 -- yes --> V3["3. Enum + values_callable<br>a new value: ALTER TYPE"]
    Q4 -- no --> V2["2. Mapped[RepeatPattern]<br>writes the names 'DAILY'"]
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class Q1,Q2,Q3,Q4 decision;
    class V0,V2 warning;
    class V1,V3 step;
    class V4 success;
```

### Creation time: five variants { #timestamps }

Now Taras's first question, the one about time. In examples from the internet Dmytro most often sees this line:

```python
created_at: Mapped[datetime.datetime] = mapped_column(server_default=text("TIMEZONE('utc', now())"))
```

It looks reliable: "store it in UTC". But a time without a time zone is like a photo of a clock with no city written under it. You can see the hands, but you cannot say what time it really is.

Five variants — five tables and the endpoints `POST /times/t1` … `/t4`, `POST /t5` and `PATCH /t5/1` in the same application. The response to each POST is JSON with the value of `created_at` and its `repr` in Python. This was run on PostgreSQL. The time zone of the database session is `Europe/Kyiv`, two hours away from UTC ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L314-L370), lines 314–370):

| | Code | DDL in PostgreSQL | In Python (`repr` from the response) |
|---|---|---|---|
| T1 | `server_default=text("TIMEZONE('utc', now())")` | `TIMESTAMP WITHOUT TIME ZONE DEFAULT TIMEZONE('utc', now())` | `datetime.datetime(2026, 12, 20, 21, 32, 30, 188733)` |
| T2 | `server_default=func.now()` | `TIMESTAMP WITHOUT TIME ZONE DEFAULT now()` | `datetime.datetime(2026, 12, 20, 23, 32, 30, 196792)` |
| T3 | `DateTime(timezone=True), server_default=func.now()` | `TIMESTAMP WITH TIME ZONE DEFAULT now()` | `datetime.datetime(2026, 12, 20, 23, 32, 30, 205377, tzinfo=zoneinfo.ZoneInfo(key='Europe/Kyiv'))` |
| T4 | `DateTime(timezone=True), default=lambda: datetime.now(datetime.UTC)` | `TIMESTAMP WITH TIME ZONE` (no `DEFAULT`) | `datetime.datetime(2026, 12, 20, 21, 32, 30, 214573, tzinfo=datetime.timezone.utc)` |
| T5 | `server_default=func.now(), onupdate=func.now()` | `TIMESTAMP WITH TIME ZONE DEFAULT now()` | `updated_at` changes on every `UPDATE` |

Here is how the client sees it — a request to T3, the column with a time zone ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L336-L347), lines 336–347):

```text
──► POST /times/t3
    SQL  BEGIN (implicit)
    SQL  SET TIME ZONE 'Europe/Kyiv'
    SQL  [cached since 0.1103s ago] {}
    SQL  INSERT INTO t3_tz_now DEFAULT VALUES RETURNING t3_tz_now.id, t3_tz_now.created_at
    SQL  [generated in 0.00008s] {}
    SQL  COMMIT
◄── 201 · SQL-запитів: 2
    {
      "created_at": "2026-12-20T23:32:30.205377+02:00",
      "repr": "datetime.datetime(2026, 12, 20, 23, 32, 30, 205377, tzinfo=zoneinfo.ZoneInfo(key='Europe/Kyiv'))"
    }
```

??? question "Think: T1 and T2 were written at the same moment. Why `21:32` and `23:32`, and which of them is right?"
    Both — and neither. A column without a time zone stores only the "hands of the clock". T1 wrote UTC time, T2 wrote Kyiv time, and the value itself does not tell you which. In JSON both arrive without a time zone (`"2026-12-20T21:32:30.188733"`), and Taras's app will read them as its own local time. A server in another time zone will read `23:32` as its own `23:32`.

    T3 and T4 store a **moment in time** together with a time zone (`tzinfo`), and there is no way to get it wrong: in JSON it is `+02:00` or `Z`. This is how Django works with `USE_TZ = True`. Our tables have `type_annotation_map = {datetime: DateTime(timezone=True)}`, so every `Mapped[datetime]` is T3.

The same moment in three columns:

```mermaid
flowchart TD
    subgraph M1["One moment: a write at 23:32 in Kyiv"]
        direction LR
        now["now() in the session<br>Europe/Kyiv"]
    end
    subgraph M2["What ended up in the column"]
        direction LR
        t1["T1: 21:32<br>no time zone"] ~~~ t2["T2: 23:32<br>no time zone"] ~~~ t3["T3: 23:32+02:00<br>with a time zone"]
    end
    subgraph M3["What you can say after reading it"]
        direction LR
        r12["T1, T2: there are hands,<br>but no city"] ~~~ r3["T3: 21:32 UTC,<br>on any server"]
    end
    M1 --> M2 --> M3
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class now step;
    class t1,t2 warning;
    class t3,r3 success;
    class r12 error;
```

Three more things the run showed:

- **`TIMEZONE('utc', now())` is PostgreSQL only.** On SQLite the same class fails on writing, and the client gets a 500 ([`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L254-L261), lines 254–261):

    ```text
    ──► POST /times/t1
        SQL  BEGIN (implicit)
        SQL  INSERT INTO t1_utc_naive DEFAULT VALUES RETURNING id, created_at
        SQL  [generated in 0.00009s] ()
        SQL  ROLLBACK
        помилка в ендпоінті: OperationalError: (sqlite3.OperationalError) unknown function: TIMEZONE()
    ◄── 500 · SQL-запитів: 1
        Internal Server Error
    ```

    `func.now()` is translated by the dialect for each database (`CURRENT_TIMESTAMP` in SQLite).

- **`now()` in PostgreSQL is the time when the transaction started, not "right now".** The endpoint `PATCH /t5/1` reads the row (the transaction has already begun), then "works" for 1.1 seconds inside the same transaction, and only then changes the title. `onupdate=func.now()` adds `updated_at=now()` to the `UPDATE`. For comparison, right after the `UPDATE` the endpoint asks the database for `clock_timestamp()`, the real current time. In the response, `"до"` means "before", `"після UPDATE"` means "after UPDATE", and the last key reads "clock_timestamp() right after UPDATE" ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L372-L396), lines 372–396):

    ```text
    ──► PATCH /t5/1
        SQL  BEGIN (implicit)
        SQL  SET TIME ZONE 'Europe/Kyiv'
        SQL  [cached since 0.1343s ago] {}
        SQL  SELECT t5_updated_at.id, t5_updated_at.title, t5_updated_at.updated_at
             FROM t5_updated_at
             WHERE t5_updated_at.id = %(pk_1)s::INTEGER
        SQL  [generated in 0.00009s] {'pk_1': 1}
        SQL  UPDATE t5_updated_at SET title=%(title)s::VARCHAR, updated_at=now() WHERE t5_updated_at.id = %(t5_updated_at_id)s::INTEGER
        SQL  [generated in 0.00016s] {'title': 'змінено', 't5_updated_at_id': 1}
        SQL  SELECT clock_timestamp()
        SQL  [generated in 0.00013s] {}
        SQL  COMMIT
        SQL  BEGIN (implicit)
        SQL  SELECT t5_updated_at.id, t5_updated_at.title, t5_updated_at.updated_at
             FROM t5_updated_at
             WHERE t5_updated_at.id = %(pk_1)s::INTEGER
        SQL  [generated in 0.00013s] {'pk_1': 1}
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 5
        {
          "до": "23:32:30.222235",
          "після UPDATE": "23:32:30.229406",
          "clock_timestamp() одразу після UPDATE": "23:32:31.334776"
        }
    ```

    `updated_at` moved only 7 ms away from the creation time (`23:32:30.222235` → `23:32:30.229406`): this is the moment the PATCH transaction started, that is the first `SET TIME ZONE`. And `clock_timestamp()` after the `UPDATE` shows `23:32:31.334776`, 1.1 seconds later. If a transaction is long, the "time of change" turns out to be the time it started. SQLite computes `CURRENT_TIMESTAMP` for each command separately and only to the second: there `updated_at` moved by one second, `21:32:28` → `21:32:29` ([`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L298-L314), lines 298–314).

- **T4 — Python sets the time, like `auto_now_add` in Django.** The `INSERT` parameters show a value from Python: `{'created_at': datetime.datetime(2026, 12, 20, 21, 32, 30, 214573, tzinfo=datetime.timezone.utc)}` ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L349-L360), lines 349–360). The endpoint returns exactly this value without reading it back from the database, so the JSON has UTC marked with `Z`. The table has no `DEFAULT`, so a row inserted with raw SQL will be left without a time (and with `NOT NULL` it will not be inserted at all).

### `Annotated`: a column template { #annotated }

Taras's third question is about repetition. It is a fair point: in [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/notes_app/tables.py) the line `mapped_column(primary_key=True)` is repeated 10 times, and `created_at` with `server_default` is in four classes. Changing how time behaves means going through all of them without missing a single one.

The repetition is removed by the same `Annotated` you already know from FastAPI (`Annotated[str, Query(...)]`): **a type + settings**, described once ([`07_annotated.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/07_annotated.py)):

```python
from typing import Annotated

intpk = Annotated[int, mapped_column(primary_key=True)]
str200 = Annotated[str, mapped_column(String(200))]
created_at = Annotated[datetime.datetime, mapped_column(server_default=func.now())]
updated_at = Annotated[datetime.datetime, mapped_column(server_default=func.now(), onupdate=func.now())]


class Base(DeclarativeBase):
    type_annotation_map = {datetime.datetime: DateTime(timezone=True)}    # every datetime — with a time zone


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[intpk]
    title: Mapped[str200]
    content: Mapped[str] = mapped_column(default="")     # a template and a plain mapped_column together
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]
```

The DDL that the application creates at startup, and the check `Notebook.__table__.c.id is not Note.__table__.c.id` (the last line says "columns of different tables are different objects") ([`annotated_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/annotated_pg.txt#L9-L18), lines 9–18):

```text
CREATE TABLE notes (
	id SERIAL NOT NULL,
	title VARCHAR(200) NOT NULL,
	content VARCHAR NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id)
)

--- колонки різних таблиць — різні об'єкти: True
```

The table is the same as without templates. Each class gets **its own** column: `True` means that the notebook's `id` and the note's `id` are different objects, even though both are described by the single line `intpk`.

The template works in queries too. Dmytro creates a note, "Купити молоко" ("Buy milk"), and then changes its title to "Купити молоко і хліб" ("Buy milk and bread"): the database sets `created_at` and `updated_at`, and `onupdate` from the `updated_at` template adds `updated_at=now()` to the `UPDATE` ([`annotated_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/annotated_pg.txt#L22-L60), lines 22–60):

```text
=== 1. POST: created_at і updated_at ставить база (server_default з шаблону)

──► POST /notes   тіло: {"title": "Купити молоко"}
    SQL  BEGIN (implicit)
    SQL  INSERT INTO notes (title, content) VALUES (%(title)s::VARCHAR, %(content)s::VARCHAR) RETURNING notes.id, notes.created_at, notes.updated_at
    SQL  [generated in 0.00012s] {'title': 'Купити молоко', 'content': ''}
    SQL  COMMIT
◄── 201 · SQL-запитів: 1
    {
      "id": 1,
      "title": "Купити молоко",
      "created_at": "2026-12-20T21:21:36.549675Z",
      "updated_at": "2026-12-20T21:21:36.549675Z"
    }

=== 2. PATCH: updated_at оновлює onupdate з шаблону

──► PATCH /notes/1   тіло: {"title": "Купити молоко і хліб"}
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.content, notes.created_at, notes.updated_at
         FROM notes
         WHERE notes.id = %(pk_1)s::INTEGER
    SQL  [generated in 0.00022s] {'pk_1': 1}
    SQL  UPDATE notes SET title=%(title)s::VARCHAR, updated_at=now() WHERE notes.id = %(notes_id)s::INTEGER
    SQL  [generated in 0.00015s] {'title': 'Купити молоко і хліб', 'notes_id': 1}
    SQL  COMMIT
    SQL  BEGIN (implicit)
    SQL  SELECT notes.updated_at
         FROM notes
         WHERE notes.id = %(pk_1)s::INTEGER
    SQL  [generated in 0.00015s] {'pk_1': 1}
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 3
    {
      "id": 1,
      "title": "Купити молоко і хліб",
      "created_at": "2026-12-20T21:21:36.549675Z",
      "updated_at": "2026-12-20T21:21:37.661454Z"
    }
```

??? question "Think: the `created_at` template has no `timezone=True`. Where does `WITH TIME ZONE` come from?"
    From `type_annotation_map` in `Base`: it says that every `datetime` is `DateTime(timezone=True)`. The template describes the **behavior** of the column (the default value), and `Base` describes the **type** for the whole project. This way settings are not duplicated between columns or between tables.

Other people's templates often have `datetime.datetime.utcnow` as the default value. Dmytro tries it on mum's reminders, Python 3.12: `remind_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=datetime.datetime.utcnow)` and `POST /reminders` ([`annotated_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/annotated_pg.txt#L62-L73), lines 62–73):

```text
=== 3. default=datetime.datetime.utcnow (як у прикладі) на Python 3.12+

──► POST /reminders
    SQL  BEGIN (implicit)
    SQL  INSERT INTO reminders (remind_at) VALUES (%(remind_at)s::TIMESTAMP WITHOUT TIME ZONE) RETURNING reminders.id
    SQL  [generated in 0.00018s] {'remind_at': datetime.datetime(2026, 12, 20, 21, 21, 37, 691440)}
    SQL  COMMIT
◄── 201 · SQL-запитів: 1
    {"remind_at": "2026-12-20T21:21:37.691440", "repr": "datetime.datetime(2026, 12, 20, 21, 21, 37, 691440)"}
    DeprecationWarning: datetime.datetime.utcnow() is deprecated and scheduled for removal in a future version. Use timezone-aware objects to represent datetimes in UTC: datetime.datetime.now(datetime.UTC).
    значення без поясу → у JSON немає «Z» чи «+00:00»; клієнт не знає, що це UTC
    замість нього: default=lambda: datetime.datetime.now(datetime.UTC) і DateTime(timezone=True)
```

The last two lines of the output say: the value has no time zone, so the JSON has no "Z" or "+00:00" and the client does not know this is UTC; use `default=lambda: datetime.datetime.now(datetime.UTC)` and `DateTime(timezone=True)` instead. `utcnow()` gives UTC **without** a time zone mark — the same problem as T1 above. If Python should set the time, use `lambda: datetime.datetime.now(datetime.UTC)`; if the database should, use `func.now()`.

One more kind of template is a **type label** without `mapped_column` inside: `Annotated` carries only a number, and the column type for the label is set by `type_annotation_map` in `Base` ([`12_repr.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/12_repr.py)):

```python
str_256 = Annotated[str, 256]                     # a label: "a string up to 256"


class Base(DeclarativeBase):
    type_annotation_map = {str_256: String(256)}  # label → column type


class Note(Base):
    title: Mapped[str_256]                        # → title VARCHAR(256) NOT NULL
```

The DDL from the label ([`repr_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/repr_sqlite.txt#L1-L10), lines 1–10):

```text
--- 1. str_256 → VARCHAR(256)
CREATE TABLE notes (
	id SERIAL NOT NULL,
	title VARCHAR(256) NOT NULL,
	content VARCHAR NOT NULL,
	notebook_id INTEGER,
	done BOOLEAN NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(notebook_id) REFERENCES notebooks (id)
)
```

The difference from `str200` above: `str200` carries a whole `mapped_column(...)` (you can add `default`, `index`), while `str_256` carries only the type. Both variants work.

### `__repr__` in `Base` { #repr }

To check the data transfer, Dmytro writes to the server log what the endpoint has loaded. The request `GET /plain/1` to a model without its own `__repr__` (the line `лог: завантажили …` means "log: loaded …") ([`repr_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/repr_sqlite.txt#L14-L25), lines 14–25):

```text
=== 2. repr без власного __repr__: у лозі нічого не зрозуміло

──► GET /plain/1
    SQL  BEGIN (implicit)
    SQL  SELECT plain_notes.id, plain_notes.title
         FROM plain_notes
         WHERE plain_notes.id = ?
    SQL  [generated in 0.00016s] (1,)
    лог: завантажили <__main__.NoReprNote object at 0x…>
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    {"id": 1, "title": "Купити молоко"}
```

The response to the client is correct, but the log says `<__main__.NoReprNote object at 0x…>`.
No id, no title — only an address in memory. In Django you write `__str__` in every model for this. In SQLAlchemy it is handy to write `__repr__` **once** in `Base`, and all models will inherit it:

```python
class Base(DeclarativeBase):
    repr_cols_num = 3                    # show the first N columns
    repr_cols: tuple[str, ...] = ()      # and these too — for a particular model

    def __repr__(self) -> str:
        """Columns only: a relationship in repr may go to the database."""
        cols = [f"{col}={getattr(self, col)!r}"
                for idx, col in enumerate(self.__table__.columns.keys())
                if col in self.repr_cols or idx < self.repr_cols_num]
        return f"<{self.__class__.__name__} {', '.join(cols)}>"


class Note(Base):
    repr_cols_num = 2
    repr_cols = ("done",)
    ...
```

The same log in `GET /notebooks/1` with the `repr` from `Base` ([`repr_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/repr_sqlite.txt#L27-L43), lines 27–43):

```text
=== 3. repr з Base: repr_cols_num і repr_cols

──► GET /notebooks/1
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00016s] (1,)
    SQL  SELECT notes.id, notes.title, notes.content, notes.notebook_id, notes.done
         FROM notes
         WHERE notes.notebook_id = ? ORDER BY notes.id
    SQL  [generated in 0.00012s] (1,)
    лог: завантажили <Notebook id=1, title='Робота'>
    лог: нотатки [<Note id=1, title='Звіт', done=False>, <Note id=2, title='Дзвінок', done=True>]
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    {"title": "Робота", "notes": ["Звіт", "Дзвінок"]}
```

`self.__table__.columns.keys()` gives the columns of the table, not the `relationship`s. This is on purpose, and here is why. Just for a minute, Dmytro adds the note's notebook to the log line:

```python
log.info("<Note id=%s notebook=%r>", note.id, note.notebook)
```

The endpoint `GET /notes/1/log-relationship` returns only `id` and the title, but now there are two SQL queries: the second one, `SELECT notebooks`, went to the database only for the sake of a line in the log ([`repr_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/repr_sqlite.txt#L45-L60), lines 45–60):

```text
=== 4. А якщо в repr показати relationship (note.notebook)?

──► GET /notes/1/log-relationship
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.content, notes.notebook_id, notes.done
         FROM notes
         WHERE notes.id = ?
    SQL  [generated in 0.00010s] (1,)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00006s] (1,)
    лог: <Note id=1 notebook=<Notebook id=1, title='Робота'>>
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    {"id": 1, "title": "Звіт"}
```

If the note was loaded by a helper function with its own session, and that session is already closed, the same log line brings down the whole request ([`repr_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/repr_sqlite.txt#L62-L73), lines 62–73):

```text
    той самий лог, коли сесію вже закрила допоміжна функція:

──► GET /notes/2/log-detached
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.content, notes.notebook_id, notes.done
         FROM notes
         WHERE notes.id = ?
    SQL  [cached since 0.002987s ago] (2,)
    SQL  ROLLBACK
    помилка в ендпоінті: DetachedInstanceError: Parent instance <Note at 0x…> is not bound to a Session; lazy load operation of attribute 'notebook' cannot proceed
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

And the `repr` from `Base`, which shows only columns, works even after the session is closed ([`repr_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/repr_sqlite.txt#L75-L86), lines 75–86):

```text
    а repr з Base після закриття сесії:

──► GET /notes/2/log-detached-base
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.content, notes.notebook_id, notes.done
         FROM notes
         WHERE notes.id = ?
    SQL  [cached since 0.005047s ago] (2,)
    SQL  ROLLBACK
    лог: завантажили <Note id=2, title='Дзвінок', done=True>
◄── 200 · SQL-запитів: 1
    {"id": 2, "title": "Дзвінок"}
```

??? question "Think: why is a `repr` that goes to the database dangerous?"
    `repr` is called implicitly: by `print`, a log, a debugger, an error message. If it touches a `relationship`, every such call is a hidden `SELECT` (a hundred queries in a list of a hundred notes), and outside a session it is a new error instead of a clear message about the old one. And in an `AsyncSession` such a `repr` always fails (`MissingGreenlet`).

### `__table_args__`: indexes and constraints { #table-args }

The data has been moved. A week later Taras finds two "Звіт" ("Report") notes in the "Робота" ("Work") notebook and a note with priority `-1`. The form would not have let that through, but one import script was writing straight to the database.

A rule that lives only in a form is like a "do not enter" sign on a door with no lock. The lock is a constraint in the table itself. In Django, indexes and constraints live in `class Meta: indexes / constraints`. In SQLAlchemy it is the `__table_args__` tuple in the model class ([`17_table_args.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/17_table_args.py)):

```python
class Note(Base):
    __tablename__ = "notes"
    __table_args__ = (
        Index("ix_notes_title", "title"),
        CheckConstraint("priority > 0", name="ck_notes_priority_positive"),
        UniqueConstraint("notebook_id", "title", name="uq_notes_notebook_title"),
        {"comment": "нотатки користувача"},          # the dictionary goes LAST only
    )
    priority: Mapped[int | None]


class Notebook(Base):
    title: Mapped[str] = mapped_column(String(50), index=True)   # a shortcut for a single column
```

The DDL that SQLAlchemy builds from this at application startup (the same for SQLite and PostgreSQL, except `id INTEGER` / `SERIAL`; [`table_args_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/table_args_pg.txt#L3-L15), lines 3–15):

```text
--- 1. DDL з __table_args__
CREATE TABLE notes (
	id SERIAL NOT NULL,
	title VARCHAR(200) NOT NULL,
	priority INTEGER,
	notebook_id INTEGER NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_notes_priority_positive CHECK (priority > 0),
	CONSTRAINT uq_notes_notebook_title UNIQUE (notebook_id, title),
	FOREIGN KEY(notebook_id) REFERENCES notebooks (id)
)
CREATE INDEX ix_notebooks_title ON notebooks (title)
CREATE INDEX ix_notes_title ON notes (title)
```

`CheckConstraint` and `UniqueConstraint` go into `CREATE TABLE`. `Index` is a separate command: an index does not restrict the data, it only speeds up the search. SQLAlchemy does not accept the dictionary anywhere but in last place: `ArgumentError: 'SchemaItem' object, such as a 'Column' or a 'Constraint' expected, got {'comment': 'x'}`.

What the database lets through. Dmytro repeats Taras's import through the API: `POST /notes` with bad data, bypassing the form. The Pydantic schema here checks nothing on purpose, so the table decides everything. The `IntegrityError` handler turns a `CHECK` refusal into `422` and a `UNIQUE` refusal into `409 Conflict`. The notes are "Звіт" ("Report"), "План" ("Plan") and "Дзвінок" ("Call"), and the last request sends the same title to the same notebook again:

=== "PostgreSQL"

    [`table_args_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/table_args_pg.txt#L17-L51), lines 17–51

    ```text
    --- 2. Що пропускає база

    ──► POST /notes   тіло: {"title": "Звіт", "priority": 2}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (%(title)s::VARCHAR, %(priority)s::INTEGER, %(notebook_id)s::INTEGER) RETURNING notes.id
        SQL  [generated in 0.00012s] {'title': 'Звіт', 'priority': 2, 'notebook_id': 1}
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 1
        {"id": 1, "title": "Звіт", "priority": 2}

    ──► POST /notes   тіло: {"title": "План", "priority": -1}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (%(title)s::VARCHAR, %(priority)s::INTEGER, %(notebook_id)s::INTEGER) RETURNING notes.id
        SQL  [cached since 0.01072s ago] {'title': 'План', 'priority': -1, 'notebook_id': 1}
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 1
        {"detail": "new row for relation \"notes\" violates check constraint \"ck_notes_priority_positive\""}

    ──► POST /notes   тіло: {"title": "Дзвінок", "priority": null}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (%(title)s::VARCHAR, %(priority)s::INTEGER, %(notebook_id)s::INTEGER) RETURNING notes.id
        SQL  [cached since 0.0142s ago] {'title': 'Дзвінок', 'priority': None, 'notebook_id': 1}
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 1
        {"id": 3, "title": "Дзвінок", "priority": null}

        той самий title у тому ж записнику:

    ──► POST /notes   тіло: {"title": "Звіт", "priority": 1}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (%(title)s::VARCHAR, %(priority)s::INTEGER, %(notebook_id)s::INTEGER) RETURNING notes.id
        SQL  [cached since 0.02181s ago] {'title': 'Звіт', 'priority': 1, 'notebook_id': 1}
        SQL  ROLLBACK
    ◄── 409 · SQL-запитів: 1
        {"detail": "duplicate key value violates unique constraint \"uq_notes_notebook_title\""}
    ```

=== "SQLite"

    [`table_args_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/table_args_sqlite.txt#L17-L51), lines 17–51

    ```text
    --- 2. Що пропускає база

    ──► POST /notes   тіло: {"title": "Звіт", "priority": 2}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (?, ?, ?)
        SQL  [generated in 0.00012s] ('Звіт', 2, 1)
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 1
        {"id": 1, "title": "Звіт", "priority": 2}

    ──► POST /notes   тіло: {"title": "План", "priority": -1}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (?, ?, ?)
        SQL  [cached since 0.003783s ago] ('План', -1, 1)
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 1
        {"detail": "CHECK constraint failed: ck_notes_priority_positive"}

    ──► POST /notes   тіло: {"title": "Дзвінок", "priority": null}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (?, ?, ?)
        SQL  [cached since 0.006782s ago] ('Дзвінок', None, 1)
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 1
        {"id": 2, "title": "Дзвінок", "priority": null}

        той самий title у тому ж записнику:

    ──► POST /notes   тіло: {"title": "Звіт", "priority": 1}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (?, ?, ?)
        SQL  [cached since 0.009814s ago] ('Звіт', 1, 1)
        SQL  ROLLBACK
    ◄── 409 · SQL-запитів: 1
        {"detail": "UNIQUE constraint failed: notes.notebook_id, notes.title"}
    ```

In short:

| Insert | SQLite | PostgreSQL |
|---|---|---|
| `priority=2` | `201`, written | `201`, written |
| `priority=-1` | `422`: `CHECK constraint failed: ck_notes_priority_positive` | `422`: `new row for relation "notes" violates check constraint "ck_notes_priority_positive"` |
| `priority=None` | **`201`, written** | **`201`, written** |
| the same `title` in the same notebook | `409`: `UNIQUE constraint failed: notes.notebook_id, notes.title` | `409`: `duplicate key value violates unique constraint "uq_notes_notebook_title"` |

??? question "Think: why did `priority=None` pass `CHECK (priority > 0)`?"
    `NULL > 0` is not `False` but `NULL` ("unknown"). `CHECK` rejects a row only when the condition is **false**, and it lets "unknown" through. If `NULL` is not allowed, use a column without `| None` (that is `NOT NULL`) or the condition `priority IS NOT NULL AND priority > 0`.

**The name of a constraint is part of the error message.** It is what you see in the logs, and it is what Alembic writes in `op.drop_constraint(...)`. So give names that are clear and follow a pattern: `ck_<table>_<meaning>`, `uq_…`, `ix_…` (a typo in a name, such as `checl_…` instead of `ck_…`, will live in the database until you rename it with a migration).

**Does the index work?** Ask the database. Dmytro adds 500 notes (`POST /notes/bulk?n=500`) and a service endpoint `GET /debug/explain`, which returns the plan of the query `WHERE title = 'нотатка 7'` (`нотатка 7` is "note 7"):

=== "SQLite"

    [`table_args_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/table_args_sqlite.txt#L53-L65), lines 53–65

    ```text
    --- 3. Чи використовує база індекс (EXPLAIN)

    ──► POST /notes/bulk?n=500
    ◄── 201 · SQL-запитів: 500
        {"inserted": 500}

    ──► GET /debug/explain?title=нотатка 7
        SQL  BEGIN (implicit)
        SQL  EXPLAIN QUERY PLAN SELECT id FROM notes WHERE title = ?
        SQL  [generated in 0.00008s] ('нотатка 7',)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        ["SEARCH notes USING COVERING INDEX ix_notes_title (title=?)"]
    ```

=== "PostgreSQL"

    [`table_args_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/table_args_pg.txt#L53-L70), lines 53–70

    ```text
    --- 3. Чи використовує база індекс (EXPLAIN)

    ──► POST /notes/bulk?n=500
    ◄── 201 · SQL-запитів: 1
        {"inserted": 500}

    ──► GET /debug/explain?title=нотатка 7
        SQL  BEGIN (implicit)
        SQL  ANALYZE notes
        SQL  [generated in 0.00008s] {}
        SQL  EXPLAIN SELECT id FROM notes WHERE title = %(t)s
        SQL  [generated in 0.00009s] {'t': 'нотатка 7'}
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        [
          "Index Scan using ix_notes_title on notes  (cost=0.27..8.29 rows=1 width=4)",
          "  Index Cond: ((title)::text = 'нотатка 7'::text)"
        ]
    ```

    On PostgreSQL the endpoint first runs `ANALYZE notes`: it updates the table statistics that the planner uses to choose a way to search.

`POST /notes/bulk` only prepares the data, and its SQL is not printed in the output. You can still see the counter: on SQLite 500 rows went as 500 separate `INSERT`s, on PostgreSQL as a single batch.

Django ↔ SQLAlchemy:

| Django `Meta` | SQLAlchemy |
|---|---|
| `db_index=True` | `mapped_column(index=True)` |
| `indexes = [models.Index(fields=["title"], name="…")]` | `Index("…", "title")` in `__table_args__` |
| `constraints = [models.CheckConstraint(condition=Q(priority__gt=0), name="…")]` | `CheckConstraint("priority > 0", name="…")` |
| `constraints = [models.UniqueConstraint(fields=["notebook", "title"], name="…")]` | `UniqueConstraint("notebook_id", "title", name="…")` |
| `db_table_comment = "…"` | `{"comment": "…"}` last in `__table_args__` |

`CHECK` in Django is the same SQL, but you write it with `Q`. In SQLAlchemy you write it as a string of SQL, so a typo in a column name will show up only at `create_all` or in a migration, not earlier.

## Relationships: `ForeignKey` and `relationship` { #relationships }

The columns are ready. Now the first item on Dmytro's list: relationships. In Django, Dmytro wrote `notebook = models.ForeignKey(Notebook, ...)` and got everything at once. In SQLAlchemy the `Note` class has two lines about the same notebook, and at first this looks like repetition.

### `ForeignKey` is for the database, `relationship` is for Python { #fk-vs-relationship }

Imagine a card in a card catalog. On it is written the number of the drawer where the notebook lies: that is the `ForeignKey`, a plain number in a column. And `relationship` is a hand that uses this number to open the drawer by itself and gives you the notebook. The database needs the number; you, in Python, need the hand.

??? question "Think: if `relationship` does not create a column, why have it at all?"
    Without it, all you have is `note.notebook_id == 1`. To get the notebook's title, you would have to write `session.get(Notebook, note.notebook_id)` every time. `relationship` does this for you: `note.notebook.title`. It also knows the reverse side (`nb.notes`), can add to the collection, and tells the session in which order to run the `INSERT`s.

In Django, `ForeignKey` does two jobs at once: the `notebook_id` column and the `note.notebook` attribute. In SQLAlchemy these are two lines. Let's check:

```python
note = Note(user_id=nb.user_id, notebook=nb, title="План на тиждень")
session.add(note); session.flush()
print("note.notebook_id →", note.notebook_id)
print("note.notebook    →", note.notebook)
print("nb.notes         →", [n.title for n in nb.notes])
```

```text
note.notebook_id → 1
note.notebook    → <notes_app.tables.Notebook object at 0x7d319ed75e50>
nb.notes         → ['План на тиждень']
```

The note here is called `"План на тиждень"` ("Plan for the week"), and it shows up in `nb.notes` by itself.

And the `notes` table itself has no `notebook` or `tags` column: `[c.name for c in Note.__table__.columns]` returns `['id', 'user_id', 'notebook_id', 'title', 'content', 'priority', 'is_pinned', 'is_archived', 'due_date', 'created_at', 'updated_at']`, while the class has four `relationship`s: `['user', 'notebook', 'tags', 'reminders']`.

```mermaid
graph LR
    subgraph PY["The Note class in Python"]
        fk["notebook_id: Mapped[int | None]<br>mapped_column(ForeignKey)"]
        rel["notebook: Mapped[Notebook | None]<br>relationship()"]
    end
    subgraph DB["The notes table in the database: no notebook column"]
        col["notebook_id INTEGER<br>REFERENCES notebooks(id)"]
    end
    obj["a Notebook object<br>“Робота” (Work)"]
    fk -- "column" --> col
    rel -- "reads notebook_id,<br>gives an object" --> obj
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class fk,col step;
    class rel warning;
    class obj success;
```

### Four kinds of relationships { #relationship-kinds }

In Django you can see the kind of relationship from the field name: `OneToOneField`, `ForeignKey`, `ManyToManyField`. In SQLAlchemy two decisions define it: **where the `ForeignKey` is** (and whether it is `unique`) and **what stands in `Mapped[...]` for the `relationship`**: one object or `list[...]` ([`10_relationships.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/10_relationships.py)):

| Kind | In the project | Django | SQLAlchemy: column | SQLAlchemy: `relationship` |
|---|---|---|---|---|
| one to one | `User` ── `UserProfile` | `OneToOneField(User)` | `ForeignKey("users.id"), unique=True` | <code>profile: Mapped["UserProfile &#124; None"]</code> — one object on both sides |
| many to one | `Note` → `Notebook` | `ForeignKey(Notebook)` | <code>notebook_id: Mapped[int &#124; None] = mapped_column(ForeignKey("notebooks.id"))</code> | <code>notebook: Mapped[Notebook &#124; None]</code> |
| one to many | `Notebook` → `notes` | `related_name='notes'` | the same `notebook_id` column — there is no new one | `notes: Mapped[list["Note"]]` |
| many to many | `Note` ── `Tag` | `ManyToManyField(Tag)` | a separate `Table("note_tags", …)` with two FKs | `tags: Mapped[list[Tag]] = relationship(secondary=note_tags)` |

The same relationships on the project's tables. Each line is a column with a `ForeignKey`, not a `relationship`:

```mermaid
erDiagram
    users ||--o| user_profiles : "1:1, user_id UNIQUE"
    users ||--o{ notebooks : "1:N, user_id"
    notebooks |o--o{ notes : "N:1, notebook_id SET NULL"
    notes ||--o{ note_tags : "note_id CASCADE"
    tags ||--o{ note_tags : "tag_id CASCADE"
    notes ||--o{ reminders : "note_id CASCADE"
    note_tags {
        INTEGER note_id PK
        INTEGER tag_id PK
    }
```

"Many to one" and "one to many" are **one and the same relationship** seen from different sides: there is one column (`notes.notebook_id`) but two `relationship`s. `back_populates` ties them together.

```python
class Notebook(Base):
    notes: Mapped[list["Note"]] = relationship(back_populates="notebook")          # 1:N — a list


class Note(Base):
    notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id", ondelete="SET NULL"))
    notebook: Mapped[Notebook | None] = relationship(back_populates="notes")       # N:1 — one object
```

Dmytro checks all four kinds on an API. First comes Mum: `POST /users` with a profile, `POST /users/1/notebooks` for the notebook "Робота" ("Work"), and two notes with tags. Here is the second one, "Звіт" ("Report"). The tag "дім" ("home") is already in the database, so SQLAlchemy only adds a pair to the link table ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L82-L100), lines 82–100). In this output `тіло` is the request body, and `SQL-запитів` is the number of SQL queries:

```text
──► POST /notes   тіло: {"title": "Звіт", "notebook_id": 1, "tags": ["дім"]}
    SQL  BEGIN (implicit)
    SQL  SELECT tags.id, tags.name
         FROM tags
         WHERE tags.name = ?
    SQL  [cached since 0.007909s ago] ('дім',)
    SQL  INSERT INTO notes (notebook_id, title) VALUES (?, ?)
    SQL  [cached since 0.007087s ago] (1, 'Звіт')
    SQL  INSERT INTO note_tags (note_id, tag_id) VALUES (?, ?)
    SQL  [generated in 0.00006s] (2, 1)
    SQL  COMMIT
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.user_id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [cached since 0.005147s ago] (1,)
    SQL  ROLLBACK
◄── 201 · SQL-запитів: 4
    {"id": 2, "title": "Звіт", "notebook": {"title": "Робота"}, "tags": [{"name": "дім"}]}
```

Now reading. The endpoints return ORM objects, and the nested `response_model`s walk along the relationships. A user: `profile` is one object (1:1), `notebooks` is a list (1:N). A note: `notebook` is one object (N:1), `tags` is a list (M:N). And M:N from the other side: the notes of the tag "дім" ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L102-L161), lines 102–161). The first note is "Купити молоко" ("Buy milk"), and its second tag is "покупки" ("shopping"):

```text
=== 2. 1:1 і 1:N: GET користувача — profile один об'єкт, notebooks список

──► GET /users/1
    SQL  BEGIN (implicit)
    SQL  SELECT users.id, users.username
         FROM users
         WHERE users.id = ?
    SQL  [generated in 0.00008s] (1,)
    SQL  SELECT user_profiles.id, user_profiles.user_id, user_profiles.bio
         FROM user_profiles
         WHERE ? = user_profiles.user_id
    SQL  [generated in 0.00014s] (1,)
    SQL  SELECT notebooks.id, notebooks.user_id, notebooks.title
         FROM notebooks
         WHERE ? = notebooks.user_id
    SQL  [generated in 0.00008s] (1,)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 3
    {"username": "olena", "profile": {"bio": "люблю списки"}, "notebooks": [{"title": "Робота"}]}

=== 3. N:1 і M:N: GET нотатки — notebook один об'єкт, tags список

──► GET /notes/1
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE notes.id = ?
    SQL  [generated in 0.00009s] (1,)
    SQL  SELECT notebooks.id, notebooks.user_id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [cached since 0.01625s ago] (1,)
    SQL  SELECT tags.id, tags.name
         FROM tags, note_tags
         WHERE ? = note_tags.note_id AND tags.id = note_tags.tag_id
    SQL  [generated in 0.00008s] (1,)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 3
    {
      "id": 1,
      "title": "Купити молоко",
      "notebook": {"title": "Робота"},
      "tags": [{"name": "дім"}, {"name": "покупки"}]
    }

=== 4. M:N з іншого боку: нотатки тегу «дім»

──► GET /tags/дім/notes
    SQL  BEGIN (implicit)
    SQL  SELECT tags.id, tags.name
         FROM tags
         WHERE tags.name = ?
    SQL  [cached since 0.02504s ago] ('дім',)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes, note_tags
         WHERE ? = note_tags.tag_id AND notes.id = note_tags.note_id
    SQL  [generated in 0.00009s] (1,)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    [{"title": "Купити молоко"}, {"title": "Звіт"}]
```

Every relationship that serialization touches is a separate `SELECT`: three SQL queries per user, three per note. How to get rid of these queries is something Dmytro will work out in the section [on the number of queries](#loading).

The last request is `back_populates` in action. The endpoint adds a draft, "Чернетка" ("Draft"), through the list, `notebook.notes.append(draft)`, and prints `draft.notebook` to the server console even before `commit()` ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L163-L180), lines 163–180):

```text
=== 5. back_populates: додали нотатку з одного боку — видно з іншого

──► POST /notebooks/1/draft
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.user_id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00007s] (1,)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [generated in 0.00006s] (1,)
    draft.notebook → Робота (ще до commit)
    SQL  INSERT INTO notes (notebook_id, title) VALUES (?, ?)
    SQL  [cached since 0.0298s ago] (1, 'Чернетка')
    SQL  COMMIT
◄── 201 · SQL-запитів: 3
    {"id": 3, "notebook_id": 1}
```

`append` filled in `draft.notebook` right away, before `commit()` (`ще до commit` in the output means just that): `back_populates` keeps both sides in sync in memory. The database has only one column, and it is filled in during `flush` (`INSERT … (1, 'Чернетка')`).

**One to one rests on `unique=True`.** With it, the database itself will not let a second profile in. Here is the DDL ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L1-L9), lines 1–9) and `POST /users/1/profile` for Mum, who already has a profile; the `IntegrityError` handler answers `409 Conflict` ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L182-L190), lines 182–190):

```text
=== DDL (PostgreSQL)
CREATE TABLE user_profiles (
	id SERIAL NOT NULL,
	user_id INTEGER NOT NULL,
	bio VARCHAR(200) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (user_id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
)

=== 6. 1:1: другий профіль для olena — unique=True не пускає → 409

──► POST /users/1/profile   тіло: {"bio": "другий"}
    SQL  BEGIN (implicit)
    SQL  INSERT INTO user_profiles (user_id, bio) VALUES (?, ?)
    SQL  [cached since 0.043s ago] (1, 'другий')
    SQL  ROLLBACK
◄── 409 · SQL-запитів: 1
    {"detail": "UNIQUE constraint failed: user_profiles.user_id"}
```

??? question "Think: what if you forget `unique=True` but leave the `relationship` with a single object?"
    Then the relationship is "one to one" only in Python, while in the database it is a plain "one to many". The database will accept two profiles, and SQLAlchemy will return one of them and print a warning ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L203-L230), lines 203–230):

    ```text
    === 8. 1:1 БЕЗ unique=True: база приймає два профілі

    ──► POST /u2-demo
        SQL  BEGIN (implicit)
        SQL  INSERT INTO u2 (id) VALUES (?)
        SQL  [generated in 0.00009s] (1,)
        SQL  INSERT INTO p2 (user_id) VALUES (?) RETURNING id
        SQL  [generated in 0.00005s (insertmanyvalues) 1/2 (ordered; batch not supported)] (1,)
        SQL  INSERT INTO p2 (user_id) VALUES (?) RETURNING id
        SQL  [insertmanyvalues 2/2 (ordered; batch not supported)] (1,)
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 3
        {"профілів у базі для u2.id=1": 2}

    ──► GET /u2/1/profile
        SQL  BEGIN (implicit)
        SQL  SELECT u2.id
             FROM u2
             WHERE u2.id = ?
        SQL  [generated in 0.00008s] (1,)
        SQL  SELECT p2.id, p2.user_id
             FROM p2
             WHERE ? = p2.user_id
        SQL  [generated in 0.00010s] (1,)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        {"profile.id": 1}
        SAWarning: Multiple rows returned with uselist=False for lazily-loaded attribute 'U2.profile'
    ```

    The first response says that the database holds two profiles for this user. The client got `200` and the first profile. Only the warning in the server console knows about the second one.

    Django's `OneToOneField` adds `UNIQUE` by itself. In SQLAlchemy this is your decision, so `unique=True` on the FK is a required half of a "one to one" relationship.

**Many to many** is a link table with two FKs, and both together form the primary key. After "Купити молоко" with the tags "дім" and "покупки" and "Звіт" with the tag "дім", it holds the pairs `(note_id, tag_id)` ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L192-L201), lines 192–201):

```text
=== 7. M:N: таблиця-зв'язка у базі

──► GET /note-tags
    SQL  BEGIN (implicit)
    SQL  SELECT note_tags.note_id, note_tags.tag_id
         FROM note_tags ORDER BY note_tags.note_id, note_tags.tag_id
    SQL  [generated in 0.00006s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [[1, 1], [1, 2], [2, 1]]
```

Django creates such a table by itself (`hello_app_note_tags`, with a separate `id`); here you describe it. When the relationship needs its own data (for example, "when the tag was added"), the link table becomes a full class; in Django that is `ManyToManyField(through=...)`.

### `back_populates`: two sides of one relationship { #back-populates }

Dmytro adds a draft to the notebook "Робота" through the list: `work.notes.append(draft)`. And right away, before `commit()`, asks for `draft.notebook`.

??? question "Think: the `notebook_id` column is filled in only during `flush`. What will `draft.notebook` return before that?"
    It depends on whether the two `relationship`s know about each other. If they are tied with `back_populates`, SQLAlchemy fills in the other side in memory at once: `Робота`. If not, you get `None`, right up to `commit()`. Let's check all three variants.

`back_populates="notebook"` tells SQLAlchemy: `Notebook.notes` and `Note.notebook` are **one** relationship seen from two sides. Three variants on the same notebook ↔ note pair ([`13_back_populates.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/13_back_populates.py)). Each has its own app with the same endpoint, `POST /notebooks/1/notes`: it adds a draft through `work.notes.append(draft)` and returns what it saw in `draft.notebook` before (`до`) and after (`після`) `commit()` ([`back_populates_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/back_populates_sqlite.txt#L3-L56), lines 3–56):

```text
--- 1. back_populates з обох боків

──► POST /notebooks/1/notes
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00011s] (1,)
    SQL  SELECT notes.id, notes.title, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [generated in 0.00008s] (1,)
    SQL  INSERT INTO notes (title, notebook_id) VALUES (?, ?)
    SQL  [generated in 0.00009s] ('Чернетка', 1)
    SQL  COMMIT
◄── 201 · SQL-запитів: 3
    {"до commit: draft.notebook": "Робота", "після commit: draft.notebook_id": 1, "draft.notebook": "Робота"}

--- 2. два relationship БЕЗ back_populates

──► POST /notebooks/1/notes
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00017s] (1,)
    SQL  SELECT notes.id, notes.title, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [generated in 0.00010s] (1,)
    SQL  INSERT INTO notes (title, notebook_id) VALUES (?, ?)
    SQL  [generated in 0.00009s] ('Чернетка', 1)
    SQL  COMMIT
◄── 201 · SQL-запитів: 3
    {"до commit: draft.notebook": null, "після commit: draft.notebook_id": 1, "draft.notebook": "Робота"}
    SAWarning: relationship 'Note.notebook' will copy column notebooks.id to column notes.notebook_id, which conflicts with relationship(s): 'Notebook.notes' (copies notebooks.id to notes.notebook_id).

--- 3. backref — relationship лише в Notebook

──► POST /notebooks/1/notes
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00010s] (1,)
    SQL  SELECT notes.id, notes.title, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [generated in 0.00007s] (1,)
    SQL  INSERT INTO notes (title, notebook_id) VALUES (?, ?)
    SQL  [generated in 0.00007s] ('Чернетка', 1)
    SQL  COMMIT
◄── 201 · SQL-запитів: 3
    {"до commit: draft.notebook": "Робота", "після commit: draft.notebook_id": 1, "draft.notebook": "Робота"}
```

The SQL is the same in all three, and the same thing is written to the database. The only difference is what the endpoint saw in memory before `commit()`: `"Робота"` or `null`.

- **Without `back_populates`** the two `relationship`s know nothing about each other. After `work.notes.append(draft)`, the `draft.notebook` side is empty until `commit()`. The database still gets the right data, but SQLAlchemy warns you: two relationships write to one column.
- **`backref="notebook"`** is an older way to write it: `relationship` on one side only, and SQLAlchemy adds the second attribute itself. It works the same way, but `Note.notebook` is not visible in the `Note` class, so the editor will suggest neither the attribute nor its type.

The first variant step by step:

```mermaid
flowchart TD
    subgraph B1["work.notes.append(draft)"]
        direction LR
        b1a["work.notes<br>+ Чернетка (Draft)"] --> b1b["back_populates:<br>draft.notebook = Робота (Work)"]
    end
    subgraph B2["before commit()"]
        direction LR
        b2a["draft.notebook → Робота"] ~~~ b2b["notebook_id in the database<br>not written yet"]
    end
    subgraph B3["commit(): flush"]
        direction LR
        b3a["INSERT INTO notes<br>notebook_id = 1"]
    end
    subgraph B4["after commit()"]
        direction LR
        b4a["draft.notebook_id → 1<br>draft.notebook → Робота"]
    end
    B1 --> B2 --> B3 --> B4
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class b1a,b3a step;
    class b1b warning;
    class b2a,b4a success;
    class b2b decision;
```

So in new code, use `back_populates` on both sides. Django does this itself: `ForeignKey(related_name="notes")` gives you both sides at once, `note.notebook` and `notebook.notes`.

### A filtered relationship: `primaryjoin` { #primaryjoin }

Taras wants the notebook's main page to show only pinned notes. Dmytro thinks: "I'll make a separate attribute, `notebook.pinned_notes`, like `notes` but with a condition." `primaryjoin` sets the relationship's condition instead of the usual `Notebook.id == Note.notebook_id` ([`14_primaryjoin.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/14_primaryjoin.py)). The notebook "Робота" holds "Звіт" ("Report", pinned), "Дзвінок" ("Call") and "План" ("Plan", pinned). The endpoints: `GET /notebooks/1/pinned` reads `pinned_notes`, `POST /notebooks/1/pinned` adds a pinned "Чернетка" ("Draft") to it, and `GET /notebooks/1/notes` shows what is really in the notebook.

=== "A. `primaryjoin` + `back_populates`"

    ```python
    pinned_notes: Mapped[list["Note"]] = relationship(
        back_populates="notebook",
        primaryjoin="and_(Notebook.id == Note.notebook_id, Note.is_pinned == True)",
    )
    ```

    [`primaryjoin_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/primaryjoin_sqlite.txt#L3-L61), lines 3–61

    ```text
    === A. primaryjoin + back_populates (як у поширених прикладах)

    ──► GET /notebooks/1/pinned
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [generated in 0.00012s] (1,)
        SQL  SELECT notebooks_1.id, notes.id, notes.title, notes.is_pinned, notes.notebook_id
             FROM notebooks AS notebooks_1 JOIN notes ON notebooks_1.id = notes.notebook_id AND notes.is_pinned = 1
             WHERE notebooks_1.id IN (?)
        SQL  [generated in 0.00013s] (1,)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        ["Звіт", "План"]

    ──► POST /notebooks/1/pinned
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [generated in 0.00011s] (1,)
        SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
             FROM notes
             WHERE ? = notes.notebook_id AND notes.is_pinned = 1
        SQL  [generated in 0.00008s] (1,)
        SQL  ROLLBACK
        помилка в ендпоінті: ValueError: Bidirectional attribute conflict detected: Passing object <Note at 0x…> to attribute "Notebook.pinned_notes" triggers a modify event on attribute "Notebook.notes" via the backref "Note.notebook".
    ◄── 500 · SQL-запитів: 2
        Internal Server Error
        …
    ──► GET /notebooks/1/notes
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [cached since 0.00784s ago] (1,)
        SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
             FROM notes
             WHERE ? = notes.notebook_id ORDER BY notes.id
        SQL  [generated in 0.00012s] (1,)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        [["Звіт", true], ["Дзвінок", false], ["План", true]]
        SAWarning: relationship 'Notebook.pinned_notes' will copy column notebooks.id to column notes.notebook_id, which conflicts with relationship(s): 'Notebook.notes' (copies notebooks.id to notes.notebook_id).
    ```

    Reading works. But `Note.notebook` now has **two** reverse sides, `notes` and `pinned_notes`, and the very first `append` fails (the line `помилка в ендпоінті`, "error in the endpoint"): the client gets a 500, and nothing has changed in the notebook. On top of that, the server warns that two relationships write to one column.

=== "B. `primaryjoin` + `viewonly=True`"

    ```python
    pinned_notes: Mapped[list["Note"]] = relationship(
        primaryjoin="and_(Notebook.id == Note.notebook_id, Note.is_pinned == True)",
        order_by="Note.id.desc()",
        viewonly=True,
    )
    ```

    [`primaryjoin_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/primaryjoin_sqlite.txt#L63-L105), lines 63–105

    ```text
    === B. primaryjoin + viewonly=True + order_by

    ──► GET /notebooks/1/pinned
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [generated in 0.00008s] (1,)
        SQL  SELECT notebooks_1.id, notes.id, notes.title, notes.is_pinned, notes.notebook_id
             FROM notebooks AS notebooks_1 JOIN notes ON notebooks_1.id = notes.notebook_id AND notes.is_pinned = 1
             WHERE notebooks_1.id IN (?) ORDER BY notes.id DESC
        SQL  [generated in 0.00010s] (1,)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        ["План", "Звіт"]

    ──► POST /notebooks/1/pinned
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [generated in 0.00007s] (1,)
        SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
             FROM notes
             WHERE ? = notes.notebook_id AND notes.is_pinned = 1 ORDER BY notes.id DESC
        SQL  [generated in 0.00006s] (1,)
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 2
        {"append": "без помилки"}

    ──► GET /notebooks/1/notes
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [cached since 0.003419s ago] (1,)
        SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
             FROM notes
             WHERE ? = notes.notebook_id ORDER BY notes.id
        SQL  [generated in 0.00007s] (1,)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        [["Звіт", true], ["Дзвінок", false], ["План", true]]
    ```

    `POST` answered `201` and `{"append": "без помилки"}` ("no error"), but there is no `INSERT` in the log, and the notebook has the same three notes. The relationship is read-only: there are no warnings, `order_by` sets the order, `selectinload` works. But `append` on it is silently ignored. Write through the main relationship, `notes`.

=== "C. `.and_()` in the query"

    ```python
    select(Notebook).where(Notebook.id == nb_id).options(selectinload(Notebook.notes.and_(Note.is_pinned)))
    ```

    [`primaryjoin_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/primaryjoin_sqlite.txt#L107-L121), lines 107–121

    ```text
    === C. без окремого relationship: .and_() у запиті

    ──► GET /notebooks/1/pinned
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [generated in 0.00013s] (1,)
        SQL  SELECT notes.notebook_id, notes.id, notes.title, notes.is_pinned
             FROM notes
             WHERE notes.notebook_id IN (?) AND notes.is_pinned = 1 ORDER BY notes.id
        SQL  [generated in 0.00011s] (1,)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        ["Звіт", "План"]
    ```

    In this query `notebook.notes` contains only the pinned notes: `["Звіт", "План"]`.

    There is no new attribute: the filter applies only in this query. Django does the same with `prefetch_related(Prefetch("notes", queryset=Note.objects.filter(is_pinned=True)))`.

**What to choose.** A filtered relationship needed in many places is variant B with `viewonly=True`. A filter for one query is variant C. Do not put `back_populates` on a filtered relationship (variant A).

```mermaid
flowchart TD
    Q1{"“only pinned”<br>needed in many places?"}
    Q1 -- no --> C["C. selectinload(<br>Notebook.notes.and_(...))"]
    Q1 -- yes --> Q2{"add notes<br>through pinned_notes?"}
    Q2 -- no --> B["B. primaryjoin<br>+ viewonly=True"]
    Q2 -- yes --> A["A. back_populates:<br>ValueError on append"]
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class Q1,Q2 decision;
    class B,C success;
    class A error;
```

## DDL: what ended up in the database { #ddl }

Migrations created the tables: `python manage.py migrate` for Django, `alembic upgrade head` for SQLAlchemy. The list in the two databases (`psql \dt`):

=== "Django"

    ```text
    hello_app_note, hello_app_note_tags, hello_app_notebook, hello_app_reminder,
    hello_app_shopitem, hello_app_shoppinglist, hello_app_shoppinglist_shared_with,
    hello_app_tag, hello_app_todoitem, hello_app_todolist,
    hello_app_todolist_shared_with, hello_app_userprofile,
    auth_group, auth_group_permissions, auth_permission, auth_user,
    auth_user_groups, auth_user_user_permissions,
    django_admin_log, django_content_type, django_migrations, django_session
    (22 rows)
    ```

=== "SQLAlchemy"

    ```text
    alembic_version, note_tags, notebooks, notes, reminders,
    shop_items, shopping_list_shared_with, shopping_lists, tags,
    todo_items, todo_list_shared_with, todo_lists,
    user_profiles, users
    (14 rows)
    ```

Foreign keys of the notes table (`psql \d`):

=== "Django: `hello_app_note`"

    ```text
    Foreign-key constraints:
        "hello_app_note_notebook_id_4ec1b179_fk_hello_app_notebook_id" FOREIGN KEY (notebook_id) REFERENCES hello_app_notebook(id) DEFERRABLE INITIALLY DEFERRED
        "hello_app_note_user_id_800d50af_fk_auth_user_id" FOREIGN KEY (user_id) REFERENCES auth_user(id) DEFERRABLE INITIALLY DEFERRED
    ```

=== "SQLAlchemy: `notes`"

    ```text
    Foreign-key constraints:
        "notes_notebook_id_fkey" FOREIGN KEY (notebook_id) REFERENCES notebooks(id) ON DELETE SET NULL
        "notes_user_id_fkey" FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    ```

??? question "Think: Django says `on_delete=models.CASCADE`. Why is there no `ON DELETE CASCADE` in the database?"
    Because Django does the cascade **in Python**: before deleting a note, it finds and deletes the dependent rows itself (you can see it below, in [DML](#dml)). The database knows nothing about the cascade. Delete a row without Django, in `psql` for example, and you get a foreign key error instead of a cascade.

    SQLAlchemy writes `ondelete="CASCADE"` straight into the schema, so the database itself does the cascade, no matter who deletes.

The link table for tags:

=== "Django: `hello_app_note_tags`"

    ```text
     Column  |  Type  | Collation | Nullable |             Default              
    ---------+--------+-----------+----------+----------------------------------
     id      | bigint |           | not null | generated by default as identity
     note_id | bigint |           | not null | 
     tag_id  | bigint |           | not null | 
    Indexes:
        "hello_app_note_tags_pkey" PRIMARY KEY, btree (id)
    ```

    Plus `UNIQUE ("note_id", "tag_id")` in a separate `ALTER TABLE`.

=== "SQLAlchemy: `note_tags`"

    ```text
     Column  |  Type   | Collation | Nullable | Default 
    ---------+---------+-----------+----------+---------
     note_id | integer |           | not null | 
     tag_id  | integer |           | not null | 
    Indexes:
        "note_tags_pkey" PRIMARY KEY, btree (note_id, tag_id)
    ```

A few more differences visible in the DDL of both databases:

| What | Django | SQLAlchemy |
|---|---|---|
| table names | `hello_app_note`: app + model | `notes`: whatever you wrote in `__tablename__` |
| `id` | `bigint … GENERATED BY DEFAULT AS IDENTITY` | `SERIAL` (integer) |
| an index on every foreign key | creates it itself | no — only the ones you described |
| `PositiveSmallIntegerField` | `smallint CHECK ("priority" >= 0)` | `Mapped[int]` → `INTEGER` + your own `CHECK` |
| `auto_now_add` | Python puts the time into the `INSERT` | `server_default=func.now()` → `DEFAULT now()` in the table |

The DDL of each of the thirteen tables next to both classes is in the [infographic](orm_compare.html#tables).

## DDL: migrations for the whole project { #migrations }

You saw how to set up Alembic and what `upgrade` / `downgrade` are in [chapter 11](11_migrations.md). Here is the same thing on thirteen tables.

The first migration creates everything:

=== "Django"

    ```text
    $ python manage.py makemigrations hello_app
    Migrations for 'hello_app':
      hello_app/migrations/0001_initial.py
        + Create model Notebook
        + Create model Note
        + Create model Reminder
        + Create model ShoppingList
        + Create model Tag
        + Add field tags to note
        + Create model TodoList
        + Create model TodoItem
        + Create model UserProfile
        + Create model ShopItem
        + Create index cnote_user_updated_idx on field(s) user, -updated_at of model note
        + Create index cnote_user_pinned_idx on field(s) user, is_pinned of model note
        + Create constraint cnote_priority_valid_range on model note
    ```

=== "Alembic"

    ```text
    $ alembic revision --autogenerate -m "create tables" --rev-id 0001
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'users'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'notebooks'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'shopping_lists'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'tags'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'todo_lists'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'user_profiles'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'notes'
    INFO  [alembic.autogenerate.compare.constraints] Detected added index 'cnote_user_pinned_idx' on '('user_id', 'is_pinned')'
    INFO  [alembic.autogenerate.compare.constraints] Detected added index 'cnote_user_updated_idx' on '('user_id', 'updated_at')'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'shop_items'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'shopping_list_shared_with'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'todo_items'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'todo_list_shared_with'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'note_tags'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'reminders'
    Generating …/migrations/versions/0001_create_tables.py ...  done
    ```

Taras asks for a due date on a note. Dmytro adds `due_date` to both classes, `models.DateField(null=True, blank=True)` and `Mapped[date | None]`:

=== "Django"

    ```python
    # hello_app/migrations/0002_note_due_date.py
    dependencies = [
        ('hello_app', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='note',
            name='due_date',
            field=models.DateField(blank=True, null=True),
        ),
    ]
    ```

    ```text
    $ python manage.py sqlmigrate hello_app 0002
    BEGIN;
    --
    -- Add field due_date to note
    --
    ALTER TABLE "hello_app_note" ADD COLUMN "due_date" date NULL;
    COMMIT;
    ```

=== "Alembic"

    ```python
    # migrations/versions/0002_add_note_due_date.py
    revision: str = '0002'
    down_revision: Union[str, Sequence[str], None] = '0001'

    def upgrade() -> None:
        op.add_column('notes', sa.Column('due_date', sa.Date(), nullable=True))

    def downgrade() -> None:
        op.drop_column('notes', 'due_date')
    ```

    ```text
    $ alembic upgrade 0001:0002 --sql
    BEGIN;
    -- Running upgrade 0001 -> 0002
    ALTER TABLE notes ADD COLUMN due_date DATE;
    UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';
    COMMIT;
    ```

The Django file **describes** the change (`AddField`), and Django works out by itself how to undo it. The Alembic file is two **functions**, forward and back, both explicit.

### What it compares with: files or a live database { #compare-source }

Dmytro generates a migration on a train, with no access to the database.

=== "Django: the database is off"

    ```text
    RuntimeWarning: Got an error checking a consistent migration history performed for database connection 'default': … Is the server running on that host and accepting TCP/IP connections?
    Migrations for 'hello_app':
      hello_app/migrations/0002_note_due_date.py
        + Add field due_date to note
    ```

=== "Alembic: the database is off"

    ```text
    psycopg.OperationalError: connection failed: connection to server at "127.0.0.1", port 1 failed: Connection refused
    ```

??? question "Think: why did Django manage without the database, and Alembic did not?"
    `makemigrations` compares the classes with a state **rebuilt from the migration files**: it read `0001_initial.py`, understood which tables should exist, and compared them with `models.py`. It needs the database only to check the history, hence a warning and not an error.

    `alembic revision --autogenerate` compares `Base.metadata` with a **live database**: it reads from it which tables and columns really exist. No database, nothing to compare with. That is why the database must be at `head` before autogenerate.

```mermaid
flowchart TD
    subgraph DJ["Django: makemigrations"]
        direction LR
        DJa["models.py"] --> DJc{"compare"}
        DJb["state rebuilt<br>from 0001_initial.py"] --> DJc
        DJc --> DJd["0002_note_due_date.py"]
    end
    subgraph AL["Alembic: revision --autogenerate"]
        direction LR
        ALa["Base.metadata"] --> ALc{"live database<br>available?"}
        ALc -- yes --> ALd["compare with the tables<br>of the database at head"] --> ALe["new version<br>in versions/"]
        ALc -- no --> ALf["OperationalError:<br>Connection refused"]
    end
    DJ ~~~ AL
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class DJa,ALa,ALd step;
    class DJc,ALc decision;
    class DJb warning;
    class DJd,ALe success;
    class ALf error;
```

### Renaming: where data gets lost { #rename }

Taras asks to rename `Notebook.description` to `about`. Dmytro changes the attribute name in both classes:

=== "Django"

    ```text
    Was notebook.description renamed to notebook.about (a TextField)? [y/N] y
    Migrations for 'hello_app':
      hello_app/migrations/0003_rename_description_notebook_about.py
        ~ Rename field description on notebook to about
    ```

    And with `--noinput` (CI, a script) there is nobody to ask:

    ```text
    Migrations for 'hello_app':
      hello_app/migrations/0003_remove_notebook_description_notebook_about.py
        - Remove field description from notebook
        + Add field about to notebook
    ```

=== "Alembic"

    ```text
    INFO  [alembic.autogenerate.compare.tables] Detected added column 'notebooks.about'
    INFO  [alembic.autogenerate.compare.tables] Detected removed column 'notebooks.description'
    ```

    ```python
    op.add_column('notebooks', sa.Column('about', sa.Text(), nullable=False))
    op.drop_column('notebooks', 'description')
    ```

Apply the Alembic draft as it is, and the descriptions of all notebooks will vanish (besides, you cannot even add a `NOT NULL` column without a value to a table that has rows). In Alembic you write a rename by hand:

```python
op.alter_column('notebooks', 'description', new_column_name='about')
```

Both have a command to check in CI that "the classes and the migrations match":

```text
$ python manage.py makemigrations --check --dry-run hello_app
No changes detected in app 'hello_app'
$ alembic check
No new upgrade operations detected.
```

## DML: create, update, delete { #dml }

The scenario is the same for both: Olena creates the notebook "Робота" ("Work"), the tags "дім" ("home") and "покупки" ("shopping"), the note "Купити молоко" ("Buy milk") with two tags, and the note "Звіт" ("Report") with a reminder; pins "Звіт", changes its priority, then deletes "Звіт". The scripts print every SQL statement sent to the database: Django through `connection.execute_wrapper`, SQLAlchemy through the `sqlalchemy.engine` log. Long lines below are shortened with `…`; the full ones are in [`expected_output/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare/expected_output).

**The notebook.**

=== "Django"

    ```python
    Notebook.objects.create(user=olena, title="Робота")
    ```

    ```text
    INSERT INTO "hello_app_notebook" ("user_id", "title", "description", "color", "is_default", "created_at") VALUES (1, 'Робота', '', '#4A90E2', false, '2026-12-19 04:41:57.569201+00:00'::timestamptz) RETURNING "hello_app_notebook"."id"
    ```

=== "SQLAlchemy"

    ```python
    session.add(Notebook(user=olena, title="Робота"))
    session.commit()
    ```

    ```text
    BEGIN
    INSERT INTO notebooks (user_id, title, description, color, is_default) VALUES (%(user_id)s::INTEGER, %(title)s::VARCHAR, %(description)s::VARCHAR, %(color)s::VARCHAR, %(is_default)s) RETURNING notebooks.id, notebooks.created_at   {'user_id': 1, 'title': 'Робота', …}
    COMMIT
    ```

Django sets `created_at` itself, from Python. SQLAlchemy does not send it at all: the database sets the value (`DEFAULT now()`) and gives it back through `RETURNING`.

**Two tags.** Django: two `INSERT`s, one per `create()`. SQLAlchemy: one:

```text
INSERT INTO tags (user_id, name, color) SELECT p0::INTEGER, p1::VARCHAR, p2::VARCHAR FROM (VALUES (…, 0), (…, 1)) AS imp_sen(p0, p1, p2, sen_counter) ORDER BY sen_counter RETURNING tags.id, …
```

**A note with tags (M:N).**

=== "Django"

    ```python
    milk = Note.objects.create(user=olena, title="Купити молоко")
    milk.tags.add(home, buy)
    ```

    ```text
    INSERT INTO "hello_app_note" (…) VALUES (1, NULL, 'Купити молоко', …) RETURNING "hello_app_note"."id"
    INSERT INTO "hello_app_note_tags" ("note_id", "tag_id") SELECT * FROM UNNEST(('{1,1}'::int2[])::bigint[], ('{1,2}'::int2[])::bigint[]) ON CONFLICT DO NOTHING
    ```

=== "SQLAlchemy"

    ```python
    session.add(Note(user=olena, title="Купити молоко", tags=[home, buy]))
    session.commit()
    ```

    ```text
    BEGIN
    INSERT INTO notes (user_id, notebook_id, title, …) VALUES (…) RETURNING notes.id, notes.created_at, notes.updated_at
    INSERT INTO note_tags (note_id, tag_id) VALUES (%(note_id)s::INTEGER, %(tag_id)s::INTEGER)   [{'note_id': 1, 'tag_id': 1}, {'note_id': 1, 'tag_id': 2}]
    COMMIT
    ```

**Pin "Звіт".**

=== "Django"

    ```python
    report.is_pinned = True
    report.save(update_fields=["is_pinned"])
    ```

    ```text
    UPDATE "hello_app_note" SET "is_pinned" = true WHERE "hello_app_note"."id" = 2
    ```

=== "SQLAlchemy"

    ```python
    report.is_pinned = True
    session.commit()
    ```

    ```text
    BEGIN
    UPDATE notes SET is_pinned=%(is_pinned)s, updated_at=now() WHERE notes.id = %(notes_id)s::INTEGER   {'is_pinned': True, 'notes_id': 2}
    COMMIT
    ```

??? question "Think: in the Django class `updated_at` has `auto_now=True`. Why didn't Django update it?"
    `update_fields=["is_pinned"]` orders Django to write **only** `is_pinned`, and `auto_now` does not fire for a field that is not in the list. Without `update_fields`, Django would rewrite all the columns of the row (`updated_at` too).

    SQLAlchemy keeps track of what has changed by itself and writes only `is_pinned`. And `updated_at=now()` was added by `onupdate=func.now()` from the class.

**Delete "Звіт" together with its reminder.**

=== "Django"

    ```python
    report.delete()
    ```

    ```text
    DELETE FROM "hello_app_note_tags" WHERE "hello_app_note_tags"."note_id" IN (2)
    DELETE FROM "hello_app_reminder" WHERE "hello_app_reminder"."note_id" IN (2)
    DELETE FROM "hello_app_note" WHERE "hello_app_note"."id" IN (2)
    ```

=== "SQLAlchemy"

    ```python
    session.delete(report)
    session.commit()
    ```

    ```text
    BEGIN
    SELECT notes.id, notes.user_id, … FROM notes WHERE notes.id = %(pk_1)s::INTEGER   {'pk_1': 2}
    DELETE FROM notes WHERE notes.id = %(id)s::INTEGER   {'id': 2}
    COMMIT
    ```

Here you can see the cascade from [DDL](#ddl): Django itself sends a `DELETE` to every dependent table. SQLAlchemy with `passive_deletes=True` sends one `DELETE`, and the database erases the reminders and the `note_tags` rows through `ON DELETE CASCADE`. (The `SELECT` before it is the session re-reading the object: earlier in the scenario there was a `rollback()`, after which all objects are considered stale.)

Who erases the dependent rows, step by step, for the same "Звіт" (`id = 2`):

```mermaid
flowchart TD
    subgraph D1["Django: report.delete()"]
        direction LR
        D1a["note id = 2"] --> D1b["Collector looks for<br>dependent rows"]
    end
    subgraph D2["Django sends a DELETE to every table"]
        direction LR
        D2a["hello_app_note_tags<br>note_id IN (2)"] --> D2b["hello_app_reminder<br>note_id IN (2)"] --> D2c["hello_app_note<br>id IN (2)"]
    end
    subgraph D3["PostgreSQL"]
        direction LR
        D3a["FK without ON DELETE:<br>the database erases nothing itself"]
    end
    subgraph S1["SQLAlchemy: session.delete() + commit()"]
        direction LR
        S1a["notes id = 2"] --> S1b["passive_deletes=True:<br>does not load dependents"]
    end
    subgraph S2["SQLAlchemy sends one DELETE"]
        direction LR
        S2a["DELETE FROM notes<br>WHERE id = 2"]
    end
    subgraph S3["PostgreSQL: ON DELETE CASCADE"]
        direction LR
        S3a["reminders<br>note_id = 2"] ~~~ S3b["note_tags<br>note_id = 2"]
    end
    D1 --> D2 --> D3
    S1 --> S2 --> S3
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class D1a,S1a step;
    class D1b,S1b warning;
    class D2a,D2b,D2c,S2a,S3a,S3b success;
    class D3a decision;
```

The consequence: a row deleted **past the ORM** (a raw `DELETE`, another service, `psql`) will still take its reminders with it in the SQLAlchemy version. In the Django version such a `DELETE` will fail on the foreign key: there is no cascade in the database, and the `DEFERRABLE INITIALLY DEFERRED` constraint is checked at `COMMIT`.

## DQL: reading { #dql }

**Olena's pinned notes.**

=== "Django"

    ```python
    Note.objects.filter(user=olena, is_pinned=True).values_list("title", flat=True)
    ```

    ```text
    SELECT "hello_app_note"."title" AS "title" FROM "hello_app_note" WHERE ("hello_app_note"."is_pinned" AND "hello_app_note"."user_id" = 1) ORDER BY "hello_app_note"."is_pinned" DESC, "hello_app_note"."priority" DESC, "hello_app_note"."updated_at" DESC
    ```

=== "SQLAlchemy"

    ```python
    session.scalars(select(Note.title).where(Note.user_id == olena.id, Note.is_pinned)).all()
    ```

    ```text
    SELECT notes.title FROM notes WHERE notes.user_id = %(user_id_1)s::INTEGER AND notes.is_pinned   {'user_id_1': 1}
    ```

Both returned `['Звіт']`. But Django added an `ORDER BY` from `Meta.ordering`, and it does so in every query to notes, even when the order does not matter. SQLAlchemy does exactly what is written.

**Notes with their notebook and tags, without N+1.**

=== "Django"

    ```python
    Note.objects.filter(user=olena).select_related("notebook").prefetch_related("tags").order_by("id")
    ```

=== "SQLAlchemy"

    ```python
    session.scalars(
        select(Note).where(Note.user_id == olena.id)
        .options(joinedload(Note.notebook), selectinload(Note.tags)).order_by(Note.id)
    ).all()
    ```

The plan is the same, two queries: the notebook through a `LEFT OUTER JOIN`, the tags in a second query with `IN (…)`:

```text
SELECT note_tags.note_id, tags.id, tags.user_id, tags.name, tags.color FROM note_tags JOIN tags ON tags.id = note_tags.tag_id WHERE note_tags.note_id IN (%(primary_keys_1)s::INTEGER, %(primary_keys_2)s::INTEGER)   {'primary_keys_1': 1, 'primary_keys_2': 2}
```

The result in both: `[('Купити молоко', None, ['дім', 'покупки']), ('Звіт', 'Робота', [])]`.

**How many notes per tag.**

=== "Django"

    ```python
    Tag.objects.filter(user=olena).annotate(n=Count("notes")).values_list("name", "n").order_by("name")
    ```

=== "SQLAlchemy"

    ```python
    session.execute(
        select(Tag.name, func.count(note_tags.c.note_id)).outerjoin(note_tags)
        .where(Tag.user_id == olena.id).group_by(Tag.id).order_by(Tag.name)
    ).all()
    ```

```text
SELECT tags.name, count(note_tags.note_id) AS count_1 FROM tags LEFT OUTER JOIN note_tags ON tags.id = note_tags.tag_id WHERE tags.user_id = %(user_id_1)s::INTEGER GROUP BY tags.id ORDER BY tags.name   {'user_id_1': 1}
```

Both: `[('дім', 1), ('покупки', 1)]`. Django hides the link table behind `Count("notes")`; in SQLAlchemy it is in plain sight: `note_tags.c.note_id`.

### A SELECT for each kind of relationship { #relationship-selects }

Taras sends Dmytro a list of questions the API must answer: "Which users are from Kyiv?", "Which notebooks mention milk?", "Which notebooks are empty?", "Which notes have both tags, `дім` and `покупки`?" In Django each of these is a `filter()` with a double underscore. Here Dmytro writes each one through the relationships described just now.

The data: Olena has the notebooks "Робота" ("Work": "Купити молоко", "Звіт", "Чернетка") and "Дім" ("Home": "Полити квіти", "Water the flowers"); Taras has "Спорт" ("Sport": "Біг", "Run") and the empty "Ідеї" ("Ideas"). The tag "дім" ("home") is on "Купити молоко" ("Buy milk"), "Звіт" ("Report") and "Полити квіти", the tag "покупки" ("shopping") only on "Купити молоко". Each of Taras's questions is a separate GET endpoint with a query parameter, for example `GET /users/by-city?city=Київ` (`Київ` is Kyiv). Below the code is a real request to it, the SQL and the response from [`11_relationship_selects.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/11_relationship_selects.py) (SQLite). Each question costs one SQL query; only `selectinload` costs two.

There are two ways to walk along a relationship. The difference shows in a simple question, "which notebooks mention milk?". You can write out a "notebook — note" pair for every note with milk, and a notebook will repeat as many times as it has such notes. Or for each notebook you can just ask "yes or no?".

- **`.join(Note.tags)`** is a `JOIN`, like `tags__name` in Django. You can filter and count by columns of both tables.
- **`.any(...)` for collections, `.has(...)` for "one"** is `EXISTS (SELECT 1 …)`. The parent row does not repeat, so `distinct()` is not needed.

#### One to one: `User` ── `UserProfile`

**Users from Kyiv (filter through the profile)**

=== "SQLAlchemy"

    ```python
    select(User).join(User.profile).where(UserProfile.city == "Київ")
    ```

=== "Django"

    ```python
    User.objects.filter(profile__city="Київ")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L8-L16), lines 8–16:

```text
──► GET /users/by-city?city=Київ
    SQL  BEGIN (implicit)
    SQL  SELECT users.id, users.username
         FROM users JOIN user_profiles ON users.id = user_profiles.user_id
         WHERE user_profiles.city = ?
    SQL  [generated in 0.00016s] ('Київ',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["olena"]
```

**A user together with the profile: one query**

=== "SQLAlchemy"

    ```python
    select(User).options(joinedload(User.profile))
    ```

=== "Django"

    ```python
    User.objects.select_related("profile")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L21-L28), lines 21–28:

```text
──► GET /users/with-profile
    SQL  BEGIN (implicit)
    SQL  SELECT users.id, users.username, user_profiles_1.id AS id_1, user_profiles_1.user_id, user_profiles_1.city
         FROM users LEFT OUTER JOIN user_profiles AS user_profiles_1 ON users.id = user_profiles_1.user_id
    SQL  [generated in 0.00014s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [["taras", "Львів"], ["olena", "Київ"]]
```

#### Many to one: `Note` → `Notebook`

**Notes from the notebook "Робота"**

=== "SQLAlchemy"

    ```python
    select(Note).join(Note.notebook).where(Notebook.title == "Робота")
    ```

=== "Django"

    ```python
    Note.objects.filter(notebook__title="Робота")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L35-L43), lines 35–43:

```text
──► GET /notes/by-notebook?notebook=Робота
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes JOIN notebooks ON notebooks.id = notes.notebook_id
         WHERE notebooks.title = ?
    SQL  [generated in 0.00014s] ('Робота',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Купити молоко", "Звіт", "Чернетка"]
```

**The same with has(): EXISTS instead of JOIN**

=== "SQLAlchemy"

    ```python
    select(Note).where(Note.notebook.has(Notebook.title == "Робота"))
    ```

=== "Django"

    ```python
    Note.objects.filter(notebook__title="Робота")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L48-L58), lines 48–58:

```text
──► GET /notes/by-notebook-has?notebook=Робота
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE EXISTS (SELECT 1
         FROM notebooks
         WHERE notebooks.id = notes.notebook_id AND notebooks.title = ?)
    SQL  [generated in 0.00012s] ('Робота',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Купити молоко", "Звіт", "Чернетка"]
```

**Olena's notes, through two relationships: Note → Notebook → User**

=== "SQLAlchemy"

    ```python
    select(Note).join(Note.notebook).join(Notebook.user).where(User.username == "olena").order_by(Note.id)
    ```

=== "Django"

    ```python
    Note.objects.filter(notebook__user__username="olena")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L63-L71), lines 63–71:

```text
──► GET /notes/by-user?username=olena
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes JOIN notebooks ON notebooks.id = notes.notebook_id JOIN users ON users.id = notebooks.user_id
         WHERE users.username = ? ORDER BY notes.id
    SQL  [generated in 0.00014s] ('olena',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Купити молоко", "Полити квіти", "Звіт", "Чернетка"]
```

#### One to many: `Notebook` → `notes`

**Notebooks that have a note with the word "молоко" ("milk"): any()**

=== "SQLAlchemy"

    ```python
    select(Notebook).where(Notebook.notes.any(Note.title.contains("молоко")))
    ```

=== "Django"

    ```python
    Notebook.objects.filter(notes__title__contains="молоко").distinct()
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L78-L88), lines 78–88:

```text
──► GET /notebooks/with-note?contains=молоко
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.user_id, notebooks.title
         FROM notebooks
         WHERE EXISTS (SELECT 1
         FROM notes
         WHERE notebooks.id = notes.notebook_id AND (notes.title LIKE '%' || ? || '%'))
    SQL  [generated in 0.00014s] ('молоко',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Робота"]
```

**How many notes in each notebook: outerjoin + group_by**

=== "SQLAlchemy"

    ```python
    select(Notebook.title, func.count(Note.id)).outerjoin(Notebook.notes).group_by(Notebook.id).order_by(Notebook.id)
    ```

=== "Django"

    ```python
    Notebook.objects.annotate(n=Count("notes"))
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L93-L100), lines 93–100:

```text
──► GET /notebooks/counts
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.title, count(notes.id) AS count_1
         FROM notebooks LEFT OUTER JOIN notes ON notebooks.id = notes.notebook_id GROUP BY notebooks.id ORDER BY notebooks.id
    SQL  [generated in 0.00008s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [["Ідеї", 0], ["Спорт", 1], ["Робота", 3], ["Дім", 1]]
```

**Notebooks without a single note: ~any()**

=== "SQLAlchemy"

    ```python
    select(Notebook).where(~Notebook.notes.any())
    ```

=== "Django"

    ```python
    Notebook.objects.filter(notes__isnull=True)
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L105-L115), lines 105–115:

```text
──► GET /notebooks/empty
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.user_id, notebooks.title
         FROM notebooks
         WHERE NOT (EXISTS (SELECT 1
         FROM notes
         WHERE notebooks.id = notes.notebook_id))
    SQL  [generated in 0.00012s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Ідеї"]
```

#### Many to many: `Note` ── `Tag`

**Notes with the tag "дім": JOIN through the link table**

=== "SQLAlchemy"

    ```python
    select(Note).join(Note.tags).where(Tag.name == "дім").order_by(Note.id)
    ```

=== "Django"

    ```python
    Note.objects.filter(tags__name="дім")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L122-L130), lines 122–130:

```text
──► GET /notes/by-tag?tag=дім
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes JOIN note_tags AS note_tags_1 ON notes.id = note_tags_1.note_id JOIN tags ON tags.id = note_tags_1.tag_id
         WHERE tags.name = ? ORDER BY notes.id
    SQL  [generated in 0.00013s] ('дім',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Купити молоко", "Полити квіти", "Звіт"]
```

**Notes with the tag "покупки": any()**

=== "SQLAlchemy"

    ```python
    select(Note).where(Note.tags.any(Tag.name == "покупки"))
    ```

=== "Django"

    ```python
    Note.objects.filter(tags__name="покупки")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L135-L145), lines 135–145:

```text
──► GET /notes/by-tag-any?tag=покупки
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE EXISTS (SELECT 1
         FROM tags, note_tags
         WHERE notes.id = note_tags.note_id AND tags.id = note_tags.tag_id AND tags.name = ?)
    SQL  [generated in 0.00014s] ('покупки',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Купити молоко"]
```

**Notes with BOTH tags, "дім" and "покупки": group_by + having**

=== "SQLAlchemy"

    ```python
    select(Note).join(Note.tags).where(Tag.name.in_(["дім", "покупки"]))
        .group_by(Note.id).having(func.count(Tag.id) == 2)
    ```

=== "Django"

    ```python
    Note.objects.filter(tags__name="дім").filter(tags__name="покупки")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L150-L159), lines 150–159:

```text
──► GET /notes/by-all-tags?tag=дім&tag=покупки
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes JOIN note_tags AS note_tags_1 ON notes.id = note_tags_1.note_id JOIN tags ON tags.id = note_tags_1.tag_id
         WHERE tags.name IN (?, ?) GROUP BY notes.id
         HAVING count(tags.id) = ?
    SQL  [generated in 0.00020s] ('дім', 'покупки', 2)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Купити молоко"]
```

**Notes without tags**

=== "SQLAlchemy"

    ```python
    select(Note).where(~Note.tags.any()).order_by(Note.id)
    ```

=== "Django"

    ```python
    Note.objects.filter(tags__isnull=True)
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L164-L174), lines 164–174:

```text
──► GET /notes/untagged
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE NOT (EXISTS (SELECT 1
         FROM tags, note_tags
         WHERE notes.id = note_tags.note_id AND tags.id = note_tags.tag_id)) ORDER BY notes.id
    SQL  [generated in 0.00011s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Біг", "Чернетка"]
```

**How many notes per tag**

=== "SQLAlchemy"

    ```python
    select(Tag.name, func.count(note_tags.c.note_id)).outerjoin(note_tags).group_by(Tag.id).order_by(Tag.id)
    ```

=== "Django"

    ```python
    Tag.objects.annotate(n=Count("notes"))
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L179-L186), lines 179–186:

```text
──► GET /tags/counts
    SQL  BEGIN (implicit)
    SQL  SELECT tags.name, count(note_tags.note_id) AS count_1
         FROM tags LEFT OUTER JOIN note_tags ON tags.id = note_tags.tag_id GROUP BY tags.id ORDER BY tags.id
    SQL  [generated in 0.00011s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [["дім", 3], ["покупки", 1]]
```

**Notes with their tags: selectinload, without N+1**

=== "SQLAlchemy"

    ```python
    select(Note).options(selectinload(Note.tags)).order_by(Note.id)
    ```

=== "Django"

    ```python
    Note.objects.prefetch_related("tags")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L191-L208), lines 191–208:

```text
──► GET /notes/with-tags
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes ORDER BY notes.id
    SQL  [generated in 0.00010s] ()
    SQL  SELECT note_tags.note_id, tags.id, tags.name
         FROM note_tags JOIN tags ON tags.id = note_tags.tag_id
         WHERE note_tags.note_id IN (?, ?, ?, ?, ?) ORDER BY tags.id
    SQL  [generated in 0.00022s] (1, 2, 3, 4, 5)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    [
      ["Біг", []],
      ["Купити молоко", ["дім", "покупки"]],
      ["Полити квіти", ["дім"]],
      ["Звіт", ["дім"]],
      ["Чернетка", []]
    ]
```

??? question "Think: why doesn't `.where(Tag.name == "дім", Tag.name == "покупки")` work for 'a note with both tags'?"
    `WHERE` checks **one row** of the JOIN, and in one row a tag has one name, so the condition will never be true. That is why you take the rows with either of the two tags (`IN`), group them by note, and keep those with two tags (`HAVING count(...) = 2`). Django does the same with two `.filter()` calls in a row: each adds its own JOIN.

How `group_by` + `having` finds "Купити молоко", row by row:

```mermaid
flowchart TD
    subgraph H1["JOIN + WHERE tags.name IN (дім, покупки)"]
        direction LR
        h1a["Купити молоко (Buy milk) · дім"] ~~~ h1b["Купити молоко (Buy milk) · покупки"] ~~~ h1c["Полити квіти (Water the flowers) · дім"] ~~~ h1d["Звіт (Report) · дім"]
    end
    subgraph H2["GROUP BY notes.id: count(tags.id)"]
        direction LR
        h2a["Купити молоко: 2"] ~~~ h2b["Полити квіти: 1"] ~~~ h2c["Звіт: 1"]
    end
    subgraph H3["HAVING count = 2"]
        direction LR
        h3a["Купити молоко"] ~~~ h3b["Полити квіти, Звіт<br>dropped"]
    end
    H1 --> H2 --> H3
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class h1a,h1b,h1c,h1d step;
    class h2a warning;
    class h2b,h2c step;
    class h3a success;
    class h3b error;
```

#### Adding and removing a tag

Taras has had a change of mind: the milk is no longer shopping, but the report is. In Django, Dmytro would write `remove` and `add` on the tag manager. Here tags are an ordinary list:

```python
src.tags.remove(t)           # Django: milk.tags.remove(buy)
dst.tags.append(t)           # Django: report.tags.add(buy)
session.commit()
```

The endpoint `POST /tags/move` first finds both notes and the tag by name (three `SELECT`s), then changes the lists, and after `commit()` returns all the "note — tag" pairs:

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L213-L246), lines 213–246:

```text
──► POST /tags/move?tag=покупки&from_note=Купити молоко&to_note=Звіт
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE notes.title = ?
    SQL  [generated in 0.00011s] ('Купити молоко',)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE notes.title = ?
    SQL  [cached since 0.00059s ago] ('Звіт',)
    SQL  SELECT tags.id, tags.name
         FROM tags
         WHERE tags.name = ?
    SQL  [generated in 0.00007s] ('покупки',)
    SQL  SELECT tags.id, tags.name
         FROM tags, note_tags
         WHERE ? = note_tags.note_id AND tags.id = note_tags.tag_id ORDER BY tags.id
    SQL  [generated in 0.00010s] (2,)
    SQL  DELETE FROM note_tags WHERE note_tags.note_id = ? AND note_tags.tag_id = ?
    SQL  [generated in 0.00010s] (2, 2)
    SQL  SELECT tags.id, tags.name
         FROM tags, note_tags
         WHERE ? = note_tags.note_id AND tags.id = note_tags.tag_id ORDER BY tags.id
    SQL  [cached since 0.001563s ago] (4,)
    SQL  INSERT INTO note_tags (note_id, tag_id) VALUES (?, ?)
    SQL  [generated in 0.00008s] (4, 2)
    SQL  COMMIT
    SQL  BEGIN (implicit)
    SQL  SELECT notes.title, tags.name
         FROM notes JOIN note_tags AS note_tags_1 ON notes.id = note_tags_1.note_id JOIN tags ON tags.id = note_tags_1.tag_id ORDER BY notes.id, tags.id
    SQL  [generated in 0.00011s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 8
    [["Купити молоко", "дім"], ["Полити квіти", "дім"], ["Звіт", "дім"], ["Звіт", "покупки"]]
```

The `src.tags` list behaves like an ordinary Python list, and the session translates `remove` into `DELETE FROM note_tags` and `append` into `INSERT INTO note_tags`. Before each change SQLAlchemy reads the current tags (`SELECT … FROM tags, note_tags`), because the collection has not been loaded yet.

| What | Django | SQLAlchemy |
|---|---|---|
| filter through a relationship | `filter(tags__name="дім")` | `.join(Note.tags).where(Tag.name == "дім")` or `.where(Note.tags.any(Tag.name == "дім"))` |
| "to one" | `filter(notebook__title=...)` | `.join(Note.notebook)` or `.where(Note.notebook.has(...))` |
| through several relationships | `notebook__user__username` | `.join(Note.notebook).join(Notebook.user)` |
| has none | `filter(tags__isnull=True)` | `.where(~Note.tags.any())` |
| count | `annotate(n=Count("tags"))` | `func.count(...)` + `outerjoin` + `group_by` |
| load together | `select_related` / `prefetch_related` | `joinedload` / `selectinload` |
| change M:N | `.add()`, `.remove()`, `.set()` | `.append()`, `.remove()`, assign a list |

## DQL: how many queries go to the database { #loading }

Dmytro shows Taras a page that lists notebooks and the notes in each one. The page works, but Taras is looking at the SQL log:

— Why is there a wall of identical `SELECT … FROM notes` here? I only have three notebooks.

Picture a waiter bringing an order to a table of three. The waiter can walk to the kitchen for each plate separately. Or bring everything on one tray, but then the tray is heavy and piled with extra stuff. Or make two trips: first for the drinks, then for all the dishes together. These are the three ways to load related objects: `lazy`, `joinedload` and `selectinload`.

??? question "Think: the code simply accesses `nb.notes` in a loop. Where does a separate `SELECT` for each notebook come from?"
    `nb.notes` is a `relationship`, not a column. Until someone reads it, the notes are not in memory. By default SQLAlchemy loads them at the moment of first access (`lazy="select"`), with a separate query for that notebook. A loop over three notebooks makes three such accesses and three queries, plus the very first one for the notebooks themselves.

The relationship is "notebook — notes" (`Notebook 1 ── N Note`), with three notebooks and six notes: "Робота" ("Work") holds "Звіт" ("Report") and "Дзвінок" ("Call"); "Дім" ("Home") holds "Купити молоко" ("Buy milk"); "Навчання" ("Study") holds FastAPI, SQLAlchemy and Alembic. Let's count how many SQL statements go to the database with the different ways of loading ([`09_loading.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/09_loading.py)). The page Dmytro is showing is an endpoint that returns `list[NotebookOut]`, where `NotebookOut.notes: list[NoteOut]`. There is no loop over `nb.notes` in the code: it is FastAPI that accesses each `nb.notes` when it turns the ORM objects into JSON.

**1. We specified nothing: N+1.**

```python
@app.get("/notebooks/lazy")
def notebooks_lazy(session: SessionDep) -> list[NotebookOut]:
    return session.scalars(select(Notebook)).all()
```

[`loading_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_sqlite.txt#L3-L28), lines 3–28 (`SQL-запитів` in the output means "SQL queries"):

```text
=== 1. lazy (за замовчуванням): N+1 — 1 SELECT записників + по SELECT на кожен

──► GET /notebooks/lazy
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
    SQL  [generated in 0.00009s] ()
    SQL  SELECT notes.id, notes.title, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [generated in 0.00015s] (1,)
    SQL  SELECT notes.id, notes.title, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [cached since 0.0008796s ago] (2,)
    SQL  SELECT notes.id, notes.title, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [cached since 0.001216s ago] (3,)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 4
    [
      {"title": "Робота", "notes": [{"title": "Звіт"}, {"title": "Дзвінок"}]},
      {"title": "Дім", "notes": [{"title": "Купити молоко"}]},
      {"title": "Навчання", "notes": [{"title": "FastAPI"}, {"title": "SQLAlchemy"}, {"title": "Alembic"}]}
    ]
```

One query for the notebooks and one more for **each** notebook, when serializing the response accesses `nb.notes`. With a hundred notebooks there will be 101 queries. Django does the same if you forget `prefetch_related`.

**2. `joinedload` on a collection** — one query with a `JOIN`:

```python
session.execute(select(Notebook).options(joinedload(Notebook.notes))).scalars().all()
```

[`loading_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_sqlite.txt#L30-L40), lines 30–40 (`помилка в ендпоінті` means "error in the endpoint"):

```text
=== 2. joinedload на колекції БЕЗ .unique()

──► GET /notebooks/joined-no-unique
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title, notes_1.id AS id_1, notes_1.title AS title_1, notes_1.notebook_id
         FROM notebooks LEFT OUTER JOIN notes AS notes_1 ON notebooks.id = notes_1.notebook_id
    SQL  [generated in 0.00012s] ()
    SQL  ROLLBACK
    помилка в ендпоінті: InvalidRequestError: The unique() method must be invoked on this Result, as it contains results that include joined eager loads against collections
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

The SQL was sent and returned rows. The crash came later, in Python, on `.scalars().all()`: the client got a 500.

??? question "Think: why does SQLAlchemy require `.unique()`?"
    `joinedload` makes one `LEFT OUTER JOIN`, and a JOIN repeats the notebook in every row, as many times as it has notes:

    [`loading_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_sqlite.txt#L57-L73), lines 57–73:

    ```text
    === 4. joinedload: що повернув би JOIN без unique — рядків стільки, скільки нотаток

    ──► GET /notebooks/join-rows
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.title, notes.title AS title_1
             FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id
        SQL  [generated in 0.00010s] ()
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          ["Робота", "Звіт"],
          ["Робота", "Дзвінок"],
          ["Дім", "Купити молоко"],
          ["Навчання", "FastAPI"],
          ["Навчання", "SQLAlchemy"],
          ["Навчання", "Alembic"]
        ]
    ```

    Six rows for three notebooks. `.unique()` removes the repeats and leaves each notebook once. SQLAlchemy 1.x did this silently; 2.x does it only with an explicit `.unique()`, so that you can see what is going on.

```python
session.execute(select(Notebook).options(joinedload(Notebook.notes))).unique().scalars().all()
```

=== "SQLite"

    [`loading_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_sqlite.txt#L42-L55), lines 42–55

    ```text
    === 3. joinedload на колекції з .unique() — один запит

    ──► GET /notebooks/joined
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title, notes_1.id AS id_1, notes_1.title AS title_1, notes_1.notebook_id
             FROM notebooks LEFT OUTER JOIN notes AS notes_1 ON notebooks.id = notes_1.notebook_id
        SQL  [cached since 0.003806s ago] ()
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          {"title": "Робота", "notes": [{"title": "Дзвінок"}, {"title": "Звіт"}]},
          {"title": "Дім", "notes": [{"title": "Купити молоко"}]},
          {"title": "Навчання", "notes": [{"title": "Alembic"}, {"title": "FastAPI"}, {"title": "SQLAlchemy"}]}
        ]
    ```

=== "PostgreSQL"

    [`loading_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_pg.txt#L42-L55), lines 42–55

    ```text
    === 3. joinedload на колекції з .unique() — один запит

    ──► GET /notebooks/joined
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title, notes_1.id AS id_1, notes_1.title AS title_1, notes_1.notebook_id
             FROM notebooks LEFT OUTER JOIN notes AS notes_1 ON notebooks.id = notes_1.notebook_id
        SQL  [cached since 0.01215s ago] {}
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          {"title": "Робота", "notes": [{"title": "Звіт"}, {"title": "Дзвінок"}]},
          {"title": "Дім", "notes": [{"title": "Купити молоко"}]},
          {"title": "Навчання", "notes": [{"title": "FastAPI"}, {"title": "SQLAlchemy"}, {"title": "Alembic"}]}
        ]
    ```

One query. But on SQLite the order of notes inside a notebook has changed: "Дзвінок, Звіт" instead of "Звіт, Дзвінок", and Alembic comes first in "Навчання". PostgreSQL returned the same data in insertion order. There is no `ORDER BY` in the query, so the order is decided by the database's execution plan, and the two databases decided differently. You cannot rely on either of them. If you need an order, use `relationship(order_by=Note.id)` or `.order_by(...)`.

What happens to the six rows of the `JOIN` before they become three notebooks:

```mermaid
flowchart TD
    subgraph U1["LEFT OUTER JOIN notes: 6 rows"]
        direction LR
        u1a["Work × 2<br>Report, Call"] ~~~ u1b["Home × 1<br>Buy milk"] ~~~ u1c["Study × 3<br>FastAPI, SQLAlchemy, Alembic"]
    end
    subgraph U2["Result: .unique()?"]
        direction LR
        u2a{".unique()"} -- no --> u2b["InvalidRequestError"]
        u2a -- yes --> u2c["3 notebooks,<br>each one once"]
    end
    subgraph U3["Notes inside a notebook"]
        direction LR
        u3a["SQLite: Call, Report<br>no ORDER BY: any order"]
    end
    U1 --> U2 --> U3
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class u1a,u1b,u1c step;
    class u2a decision;
    class u2b error;
    class u2c success;
    class u3a warning;
```

**3. `selectinload` — two queries, no repeats:**

```python
session.scalars(select(Notebook).options(selectinload(Notebook.notes))).all()
```

[`loading_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_sqlite.txt#L75-L92), lines 75–92:

```text
=== 5. selectinload на колекції — другий запит з IN (…)

──► GET /notebooks
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
    SQL  [generated in 0.00012s] ()
    SQL  SELECT notes.notebook_id, notes.id, notes.title
         FROM notes
         WHERE notes.notebook_id IN (?, ?, ?)
    SQL  [generated in 0.00011s] (1, 2, 3)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    [
      {"title": "Робота", "notes": [{"title": "Звіт"}, {"title": "Дзвінок"}]},
      {"title": "Дім", "notes": [{"title": "Купити молоко"}]},
      {"title": "Навчання", "notes": [{"title": "FastAPI"}, {"title": "SQLAlchemy"}, {"title": "Alembic"}]}
    ]
```

This is the same list of notebooks as in the first query, and the same response. But there are two SQL statements, not four, and with a hundred notebooks there will still be two.

**4. `joinedload` on "one"** (`Note.notebook`, many to one) — one query, and `.unique()` is not needed: each note appears in the JOIN once. The endpoint `GET /notes` runs `select(Note).options(joinedload(Note.notebook))` ([`loading_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_sqlite.txt#L94-L110), lines 94–110):

```text
=== 6. joinedload на «один» (Note.notebook) — unique не потрібен

──► GET /notes
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.notebook_id, notebooks_1.id AS id_1, notebooks_1.title AS title_1
         FROM notes LEFT OUTER JOIN notebooks AS notebooks_1 ON notebooks_1.id = notes.notebook_id
    SQL  [generated in 0.00012s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [
      {"title": "Звіт", "notebook": {"title": "Робота"}},
      {"title": "Дзвінок", "notebook": {"title": "Робота"}},
      {"title": "Купити молоко", "notebook": {"title": "Дім"}},
      {"title": "FastAPI", "notebook": {"title": "Навчання"}},
      {"title": "SQLAlchemy", "notebook": {"title": "Навчання"}},
      {"title": "Alembic", "notebook": {"title": "Навчання"}}
    ]
```

The same three notebooks and six notes, three ways, and how many times the code went to the database:

```mermaid
flowchart TD
    subgraph L["lazy by default: 4 queries"]
        direction LR
        l1["SELECT notebooks<br>3 notebooks"] --> l2["SELECT notes<br>Work"] --> l3["SELECT notes<br>Home"] --> l4["SELECT notes<br>Study"]
    end
    subgraph J["joinedload: 1 query"]
        direction LR
        j1["SELECT … LEFT OUTER<br>JOIN notes"] --> j2["6 rows"] --> j3[".unique()<br>3 notebooks"]
    end
    subgraph S["selectinload: 2 queries"]
        direction LR
        s1["SELECT notebooks<br>3 notebooks"] --> s2["SELECT notes WHERE<br>notebook_id IN (?, ?, ?)"]
    end
    L ~~~ J ~~~ S
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class l1,j1,s1 step;
    class l2,l3,l4 error;
    class j2 warning;
    class j3,s2 success;
```

| | Queries | When | Django |
|---|---|---|---|
| lazy (default) | 1 + N | related objects are rarely needed | without `select_related` / `prefetch_related` |
| `joinedload` on "one" (FK) | 1 | `Note.notebook`, `Reminder.note` | `select_related("notebook")` |
| `joinedload` on a collection | 1, but as many rows as there are children; needs `.unique()` | small collections | — |
| `selectinload` on a collection | 2 (`IN (…)`) | collections, M:N (`Note.tags`) | `prefetch_related("notes")` |

**Rule:** `joinedload` is for "many to one" and "one to one" relationships, `selectinload` is for "one to many" and "many to many". Only `joinedload` on a collection needs `.unique()`: `selectinload` gives no repeats (above it worked without `.unique()`), so `res.unique()` after it is unnecessary, though harmless. This is exactly how it is done in [DQL above](#dql): `joinedload(Note.notebook)` + `selectinload(Note.tags)`.

??? question "Think: and what happens to lazy loading in an async session?"
    `nb.notes` without `await` would have to go to the database in the middle of an ordinary attribute access, and async cannot do that. Here is a check in the async version of the same app (`AsyncSession`, an `async def` endpoint, [`lazy_contains_eager_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/lazy_contains_eager_sqlite.txt#L139-L152), lines 139–152; `перша` means "the first one"):

    ```text
    === async: AsyncSession, той самий select(Notebook) без явного завантаження

    --- lazy="select"

    ──► GET /notebooks
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
        SQL  [generated in 0.00036s] ()
        SQL  ROLLBACK
        помилка в ендпоінті: ResponseValidationError: 2 validation errors:
            перша: get_attribute_error ('response', 0, 'notes') — Error extracting attribute: StatementError: (sqlalchemy.exc.MissingGreenlet) greenlet_spawn has not been called; can't call await_() here. Was IO attempted in an unexpected place?
    ◄── 500 · SQL-запитів: 1
        Internal Server Error
    ```

    Serializing the response accessed `nb.notes`, and a lazy `SELECT` does not work that way in an async session. That is why async code loads relationships explicitly, with `selectinload` / `joinedload` in the query.

### `lazy=` in the model and `contains_eager` { #lazy-contains-eager }

A week later Dmytro notices that `options(selectinload(Notebook.notes))` has to be written in every query for notebooks. Forget it once, and N+1 is back.

`selectinload` / `joinedload` in `options()` apply to one query. You can also write the strategy into the model itself: `relationship(lazy="selectin")`. Then every `select(Notebook)` loads the notes by itself, without `options()` ([`15_lazy_contains_eager.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/15_lazy_contains_eager.py)). Here there are two notebooks: "Робота" ("Звіт" and "План" ("Plan") are pinned, "Дзвінок" is not) and "Дім" ("Купити молоко"). Dmytro runs the same endpoint `GET /notebooks` four times, each time with a different `lazy=` in the model. The endpoint code does not change: `return session.scalars(select(Notebook)).all()` with `-> list[NotebookOut]`, and it is the response serialization that accesses `nb.notes` ([`lazy_contains_eager_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/lazy_contains_eager_sqlite.txt#L3-L66), lines 3–66):

| `lazy=` in the model | SQL queries | Response | What happened |
|---|---|---|---|
| `"select"` (default) | 3 | 200 | `SELECT … FROM notes WHERE ? = notes.notebook_id` for each notebook — N+1 |
| `"selectin"` | 2 | 200 | `SELECT … FROM notes WHERE notes.notebook_id IN (?, ?)` |
| `"joined"` | 1 | 500 | `LEFT OUTER JOIN notes … ORDER BY notes_1.id`, but `.scalars().all()` fails: `InvalidRequestError: The unique() method must be invoked on this Result…` |
| `"raise"` | 1 | 500 | the `SELECT` for notebooks went through, but serializing `notes` failed: `InvalidRequestError: 'Notebook.notes' is not available due to lazy='raise'` |

The last two rows in full ([`lazy_contains_eager_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/lazy_contains_eager_sqlite.txt#L43-L66), lines 43–66):

```text
=== lazy="joined", ендпоінт робить просто select(Notebook)

──► GET /notebooks
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title, notes_1.id AS id_1, notes_1.title AS title_1, notes_1.is_pinned, notes_1.notebook_id
         FROM notebooks LEFT OUTER JOIN notes AS notes_1 ON notebooks.id = notes_1.notebook_id ORDER BY notes_1.id
    SQL  [generated in 0.00011s] ()
    SQL  ROLLBACK
    помилка в ендпоінті: InvalidRequestError: The unique() method must be invoked on this Result, as it contains results that include joined eager loads against collections
◄── 500 · SQL-запитів: 1
    Internal Server Error

=== lazy="raise", ендпоінт робить просто select(Notebook)

──► GET /notebooks
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
    SQL  [generated in 0.00011s] ()
    SQL  ROLLBACK
    помилка в ендпоінті: ResponseValidationError: 2 validation errors:
        перша: get_attribute_error ('response', 0, 'notes') — Error extracting attribute: InvalidRequestError: 'Notebook.notes' is not available due to lazy='raise'
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

`"raise"` costs one SQL query, not zero: the notebooks were loaded, and only the lazy query for the notes is forbidden. FastAPI wraps the error in `ResponseValidationError`, because it happened while Pydantic was reading the `notes` attribute.

`lazy="raise"` is useful in async code: instead of a hidden query (and `MissingGreenlet`) you immediately get a clear error, "you forgot `selectinload`". `lazy="joined"` in the model is dangerous for collections: every query, even someone else's, has to remember about `.unique()`.

**`contains_eager`: your own `JOIN` fills the collection.** Taras asks for a notebook card that shows only the pinned notes, and all in one query. `joinedload` will not help here: it adds its own `LEFT OUTER JOIN notes AS notes_1` and takes all the notes. If you have already joined `notes` and filtered them, `contains_eager` says: "fill `notebook.notes` from these rows":

```python
pinned_query = (select(Notebook).join(Notebook.notes).where(Note.is_pinned)
                .options(contains_eager(Notebook.notes)))
session.execute(pinned_query).unique().scalars().all()
```

`GET /notebooks/pinned` with `contains_eager`, and `GET /notebooks/pinned-no-contains-eager` with the same `JOIN` but without it ([`lazy_contains_eager_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/lazy_contains_eager_sqlite.txt#L68-L96), lines 68–96):

```text
=== contains_eager: колекцію заповнює твій JOIN з фільтром (модель з lazy="select")

--- join + where(Note.is_pinned) + contains_eager

──► GET /notebooks/pinned
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
         FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id
         WHERE notes.is_pinned = 1
    SQL  [generated in 0.00011s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [{"title": "Робота", "notes": [{"title": "Звіт"}, {"title": "План"}]}]

--- той самий join БЕЗ contains_eager

──► GET /notebooks/pinned-no-contains-eager
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id
         WHERE notes.is_pinned = 1
    SQL  [generated in 0.00014s] ()
    SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id ORDER BY notes.id
    SQL  [generated in 0.00011s] (1,)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    [{"title": "Робота", "notes": [{"title": "Звіт"}, {"title": "Дзвінок"}, {"title": "План"}]}]
```

Without `contains_eager` the `JOIN` only selects the notebooks. The notes are then loaded by a separate query, and the unpinned "Дзвінок" shows up among them again.

```mermaid
flowchart TD
    subgraph C1["JOIN notes WHERE is_pinned"]
        direction LR
        c1a["Work · Report"] ~~~ c1b["Work · Plan"] ~~~ c1c["dropped: Call,<br>Buy milk"]
    end
    subgraph C2["with contains_eager: 1 query"]
        direction TB
        c2a["notes are taken<br>from the JOIN rows"] --> c2b["Work:<br>Report, Plan"]
    end
    subgraph C3["without contains_eager: 2 queries"]
        direction TB
        c3a["JOIN only selected<br>the Work notebook"] --> c3b["SELECT notes<br>WHERE notebook = Work"] --> c3c["Work: Report,<br>Call, Plan"]
    end
    C1 --> C2
    C1 --> C3
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class c1a,c1b,c2a,c3a step;
    class c1c decision;
    class c2b success;
    class c3b warning;
    class c3c error;
```

**Trap.** If this notebook's `notes` are already loaded in the session, `contains_eager` will not overwrite them. The endpoint `GET /notebooks/1/pinned-after-full` first reads the notebook with all its notes, and then, in the same session, runs the query with `contains_eager` and the filter. The second call has `?populate_existing=true`, and then the query runs with `execution_options(populate_existing=True)` ([`lazy_contains_eager_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/lazy_contains_eager_sqlite.txt#L98-L137), lines 98–137). In the response, the key `спершу повні notes` means "full notes first", and `після contains_eager з фільтром` means "after contains_eager with the filter":

```text
=== Пастка: колекція вже завантажена в цій сесії

──► GET /notebooks/1/pinned-after-full
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00010s] (1,)
    SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id ORDER BY notes.id
    SQL  [cached since 0.005517s ago] (1,)
    SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
         FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id
         WHERE notes.is_pinned = 1
    SQL  [cached since 0.01302s ago] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 3
    {
      "спершу повні notes": ["Звіт", "Дзвінок", "План"],
      "після contains_eager з фільтром": ["Звіт", "Дзвінок", "План"]
    }

──► GET /notebooks/1/pinned-after-full?populate_existing=true
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [cached since 0.005307s ago] (1,)
    SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id ORDER BY notes.id
    SQL  [cached since 0.0107s ago] (1,)
    SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
         FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id
         WHERE notes.is_pinned = 1
    SQL  [generated in 0.00014s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 3
    {"спершу повні notes": ["Звіт", "Дзвінок", "План"], "після contains_eager з фільтром": ["Звіт", "План"]}
```

The third SQL statement is the same in both requests and returns only the pinned notes. But without `populate_existing` the collection stayed full: SQLAlchemy does not overwrite an attribute that is already loaded. That is what `execution_options(populate_existing=True)` is for. After it, a "trimmed" collection stays in the session: if you change something through it, you are not working with all the notes. So `contains_eager` with a filter is for reading and for API responses, not for changes. Django: `prefetch_related(Prefetch("notes", queryset=…filter(is_pinned=True)))` puts the result into a separate attribute through `to_attr="pinned"` and leaves the main collection alone.

### `contains_eager` with a limit: "the 2 latest notes in each notebook" { #eager-limit }

Taras's next request: show the two latest notes on each notebook's card. Dmytro adds `.limit(2)` to the query with `selectinload` and gets both notebooks with all their notes.

`.limit(2)` in the main query cuts the **notebooks**, not the notes in each one. A limit "per parent" is the job of a correlated subquery: for each notebook it picks the `id`s of its two latest notes, and `contains_eager` puts exactly those into `notebook.notes` ([`16_eager_limit.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/16_eager_limit.py)). The notebooks: "Робота" (1 "Звіт", 2 "Дзвінок", 3 "План") and "Дім" (4 "Молоко" ("Milk"), 5 "Хліб" ("Bread"), 6 "Сир" ("Cheese"), 7 "Ремонт" ("Repairs")):

```python
def last_notes(order_col, limit: int):
    subq = (
        select(Note.id)
        .where(Note.notebook_id == Notebook.id)   # link to the outer notebook
        .order_by(order_col)                      # Note.id.desc(): we sort the NOTES
        .limit(limit)
        .scalar_subquery()
        .correlate(Notebook)                      # Notebook comes from the outer query
    )
    return (
        select(Notebook)
        .join(Note, Note.id.in_(subq))
        .options(contains_eager(Notebook.notes))
        .order_by(Notebook.id)
    )


@app.get("/notebooks/last-notes")
def notebooks_last_notes(session: SessionDep, limit: Annotated[int, Query(ge=1, le=10)] = 2) -> list[dict]:
    return show(session.execute(last_notes(Note.id.desc(), limit)).unique().scalars().all())
```

`show()` turns the notebooks into JSON and sorts each one's notes by `id`: the order inside a collection filled by `contains_eager` is not guaranteed. A note in the JSON is a pair `[id, title]`.

=== "PostgreSQL"

    [`eager_limit_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/eager_limit_pg.txt#L3-L18), lines 3–18

    ```text
    --- 1. По 2 останні нотатки: order_by(Note.id.desc()) у підзапиті — один SQL

    ──► GET /notebooks/last-notes?limit=2
        SQL  BEGIN (implicit)
        SQL  SELECT notes.id, notes.title, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
             FROM notebooks JOIN notes ON notes.id IN (SELECT notes.id
             FROM notes
             WHERE notes.notebook_id = notebooks.id ORDER BY notes.id DESC
              LIMIT %(param_1)s::INTEGER) ORDER BY notebooks.id
        SQL  [generated in 0.00014s] {'param_1': 2}
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          {"title": "Робота", "notes": [[2, "Дзвінок"], [3, "План"]]},
          {"title": "Дім", "notes": [[6, "Сир"], [7, "Ремонт"]]}
        ]
    ```

=== "SQLite"

    [`eager_limit_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/eager_limit_sqlite.txt#L3-L18), lines 3–18

    ```text
    --- 1. По 2 останні нотатки: order_by(Note.id.desc()) у підзапиті — один SQL

    ──► GET /notebooks/last-notes?limit=2
        SQL  BEGIN (implicit)
        SQL  SELECT notes.id, notes.title, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
             FROM notebooks JOIN notes ON notes.id IN (SELECT notes.id
             FROM notes
             WHERE notes.notebook_id = notebooks.id ORDER BY notes.id DESC
              LIMIT ? OFFSET ?) ORDER BY notebooks.id
        SQL  [generated in 0.00010s] (2, 0)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          {"title": "Робота", "notes": [[2, "Дзвінок"], [3, "План"]]},
          {"title": "Дім", "notes": [[6, "Сир"], [7, "Ремонт"]]}
        ]
    ```

The SQL and the response are the same on both databases. Only the way the limit is written differs: `LIMIT %(param_1)s` in PostgreSQL and `LIMIT ? OFFSET ?` with the parameters `(2, 0)` in SQLite. `.correlate(Notebook)` says: "`notebooks` in the subquery is the row of the outer query, not a new table in `FROM`".

The subquery runs separately for each notebook:

```mermaid
flowchart TD
    subgraph E1["notebooks row: Work"]
        direction LR
        e1a["notes 1, 2, 3"] --> e1b["ORDER BY id DESC<br>LIMIT 2"] --> e1c["id IN (3, 2)"]
    end
    subgraph E2["notebooks row: Home"]
        direction LR
        e2a["notes 4, 5, 6, 7"] --> e2b["ORDER BY id DESC<br>LIMIT 2"] --> e2c["id IN (7, 6)"]
    end
    subgraph E3["contains_eager fills notes"]
        direction LR
        e3a["Work: Call, Plan"] ~~~ e3b["Home: Cheese, Repairs"]
    end
    E1 --> E2 --> E3
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class e1a,e2a step;
    class e1b,e2b warning;
    class e1c,e2c decision;
    class e3a,e3b success;
```

??? question "Think: on the internet Dmytro sees the same subquery, but with `order_by(Notebook.id.desc())`. What does it sort?"
    Nothing useful. The subquery runs for **one** outer notebook, and `Notebook.id` is the same in all of its rows. The check is the endpoint `GET /notebooks/last-notes-parent-order`, the same `last_notes(...)` but with `Notebook.id.desc()`. The heading in the output says the same: within one notebook `Notebook.id` is identical, so the notes are not sorted and "the latest" are not guaranteed:

    === "PostgreSQL"

        [`eager_limit_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/eager_limit_pg.txt#L20-L36), lines 20–36

        ```text
        --- 2. Те саме, але order_by(Notebook.id.desc()) у підзапиті
            у межах одного записника Notebook.id однаковий → нотатки не відсортовано, «останні» не гарантовано

        ──► GET /notebooks/last-notes-parent-order?limit=2
            SQL  BEGIN (implicit)
            SQL  SELECT notes.id, notes.title, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
                 FROM notebooks JOIN notes ON notes.id IN (SELECT notes.id
                 FROM notes
                 WHERE notes.notebook_id = notebooks.id ORDER BY notebooks.id DESC
                  LIMIT %(param_1)s::INTEGER) ORDER BY notebooks.id
            SQL  [generated in 0.00011s] {'param_1': 2}
            SQL  ROLLBACK
        ◄── 200 · SQL-запитів: 1
            [
              {"title": "Робота", "notes": [[1, "Звіт"], [2, "Дзвінок"]]},
              {"title": "Дім", "notes": [[4, "Молоко"], [5, "Хліб"]]}
            ]
        ```

    === "SQLite"

        [`eager_limit_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/eager_limit_sqlite.txt#L20-L34), lines 20–34

        ```text
        --- 2. Те саме, але order_by(Notebook.id.desc()) у підзапиті
            у межах одного записника Notebook.id однаковий → нотатки не відсортовано, «останні» не гарантовано

        ──► GET /notebooks/last-notes-parent-order?limit=2
            SQL  BEGIN (implicit)
            SQL  SELECT notes.id, notes.title, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
                 FROM notebooks JOIN notes ON notes.id IN (SELECT notes.id
                 FROM notes
                 WHERE notes.notebook_id = notebooks.id ORDER BY notebooks.id DESC
                  LIMIT ? OFFSET ?) ORDER BY notebooks.id
            SQL  [generated in 0.00009s] (2, 0)
            SQL  ROLLBACK
            помилка в ендпоінті: OperationalError: (sqlite3.OperationalError) no such column: notebooks.id
        ◄── 500 · SQL-запитів: 1
            Internal Server Error
        ```

    PostgreSQL returned the **first** notes, not the latest: the order is undefined, and the result is a coincidence. SQLite did not accept such a query at all. Sort by the thing you are limiting: `Note.id.desc()` or `Note.created_at.desc()`.

In Django the same thing is `Prefetch("notes", queryset=Note.objects.order_by("-id")[:2])`: since Django 4.2 `Prefetch` accepts a slice and builds the window function itself.

**A chain of loads.** Taras also wants to see the tags of each note. To load a notebook, its notes and the tags of each note, you chain the options with a dot:

```python
select(Notebook).options(joinedload(Notebook.notes).joinedload(Note.tags)).order_by(Notebook.id)
```

`GET /notebooks/with-tags` on PostgreSQL ([`eager_limit_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/eager_limit_pg.txt#L50-L62), lines 50–62). The tags are "терміново" ("urgent") and "ідея" ("idea"):

```text
--- 4. Ланцюжок: записник → нотатки → теги, joinedload().joinedload() — один SQL

──► GET /notebooks/with-tags
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title, tags_1.id AS id_1, tags_1.name, notes_1.id AS id_2, notes_1.title AS title_1, notes_1.notebook_id
         FROM notebooks LEFT OUTER JOIN notes AS notes_1 ON notebooks.id = notes_1.notebook_id LEFT OUTER JOIN (note_tags AS note_tags_1 JOIN tags AS tags_1 ON tags_1.id = note_tags_1.tag_id) ON notes_1.id = note_tags_1.note_id ORDER BY notebooks.id
    SQL  [generated in 0.00017s] {}
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [
      {"title": "Робота", "notes": [["Звіт", ["терміново"]], ["Дзвінок", []], ["План", ["терміново", "ідея"]]]},
      {"title": "Дім", "notes": [["Молоко", []], ["Хліб", ["терміново"]], ["Сир", []], ["Ремонт", ["ідея"]]]}
    ]
```

Two `LEFT OUTER JOIN`s in one SQL statement: notebook → notes → (link table + tags).
Django: `prefetch_related("notes__tags")`.

**Do not add `select_from(Notebook, Note)` "just to be safe".** Several tables without a join condition give a Cartesian product: every row paired with every other. The endpoint `GET /pairs` runs `select(Notebook.title, Note.title).select_from(Notebook, Note)` ([`eager_limit_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/eager_limit_pg.txt#L38-L48), lines 38–48; in the response `рядків` means "rows" and `перші 3` means "the first 3"):

```text
--- 3. select_from(кількох таблиць) без умови з'єднання: 2 записники × 7 нотаток — кожен з кожним

──► GET /pairs
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.title, notes.title AS title_1
         FROM notebooks, notes
    SQL  [generated in 0.00012s] {}
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    {"рядків": 14, "перші 3": [["Робота", "Звіт"], ["Робота", "Дзвінок"], ["Робота", "План"]]}
    SAWarning: SELECT statement has a cartesian product between FROM element(s) "notebooks" and FROM element "notes".  Apply join condition(s) between each element to resolve.
```

`FROM notebooks, notes` without a `WHERE`: 2 notebooks × 7 notes = 14 rows. The client got a `200`, and the mistake is visible only from the warning in the server console.

### How to choose a loading strategy { #loading-choose }

```mermaid
flowchart TD
    Q1{"a 'to one' relationship?<br>Note.notebook"}
    Q1 -- yes --> A1["joinedload<br>1 query, no .unique()"]
    Q1 -- no --> Q2{"need only part of<br>the collection?"}
    Q2 -- yes, by a condition --> A2["join + where<br>+ contains_eager"]
    Q2 -- yes, N per parent --> A3["correlated subquery<br>+ contains_eager"]
    Q2 -- no, the whole collection --> A4["selectinload<br>2 queries"]
    A4 ~~~ W["AsyncSession: lazy='raise'<br>catches a forgotten selectinload"]
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class Q1,Q2 decision;
    class A1,A4 success;
    class A2,A3 step;
    class W warning;
```

## The API response: ORM object → DTO → JSON { #dto }

The queries are ready. Taras writes:

— The mobile app needs JSON: the notebooks, and inside each one its notes. Can you serve that?

In [chapter 10](10_orm.md#from-attributes) `Note.model_validate(row)` converted a single row. Now Dmytro walks the whole path to the API response: notebooks with notes, aggregates and the traps along the way. The code and the full output are in [`18_dto.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/18_dto.py). The data: "Робота" ("Звіт", "Дзвінок") and "Дім" ("Купити молоко").

**The simplest thing first: `json.dumps`.** Dmytro writes an endpoint that returns `json.dumps(note)`, and then a dictionary put together by hand from the columns ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L3-L26), lines 3–26; `у Python` means "in Python"):

```text
=== 2. json.dumps(об'єкт ORM)

──► GET /notes/first/json-dumps
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes ORDER BY notes.id
    SQL  [generated in 0.00008s] ()
    у Python: <__main__.Note object at 0x…>
    SQL  ROLLBACK
    помилка в ендпоінті: TypeError: Object of type Note is not JSON serializable
◄── 500 · SQL-запитів: 1
    Internal Server Error

=== 3. Словник руками: datetime

──► GET /notes/first/dict
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes ORDER BY notes.id
    SQL  [cached since 0.003138s ago] ()
    SQL  ROLLBACK
    помилка в ендпоінті: TypeError: Object of type datetime is not JSON serializable
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

??? question "Think: why can't `json` convert a `Note` object, even though it has only a few simple fields?"
    Because it has more than "a few simple fields". An ORM object is tied to a session, it holds the state of changes, and it has `relationship`s that may go to the database. `json` does not know which of these attributes are data for the client. And even a dictionary put together by hand still contains a `datetime`, for which JSON has no type.

An ORM object is a warehouse card with all the internal marks on it. The client needs a delivery note instead: only the fields they should receive, in a form they can understand. Such a delivery note is called a **DTO** (Data Transfer Object). In FastAPI it is a Pydantic model that describes exactly what goes out. DTOs are built in steps: what the client sends → what the API returns → the same plus the relationship:

```python
class NoteAddDTO(BaseModel):          # POST body: what the client sends
    title: str
    done: bool = False

class NoteDTO(NoteAddDTO):            # response: + what the database added
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    notebook_id: int

class NotebookAddDTO(BaseModel):      # POST body of a notebook
    title: str

class NotebookDTO(NotebookAddDTO):
    model_config = ConfigDict(from_attributes=True)
    id: int

class NotebookRelDTO(NotebookDTO):    # + the relationship
    notes: list[NoteDTO]
```

For comparison the example also has `NoteNoAttrsDTO`: the same fields as in `NoteDTO`, but without `model_config`. Without `from_attributes` Pydantic reads only a dictionary ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L28-L39), lines 28–39):

```text
=== 4. DTO без from_attributes читає лише dict

──► GET /notes/first/no-from-attributes
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes ORDER BY notes.id
    SQL  [cached since 0.005625s ago] ()
    SQL  ROLLBACK
    помилка в ендпоінті: ValidationError: 1 validation error for NoteNoAttrsDTO
        перша: model_type () — Input should be a valid dictionary or instance of NoteNoAttrsDTO
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

With `from_attributes` the endpoint can return an ORM object, and FastAPI itself will run it through `response_model`. What becomes of `created_at` on the way ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L68-L82), lines 68–82, `GET /notes/first/dumps`; and [`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L93-L106), lines 93–106, `GET /notes/type-adapter`):

| Method | `created_at` becomes |
|---|---|
| `dto.model_dump()` | `datetime.datetime(2026, 12, 20, 21, 21, 53)` |
| `dto.model_dump(mode="json")` | `'2026-12-20T21:21:53'` |
| `dto.model_dump_json()` | `"2026-12-20T21:21:53"` inside a JSON string |
| `TypeAdapter(list[NoteDTO]).dump_json(dtos)` | one JSON array from a list of DTOs |

The same rows in the endpoint's output ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L70-L82), lines 70–82):

```text
──► GET /notes/first/dumps
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes ORDER BY notes.id
    SQL  [cached since 0.01361s ago] ()
    model_dump():            {'title': 'Звіт', 'done': False, 'id': 1, 'created_at': datetime.datetime(2026, 12, 20, 21, 21, 53), 'notebook_id': 1}
    model_dump(mode='json'): {'title': 'Звіт', 'done': False, 'id': 1, 'created_at': '2026-12-20T21:21:53', 'notebook_id': 1}
    model_dump_json():       {"title":"Звіт","done":false,"id":1,"created_at":"2026-12-20T21:21:53","notebook_id":1}
    include={'id', 'title'}: {'title': 'Звіт', 'id': 1}
    exclude={...}:           {'title': 'Звіт', 'done': False, 'id': 1}
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    {"title": "Звіт", "done": false, "id": 1, "created_at": "2026-12-20T21:21:53", "notebook_id": 1}
```

The whole path of the "Робота" notebook to JSON, and where you can fall on the way:

```mermaid
flowchart TD
    subgraph D1["Query in the session"]
        direction LR
        d1a["select(Notebook)<br>.options(selectinload)"] --> d1b["Notebook «Work»<br>notes: Report, Call"]
    end
    subgraph D2["NotebookRelDTO.model_validate(nb)"]
        direction LR
        d2a["from_attributes:<br>reads nb.id, nb.title, nb.notes"] --> d2b["NotebookRelDTO<br>notes: 2 × NoteDTO"]
    end
    subgraph D3["model_dump_json()"]
        direction LR
        d3a["created_at → string<br>'2026-12-20T21:21:53'"] --> d3b["JSON: {title: Work,<br>notes: [...]}"]
    end
    subgraph D4["Where it breaks"]
        direction LR
        f1["json.dumps(nb)<br>TypeError"] ~~~ f2["session closed before the DTO<br>DetachedInstanceError"] ~~~ f3["DTOs in a circle<br>recursion_loop"]
    end
    D1 --> D2 --> D3
    D3 ~~~ D4
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class d1a,d1b,d2b step;
    class d2a,d3a warning;
    class d3b success;
    class f1,f2,f3 error;
```

**Nested DTOs must not go in circles.** `NotebookRelDTO.notes: list[NoteDTO]` uses a flat DTO for the other side. Dmytro tries to make it "more complete": `notes: list[NoteLoopDTO]`, and in the note `notebook: NotebookLoopDTO`. Pydantic runs into the same object again, and `GET /notebooks/loop` answers with a 500 ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L187-L203), lines 187–203):

```text
=== 11. DTO по колу

──► GET /notebooks/loop
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks ORDER BY notebooks.id
          LIMIT ? OFFSET ?
    SQL  [generated in 0.00008s] (1, 0)
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id ORDER BY notes.id
    SQL  [generated in 0.00006s] (1,)
    SQL  ROLLBACK
    помилка в ендпоінті: ResponseValidationError: 6 validation errors:
        перша: recursion_loop ('response', 0, 'notes', 0, 'notebook', 'notes', 0) — Recursion error - cyclic reference detected
◄── 500 · SQL-запитів: 2
    Internal Server Error
```

The flat version, `GET /notebooks` with `-> list[NotebookRelDTO]` and `selectinload(Notebook.notes)`, returns the notebooks with their notes in two SQL queries ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L108-L143), lines 108–143):

```text
=== 10. Вкладені DTO: записник з нотатками і нотатка з записником

──► GET /notebooks
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks ORDER BY notebooks.id
    SQL  [generated in 0.00011s] ()
    SQL  SELECT notes.notebook_id, notes.id, notes.title, notes.done, notes.priority, notes.created_at
         FROM notes
         WHERE notes.notebook_id IN (?, ?) ORDER BY notes.id
    SQL  [generated in 0.00010s] (1, 2)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    [
      {
        "title": "Робота",
        "id": 1,
        "notes": [
          {"title": "Звіт", "done": false, "id": 1, "created_at": "2026-12-20T21:21:53", "notebook_id": 1},
          {"title": "Дзвінок", "done": true, "id": 2, "created_at": "2026-12-20T21:21:53", "notebook_id": 1}
        ]
      },
      {
        "title": "Дім",
        "id": 2,
        "notes": [
          {
            "title": "Купити молоко",
            "done": false,
            "id": 3,
            "created_at": "2026-12-20T21:21:53",
            "notebook_id": 2
          }
        ]
      }
    ]
```

**A DTO reads a `relationship`, so it goes to the database.** `model_validate(nb)` accesses `nb.notes` just like `print(nb.notes)` does. With `selectinload` above there were two SQL queries. The same `-> list[NotebookRelDTO]` without `selectinload` takes three, and one more for every further notebook. And if the endpoint closed the session (`with SessionLocal() as s:`) before FastAPI turns the result into JSON, serialization fails ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L205-L255), lines 205–255):

```text
=== 12. N+1 при серіалізації і сесія, закрита до серіалізації

──► GET /notebooks/lazy
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks ORDER BY notebooks.id
    SQL  [generated in 0.00005s] ()
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id ORDER BY notes.id
    SQL  [cached since 0.003106s ago] (1,)
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id ORDER BY notes.id
    SQL  [cached since 0.003369s ago] (2,)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 3
    …
──► GET /notebooks/detached
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks ORDER BY notebooks.id
    SQL  [cached since 0.003684s ago] ()
    SQL  ROLLBACK
    помилка в ендпоінті: ResponseValidationError: 2 validation errors:
        перша: get_attribute_error ('response', 0, 'notes') — Error extracting attribute: DetachedInstanceError: Parent instance <Notebook at 0x…> is not bound to a Session; lazy load operation of attribute 'notes' cannot proceed
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

This is the same N+1 from the [earlier section](#loading), only hidden inside Pydantic. The rule: load the relationships that are in the DTO in the same query (`selectinload` / `joinedload`), and convert **before** the session closes. In FastAPI `-> list[NotebookRelDTO]` is enough: the endpoint returns ORM objects, and FastAPI itself runs them through the DTO.

**A DTO for a row with an aggregate.** Taras wants statistics too: how many notes a notebook has and what their average priority is. `select(Notebook.title, func.count(...).label("notes_count"), func.avg(...).label("avg_priority"))` returns not objects but `Row`s. The fields of a `Row` take their names from `label`. The endpoint returns `rows` with `-> list[NotebookStatsDTO]`, where `avg_priority: int`, and prints to the server console what it got from the database ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L263-L276), lines 263–276; `тип рядка` means "row type" and `поля` means "fields"):

```text
=== 15, 16. Row з агрегатом: avg без cast

──► GET /notebooks/stats-no-cast
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.title, count(notes.id) AS notes_count, avg(notes.priority) AS avg_priority
         FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id GROUP BY notebooks.id ORDER BY notebooks.id
    SQL  [generated in 0.00008s] ()
    у Python: rows=[('Робота', 2, 2.5), ('Дім', 1, 1.0)]
    тип рядка: Row | поля: ('title', 'notes_count', 'avg_priority')
    SQL  ROLLBACK
    помилка в ендпоінті: ResponseValidationError: 1 validation error:
        перша: int_from_float ('response', 0, 'avg_priority') — Input should be a valid integer, got a number with a fractional part
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

The average `2.5` is not an integer, and `response_model` does not let the response through. On PostgreSQL `avg` returns a `Decimal`, not a `float`: `rows=[('Робота', 2, Decimal('2.5000000000000000')), …]` ([`dto_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_pg.txt#L289-L300), lines 289–300), and the error is the same.

`func.avg(...).cast(Integer)` removes the fraction, but in different ways:

=== "SQLite"

    [`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L278-L291), lines 278–291

    ```text
    === 17. avg(...).cast(Integer) + label()

    ──► GET /notebooks/stats
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.title, count(notes.id) AS notes_count, CAST(avg(notes.priority) AS INTEGER) AS avg_priority
             FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id GROUP BY notebooks.id ORDER BY notebooks.id
        SQL  [generated in 0.00008s] ()
        у Python: rows=[('Робота', 2, 2), ('Дім', 1, 1)]
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          {"title": "Робота", "notes_count": 2, "avg_priority": 2},
          {"title": "Дім", "notes_count": 1, "avg_priority": 1}
        ]
    ```

=== "PostgreSQL"

    [`dto_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_pg.txt#L302-L315), lines 302–315

    ```text
    === 17. avg(...).cast(Integer) + label()

    ──► GET /notebooks/stats
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.title, count(notes.id) AS notes_count, CAST(avg(notes.priority) AS INTEGER) AS avg_priority
             FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id GROUP BY notebooks.id ORDER BY notebooks.id
        SQL  [generated in 0.00015s] {}
        у Python: rows=[('Робота', 2, 3), ('Дім', 1, 1)]
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          {"title": "Робота", "notes_count": 2, "avg_priority": 3},
          {"title": "Дім", "notes_count": 1, "avg_priority": 1}
        ]
    ```

`CAST(2.5 AS INTEGER)` gives `2` in SQLite (it drops the fraction) and `3` in PostgreSQL 16 (it rounds). Taras's app would show a different "average priority" depending on the database. If rounding matters, write `func.round(...)` or keep a `float`.

Without `label()` the fields of a `Row` are named after the functions, and the DTO cannot find them ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L293-L305), lines 293–305; `поля без label` means "fields without label"):

```text
=== 18. Ті самі колонки без label()

──► GET /notebooks/stats-no-label
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.title, count(notes.id) AS count_1, CAST(avg(notes.priority) AS INTEGER) AS avg_1
         FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id GROUP BY notebooks.id ORDER BY notebooks.id
    SQL  [generated in 0.00006s] ()
    поля без label: ('title', 'count', 'avg')
    SQL  ROLLBACK
    помилка в ендпоінті: ResponseValidationError: 4 validation errors:
        перша: missing ('response', 0, 'notes_count') — Field required
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

??? question "Think: the endpoint prints `print(f"{rows=}")` and sees `('Робота', 2, 2.5)`. Is that what the client will get?"
    No. These are tuples from the database, before `response_model`. The client will get whatever `NotebookStatsDTO` makes of them, or a 500, as in the first request. The `rows=` output looks plausible, so the mismatch is easy to miss. Look at the response (`◄──` and the JSON): it shows both the status and the field names.

**See it in the browser.** [`examples/dto_api`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/dto_api) has the same DTOs in a FastAPI project with a `/` page: request buttons, JSON as a tree and an SQL counter for every response (`selectinload` — 2, without it — 4, `joinedload` — 1). One `GET /api/notebooks` request over time:

```mermaid
sequenceDiagram
    participant B as Browser
    participant F as FastAPI<br>list_notebooks
    participant S as Session
    participant DB as SQLite
    B->>F: GET /api/notebooks
    F->>S: select(Notebook)<br>.options(selectinload(notes))
    S->>DB: SELECT notebooks
    S->>DB: SELECT notes WHERE<br>notebook_id IN (?, ?, ?)
    S-->>F: Notebook objects with notes
    F->>F: -> list[NotebookRelDTO]<br>from_attributes
    F-->>B: 200 JSON, SQL: 2
```

The example's README explains why the endpoints there are `def` and not `async def` (a synchronous ORM), why the session comes through `Depends`, when you need CORS, and lists ready-made tools: `/docs`, SQLModel, SQLAdmin, fastapi-pagination.

Django ↔ SQLAlchemy:

| Step | Django + DRF | SQLAlchemy + Pydantic |
|---|---|---|
| shape of the response | `ModelSerializer` | `class NoteDTO(BaseModel)` + `from_attributes=True` |
| object → data | `NoteSerializer(note).data` | `NoteDTO.model_validate(note).model_dump()` |
| nested relationship | `notes = NoteSerializer(many=True)` + `prefetch_related` | `notes: list[NoteDTO]` + `selectinload` |
| aggregate | `.annotate(notes_count=Count("notes")).values(...)` | a separate DTO + `.label("notes_count")` |

## TCL: all or nothing { #tcl }

"Замовлення" ("Order") and "Оплата" ("Payment") are written, and then the third action, the delivery, fails.

=== "Django"

    ```python
    with transaction.atomic():
        Note.objects.create(user=olena, title="Замовлення")
        Note.objects.create(user=olena, title="Оплата")
        raise RuntimeError("доставка не вдалася")
    ```

    After this `Note.objects.filter(title="Замовлення").count()` → `0`.

=== "SQLAlchemy"

    ```python
    session.add_all([Note(user_id=uid, title="Замовлення"), Note(user_id=uid, title="Оплата")])
    session.flush()               # the INSERTs were sent, the transaction is still open
    raise RuntimeError("доставка не вдалася")   # → session.rollback()
    ```

    ```text
    BEGIN
    INSERT INTO notes (…) SELECT … FROM (VALUES (…), (…)) … RETURNING notes.id, …
    ROLLBACK
    ```

    The number of "Замовлення" notes after this → `0`.

??? question "Think: what would happen in Django without `atomic()`?"
    In Django every `create()` commits by itself (autocommit). "Замовлення" and "Оплата" would stay in the database forever, without a delivery. SQLAlchemy has no such state: the session is always inside a transaction (`BEGIN` in the log), and without `commit()` nothing is committed.

    The flip side: a forgotten `commit()` silently loses all the changes.

**A nested transaction.** "Головна" ("Main") must stay, "Чернетка" ("Draft") must not:

=== "Django"

    ```python
    with transaction.atomic():
        Note.objects.create(user=olena, title="Головна")
        with transaction.atomic():        # SAVEPOINT
            Note.objects.create(user=olena, title="Чернетка")
            raise RuntimeError("чернетку скасовано")
    ```

    ```text
    SAVEPOINT "s128353570513024_x1"
    INSERT INTO "hello_app_note" (…) VALUES (1, NULL, 'Чернетка', …)
    ROLLBACK TO SAVEPOINT "s128353570513024_x1"
    RELEASE SAVEPOINT "s128353570513024_x1"
    ```

=== "SQLAlchemy"

    ```python
    session.add(Note(user_id=uid, title="Головна"))
    with session.begin_nested():          # SAVEPOINT
        session.add(Note(user_id=uid, title="Чернетка"))
        session.flush()
        raise RuntimeError("чернетку скасовано")
    session.commit()
    ```

    ```text
    SAVEPOINT sa_savepoint_1
    INSERT INTO notes (…) VALUES (…)
    ROLLBACK TO SAVEPOINT sa_savepoint_1
    COMMIT
    ```

Both ended up with `['Головна', 'Звіт', 'Купити молоко']`.

The nested SQLAlchemy transaction step by step, following the log above:

```mermaid
flowchart TD
    subgraph T1["session.add(Main) → begin_nested()"]
        direction LR
        T1a["begin_nested()<br>does a flush first"] --> T1b["INSERT «Main»"] --> T1c["in the transaction:<br>Main"]
    end
    subgraph T2["SAVEPOINT sa_savepoint_1"]
        direction LR
        T2a["INSERT «Draft»"] --> T2b["in the transaction:<br>Main, Draft"]
    end
    subgraph T3["RuntimeError inside with"]
        direction LR
        T3a["ROLLBACK TO SAVEPOINT<br>sa_savepoint_1"] --> T3b["in the transaction:<br>Main"]
    end
    subgraph T4["session.commit()"]
        direction LR
        T4a["COMMIT"] --> T4b["in the database: Main,<br>Report, Buy milk"]
    end
    T1 --> T2 --> T3 --> T4
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class T1a,T1b,T2a step;
    class T1c,T2b,T3b decision;
    class T3a error;
    class T4a,T4b success;
```

## DCL: who can do what { #dcl }

Taras's analyst should read notes but delete nothing. No ORM here has an API for permissions, only raw SQL:

=== "Django"

    ```python
    with connection.cursor() as cur:
        cur.execute("CREATE ROLE analyst_dj LOGIN PASSWORD 'analyst'")
        cur.execute("GRANT SELECT ON hello_app_note TO analyst_dj")
    ```

    A second connection on behalf of this role (`DATABASES["analyst"]` in `settings.py`). In the output `читає: 2 нотатки` means "reads: 2 notes", and `видаляє` means "deletes":

    ```text
    analyst_dj читає: 2 нотатки
    analyst_dj видаляє: InsufficientPrivilege — permission denied for table hello_app_note_tags
    ```

=== "SQLAlchemy"

    ```python
    session.execute(text("CREATE ROLE analyst_sa LOGIN PASSWORD 'analyst'"))
    session.execute(text("GRANT SELECT ON notes TO analyst_sa"))
    session.commit()
    ```

    A separate `engine` on behalf of this role:

    ```text
    analyst_sa читає: 2 нотатки
    analyst_sa видаляє: InsufficientPrivilege — permission denied for table notes
    ```

??? question "Think: why did the Django analyst trip over `hello_app_note_tags` and not over `hello_app_note`?"
    Because Django's cascade lives in Python: before the `DELETE` of the notes it first deletes the rows in the link table. And the analyst has no permissions on that table at all, neither to read nor to delete. SQLAlchemy sends `DELETE FROM notes` straight away, and the database refuses on the notes table itself.

Permissions are taken away the same way: `REVOKE SELECT ON notes FROM analyst_sa`. In a project, permissions usually live in a migration — Django `migrations.RunSQL("GRANT …")`, Alembic `op.execute("GRANT …")` — so that every database gets them in the same way.

## What SQLAlchemy will not solve { #limits }

| What | Why | Who solves it |
|---|---|---|
| users, passwords, groups | SQLAlchemy has no `django.contrib.auth` | your own table + hashing ([chapter 15](15_auth.md)) |
| database permissions (DCL) | the ORM has no API for `GRANT` | raw SQL or a migration (`op.execute`) |
| validating data from the client | `CheckConstraint` catches only what has reached the database, and answers with a database error | Pydantic schemas at the entrance ([chapter 5](05_rules_docs.md)) |
| renaming in a migration | autogenerate sees "drop + add" | read the draft, write `op.alter_column` by hand |
| a forgotten `commit()` | the session silently rolls the changes back | one session per request with `commit()` in the dependency |
| an admin site | SQLAlchemy does not have one | separate libraries or your own interface |

## Summary and rule { #rule }

| | Django ORM | SQLAlchemy + Alembic |
|---|---|---|
| DDL: description | a field = type + column + constraints | `Mapped` + `mapped_column` + `relationship` |
| set of values | `choices` — not checked in the database | `CHECK` or `Enum`; a new option is a manual migration |
| DDL: migrations | built in; compare with the migration files | Alembic; compares with the live database |
| DML | Active Record: `note.save()` right away | Data Mapper + Unit of Work: on `commit()` |
| delete cascade | Python sends a `DELETE` to every dependent table | the database: `ON DELETE CASCADE` + `passive_deletes=True` |
| DQL | `filter`, `select_related`, `prefetch_related`, `annotate` | `select().where()`, `joinedload`, `selectinload`, `group_by` |
| TCL | autocommit; `atomic()` | the session is always in a transaction; `begin_nested()` |
| DCL | raw SQL | raw SQL |
| comes ready-made | users, admin site, migrations | nothing extra — you assemble it yourself |

> **Rule.** An ORM does not cancel SQL, it writes it for you. Not sure what the ORM will do? Look at the SQL it sent.

## Try it { #try }

The code and the `docker-compose.yml` with PostgreSQL are in [`examples/orm_compare`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare), and its README explains how to run them.

1. Remove `passive_deletes=True` from `Note.reminders` and run `five_sqlalchemy.py`. How many queries are there now in the delete step, and who deletes the reminders?
2. Remove `type_annotation_map` from `Base` and generate a migration: what will Alembic see in the time columns?
3. Add the field `description = models.TextField(blank=True)` to the Django model `Tag`, and `description: Mapped[str]` in SQLAlchemy. Generate both migrations for a database that already has tags. What will Django ask, what will Alembic write into the draft, and what will happen on `upgrade`? A hint: `server_default` from [chapter 11](11_migrations.md).
4. Give `analyst_dj` one more permission: `GRANT SELECT ON hello_app_note_tags`. Will it be able to delete notes now? Why?
5. Run [`examples/dto_api`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/dto_api) and open `/api/notebooks` and `/api/notebooks/lazy` in turn. The response is the same, but the SQL counter is not. Add a fourth notebook: how will each number change?
6. Run [`examples/engine_basics/09_loading.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/09_loading.py) on SQLite, and then with `DATABASE_URL` on PostgreSQL (the commands are in the example's README). Compare `GET /notebooks/joined` with [`expected_output/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/engine_basics/expected_output): did you get the same order of notes? Add `order_by=Note.id` to the `relationship` and run it again.
7. In [`06_column_variants.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/06_column_variants.py) replace `onupdate=func.now()` in `T5` with `onupdate=func.clock_timestamp()` and run it on PostgreSQL. What will `PATCH /t5/1` show now? And what will happen on SQLite?

## Check yourself { #questions }

??? question "What does `Mapped` do, what does `mapped_column()` do, and what does `relationship()` do?"
    `Mapped[...]` is the attribute's type in Python and whether `NULL` is allowed. `mapped_column()` is how it is stored in the table: SQL type, keys, uniqueness, default value. `relationship()` is a link between Python objects; it does not create any columns.

??? question "Why is there no `ON DELETE CASCADE` in the Django database, although the model says `on_delete=models.CASCADE`?"
    Django runs the cascade in Python: it sends `DELETE` to the dependent tables itself. The database knows nothing about it.

??? question "How do `alembic revision --autogenerate` and `makemigrations` differ in what they compare with?"
    `makemigrations` compares the classes with the state rebuilt from the migration files, and works without a database. Autogenerate compares the classes with the live database, and does not work without it.

??? question "Why do `name = Column(String(100))` and `name: Mapped[str] = mapped_column(String(100))` give different tables?"
    `Column(...)` allows `NULL` by default, and `Mapped[str]` does not (`NOT NULL`). To allow `NULL` in the new style, write `Mapped[str | None]`.

??? question "How does `Mapped[Enum]` differ from Django's `choices`?"
    `choices` never reach the database: the column is a plain `varchar`. `Mapped[Enum]` in PostgreSQL creates a separate type (`CREATE TYPE … AS ENUM`), and the database will not accept a foreign value. By default the database stores the **name** of the member, not its value. A new value can be added only with a manual migration: autogenerate does not see it.

??? question "Why is it better to make `created_at` a `DateTime(timezone=True)` and not `TIMEZONE('utc', now())`?"
    A column without a time zone stores only the "hands of the clock": from `21:32` you cannot tell whether it is UTC or Kyiv. A column with a time zone stores a moment in time, like Django with `USE_TZ = True`. Besides, `TIMEZONE()` exists only in PostgreSQL, while `func.now()` works on any database.

??? question "What does `intpk = Annotated[int, mapped_column(primary_key=True)]` give you?"
    A column template: the type and the settings are described once, and the class is left with `id: Mapped[intpk]`. Each table still gets its own column. This is the same `Annotated` as in FastAPI parameters.

??? question "How do you make a one-to-one relationship in SQLAlchemy, and what breaks without it?"
    `ForeignKey(..., unique=True)` and a `relationship` with a single object (`Mapped["UserProfile | None"]`, not a `list`). Without `unique=True` the database will accept two profiles, and SQLAlchemy will silently take one and issue `SAWarning: Multiple rows returned with uselist=False`.

??? question "Why does `joinedload` on a collection require `.unique()`?"
    A JOIN repeats the parent row for every child: three notebooks with six notes give six rows. `.unique()` leaves each notebook once. For collections `selectinload` is usually better: two queries without repeats.

??? question "How does `.join(Note.tags)` differ from `.where(Note.tags.any(...))`?"
    `join` gives a `JOIN`: you can filter and count by the columns of both tables, but a note with several matching tags will be repeated. `any()` gives `EXISTS (SELECT 1 …)`: only a check "is there at least one", without repeats. For "one" use `has()`.

??? question "Why does the `__repr__` in `Base` take `__table__.columns` and not all the attributes?"
    Because a `relationship` in `repr` goes to the database: an extra `SELECT` on every `print`, and after the session is closed a `DetachedInstanceError`. The columns are already loaded, so such a `repr` is always safe.

??? question "Why does a filtered relationship (`primaryjoin` with a condition) get `viewonly=True` and not `back_populates`?"
    With `back_populates`, `Note.notebook` gets two reverse sides, and the first `append` fails with `ValueError: Bidirectional attribute conflict detected`. `viewonly=True` makes the relationship read-only, and you write through the main `notes`.

??? question "How does `contains_eager` differ from `joinedload`?"
    `joinedload` adds its own `LEFT OUTER JOIN` and loads the whole collection. `contains_eager` adds nothing: the collection is filled by the rows of your `join`, together with its `where`. So after it `notebook.notes` contains only the filtered notes.

??? question "Why does `CHECK (priority > 0)` let a note without a priority through?"
    For `NULL` the condition gives `NULL`, not `False`, and `CHECK` lets such a row through. Checked: `priority=None` was written both in SQLite and in PostgreSQL. To forbid it, use `NOT NULL` on the column or `IS NOT NULL AND …` in the condition.

??? question "How does `transaction.atomic()` differ from a SQLAlchemy session?"
    By default Django commits every query by itself; `atomic()` joins several into one transaction. A SQLAlchemy session is always inside a transaction, and nothing gets into the database without `commit()`.

??? question "How do you give an analyst read-only access if you work through an ORM?"
    The ORM cannot do it: use `GRANT SELECT ON … TO …` in raw SQL, best of all in a migration (`op.execute` / `RunSQL`), so that every database gets the same permissions.

## What's next { #next }

The schema, the data, the transactions and the permissions now each have a "Django ↔ SQLAlchemy" pair. Dmytro's notes API answers all of Taras's questions, and for every request Dmytro knows which SQL will go to the database and how many queries there will be. Next comes what wraps every request: [chapter 12 — Middleware](12_middleware.md).

Documentation: [Table Configuration with Declarative](https://docs.sqlalchemy.org/en/20/orm/declarative_tables.html), [Basic Relationship Patterns](https://docs.sqlalchemy.org/en/20/orm/basic_relationships.html), [Cascades: `passive_deletes`](https://docs.sqlalchemy.org/en/20/orm/cascades.html#using-foreign-key-on-delete-cascade-with-orm-relationships), [Alembic: Autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html), [Django: Migrations](https://docs.djangoproject.com/en/5.2/topics/migrations/), [Django: Database transactions](https://docs.djangoproject.com/en/5.2/topics/db/transactions/). How the model, relationships and migrations work in Django itself is in the Django book: [Django ORM](https://nikoriak.dev/notes_chat_app/en/03_database_and_orm/django_orm_full/), [Django Migrations](https://nikoriak.dev/notes_chat_app/en/03_database_and_orm/django_migrations_full/).

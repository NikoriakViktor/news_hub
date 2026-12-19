# orm_compare — Django ORM і SQLAlchemy на одному проєкті

Усі таблиці Django-проєкту нотаток (`hello_app`): профілі, записники, нотатки, теги, нагадування, списки справ і покупок, таблиці-зв'язки M:N. Двічі:

- `django_side/` — Django ORM + вбудовані міграції;
- `sqlalchemy_side/` — ті самі таблиці на SQLAlchemy 2 + міграції Alembic.

Обидві сторони проходять один сценарій за **п'ятьма підмовами SQL** і друкують кожен SQL, який пішов у базу. Інфографіка з усіма результатами — `docs/notes_tutorial/orm_compare.html` (у книзі — [Django ORM і SQLAlchemy](https://nikoriakviktor.github.io/news_hub/notes_tutorial/orm_compare.html); локально відкривається в браузері, працює офлайн).

## П'ять підмов: хто їх пише

| Підмова | SQL | Django | SQLAlchemy + Alembic |
|---|---|---|---|
| DDL — структура | `CREATE` `ALTER` `DROP` | `models.py` → `makemigrations` → `migrate` | `tables.py` → `alembic revision --autogenerate` → `alembic upgrade head` |
| DML — зміна даних | `INSERT` `UPDATE` `DELETE` | `create()`, `save()`, `delete()` — одразу | `session.add()`, `session.delete()` → на `commit()` |
| DQL — читання | `SELECT` | `Note.objects.filter(...)` | `session.scalars(select(Note).where(...))` |
| TCL — транзакції | `BEGIN` `COMMIT` `ROLLBACK` `SAVEPOINT` | autocommit; `transaction.atomic()` | сесія завжди в транзакції; `begin_nested()` |
| DCL — права | `GRANT` `REVOKE` | лише сирий SQL / `RunSQL` | лише `text()` / `op.execute` |

SQLite не має DCL (немає користувачів), тому порівняння йде на PostgreSQL.

## Будова

```text
orm_compare/
├── docker-compose.yml        PostgreSQL 16 на 127.0.0.1:55439, бази notes і notes_sa
├── init.sql                  створює другу базу notes_sa
├── requirements.txt
├── django_side/
│   ├── manage.py, config/    мінімальний проєкт; DATABASE=postgres → PostgreSQL
│   ├── hello_app/models.py   моделі нотаток + Note.due_date
│   ├── hello_app/migrations/ 0001_initial, 0002_note_due_date
│   └── five_django.py        DML, DQL, TCL, DCL з журналом SQL
├── sqlalchemy_side/
│   ├── notes_app/tables.py   ті самі таблиці: Mapped, mapped_column, relationship
│   ├── alembic.ini           ★ адреса бази
│   ├── migrations/env.py     ★ target_metadata = Base.metadata
│   ├── migrations/versions/  0001_create_tables, 0002_add_note_due_date
│   └── five_sqlalchemy.py    той самий сценарій
└── expected_output/          що надрукували справжні запуски
```

## Запуск

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
docker compose -p ormcompare up -d
```

```bash
pip install -r requirements.txt
```

Django (з папки `django_side`):

**Linux / macOS:**

```bash
DATABASE=postgres PGPORT=55439 python manage.py migrate
```

**Windows** (PowerShell):

```powershell
$env:DATABASE = "postgres"; $env:PGPORT = "55439"; python manage.py migrate
```

**Linux / macOS:**

```bash
DATABASE=postgres PGPORT=55439 python five_django.py
```

**Windows** (PowerShell):

```powershell
$env:DATABASE = "postgres"; $env:PGPORT = "55439"; python five_django.py
```

SQLAlchemy (з папки `sqlalchemy_side`):

```bash
alembic upgrade head
```

```bash
python five_sqlalchemy.py
```

Прибрати базу разом з даними:

```bash
docker compose -p ormcompare down -v
```

## Що побачиш (з `expected_output/`)

**DDL.** Django називає таблиці `hello_app_note`, сам додає `id bigint … IDENTITY`, індекс на кожен зовнішній ключ і готові таблиці `auth_*` для користувачів. Зовнішні ключі в базі — **без** `ON DELETE`: каскад Django виконує в Python. SQLAlchemy створює рівно те, що описано: `notes`, `SERIAL`, `ON DELETE CASCADE` / `SET NULL` у самій базі, складений ключ у таблиці M:N.

**Міграції.** `makemigrations` порівнює класи зі станом, відтвореним з файлів міграцій, — працює навіть при вимкненій базі. `alembic revision --autogenerate` порівнює класи з **живою** базою — без неї не працює. Перейменування колонки Django уточнює питанням, а Alembic генерує `add_column` + `drop_column` (дані зникнуть) — таку міграцію правлять руками на `op.alter_column(..., new_column_name=...)`.

**DML.** Django шле `INSERT` на кожен `create()` одразу. SQLAlchemy збирає зміни й відправляє на `commit()`; два теги — одним `INSERT … VALUES (…), (…)`. Видалення нотатки: Django — три `DELETE` (теги, нагадування, нотатка), SQLAlchemy з `passive_deletes=True` — один, решту стирає база.

**DQL.** `select_related` / `prefetch_related` ↔ `joinedload` / `selectinload` — той самий план з двох запитів. Django додає `ORDER BY` з `Meta.ordering` до кожного запиту сам.

**TCL.** `atomic()` ↔ сесія: «Замовлення» й «Оплата» відкочено. Вкладений `atomic()` ↔ `begin_nested()` — обидва `SAVEPOINT`.

**DCL.** Роль `analyst_*` з одним `GRANT SELECT` читає нотатки, але видалити не може. Django-аналітик падає ще на `hello_app_note_tags` — бо каскад Django спершу чіпає залежні таблиці.

## Типи: тихі різниці

| Python | Django | SQLAlchemy за замовчуванням |
|---|---|---|
| `datetime` | `timestamp with time zone` | `TIMESTAMP WITHOUT TIME ZONE` — тому в `Base` стоїть `type_annotation_map = {datetime: DateTime(timezone=True)}` |
| `dict` | `JSONField` → `jsonb` | `JSON` → `json`; для `jsonb` — `postgresql.JSONB` |
| `str` | довжина обов'язкова | `Mapped[str]` → `VARCHAR` без довжини |

І старий стиль SQLAlchemy `name = Column(String(100))` дає колонку **з** `NULL`, а новий `name: Mapped[str] = mapped_column(String(100))` — `NOT NULL`.

## Документація

- [SQLAlchemy: Table Configuration with Declarative](https://docs.sqlalchemy.org/en/20/orm/declarative_tables.html)
- [SQLAlchemy: Basic Relationship Patterns](https://docs.sqlalchemy.org/en/20/orm/basic_relationships.html)
- [SQLAlchemy: Cascades, `passive_deletes`](https://docs.sqlalchemy.org/en/20/orm/cascades.html#using-foreign-key-on-delete-cascade-with-orm-relationships)
- [Alembic Tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html) · [Auto Generating Migrations](https://alembic.sqlalchemy.org/en/latest/autogenerate.html)
- [Django: Migrations](https://docs.djangoproject.com/en/5.2/topics/migrations/) · [Database transactions](https://docs.djangoproject.com/en/5.2/topics/db/transactions/)

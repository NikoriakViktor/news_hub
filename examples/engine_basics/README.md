# engine_basics — engine, `echo=True`, шари SQLAlchemy, `MetaData`, sync і async, `sessionmaker`

Три маленькі скрипти без FastAPI: лише engine і SQL. Кожен працює на SQLite одразу,
а з `DATABASE_URL` — на PostgreSQL.

| Файл | Що показує |
|---|---|
| `01_sync_echo.py` | `create_engine(url, echo=True)`: SQLAlchemy друкує кожен SQL, `BEGIN`, `COMMIT`/`ROLLBACK` і параметри окремо |
| `02_async_engine.py` | `create_async_engine`, `async with engine.connect()`, `await conn.execute(...)`, `asyncio.run`; що буде, якщо забути `await` |
| `03_layers.py` | шари Core на одному engine: діалект, драйвер (DBAPI), пул; той самий `select()` для SQLite і PostgreSQL |
| `04_metadata.py` | `MetaData` і `Table`: таблиця як об'єкт, `create_all`, `insert()` / `select()` без рядків SQL; пастка з ключами в списку словників |
| `05_sessionmaker.py` | `sessionmaker` і `async_sessionmaker`: фабрика сесій з налаштуваннями; пастка `with session() as session` |
| `06_column_variants.py` | варіанти колонок: 4 способи `choices` (`CHECK`, `Mapped[Enum]`, `Enum` зі значеннями, `Enum` як `VARCHAR` + `CHECK`), 5 способів `created_at`/`updated_at`, 3 записи `NULL`; що зупиняє неправильне значення |
| `07_annotated.py` | `Annotated` для колонок: `intpk`, `str200`, `created_at`, `updated_at` — один раз на проєкт; `datetime.utcnow` застарів у Python 3.12 |
| `08_results.py` | що повертає запит: `Row` проти `scalars()`, кілька колонок, `scalar`, `first`, `one`, `one_or_none`, `get`, `mappings()` |
| `09_loading.py` | N+1 і стратегії завантаження: lazy, `joinedload` на колекції (потрібен `.unique()`), `selectinload`, `joinedload` на «один»; кількість SQL |
| `10_relationships.py` | чотири види зв'язків: 1:1 (`unique=True`), N:1, 1:N, M:N (`secondary`); `back_populates`; що буде без `unique=True` |
| `11_relationship_selects.py` | SELECT для кожного виду зв'язку з Django-аналогом: `join`, `has`/`any`, через два зв'язки, `~any()`, `count` + `group_by`, обидва теги (`having`), `selectinload`; додати й прибрати тег у M:N |
| `12_repr.py` | `__repr__` в `Base` з `repr_cols_num` / `repr_cols`; чому без `relationship` (зайвий `SELECT`, `DetachedInstanceError`); `Annotated[str, 256]` + `type_annotation_map` |
| `13_back_populates.py` | `back_populates` з обох боків, без нього (`None` до commit + `SAWarning`) і `backref` |
| `14_primaryjoin.py` | фільтрований зв'язок (`primaryjoin`): з `back_populates` — `ValueError` на `append`, з `viewonly=True` — лише читання, `.and_()` у запиті |
| `15_lazy_contains_eager.py` | `lazy="select" / "selectin" / "joined" / "raise"` у моделі; `contains_eager` з фільтром і пастка з уже завантаженою колекцією (`populate_existing`) |
| `16_eager_limit.py` | `contains_eager` з лімітом на кожен записник (корельований `scalar_subquery`); що робить `order_by` батька в підзапиті; декартів добуток від `select_from`; ланцюжок `joinedload().joinedload()`. SQLite і PostgreSQL |
| `17_table_args.py` | `__table_args__`: `Index`, `CheckConstraint`, `UniqueConstraint`, словник останнім, `index=True`; DDL, `IntegrityError` для SQLite і PostgreSQL, `NULL` проходить `CHECK`, `EXPLAIN` з індексом |
| `18_dto.py` | об'єкт ORM → Pydantic DTO → JSON: `from_attributes`, `model_dump` / `model_dump_json`, вкладені DTO і цикл, N+1 і `DetachedInstanceError`, `response_model`, DTO для `Row` з агрегатом (`label`, `cast`) |
| `19_alembic_env.py` | Alembic `env.py` на справжніх запусках CLI: забутий `from models import …` → `op.drop_table`; async-адреса у звичайному `env.py` → `MissingGreenlet`; `?async_fallback=True` (2.0 — працює із застереженням, 2.1 — ні); `alembic init -t async`; синхронна адреса; `%` у паролі та `set_main_option` |
| `expected_output/` | справжні виводи на SQLite і PostgreSQL 16 |

```text
SQLAlchemy ORM        Session, класи-моделі                 (розділ 10)
─────────────────────────────────────────────────────────────────────
SQLAlchemy Core       Schema/Types       Table, Column, String
                      SQL Expression     select(), text()
                      Engine             create_engine(url)
                        ├─ Pool          QueuePool: тримає з'єднання
                        └─ Dialect       sqlite / postgresql: як писати SQL
─────────────────────────────────────────────────────────────────────
DBAPI (драйвер)       sqlite3 · psycopg · aiosqlite · asyncpg
```

## Запуск

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
pip install -r requirements.txt
python 01_sync_echo.py
python 02_async_engine.py
python 03_layers.py
python 04_metadata.py
python 05_sessionmaker.py
python 06_column_variants.py
python 07_annotated.py
python 08_results.py
python 09_loading.py
python 10_relationships.py
python 11_relationship_selects.py
python 12_repr.py
python 13_back_populates.py
python 14_primaryjoin.py
python 15_lazy_contains_eager.py
python 16_eager_limit.py
python 17_table_args.py
python 18_dto.py
python 19_alembic_env.py
```

PostgreSQL (тимчасовий контейнер):

**Linux / macOS:**

```bash
docker run -d --rm --name engine-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=notes -p 127.0.0.1:55440:5432 postgres:16-alpine
DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55440/notes python 01_sync_echo.py
DATABASE_URL=postgresql+asyncpg://postgres:postgres@127.0.0.1:55440/notes python 02_async_engine.py
DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55440/notes python 03_layers.py
DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55440/notes python 06_column_variants.py
DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55440/notes python 19_alembic_env.py   # async-адресу скрипт складе сам: +asyncpg
docker stop engine-pg
```

**Windows** (PowerShell):

```powershell
docker run -d --rm --name engine-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=notes -p 127.0.0.1:55440:5432 postgres:16-alpine
$env:DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:55440/notes"; python 01_sync_echo.py
$env:DATABASE_URL = "postgresql+asyncpg://postgres:postgres@127.0.0.1:55440/notes"; python 02_async_engine.py
$env:DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:55440/notes"; python 03_layers.py
$env:DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:55440/notes"; python 06_column_variants.py
$env:DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:55440/notes"; python 19_alembic_env.py   # async-адресу скрипт складе сам: +asyncpg
docker stop engine-pg
```


## Що помітити

- Після блоку `with engine.connect()` без `commit()` у журналі — `ROLLBACK`: з'єднання завжди в транзакції.
- Параметри йдуть окремо від SQL: `(?)` + `('Купити молоко',)` у SQLite, `%(title)s` + `{'title': ...}` у PostgreSQL.
- PostgreSQL на першому з'єднанні виконує три службові запити (`select pg_catalog.version()` …) — так діалект дізнається версію сервера.
- Sync і async дають той самий SQL; різниця — у драйвері (`psycopg` / `asyncpg`) і в `await`.
- `create_all` спершу перевіряє, чи є таблиця (`PRAGMA table_info`), і лише тоді пише `CREATE TABLE`.
- У `insert(table)` зі списком словників колонки беруться з першого словника: тримай однакові ключі.
- `Mapped[Enum]` за замовчуванням зберігає **ім'я** члена (`'DAILY'`), а не значення; у SQLite це просто `VARCHAR` без перевірки.
- Alembic autogenerate не бачить ні нового значення `Enum`, ні зміненого `CHECK` — міграцію пишуть руками.
- `TIMEZONE('utc', now())` є лише в PostgreSQL; `now()` у PostgreSQL — час початку транзакції.
- Alembic: звичайний `env.py` (від `alembic init`) створює **синхронний** engine. З async-адресою (`+asyncpg`, `+aiosqlite`) — `MissingGreenlet`. Міграціям async не потрібен: дай їм синхронну адресу тієї ж бази або візьми `alembic init -t async`.
- Без `await` `conn.execute(...)` повертає корутину, а не результат: `AttributeError: 'coroutine' object has no attribute 'first'`.

Документація: [Engine Configuration](https://docs.sqlalchemy.org/en/20/core/engines.html),
[Configuring Logging (`echo`)](https://docs.sqlalchemy.org/en/20/core/engines.html#configuring-logging),
[Asynchronous I/O](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html),
[Connection Pooling](https://docs.sqlalchemy.org/en/20/core/pooling.html).

# engine_basics — SQLAlchemy усередині FastAPI: engine, сесія, моделі, зв'язки, DTO, міграції

Дмитро будує API нотаток для своєї сім'ї: мама Олена веде записники «Робота» і «Дім», друг Тарас ставить питання і
просить нові можливості. У маршруті книги [«Zero to Hero: нотатки»](https://nikoriak.dev/news_hub/notes_tutorial/)
цей API переходить зі словника в пам'яті на базу даних. Головний код маршруту лежить у
[`examples/notes_api`](../notes_api) (`db_01…db_04`), а ця папка — **лабораторія** до розділів 9–11+: кожна тема
SQLAlchemy винесена в окремий скрипт, щоб її можна було запустити і побачити справжній SQL.

| Розділ книги | Скрипти |
|---|---|
| [9. SQLAlchemy: перекладач](https://nikoriak.dev/news_hub/notes_tutorial/09_engine/) | `01_sync_echo.py`, `02_async_engine.py`, `03_layers.py`, `04_metadata.py` |
| [10. ORM: клас = таблиця](https://nikoriak.dev/news_hub/notes_tutorial/10_orm/) | `05_sessionmaker.py`, `08_results.py` |
| [11. Міграції Alembic](https://nikoriak.dev/news_hub/notes_tutorial/11_migrations/) | `19_alembic_env.py` |
| [11+. Увесь проєкт: Django ORM і SQLAlchemy](https://nikoriak.dev/news_hub/notes_tutorial/11b_whole_project/) | `06`, `07`, `09`–`18` |

19 скриптів, у кожному — маленький FastAPI-застосунок на таблицях нотаток Дмитра (`Notebook`, `Note`, `Tag`, `User`, `UserProfile`…). Одна тема — один файл: engine, `echo=True`, сесія на запит, `Enum`, N+1, зв'язки, `response_model`, Alembic. Сервер запускати не треба. Скрипт сам надсилає запити своєму застосунку через `TestClient` і друкує для кожного запиту три речі: **запит → SQL, який пішов у базу → відповідь**. На початку кожного скрипта — коротка історія: яке питання Тараса чи яку проблему Дмитра він розв'язує.

Ось справжній вивід `09_loading.py` (SQLite). `──►` — запит прийшов у FastAPI. Рядки `SQL` — журнал `echo=True`: що пішло в базу і з якими параметрами. `◄──` — статус і скільки SQL коштував цей HTTP-запит. Під ним — JSON, який отримав клієнт:

```text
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

Один SELECT записників і ще по одному на кожен записник — це N+1. Ліки — у тому ж файлі: `selectinload` дає 2 SQL на будь-яку кількість записників.

Будова в усіх файлах однакова, як у `db_02_engine_text`…`db_04_alembic` з [`examples/notes_api`](../notes_api):

- **engine** створюється один раз, на рівні модуля;
- **lifespan** створює таблиці й перші дані (`create_all`), а під час зупинки прибирає їх і закриває пул;
- **залежність** `get_session` (`yield`) дає кожному запиту нову сесію: `Depends(get_session)` — `Session`, для async-тем — `AsyncSession`;
- **ендпоінт** виконує саме той запит, про який тема;
- **`response_model`** (Pydantic) перетворює результат на JSON.

Помилки, які показує тема (`MissingGreenlet`, `DetachedInstanceError`, `IntegrityError`, `LookupError`…), — справжні помилки всередині ендпоінтів. Застосунок відповідає на них так, як відповів би живий сервер: 500, або 404 / 409 / 422, якщо ендпоінт їх обробляє. У «консоль сервера» друкується рядок `помилка в ендпоінті: …`.

Кожен скрипт працює на SQLite одразу, а з `DATABASE_URL` — на PostgreSQL. Друк запитів, SQL і відповідей робить допоміжний [`http_trace.py`](http_trace.py), як `request_log.py` у [`db_02_engine_text`](../notes_api/db_02_engine_text). Розуміти його не треба.

| Файл | Що показує | у FastAPI |
|---|---|---|
| `01_sync_echo.py` | `create_engine(url, echo=True)`: кожен SQL, параметри окремо, `BEGIN`, `COMMIT`/`ROLLBACK`. GET без `commit()` закінчується `ROLLBACK`, POST з `commit()` — `COMMIT`. PostgreSQL на першому з'єднанні робить три службові запити | engine на рівні модуля; lifespan; залежність `get_connection` |
| `02_async_engine.py` | `create_async_engine`, `AsyncSession`, `await session.execute(...)`, `await engine.dispose()`. Без `await` ендпоінт отримує корутину і падає: `AttributeError: 'coroutine' object has no attribute 'first'` → 500 | `async def` ендпоінт; async-залежність; async lifespan |
| `03_layers.py` | шари Core на engine застосунку: діалект, драйвер (DBAPI), пул. Той самий `select().ilike()` для SQLite і PostgreSQL. Пастка: SQLite в пам'яті з пулом за замовчуванням дає def-ендпоінту `no such table` | ендпоінт-діагностика `/engine`; ендпоінт пошуку; lifespan |
| `04_metadata.py` | `MetaData` і `Table`: `create_all` у lifespan, `insert()` / `select()` в ендпоінтах. Пастка: у `insert()` зі списком словників колонки беруться з першого словника, і з `model_dump(exclude_unset=True)` `done=True` губиться | lifespan (`create_all`); POST `/notes/bulk`; GET з фільтром |
| `05_sessionmaker.py` | `sessionmaker` і `async_sessionmaker` — фабрика для `get_session`. `expire_on_commit=True` додає зайвий SELECT після `commit()`. Пастка `with session() as session`: `TypeError` або `UnboundLocalError` на кожному запиті | залежність `get_session` / `get_async_session` |
| `06_column_variants.py` | 4 способи `choices` (`CHECK`, `Mapped[Enum]`, `Enum` зі значеннями, `Enum` як `VARCHAR` + `CHECK`), 5 способів `created_at`/`updated_at`, 3 записи `NULL`. Хто зупиняє `'yearly'`: Pydantic (422, `INSERT` не відправлено), база (`IntegrityError` / `DataError` → 422) або ніхто (SQLite), і тоді GET падає з `LookupError`. `now()` у PostgreSQL — час початку транзакції. Alembic autogenerate не бачить `MONTHLY` у `Enum` і `'monthly'` у `CHECK` | схема POST (Pydantic); обробник `IntegrityError` / `DataError`; JSON з часом |
| `07_annotated.py` | `Annotated` для колонок: `intpk`, `str200`, `created_at`, `updated_at` описано один раз на проєкт. PATCH оновлює `updated_at` через `onupdate`. `datetime.utcnow` застарів у Python 3.12 і дає в JSON час без поясу | моделі + `response_model`; POST / PATCH |
| `08_results.py` | що повертає запит і що з цього може віддати ендпоінт: `Row` проти `scalars()`, кілька колонок, `scalar`, `first`, `one`, `one_or_none` / `get` → 404, `mappings()`, identity map | `response_model`; 404 через `HTTPException`; 500 від `NoResultFound` / `MultipleResultsFound` |
| `09_loading.py` | N+1 у списковому ендпоінті і стратегії завантаження: lazy, `joinedload` на колекції (потрібен `.unique()`), `selectinload`, `joinedload` на «один». Кількість SQL на один HTTP-запит | ендпоінти-списки з `response_model` (серіалізація звертається до зв'язків) |
| `10_relationships.py` | чотири види зв'язків: 1:1 (`unique=True`), N:1, 1:N, M:N (`secondary`). `back_populates` до commit. Другий профіль → 409. Без `unique=True` база приймає два профілі (`SAWarning`) | вкладені `response_model`; POST; обробник `IntegrityError` → 409 |
| `11_relationship_selects.py` | ендпоінт на кожен фільтр через зв'язок, з Django-аналогом: `join`, `has` / `any`, через два зв'язки, `~any()`, `count` + `group_by`, обидва теги (`having`), `selectinload`. Перенести тег між нотатками в M:N | GET-ендпоінти з query-параметрами; POST `/tags/move` |
| `12_repr.py` | `__repr__` у `Base` з `repr_cols_num` / `repr_cols` — для рядків логу. `repr` зі зв'язком робить зайвий `SELECT`, а після закриття сесії дає `DetachedInstanceError` → 500. `Annotated[str, 256]` + `type_annotation_map` | лог в ендпоінті; допоміжна функція з власною сесією |
| `13_back_populates.py` | `back_populates` з обох боків, без нього (`None` у відповіді до commit + `SAWarning`) і `backref` | POST `/notebooks/{id}/notes`: відповідь будується до commit |
| `14_primaryjoin.py` | фільтрований зв'язок `pinned_notes` (`primaryjoin`). З `back_populates` POST падає з `ValueError` → 500. З `viewonly=True` POST повертає 201, а в базі нічого. Ще варіант: `.and_()` у запиті | GET / POST `/notebooks/{id}/pinned` |
| `15_lazy_contains_eager.py` | `lazy="select" / "selectin" / "joined" / "raise"` у моделі під тим самим ендпоінтом. `contains_eager` з фільтром і пастка з уже завантаженою колекцією (`populate_existing`). Async: лінивий SELECT під час серіалізації → `MissingGreenlet`, `lazy="raise"` → зрозуміла помилка | `response_model`; sync і async застосунок |
| `16_eager_limit.py` | `GET /notebooks/last-notes?limit=2`: `contains_eager` з лімітом на кожен записник (корельований `scalar_subquery`). Що робить `order_by` батька в підзапиті. Декартів добуток від `select_from`. Ланцюжок `joinedload().joinedload()`. SQLite і PostgreSQL | ендпоінти-списки; `Query(ge=1, le=10)` |
| `17_table_args.py` | `__table_args__`: `Index`, `CheckConstraint`, `UniqueConstraint`, словник останнім, `index=True`. DDL. POST: `CHECK` → 422, `UNIQUE` → 409, `NULL` проходить `CHECK`. `EXPLAIN` з індексом | POST `/notes`; обробник `IntegrityError`; `/debug/explain` |
| `18_dto.py` | об'єкт ORM → Pydantic DTO → JSON: `json.dumps` не вміє, `from_attributes`, `model_dump` / `model_dump_json`, `response_model_include`, `TypeAdapter`, вкладені DTO і цикл, N+1 і `DetachedInstanceError` під час серіалізації, схема в OpenAPI, DTO для `Row` з агрегатом (`label`, `cast`) | `response_model`; `response_model_include`; `/openapi.json` |
| `19_alembic_env.py` | Alembic `env.py` на справжніх запусках CLI, поруч — застосунок `main.py` з тими самими `Base` і моделями. Забутий `from models import …` → `op.drop_table` → GET `/notes` 500. Async-адреса у звичайному `env.py` → `MissingGreenlet`. `?async_fallback=True` (2.0 — працює із застереженням, 2.1 — ні). `alembic init -t async`. Синхронна адреса. `%` у паролі та `set_main_option` | поза запитом: міграції перед стартом; застосунок перевіряє результат |
| `http_trace.py` | допоміжний: друкує запит → SQL (журнал `echo=True` без дати) → статус, кількість SQL, JSON; помилку в ендпоінті перетворює на 500 | — |
| `expected_output/` | справжні виводи кожного скрипта на SQLite (`*_sqlite.txt`) і PostgreSQL 16 (`*_pg.txt`) | — |

```text
FastAPI               ендпоінт, Depends(get_session), response_model
─────────────────────────────────────────────────────────────────────
SQLAlchemy ORM        Session, класи-моделі                 (розділ 10)
─────────────────────────────────────────────────────────────────────
SQLAlchemy Core       Schema/Types       Table, Column, String
                      SQL Expression     select(), text()
                      Engine             create_engine(url)
                        ├─ Pool          QueuePool: тримає з'єднання між запитами
                        └─ Dialect       sqlite / postgresql: як писати SQL
─────────────────────────────────────────────────────────────────────
DBAPI (драйвер)       sqlite3 · psycopg · aiosqlite · asyncpg
```

## Запуск

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

Скрипти запускай з цієї папки: вони імпортують `http_trace.py`, що лежить поруч.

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

PostgreSQL (тимчасовий контейнер). Кожен скрипт бере ту саму адресу з `+psycopg`. Async-адресу (`+asyncpg`) скрипти 02, 05, 15 і 19 складають самі. Таблиці кожен скрипт створює під час старту і прибирає наприкінці. Дай йому порожню навчальну базу, а не базу свого проєкту.

**Linux / macOS:**

```bash
docker run -d --rm --name engine-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=notes -p 127.0.0.1:55439:5432 postgres:16-alpine
export DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes
python 01_sync_echo.py
python 06_column_variants.py
python 19_alembic_env.py
docker stop engine-pg
```

**Windows** (PowerShell):

```powershell
docker run -d --rm --name engine-pg -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=notes -p 127.0.0.1:55439:5432 postgres:16-alpine
$env:DATABASE_URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes"
python 01_sync_echo.py
python 06_column_variants.py
python 19_alembic_env.py
docker stop engine-pg
```

Будь-який інший скрипт запускається так само. Щоб повернутися до SQLite, прибери змінну: `unset DATABASE_URL` (PowerShell: `Remove-Item Env:DATABASE_URL`).

Виводи в `expected_output/` знято з SQLAlchemy 2.1, FastAPI 0.168, Python 3.12, PostgreSQL 16 — з тим самим контейнером і `DATABASE_URL`, що вище (порт 55439, база `notes`; пароль у виводі `03_layers.py` прихований: `***`). Від запуску до запуску змінюються лише час (`[generated in 0.00012s]`, `created_at`), номери ревізій Alembic, адреси в пам'яті (`0x…`) і порядок двох таблиць у тексті `SAWarning` про декартів добуток (`16_eager_limit.py` на PostgreSQL). `alembic_env_pg_sqlalchemy20.txt` — той самий `19_alembic_env.py` на SQLAlchemy 2.0.

## Що помітити

- Кожен HTTP-запит — своя транзакція: GET без `commit()` закінчується `ROLLBACK`, POST з `commit()` — `COMMIT`. Наступний запит отримує нову сесію, тому `get()` знову йде в базу (`08_results.py`).
- Параметри йдуть окремо від SQL: `(?)` + `('Купити молоко',)` у SQLite, `%(title)s` + `{'title': ...}` у PostgreSQL.
- PostgreSQL на першому з'єднанні виконує три службові запити (`select pg_catalog.version()` …). Так діалект дізнається версію сервера.
- `lower()` у SQLite знає лише латиницю: той самий `ilike("%молоко%")` у SQLite не знаходить «Молоко для кави», а в PostgreSQL знаходить (`03_layers.py`).
- SQLite в пам'яті у FastAPI потребує `StaticPool`. Інакше def-ендпоінт (він виконується в іншому потоці) бачить порожню базу: `no such table`.
- Sync і async дають той самий SQL. Різниця — у драйвері (`psycopg` / `asyncpg`) і в `await`.
- `create_all` спершу перевіряє, чи є таблиця (`PRAGMA table_info` / `pg_catalog`), і лише тоді пише `CREATE TABLE`.
- У `insert(table)` зі списком словників колонки беруться з першого словника: тримай однакові ключі (`model_dump()`, а не `exclude_unset=True`).
- `expire_on_commit=True` (за замовчуванням у `Session(engine)`) після `commit()` перечитує об'єкт окремим SELECT, коли `response_model` читає його поля. У `sessionmaker` для FastAPI — `expire_on_commit=False`.
- `Mapped[Enum]` за замовчуванням зберігає **ім'я** члена (`'DAILY'`), а не значення. У SQLite це просто `VARCHAR` без перевірки, тож поганий рядок проходить у базу, і падає вже читання.
- Три шари захисту від поганого значення: схема Pydantic (422 до SQL), обмеження в базі (`IntegrityError` → 409 / 422), а без них — 500 на читанні.
- Серіалізація `response_model` звертається до зв'язків, і саме там народжується N+1 (`09`, `18`), `MissingGreenlet` в async (`15`) і `DetachedInstanceError`, якщо сесію закрито раніше (`12`, `18`).
- Alembic autogenerate не бачить ні нового значення `Enum`, ні зміненого `CHECK` — міграцію пишуть руками.
- `TIMEZONE('utc', now())` є лише в PostgreSQL. `now()` у PostgreSQL — час початку транзакції.
- `CAST(avg(...) AS INTEGER)`: PostgreSQL округлює (2.5 → 3), SQLite відкидає дробову частину (2.5 → 2) (`18_dto.py`).
- Alembic працює поза запитами, але `target_metadata = Base.metadata` — той самий `Base`, що в застосунку. Таблиця потрапляє туди лише після `from models import …`. Звичайний `env.py` (від `alembic init`) синхронний, і з async-адресою (`+asyncpg`, `+aiosqlite`) дає `MissingGreenlet`. Міграціям async не потрібен: дай їм синхронну адресу тієї ж бази або візьми `alembic init -t async`.

Документація: [FastAPI — SQL Databases](https://fastapi.tiangolo.com/tutorial/sql-databases/),
[Engine Configuration](https://docs.sqlalchemy.org/en/20/core/engines.html),
[Configuring Logging (`echo`)](https://docs.sqlalchemy.org/en/20/core/engines.html#configuring-logging),
[Session Basics](https://docs.sqlalchemy.org/en/20/orm/session_basics.html),
[Relationship Loading Techniques](https://docs.sqlalchemy.org/en/20/orm/queryguide/relationships.html),
[Asynchronous I/O](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html),
[Connection Pooling](https://docs.sqlalchemy.org/en/20/core/pooling.html),
[Alembic tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html).

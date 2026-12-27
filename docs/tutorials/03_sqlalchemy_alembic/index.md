---
title: "FastAPI і PostgreSQL: як додати базу даних у проєкт"
description: "Як під'єднати PostgreSQL до FastAPI через SQLAlchemy: engine, сесія, репозиторій, CRUD і міграції Alembic. Крок 3 агрегатора новин, від словника до бази."
---

# FastAPI і PostgreSQL: як додати базу даних у проєкт

**Коротко.** Дані в пам'яті зникають разом із процесом, тому їх переносять у базу. У FastAPI для PostgreSQL візьми SQLAlchemy з драйвером `asyncpg`: один `engine` на застосунок і одна сесія на запит. SQL тримай в окремому класі-репозиторії, а зміни таблиць роби міграціями Alembic.

> **Код кроку:** [`steps/03_sqlalchemy_alembic`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/03_sqlalchemy_alembic).
>
> **Передумови:** [Крок 1. Перший API на FastAPI](../01_fastapi_basics/index.md) — є FastAPI-застосунок і сховище `NewsStore` через `Depends`.

> **Що ти винесеш з цього кроку.** Ти переселиш новини з пам'яті процесу в базу даних. Ти зрозумієш, що таке engine, сесія і транзакція, навіщо репозиторій і чому COMMIT має статися до відповіді клієнту. Ти додаси повний CRUD окремої новини і навчишся змінювати схему бази міграціями, не втрачаючи даних.
>
> **Як читати.** У кожному розділі є питання «Подумай». Спершу дай відповідь сам, хоч навмання, і лише потім розгорни підказку.

## Де ми зараз { #where }

Після кроку 2 агрегатор — HTTP-сервіс з перевіреними даними. `POST /api/scrape` збирає новини, `GET /api/news` віддає їх з фільтрами, `/docs` описує API. Ендпоінти отримують сховище через `Depends(get_store)` і не знають, як воно влаштоване.

А влаштоване воно просто: `NewsStore` — це словник `url → NewsItem` у пам'яті процесу uvicorn.

## Історія: новини, які зникають { #problem }

Уночі Дмитро знову бачить той самий заголовок: на одному сайті, у двох каналах, у переказі ще в двох. П'ять разів одна новина, і щоразу серце стискається, наче це щось нове. Від фільтра він хоче простого: одна новина — один раз.

У News Hub є дрібна версія цієї біди. Одна новина rbc.ua стоїть і на головній, і в загальній стрічці, і в розділі, а кожен повторний збір приносить її знову. Відрізнити «ту саму» від «нової» можна за `url`: адреса новини не змінюється, скільки б разів її не зібрали. (Ту саму подію на різних сайтах з різними адресами `url` не впізнає — це чесна межа цього прийому.) Але спершу виявляється, що сховище не тримає навіть того, що вже зібрало.

Проведемо два досліди з кодом кроку 2. Спершу запустимо **два** процеси uvicorn, на портах 8031 і 8032. Так буває на сервері: щоб витримати більше запитів, запускають кілька копій застосунку. Їх називають **воркерами**. Зберемо знімок новин через перший процес і спитаємо кількість новин в обох.

??? question "Подумай: перший процес зберіг 168 новин. Скільки новин покаже другий?"
    Запуск кроку 2:

    ```text
    8031 POST /api/scrape: {'news_saved': 168, 'news_total': 168}
    8031 GET /api/news/count: {'count': 168}
    8032 GET /api/news/count: {'count': 0}
    ```

    Нуль. Кожен процес має **власну пам'ять**, а отже власний словник `NewsStore`. Другий процес про новини першого нічого не знає. Клієнт, чий запит потрапив на «не той» воркер, бачить порожню стрічку.

Другий дослід: зупинимо перший процес (`Ctrl+C`) і запустимо його знову.

??? question "Подумай: що поверне `GET /api/news/count` після перезапуску?"
    ```text
    8031 GET /api/news/count: {'count': 0}
    ```

    Словник жив у пам'яті процесу. Процес завершився, пам'ять звільнилась, новин немає. Так стається при кожному перезапуску: оновлення коду, `--reload`, падіння сервера.

Є ще дві проблеми. Дослід їх не показує, але ти помітиш їх, щойно API почне рости:

- **унікальність `url` тримає лише наш код.** Будь-яка інша програма, що пише дані, про це правило не знає;
- **немає окремої новини.** Знайти, змінити чи видалити одну новину API не вміє: у неї немає ідентифікатора.

Наприкінці кроку ти повториш обидва досліди й побачиш інший результат. Розгадка — [у розділі про CRUD](crud.md#persistence).

## Ідея: дошка в кімнаті і спільний архів { #idea }

Уяви редакцію. Поки що кожен журналіст записує новини **крейдою на дошці у своїй кімнаті**. Колега із сусідньої кімнати цієї дошки не бачить. А ввечері прибиральниця дошку витирає.

??? question "Подумай: що має змінитися в редакції, щоб записи бачили всі і щоб вони переживали ніч?"
    Потрібен **спільний архів** поза кімнатами:

    1. Архів стоїть окремо, тож записи не зникають, коли журналіст іде додому. Це **база даних**: окрема програма (PostgreSQL) або файл (SQLite).
    2. До архіву ходять усі журналісти. Це кілька процесів з тим самим `DATABASE_URL`.
    3. В архіві є **архіваріус**, який сам стежить за правилами: «картку з таким `url` уже заведено». Це обмеження бази `UNIQUE` і `NOT NULL`.
    4. Кожна картка має **номер**. Це `id`, за яким можна знайти, змінити чи видалити одну новину.
    5. Якщо змінюється сама форма картки (з'являється нове поле), архів не викидають. Картки переписують за інструкцією. Це **міграції**.

Отже, потрібна **база даних**: дані живуть поза процесом, правила (`UNIQUE`, `NOT NULL`) перевіряє сама база, кожен рядок має `id`. І ще потрібен спосіб змінювати схему бази разом із кодом, не втрачаючи вже зібраних новин.

Звідси й план кроку. Підключитися до архіву. Навчити код говорити з ним. Ходити до нього раз на запит. Працювати з окремими картками. Змінювати форму карток інструкціями.

## Що додаємо { #what }

| Що | Де | Розділ |
|---|---|---|
| engine, фабрика сесій, таблиця `news` як клас `NewsRow` | `news_hub/db.py`, `tables.py` | [SQLAlchemy: створити таблицю й підключити PostgreSQL](engine_and_table.md) |
| `NewsRepository` — той самий контракт, що `NewsStore`, але SQL | `news_hub/repository.py` | [FastAPI repository: SQL в одному класі та upsert](repository.md) |
| `get_db`: одна сесія й транзакція на запит, COMMIT до відповіді | `news_hub/db.py`, `api.py` | [FastAPI get_db: сесія SQLAlchemy на кожен запит](session_per_request.md) |
| залежності `SessionDep` → `RepoDep` → `RowDep`, `Query`, тіло: що отримує ендпоінт | `news_hub/api.py` | [Annotated і Depends](endpoint_inputs.md) |
| `POST /api/news`, `GET/PATCH/DELETE /api/news/{news_id}`, пошук; `201/404/409/204` | `news_hub/api.py` | [CRUD у FastAPI і SQLAlchemy: коди 201, 404 і 409](crud.md) |
| міграції схеми, PostgreSQL у Docker | `migrations/`, `alembic.ini`, `docker-compose.yml` | [Alembic міграції: upgrade, downgrade і PostgreSQL](alembic.md) |

## Архітектура: було → стало { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["крок 2: у пам'яті процесу"]
        direction LR
        A0["api.py"] -- "Depends" --> S0["NewsStore<br>dict url → NewsItem"]
        S0 --> L0["зникає при<br>перезапуску"]
    end
    subgraph NEW ["крок 3: база даних"]
        direction LR
        A1["api.py<br>CRUD, 201/404/409/204"] -- "Depends" --> R1["NewsRepository<br>увесь SQL"]
        A1 -- "Depends, scope=function" --> G1["get_db<br>сесія й транзакція"]
        R1 --> G1
        G1 --> DB[("PostgreSQL<br>або SQLite")]
        M1["Alembic<br>migrations/"] --> DB
        T1["tables.py<br>NewsRow"] -.-> R1
        T1 -.-> M1
    end
    subgraph NEXT ["далі"]
        direction LR
        N1["крок 4: кеш Redis<br>перед репозиторієм"] ~~~ N2["крок 5: тести API<br>на тестовій базі"] ~~~ N3["крок 7: стовпці LLM<br>міграція 0002"]
    end
    OLD --> NEW --> NEXT

    class A0,S0 step
    class L0 error
    class A1,R1,T1 step
    class G1 warning
    class DB,M1 success
    class N1,N2,N3 success
```

Кожен блок нової схеми має одну роботу. `api.py` приймає HTTP. `NewsRepository` пише SQL. `get_db` відкриває й закриває транзакцію. Alembic створює і змінює таблиці.

??? question "Подумай: ендпоінти кроку 3 не знають, PostgreSQL під ними чи SQLite. Хто ж тоді знає, і як у цьому переконатися?"
    Знає лише **репозиторій** — єдине місце з SQL. А переконують у цьому тести: ті самі 32 тести проходять на обох базах. Базу для тестів вибирає змінна `TEST_DATABASE_URL`.

Чотири думки, на яких тримається крок:

- **Репозиторій — єдине місце з SQL.** Ендпоінти не знають, PostgreSQL під ними чи SQLite. Ті самі 32 тести проходять на обох базах (`TEST_DATABASE_URL`).
- **Транзакція = запит.** `get_db` відкриває сесію, ендпоінт працює, а COMMIT стається до відповіді (`scope="function"`). Той самий принцип для кількох репозиторіїв називають Unit of Work — [Частина V](../../05_databases/README.md).
- **Правила даних — у базі.** `UNIQUE (url)` тримає і API, і міграції, і будь-яку іншу програму, що пише в `news`. Код лише перетворює порушення на зрозумілий `409`.
- **Схема — у git.** `tables.py` описує, якою таблиця має бути. `migrations/` описує, як до цього дійти з будь-якої попередньої версії.

## Порядок читання { #reading-order }

1. [SQLAlchemy: створити таблицю й підключити PostgreSQL](engine_and_table.md) — підключення до бази й таблиця як клас.
2. [FastAPI repository: SQL в одному класі та upsert](repository.md) — ті самі методи, але SQL; `ON CONFLICT` і дірки в `id`.
3. [FastAPI get_db: сесія SQLAlchemy на кожен запит](session_per_request.md) — `get_db`, `flush`, `scope="function"`.
4. [Annotated і Depends](endpoint_inputs.md) — шлях, `Query`, тіло, `Depends` і `Annotated`; шлях одного запиту від тексту до JSON.
5. [CRUD у FastAPI і SQLAlchemy: коди 201, 404 і 409](crud.md) — `201`, `404`, `409`, `204`, `PATCH` лише переданих полів.
6. [Alembic міграції: upgrade, downgrade і PostgreSQL](alembic.md) — схема бази як код.
7. [Контрольна точка](checkpoint.md) — тести, практика, самоперевірка.

Теорія до кроку — [Частина V. Бази даних: SQLAlchemy async і Alembic](../../05_databases/README.md) і [Залежності: коли виконується код після `yield`](../../03_fastapi_core/dependencies_lifecycle.md#yield-timing).

## Запуск { #run }

З папки кроку `steps/03_sqlalchemy_alembic`:

```bash
pip install -r requirements.txt
pytest -q                           # 32 passed (SQLite у пам'яті)
mypy --strict news_hub              # Success: no issues found in 9 source files

# база: без DATABASE_URL — файл news_hub.db (SQLite) поруч із проєктом; з PostgreSQL:
docker compose up -d db
export DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub   # Windows: set DATABASE_URL=...

alembic upgrade head                # створити / оновити таблиці
fastapi dev                          # → http://127.0.0.1:8000/docs
```

Ті самі тести на PostgreSQL (базу `news_hub_test` створи заздалегідь):

```bash
TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test pytest -q   # 32 passed
```

- `/docs`: спершу `POST /api/scrape` з `{"source": "snapshot"}`, потім `GET /api/news`;
- Postman: Import → `postman/news_hub.postman_collection.json` → Run collection;
- без Postman: `npx newman run postman/news_hub.postman_collection.json`.

??? question "Подумай: що буде, якщо пропустити `alembic upgrade head` і одразу запустити uvicorn?"
    `lifespan` у кроці 3 таблиць **не створює** — це робота міграцій. Сервер стартує, і `/health` відповідає. Але `GET /api/news` повертає `500`, а в журналі uvicorn — `sqlite3.OperationalError: no such table: news`.

!!! warning "Спершу `alembic upgrade head`"
    `lifespan` у кроці 3 таблиць **не створює** — це робота міграцій. Без `alembic upgrade head` сервер стартує і `/health` відповідає, але `GET /api/news` повертає `500`, а в журналі uvicorn — `sqlite3.OperationalError: no such table: news`. Запускай `alembic upgrade head` з тим самим `DATABASE_URL`, що й сервер.

## Файли кроку { #files }

Тепер те саме, але по файлах: що з'являється, що змінюється, що зникає.

| Файл | Що в ньому | Новий? |
|---|---|---|
| [`news_hub/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/db.py) | `DATABASE_URL`, `make_engine`, `SessionFactory`, `Base`, `get_db` | новий |
| [`news_hub/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/tables.py) | `NewsRow` — таблиця `news` (SQLAlchemy 2.0) | новий |
| [`news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/repository.py) | `BaseRepository`, `NewsRepository`: `add_many`, `create`, `find`, `search`, `stats`, `clear` | новий |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py) | `SessionDep`, `RepoDep`, `RowDep`, `NewsOut`, `NewsCreate`, `NewsPatch`; 11 операцій | змінено |
| `news_hub/store.py` | `NewsStore` з кроку 2 | видалено |
| [`migrations/versions/0001_news_table.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/migrations/versions/0001_news_table.py) | перша міграція: таблиця `news` і три індекси | новий |
| [`migrations/env.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/migrations/env.py), [`alembic.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/alembic.ini) | async-міграції; адреса бази — з `news_hub.db` | новий |
| [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/docker-compose.yml) | PostgreSQL 16 для розробки | новий |
| [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/conftest.py) | фікстура `client`: окремий engine і порожні таблиці на кожен тест | новий |
| [`tests/test_crud.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/test_crud.py) | 9 тестів CRUD | новий |
| [`tests/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/test_api.py) | 11 тестів API; фікстура переїхала в `conftest.py` | змінено |
| [`postman/news_hub.postman_collection.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/postman/news_hub.postman_collection.json) | 13 запитів (було 7): додано CRUD | змінено |
| [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/requirements.txt) | `sqlalchemy[asyncio]>=2.1.10`, `asyncpg`, `aiosqlite`, `alembic` | змінено |
| `news_hub/models.py`, `parser.py`, `snapshot.py`, `scraper.py` | з кроків 1–2 | без змін |

Структура після кроку:

```text
news_hub/
├── news_hub/
│   ├── parser.py     ← parse_rbc_news + типи: HTML → list[RawNews]
│   ├── models.py     ← NewsItem (Pydantic), validate_news: RawNews → перевірені / відхилені
│   ├── snapshot.py   ← знімок стрічки: data/rbc_news_snapshot.json → list[RawNews]
│   ├── scraper.py    ← крок 2: сторінки rbc.ua через aiohttp — разом (gather) або по черзі
│   ├── db.py         ← крок 3: engine, сесії, get_db (сесія й транзакція на запит)
│   ├── tables.py     ← крок 3: NewsRow — таблиця news (SQLAlchemy 2.0)
│   ├── repository.py ← крок 3: NewsRepository — увесь SQL; замінив NewsStore з кроку 2
│   └── api.py        ← FastAPI: /api/news (+ CRUD /api/news/{id}), /stats, POST /api/scrape
├── data/rbc_news_snapshot.json   ← 168 новин, зібраних parse_rbc_news
├── migrations/       ← крок 3: Alembic — версії схеми бази (0001: таблиця news)
├── alembic.ini
├── docker-compose.yml ← крок 3: PostgreSQL 16 для розробки
├── postman/news_hub.postman_collection.json   ← 13 запитів з перевірками
├── examples/         ← before_dict.py / after_typed.py — що бачить mypy
└── tests/            ← pytest: моделі, парсер, знімок, API і CRUD (TestClient; SQLite або PostgreSQL)
```

## Порівняння з кроком 2 { #diff }

```bash
git diff --no-index --stat steps/02_typing_pydantic steps/03_sqlalchemy_alembic
git diff --no-index steps/02_typing_pydantic/news_hub steps/03_sqlalchemy_alembic/news_hub
```

Досліди з історії запускали на коді кроку 2: два процеси `uvicorn news_hub.api:app --port 8031` і `--port 8032` (FastAPI 0.166, uvicorn 0.56).

## Підсумок { #summary }

1. Дані в пам'яті процесу зникають разом із процесом, і інші процеси їх не бачать. Їхнє місце — у базі даних.
2. Ендпоінти не знають, яка база під ними: увесь SQL живе в репозиторії.
3. Один HTTP-запит — одна сесія й одна транзакція, і COMMIT стається до відповіді.
4. Правила даних (`UNIQUE`, `NOT NULL`) перевіряє сама база, а схему змінюють лише міграції.

## Що далі { #next }

Почни з розділу [SQLAlchemy: створити таблицю й підключити PostgreSQL](engine_and_table.md) і йди за [порядком читання](#reading-order); крок закриває [контрольна точка](checkpoint.md). А після кроку — ось що далі.

[Крок 4. Middleware, кеш і Redis](../04_middleware_redis/index.md): тепер кожен `GET /api/news` — це SQL-запит до бази. Природне наступне питання — як не ходити в базу за тим самим щоразу. Крок 4 поставить перед репозиторієм кеш у Redis, обмежить частоту запитів і винесе збір у фон.

**Офіційна документація:** [SQL (Relational) Databases](https://fastapi.tiangolo.com/uk/tutorial/sql-databases/) — сесія на запит; [SQLAlchemy: Asynchronous I/O](https://docs.sqlalchemy.org/en/21/orm/extensions/asyncio.html) — `AsyncSession`.

---
title: "FastAPI і Redis у проєкті: кеш, ліміт і журнал запитів"
description: "Як додати Redis у проєкт на FastAPI: кеш відповідей, обмеження запитів, статус фонових задач і middleware для журналу. Крок 4 агрегатора новин."
---

# FastAPI і Redis у проєкті: кеш, ліміт і журнал запитів

**Коротко.** Redis у проєкті FastAPI бере на себе те, що можна втратити: кеш відповідей, лічильники запитів і статуси задач. Самі дані лишаються в базі. Кеш скидай після `COMMIT`, надто часті запити зупиняй кодом `429`, а довгу роботу виконуй у фоні, відповівши `202`.

> **Код кроку:** [`steps/04_middleware_redis`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/04_middleware_redis).
>
> **Передумови:** [Крок 3. База даних: SQLAlchemy і Alembic](../03_sqlalchemy_alembic/index.md) — новини в базі, `NewsRepository`, `get_db` робить COMMIT до відповіді.

> **Що ти винесеш з цього кроку.** Ти навчишся писати код, який обгортає **кожен** запит: позначає його, міряє час і пише в журнал. Ти поставиш перед базою кеш у Redis і зрозумієш, чому скидати його можна лише після COMMIT. Ти обмежиш, як часто один клієнт може запускати збір новин, і винесеш довгий збір у фон: клієнт отримає відповідь одразу, а результат забере пізніше.
>
> **Як читати.** У кожному розділі є питання «Подумай». Спершу дай відповідь сам, хоч навмання, і лише потім розгорни підказку.

## Де ми зараз { #where }

Після кроку 3 агрегатор зберігає новини в базі: `NewsRepository` виконує весь SQL, унікальний `url` гарантує база, `GET/POST/PATCH/DELETE /api/news…` — повний CRUD, а `Depends(get_db, scope="function")` робить COMMIT **до** відповіді клієнту.

Це вже справжній сервіс. А в живого сервісу з'являються проблеми, яких не видно, поки ним користуєшся сам.

## Історія: сто однакових запитів { #problem }

Друга ночі. Дмитро відкриває стрічку News Hub, гортає, закриває, за хвилину відкриває знову. Потім тисне «оновити» (`POST /api/scrape`), ніби новий збір щось змінить. Нових новин немає, а рука тягнеться ще раз. Це думскролінг, тільки тепер у вигляді HTTP-запитів до власного сервера.

Дмитро дивиться на це як інженер. Стрічку відкривають не лише з його телефона: бот Тараса питає її щохвилини, застосунок теж. А новини змінюються лише тоді, коли запускають збір. Сервер не мусить щоразу шукати в базі те, що вже знав, а збір не мусить запускатися частіше, ніж має сенс. Обмеження на збір — це ліміт не лише для чужих скриптів, а й для нього самого.

Проведемо дослід з кодом кроку 3. Зберемо знімок новин, а потім **сто разів поспіль** попросимо ту саму сторінку стрічки. Порахуємо, скільки разів застосунок звернувся до бази із `SELECT`. Для підрахунку підпишемося на подію SQLAlchemy `before_cursor_execute`: вона спрацьовує перед кожним SQL-запитом.

```python title="count_sql.py"
from fastapi.testclient import TestClient
from sqlalchemy import event

from news_hub.api import app
from news_hub.db import engine

selects = 0


@event.listens_for(engine.sync_engine, "before_cursor_execute")
def count(conn, cursor, statement, parameters, context, executemany):
    global selects
    if statement.lstrip().upper().startswith("SELECT"):
        selects += 1


with TestClient(app) as client:
    client.post("/api/scrape", json={"source": "snapshot"})
    selects = 0
    for _ in range(100):
        client.get("/api/news", params={"lang": "uk", "limit": 10})
    print("100 × GET /api/news → SELECT до бази:", selects)
```

??? question "Подумай: між запитами новини не змінювались. Скільки `SELECT` виконає крок 3 на сто однакових запитів?"
    Запуск кроку 3 (база — файл SQLite після `alembic upgrade head`):

    ```text
    100 × GET /api/news → SELECT до бази: 100
    ```

    Сто. Сервер щоразу йде в базу по відповідь, яку вже знав секунду тому. На сотні клієнтів це сотні однакових запитів щохвилини, і база зайнята повторенням того самого.

Наприкінці кроку той самий скрипт покаже зовсім інше число. Як цього досягнуто — у розділі [Як скинути кеш у Redis після запису: версія замість KEYS](cache.md), а сам повторний дослід — у [контрольній точці](checkpoint.md#solution).

Це не єдина проблема живого сервісу. Ось усі чотири, які розв'язує крок:

- **Кожен `GET /api/news` — запит до бази**, навіть якщо стрічка не змінювалась годину. Стрічку й статистику читають сотні разів, а змінюються вони лише під час збору.
- **`POST /api/scrape` можна смикати без обмежень.** Кожен живий збір — сім сторінок rbc.ua (крок 2). Скрипт у циклі навантажить і наш сервер, і чужий сайт.
- **Збір триває секунди, а клієнт увесь цей час чекає.** Сім сторінок з тайм-аутом 15 с кожна: клієнт може відвалитись за тайм-аутом, проксі — обірвати з'єднання.
- **У журналі нема за що вхопитись.** Коли щось піде не так, не видно, який саме запит це був і скільки він тривав.

## Ідея: приймальня редакції { #idea }

Уяви редакцію з [кроку 3](../03_sqlalchemy_alembic/index.md#idea), до якої щодня приходять сотні відвідувачів. Поки що кожен іде просто в архів і сам шукає потрібну картку. Архіваріус зайнятий одним і тим самим. Хтось приходить двадцятий раз за хвилину. А той, хто замовив велику довідку, стоїть біля столу годину й чекає.

??? question "Подумай: що має з'явитися в редакції, щоб архів не захлинувся, а відвідувачі не стояли в черзі?"
    Потрібна **приймальня** на вході, через яку проходить кожен відвідувач:

    1. **Черговий на вході** записує кожного: видає перепустку з номером, відмічає час приходу й виходу. Відділи всередині про нього не знають. Це **middleware** з `X-Request-ID` і `X-Process-Time`.
    2. **Дошка біля входу** з копією сьогоднішньої стрічки. Хто питає стрічку, читає її з дошки, і в архів ходити не треба. Коли архів змінюється, стару копію знімають. Це **кеш у Redis**.
    3. **Правило черги:** не більше п'яти великих замовлень за хвилину від однієї людини. Двадцятому відвідувачу черговий каже «приходьте за хвилину». Це **rate limit** і код `429`.
    4. **Квиток із номером** для довгих замовлень: «ваша довідка буде готова, номер 17, перевіряйте». Відвідувач іде у своїх справах. Це **фонова задача**, код `202` і статус за `job_id`.

    Сам архів (база) лишається тим самим. Приймальня стоїть **перед** ним, а не замість нього.

Звідси й план кроку. Поставити чергового на вході. Повісити дошку з копією стрічки. Обмежити замовлення. Видавати квитки на довгу роботу.

## Що додаємо { #what }

| Що | Де | Розділ |
|---|---|---|
| код навколо кожного запиту: `X-Request-ID`, `X-Process-Time`, рядок журналу; порядок шарів | `news_hub/middleware.py`, `api.py` | [Журнал запитів і request ID](middleware.md) |
| кеш `GET /api/news` і `/api/news/stats` у Redis (cache-aside), `X-Cache: HIT/MISS`, версія кешу | `news_hub/cache.py`, `api.py`, `middleware.py` | [Як скинути кеш у Redis після запису: версія замість KEYS](cache.md) |
| не більше 5 `POST /api/scrape*` за 60 с з однієї адреси: `429`, `Retry-After`, `X-RateLimit-*` | `news_hub/middleware.py` | [FastAPI rate limit middleware: Redis INCR і EXPIRE](rate_limit.md) |
| `POST /api/scrape/jobs` → `202` + `job_id`, статус — `GET /api/scrape/jobs/{job_id}` | `news_hub/jobs.py`, `api.py` | [FastAPI: довга задача у фоні та її статус через 202](background_jobs.md) |

Redis — новий сервіс поруч із базою: сервер, що тримає ключі зі значеннями в пам'яті й сам видаляє ключ, коли минає його час життя (TTL). Для розробки — `docker compose up -d redis`, для тестів — `fakeredis` у пам'яті процесу.

??? question "Подумай: навіщо окремий сервер Redis? Чому б не тримати кеш просто у словнику Python всередині процесу?"
    Згадай історію [кроку 3](../03_sqlalchemy_alembic/index.md#problem): словник у пам'яті процесу бачить лише цей процес і втрачає все при перезапуску. Кеш у словнику мав би ту саму ваду: кожен воркер uvicorn тримав би власну копію, і скинути кеш в усіх відразу було б нікому. Redis — окремий процес, до якого ходять **усі** воркери. Тому й кеш, і лічильники лімітів, і статуси задач у них спільні.

## Архітектура: було → стало { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["крок 3: база"]
        direction LR
        C0["клієнт"] --> A0["ендпоінт"] --> R0["NewsRepository"] --> D0[("база<br>SQLite / PostgreSQL")]
        A0 -.-> S0["збір 7 сторінок<br>клієнт чекає"]
    end
    subgraph NEW ["крок 4: middleware і Redis"]
        direction LR
        C1["клієнт"] --> MW["middleware<br>id, час, 429, версія кешу"]
        MW --> A1["ендпоінт"]
        A1 -- "hit" --> K[("Redis<br>кеш, ліміти, задачі")]
        A1 -- "miss" --> R1["NewsRepository"] --> D1[("база")]
        A1 -- "202" --> BG["BackgroundTasks<br>run_scrape_job"]
        BG --> R1
        BG --> K
    end
    OLD --> NEW

    class C0,A0,R0,C1,A1,R1 step
    class S0 error
    class D0,D1 success
    class MW,BG warning
    class K decision
```

Прочитаймо нову схему зліва направо. Кожен запит спершу проходить через middleware: це черговий на вході. Далі ендпоінт дивиться в Redis. Знайшов готову відповідь (**hit**, «влучання») — віддає її, і база не потрібна. Не знайшов (**miss**, «промах») — іде через репозиторій у базу, як у кроці 3. Довгий збір ендпоінт не виконує сам: він відповідає `202` і передає роботу фоновій задачі.

??? question "Подумай: на схемі кеш, ліміти й статуси задач лежать у Redis, а новини — лише в базі. Що станеться, якщо Redis перезапуститься і втратить усі дані?"
    Нічого страшного. Кеш перерахується з бази при першому ж промаху. Лічильники лімітів почнуть з нуля, тож клієнт отримає кілька зайвих спроб. Статуси старих задач зникнуть, але самі новини вже збережено в базі. У Redis лежить лише те, що можна **втратити без шкоди**.

Чотири думки, на яких тримається крок:

- **Middleware — наскрізне.** Журнал, час, ліміт, інвалідація кешу стосуються всіх ендпоінтів, тому їх не копіюють у кожен.
- **Redis — не основне сховище.** Кеш, лічильники лімітів, статуси задач можна втратити без шкоди: кеш перерахується, ліміт почнеться з нуля, статус задачі — лише для зручності. Новини — тільки в базі.
- **Порядок подій важливий.** Інвалідація кешу — після COMMIT; фонова задача — після відповіді й зі своєю сесією бази.
- **Адреса клієнта.** Ліміт рахується за `request.client.host` — адресою того, хто підключився. За проксі це адреса проксі, і всі клієнти ділитимуть один ліміт. Як nginx передає справжню адресу і кому можна вірити — [крок 11](../11_compose_deploy/index.md).

**Інвалідація кешу** — це «зробити кеш недійсним»: після зміни даних стару копію вже не можна віддавати. **Проксі** — проміжний сервер між клієнтом і застосунком; він приймає запити й пересилає їх далі.

## Файли кроку { #files }

Тепер те саме, але по файлах: що з'являється, що змінюється, що лишається як було.

| Файл | Що в ньому | Новий? |
|---|---|---|
| [`news_hub/cache.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/cache.py) | `make_redis` (`REDIS_URL`, `fakeredis://`), `get_redis`, `NewsCache` — cache-aside з версією | новий |
| [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/middleware.py) | `request_context`, `RateLimiter` + `rate_limit`, `invalidate_cache` | новий |
| [`news_hub/jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/jobs.py) | `JobStatus`, `JobStore` (hash `job:<id>` у Redis), `run_scrape_job` | новий |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/api.py) | Redis у `lifespan`, реєстрація middleware, кеш у `list_news` і `news_stats`, `collect`, `POST /api/scrape/jobs`, `GET /api/scrape/jobs/{job_id}`, журнал | змінений |
| [`tests/test_redis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/tests/test_redis.py) | 15 тестів: кеш, інвалідація, заголовки, `429`, фоновий збір, робота без Redis, `500` з `X-Request-ID` | новий |
| [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/tests/conftest.py) | `REDIS_URL` → `fakeredis://` (або `TEST_REDIS_URL`), чистий Redis на кожен тест, тестова база й для фонових задач | змінений |
| [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/docker-compose.yml) | + сервіс `redis` (`redis:7-alpine`, порт 6379) | змінений |
| [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/requirements.txt) | + `redis>=5.0.1`, `fakeredis>=2.26` | змінений |
| [`postman/news_hub.postman_collection.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/postman/news_hub.postman_collection.json) | 16 запитів, 25 перевірок (було 13 і 20): кеш, заголовки, фоновий збір з опитуванням статусу | змінений |
| `news_hub/db.py`, `tables.py`, `repository.py`, `models.py`, `parser.py`, `scraper.py`, `snapshot.py`, `migrations/` | з кроку 3 | без змін |

## Порядок читання { #reading-order }

1. [FastAPI logging middleware: request ID і час запиту](middleware.md) — `call_next`, порядок шарів, `X-Request-ID`.
2. [Як скинути кеш у Redis після запису: версія замість KEYS](cache.md) — cache-aside, ключ з параметрів, версія кешу і чому її збільшують після COMMIT.
3. [FastAPI rate limit middleware: Redis INCR і EXPIRE](rate_limit.md) — `INCR` + `EXPIRE … NX` однією транзакцією, межа фіксованого вікна.
4. [FastAPI: довга задача у фоні та її статус через 202](background_jobs.md) — `BackgroundTasks`, статус у Redis, своя сесія бази.
5. [Контрольна точка](checkpoint.md) — тести, практика, самоперевірка.

Теорія до кроку — [Частина VI. Middleware, кеш і фонові задачі](../../06_middleware_cache_jobs/README.md); ще один стандартний middleware — [Помилка CORS у FastAPI: що це і як виправити](../../06_middleware_cache_jobs/cors.md).

## Запуск { #run }

З папки кроку `steps/04_middleware_redis`:

```bash
pip install -r requirements.txt
pytest -q                           # 47 passed: SQLite у пам'яті + fakeredis
mypy --strict news_hub              # Success: no issues found in 12 source files

docker compose up -d redis          # Redis 7 на localhost:6379 (db — PostgreSQL з кроку 3, якщо потрібен)
export REDIS_URL=redis://localhost:6379/0     # Windows: set REDIS_URL=...; без сервера: REDIS_URL=fakeredis://
alembic upgrade head
fastapi dev                          # → http://127.0.0.1:8000/docs
```

Без `REDIS_URL` застосунок підключається до `redis://localhost:6379/0`. `fakeredis://` тримає дані в пам'яті процесу: кеш і ліміти працюють, але зникають з перезапуском і не спільні між процесами — це для тестів і пробних запусків, не для сервера.

??? question "Подумай: що буде, якщо забути `docker compose up -d redis` і одразу запустити uvicorn без `REDIS_URL`?"
    Сервер стартує, і `/health` відповідає `200`: клієнт Redis підключається лише з першою командою. `GET /api/news` теж відповідає `200`: кеш без Redis — це промах, тож дані йдуть з бази (`X-Cache: MISS` щоразу). Помітно це лише в журналі uvicorn — на кожен запит до стрічки:

    ```text
    WARNING news_hub: кеш: Redis недоступний (версія), працюємо без кешу: Error 111 connecting to localhost:6397. Connection refused.
    INFO news_hub: 68670e9b GET /api/news → 200 6.8 ms
    ```

    (Для досліду `REDIS_URL` вказував на порт `6397`, де нічого не слухає; без `REDIS_URL` у повідомленні буде `6379`.) Статуси зелені, але кешу й ліміту зборів немає — тому журнал читають, а не лише статуси. Чому так задумано — у [кеші](cache.md#redis-down); що з цим робити — у [типових помилках](checkpoint.md#mistakes).

Ті самі тести на справжніх серверах (Redis-база 15 очищується перед кожним тестом; базу `news_hub_test` створи заздалегідь):

```bash
TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test \
TEST_REDIS_URL=redis://localhost:6379/15 pytest
```

На справжньому Redis 7 (`TEST_REDIS_URL`, база — SQLite у пам'яті) результат той самий: `47 passed`.

## Порівняння з кроком 3 { #diff }

```bash
git diff --no-index --stat steps/03_sqlalchemy_alembic steps/04_middleware_redis
git diff --no-index steps/03_sqlalchemy_alembic/news_hub steps/04_middleware_redis/news_hub
```

Три нові модулі (`cache.py`, `jobs.py`, `middleware.py`) і зміни в `api.py`. Репозиторій, таблиці й міграції не змінились: Redis з'явився **поруч** із базою, а не замість неї.

Дослід з історії запускали так: `count_sql.py` з папки кроку, `DATABASE_URL` — файл SQLite після `alembic upgrade head`; для кроку 4 ще `REDIS_URL=fakeredis://` (FastAPI 0.166, SQLAlchemy 2.1.10).

## Підсумок { #summary }

1. Те, що стосується кожного запиту (позначка, час, журнал, ліміт, скидання кешу), живе в middleware, а не в ендпоінтах.
2. Кеш у Redis стоїть перед базою: однакові запити не ходять у базу щоразу. Скидають його лише після COMMIT.
3. Rate limit відсікає надто часті запити кодом `429` ще до ендпоінта і бази.
4. Довгу роботу виносять у фон: клієнт одразу отримує `202` і `job_id`, а статус перевіряє окремо.
5. У Redis — лише те, що можна втратити без шкоди. Новини — тільки в базі.

## Що далі { #next }

Почни з розділу [Журнал запитів і request ID](middleware.md) і йди за [порядком читання](#reading-order); крок закриває [контрольна точка](checkpoint.md). А після кроку — ось що далі.

[Крок 5. Тестування API](../05_api_testing/index.md): тести розділяться на unit та integration, мережу підмінять мок і фейковий сервер, API перевірятимуть асинхронно через `httpx` — зокрема 10 одночасних `POST /api/scrape`, які мають упертися рівно в ліміт.

**Офіційна документація:** [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/) — код навколо кожного запиту; [redis-py](https://redis.io/docs/latest/develop/clients/redis-py/) — клієнт для Python.

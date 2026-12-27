---
title: "Redis завдання для практики: кеш і ковзне вікно"
description: "Практика FastAPI і Redis: перевірка на fakeredis і справжньому Redis, типові помилки, кеш однієї новини, власне ковзне вікно і пошук помилки у фоні."
---

# Redis завдання для практики: кеш і ковзне вікно

**Коротко.** Щоб закріпити Redis, запусти тести на `fakeredis` і справжньому сервері, розбери кеш однієї новини, а потім сам напиши ковзне вікно для ліміту запитів. В останній вправі треба пояснити, чому фонова задача «зберегла» новини, яких немає в базі.

> **Що ти винесеш з цього розділу.** Ти перевіриш, що крок працює і на `fakeredis`, і на справжньому Redis, повториш дослід з [огляду кроку](index.md#problem) і побачиш, скільки походів у базу зекономив кеш. Ти пройдеш чекліст і таблицю типових помилок, розбереш кеш картки новини як готовий приклад і сам напишеш ковзне вікно для rate limit. А у вправі «Знайди помилку» ти спершу сам пояснюєш, чому фонова задача «зберегла» новини, яких немає в базі, і лише потім читаєш розбір.

## Перевір, що крок робочий { #check }

Почнемо з найпростішого: чи все зібране в кроці справді працює. Тести за замовчуванням ідуть на SQLite у пам'яті й `fakeredis` — Redis, який живе в пам'яті процесу тестів. Сервер Redis для них не потрібен.

З папки `steps/04_middleware_redis`:

```text
$ pytest -q -p no:cacheprovider
...............................................                          [100%]
47 passed in 1.29s
$ mypy --strict news_hub
Success: no issues found in 12 source files
```

Час залежить від машини: повторний запуск дав `47 passed in 1.16s`.

Порівняно з кроком 3 (32 тести) додалось 15 тестів у `tests/test_redis.py`:

| Тест | Що перевіряє |
|---|---|
| `test_cache_miss_then_hit` | `MISS`, потім `HIT` з тим самим JSON; інші параметри — `MISS` |
| `test_write_invalidates_cache` | після `POST /api/news` статистика — `MISS` і `total == 169` |
| `test_failed_write_keeps_cache` | `409` кеш не скидає — далі `HIT` |
| `test_request_id_and_timing_headers` | свій `X-Request-ID` повертається, без нього — згенерований з 8 символів; `X-Process-Time` закінчується на `ms` |
| `test_rate_limit_429_with_retry_after` | 5 × `200`, далі `429`; `0 < Retry-After <= 60`; `GET` не обмежується |
| `test_rate_limit_key_without_ttl_heals` | ключ ліміту без TTL отримує TTL (зі старою логікою «`EXPIRE` при `count == 1`» тест падає) |
| `test_background_job_done` | `202` + `queued`, потім `done`, 168 знайдено й збережено |
| `test_background_job_failure_is_recorded` | скрапер падає → `failed` з текстом помилки |
| `test_job_invalidates_cache_and_unknown_job_404` | після фонового збору статистика не застаріла; невідома задача — `404` |
| `test_redis_down_feed_comes_from_db` | Redis недоступний: збір `200`, стрічка `200` з бази (`X-Cache: MISS`), у журналі — попередження |
| `test_redis_down_write_succeeds` | Redis недоступний: `POST /api/news` → `201`, рядок у базі є |
| `test_redis_down_rate_limit_fails_open` | Redis недоступний: збори проходять без ліміту й без `X-RateLimit-*` |
| `test_cache_works_again_when_redis_is_back` | Redis повернувся — знову `MISS` → `HIT` |
| `test_news_cache_each_call_degrades_to_miss` | кожен метод `NewsCache` без Redis — промах, а не виняток |
| `test_unhandled_error_is_500_with_request_id` | неперехоплений виняток → `500` з `X-Request-ID` |

Кожен тест перевіряє одну обіцянку кроку. Перші три — кеш: він спрацьовує, скидається після успішного запису й **не** скидається після невдалого. Четвертий — middleware з [першого розділу](middleware.md). Два наступні — rate limit. Ще три — фоновий збір, зокрема його помилки. Останні шість — що буде, коли Redis недоступний (кеш і ліміт пропускаються, запит обслуговує база), і що навіть `500` має `X-Request-ID`.

Redis у тестах — `fakeredis`. На справжньому Redis 7 (`TEST_REDIS_URL=redis://localhost:6379/15 pytest`) — теж `47 passed`.

??? question "Подумай: навіщо запускати ті самі тести ще й на справжньому Redis, якщо на `fakeredis` вони вже проходять?"
    `fakeredis` — імітація. Вона дуже схожа на Redis, але її написали інші люди, і в деталях вона може поводитися інакше. Наприклад, підтримувати не всі параметри команд. Тести на справжньому сервері перевіряють, що код працює з тим Redis, який стоятиме в робочому середовищі. Повторний запуск на Redis 7 у Docker: `47 passed in 1.26s`.

## Розгадка історії { #solution }

Пора повернутися до досліду з [огляду кроку](index.md#problem). Там код кроку 3 на сто однакових `GET /api/news` виконав сто `SELECT`. Запустимо той самий `count_sql.py` з папки кроку 4 (`DATABASE_URL` — файл SQLite після `alembic upgrade head`, `REDIS_URL=fakeredis://`).

??? question "Подумай: скільки `SELECT` тепер? Нуль, один чи сто?"
    ```text
    100 × GET /api/news → SELECT до бази: 1
    ```

    Один. Перший запит — промах (`X-Cache: MISS`): кешу ще немає, тож відповідь будується з бази й кладеться в Redis. Решта 99 — влучання (`HIT`): готовий JSON береться з Redis, і база не потрібна взагалі. Не нуль, бо хтось мусить уперше прочитати базу.

    Між запитами не було жодного запису. Якби хтось додав новину, `invalidate_cache` збільшив би версію кешу, і наступний запит знову пішов би в базу — рівно один раз.

## Чекліст { #checklist }

Кожен пункт — те, що ти маєш уміти зробити або пояснити сам, без підказок. Якщо пункт не виходить, повернись до відповідного розділу кроку.

- [ ] `docker compose up -d redis` і `fastapi dev` запускаються; у консолі є рядки `INFO news_hub: <id> GET … → 200 … ms`.
- [ ] Кожна відповідь має `X-Request-ID` і `X-Process-Time`; свій `X-Request-ID` повертається без змін.
- [ ] `GET /api/news?lang=uk&limit=3` двічі поспіль: `X-Cache: MISS`, потім `HIT`.
- [ ] `POST /api/news` (`201`) скидає кеш, повторний з тим самим `url` (`409`) — ні.
- [ ] Шостий `POST /api/scrape` за хвилину → `429` з `Retry-After` і `X-RateLimit-Remaining: 0`.
- [ ] `POST /api/scrape/jobs` → `202` з `job_id`; `GET /api/scrape/jobs/{job_id}` → `done`; `GET /api/scrape/jobs/nope` → `404`.
- [ ] Колекція Postman проходить: 16 запитів, 25 перевірок.
- [ ] Можеш пояснити, чому версію кешу збільшує middleware, а не ендпоінт.

## Типові помилки { #mistakes }

Кожен рядок — симптом, який трапляється в цьому кроці. Читай таблицю як детектив: симптом → причина → що зробити. Найчастіша причина — Redis, про який забули: він або не запущений, або тримає старі дані, про які ти не пам'ятаєш.

| Симптом | Причина | Що зробити |
|---|---|---|
| усе `200`, але `X-Cache` завжди `MISS`, ліміт зборів не спрацьовує; у консолі `WARNING … Redis недоступний … Error 111 connecting to localhost:6379` | Redis не запущений: клієнт підключається лише з першою командою, а кеш і ліміт без Redis пропускаються — запити обслуговує база | `docker compose up -d redis` або `REDIS_URL=fakeredis://` для пробного запуску |
| `429` у Swagger після кількох експериментів | вичерпано 5 зборів за 60 с з твоєї адреси | дочекайся `Retry-After` секунд або видали ключ: `redis-cli DEL rate:scrape:127.0.0.1` |
| змінив новину напряму в базі (SQL-клієнт), а API ще хвилину показує стару | кеш не знає про записи в обхід API | дочекайся TTL (60 с) або `redis-cli INCR news:version` |
| `X-Cache` у відповіді немає | відповідь — помилка (`422`) або інший ендпоінт: кешуються лише `GET /api/news` і `/api/news/stats` | дивись статус і шлях |
| у тестах статус задачі одразу `done`, а на сервері — `queued`/`running` | `TestClient` чекає на фонові задачі, сервер — ні | на сервері опитуй статус, поки `queued`/`running` |
| рядків `news_hub` у журналі немає | новий обробник журналу додає `setup_logging()` у `lifespan`; без `lifespan` (свій скрипт без `with TestClient`) його нема | `with TestClient(app)` або `logging.basicConfig(level=logging.INFO)` |

Перший рядок перевірено наживо: з `REDIS_URL`, що вказує на порт, де нічого не слухає, `/health` відповів `200`, `GET /api/news` — `200` з `X-Cache: MISS`, а в журналі uvicorn на кожен запит до стрічки було `WARNING news_hub: кеш: Redis недоступний (версія), працюємо без кешу: Error 111 connecting to localhost:6397. Connection refused.` (порт `6397` — той, що вказали для досліду).

## Практика { #practice }

### Розібраний приклад: кеш для `GET /api/news/{news_id}` { #worked-example }

Задача: картку новини відкривають частіше, ніж стрічку. Закешувати і її.

??? question "Подумай: стрічку вже кешовано. Що нового треба вирішити для картки однієї новини? Зокрема: що робити, коли новини з таким `id` немає?"
    Три речі. Який **ключ** (у ньому має бути `id`, інакше всі картки отримають одну відповідь). Як скидати кеш картки, коли новину змінили. І чи кешувати `404`. Відповіді — у плані нижче.

1. **Ключ** — `await cache.key("item", {"id": news_id})`. Версія спільна з усім кешем новин, тож будь-який запис (зокрема `PATCH` цієї новини) скидає й картки.
2. **Hit** — `cached_json(cached, "HIT")`.
3. **Miss** — прочитати з репозиторію; **немає — `404`, і `404` не кешуємо**: інакше новина, створена за секунду, 60 секунд виглядала б відсутньою.
4. **Запис** — `NewsOut.model_validate(row).model_dump_json()` → `cache.set`.

```python title="news_hub/api.py (розв'язок)"
@app.get("/api/news/{news_id}", response_model=NewsOut, tags=["news"], summary="Одна новина")
async def get_news(news_id: int, repo: RepoDep, cache: CacheDep) -> Response:
    key = await cache.key("item", {"id": news_id})
    if (cached := await cache.get(key)) is not None:
        return cached_json(cached, "HIT")
    row = await repo.get(news_id)
    if row is None:
        raise HTTPException(404, detail=f"новини {news_id} немає")
    payload = NewsOut.model_validate(row).model_dump_json()
    await cache.set(key, payload)
    return cached_json(payload, "MISS")
```

`RowDep` (залежність `get_news_or_404` з кроку 3) тут не підходить: він читає базу **до** перевірки кешу, і кеш нічого б не зекономив.

Перевірка через `TestClient` (новина створена, потім `PATCH` категорії, потім неіснуючий id):

```python
with TestClient(app) as client:
    news_id = client.post("/api/news", json={"title": "НБУ залишив облікову ставку без змін",
                                             "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html"}).json()["id"]
    for _ in range(2):
        r = client.get(f"/api/news/{news_id}")
        print(r.status_code, r.headers.get("X-Cache"), r.json()["category"])
    client.patch(f"/api/news/{news_id}", json={"category": "Економіка"})
    r = client.get(f"/api/news/{news_id}")
    print("після PATCH:", r.status_code, r.headers.get("X-Cache"), r.json()["category"])
    for _ in range(2):
        r = client.get(f"/api/news/{news_id + 1}")
        print(r.status_code, r.headers.get("X-Cache"), r.json())
```

??? question "Подумай: що надрукує кожен рядок? Зокрема: чи буде після `PATCH` `HIT` зі старою категорією? І що з `X-Cache` у двох `404` поспіль?"
    ```text
    200 MISS Новини
    200 HIT Новини
    після PATCH: 200 MISS Економіка
    404 None {'detail': 'новини 2 немає'}
    404 None {'detail': 'новини 2 немає'}
    ```

    Після `PATCH` — `MISS` і нова категорія: стара копія вже недійсна. А обидва `404` без `X-Cache`: їх не кешували, тож кожен ішов у базу.

`PATCH` пройшов через `invalidate_cache` (шлях `/api/news/…`, статус `200`) — картка перечитана з бази. `404` не має `X-Cache`: його не кешували.

Розв'язок перевірено в копії кроку: виведення збігається з наведеним, усі 47 тестів проходять, `mypy --strict` чистий.

### Зміни приклад { #modify }

1. Зроби TTL налаштовуваним: `NEWS_CACHE_TTL` зі змінної середовища, за замовчуванням 60. Перевір через `redis-cli TTL <ключ>`, що значення застосувалось.
2. Додай ліміт для `POST /api/news`: 30 за хвилину, дія `"create"` — окремий лічильник від `"scrape"`. Тест: 31-й запит — `429`, а `POST /api/scrape` при цьому ще проходить.

### Спробуй самостійно: ковзне вікно { #try-yourself }

Нагадаємо, у чому проблема. Фіксоване вікно обнуляє лічильник разом із ключем. Тож наприкінці одного вікна й на початку наступного клієнт встигає зробити майже подвійну кількість запитів. **Ковзне вікно** рахує запити за останні N секунд від **поточного моменту**, а не від початку вікна.

Напиши `SlidingRateLimiter.hit(client, action)` на **sorted set** Redis (множина, де кожен елемент має числовий бал і їх можна вибирати за діапазоном балів):

- ключ `rate:sliding:<action>:<client>`, елемент — унікальний id запиту, бал — час у мілісекундах;
- в одній транзакції: `ZREMRANGEBYSCORE` (прибрати старші за `now - window`), `ZADD` (додати поточний), `ZCARD` (скільки у вікні), `PEXPIRE` (ключ зникне, коли все застаріє);
- дозволено, якщо `ZCARD <= limit`.

**Критерії перевірки:** демонстрація [«межі вікна»](rate_limit.md#fixed-window) пропускає не більше 3 запитів за будь-які 2 секунди; тест з `fakeredis`; `mypy --strict` чистий.

Подумай: відхилений запит теж лишається в множині — чи це те, що тобі потрібно? Що буде з клієнтом, який шле запити безперервно?

### Знайди помилку { #find-bug }

Колега вирішив, що окрема `session_factory` для фону — зайве ускладнення, і передав у задачу **репозиторій запиту**:

```python
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient

from news_hub.api import JobStore, RedisDep, RepoDep, app
from news_hub.models import validate_news
from news_hub.repository import NewsRepository
from news_hub.snapshot import load_snapshot


async def scrape_in_background(repo: NewsRepository, jobs: JobStore, job_id: str) -> None:
    valid, _ = validate_news(load_snapshot())
    saved = await repo.add_many(valid)
    await jobs.update(job_id, status="done", news_saved=saved)


@app.post("/api/scrape/jobs-buggy", status_code=202)
async def start_buggy(background: BackgroundTasks, repo: RepoDep, redis: RedisDep) -> dict[str, str]:
    job = await JobStore(redis).create("snapshot", "async")
    background.add_task(scrape_in_background, repo, JobStore(redis), job.job_id)
    return {"job_id": job.job_id}


with TestClient(app) as client:
    client.delete("/api/news")
    job_id = client.post("/api/scrape/jobs-buggy").json()["job_id"]
    job = client.get(f"/api/scrape/jobs/{job_id}").json()
    print("задача:", {key: job[key] for key in ("status", "news_saved")})
    print("у базі:", client.get("/api/news/count").json())
```

```text
задача: {'status': 'done', 'news_saved': 168}
у базі: {'count': 0}
```

А серед повідомлень у консолі — попередження SQLAlchemy:

```text
/usr/lib/python3.12/weakref.py:590: SAWarning: The garbage collector is trying to clean up non-checked-in connection <AdaptedConnection <aiosqlite.core.Connection object at 0x732f1b0ef2c0>>, which will be terminated.  Please ensure that SQLAlchemy pooled connections are returned to the pool explicitly, either by calling ``close()`` or by using appropriate context managers to manage their lifecycle.
```

Повторний запуск дав те саме: `done`, `168` і `count: 0`, і те саме попередження (інша лише адреса об'єкта `0x…`).

Задача звітує «збережено 168», а в базі порожньо. Чому, і чому це найгірший вид помилки? Підказка: згадай, **коли** виконується фонова задача і що до того часу встиг зробити `get_db`.

??? success "Відповідь"

    Фонова задача виконується **після** відповіді. На той момент `get_db` уже зробив COMMIT своєї транзакції й закрив сесію. Але `AsyncSession` після закриття можна використати знову: вона тихо бере з пулу з'єднання й відкриває **нову** транзакцію. `INSERT` виконується, `RETURNING` повертає 168 id… а COMMIT цієї нової транзакції ніхто не робить — `get_db` уже завершився. З'єднання висить з відкритою транзакцією, поки збирач сміття не прибере сесію (звідси `SAWarning`), і тоді транзакція відкочується. Поки вона висить, у PostgreSQL це «idle in transaction» з блокуваннями рядків, у SQLite — блокування бази на запис.

    Найгірший вид помилки: **жодного винятку**, статус `done`, `news_saved: 168` — а даних немає. Помилку побачать лише користувачі, коли стрічка лишиться порожньою.

    Виправлення — як у `run_scrape_job`: задача створює **свою** сесію (`async with session_factory() as session`) і сама робить `await session.commit()`. Правило: фонова задача не бере із запиту нічого з часом життя запиту — сесію бази, відкриті файли, об'єкт `Request`. Незмінні дані (id, параметри, JSON) передавати можна.

## Підсумок { #summary }

Усе, що ти зібрав у кроці, в одній таблиці. Кожен рядок — поняття і те, що про нього треба пам'ятати.

| Поняття | Що запам'ятати |
|---|---|
| Middleware | код до й після кожного запиту; `call_next` — далі по ланцюгу; можна не викликати й відповісти самому |
| Порядок middleware | останній зареєстрований — зовнішній; запит — всередину, відповідь — назовні |
| `X-Request-ID`, `X-Process-Time` | позначка запиту й час обробки — для журналу й пошуку проблем |
| Cache-aside в API | ключ з параметрів запиту; у кеші — готовий JSON; TTL; `X-Cache: HIT/MISS` |
| Версія кешу | `INCR news:version` замість видалення ключів за шаблоном; збільшувати **після COMMIT** успішного запису |
| `KEYS` | перебирає всю базу й блокує Redis — не в коді застосунку |
| Rate limit | `INCR` + `EXPIRE … NX` однією транзакцією; `429`, `Retry-After`, `X-RateLimit-*` |
| Фіксоване vs ковзне вікно | фіксоване — простіше, на межі пропускає до 2× ліміту; ковзне — точніше, sorted set |
| `202 Accepted` + `BackgroundTasks` | відповісти одразу, працювати після відповіді; статус — polling |
| Фонова задача | своя сесія бази й свій COMMIT; помилку — у статус; зникає з перезапуском процесу |
| Redis vs база | у Redis — те, що можна втратити (кеш, ліміти, статуси); дані — в базі |

**Polling** — це опитування: клієнт раз у кілька секунд питає статус задачі, поки вона не завершиться.

## Самоперевірка { #self-check }

1. У якому порядку виконаються три middleware з `api.py` для запиту і для відповіді?
2. Чому в кеші зберігаємо готовий JSON, а не об'єкти `NewsRow`?
3. Чому версію кешу збільшує middleware, а не ендпоінт?
4. Чому `POST /api/news` з відповіддю `409` не скидає кеш, і чому це правильно?
5. Що станеться з rate limit, якщо `INCR` і `EXPIRE` — окремі команди, а процес упаде між ними?
6. Скільки запитів може пройти фіксоване вікно «3 за 2 с» за пів секунди на межі вікон?
7. Чому `202`, а не `200`, і де клієнт бачить результат?
8. Чому фонова задача не може використати сесію бази з запиту?

??? success "Відповіді"

    1. Запит: `request_context` → `rate_limit` → `invalidate_cache` → ендпоінт. Відповідь — навпаки: `invalidate_cache` → `rate_limit` → `request_context`. Останній зареєстрований — зовнішній.
    2. Redis зберігає рядки; об'єкти SQLAlchemy прив'язані до сесії й не серіалізуються. Готовий JSON при hit віддаємо як є — ні бази, ні Pydantic.
    3. COMMIT робить `get_db` після ендпоінта. Версія, збільшена до COMMIT, дає паралельному `GET` закешувати старі дані під новою версією на 60 с. Middleware бачить відповідь уже після COMMIT.
    4. `invalidate_cache` скидає кеш лише при `status_code < 400`. `409` означає, що запису не було — дані в базі ті самі, і скидати кеш означало б зайві запити до бази.
    5. Ключ лишиться без TTL (`TTL = -1`), `count == 1` більше не трапиться — клієнта заблоковано назавжди. `EXPIRE … NX` у тій самій транзакції ставить TTL навіть такому «залишку».
    6. До 5: залишок старого вікна (2) + нове вікно (3). Саме стільки й виміряли.
    7. `202 Accepted` — «прийнято до роботи», а не «готово»: результату ще немає. Клієнт отримує `job_id` і опитує `GET /api/scrape/jobs/{job_id}`, поки статус не стане `done` чи `failed`.
    8. Задача виконується після відповіді, коли `get_db` уже зробив COMMIT і закрив сесію. Записи у «воскреслій» сесії ніхто не закомітить — дані тихо пропадуть, а статус буде `done`.

## Що далі { #next }

**Точка росту.** Тепер News Hub швидкий і захищений від надто частих зборів. Але з кожним кроком він стає складнішим, і перевіряти все руками вже довго. Наступне питання — як переконатися, що нова зміна нічого не зламала, і зробити це без мережі та без справжнього rbc.ua.

[Крок 5. Тестування API](../05_api_testing/index.md) — тести розділяться на unit та integration, мережу підмінять мок і фейковий HTTP-сервер, API перевірятимуть асинхронно через `httpx`, а покриття покаже, що тести не зачепили.

**Офіційна документація:** [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/) — код навколо кожного запиту; [Redis: Commands](https://redis.io/docs/latest/commands/) — довідник команд.

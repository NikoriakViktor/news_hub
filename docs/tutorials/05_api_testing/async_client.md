---
title: "httpx AsyncClient у тестах: паралельні запити до FastAPI"
description: "Як тестувати FastAPI через httpx.AsyncClient: ASGITransport, запуск lifespan, десять одночасних запитів через asyncio.gather і перевірка ліміту 429."
---

# httpx AsyncClient у тестах: паралельні запити до FastAPI

**Коротко.** Коли в тесті потрібні одночасні запити або `await`, замість `TestClient` бери `httpx.AsyncClient(transport=ASGITransport(app=app))`. Запити надсилай разом через `asyncio.gather`. Пам'ятай: `AsyncClient` не запускає `lifespan` сам, це треба зробити в тесті.

> Крок 5 · розділ 5 з 7. Код: [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/conftest.py), [`tests/integration/test_async_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_async_api.py), [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/middleware.py).
> Теорія: [Тестування FastAPI](../../07_testing/testing_fastapi.md); FastAPI — [Async Tests](https://fastapi.tiangolo.com/advanced/async-tests/); HTTPX — [ASGI transport](https://www.python-httpx.org/advanced/transports/#asgi-transport).
> Приклади до розділу: [`examples/testing/step05/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing/step05) (`plain_asgi_call.py`, `aclient_no_lifespan.py`).

> **Що ти винесеш з цього розділу.** Ти навчишся тестувати API асинхронним клієнтом: тест-корутина і застосунок працюють в одному циклі подій, тож Redis можна викликати простим `await`, а десять запитів — надіслати одночасно через `asyncio.gather`. Ти побачиш, що ASGI-застосунок — це просто async-функція, і зрозумієш, чому `httpx.AsyncClient` не запускає `lifespan` сам. А наприкінці перевіриш rate limit кроку 4 під одночасним навантаженням.

## Задача { #task }

У [попередньому розділі](fake_server.md#fakeredis-limit) ми з'ясували: rate limit треба перевіряти **одночасними** запитами. Десять запитів приходять разом — рівно п'ять мають пройти, решта отримати `429`. Саме тут ховаються гонки.

Але всі тести API, починаючи з кроку 2, працюють через `TestClient`:

```python title="tests/integration/conftest.py (фрагмент): client"
with TestClient(app) as c:
    c.portal.call(db.create_tables)         # у циклі подій застосунку, де працюватиме engine
    c.portal.call(app.state.redis.flushdb)  # чистий Redis (для TEST_REDIS_URL — окрема база 15)
    yield c
```

`TestClient` — **синхронний**. Тест — звичайна функція: `client.get(...)` чекає відповіді й лише тоді повертається. Застосунок тим часом крутиться в окремому потоці зі своїм циклом подій. Щоб звернутися до Redis застосунку, тест не може просто написати `await app.state.redis.get(...)`: Redis-клієнт живе в чужому циклі подій. Тому — `client.portal.call(...)`: «виконай це в циклі застосунку і принеси мені результат».

??? question "Подумай: як надіслати 10 запитів одночасно через `TestClient`? Що вийде, якщо написати `for _ in range(10): client.post(...)`?"
    Вийдуть 10 запитів **по черзі**: кожен `client.post` чекає своєї відповіді, перш ніж почнеться наступний. Поки обробляється перший, другий ще не надіслано. Гонки, яку ми шукаємо, так не відтворити: «одночасно» означає, що другий запит приходить, поки перший ще в роботі.

    Можна піти в потоки (`ThreadPoolExecutor`), але тоді тест ускладнюється, а застосунок однаково виконує їх в одному своєму циклі подій через портал. Природніше зробити **тест** асинхронним — і жити з застосунком в одному циклі.

Нам потрібно дві речі, яких `TestClient` не дає:

- **одночасні запити** — `asyncio.gather` з десяти викликів;
- **async-стан застосунку звичайним `await`**, без `portal`.

## Ідея: розмова в одній кімнаті { #idea }

`TestClient` — як розмова з колегою з іншого офісу через секретаря. Ти пишеш записку, секретар несе її, чекає відповіді й повертається. Хочеш щось дізнатися з його шафи (Redis) — знову через секретаря (`portal`). І ти не можеш передати десять записок одночасно: секретар один і ходить по черзі.

`httpx.AsyncClient` з `ASGITransport` — коли колега сидить з тобою в одній кімнаті. Ти можеш звернутися до нього напряму (`await`), заглянути в його шафу сам, і десять людей можуть заговорити до нього одночасно. Але є ціна: прийшовши в кімнату, ти маєш сам увімкнути світло — запустити `lifespan`. Секретар робив це за тебе.

| Офіс | Тест API |
|---|---|
| колега в іншому офісі, через секретаря | `TestClient`: застосунок в окремому потоці, `portal.call` |
| записки по черзі | запити по одному |
| колега в тій самій кімнаті | `httpx.AsyncClient` + `ASGITransport`: один цикл подій |
| десять людей говорять одночасно | `asyncio.gather(*запити)` |
| увімкнути світло, зайшовши | запустити `lifespan` самому |

## Спершу — простий Python { #plain-python }

Що таке «викликати застосунок без мережі»? FastAPI-застосунок — це **ASGI-застосунок**, а ASGI-застосунок — просто async-функція з трьома аргументами: `scope` (словник з описом запиту), `receive` (звідки читати тіло) і `send` (куди писати відповідь). Її можна викликати вручну (`examples/testing/step05/plain_asgi_call.py`, з папки кроку: `PYTHONPATH=. python ../../examples/testing/step05/plain_asgi_call.py`):

```python
import asyncio
from typing import Any

from news_hub.api import app


async def call(path: str) -> None:
    scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [(b"host", b"test")], "client": ("127.0.0.1", 5000), "server": ("test", 80),
             "scheme": "http", "http_version": "1.1", "root_path": "", "asgi": {"version": "3.0"}}
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await app(scope, receive, send)
    status = sent[0]["status"]
    body = b"".join(m.get("body", b"") for m in sent[1:])
    print(f"GET {path} → {status} {body.decode()}")


async def main() -> None:
    await call("/health")
    try:
        await call("/api/news")
    except Exception as error:
        print(f"GET /api/news → {type(error).__name__}: {error}")

asyncio.run(main())
```

??? question "Подумай: `/health` нічого не потребує. А що станеться з `/api/news`, який читає кеш з Redis?"
    Вивід:

    ```text
    GET /health → 200 {"status":"ok"}
    GET /api/news → AttributeError: 'State' object has no attribute 'redis'
    ```

    Ніхто не запустив `lifespan`, а саме він кладе клієнт Redis в `app.state.redis`. Виклик `app(scope, receive, send)` обробляє **один запит** — старт і зупинку застосунку він не робить. Це робить сервер (uvicorn) окремими ASGI-подіями `lifespan.startup` і `lifespan.shutdown`.

Цей експеримент показує, що «запит без мережі» — не магія: це виклик функції з правильно складеними словниками. Але складати `scope` вручну, збирати відповідь з повідомлень `send`, кодувати JSON у `body` — довго і легко помилитися. Це й робить за нас `httpx.ASGITransport`: перетворює звичайний `client.get("/api/news")` на виклик `app(scope, receive, send)` і збирає з `send` об'єкт `Response`. А `lifespan`, як і в нашому скрипті, лишається на нас.

## Зміна 1: спільна `TestDatabase` { #test-database }

Друга фікстура-клієнт потребує тієї самої підготовки, що й `client`: тестової бази, таблиць, підміни `get_db` і скрапера. У кроці 4 фікстура `client` робила все це сама. Друга фікстура повторила б той самий код — і дві копії рано чи пізно розійшлися б. Тому спільне винесено в клас:

```diff title="tests/integration/conftest.py: client (крок 4) → TestDatabase + client + aclient (крок 5)"
-@pytest.fixture
-def client() -> Iterator[TestClient]:
-    extra = {"poolclass": StaticPool} if TEST_DATABASE_URL.startswith("sqlite") else {}
-    engine = make_engine(TEST_DATABASE_URL, **extra)
-    ...
-    app.dependency_overrides[get_db] = test_db
+class TestDatabase:
+    """Тестова база + підміна залежностей застосунку. Спільне для `client` (sync) і `aclient` (async)."""
+    def __init__(self) -> None: ...                  # engine і фабрика сесій
+    async def create_tables(self) -> None: ...
+    async def get_db(self) -> AsyncIterator[AsyncSession]: ...
+    def install(self) -> None: ...                   # dependency_overrides
+
+@pytest.fixture
+def client() -> Iterator[TestClient]: ...           # як і було, через TestDatabase
+
+@pytest_asyncio.fixture
+async def aclient() -> AsyncIterator[httpx.AsyncClient]: ...
```

```python title="tests/integration/conftest.py (фрагмент)"
class TestDatabase:
    def __init__(self) -> None:
        # SQLite у пам'яті живе, поки відкрите з'єднання → StaticPool: одне з'єднання на весь тест
        extra = {"poolclass": StaticPool} if TEST_DATABASE_URL.startswith("sqlite") else {}
        self.engine = make_engine(TEST_DATABASE_URL, **extra)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False, autoflush=False)

    def install(self) -> None:
        app.dependency_overrides[get_db] = self.get_db
        app.dependency_overrides[get_session_factory] = lambda: self.factory   # фонові задачі — теж у тестову базу
        app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}
```

Три підміни — три місця, де застосунок дотягується до зовнішнього світу через залежності: сесія бази для ендпоінтів, фабрика сесій для фонових задач і скрапер.

??? question "Подумай: клас називається `TestDatabase` — починається з `Test`. Чи не спробує pytest зібрати його як набір тестів?"
    Ні. pytest шукає тестові класи лише у файлах, що відповідають шаблону `test_*.py` (або `*_test.py`). `conftest.py` під цей шаблон не підпадає, тож класи в ньому pytest не збирає. Якби `TestDatabase` лежав у `test_api.py`, pytest спробував би його зібрати і попередив би `PytestCollectionWarning: cannot collect test class 'TestDatabase' because it has a __init__ constructor`.

## Зміна 2: фікстура `aclient` { #aclient }

```python title="tests/integration/conftest.py (фрагмент)"
@pytest_asyncio.fixture
async def aclient() -> AsyncIterator[httpx.AsyncClient]:
    """Асинхронний клієнт (крок 5): тест і застосунок — в одному циклі подій, без portal.

    ASGITransport не запускає lifespan — запускаємо його самі, щоб з'явився app.state.redis.
    """
    db = TestDatabase()
    db.install()
    async with app.router.lifespan_context(app):
        await db.create_tables()
        await app.state.redis.flushdb()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
        await db.engine.dispose()
    app.dependency_overrides.clear()
```

Прочитаймо по рядках:

| Запис | Що означає |
|---|---|
| `@pytest_asyncio.fixture` | async-фікстура: виконується в тому ж циклі подій, що й тест |
| `app.router.lifespan_context(app)` | той самий `lifespan`, що запускає uvicorn: до `yield` — старт (Redis-клієнт у `app.state.redis`), після — зупинка |
| `await app.state.redis.flushdb()` | чистий Redis — просто `await`, без `portal` |
| `httpx.ASGITransport(app=app)` | запит не йде в мережу: httpx викликає ASGI-застосунок як функцію — те, що ми робили вручну в [простому Python](#plain-python) |
| `base_url="http://test"` | будь-яка адреса; потрібна, щоб писати `aclient.get("/health")` |
| `request.client.host` | для `ASGITransport` — `127.0.0.1`; з цієї адреси rate limit рахує ключ |

??? question "Подумай: що станеться, якщо прибрати `async with app.router.lifespan_context(app):` і лишити тільки клієнт?"
    Те саме, що в простому Python: `lifespan` не запуститься, і `app.state.redis` не з'явиться. Перевірка (`examples/testing/step05/aclient_no_lifespan.py`):

    ```python
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        print("без lifespan: /health →", (await c.get("/health")).status_code)
        try:
            await c.get("/api/news")
        except Exception as error:
            print(f"без lifespan: /api/news → {type(error).__name__}: {error}")

    async with app.router.lifespan_context(app):
        print("з lifespan: app.state.redis =", type(app.state.redis).__name__)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            await c.get("/health")
            r = await c.post("/api/scrape", json={"source": "ftp"})
            print("з lifespan: POST /api/scrape {source: ftp} →", r.status_code,
                  "X-RateLimit-Remaining:", r.headers.get("X-RateLimit-Remaining"))
    ```

    ```text
    без lifespan: /health → 200
    без lifespan: /api/news → AttributeError: 'State' object has no attribute 'redis'
    з lifespan: app.state.redis = FakeRedis
    з lifespan: POST /api/scrape {source: ftp} → 422 X-RateLimit-Remaining: 4
    ```

    Зверни увагу: помилка не перетворюється на відповідь `500`, а летить прямо в тест. `ASGITransport` за замовчуванням передає винятки застосунку нагору (`raise_app_exceptions=True`) — так само, як `TestClient`. Це зручно: у тесті одразу видно справжню причину.

### Чому Redis в `app.state`, а не в lifespan-залежності { #why-app-state }

У [кроці 1](../01_fastapi_basics/depends_and_lifespan.md) сховище новин стало залежністю `Depends(get_store, scope="lifespan")`: FastAPI сам створює його при старті і закриває при зупинці, а `app.state` не потрібен. Чому ж клієнт Redis з кроку 4 досі лежить в `app.state`?

??? question "Подумай: хто, крім ендпоінтів, користується клієнтом Redis у `news_hub`? І чи може він отримати залежність через `Depends`?"
    Middleware `rate_limit`. Він обгортає **кожен** запит і рахує його в Redis ще до того, як FastAPI почне розбирати залежності ендпоінта:

    ```python title="news_hub/middleware.py (фрагмент)"
    async def rate_limit(request: Request, call_next: CallNext) -> Response:
        ...
        limiter = RateLimiter(get_redis(request))
    ```

    ```python title="news_hub/cache.py (фрагмент)"
    def get_redis(request: Request) -> "Redis":
        redis: Redis = request.app.state.redis
        return redis
    ```

    `Depends` працює лише для ендпоінтів (і їхніх залежностей). Middleware — це шар **навколо** маршрутизації: у нього є лише `request`, і жодного розв'язання залежностей. Тому ресурс, спільний для middleware, фонових задач і ендпоінтів, свідомо лишається в `app.state`: його створює `lifespan`, а кожен бере через `request.app.state`. Ендпоінти отримують той самий клієнт через `Depends(get_redis)` — так його легко підмінити в тестах.

Для тестів це означає: `aclient` мусить запустити `lifespan` сам, бо саме він наповнює `app.state`.

Як іде один тест з `aclient` — від старту до зупинки:

```mermaid
sequenceDiagram
    participant T as тест-корутина
    participant F as фікстура aclient
    participant A as FastAPI app
    participant R as fakeredis
    F->>A: lifespan_context: старт
    A->>R: make_redis → app.state.redis
    F->>R: await flushdb()
    F-->>T: yield AsyncClient
    T->>A: await aclient.get("/api/news")
    A->>R: GET news:version, GET ключа кешу
    A-->>T: 200, X-Cache: MISS
    T->>R: await app.state.redis.get(...)
    Note over T,R: один цикл подій: без portal
    F->>A: lifespan_context: зупинка
```

## Результат: три тести { #result }

```python title="tests/integration/test_async_api.py (фрагмент)"
pytestmark = pytest.mark.asyncio


async def test_same_api_async(aclient: httpx.AsyncClient) -> None:
    assert (await aclient.get("/health")).json() == {"status": "ok"}
    created = await aclient.post("/api/news", json={"title": "Уряд затвердив новий бюджет на рік",
                                                    "url": "https://www.rbc.ua/ukr/news/budget-1.html"})
    assert created.status_code == 201
    assert (await aclient.get("/api/news/count")).json() == {"count": 1}


async def test_cache_state_is_awaited_directly(aclient: httpx.AsyncClient) -> None:
    """Без portal: той самий Redis-клієнт, що в застосунку, — просто await."""
    assert (await aclient.get("/api/news")).headers["X-Cache"] == "MISS"
    assert (await aclient.get("/api/news")).headers["X-Cache"] == "HIT"
    assert await app.state.redis.get("news:version") is None                  # записів ще не було
    await aclient.post("/api/scrape", json={"source": "snapshot"})
    assert await app.state.redis.get("news:version") == "1"
```

`pytestmark = pytest.mark.asyncio` на рівні модуля ставить маркер усім тестам файлу — не треба писати `@pytest.mark.asyncio` над кожним.

Перший тест повторює запити із синхронних тестів (`/health`, `POST /api/news` → `201`, `/api/news/count`): клієнт інший, а відповіді ті самі. Другий робить те, для чого раніше був потрібен `portal`: читає версію кешу прямо з Redis застосунку і бачить, як запис новин її змінює (інвалідація з [кроку 4](../04_middleware_redis/cache.md)).

```text
$ pytest -q -p no:cacheprovider tests/integration/test_async_api.py
...                                                                      [100%]
3 passed in 0.40s
```

## Зміна 3: rate limit під одночасними запитами { #rate-limit }

Тепер головне — те, заради чого ми все це робили:

```python title="tests/integration/test_async_api.py (фрагмент)"
async def test_concurrent_requests_hit_rate_limit_exactly(aclient: httpx.AsyncClient) -> None:
    total = RATE_LIMIT_REQUESTS * 2
    responses = await asyncio.gather(*(aclient.post("/api/scrape", json={"source": "ftp"}) for _ in range(total)))
    statuses = sorted(r.status_code for r in responses)
    assert statuses == [422] * RATE_LIMIT_REQUESTS + [429] * RATE_LIMIT_REQUESTS
    assert await app.state.redis.get("rate:scrape:127.0.0.1") == str(total)
```

`RATE_LIMIT_REQUESTS` — 5 (`middleware.py`), тож тест шле 10 запитів одночасно. Рівно 5 мають пройти далі, решта — отримати `429`. `sorted` потрібен, бо одночасні відповіді приходять у довільному порядку.

??? question "Подумай: тіло `{"source": "ftp"}` неправильне — такого джерела немає. Навіщо тест навмисно шле поганий запит, і чому очікує `422`, а не `200`?"
    Відповідь `422` доводить порядок: rate limit рахує запит **до** перевірки тіла. Middleware спрацьовує раніше за валідацію, тож навіть помилковий запит з'їдає одну спробу з п'яти. Інакше сервер можна було б засипати помилковими запитами без жодних обмежень — кожен коштує роботи на розбір і валідацію.

    А ще неправильне тіло робить тест дешевим: жоден запит не дійде до справжнього збору новин. Останній рядок тесту доводить, що лічильник порахував усі 10 — і ті 5, що пройшли, і ті 5, що отримали `429`.

Атомарність тут забезпечує транзакція `MULTI … EXEC` з кроку 4: «+1 і дізнатися результат» — одна дія:

```python title="news_hub/middleware.py (фрагмент)"
async with self._redis.pipeline(transaction=True) as pipe:      # MULTI … EXEC: разом або ніяк
    pipe.incr(key)
    pipe.expire(key, self.window, nx=True)                        # TTL лише новому ключу
    pipe.ttl(key)
    count, _, ttl = await pipe.execute()
```

!!! warning "На fakeredis цей тест не доводить атомарність"
    fakeredis не віддає керування циклу подій між командами, тож гонки на ньому не буває: цей тест пройшов би і з «наївним» лічильником `GET` → `SET`. Розбір і прогін на справжньому Redis — у розділі [Межа фейку](fake_server.md#fakeredis-limit). Тому для цього тесту справжній прогін — `TEST_REDIS_URL=redis://localhost:6379/15 pytest`.

## Коли що брати { #when }

| | `TestClient` | `httpx.AsyncClient` + `ASGITransport` |
|---|---|---|
| тест | звичайна функція | корутина, `@pytest.mark.asyncio` |
| `lifespan` | запускає сам (`with TestClient(app)`) | запускаєш сам (`app.router.lifespan_context`) |
| Redis / база в тесті | `client.portal.call(redis.get, …)` | `await redis.get(…)` |
| одночасні запити | ні, по одному | `asyncio.gather` |
| коли | більшість тестів API | конкурентність, async-стан застосунку |

У кроці 5 обидва клієнти живуть поруч: 34 тестові функції в `test_api.py`, `test_crud.py` і `test_redis.py` (з параметризацією — 41 тест) лишились на `TestClient`, три нові — на `aclient`. Переписувати робочі синхронні тести немає потреби.

??? question "Подумай: якщо `AsyncClient` уміє все, що `TestClient`, і більше — чому б не перевести на нього всі тести?"
    Бо «вміє більше» — не те саме, що «краще для кожного тесту». Синхронний тест простіший: немає `async`, `await`, маркера, немає ризику забути `await` і перевіряти корутину замість відповіді. Для «надіслав запит — перевірив відповідь» `TestClient` повністю достатній. Асинхронний клієнт беремо там, де без нього не обійтися: одночасні запити і прямий `await` до стану застосунку.

## Правило { #rule }

!!! tip "Правило"
    Тест API за замовчуванням — `TestClient`. Коли треба одночасні запити або `await` до стану застосунку, бери `httpx.AsyncClient` з `ASGITransport` і запускай `lifespan` сам. Спільну підготовку бази й підміни тримай в одному місці (`TestDatabase`), щоб обидва клієнти бачили той самий застосунок.

## Підсумок { #summary }

1. **`TestClient` синхронний:** запити по одному, до стану застосунку — через `portal.call`.
2. **ASGI-застосунок — це async-функція** `app(scope, receive, send)`. `httpx.ASGITransport` викликає її замість мережі.
3. **Виклик запиту не запускає `lifespan`.** Його запускає сервер; у тесті з `AsyncClient` — ти сам, через `app.router.lifespan_context(app)`.
4. **Redis в `app.state` — свідомо:** ним користується middleware, а middleware не має `Depends`.
5. **Одночасні запити — `asyncio.gather`:** 10 запитів → `[422]*5 + [429]*5`. Атомарність доводить лише справжній Redis.

## Перевір себе { #check }

1. Чому тест не може просто написати `await app.state.redis.get(...)`, коли працює з `TestClient`?
2. Що робить `httpx.ASGITransport`, якщо не відкриває з'єднання?
3. Без `lifespan_context` тест падає з `AttributeError: 'State' object has no attribute 'redis'`. Чому саме так?
4. Чому клієнт Redis не можна зробити `Depends(get_redis, scope="lifespan")`, як сховище в кроці 1?
5. Чому в тесті rate limit статуси сортуються перед порівнянням?

??? success "Відповіді"

    1. Redis-клієнт належить циклу подій застосунку, який крутиться в іншому потоці. Корутину цього клієнта треба виконати в його циклі — для цього `client.portal.call(...)`.
    2. Складає ASGI-`scope` із запиту, викликає `app(scope, receive, send)` і збирає відповідь з повідомлень `send` — те саме, що ми робили вручну в простому Python.
    3. `app.state.redis` створює `lifespan`. `ASGITransport` лише обробляє запити, старт застосунку він не запускає, тож атрибута `redis` у `app.state` немає.
    4. Бо клієнтом користується middleware `rate_limit`, а middleware не розв'язує залежностей — у нього є лише `request`. Спільний ресурс лежить в `app.state`, а ендпоінти беруть його через звичайний `Depends(get_redis)`.
    5. `asyncio.gather` повертає відповіді в порядку запитів, але **який** із запитів пройде першим до лічильника — випадковість. П'ять `422` можуть опинитися на будь-яких позиціях; після сортування список завжди однаковий.

**Далі:** [pytest-cov: як читати звіт покриття і гілок](coverage.md) — червоні рядки як питання. У нас уже 92 тести, і кожен розділ знаходив нову помилку. Але чи є ще код, якого не виконує жоден тест? Відповідь дасть звіт покриття — якщо правильно його налаштувати.

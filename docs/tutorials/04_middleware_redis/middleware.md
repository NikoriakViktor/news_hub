---
title: "FastAPI logging middleware: request ID і час запиту"
description: "Як написати middleware для журналу у FastAPI: X-Request-ID, X-Process-Time, рядок журналу на кожен запит, порядок шарів і коли краще Depends."
---

# FastAPI logging middleware: request ID і час запиту

**Коротко.** Щоб записувати кожен запит, додай middleware: до `call_next` створи ID запиту й запам'ятай час, після запиши метод, адресу, код і тривалість. ID поверни в заголовку `X-Request-ID`, тоді за ним легко знайти запит у журналі. Цей шар реєструй останнім, щоб він був зовнішнім.

[Передбач, коли журнал побачить 429](../../06_middleware_cache_jobs/middleware.md#composition). Знайди відповідний порядок шарів у коді цього кроку.

> Крок 4 · розділ 1 з 4. Код: [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/middleware.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/api.py).
> Теорія: [Частина VI. Middleware, кеш і фонові задачі](../../06_middleware_cache_jobs/README.md).

> **Що ти винесеш з цього розділу.** Ти напишеш **middleware** — функцію, через яку проходить кожен запит і кожна відповідь. Ти позначиш кожен запит ідентифікатором, виміряєш час обробки й запишеш рядок журналу, не чіпаючи жодного ендпоінта. Ти зрозумієш, як кілька middleware вкладаються одне в одне, чому порядок реєстрації має значення і коли замість middleware краще взяти `Depends`.

## Історія: «інколи стрічка гальмує» { #story }

Користувач пише в підтримку: «Учора ввечері стрічка кілька разів відкривалась секунди по три. Зазвичай — миттєво». Розробниця відкриває журнал сервера кроку 3. Там лише рядки uvicorn, і всі однакові:

```text
INFO:     127.0.0.1:56614 - "GET /health HTTP/1.1" 200 OK
```

Тільки замість `/health` — тисячі `GET /api/news`, і всі `200 OK`.

??? question "Подумай: чого бракує в цьому журналі, щоб знайти саме ті повільні запити?"
    Двох речей:

    1. **Часу обробки.** Рядок каже, що запит завершився успішно, але не каже, скільки він тривав. Повільний і швидкий виглядають однаково.
    2. **Позначки запиту.** Навіть знайшовши підозрілий рядок, його не зв'язати з тим, що бачив клієнт, і з іншими записами про той самий запит.

    Обидві речі потрібні для **кожного** запиту, а не для одного ендпоінта. Де їх додати — тема цього розділу.

## Задача { #task }

Є речі, що стосуються **всіх** ендпоінтів одразу:

- позначити кожен запит, щоб потім знайти його в журналі;
- виміряти, скільки він обробляється;
- записати рядок журналу «метод, шлях, статус, час»;
- далі в цьому кроці — обмежити частоту запитів і скинути кеш після запису.

Копіювати це в кожен із 13 ендпоінтів — гарантовано забути в чотирнадцятому. Потрібне одне місце, через яке проходить кожен запит.

## Ідея: прохідна на вході { #idea }

Уяви велику будівлю з прохідною. Кожен, хто заходить, проходить повз чергового. Черговий видає перепустку з номером і записує час входу. Коли людина виходить, черговий записує час виходу. Відділи всередині будівлі про чергового нічого не знають і нічого для нього не роблять.

??? question "Подумай: черговий може й не пустити людину всередину. А що, якщо на вході стоять кілька постів один за одним — охорона, реєстрація, гардероб? У якому порядку їх проходять на вході і на виході?"
    На вході — від зовнішнього до внутрішнього: охорона, реєстрація, гардероб, потім відділ. На виході — у **зворотному** порядку: гардероб, реєстрація, охорона. Хто стоїть ближче до дверей, той бачить людину першим на вході й останнім на виході.

    А якщо охорона не пустила, людина не дійде ні до реєстрації, ні до гардероба. Реєстрація про таку людину просто не знатиме. Запам'ятай це: [нижче](#wrong-order) саме так «зникнуть» запити з журналу.

Middleware — це такі пости на вході до застосунку. Кожен може щось зробити **до** ендпоінта, **після** нього або взагалі не пустити запит далі.

## Зміна: функція з `call_next` { #change }

**Middleware** — функція, через яку проходить **кожен** запит до ендпоінта і **кожна** відповідь після нього. Ендпоінти про неї не знають.

```python title="news_hub/middleware.py (фрагмент)"
CallNext = Callable[[Request], Awaitable[Response]]


async def request_context(request: Request, call_next: CallNext) -> Response:
    """Найзовнішній шар: бачить увесь час обробки, зокрема інших middleware."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:8]
    request.state.request_id = request_id          # для internal_error: і відповідь 500 матиме X-Request-ID
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as error:
        logger.error("%s %s %s → 500 %s", request_id, request.method, request.url.path, type(error).__name__)
        raise                                      # далі — internal_error; трасу пише сервер
    elapsed_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time"] = f"{elapsed_ms:.1f}ms"
    logger.info("%s %s %s → %s %.1f ms", request_id, request.method, request.url.path,
                response.status_code, elapsed_ms)
    return response
```

Функція отримує два аргументи. `request` — запит, який щойно прийшов. `call_next` — функція «передай далі». Рядок `await call_next(request)` ділить middleware на дві половини: до нього — робота **на вході**, після нього — робота **на виході**.

??? question "Подумай: `start` береться до `call_next`, а `elapsed_ms` — після. Що саме тоді вимірює `X-Process-Time`: лише роботу ендпоінта чи щось більше?"
    Усе, що сталося всередині `call_next`: інші middleware, які стоять глибше, залежності, сам ендпоінт і COMMIT у `get_db`. `request_context` — найзовнішній шар, тому його час — це майже повний час обробки запиту сервером.

| Запис | Що означає |
|---|---|
| код до `await call_next(request)` | виконується **до** ендпоінта: запит уже є, відповіді ще немає |
| `await call_next(request)` | «передай запит далі» — наступному middleware, а останній — ендпоінту; повертає готову відповідь |
| код після `call_next` | виконується **після** ендпоінта: можна читати статус і дописувати заголовки |
| не викликати `call_next` | ендпоінт не виконається; middleware відповідає сам — так працює [rate limit](rate_limit.md) |
| `X-Request-ID` | позначка запиту: клієнт може передати свою, інакше генеруємо 8 символів з `uuid4` |
| `X-Process-Time` | скільки сервер обробляв запит, у мілісекундах |
| `request.state.request_id` | id запиту для обробника `internal_error` (нижче): `request.state` — спільний для всіх шарів одного запиту |
| `except Exception` … `raise` | виняток глибше: рядок журналу з id і назвою винятку, а сам виняток летить далі — до `internal_error` |

Ще кілька деталей коду:

- `uuid.uuid4().hex[:8]` — випадковий унікальний ідентифікатор, з якого беремо перші 8 шістнадцяткових символів. Для пошуку в журналі цього досить.
- `time.perf_counter()` — годинник для вимірювання проміжків часу. Він не показує «котра година», зате точний і не стрибає, коли системний час підводять.
- Заголовки з префіксом `X-` — нестандартні, їх придумує сам застосунок. Клієнт отримує їх разом з відповіддю.

За `X-Request-ID` у журналі знаходять усе, що стосується одного запиту. Якщо клієнт (інший сервіс, проксі) уже позначив запит, ми зберігаємо його позначку — тоді один і той самий id видно в журналах усіх сервісів, через які пройшов запит.

Найбільше id потрібен саме тоді, коли щось зламалося. Але необроблений виняток пролітає повз рядки після `call_next`, і відповідь `500` формує вже Starlette — у найзовнішньому шарі `ServerErrorMiddleware`, куди наші middleware не дотягуються. Тому `500` будує обробник винятків, який Starlette викликає саме там:

```python title="news_hub/middleware.py (фрагмент)"
async def internal_error(request: Request, error: Exception) -> Response:
    """Необроблений виняток → 500 з X-Request-ID; реєстрація — app.add_exception_handler(Exception, …).

    Обробник для Exception Starlette викликає в найзовнішньому шарі (ServerErrorMiddleware), уже після всіх
    middleware, а потім однаково передає виняток далі: сервер пише трасу в журнал, TestClient показує його в
    тесті. Клієнту — лише загальна фраза й id, за яким трасу знаходять у журналі.
    """
    request_id: str = getattr(request.state, "request_id", None) or uuid.uuid4().hex[:8]
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"},
                        headers={"X-Request-ID": request_id})
```

```python title="news_hub/api.py (фрагмент)"
app.middleware("http")(request_context)
app.add_exception_handler(Exception, internal_error)   # 500 теж з X-Request-ID (див. internal_error)
```

Сервер кроку з базою, якої немає (`DATABASE_URL=sqlite+aiosqlite:////nonexistent-dir/news.db`), запит з `X-Request-ID: err42`:

```text
500 {'detail': 'Internal Server Error'} X-Request-ID: err42
```

Журнал сервера (траса скорочена):

```text
19:24:11 ERROR news_hub: err42 GET /api/news/count → 500 OperationalError
INFO:     127.0.0.1:37252 - "GET /api/news/count HTTP/1.1" 500 Internal Server Error
ERROR:    Exception in ASGI application
Traceback (most recent call last):
  ...
sqlalchemy.exc.OperationalError: (sqlite3.OperationalError) unable to open database file
```

Клієнт бачить лише `err42` і загальну фразу; причина — у журналі поруч з тим самим id. У тестах виняток, як і раніше, летить прямо в тест (`TestClient` за замовчуванням), а відповідь, яку отримав би клієнт, видно з `TestClient(app, raise_server_exceptions=False)`. Тест — `test_unhandled_error_is_500_with_request_id` у [`tests/test_redis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/tests/test_redis.py).

### Журнал: `setup_logging` { #logging }

`logger.info(...)` сам нічого не друкує: uvicorn налаштовує лише свої логери (`uvicorn`, `uvicorn.access`). Тому в `lifespan` з'явився виклик `setup_logging()`:

```python title="news_hub/api.py (фрагмент)"
def setup_logging() -> None:
    """uvicorn налаштовує лише свої логери; без цього рядки журналу news_hub нікуди не потрапили б."""
    logger = logging.getLogger("news_hub")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
```

Кілька слів про модуль `logging`. **Логер** — об'єкт з іменем (`news_hub`), якому код передає повідомлення. **Обробник** (handler) вирішує, куди повідомлення піде: `StreamHandler` друкує в консоль. **Форматер** задає вигляд рядка: час, рівень, ім'я логера, текст. **Рівень** `INFO` означає «друкувати звичайні повідомлення і все серйозніше»; `WARNING` і `ERROR` теж пройдуть.

`if not logger.handlers` — щоб повторний запуск `lifespan` (кожен `with TestClient(app)` у тестах) не додавав другий обробник і рядки не дублювались.

## Зміна: реєстрація і порядок { #order }

!!! tip "Інтерактивна схема"
    [Шлях одного запиту у FastAPI: middleware, роутер, залежності, Pydantic, 200 / 422 / 404 / 429](../../interactive/fastapi_request_flow.html){ target=_blank }

У `api.py` три middleware реєструються одразу після створення застосунку. Порядок має значення:

```python title="news_hub/api.py (фрагмент)"
# Middleware: останній зареєстрований — зовнішній. Запит іде request_context → rate_limit → invalidate_cache
# → ендпоінт, відповідь — у зворотному порядку.
app.middleware("http")(invalidate_cache)
app.middleware("http")(rate_limit)
app.middleware("http")(request_context)
```

`app.middleware("http")` — той самий декоратор, що `@app.middleware("http")` над функцією, лише викликаний явно: функції лежать в окремому модулі `middleware.py`, а тут видно весь ланцюг і його порядок в одному місці.

??? question "Подумай: `invalidate_cache` зареєстровано першим, `request_context` — останнім. Який з них зустріне запит першим?"
    `request_context`. Кожна нова реєстрація **обгортає** все, що було зареєстровано раніше. Тож останній зареєстрований стає найзовнішнім: він першим бачить запит і останнім — відповідь.

Middleware вкладаються одне в одне, як шари цибулі. Запит іде всередину, відповідь — назовні у зворотному порядку. Покроково — один `POST /api/news` через три шари (id, час і номер версії — приклад значень):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph M1 ["1. request_context — вхід"]
        direction LR
        a1["X-Request-ID = 7f3a9c21<br>start = 0 ms"]
    end
    subgraph M2 ["2. rate_limit"]
        direction LR
        b1{"POST /api/scrape*?"} -- ні --> b2["пропустити<br>call_next"]
    end
    subgraph M3 ["3. invalidate_cache — вхід"]
        direction LR
        c1["нічого до ендпоінта<br>call_next"]
    end
    subgraph E ["4. ендпоінт create_news + get_db"]
        direction LR
        e1["INSERT"] --> e2["COMMIT<br>до відповіді"] --> e3["201"]
    end
    subgraph M3b ["5. invalidate_cache — вихід"]
        direction LR
        d1{"запис і статус < 400?"} -- так --> d2["INCR news:version<br>1 → 2"]
    end
    subgraph M1b ["6. request_context — вихід"]
        direction LR
        f1["X-Process-Time = 9.8ms<br>рядок журналу"]
    end
    M1 --> M2 --> M3 --> E --> M3b --> M1b

    class a1,c1,f1,b2,e1,e3 step
    class b1,d1 decision
    class e2 warning
    class d2 success
```

Пройдімо схему крок за кроком:

1. `request_context` видає запиту id і запускає годинник, потім викликає `call_next`.
2. `rate_limit` перевіряє, чи це `POST /api/scrape*`. Ні — пропускає запит далі без жодної роботи.
3. `invalidate_cache` на вході нічого не робить і одразу передає запит далі.
4. Ендпоінт `create_news` робить `INSERT`, а `get_db` — COMMIT, ще до того, як відповідь вийде назовні. Відповідь — `201`.
5. `invalidate_cache` бачить: це запис і статус менший за `400`. Отже, дані в базі змінились, і він збільшує версію кешу.
6. `request_context` зупиняє годинник, дописує заголовки й пише рядок журналу.

Чому саме такий порядок:

| Шар | Чому тут |
|---|---|
| `request_context` — зовнішній | його час включає всі інші шари; заголовки й рядок журналу отримує **кожна** відповідь, зокрема `429` від rate limit |
| `rate_limit` — посередині | відкидає зайве якомога раніше: на `429` не виконуються ні `invalidate_cache`, ні ендпоінт, ні база |
| `invalidate_cache` — внутрішній | бачить відповідь ендпоінта одразу, коли COMMIT уже відбувся ([чому це важливо](cache.md#commit)) |

## Результат: заголовки і журнал { #result }

Сервер кроку (`uvicorn news_hub.api:app`, Redis 7, база SQLite). Надішлемо два запити до `/health`: перший без заголовка `X-Request-ID`, другий — зі своїм значенням `step-04`:

```python
import httpx

api = httpx.Client(base_url="http://127.0.0.1:8000")
for headers in ({}, {"X-Request-ID": "step-04"}):
    response = api.get("/health", headers=headers)
    print(response.status_code, response.headers["X-Request-ID"], response.headers["X-Process-Time"])
```

??? question "Подумай: що опиниться в `X-Request-ID` у кожній із двох відповідей? І чи отримаєш ти ті самі значення, якщо запустиш код ще раз?"
    ```text
    200 dda0826d 16.0ms
    200 step-04 1.5ms
    ```

    У першій відповіді — випадковий id з 8 символів, у другій — той, що надіслав клієнт. Повторний запуск дасть інший випадковий id та інший час, а `step-04` лишиться `step-04`. Ось ще один запуск того самого коду:

    ```text
    200 2268da05 0.8ms
    200 step-04 0.3ms
    ```

У консолі сервера — рядок журналу `news_hub` поруч із рядком uvicorn:

```text
21:09:17 INFO news_hub: dda0826d GET /health → 200 16.0 ms
INFO:     127.0.0.1:56614 - "GET /health HTTP/1.1" 200 OK
21:09:17 INFO news_hub: step-04 GET /health → 200 1.5 ms
INFO:     127.0.0.1:56614 - "GET /health HTTP/1.1" 200 OK
```

- Без заголовка id згенерований (`dda0826d`), з заголовком — той, що прислав клієнт (`step-04`).
- Час — приклад, залежить від машини; перший запит після старту зазвичай повільніший за наступні.
- У рядку `news_hub` є id, а в рядку uvicorn — ні. Саме id зв'язує журнал із відповіддю, яку бачив клієнт.

Повернімось до [історії](#story). Тепер у журналі є і час, і позначка. Повільні запити знаходяться пошуком за числом мілісекунд, а якщо клієнт повідомить `X-Request-ID` зі своєї відповіді — за точним id.

## Middleware чи `Depends` { #middleware-vs-depends }

Обидва виконують код «до ендпоінта». Різниця — у тому, що вони бачать.

??? question "Подумай: залежність `get_db` теж має код «до» (відкрити сесію) і «після» (`yield`, потім COMMIT). Чому тоді журнал і час не зробили залежністю?"
    Залежність працює лише для тих ендпоінтів, які її оголосили. А запит на неіснуючий шлях (`404`) чи з неправильними даними (`422`) до ендпоінта не доходить — і залежність для нього не виконається. Журнал же має бачити **кожен** запит, зокрема ці. До того ж залежність не може дописати заголовок у готову відповідь.

| | Middleware | `Depends` |
|---|---|---|
| для яких запитів | **усіх**, зокрема `404` на неіснуючий шлях і `422` | лише для ендпоінтів, що її оголосили |
| що бачить | сирий `Request` і готовий `Response` | розібрані параметри, тіло, інші залежності |
| може змінити відповідь | так: заголовки, статус, власна відповідь | ні, лише кинути `HTTPException` |
| коли код «після» | коли відповідь готова, після COMMIT у `get_db` (`scope="function"`) | після `yield` |
| у `/docs` | не видно | параметри залежності видно в схемі |

Тому журнал, час, ліміт за адресою й інвалідація кешу — middleware; сесія бази, репозиторій, кеш як об'єкт (`CacheDep`) — залежності.

!!! note "Middleware в FastAPI бувають двох видів"
    `@app.middleware("http")` — функція з `call_next`, як тут: просто писати й читати. Класи на рівні ASGI (`app.add_middleware(CORSMiddleware, ...)`) — швидші й працюють і з WebSocket, але складніші. Приклад готового класу — [Помилка CORS у FastAPI: що це і як виправити](../../06_middleware_cache_jobs/cors.md).

**ASGI** — стандарт, за яким сервер (uvicorn) розмовляє з Python-застосунком (FastAPI). Middleware на рівні ASGI працює з «сирими» повідомленнями цього стандарту, тому він швидший, але писати його складніше.

## Пастки { #mistakes }

Чотири справи, які трапляються з middleware найчастіше.

### Справа 1: переплутали порядок { #wrong-order }

Той самий застосунок, але `request_context` зареєстровано **першим** — тепер він найвнутрішній, а `rate_limit` — зовнішній. Шостий `POST /api/scrape` поспіль (ліміт — 5):

```python
app.middleware("http")(request_context)      # першим → найвнутрішній
app.middleware("http")(invalidate_cache)
app.middleware("http")(rate_limit)           # останнім → зовнішній
```

??? question "Подумай: `rate_limit` відмовив шостому запиту кодом `429`. Чи буде в цій відповіді `X-Request-ID`? Чи з'явиться рядок журналу від `request_context`?"
    ```text
    429 X-Request-ID: None | X-Process-Time: None
    ```

    Ні того, ні іншого. Згадай охорону з [ідеї](#idea): хто не пройшов охорону, до реєстрації не дійде.

`rate_limit` відповів `429`, не викликавши `call_next`, — до `request_context` запит не дійшов. Відповідь без id, без часу, без рядка журналу: якраз ті запити, які найцікавіше розслідувати, стали невидимими. З правильним порядком той самий `429` має обидва заголовки:

```text
429 {'X-Request-ID': '8afd252c', 'X-Process-Time': '0.8ms', 'Retry-After': '60', 'X-RateLimit-Remaining': '0'}
```

Повторний запуск через `TestClient` дав ті самі рядки (лише інший id і час). У консолі в обох випадках є попередження від самого `rate_limit`, бо воно пишеться всередині нього:

```text
03:29:14 WARNING news_hub: rate limit: testclient count=6
```

`testclient` — це адреса, яку `TestClient` підставляє замість IP-адреси клієнта. Але рядка `INFO news_hub: <id> POST /api/scrape → 429 …` за неправильного порядку немає: його пише `request_context`, а до нього запит не дійшов.

**Правило:** найзовнішнім ставиться той шар, який мусить побачити **кожну** відповідь. Останній зареєстрований — зовнішній.

### Справа 2: забули `return response` { #no-return }

Хтось написав власний middleware і забув останній рядок:

```python
from fastapi import FastAPI
from fastapi.testclient import TestClient

app = FastAPI()


@app.middleware("http")
async def timing(request, call_next):
    response = await call_next(request)
    response.headers["X-Process-Time"] = "1.0ms"
    # забули return response


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


client = TestClient(app, raise_server_exceptions=False)
response = client.get("/health")
print(response.status_code, response.text)
```

??? question "Подумай: ендпоінт `/health` працює правильно і повертає `{"status": "ok"}`. Що отримає клієнт?"
    ```text
    500 Internal Server Error
    ```

    Функція без `return` повертає `None`. Замість відповіді сервер отримав «нічого» і не зміг нічого надіслати. У журналі сервера — кінець трасування:

    ```text
        await response(scope, wrapped_receive, send)
              ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    TypeError: 'NoneType' object is not callable
    ```

    Зверни увагу: ендпоінт виконався успішно. Зламався лише шар навколо нього, а клієнт бачить `500` на **кожен** запит застосунку.

    **Правило:** middleware завжди повертає відповідь: або ту, що дав `call_next`, або власну.

### Справа 3: рядків журналу немає { #no-logs }

Ти запустив застосунок у власному скрипті, без `with TestClient(app)` і без uvicorn. Запити проходять, заголовки `X-Request-ID` є, а рядків `news_hub` у консолі немає.

??? question "Подумай: `logger.info(...)` у `request_context` викликається. Куди тоді діваються рядки?"
    Їх нікому надрукувати. Обробник журналу додає `setup_logging()`, а його викликає `lifespan` — код старту застосунку. Без `lifespan` у логера `news_hub` немає обробника.

    **Правило:** запускай застосунок через `with TestClient(app)` або uvicorn, а у власному скрипті налаштуй журнал сам: `logging.basicConfig(level=logging.INFO)`. Цей рядок є і в [типових помилках](checkpoint.md#mistakes).

### Справа 4: `500` без `X-Request-ID` { #no-id-on-500 }

`request_context` ставить заголовок лише на відповідь, яку повернув `call_next`. Необроблений виняток пролітає повз, і `500` приходить без id — саме та відповідь, яку найважче потім знайти в журналі.

**Правило:** `500` будує обробник `app.add_exception_handler(Exception, internal_error)`, який бере id з `request.state` ([вище](#change)).

## Правило { #rule }

!!! tip "Правило"
    Те, що стосується кожного запиту (позначка, час, журнал, ліміти), — у middleware, а не в ендпоінтах. Найзовнішнім ставай той шар, який мусить побачити **кожну** відповідь, зокрема ті, що інші шари повернули самі. Останній зареєстрований — зовнішній.

## Підсумок { #summary }

1. Middleware — функція, через яку проходить кожен запит і кожна відповідь. Ендпоінти про неї не знають.
2. `await call_next(request)` ділить її на дві половини: до ендпоінта і після нього. Не викликати `call_next` — означає відповісти самому.
3. `X-Request-ID` і `X-Process-Time` разом з рядком журналу дозволяють знайти будь-який запит і його час.
4. Middleware вкладаються, як шари цибулі. Останній зареєстрований — зовнішній: він бачить запит першим, а відповідь — останнім.
5. Наскрізне (журнал, час, ліміт, скидання кешу) — у middleware. Те, що потрібно конкретним ендпоінтам (сесія, репозиторій), — у `Depends`.

## Перевір себе { #questions }

1. Клієнт надіслав запит на шлях, якого немає. Чи отримає відповідь `404` заголовок `X-Request-ID`? Чому?
2. Ти хочеш додати ще один middleware, який перевіряє ключ доступу і відповідає `401`. Де його зареєструвати відносно `request_context`, щоб відмови теж потрапляли в журнал?
3. Навіщо `setup_logging` перевіряє `if not logger.handlers`?
4. Чому `invalidate_cache` — найвнутрішній шар, а не зовнішній?

??? success "Відповіді"

    1. Так. `request_context` — middleware, а middleware працює для **всіх** запитів, зокрема тих, для яких не знайшлося ендпоінта.
    2. **До** `request_context`, тобто зареєструвати раніше за нього: тоді `request_context` лишиться зовнішнім і побачить і `401`. Якщо зареєструвати після, новий шар стане зовнішнім, і відмови будуть без id і без рядка журналу — як `429` у [справі 1](#wrong-order).
    3. `lifespan` виконується при кожному старті застосунку, зокрема в кожному `with TestClient(app)` у тестах. Без перевірки кожен старт додавав би ще один обробник, і кожен рядок друкувався б кілька разів.
    4. Він має побачити відповідь ендпоінта одразу після COMMIT і лише для запитів, які справді дійшли до ендпоінта. Відповіді `429` від `rate_limit` до нього не доходять — і правильно: запису не було.

**Далі:** [Як скинути кеш у Redis після запису: версія замість KEYS](cache.md). Тепер, коли кожен запит проходить через одне місце, можна поставити перед базою кеш: однакові запити отримуватимуть готову відповідь, а `invalidate_cache` скидатиме її після кожного успішного запису.

**Офіційна документація:** [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/) — код навколо кожного запиту; [Advanced Middleware](https://fastapi.tiangolo.com/uk/advanced/middleware/) — готові middleware.

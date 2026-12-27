---
title: "FastAPI middleware: порядок виконання і свій клас"
description: "Як працює middleware у FastAPI: три способи написати свій, порядок виконання, чому останній доданий зовнішній, чого він не бачить і коли краще Depends."
---

# FastAPI middleware: порядок виконання і свій клас

**Коротко.** Middleware у FastAPI загортає весь застосунок: код до `call_next` бачить запит, код після – відповідь. Доданий останнім стоїть зовні, тому виконується першим. Для правил одного ендпоінта бери `Depends`, а для високого навантаження пиши чистий ASGI-клас замість `BaseHTTPMiddleware`.

> **Що ти винесеш з цього розділу.** Ти побачиш, як один шматок коду — журнал, час обробки, ліміт — може спрацювати для **кожного** запиту, і жоден ендпоінт про нього не знатиме. Спершу зробимо це простим Python: функцією, що загортає іншу функцію. Потім — справжній middleware у FastAPI, трьома способами, з ціною кожного. Далі розберемо порядок шарів («останній доданий — зовнішній»), чого middleware не бачить (`500`, кінець стрімінгу, WebSocket), вбудовані middleware і ліміт розміру тіла `max_body_size`. Код: [`examples/cache_jobs/middleware_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/middleware_demo.py), [`examples/cache_jobs/plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/plain_python_demo.py), [`examples/fastapi_limits/body_limits_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_limits/body_limits_demo.py). Версії: FastAPI 0.168.1.

## Історія: «чому цього запиту немає в журналі?» { #story }

Дмитро пише бекенд News Hub — агрегатора новин. Тарас робить мобільний застосунок, який читає стрічку з його API. Одного ранку Тарас пише: «Учора ввечері застосунок кілька разів отримав помилку. Ось час. Що там було?»

Дмитро відкриває журнал і бачить лише частину запитів. Рядок журналу він додав у кожен ендпоінт вручну. Але `GET /api/newz` з одруківкою потрапив на `404` — ендпоінта немає, тож і рядка немає. А ще два ендпоінти, які він дописав пізно ввечері, журнал не пишуть узагалі: забув.

??? question "Подумай: де має жити код, який потрібен кожному запиту — навіть тому, для якого ендпоінта немає?"
    Не в ендпоінтах. Він має стояти **перед** ними, на шляху кожного запиту: запит заходить у цей код, той передає його далі, а відповідь повертається через нього ж назад. Тоді не можна «забути» його в новому ендпоінті, і `404` теж пройде крізь нього.

    Такий код називають **middleware** — «прошарок посередині»: між сервером, що прийняв HTTP-запит, і твоїми ендпоінтами.

## Спершу — простий Python { #plain-python }

Обійдемося без FastAPI. «Застосунок» — це функція: отримує шлях, повертає `(статус, тіло)`. Middleware — функція, яка **загортає** іншу функцію: робить щось до виклику, викликає, робить щось після. Ти вже знаєш цей прийом — це декоратор.

```python title="plain_python_demo.py (фрагмент)"
def router(path: str) -> tuple[int, str]:
    if path == "/news":
        return 200, "[новини]"
    if path == "/boom":
        raise RuntimeError("база недоступна")
    return 404, "немає"


def with_log(handler: Handler) -> Handler:
    def wrapper(path: str) -> tuple[int, str]:
        print(f"  log→ {path}")
        status, body = handler(path)          # передати далі, всередину
        print(f"  ←log {status}")
        return status, body
    return wrapper


def with_timing(handler: Handler) -> Handler:
    ...                                       # те саме: час до і після виклику


app = with_log(with_timing(router))           # log — зовнішній, timing — усередині
```

??? question "Подумай: у якому порядку з'являться рядки `log→`, `timing→`, `←timing`, `←log`? І що буде на `/boom`, де «база» кидає виняток?"
    ```text
    --- 1. middleware простим Python: функція, що загортає обробник
      log→ /news
      timing→
      ←timing 0.00ms
      ←log 200
    /news: (200, '[новини]')
      log→ /nope
      timing→
      ←timing 0.00ms
      ←log 404
    /nope: (404, 'немає')
      log→ /boom
      timing→
    /boom: виняток RuntimeError('база недоступна') — рядків «←timing» і «←log» немає
    ```

    Запит іде **всередину**: спершу зовнішня обгортка (`log`), потім внутрішня (`timing`), потім «ендпоінт». Відповідь іде **назовні** у зворотному порядку. `404` пройшов крізь обидва шари, як і `200`, — журнал його бачить.

    А на `/boom` виняток пролетів крізь обидві обгортки: код «після» не виконався, і рядка журналу немає. Запам'ятай це — у FastAPI буде те саме.

Ідея працює. Але простий Python тут лише модель. Справжній вебсервер приймає не рядок шляху, а HTTP-запит із заголовками й тілом, і віддає відповідь шматками. Писати таку обгортку вручну для кожного проєкту ніхто не хоче.

## Проблема { #problem }

Позначка запиту, час обробки, рядок журналу, ліміт частоти, стиснення, перевірка `Host` потрібні **кожному** запиту. Якщо копіювати їх в ендпоінти, частину забудуть, а `404` на неіснуючий шлях не потрапить у журнал узагалі. Для такого коду існує middleware. Але на практиці питань більше, ніж здається:

1. **Як саме писати?** У FastAPI три способи написати middleware, і вони відрізняються ціною та можливостями.
2. **У якому порядку?** Порядок шарів легко переплутати, і тоді журнал не бачить відмов від сусіднього шару.
3. **Що middleware не бачить?** Деяких відповідей він просто не бачить: `500`, кінця стрімінгу, WebSocket.

Як middleware News Hub пишуть і реєструють, показано на [кроці 4](../tutorials/04_middleware_redis/middleware.md). Тут розберемо, як це влаштовано загалом.

## Як це вирішує FastAPI { #solution }

Та сама обгортка, тепер для справжнього HTTP. FastAPI (точніше, Starlette, на якій він побудований) дає функції два аргументи: `request` — розібраний запит, і `call_next` — «передай далі, всередину». Те, що `call_next` повернув, — це відповідь, яку можна доповнити:

```python title="middleware_demo.py (фрагмент)"
async def timing_function(request: Request, call_next: CallNext) -> Response:
    start = time.perf_counter()
    response = await call_next(request)                     # усе, що всередині: інші шари, ендпоінт
    response.headers["X-Process-Time"] = f"{(time.perf_counter() - start) * 1000:.1f}ms"
    return response


app.middleware("http")(timing_function)                     # те саме, що @app.middleware("http") над функцією
```

Порівняй із `with_timing` з простого Python: «до», виклик того, що всередині, «після». Різниця лише в тому, що запит і відповідь тепер справжні, а FastAPI сам вставляє шар у ланцюжок для **кожного** запиту.

## Чому обгортки можна вкладати { #composition }

Тарас хоче бачити в журналі й запити, які відхилив ліміт. Дмитро пропонує два порядки. У якому з них запис про `429` зникне?

```python
def journal(app):
    def handle(allowed):
        status = app(allowed)
        events.append(status)
        return status
    return handle

def limit(app):
    def handle(allowed):
        return app(allowed) if allowed else 429
    return handle

def endpoint(allowed):
    return 200

events = []
assert limit(journal(endpoint))(False) == 429
assert events == []
assert journal(limit(endpoint))(False) == 429
assert events == [429]
```

Кожна обгортка приймає обробник і повертає обробник з тим самим способом виклику. Тому її результат можна передати наступній обгортці. Це **композиція**. Збереження інтерфейсу при додаванні поведінки — ідея патерна **Decorator**. Можливість обірвати шлях до наступного обробника споріднює приклад із **Chain of Responsibility**.

У справжньому ASGI замість `allowed` передаємо `scope, receive, send`. Екземпляр класу з `async def __call__` теж підходить. Статус надходить у події `http.response.start` через `send`. Щоб його записати, зовнішній шар обгортає `send` і передає подію далі. Коли обмежувач сам відправив `429`, роутер, залежності маршруту й ендпоінт не виконаються. Тому [Depends](../03_fastapi_core/dependencies.md) усередині маршруту не побачить цієї відмови.

### Та сама композиція у FastAPI { #real-stack }

Дмитро пробує це на готових шарах. `add_middleware` щоразу загортає застосунок, тож ці два записи будують ту саму цибулю:

```python
app = FastAPI()
app.add_middleware(GZipMiddleware)
app.add_middleware(TrustedHostMiddleware)
app.add_middleware(CORSMiddleware)

# та сама ідея без FastAPI-помічника (спрощено):
app = CORSMiddleware(TrustedHostMiddleware(GZipMiddleware(FastAPI())))
```

Справжній стек трохи довший: FastAPI додає свої шари. Ось що лежить у `app.middleware_stack` після першого запиту (FastAPI 0.168.4, Starlette 1.11.2):

```text
ServerErrorMiddleware > ExceptionTelemetryMiddleware > AppBodyLimitMiddleware > CORSMiddleware > TrustedHostMiddleware > GZipMiddleware > ExceptionMiddleware > AsyncExitStackMiddleware > APIRouter
```

Якщо ти вже знаєш ці ідеї з Python, ось де вони тут:

| Ідея | Де вона в middleware |
|---|---|
| функція як значення | `receive`, `send`, `call_next` передають аргументами |
| замикання | `send_wrapper` пам'ятає `start` і `send` |
| об'єкт, який можна викликати | `__call__` у [`TimingASGI`](#three-ways) |
| композиція | `self.app` — наступний шар |
| поліморфізм | усі шари мають той самий виклик `(scope, receive, send)` |

## Ментальна модель: цибуля { #mental-model }

!!! tip "Інтерактивна схема"
    [Шлях одного запиту у FastAPI: middleware, роутер, залежності, Pydantic, 200 / 422 / 404 / 429](../interactive/fastapi_request_flow.html){ target=_blank }

ASGI-застосунок — асинхронний виклик `await app(scope, receive, send)`. За ім’ям `app` може стояти функція або об’єкт із `__call__`. **ASGI** — домовленість між сервером (uvicorn) і застосунком: сервер викликає застосунок з описом запиту (`scope`), функцією «прочитати тіло» (`receive`) і функцією «відправити відповідь» (`send`). Middleware — такий самий застосунок, який отримує наступний шар у конструкторі й викликає його. Шари вкладені один в одного, як цибуля: запит іде всередину, відповідь — назовні тими самими шарами у зворотному порядку. Точно як `with_log(with_timing(router))`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. сервер (uvicorn)"]
        direction LR
        U["HTTP-запит"] --> SE["ServerErrorMiddleware<br>необроблений виняток → 500"]
    end
    subgraph S2 ["2. твої middleware: останній доданий — зовнішній"]
        direction LR
        B["B (додано останнім)"] --> C["C"] --> A["A (додано першим)"]
    end
    subgraph S3 ["3. ExceptionMiddleware"]
        direction LR
        EX["HTTPException, 404, 422<br>→ відповідь"]
    end
    subgraph S4 ["4. маршрутизатор і ендпоінт"]
        direction LR
        R["пошук маршруту<br>path_params"] --> E["залежності, ендпоінт"]
    end
    S1 --> S2 --> S3 --> S4

    class U,R,E step
    class SE error
    class B,C,A warning
    class EX success
```

??? question "Подумай: твої шари стоять між `ServerErrorMiddleware` і `ExceptionMiddleware`. Що з цього випливає для `404` і для `500`?"
    Три висновки з цієї схеми:

    1. **Middleware виконується до маршрутизації.** Він не знає, який ендпоінт спрацює, і не має `path_params`.
    2. **`HTTPException` обробляється всередині**, у `ExceptionMiddleware`. Тому твій middleware бачить `404` як звичайну відповідь.
    3. **Необроблений виняток пролітає крізь усі твої шари** аж до `ServerErrorMiddleware`, який стоїть зовні. Тому `500` твої middleware не бачать як відповідь — як `/boom` у простому Python.

## Три способи написати { #three-ways }

[`examples/cache_jobs/middleware_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/middleware_demo.py) пише заголовок часу обробки трьома способами:

```python title="middleware_demo.py (фрагмент)"
async def timing_function(request: Request, call_next: CallNext) -> Response:        # 1. функція
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Process-Time"] = f"{(time.perf_counter() - start) * 1000:.1f}ms"
    return response
app.middleware("http")(timing_function)


class TimingBase(BaseHTTPMiddleware):                                                # 2. клас із dispatch
    async def dispatch(self, request: Request, call_next: CallNext) -> Response:
        ...                                                                          # те саме тіло
app.add_middleware(TimingBase)


class TimingASGI:                                                                    # 3. чистий ASGI
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":                       # websocket, lifespan — пропускаємо як є
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":  # заголовки ще можна змінити
                elapsed = (time.perf_counter() - start) * 1000
                message.setdefault("headers", []).append((b"x-time-to-headers", f"{elapsed:.1f}ms".encode()))
            await send(message)

        await self.app(scope, receive, send_wrapper)
app.add_middleware(TimingASGI)
```

`@app.middleware("http")` — це скорочення: декоратор загортає функцію в `BaseHTTPMiddleware`. Обидва перші способи отримують `Request` і `call_next`, а чистий ASGI бачить сирі повідомлення протоколу: `http.response.start` із заголовками і кожен `http.response.body`.

Усі три шари роблять видиму роботу — ставлять заголовок:

```text
--- 1. той самий middleware трьома способами
function X-Process-Time=7.1ms  X-Time-To-Headers=None
base     X-Process-Time=1.5ms  X-Time-To-Headers=None
asgi     X-Process-Time=None  X-Time-To-Headers=1.4ms
```

??? question "Подумай: результат однаковий. Навіщо тоді три способи? Чи є в них різниця в ціні?"
    Є. Демо виконує 3000 запитів напряму в ASGI, без мережі, з кожним способом:

    ```text
    --- 2. ціна шару: 3000 запитів напряму в ASGI
    none         46 мкс на запит  (+0 мкс до застосунку без middleware)
    function    188 мкс на запит  (+141 мкс до застосунку без middleware)
    base        191 мкс на запит  (+145 мкс до застосунку без middleware)
    asgi         56 мкс на запит  (+10 мкс до застосунку без middleware)
    ```

    Абсолютні числа залежать від машини (на іншому запуску було `+96`, `+102` і `+9` мкс), а співвідношення між ними — ні: `call_next` перекладає відповідь через додатковий потік повідомлень, і це в кілька разів дорожче за чистий ASGI. Для API, де запит до бази триває мілісекунди, сто мікросекунд байдужі. Але коли шарів п'ять, а сервіс відповідає з кешу, різниця вже помітна.

| | `@app.middleware("http")` | `BaseHTTPMiddleware` | чистий ASGI |
|---|---|---|---|
| писати й читати | найпростіше | просто, є `__init__` для параметрів | складніше: повідомлення, `send_wrapper` |
| бачить | `Request`, готовий `Response` (заголовки, статус) | те саме | кожне повідомлення: заголовки, шматки тіла, `more_body` |
| WebSocket | ні | ні | так (`scope["type"] == "websocket"`) |
| `contextvars` | зміни всередині не видно зовнішнім шарам | те саме | працюють |
| ціна | ~+140 мкс у демо | ~+145 мкс | ~+10 мкс |
| коли брати | журнал, заголовки, ліміти в застосунку | те саме з параметрами | бібліотечні шари, стрімінг, WebSocket, гаряча доріжка |

Документація Starlette прямо попереджає про `contextvars`: зміни `ContextVar` усередині `BaseHTTPMiddleware` не поширюються назовні. `ContextVar` — змінна зі стандартної бібліотеки, у якої своє значення для кожного запиту. Це важливо для трасування й кореляції журналів, які тримають id запиту в `ContextVar`.

**Правило для початку:** пиши функцію з `@app.middleware("http")`. До чистого ASGI переходь, коли впираєшся в його межі: стрімінг, WebSocket, ціна на кожен запит.

## Порядок: останній доданий — зовнішній { #order }

У простому Python порядок був видно з коду: `with_log(with_timing(router))`. У FastAPI шари додають по одному, і порядок треба запам'ятати:

```python title="middleware_demo.py (фрагмент)"
app.middleware("http")(layer("A"))       # першим
app.add_middleware(ClassLayer)          # другим — декоратор і add_middleware в один список
app.middleware("http")(layer("B"))       # останнім → зовнішній
```

??? question "Подумай: A додано першим, B — останнім. Хто з них побачить запит першим?"
    B. Кожен новий шар загортає все, що було до нього, — як `with_log(...)` навколо вже готової обгортки:

    ```text
    --- 3. порядок: останній зареєстрований — зовнішній
    B→ C→ A→ ендпоінт ←A ←C ←B
    app.user_middleware: ['BaseHTTPMiddleware(middleware)', 'ClassLayer', 'BaseHTTPMiddleware(middleware)']
    ```

    (`C` — це `ClassLayer`.) Декоратор і `add_middleware` пишуть в один список `app.user_middleware`. Кожен новий шар Starlette вставляє **на початок** списку, тобто ззовні.

Як обирати порядок:

- **Зовні** — те, що мусить побачити кожну відповідь, зокрема ті, що повернули інші шари самі: позначка запиту й журнал, [Помилка CORS у FastAPI: що це і як виправити](cors.md#errors).
- **Далі** — те, що може відповісти саме, не пускаючи запит усередину: `TrustedHost`, rate limit, перевірка розміру тіла.
- **Ближче до ендпоінта** — те, що залежить від результату: інвалідація кешу після успішного запису.

Що буде, якщо поставити журнал усередину від rate limit, показано на [кроці 4](../tutorials/04_middleware_redis/middleware.md#wrong-order): `429` залишаються без позначки й без рядка журналу.

## Чого middleware не бачить { #blind-spots }

Демо має маршрут `/items/{item_id}`: `7` — є, `0` — `404` через `HTTPException`, `13` — необроблений виняток. І маршрут `/guarded`, де **сам middleware** кидає `HTTPException(401)`. Middleware друкує, що бачить до `call_next` і після.

??? question "Подумай: що побачить middleware на кожному з чотирьох запитів? Особливо — на `/items/13` і `/guarded`."
    ```text
    --- 4. чого middleware не бачить
    GET /items/7   → 200 X-Process-Time=2.4ms | {"id":7}
        до: path_params={} route=None
        після: 200 path_params={'item_id': '7'} route=/items/{item_id} _StreamingResponse
    GET /items/0   → 404 X-Process-Time=0.9ms | {"detail":"немає"}
        до: path_params={} route=None
        після: 404 path_params={'item_id': '0'} route=/items/{item_id} _StreamingResponse
    GET /items/13  → 500 X-Process-Time=None | Internal Server Error
        до: path_params={} route=None
    GET /guarded   → 500 X-Process-Time=None | Internal Server Error
        до: path_params={} route=None
    ```

    Чотири несподіванки — нижче по одній.

- **До `call_next` маршруту ще немає.** `path_params` порожні, `scope["route"]` — `None`. Після `call_next` маршрутизатор уже дописав їх у спільний `scope`, тож шаблон шляху (`/items/{item_id}`) можна взяти для метрик. Але **рішення «пускати чи ні» за маршрутом** middleware прийняти не може. Для цього є залежність.
- **`404` від `HTTPException`** middleware бачить як звичайну відповідь: вона сформована всередині.
- **Необроблений виняток (`/items/13`)** не повертається з `call_next` відповіддю, а **кидається**. Код після `call_next` не виконується: ні заголовка, ні рядка «після» в журналі. Тобто саме найважливіші для розслідування запити зникають з журналу. Це той самий `/boom` з [простого Python](#plain-python) — і саме ті запити, яких не знайшов Дмитро.
- **`HTTPException` у самому middleware (`/guarded`)** — це `500`, а не `401`. `ExceptionMiddleware` стоїть усередині й винятку з зовнішнього шару не ловить. Middleware, який хоче відмовити, **повертає** відповідь (`JSONResponse(status_code=401, ...)`), а не кидає виняток.

??? question "Подумай: як зробити, щоб `500` таки потрапляли в журнал, але відповідь `500` клієнту формував, як і раніше, `ServerErrorMiddleware`?"
    Загорнути `call_next` у `try/except`, записати й кинути виняток далі:

    ```python title="middleware_demo.py (фрагмент)"
    try:
        return await call_next(request)
    except Exception as error:                        # зафіксувати й кинути далі: 500 зробить ServerErrorMiddleware
        print(f"    журнал: {request.method} {request.url.path} → виняток {type(error).__name__} ...")
        raise
    ```

    ```text
        журнал: GET /boom → виняток RuntimeError за 1.6ms
    GET /boom з try/except у middleware → 500
    ```

    `raise` без аргументів кидає той самий виняток далі. Middleware не «ковтає» помилку й не вигадує свою відповідь — лише залишає слід у журналі.

### Тіло відповіді й стрімінг { #streaming }

**Стрімінг** — відповідь, яку сервер віддає шматками, поки ще рахує решту (`StreamingResponse`, SSE, великі файли).

```text
    тип відповіді в call_next: _StreamingResponse | є .body: False
--- 5. стрімінг: функція бачить лише заголовки, ASGI — кінець тіла
function заголовок: 2.4ms | тіло прийшло за 308ms
asgi     заголовок: 2.4ms | тіло прийшло за 306ms | ASGI до останнього шматка: 304ms
```

`call_next` завжди повертає `_StreamingResponse`, навіть для звичайного JSON, і `.body` у нього немає. Щоб прочитати тіло, доведеться пройти `body_iterator`, а потім зібрати нову відповідь. Тоді вся відповідь опиняється в пам'яті, а для справжнього стрімінгу клієнт нічого не отримає до кінця.

??? question "Подумай: ендпоінт стрімить три шматки по 100 мс. Чому функція-middleware поставила `X-Process-Time: 2.4ms`, а не ~300 мс?"
    Бо вона отримала відповідь з `call_next`, щойно були готові **заголовки**, а заголовок `X-Process-Time` мусить піти до тіла. Час до останнього шматка (304 мс) видно лише в чистому ASGI, де можна дочекатися `more_body=False`. Для SSE, завантаження файлів і довгих відповідей «час обробки» з функції-middleware означає лише час до першого байта.

### WebSocket { #websocket }

```text
--- 6. WebSocket: @app.middleware('http') його не бачить
middleware бачив: ['http /']
```

`BaseHTTPMiddleware` пропускає все, крім `scope["type"] == "http"`, без змін. Ліміти, журнал і перевірки для WebSocket робить чистий ASGI-шар або код самого ендпоінта ([Які бувають API](../01_http_and_rest/api_styles.md#security)).

## Middleware чи залежність { #middleware-vs-depends }

??? question "Подумай: адмін-ендпоінти мають перевіряти токен. Писати це в middleware з `if request.url.path.startswith("/api/admin")` чи залежністю?"
    Залежністю. Middleware не знає маршруту (див. [вище](#blind-spots)), тож перевірка за префіксом — це порівняння рядків до маршрутизації. Новий маршрут адміна без цього префікса пройде без перевірки. `/API/admin` і `//api/admin` теж її минають: сам FastAPI відповість на них `404`, але якщо проксі чи інший шар нормалізує шлях уже після перевірки, захисту немає. Залежність виконується для знайденого маршруту, бачить розібрані параметри, а її `HTTPException` обробляється як слід.

Головну таблицю наведено на [кроці 4](../tutorials/04_middleware_redis/middleware.md#middleware-vs-depends). Коротке правило: middleware для того, що стосується **кожного запиту, незалежно від маршруту** (журнал, позначка, заголовки, стиснення). Залежність для того, що потребує **маршруту або розібраних даних** (користувач, права, сесія бази). Якщо залежність потрібна всім ендпоінтам, її підключають на рівні застосунку чи роутера: `FastAPI(dependencies=[...])`, `APIRouter(dependencies=[...])` ([Залежності](../03_fastapi_core/dependencies.md#levels)). Тоді вона й далі працює лише для знайдених маршрутів і бачить `HTTPException`-обробники.

## Вбудовані middleware { #builtins }

Частину типових шарів писати не треба: вони вже є в Starlette і FastAPI.

```text
--- 7. вбудовані: GZip, TrustedHost, HTTPSRedirect
GET /small Accept-Encoding: gzip → content-encoding=None, байтів у мережі=25, після розпакування=25
GET /big   Accept-Encoding: gzip → content-encoding=gzip, байтів у мережі=476, після розпакування=3701
GET /big    без gzip у запиті → content-encoding=None, байтів=3701
Host: api.example.com   → 200 {"text":"коротко"}
Host: news.example.com  → 200 {"text":"коротко"}
Host: evil.test         → 400 Invalid host header
http://…/api/news?page=2 → 307 Location: https://api.example.com/api/news?page=2
https://…/api/news → 200
```

??? question "Подумай: чому `GZipMiddleware` не стиснув `/small`, хоча клієнт просив gzip?"
    Бо відповідь коротша за `minimum_size=500` байтів. Стискати 25 байтів марно: заголовки gzip і робота процесора коштують більше, ніж економія. А `/big` стиснувся з 3701 до 476 байтів.

| Middleware | Що робить | Нюанси |
|---|---|---|
| `GZipMiddleware(minimum_size=500)` | стискає відповідь, якщо клієнт надіслав `Accept-Encoding: gzip` | менше `minimum_size` байтів не стискає; `text/event-stream` за замовчуванням виключено. JSON стиснувся з 3701 до 476 байтів |
| `TrustedHostMiddleware(allowed_hosts=[...])` | `400 Invalid host header` для чужого `Host` | підтримує `*.example.com`; захищає від підміни `Host` у посиланнях (скидання пароля) і кеш-отруєння |
| `HTTPSRedirectMiddleware` | `http://` → `307` на `https://` з тим самим шляхом і запитом | за проксі, що знімає TLS, застосунок бачить `http` і зациклиться, якщо не довіряє `X-Forwarded-Proto` |
| `CORSMiddleware` | заголовки CORS і preflight | [окремий розділ](cors.md) |
| `RequestBodyLimitMiddleware(max_body_size=...)` | `413` для завеликого тіла | є в Starlette 1.10; у FastAPI 0.164+ зручніше `max_body_size` — з різними лімітами для роутерів і ендпоінтів ([нижче](#body-limit)) |
| `SessionMiddleware` | підписана cookie з сесією | потрібен `itsdangerous`; для JWT-API не потрібен. Підпис захищає від підробки, а не від читання: з cookie декодується `{"visits": 1}`. Секретів туди не клади; у Django за замовчуванням у cookie лише ключ, а дані в базі |
| `OpenTelemetryMiddleware` | трасування запитів (span на кожен запит) | потрібен `opentelemetry-api`; у Starlette 1.11 позначений як експериментальний |

Багато з цього можна зробити й у nginx: стиснення, HTTPS, розмір тіла, перевірку `Host`. Робити це двічі не треба. Обери одне місце й запиши, де саме.

### Сторонні пакети { #third-party }

Перш ніж ставити пакет, дивись на дату останнього релізу. Стан PyPI на 24 грудня 2026:

| Пакет | Для чого | Останній реліз |
|---|---|---|
| `asgi-correlation-id` | id запиту в журналах | 5.0.1, червень 2026 |
| `slowapi` | rate limit | 0.1.10, червень 2026 |
| `starlette-context` | дані запиту, доступні будь-де в коді | 0.5.1, лютий 2026 |
| `starlette-prometheus` | метрики | 0.10.0, вересень 2024 |
| `fastapi-cache2` | декоратор `@cache` | 0.2.2, липень 2024 |
| `starlette-csrf` | CSRF для форм із cookie | 3.0.0, червень 2023 |
| `asgi-ratelimit` | rate limit | 0.10.0, грудень 2022 |

!!! warning "Старий пакет тягне старі залежності"
    `pip install "fastapi-cache2[redis]"` поставив `redis` 4.6.0, а в ній немає `aclose()` — методу з сучасних прикладів. А без окремо встановленого `jinja2` пакет із новою Starlette не імпортувався взагалі. Тому в книзі кеш написано [на самому `redis-py`](caching.md).

## Ліміт тіла запиту: `max_body_size` { #body-limit }

Обмежити розмір тіла — типова робота для middleware: зупинити запит до того, як застосунок прочитає його в пам'ять. Інакше клієнт надішле гігабайт, і сервер слухняно його читатиме.

Starlette 1.10 має для цього `RequestBodyLimitMiddleware`. З FastAPI 0.164 той самий ліміт задається параметром `max_body_size` — на застосунку, `APIRouter`, `include_router()` чи ендпоінті, тож різні маршрути можуть мати різні ліміти ([Request Body Limits](https://fastapi.tiangolo.com/advanced/request-body-limits/)). З FastAPI 0.165 до нього додались `form_limits` для форм.

Код — [`examples/fastapi_limits/body_limits_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_limits/body_limits_demo.py):

```python
app = FastAPI(max_body_size=1 * KiB)                              # ліміт застосунку
uploads = APIRouter(prefix="/uploads", max_body_size=100 * KiB)   # роутер завантажень — більший


@uploads.post("/small", max_body_size=10 * KiB)                   # ендпоінт — свій
def upload_small(file: Annotated[bytes, File()]) -> dict[str, int]: ...


@app.post("/notes", max_body_size=100 * KiB, form_limits={"max_fields": 3, "max_part_size": 2 * KiB})
def create_note(title: Annotated[str, Form()], text: Annotated[str, Form()]) -> dict[str, int]: ...
```

??? question "Подумай: клієнт надіслав **невалідний** JSON на 2 КіБ у застосунок з лімітом 1 КіБ. Що прийде: `422` від Pydantic чи `413`?"
    `413`. Ліміт спрацьовує, поки тіло ще читається, — до розбору справа не доходить:

    ```text
    Ліміт застосунку (1 КіБ) — POST /items:
      JSON на 100 байтів                                   → 200 {"fields":1}
      JSON на 2 КіБ                                        → 413 Content Too Large
      2 КіБ шматками, без Content-Length                   → 413 {"detail":"Content Too Large"}
      невалідний JSON на 2 КіБ (Pydantic до нього не дійде) → 413 Content Too Large

    Роутер (100 КіБ) і ендпоінт (10 КіБ) — успадкування:
      POST /uploads/      файл 50 КіБ                      → 200 {"size":51200}
      POST /uploads/small файл 50 КіБ                      → 413 Content Too Large
      POST /uploads/small файл 5 КіБ                       → 200 {"size":5120}

    form_limits (max_fields=3, max_part_size=2 КіБ) — POST /notes:
      2 поля                                               → 200 {"title":1,"text":1}
      5 полів                                              → 400 {"detail":"Too many fields. Maximum number of fields is 3."}
      поле text на 3 КіБ                                   → 400 {"detail":"Field exceeded maximum size of 2KB."}
    ```

Що видно:

- **Ліміт рахує все тіло**, а не окреме поле: невалідний JSON на 2 КіБ отримує `413`, а не `422` — до розбору справа не доходить.
- **Без `Content-Length` теж працює:** FastAPI рахує прочитані байти. Відповідь трохи інша: із заголовком розмір відомий наперед, і `413` приходить текстом; шматками — ліміт спрацьовує під час читання, і `413` приходить JSON `{"detail": ...}`. Клієнту важливий код, а не тіло.
- **Успадкування:** `None` (за замовчуванням) — «як у того, хто містить»; ендпоінт може задати і менший, і більший ліміт. Ніде не задано — тіло не обмежене.
- **`form_limits`** обмежує розбір форм (`Form`, `File`, `UploadFile`): `max_fields` і `max_files` за замовчуванням 1000, `max_part_size` (розмір текстового поля) — 1 МіБ. Перевищення — `400`, а не `413`. Розмір файлів обмежує лише `max_body_size`.

**Пастка: middleware, що читає тіло.** Middleware виконується до вибору маршруту, тож для `await request.body()` у ньому діє ліміт **застосунку**, а не роутера:

```text
Middleware, що читає тіло, читає його ДО вибору маршруту — для нього діє ліміт застосунку:
  POST /upload файл 50 КіБ (роутер дозволяє 100 КіБ)   → 413 Content Too Large
```

Якщо такому middleware треба пропускати великі завантаження, документація FastAPI радить зробити ліміт застосунку великим, а малі ліміти поставити на ендпоінти.

News Hub приймає лише JSON, тому має один ліміт — 1 МіБ на весь застосунок, з [кроку 8](../tutorials/08_security/security_tests.md#body-limit). Такий самий ліміт стоїть і в nginx (`client_max_body_size 1m`, крок 11). Ліміт у застосунку не залежить від проксі: він діє і в тестах, і при запуску `uvicorn` напряму.

## У News Hub { #news-hub }

Три middleware-функції в [`steps/04_middleware_redis/news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/middleware.py): `request_context` (зовнішній: `X-Request-ID`, `X-Process-Time`, журнал), `rate_limit` (відповідає `429` сам, не кидаючи винятків) і `invalidate_cache` (найближчий до ендпоінта: бачить статус після COMMIT). Реєстрація — у зворотному порядку:

```python title="steps/12_ci_cd/news_hub/api.py (фрагмент)"
app.middleware("http")(invalidate_cache)
app.middleware("http")(rate_limit)
app.middleware("http")(request_context)
```

??? question "Подумай: `request_context` зареєстровано останнім. Яким він буде в цибулі і чому це правильно для журналу?"
    Зовнішнім. Тоді він бачить і `429`, які `rate_limit` повертає сам, не пускаючи запит усередину, — і журнал Дмитра нарешті містить кожну відмову. Якби `request_context` додали першим, він став би найвнутрішнім і `429` пройшли б повз нього.

Розбір кожного — [крок 4](../tutorials/04_middleware_redis/middleware.md), [rate limit](../tutorials/04_middleware_redis/rate_limit.md). Що з цієї сторінки стосується News Hub:

- `request_context` не має `try/except` навколо `call_next`: необроблений виняток в ендпоінті дасть `500` **без** рядка журналу від `request_context` і без `X-Request-ID`. Трасування запише сам uvicorn, але без id запиту.
- Усі три — функції через `BaseHTTPMiddleware`. Для агрегатора з десятками запитів за хвилину цього досить.
- Стиснення, HTTPS і обмеження тіла News Hub віддає nginx ([крок 11](../tutorials/11_compose_deploy/nginx_real_ip.md#nginx-rest)).
- Middleware не отримує залежностей через `Depends`, тож спільні ресурси (клієнт Redis для ліміту й кешу) він бере з `request.app.state` (функцією `get_redis(request)`), куди їх кладе `lifespan`. Ендпоінти отримують той самий клієнт через типізовану залежність `RedisDep = Annotated[Redis, Depends(get_redis)]`. Чому так і що пропонує новіший `Depends(..., scope="lifespan")` — [Життєвий цикл залежностей](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps).

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `raise HTTPException(401)` у middleware | `500 Internal Server Error` | `return JSONResponse(status_code=401, ...)` |
| журнал після `call_next` без `try/except` | `500` не потрапляють у журнал middleware | `try/except`: записати й `raise` |
| перевірка прав у middleware за `request.url.path.startswith(...)` | новий маршрут без префікса лишається відкритим; шлях, який нормалізують після перевірки, теж | залежність на роутері |
| `await response.body()` або читання `body_iterator` у middleware | стрімінг перестає бути стрімінгом, пам'ять | чистий ASGI з `send_wrapper` |
| `X-Process-Time` для стрімінгу | показує час до заголовків | вимірювати в ASGI до `more_body=False` |
| журнал доданий **першим** | стає найвнутрішнім і не бачить `429`/`400` зовнішніх шарів | журнал — останнім `add_middleware` |
| стан запиту в атрибуті `self` ASGI-класу | один екземпляр на всі запити: стан змішується | локальні змінні в `__call__` або `scope["state"]` |
| `HTTPSRedirectMiddleware` за проксі з TLS | нескінченний редирект | редирект у проксі, або довіряти `X-Forwarded-Proto` від свого проксі |

## Налагодження { #debugging }

- **Порядок:** надрукуй `app.user_middleware` — це список ззовні всередину (після того, як усе додано). `ServerErrorMiddleware` і `ExceptionMiddleware` у ньому немає: їх Starlette додає сама, по краях.
- **Чи дійшов запит до ендпоінта:** тимчасовий `print` до й після `call_next` у кожному шарі, як `layer()` у демо. Ланцюжок `B→ C→ A→` без `ендпоінт` одразу показує, хто відповів сам.
- **`500` без деталей:** запусти `TestClient(app)` з `raise_server_exceptions=True` (так за замовчуванням). Виняток з'явиться в тесті з повним трасуванням.
- **Стрімінг «завис»:** перевір, чи якийсь шар не збирає тіло повністю. Підозрілі ті, що читають `response.body` або `body_iterator`.

## Безпека { #security }

- **Middleware не замінює авторизацію.** Перевірка за префіксом шляху — це рядкове порівняння до маршрутизації, і обійти його простіше, ніж здається. Права перевіряють залежності маршрутів ([Частина VIII](../08_security/README.md)).
- **`X-Request-ID` від клієнта** — це текст від користувача. Обмеж довжину й набір символів, перш ніж писати його в журнал: інакше можна підробити рядки журналу.
- **Журнал не повинен містити секретів:** заголовок `Authorization`, cookie, тіло з паролем. Middleware бачить їх усі.
- **`TrustedHostMiddleware`** (або `server_name` у nginx) закриває атаки через підроблений `Host`.
- **Стиснення відповідей із секретами** поруч із даними, які контролює атакувальник, дає побічний канал (BREACH). Для JSON API з токенами в заголовках, а не в тілі, ризик малий, але про нього варто знати.

## Питання { #questions }

1. Три middleware додано в порядку A, B, C. У якому порядку вони побачать запит і відповідь?
2. Чому `raise HTTPException(401)` у middleware дає `500`?
3. Що бачить middleware-функція, коли ендпоінт кидає `RuntimeError`?
4. Чому `request.path_params` порожні до `call_next`?
5. Чому `X-Process-Time` для `StreamingResponse` не показує повного часу?
6. Коли варто писати чистий ASGI замість `@app.middleware("http")`?
7. Чим залежність на рівні роутера краща за middleware для перевірки прав?

??? success "Відповіді"

    1. Запит: C → B → A → ендпоінт; відповідь: A → B → C. Останній доданий — зовнішній.
    2. `ExceptionMiddleware`, який перетворює `HTTPException` на відповідь, стоїть усередині. Виняток із зовнішнього шару долітає до `ServerErrorMiddleware`, а той відповідає `500`.
    3. Нічого як відповідь: `call_next` кидає виняток. Код після нього не виконається, якщо не загорнути виклик у `try/except`.
    4. Middleware виконується до маршрутизатора, а `path_params` заповнює маршрутизатор.
    5. `call_next` повертає відповідь, щойно готові заголовки. Тіло стрімиться вже після того, як middleware поставив заголовок.
    6. Коли потрібні WebSocket, точний час до кінця тіла, робота зі стрімом без буферизації, `contextvars`, мінімальні накладні витрати.
    7. Вона виконується лише для знайденого маршруту, бачить розібрані параметри й користувача, а її `HTTPException` обробляється як слід.

## Довідка { #reference }

| Що | Як |
|---|---|
| middleware-функція | `@app.middleware("http")`, `async def f(request, call_next)` |
| клас з параметрами | `class X(BaseHTTPMiddleware)` + `app.add_middleware(X, ...)` |
| чистий ASGI | `__call__(scope, receive, send)`, `send_wrapper` |
| порядок | останній доданий — зовнішній; список — `app.user_middleware` |
| відмовити з middleware | `return JSONResponse(...)`, не `raise HTTPException` |
| `500` у журнал | `try: return await call_next(request)` / `except: ...; raise` |
| ліміт тіла | `FastAPI(max_body_size=...)`, `APIRouter(max_body_size=...)`, `@app.post(..., max_body_size=...)` |

## Що далі { #next }

[Помилка CORS у FastAPI: що це і як виправити](cors.md) — найпоширеніший вбудований middleware і чому його ставлять зовнішнім. Потім — [Що таке Redis і як ним користуватися в Python](redis_basics.md): сховище, на якому тримаються кеш, ліміти й черги цієї частини.

**Джерела:** [Starlette — Middleware](https://starlette.dev/middleware/) (розділи «BaseHTTPMiddleware», «Pure ASGI Middleware»); FastAPI — [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/), [Advanced Middleware](https://fastapi.tiangolo.com/advanced/middleware/); [ASGI — HTTP & WebSocket spec](https://asgi.readthedocs.io/en/latest/specs/www.html); [OWASP — Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html).

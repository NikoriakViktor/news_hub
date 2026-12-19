# Що таке FastAPI

> **Що ти винесеш з цього розділу.** Ти зрозумієш, що FastAPI робить з твоєю функцією: як декоратор записує її на адресу, як FastAPI читає її підпис, звідки бере кожен параметр і що таке `Annotated` та `Query`. А ще — з яких шарів складається FastAPI і що відбувається з запитом від мережі до твоєї функції. Код: [`examples/fastapi_core/how_fastapi_reads_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/how_fastapi_reads_demo.py), увесь вивід — справжній (FastAPI 0.168.1).

## Історія: перший ендпоінт без фреймворку { #story }

Оксана робить API, Андрій пише до нього мобільний застосунок. Андрієві потрібна одна річ: «Дай мені користувача за номером і скажи, скільки його записів показати: `GET /users/42?limit=5`». Оксана вирішує спершу обійтися без фреймворків: у Python же є вбудований HTTP-сервер.

## Спершу — простий Python { #plain-python }

Один ендпоінт `GET /users/42?limit=5` без жодного фреймворку, на стандартній бібліотеці `http.server`:

```python title="plain_server.py"
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

USERS = {42: {"id": 42, "name": "Оля"}}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parts = urlsplit(self.path)                      # 1. розібрати адресу
        segments = parts.path.strip("/").split("/")
        if len(segments) != 2 or segments[0] != "users":
            return self.send_json(404, {"error": "not found"})
        try:
            user_id = int(segments[1])                   # 2. рядок → число
        except ValueError:
            return self.send_json(400, {"error": "user_id має бути числом"})
        query = parse_qs(parts.query)                    # 3. рядок запиту
        try:
            limit = int(query.get("limit", ["10"])[0])
        except ValueError:
            return self.send_json(400, {"error": "limit має бути числом"})
        if not 1 <= limit <= 100:                        # 4. обмеження
            return self.send_json(400, {"error": "limit від 1 до 100"})
        user = USERS.get(user_id)
        if user is None:
            return self.send_json(404, {"error": "немає такого користувача"})
        self.send_json(200, {**user, "limit": limit})    # 5. результат → JSON

    def send_json(self, status: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8766), Handler).serve_forever()
```

Справжні відповіді (`curl`):

```text
GET /users/42?limit=5   -> 200 {"id": 42, "name": "Оля", "limit": 5}
GET /users/abc          -> 400 {"error": "user_id має бути числом"}
GET /users/42?limit=0   -> 400 {"error": "limit від 1 до 100"}
GET /users/42?limit=abc -> 400 {"error": "limit має бути числом"}
GET /users/7            -> 404 {"error": "немає такого користувача"}
```

Працює. Але з тридцяти рядків справжньої логіки — два: знайти користувача і повернути його.

??? question "Подумай: що станеться з цим кодом, коли ендпоінтів стане двадцять?"
    Кожен повторить ті самі кроки: розібрати адресу, перетворити рядки на числа, перевірити межі, зібрати JSON. Десь забудуть перевірку, десь повідомлення про помилку матиме інший формат. А клієнт так і не дізнається, які параметри є: опису API в цьому коді немає взагалі.

## Проблема { #problem }

HTTP API — це завжди та сама рутина, яку видно в коді вище: розібрати URL, дістати параметри, перетворити рядки на числа, перевірити обмеження, відповісти зрозумілою помилкою, перетворити результат на JSON, описати все це для клієнтів. Якщо робити це вручну в кожному обробнику, перевірки й документація неминуче розходяться з кодом. А ручна перевірка зупиняється на **першій** помилці: на `/users/abc?limit=0` клієнт дізнається лише про `user_id`.

## Як це вирішує FastAPI { #solution }

Уяви поштове відділення. Ти не пояснюєш працівниці, як читати твій лист: ти заповнюєш **бланк**. На бланку є поля: «Індекс — 5 цифр», «Вага — до 30 кг», «Телефон — необов'язково». Працівниця перевіряє бланк **до** того, як передати посилку далі. Якщо індекс з літерами, вона повертає бланк і показує всі неправильні поля одразу.

FastAPI працює так само. Бланк — це **підпис твоєї функції**: назви параметрів, їхні типи, значення за замовчуванням. Ти пишеш звичайну функцію Python, а FastAPI читає її підпис і сам робить кроки 1–5 з коду вище. Розберімо, як саме, по одному кроку. Усі виводи нижче — справжній запуск [`examples/fastapi_core/how_fastapi_reads_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/how_fastapi_reads_demo.py).

### Крок 1. Декоратор записує функцію на адресу { #decorator }

```python
from fastapi import FastAPI

app = FastAPI()
print("маршрутів до @app.get:", len(app.routes))


@app.get("/users/{user_id}")
async def get_user(user_id: int, limit: int = 10) -> dict:
    return {**USERS.get(user_id, {}), "limit": limit}


print("маршрутів після:", len(app.routes))
```

??? question "Подумай: коли виконається тіло `get_user` — у момент, коли Python читає рядок з `@app.get`, чи пізніше?"
    Пізніше. Декоратор `@app.get("/users/{user_id}")` функцію **не викликає**. Він лише записує її в таблицю маршрутів: «на `GET /users/...` відповідає `get_user`». Викличе її FastAPI, коли прийде запит з такою адресою.

```text
маршрутів до @app.get: 4
маршрутів після: 5
останній: /users/{user_id} ['GET'] → get_user
```

Чотири маршрути були ще до нашого: це `/docs`, `/redoc`, `/openapi.json` і `/docs/oauth2-redirect`, FastAPI додає їх сам. Наш став п'ятим.

### Крок 2. Підпис функції — це бланк { #signature }

Що FastAPI дізнається з рядка `async def get_user(user_id: int, limit: int = 10)`? Рівно те саме, що бачить сам Python. Подивімося стандартним модулем `inspect`:

```python
import inspect

for name, p in inspect.signature(get_user).parameters.items():
    ...
```

```text
user_id: тип=int, за замовчуванням=немає (обов'язковий)
limit: тип=int, за замовчуванням=10
```

Жодної магії: назва, тип і значення за замовчуванням — це звичайні підказки типів Python. FastAPI читає їх **один раз, під час запуску**, і з них будує план: які дані чекати, як їх перетворити, що робити, коли їх немає.

### Крок 3. Звідки береться кожен параметр { #where-from }

??? question "Подумай: `user_id` і `limit` обидва `int`. Як FastAPI здогадується, що перший береться з шляху `/users/42`, а другий — з частини після `?`?"
    За назвою. `user_id` записаний у шаблоні адреси у фігурних дужках: `"/users/{user_id}"`. Отже, це **параметр шляху** (path). `limit` у шаблоні немає, і тип у нього простий (число, рядок, так/ні). Отже, це **параметр рядка запиту** (query).

Три правила, за якими FastAPI розкладає параметри:

1. Назва є в `{…}` шаблону адреси → параметр **шляху**. Він завжди обов'язковий.
2. Простий тип (`int`, `str`, `bool`, `float`…) і назви в шаблоні немає → параметр **рядка запиту**.
3. Модель Pydantic → **тіло** запиту ([розділ про тіло](request_body.md)).

А значення за замовчуванням вирішує, чи параметр обов'язковий: є `= 10` — можна не передавати, немає — обов'язковий.

Що FastAPI записав у свій опис API (`/openapi.json`):

```text
user_id → in: path | required: True | schema: {'type': 'integer', 'title': 'User Id'}
limit → in: query | required: False | schema: {'type': 'integer', 'default': 10, 'title': 'Limit'}
```

`in: path` і `in: query` — це і є відповідь на питання «звідки». Тепер запити:

??? question "Подумай: що відповість сервер на `/users/42?limit=0`? Нуль — це ціле число."
    `200`, і функція отримає `limit=0`. Тип `int` каже лише «це має бути ціле число». Про те, що `limit` має бути від 1 до 100, FastAPI нічого не знає: ми йому цього не сказали.

```text
GET /users/42?limit=5    -> 200 {'id': 42, 'name': 'Оля', 'limit': 5}
GET /users/42            -> 200 {'id': 42, 'name': 'Оля', 'limit': 10}
GET /users/42?limit=abc  -> 422 {'detail': [{'type': 'int_parsing', 'loc': ['query', 'limit'], 'msg': 'Input should be a valid integer, unable to parse string as an integer', 'input': 'abc'}]}
GET /users/42?limit=0    -> 200 {'id': 42, 'name': 'Оля', 'limit': 0}
```

Перетворення рядка `"5"` на число `5` і відмова на `abc` вже працюють: це дав тип `int`. А ось обмеження «від 1 до 100» з простого Python поки що зникло. Його треба кудись записати.

### Крок 4. Куди записати правила: `Annotated` { #annotated }

Проблема: у підписі `limit: int = 10` є місце для **типу** і для **значення за замовчуванням**. Місця для «від 1 до 100» немає. Змінити тип не можна: `limit` і далі ціле число.

У Python для цього є `typing.Annotated`. Запис `Annotated[int, щось]` означає: «тип — `int`, а ось до нього примітка». Як наліпка на коробці: вміст коробки той самий, але кур'єр читає наліпку «Обережно, скло».

??? question "Подумай: якщо викликати таку функцію напряму, як звичайну функцію Python, `f(0)`, чи перевірить Python правило «від 1»?"
    Ні. Для самого Python `Annotated[int, …]` — це просто `int`. Примітку він зберігає, але не виконує. Читати й виконувати її буде той, хто вміє, — FastAPI.

```python
from typing import Annotated, get_type_hints
from fastapi import Query

LimitParam = Annotated[int, Query(ge=1, le=100, description="скільки записів повернути")]


def f(limit: LimitParam = 10) -> int:
    return limit
```

```text
тип без приміток: <class 'int'>
примітка: Query | правила: [Ge(ge=1), Le(le=100)] | опис: скільки записів повернути
звичайний виклик f(5): 5 | f(0): 0 ← Python нічого не перевіряє
```

Тип лишився `int`, а поруч лежить примітка з правилами. Тепер подивимося, що це за примітка.

### Крок 5. `Query` — примітка «з рядка запиту, ось правила» { #query }

`Query` — це клас з FastAPI. Об'єкт `Query(...)` у примітці каже FastAPI дві речі:

1. **Звідки** брати значення: з рядка запиту (з частини після `?`).
2. **Які правила** перевірити й показати в `/docs`.

Найчастіші правила:

| Аргумент `Query` | Що означає | Приклад |
|---|---|---|
| `ge`, `le` | число не менше / не більше | `Query(ge=1, le=100)` |
| `gt`, `lt` | строго більше / строго менше | `Query(gt=0)` |
| `min_length`, `max_length` | довжина рядка | `Query(min_length=3)` |
| `pattern` | регулярний вираз для рядка | `Query(pattern="^[a-z]+$")` |
| `description` | пояснення для `/docs` | `Query(description="скільки записів")` |
| `alias` | інша назва в адресі | `Query(alias="page-size")` |

У `Query` є брати, які кажуть те саме для інших частин запиту: `Path` (шлях), `Header` (заголовок), `Cookie`, `Body` (тіло). Ідея однакова: **тип + примітка, звідки взяти і що перевірити**. Їх розбирає [наступний розділ](path_and_query.md).

Тепер той самий ендпоінт з правилом:

```python
@app.get("/users/{user_id}")
async def get_user(user_id: int, limit: Annotated[int, Query(ge=1, le=100)] = 10) -> dict:
    return {**USERS.get(user_id, {}), "limit": limit}
```

??? question "Подумай: на `/users/abc?limit=0` неправильні обидва параметри. Скільки помилок отримає клієнт — одну, як у простому Python, чи дві?"
    Дві. FastAPI спершу перевіряє **всі** параметри, збирає всі помилки, і лише потім вирішує: викликати функцію чи повернути `422`. Кожна помилка має `loc` — точне місце: `['path', 'user_id']` чи `['query', 'limit']`.

```text
GET /users/42?limit=5    -> 200 {'id': 42, 'name': 'Оля', 'limit': 5}
GET /users/42?limit=0    -> 422 [(['query', 'limit'], 'Input should be greater than or equal to 1')]
GET /users/42?limit=500  -> 422 [(['query', 'limit'], 'Input should be less than or equal to 100')]
GET /users/abc?limit=0   -> 422 [(['path', 'user_id'], 'Input should be a valid integer, unable to parse string as an integer'), (['query', 'limit'], 'Input should be greater than or equal to 1')]
опис для /docs: {'type': 'integer', 'maximum': 100, 'minimum': 1, 'default': 10, 'title': 'Limit'}
```

Одне правило в підписі дало три речі одразу: перевірку, зрозумілу помилку з місцем і опис для `/docs` (`minimum: 1`, `maximum: 100`). У простому Python це були три окремі шматки коду, які легко розходяться.

### Старий запис, який ти ще зустрінеш { #old-style }

У старому коді, у статтях і відповідях в інтернеті часто пишуть так:

```python
async def get_user(user_id: int, limit: int = Query(10, ge=1, le=100)) -> dict: ...
```

Тут `Query(...)` стоїть на місці **значення за замовчуванням**, а саме значення `10` заховане всередину. FastAPI розуміє і цей запис. Але подивися, що буде, якщо викликати таку функцію без FastAPI, наприклад у тесті чи з іншої функції:

```text
old_style(5): 5
old_style() без FastAPI: Query(10) ← не 10, а об'єкт Query
f() з Annotated без FastAPI: 10 ← звичайне 10
```

У старому записі значення за замовчуванням — це об'єкт `Query`, а не число. З `Annotated` функція лишається звичайною функцією Python: `= 10` означає саме `10`. Тому офіційна документація FastAPI радить `Annotated`, і в цій книзі ми пишемо тільки так. А примітку, яку використовуєш у кількох місцях, можна винести в назву, як `LimitParam` вище.

### Разом { #together }

Повний ендпоінт, який замінює тридцять рядків простого Python:

```python title="fa_users.py"
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query

app = FastAPI()
USERS = {42: {"id": 42, "name": "Оля"}}


@app.get("/users/{user_id}")
async def get_user(user_id: int, limit: Annotated[int, Query(ge=1, le=100)] = 10) -> dict:
    if user_id not in USERS:
        raise HTTPException(404, "немає такого користувача")
    return {**USERS[user_id], "limit": limit}
```

```text
GET /users/42?limit=5  -> 200 {"id": 42, "name": "Оля", "limit": 5}
GET /users/abc         -> 422 [{"type": "int_parsing", "loc": ["path", "user_id"], …}]
GET /users/42?limit=0  -> 422 [{"type": "greater_than_equal", "loc": ["query", "limit"], …}]
GET /users/abc?limit=0 -> 422 [{"loc": ["path", "user_id"], …}, {"loc": ["query", "limit"], …}]
GET /users/7           -> 404 {"detail": "немає такого користувача"}
```

Кроки 1–5 з простого Python зникли з коду: їх тепер робить фреймворк, бо прочитав підпис функції. Ти описуєш **що** приймає і повертає функція (типами), а **як** це перевірити, перетворити й задокументувати, вирішує FastAPI. Помилки він збирає **всі** одразу, і кожна має `loc` — місце, де вона сталася. А опис API (`/docs`) з'являється сам — [розділ про OpenAPI](openapi.md).

## Ментальна модель { #mental-model }

FastAPI — не один великий фреймворк, а тонкий шар над двома бібліотеками, плюс окремий сервер:

| Шар | Що робить | Приклад |
|---|---|---|
| **uvicorn** (ASGI-сервер) | слухає порт, розбирає байти HTTP, передає запит застосунку за протоколом ASGI | запускається командою `fastapi dev` (розробка) чи `fastapi run`; напряму — `uvicorn news_hub.api:app` |
| **Starlette** (ASGI-фреймворк) | маршрутизація, middleware, `Request`/`Response`, WebSocket, `TestClient` | `app.routes`, `app.state` |
| **Pydantic** | перевірка й перетворення даних за типами, JSON Schema | `NewsItem`, `Query(ge=1)` |
| **FastAPI** | читає підпис функції: які параметри звідки, які залежності, яка модель відповіді; будує OpenAPI | `@app.get`, `Depends`, `/docs` |

```python
>>> from fastapi import FastAPI
>>> from starlette.applications import Starlette
>>> isinstance(FastAPI(), Starlette)
True
```

`FastAPI` — підклас `Starlette`. Усе, що вміє Starlette (middleware, `app.state`, статичні файли), уміє й FastAPI.

## Як працює всередині { #inside }

Шлях одного запиту `GET /users/42?limit=5` від мережі до функції і назад:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph U ["uvicorn"]
        direction LR
        U1["байти HTTP"] --> U2["ASGI scope<br>method=GET, path=/users/42"]
    end
    subgraph ST ["Starlette"]
        direction LR
        S1["middleware"] --> S2{"маршрут<br>/users/{user_id}?"}
    end
    subgraph FA ["FastAPI: параметри"]
        direction LR
        F1["user_id='42' → int 42"] --> F2["limit='5' → int 5"] --> F3{"усе<br>валідне?"}
    end
    subgraph EP ["виклик"]
        direction LR
        E1["await get_user(42, 5)"] --> E2["dict → JSON"]
    end
    ERR["422<br>detail з loc і msg"]
    U --> ST --> FA --> EP
    F3 -->|ні| ERR

    class U1,U2,S1,F1,F2,E1 step
    class S2,F3 decision
    class E2 success
    class ERR error
```

1. **uvicorn** приймає з'єднання, розбирає HTTP і викликає застосунок: `await app(scope, receive, send)`.
2. **Starlette** проганяє запит через middleware і шукає маршрут за методом і шляхом. Не знайшов — `404`.
3. **FastAPI** для знайденого маршруту бере кожен параметр функції: з шляху (`user_id`), з рядка запиту (`limit`), з тіла чи заголовків. Перетворює рядки на типи й перевіряє обмеження через Pydantic. Викликає залежності.
4. Якщо щось не так — `422` зі списком помилок, а функція **не викликається**.
5. Функція викликається: `async def` — прямо в циклі подій, `def` — у пулі потоків.
6. Результат перетворюється на JSON (через `response_model` або анотацію результату) і повертається тим самим шляхом.

## Мінімальний приклад { #minimal }

```python title="ex_min.py"
import threading
from fastapi import FastAPI

app = FastAPI()


@app.get("/users/{user_id}")
async def get_user(user_id: int, limit: int = 10) -> dict:
    return {"user_id": user_id, "limit": limit, "thread": threading.current_thread().name}


@app.get("/sync")
def sync_endpoint() -> dict:
    return {"thread": threading.current_thread().name}
```

```python
from fastapi.testclient import TestClient

c = TestClient(app)
print([(r.path, sorted(r.methods)) for r in app.routes])
print(c.get("/users/42?limit=5").json())
print(c.get("/users/42").json()["limit"], c.get("/users/abc").status_code)
print(c.get("/sync").json())
```

```text
[('/openapi.json', ['GET', 'HEAD']), ('/docs', ['GET', 'HEAD']), ('/docs/oauth2-redirect', ['GET', 'HEAD']), ('/redoc', ['GET', 'HEAD']), ('/users/{user_id}', ['GET']), ('/sync', ['GET'])]
{'user_id': 42, 'limit': 5, 'thread': 'asyncio-portal-7bf1604435c0'}
10 422
{'thread': 'AnyIO worker thread'}
```

Що тут видно:

- Маршрутів шість, хоча ми оголосили два: `/openapi.json`, `/docs`, `/docs/oauth2-redirect` і `/redoc` FastAPI додав сам.
- `user_id` з шляху став числом `42`; `limit` без значення — `10` за замовчуванням; `/users/abc` → `422`.
- `async def` виконався в потоці циклу подій (у `TestClient` він зветься `asyncio-portal-…`), а `def` — у робочому потоці пулу (`AnyIO worker thread`). Чому це важливо — [Частина IV](../04_async/README.md).

## У News Hub { #news-hub }

[`steps/02_typing_pydantic/news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/api.py) — той самий механізм у справжньому проєкті:

| Шар | У агрегаторі |
|---|---|
| uvicorn | `fastapi dev`; з кроку 10 — у Docker-образі |
| Starlette | з кроку 4 — `app.state.redis`, `Request` у `get_redis`, власні middleware |
| Pydantic | `NewsItem`, `ScrapeRequest`, `ScrapeReport`, `Query(ge=1, le=1000)` |
| FastAPI | `@app.get("/api/news")`, `StoreDep`, `response_model`, `/docs` |

Покроковий розбір — [Крок 1. FastAPI над словниками](../tutorials/01_fastapi_basics/fastapi_app.md) і [Крок 2. `NewsItem` в API](../tutorials/02_typing_pydantic/newsitem_in_api.md).

## Типові помилки { #mistakes }

| Помилка | Що відбувається | Як правильно |
|---|---|---|
| `python api.py` замість сервера | файл виконується, але сервер не стартує: `app` — лише об'єкт | `fastapi dev` (пакет `fastapi[standard]`) |
| `fastapi dev` не з тієї папки | `Could not find a default file to run` | запускай з папки кроку, де `pyproject.toml` з `[tool.fastapi] entrypoint` |
| `limit: int = Query(10, ge=1)` (старий запис) | працює в FastAPI, але виклик функції напряму отримує об'єкт `Query` замість `10` | `limit: Annotated[int, Query(ge=1)] = 10` — [чому](#old-style) |
| перевірки `if limit < 1: return {"error": ...}` усередині функції | клієнт отримує `200` з помилкою в тілі, `/docs` нічого не знає про обмеження | `limit: Annotated[int, Query(ge=1)] = 10` |
| блокуючий виклик у `async def` | один запит зупиняє весь сервер | async-бібліотека або `def` — [виміри](../tutorials/01_fastapi_basics/async_measurements.md) |

## Налагодження { #debugging }

- `print(app.routes)` — які маршрути насправді зареєстровано і з якими методами.
- `/openapi.json` — як FastAPI зрозумів твої параметри: звідки (`in: query`/`path`), який тип, які обмеження.
- `fastapi dev` уже друкує кожен запит у консоль; більше подробиць — `fastapi dev --verbose` (що саме знайдено й імпортовано) або `uvicorn ... --log-level debug`.
- `TestClient(app)` — запит без сервера й мережі, у тому самому процесі: найшвидший спосіб перевірити гіпотезу.

## Безпека { #security }

- `/docs` і `/openapi.json` відкриті всім за замовчуванням. Для внутрішнього API їх вимикають: `FastAPI(docs_url=None, redoc_url=None, openapi_url=None)`.
- Перевірка типів не дорівнює перевірці прав: `user_id: int` гарантує число, але не те, що цей користувач може його бачити. Права — [крок 8](../tutorials/08_security/index.md).

## Питання { #questions }

1. Які чотири компоненти беруть участь у відповіді на запит і що робить кожен?
2. Що станеться з запитом `/users/abc` до `get_user(user_id: int)` і чи викличеться функція?
3. Де виконується `def`-ендпоінт, а де `async def`?
4. Звідки в застосунку маршрути `/docs` і `/redoc`, якщо ти їх не оголошував?
5. Як FastAPI вирішує, що `user_id` у `get_user(user_id: int, limit: int = 10)` береться з шляху, а `limit` — з рядка запиту?
6. Що означає `Annotated[int, Query(ge=1, le=100)]` для Python, а що — для FastAPI?
7. Чим запис `limit: int = Query(10, ge=1)` гірший за `limit: Annotated[int, Query(ge=1)] = 10`?

??? success "Відповіді"

    1. uvicorn — мережа й HTTP; Starlette — маршрутизація, middleware, запит/відповідь; Pydantic — перевірка й перетворення даних; FastAPI — читає підпис функції, викликає залежності, будує OpenAPI.
    2. `422` з `loc: ["path", "user_id"]`; функція не викликається.
    3. `async def` — у циклі подій; `def` — у пулі потоків (AnyIO worker thread).
    4. FastAPI додає їх сам при створенні застосунку; вимикаються параметрами `docs_url`, `redoc_url`, `openapi_url`.
    5. За шаблоном адреси: `user_id` є в `"/users/{user_id}"`, тож це параметр шляху; `limit` там немає і тип простий, тож це параметр рядка запиту.
    6. Для Python це просто `int`: примітку він зберігає, але не виконує. FastAPI читає примітку `Query`: бере значення з рядка запиту, перевіряє `1 ≤ limit ≤ 100` і пише ці межі в `/docs`.
    7. У старому записі значенням за замовчуванням стає об'єкт `Query`: виклик функції без FastAPI отримає `Query(10)` замість `10`. З `Annotated` функція лишається звичайною функцією Python.

## Що далі { #next }

[Параметри шляху і запиту](path_and_query.md) — як FastAPI читає адресу запиту: що з шляху, що з рядка після `?`, і як працює `422`.

**Джерела:** [FastAPI — First Steps](https://fastapi.tiangolo.com/tutorial/first-steps/); [Starlette](https://starlette.dev/); [Concurrency and async / await](https://fastapi.tiangolo.com/async/).

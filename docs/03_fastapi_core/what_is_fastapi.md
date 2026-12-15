# Що таке FastAPI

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

Той самий ендпоінт:

```python title="fa_users.py"
from fastapi import FastAPI, HTTPException, Query

app = FastAPI()
USERS = {42: {"id": 42, "name": "Оля"}}


@app.get("/users/{user_id}")
async def get_user(user_id: int, limit: int = Query(10, ge=1, le=100)) -> dict:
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

Кроки 1–5 з простого Python зникли з коду: їх тепер робить фреймворк. Ти описуєш **що** приймає і повертає функція (типами), а **як** це перевірити, перетворити й задокументувати, вирішує FastAPI. Помилки він збирає **всі** одразу, і кожна має `loc` — місце, де вона сталася. А опис API (`/docs`) з'являється сам — [розділ про OpenAPI](openapi.md).

## Ментальна модель { #mental-model }

FastAPI — не один великий фреймворк, а тонкий шар над двома бібліотеками, плюс окремий сервер:

| Шар | Що робить | Приклад |
|---|---|---|
| **uvicorn** (ASGI-сервер) | слухає порт, розбирає байти HTTP, передає запит застосунку за протоколом ASGI | `uvicorn news_hub.api:app` |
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
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px;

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

[`steps/02_fastapi_basics/news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_fastapi_basics/news_hub/api.py) — той самий механізм у справжньому проєкті:

| Шар | У агрегаторі |
|---|---|
| uvicorn | `uvicorn news_hub.api:app --reload`; з кроку 10 — у Docker-образі |
| Starlette | `app.state.store`, `Request` у `get_store`; з кроку 4 — власні middleware |
| Pydantic | `NewsItem`, `ScrapeRequest`, `ScrapeReport`, `Query(ge=1, le=1000)` |
| FastAPI | `@app.get("/api/news")`, `StoreDep`, `response_model`, `/docs` |

Покроковий розбір — [Крок 2. FastAPI над `NewsItem`](../tutorials/02_fastapi_basics/fastapi_app.md).

## Типові помилки { #mistakes }

| Помилка | Що відбувається | Як правильно |
|---|---|---|
| `python api.py` замість uvicorn | файл виконується, але сервер не стартує: `app` — лише об'єкт | `uvicorn модуль:app` або `fastapi dev` (з пакетом `fastapi[standard]`) |
| `uvicorn api:app` не з тієї папки | `Could not import module` | запускай з папки, де видно пакет (`news_hub.api:app`) |
| перевірки `if limit < 1: return {"error": ...}` усередині функції | клієнт отримує `200` з помилкою в тілі, `/docs` нічого не знає про обмеження | `limit: int = Query(ge=1)` |
| блокуючий виклик у `async def` | один запит зупиняє весь сервер | async-бібліотека або `def` — [виміри](../tutorials/02_fastapi_basics/async_measurements.md) |

## Налагодження { #debugging }

- `print(app.routes)` — які маршрути насправді зареєстровано і з якими методами.
- `/openapi.json` — як FastAPI зрозумів твої параметри: звідки (`in: query`/`path`), який тип, які обмеження.
- `uvicorn ... --log-level debug` — кожен запит і відповідь у консолі.
- `TestClient(app)` — запит без сервера й мережі, у тому самому процесі: найшвидший спосіб перевірити гіпотезу.

## Безпека { #security }

- `/docs` і `/openapi.json` відкриті всім за замовчуванням. Для внутрішнього API їх вимикають: `FastAPI(docs_url=None, redoc_url=None, openapi_url=None)`.
- Перевірка типів не дорівнює перевірці прав: `user_id: int` гарантує число, але не те, що цей користувач може його бачити. Права — [крок 8](../tutorials/08_security/index.md).

## Питання { #questions }

1. Які чотири компоненти беруть участь у відповіді на запит і що робить кожен?
2. Що станеться з запитом `/users/abc` до `get_user(user_id: int)` і чи викличеться функція?
3. Де виконується `def`-ендпоінт, а де `async def`?
4. Звідки в застосунку маршрути `/docs` і `/redoc`, якщо ти їх не оголошував?

??? success "Відповіді"

    1. uvicorn — мережа й HTTP; Starlette — маршрутизація, middleware, запит/відповідь; Pydantic — перевірка й перетворення даних; FastAPI — читає підпис функції, викликає залежності, будує OpenAPI.
    2. `422` з `loc: ["path", "user_id"]`; функція не викликається.
    3. `async def` — у циклі подій; `def` — у пулі потоків (AnyIO worker thread).
    4. FastAPI додає їх сам при створенні застосунку; вимикаються параметрами `docs_url`, `redoc_url`, `openapi_url`.

## Що далі { #next }

[Маршрути, параметри і валідація](routes_and_validation.md) — звідки береться кожен параметр і як працює `422`.

**Джерела:** [FastAPI — First Steps](https://fastapi.tiangolo.com/tutorial/first-steps/); [Starlette](https://starlette.dev/); [Concurrency and async / await](https://fastapi.tiangolo.com/async/).

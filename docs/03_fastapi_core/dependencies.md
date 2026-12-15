# Залежності: `Depends` і `lifespan`

## Спершу — простий Python { #plain-python }

Функції потрібне з'єднання з базою. Хто його відкриває — сама функція чи той, хто її викликає?

```python title="plain_deps.py"
class Connection:
    def __init__(self, name: str) -> None:
        self.name = name
        print(f"  відкрили {name}")

    def close(self) -> None:
        print(f"  закрили {self.name}")


# 1. Функція сама дістає ресурс
def list_items() -> list[str]:
    conn = Connection("postgres://прод")     # жорстко прив'язана до справжньої бази
    try:
        return [f"items з {conn.name}"]
    finally:
        conn.close()


# 2. Ресурс передають ззовні
def list_items_injected(conn: Connection) -> list[str]:
    return [f"items з {conn.name}"]


print("1. сама:"); print(" ", list_items())
print("2. ззовні, у тесті — своя заміна:")
test_conn = Connection("тестова база")
print(" ", list_items_injected(test_conn))
test_conn.close()
```

```text
1. сама:
  відкрили postgres://прод
  закрили postgres://прод
  ['items з postgres://прод']
2. ззовні, у тесті — своя заміна:
  відкрили тестова база
  ['items з тестова база']
  закрили тестова база
```

Перша функція **сама** вирішує, яку базу відкрити, і протестувати її без справжньої бази неможливо. Друга просто приймає з'єднання аргументом: у тесті їй дали тестову базу, і код функції не змінився. Це і є **впровадження залежностей** (Dependency Injection): функція оголошує, що їй потрібно, а дає це хтось ззовні.

??? question "Подумай: у другому варіанті з'єднання відкриває і закриває той, хто викликає функцію. Хто викликає ендпоінти у FastAPI?"
    Не ми, а сам FastAPI. Отже, і передавати ендпоінту залежності має він. Для цього є `Depends`.

## Проблема { #problem }

Ендпоінтам потрібні ресурси: сховище, з'єднання з базою, HTTP-клієнт, поточний користувач, параметри пагінації. Якщо кожен ендпоінт створює їх сам, як `list_items` вище, код повторюється, ендпоінт жорстко прив'язаний до конкретної бази чи сервісу, а тест не може підставити заміну без хитрощів. А передати їх аргументом, як `list_items_injected`, ми не можемо: ендпоінт викликаємо не ми.

## Як це вирішує FastAPI { #mental-model }

**Ендпоінт просить — FastAPI дає.** Параметр `x: Annotated[T, Depends(get_x)]` означає: «перед викликом виклич `get_x` і передай результат». Залежність — звичайна функція, і в неї можуть бути власні параметри: з запиту, з заголовків, з інших залежностей. FastAPI будує з цього дерево і обходить його для кожного запиту.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px;

    E["items(r, page)<br>ендпоінт"]
    E --> R["repo(conn, page)"]
    E --> PG["pagination(skip, limit)"]
    R --> C["get_connection()<br>yield"]
    R --> PG
    V["verify_key(x_api_key)<br>dependencies=[...]"] --> E

    class E success
    class R,PG step
    class C warning
    class V decision
```

## Поняття { #concepts }

| Що | Як записати | Навіщо |
|---|---|---|
| залежність | `def get_x(...) -> T` | будь-яка функція (`def` або `async def`) |
| використання | `x: Annotated[T, Depends(get_x)]` | тип для mypy і `/docs` + інструкція для FastAPI |
| псевдонім | `XDep = Annotated[T, Depends(get_x)]` | не повторювати запис у кожному ендпоінті |
| залежність без значення | `@app.get(..., dependencies=[Depends(verify_key)])` | перевірка, результат якої ендпоінту не потрібен |
| залежність з прибиранням | `def get_x(): ...; yield x; ...` | код після `yield` виконується після відповіді |
| підміна | `app.dependency_overrides[get_x] = fake` | тести, локальна розробка |
| ресурс на весь час роботи | `lifespan` + `app.state` | пул з'єднань, клієнти, сховище |

## Як працює всередині { #inside }

Приклад з чотирма залежностями — перевірка ключа, з'єднання з `yield`, пагінація і «репозиторій», який сам залежить від з'єднання й пагінації:

```python title="ex_deps.py"
from collections.abc import Iterator
from typing import Annotated
from fastapi import Depends, FastAPI, Header, HTTPException

app = FastAPI()
log: list[str] = []


def get_connection() -> Iterator[str]:
    log.append("відкрили з'єднання")
    try:
        yield "conn-1"
    finally:
        log.append("закрили з'єднання")


def pagination(skip: int = 0, limit: int = 10) -> dict[str, int]:
    log.append("pagination")
    return {"skip": skip, "limit": min(limit, 100)}


def verify_key(x_api_key: Annotated[str, Header()]) -> str:
    if x_api_key != "secret":
        raise HTTPException(401, "невірний ключ")
    return x_api_key


Conn = Annotated[str, Depends(get_connection)]
Page = Annotated[dict[str, int], Depends(pagination)]


def repo(conn: Conn, page: Page) -> str:          # залежність, що сама має залежності
    log.append(f"repo({conn})")
    return f"repo на {conn}, {page}"


@app.get("/items", dependencies=[Depends(verify_key)])
def items(r: Annotated[str, Depends(repo)], page: Page) -> dict:
    log.append("ендпоінт")
    return {"repo": r, "page": page}
```

Чотири запити й журнал викликів після кожного:

```python
c = TestClient(app)
r = c.get("/items", params={"limit": 500}, headers={"X-API-Key": "secret"})
print(r.status_code, r.json()); print(log)
log.clear(); r = c.get("/items", headers={"X-API-Key": "wrong"}); print(r.status_code, r.json(), log)
log.clear(); r = c.get("/items"); print(r.status_code, r.json()["detail"][0]["loc"], log)
app.dependency_overrides[get_connection] = lambda: "fake-conn"
log.clear(); print(c.get("/items", headers={"X-API-Key": "secret"}).json()["repo"], log)
```

```text
200 {'repo': "repo на conn-1, {'skip': 0, 'limit': 100}", 'page': {'skip': 0, 'limit': 100}}
["відкрили з'єднання", 'pagination', 'repo(conn-1)', 'ендпоінт', "закрили з'єднання"]
401 {'detail': 'невірний ключ'} []
422 ['header', 'x-api-key'] ["відкрили з'єднання", 'pagination', 'repo(conn-1)', "закрили з'єднання"]
repo на fake-conn, {'skip': 0, 'limit': 10} ['pagination', 'repo(fake-conn)', 'ендпоінт']
```

Покроково перший запит:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px;

    subgraph T1 ["1 · dependencies=[...] першими"]
        direction LR
        a1["verify_key<br>X-API-Key=secret"] --> a2["ok"]
    end
    subgraph T2 ["2 · дерево для repo"]
        direction LR
        b1["get_connection<br>до yield"] --> b2["conn-1"]
        b3["pagination<br>limit=500 → 100"] --> b4["{'skip': 0, 'limit': 100}"]
        b2 --> b5["repo(conn-1, page)"]
        b4 --> b5
    end
    subgraph T3 ["3 · page для ендпоінта"]
        direction LR
        c1["pagination вже є<br>з кешу запиту"] --> c2["той самий dict"]
    end
    subgraph T4 ["4 · ендпоінт і відповідь"]
        direction LR
        d1["items(r, page)"] --> d2["200 JSON"] --> d3["get_connection<br>після yield: закрили"]
    end
    T1 --> T2 --> T3 --> T4

    class a1,b1,b3,b5,c1,d1 step
    class a2,b2,b4,c2 decision
    class d2 success
    class d3 warning
```

Що видно з журналу:

| Спостереження | Звідки видно |
|---|---|
| `pagination` викликано **один раз**, хоча її просять `repo` і ендпоінт | у журналі одне `'pagination'`: в межах запиту результат залежності кешується |
| код після `yield` виконується **після** ендпоінта | `"закрили з'єднання"` — останній запис |
| `dependencies=[...]` декоратора виконуються першими | при `401` журнал порожній: `verify_key` упала до інших залежностей |
| при `422` інші залежності **вже встигли виконатися** | без заголовка: з'єднання відкрили й закрили, ендпоінт не викликано |
| підміна прибрала справжню залежність повністю | з `dependency_overrides` у журналі немає ні `відкрили`, ні `закрили` |

Останні два рядки важливі для практики. Помилка перевірки не скасовує вже виконаних залежностей, тому `yield`-залежність мусить прибирати за собою в `finally` або в `with`. А підміна працює на рівні функції: замінив `get_connection`, і `repo` отримує фейк, навіть не знаючи про це.

## Де підключати залежність { #levels }

Та сама функція-залежність працює на чотирьох рівнях:

| Рівень | Запис | Для чого |
|---|---|---|
| параметр ендпоінта | `x: Annotated[T, Depends(get_x)]` | ендпоінту потрібне значення |
| декоратор операції | `@app.get(..., dependencies=[Depends(check)])` | лише перевірка, значення не потрібне |
| роутер | `APIRouter(prefix="/admin", dependencies=[Depends(router_check)])` | усі маршрути модуля: наприклад, усе під `/admin` — лише адміну |
| застосунок | `FastAPI(dependencies=[Depends(audit)])` | кожен ендпоінт: аудит, ключ API для всього сервісу |

**Клас теж залежність.** `Depends` приймає будь-що, що можна викликати. Параметри `__init__` класу стають параметрами запиту, а ендпоінт отримує готовий об'єкт. Якщо тип і залежність — той самий клас, `Depends()` можна писати без аргументу:

```python title="ex_levels.py"
app = FastAPI(dependencies=[Depends(audit)])                          # кожен запит
router = APIRouter(prefix="/admin", dependencies=[Depends(router_check)])


class Pagination:
    def __init__(self, skip: int = 0, limit: int = 10):
        self.skip, self.limit = skip, limit


@router.get("/stats")
def stats(p: Annotated[Pagination, Depends()]) -> dict:              # Depends() = Depends(Pagination)
    return {"skip": p.skip, "limit": p.limit, "log": LOG}


@app.get("/plain")
def plain() -> dict:
    return {"log": LOG}


app.include_router(router)
```

```text
GET /plain                → {'log': ['audit']}
GET /admin/stats?skip=5   → {'skip': 5, 'limit': 10, 'log': ['audit', 'router_check']}
GET /admin/stats?limit=x  → 422
```

Залежність застосунку спрацювала скрізь, залежність роутера — лише під `/admin`, а помилку в параметрі класу FastAPI перевірив так само, як параметр функції.

## Коли саме виконується код після `yield` { #yield-timing }

Код після `yield` виконується після ендпоінта. Але **до чи після того, як клієнт отримав відповідь?** З FastAPI 0.118 — **після**, якщо не сказати інакше. Перевірка на справжньому сервері (uvicorn), де прибирання триває 1,5 с:

```python
def slow_cleanup():
    yield "res"
    time.sleep(1.5)


@app.get("/slow")
def slow(r: Annotated[str, Depends(slow_cleanup)]) -> dict: ...


@app.get("/slow-fn")
def slow_fn(r: Annotated[str, Depends(slow_cleanup, scope="function")]) -> dict: ...
```

```text
$ curl -w "перший байт %{time_starttransfer}s" localhost:8000/slow
slow:    перший байт 0.009s
slow-fn: перший байт 1.639s
```

| `scope` | Прибирання | Для чого |
|---|---|---|
| `"request"` (за замовчуванням) | після відправлення відповіді | закрити файл, повернути з'єднання в пул: клієнт не чекає |
| `"function"` (FastAPI ≥ 0.121) | після ендпоінта, **до** відповіді | `COMMIT`: клієнт має дізнатися, якщо він не вдався |
| `"lifespan"` (FastAPI ≥ 0.166) | при зупинці застосунку; до `yield` — один раз при старті | пул, HTTP-клієнт, модель ML — [нижче](#lifespan-deps) |

Для бази це принципово. `get_db` у News Hub робить `commit()` після `yield`. Зі `scope="request"` клієнт отримав би `201 Created`, а `COMMIT` міг би впасти вже потім, і новини в базі не було б. Тому з [кроку 3](../tutorials/03_sqlalchemy_alembic/index.md) сесію підключено як `Depends(get_db, scope="function")`, а тест `test_failed_commit_is_500_not_200` перевіряє, що впалий `COMMIT` дає клієнту `500`.

## `lifespan`: ресурси на весь час роботи сервера { #lifespan }

Залежність живе один запит. Те, що має жити довше (пул з'єднань, HTTP-клієнт, сховище), створюють у `lifespan`, а залежність лише віддає це з `app.state`:

```python
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.store = NewsStore()        # один раз при старті
    yield                                # сервер працює
    app.state.store.clear()              # один раз при зупинці


app = FastAPI(lifespan=lifespan)


def get_store(request: Request) -> NewsStore:
    return request.app.state.store
```

| | `lifespan` | залежність з `yield` |
|---|---|---|
| скільки разів | один на весь час роботи сервера | на кожен запит |
| що там створюють | пул з'єднань, клієнт Redis, HTTP-сесію, модель ML | сесію бази з пулу, транзакцію |
| прибирання | при зупинці сервера | після ендпоінта: після відповіді (`scope="request"`) або до неї (`scope="function"`) |

`@app.on_event("startup")` / `"shutdown"` — старий спосіб, у FastAPI він застарів. `lifespan` тримає старт і зупинку в одній функції, тож ресурс і його закриття видно поруч.

У тестах `lifespan` запускається лише з `with TestClient(app) as c:`.

### Lifespan-залежності: `Depends(scope="lifespan")` { #lifespan-deps }

З FastAPI 0.166 той самий ресурс можна оголосити як **залежність, що живе весь час роботи застосунку**. Документація FastAPI тепер радить саме її, а функцію `lifespan` — для готових обробників зі сторонніх бібліотек ([Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/lifespan/)):

- `Depends(f, scope="lifespan")` — FastAPI викликає `f` **один раз при старті**, а значення отримують усі запити;
- якщо `f` має `yield`, код після нього виконується **при зупинці**;
- lifespan-залежність може залежати від інших lifespan-залежностей (налаштування → пул), але не від запиту;
- `FastAPI(dependencies=[Depends(f, scope="lifespan")])` — виконати `f` при старті, навіть якщо значення не потрібне жодному ендпоінту (створити таблиці, прогріти кеш).

**Задача.** Пул з'єднань один на застосунок, а кожен запит бере з нього свою сесію. Код — [`examples/fastapi_limits/lifespan_deps_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_limits/lifespan_deps_demo.py):

```python
def database_url() -> str:
    return "postgresql://db/news"


def get_pool(url: Annotated[str, Depends(database_url, scope="lifespan")]) -> Iterator[Pool]:
    pool = Pool(url)            # до yield — при старті застосунку
    yield pool
    pool.close()                # після yield — при зупинці


PoolDep = Annotated[Pool, Depends(get_pool, scope="lifespan")]


def get_session(pool: PoolDep) -> Iterator[str]:      # звичайна залежність: на кожен запит
    yield pool.session()


SessionDep = Annotated[str, Depends(get_session)]


def create_tables(pool: PoolDep) -> None: ...


app = FastAPI(dependencies=[Depends(create_tables, scope="lifespan")])


@app.get("/news")
def list_news(session: SessionDep, pool: PoolDep) -> dict[str, str | int]: ...
```

```text
1) Старт застосунку: with TestClient(app) запускає lifespan
  [lifespan] database_url()
  [pool] відкрито пул до postgresql://db/news
  [lifespan] create_tables() через пул postgresql://db/news
   — старт завершено, далі три запити
  [request] видано сесія №1
  [request] видано сесія №2
  [request] видано сесія №3
   {'session': 'сесія №1', 'pool_id': 9824}
   {'session': 'сесія №2', 'pool_id': 9824}
   {'session': 'сесія №3', 'pool_id': 9824}
   той самий пул у всіх запитах: True
  [pool] пул закрито, видано сесій: 3
   — вийшли з with: зупинка
```

Порядок старту — від залежності до залежного: спершу `database_url`, потім пул, потім `create_tables`. Порівняно з `app.state`:

| | `lifespan` + `app.state` | `Depends(scope="lifespan")` |
|---|---|---|
| де створюється ресурс | у функції `lifespan` | у самій залежності, поруч з тим, хто її використовує |
| як отримати в ендпоінті | `request.app.state.pool` — без типу для mypy | `pool: PoolDep` — з типом |
| підміна в тестах | `app.state.pool = fake` або monkeypatch | `app.dependency_overrides[get_pool]` |
| з якої версії FastAPI | будь-якої | 0.166 |

**Тести.** Lifespan-залежності FastAPI шукає **при старті**, тому підміну ставлять **до** `with TestClient(app)` ([Testing Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/testing-lifespan/)):

```python
app.dependency_overrides[get_pool] = lambda: FakePool("memory://")
try:
    with TestClient(app) as client:
        print(client.get("/news").json()["session"])
finally:
    app.dependency_overrides.clear()
```

```text
  [pool] відкрито пул до memory://
  [lifespan] create_tables() через пул memory://
  [request] видано фейкова сесія
   фейкова сесія
```

**Помилка, яку FastAPI ловить одразу.** Lifespan-залежність створюється до першого запиту, тож запиту в неї немає. Спроба отримати `Request` падає ще при оголошенні маршруту, а не на першому запиті:

```text
DependencyScopeError: Lifespan dependency "request_path" requires "request" to be a dependency with scope="lifespan".
```

Ще дві межі з документації:

- маршрути з `include_router()` належать головному застосунку: lifespan-залежність ініціалізується при його старті, навіть якщо її використовує лише один маршрут роутера. **Змонтований** підзастосунок (`app.mount`) має власний lifespan, і старт головного його не запускає;
- кожен робочий процес (`uvicorn --workers 4`) має свій екземпляр ресурсу.

News Hub створює ресурси у функції `lifespan` і кладе їх в `app.state` (крок 2): так працює будь-яка версія FastAPI, і цей підхід лишається підтримуваним. Lifespan-залежність — новіший спосіб зробити те саме.

## Ліміт одночасності: `max_concurrency` { #max-concurrency }

**Задача.** У пулі бази 5 з'єднань, а одночасних запитів — 50. Без обмеження 50 сесій одночасно чекатимуть з'єднання з пулу, і частина впаде з тайм-аутом пулу. З FastAPI 0.163 залежність можна обмежити: `Depends(get_session, max_concurrency=5)` — не більше п'яти одночасних викликів, решта **чекає**, не займаючи потік ([Limit dependency concurrency](https://fastapi.tiangolo.com/advanced/advanced-dependencies/#limit-dependency-concurrency)).

Код — [`examples/fastapi_limits/concurrency_limit_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_limits/concurrency_limit_demo.py). «Сесія» триває 0,2 с, приходить 6 одночасних запитів:

```python
LimitedSession = Annotated[str, Depends(get_session, max_concurrency=2)]   # ОДИН об'єкт Depends — один ліміт


@app.get("/a")
async def route_a(session: LimitedSession) -> str: ...


@app.get("/b")
async def route_b(session: LimitedSession) -> str: ...


@app.get("/c")
async def route_c(session: Annotated[str, Depends(get_session, max_concurrency=2)]) -> str: ...   # власний ліміт
```

```text
Без ліміту:
  6 запитів ['/no-limit']: коди {200}, одночасно сесій ≤ 6, 0.2 с
max_concurrency=2, один SessionDep на /a і /b — ліміт спільний:
  6 запитів ['/a', '/b']: коди {200}, одночасно сесій ≤ 2, 0.6 с
/a через SessionDep і /c з власним Depends(..., max_concurrency=2) — ліміти окремі:
  6 запитів ['/a', '/c']: коди {200}, одночасно сесій ≤ 4, 0.4 с
```

Що видно:

- **Запити не відхиляються**, вони чекають: усі шість — `200`, але з лімітом 2 вони йдуть трьома хвилями (0,6 с замість 0,2). Це не rate limit і не `429`.
- **Ліміт належить об'єкту `Depends`, а не функції.** `/a` і `/b` через один `LimitedSession` ділять два місця. `/c` пише новий `Depends(get_session, max_concurrency=2)` — і має власні два місця, хоч функція та сама: разом 4.
- **Залежність з `yield` займає місце, доки не виконано код після `yield`.** А коли це відбувається, визначає `scope`: `"request"` — після відправлення відповіді, `"function"` — до неї. Для `scope="lifespan"` ліміт не має сенсу: значення створюється один раз. Обмежувати треба залежність, що видає сесію на запит, а не пул.

Межі, про які попереджає документація:

- ліміт **окремий для кожного процесу й циклу подій**: `--workers 2` з `max_concurrency=5` — до 10 сесій разом. Розміру пулу бази FastAPI не знає: ліміт підбирай під кількість з'єднань і залиш запас для інших частин застосунку;
- **взаємне блокування:** `Depends(get_session, max_concurrency=1, use_cache=False)` двічі в одному запиті — другий виклик чекає, поки закриється перший, а перший закриється лише наприкінці запиту. Якщо запиту потрібні кілька обмежених ресурсів, бери їх завжди в одному порядку.

## У News Hub { #news-hub }

| Залежність | Крок | Що дає |
|---|---|---|
| `StoreDep` → `get_store` | [2](../tutorials/02_fastapi_basics/depends_and_lifespan.md) | `NewsStore` з `app.state` |
| `get_scrapers` | 2 | словник скраперів; у тестах — фейк без мережі |
| `SessionDep` → `get_db` з `yield`, `scope="function"` | [3](../tutorials/03_sqlalchemy_alembic/index.md) | сесія бази на запит: `commit` після успіху й до відповіді, `rollback` при помилці |
| `get_llm_client` | [7](../tutorials/07_llm_api/index.md) | клієнт LLM; у тестах — `FakeLLM` |
| `AdminDep` | [8](../tutorials/08_security/index.md) | перевірка JWT: `401` / `403` до ендпоінта |

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `Depends(get_store())` — з дужками | функцію викликано один раз при імпорті, а не на кожен запит: `TypeError`, якщо їй потрібні аргументи | `Depends(get_store)` |
| глобальна змінна замість залежності | тести бачать дані одне одного, підміна — лише `monkeypatch` | `lifespan` + `Depends` |
| ресурс на весь сервер у залежності на запит | новий пул з'єднань на кожен запит | пул — у `lifespan` або `Depends(..., scope="lifespan")`, з'єднання з пулу — у залежності на запит |
| `dependency_overrides` для lifespan-залежності після входу в `with TestClient(app)` | підміна не діє: lifespan-залежності вже створено при старті | ставити підміну до `with` |
| новий `Depends(get_session, max_concurrency=5)` у кожному маршруті | у кожного маршруту свої 5 місць, разом — більше, ніж з'єднань у пулі | один alias `SessionDep = Annotated[..., Depends(..., max_concurrency=5)]` на всі маршрути |
| прибирання після `yield` без `try/finally` | при винятку ресурс не закривається | `try: yield x` / `finally: close()` або `with` |
| `commit()` після `yield` без `scope="function"` | клієнт отримує `201`, а `COMMIT` падає вже після відповіді | `Depends(get_db, scope="function")` |
| забули `app.dependency_overrides.clear()` | підміна з одного тесту протікає в інші | очищати у фікстурі після `yield` |

## Налагодження { #debugging }

- Додай тимчасовий журнал викликів, як `log` вище: так видно порядок, кешування і чи викликається прибирання.
- `/openapi.json` показує параметри залежностей як параметри ендпоінта (`skip`, `limit`, заголовок `x-api-key`). Звідти видно, що клієнт мусить передати.
- `AttributeError: 'State' object has no attribute ...` у тесті означає, що `lifespan` не запустився: потрібен `with TestClient(app)`.

## Безпека { #security }

- Перевірки доступу — залежностями: `dependencies=[Depends(verify_key)]` чи `AdminDep`. Вони виконуються до ендпоінта, і про них неможливо «забути» всередині функції.
- Секрети порівнюй `hmac.compare_digest`, а не `==`, щоб час порівняння не підказував, скільки символів збіглось. У прикладі вище `!=` — для простоти; у News Hub так не роблять ([крок 8](../tutorials/08_security/index.md)).
- `dependency_overrides` — лише для тестів. У робочому коді підміна перевірки доступу — діра.

## Питання { #questions }

1. Що означає `x: Annotated[T, Depends(get_x)]`?
2. Залежність потрібна двом іншим залежностям в одному запиті. Скільки разів вона виконається?
3. Коли виконується код після `yield` у залежності? А після `yield` у `lifespan`?
4. Чому в прикладі при `422` з'єднання все одно відкрили?
5. Що підмінити в тесті, щоб агрегатор не ходив у мережу?
6. Як застосувати перевірку до всіх маршрутів під `/admin`, не дописуючи її в кожен?
7. Чому `get_db` у News Hub підключено зі `scope="function"`?

??? success "Відповіді"

    1. Перед викликом ендпоінта виклич `get_x` і передай результат як `x`; `T` — тип для mypy і `/docs`.
    2. Один: у межах запиту результат кешується.
    3. Після ендпоінта: за замовчуванням — уже після відправлення відповіді, зі `scope="function"` — до неї. У `lifespan` — при зупинці сервера.
    4. FastAPI спершу обчислює всі залежності й параметри, збирає помилки і лише потім відповідає `422`. Тому `yield`-залежність має прибирати в `finally`.
    5. `app.dependency_overrides[get_scrapers]` — словник з фейковими скраперами, як у `tests/test_api.py`.
    6. `APIRouter(prefix="/admin", dependencies=[Depends(check)])`.
    7. `COMMIT` після `yield` має статися до відповіді: якщо він впаде, клієнт мусить отримати `500`, а не `201`.

## Що далі { #next }

[OpenAPI: опис API з коду](openapi.md).

**Джерела:** FastAPI — [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/), [Dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/), [Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/lifespan/), [Testing Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/testing-lifespan/), [Advanced Dependencies: max_concurrency](https://fastapi.tiangolo.com/advanced/advanced-dependencies/#limit-dependency-concurrency), [Testing Dependencies with Overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/).

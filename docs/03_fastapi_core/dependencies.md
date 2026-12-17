# Залежності: `Depends`

> **Що ти винесеш з цього розділу.** Ти побачиш, як ендпоінт отримує те, що йому потрібно, — спільні параметри, поточного користувача, з'єднання з базою, — не створюючи цього сам. Почнемо з однієї функції, яку ділять два ендпоінти, і з того, як FastAPI сам показує її параметри в `/docs`. Далі — клас як залежність, залежність від залежності, перевірка доступу без значення, `yield` для прибирання і підміна в тестах. Код: [`examples/fastapi_core/deps_basics_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/deps_basics_demo.py), вивід — справжній (FastAPI 0.168.1). Журнал викликів (`журнал: [...]`) показує, які функції FastAPI викликав і в якому порядку.

## Навіщо взагалі передавати залежності

Уяви, що в News Hub ти перевіряєш, як API показує список матеріалів. Для цього треба всього два перевірені записи. Але функція, яка читає список, сама відкриває робочу базу. Ти хочеш перевірити поведінку функції, а змушений ще й готувати базу. Зробімо так, щоб для тієї самої роботи їй можна було дати інше джерело даних.

Розділимо два рішення. **Функція вирішує, що робити зі з’єднанням. Той, хто її викликає, вирішує, яке з’єднання дати.** Тут з’єднання є залежністю: без нього функція не може виконати свою роботу. Передати його ззовні означає *впровадити залежність*. У звичайному Python це просто передати аргумент.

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

Щоб запустити цей приклад, збережи блок вище у файл `plain_deps.py` і виконай:

```bash
python plain_deps.py
```

Окремо зверни увагу на сам виклик: `list_items_injected(test_conn)`. Тут ти сам передаєш з’єднання. Далі зробимо HTTP-запит і подивимося, хто передасть аргумент замість тебе.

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

У прикладі `Connection` лише імітує з’єднання: він нічого не відкриває в мережі, а друкує повідомлення. Подивися на другий виклик. Спочатку зовнішній код створює `test_conn`, потім передає його в `list_items_injected`, а в кінці закриває. Сам пошук не вирішує, звідки взялося з’єднання. У першому варіанті іншого з’єднання навіть немає куди передати: вибір зроблено всередині функції.

??? question "Подумай: у другому варіанті з'єднання відкриває і закриває той, хто викликає функцію. Хто викликає ендпоінти у FastAPI?"
    Не ми, а сам FastAPI. Отже, і передавати ендпоінту залежності має він. Для цього є `Depends`.

## Проблема { #problem }

У скрипті ми самі написали `list_items_injected(test_conn)`. У вебзастосунку браузер надсилає HTTP-запит, а функцію маршруту викликає FastAPI. Клієнт може надіслати номер сторінки чи токен, але серверне з’єднання з базою він не надсилає. То звідки FastAPI має взяти аргумент, який потрібен функції?

З імені або типу параметра фреймворк не вгадає, яку базу відкрити чи як визначити поточного користувача. Ми вказуємо йому функцію, яка підготує потрібне значення. Саме для цього тут з’являється `Depends`.

## Як це вирішує FastAPI { #mental-model }

**Ендпоінт просить — FastAPI дає.** Параметр `x: Annotated[T, Depends(get_x)]` означає: «перед викликом ендпоінта виклич `get_x` і передай результат як `x`». У цьому записі `x` — аргумент маршруту, `T` — очікуваний тип, а `get_x` — постачальник значення. `Depends` передає FastAPI інструкцію: **спочатку підготуй значення, потім виклич маршрут із готовим аргументом**. Якщо викликати маршрут напряму, як звичайну функцію Python, потрібно передати аргумент самому: анотація нічого не підставляє.

Далі візьмемо не з’єднання з базою, а простіший випадок: два маршрути, яким потрібні однакові параметри пошуку й пагінації. Вони прийдуть з адреси запиту, FastAPI передасть їх у `common_parameters`, і лише результат цієї функції отримає маршрут. За цим прикладом зручно простежити всі три ролі: **клієнт надсилає дані, залежність готує значення, маршрут ним користується**.

## Крок 1. Спільні параметри двох ендпоінтів { #first }

Два ендпоінти — список книг і список читачів — приймають однакові параметри: пошук `q`, `skip`, `limit`. Писати їх двічі — двічі помилятись. Винесемо їх в одну функцію:

```python
def common_parameters(q: str | None = None, skip: int = 0, limit: int = 100) -> dict:
    return {"q": q, "skip": skip, "limit": limit}


CommonsDep = Annotated[dict, Depends(common_parameters)]


@app.get("/items")
def read_items(commons: CommonsDep) -> dict:
    return {"items": commons}


@app.get("/users")
def read_users(commons: CommonsDep) -> dict:
    return {"users": commons}
```

- `common_parameters` — звичайна функція з параметрами, як у ендпоінта. FastAPI читає її підпис так само, як підпис ендпоінта.
- `Depends(common_parameters)` — «виклич цю функцію сам». Зверни увагу: **без дужок** після імені. Ми передаємо функцію, а не результат її виклику.
- `CommonsDep = Annotated[dict, Depends(common_parameters)]` — псевдонім, щоб не повторювати запис у кожному ендпоінті. Тип `dict` бачать Python і mypy, а `Depends(...)` — FastAPI.

### Як самому викликати ці маршрути

Повний приклад уже є в репозиторії. З кореня `news_hub` у середовищі з FastAPI та HTTPX запусти його командою:

```bash
python examples/fastapi_core/deps_basics_demo.py
```

А якщо хочеш зробити **один запит самостійно**, створи в корені репозиторію файл `try_depends.py`:

```python title="try_depends.py"
from fastapi.testclient import TestClient

from examples.fastapi_core.deps_basics_demo import LOG, app

with TestClient(app) as client:
    LOG.clear()
    response = client.get("/items", params={"q": "dune", "limit": 5})
    print(response.status_code, response.json())
    print("журнал:", LOG)
```

Запусти `python try_depends.py`. `client.get(...)` робить HTTP-запит до застосунку без запуску окремого сервера. Ти передаєш лише `q` і `limit`. FastAPI сам викликає `common_parameters` і передає результат у `read_items`, тому в твоєму виклику немає аргументу `commons`. Заміни цей рядок на `client.get("/users", params={"limit": "abc"})` і подивися, що зміниться у відповіді та журналі.

??? question "Подумай: що відповість `GET /users?limit=abc`? Чи встигне виконатися `common_parameters`?"
    ```text
       GET /items?q=dune&limit=5      → 200 {'items': {'q': 'dune', 'skip': 0, 'limit': 5}}
                                        журнал: ['common_parameters']
       GET /users                     → 200 {'users': {'q': None, 'skip': 0, 'limit': 100}}
                                        журнал: ['common_parameters']
       GET /users?limit=abc           → 422 [(['query', 'limit'], 'Input should be a valid integer, unable to parse string as an integer')]
                                        журнал: []
    ```

    Ні. Параметри залежності FastAPI перевіряє так само, як параметри ендпоінта, і **до** виклику функції: на `limit=abc` — `422`, а журнал порожній. Залежність отримує лише перевірені дані.

### Інтеграція з OpenAPI { #openapi }

Ендпоінт `read_items` не має жодного параметра `q`, `skip` чи `limit` у своєму підписі. Чи знає про них документація?

```text
   OpenAPI: параметри /items і /users
   /items [('q', 'query'), ('skip', 'query'), ('limit', 'query')]
   /users [('q', 'query'), ('skip', 'query'), ('limit', 'query')]
```

Знає. FastAPI обходить усі залежності ендпоінта і додає їхні параметри до опису API. Тому в `/docs` клієнт бачить `q`, `skip`, `limit` у обох ендпоінтах, а ти написав їх один раз. Те саме з заголовками, тілом і вкладеними залежностями: усе, що залежність вимагає від запиту, потрапляє в OpenAPI.

!!! tip "Лише згрупувати параметри? Модель."
    Якщо залежність тільки збирає й перевіряє поля запиту, як `common_parameters`, документація FastAPI радить простіше — модель параметрів: `commons: Annotated[Commons, Query()]` ([Параметри шляху і запиту → модель](path_and_query.md#query-model)). Залежності потрібні там, де є **логіка**: перевірка доступу, ресурс, який треба відкрити й закрити, обчислення.

## Крок 2. Клас як залежність { #class }

`Depends` приймає будь-що, що можна викликати. Клас теж можна викликати — `Pagination(...)` створює об'єкт. Тоді параметри `__init__` стають параметрами запиту, а ендпоінт отримує готовий об'єкт з підказками в редакторі:

```python
class Pagination:
    def __init__(self, skip: int = 0, limit: int = 10) -> None:
        self.skip, self.limit = skip, limit


@app.get("/books")
def read_books(page: Annotated[Pagination, Depends()]) -> dict:     # Depends() = Depends(Pagination)
    return {"skip": page.skip, "limit": page.limit}
```

```text
   GET /books?skip=20             → 200 {'skip': 20, 'limit': 10}
```

Коли тип і залежність — той самий клас, `Depends()` можна писати без аргументу: FastAPI візьме клас з типу.

## Крок 3. Залежність, яка сама залежить { #sub-dependencies }

Перевірити користувача — це два кроки: дістати токен з заголовка і перевірити його. Кожен крок — своя залежність, і друга просить першу:

```python
def get_token(x_token: Annotated[str, Header()]) -> str:
    return x_token


def get_current_user(token: Annotated[str, Depends(get_token)]) -> str:
    if token != "secret":
        raise HTTPException(401, "невірний токен")
    return "olia"


UserDep = Annotated[str, Depends(get_current_user)]


@app.get("/me")
def me(user: UserDep, token: Annotated[str, Depends(get_token)]) -> dict:
    return {"user": user, "token_len": len(token)}
```

Ендпоінт `/me` просить `get_token` **двічі**: напряму і через `get_current_user`. У тому самому `with TestClient(app) as client` виклич `client.get("/me", headers={"X-Token": "secret"})`. Токен іде в заголовку HTTP-запиту, а не як аргумент `me(...)`.

??? question "Подумай: скільки разів FastAPI викличе `get_token` на один запит?"
    ```text
       GET /me (X-Token: secret)      → 200 {'user': 'olia', 'token_len': 6}
                                        журнал: ['get_token', 'get_current_user', 'ендпоінт /me']
       GET /me (X-Token: wrong)       → 401 {'detail': 'невірний токен'}
                                        журнал: ['get_token', 'get_current_user']
       GET /me (без заголовка)        → 422 [(['header', 'x-token'], 'Field required'), (['header', 'x-token'], 'Field required')]
                                        журнал: []
    ```

    Один. У межах одного запиту FastAPI запам'ятовує результат залежності і віддає його всім, хто просить. Тому дорогу операцію (запит до бази за користувачем) можна просити з кількох місць без зайвої роботи.

    З `401`: `get_current_user` кинула `HTTPException`, і до ендпоінта справа не дійшла. Без заголовка — `422` ще до виклику залежностей. Помилка в `detail` двічі, бо заголовок `X-Token` просять два місця підпису.

Залежності утворюють **дерево**: ендпоінт — корінь, його залежності — гілки, їхні залежності — нижчі гілки. FastAPI обходить дерево знизу вгору для кожного запиту.

## Крок 4. Перевірка без значення: `dependencies=[...]` { #decorator }

Видаляти книгу може лише користувач з правильним токеном. Але самому ендпоінту ім'я користувача не потрібне. Тоді залежність ставлять у декоратор:

```python
@app.delete("/books/{book_id}", dependencies=[Depends(get_current_user)])
def delete_book(book_id: int) -> dict:
    return {"deleted": book_id}
```

Виклик через попередній `client`: `client.delete("/books/3", headers={"X-Token": "secret"})`.

```text
   DELETE /books/3 (secret)       → 200 {'deleted': 3}
                                    журнал: ['get_token', 'get_current_user', 'ендпоінт delete']
```

Залежність виконалась до ендпоінта, як і раніше, але її значення ніхто не отримує. Перевірку видно одразу в декораторі, і її неможливо «забути» всередині функції.

### Чотири рівні { #levels }

Та сама функція-залежність працює на чотирьох рівнях:

| Рівень | Запис | Для чого |
|---|---|---|
| параметр ендпоінта | `x: Annotated[T, Depends(get_x)]` | ендпоінту потрібне значення |
| декоратор операції | `@app.get(..., dependencies=[Depends(check)])` | лише перевірка, значення не потрібне |
| роутер | `APIRouter(prefix="/admin", dependencies=[Depends(router_check)])` | усі маршрути модуля: наприклад, усе під `/admin` — лише адміну |
| застосунок | `FastAPI(dependencies=[Depends(audit)])` | кожен ендпоінт: аудит, ключ API для всього сервісу |

Приклад, де працюють три рівні одразу — застосунок, роутер і клас-залежність з [кроку 2](#class):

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


## Крок 5. Відкрити — віддати — прибрати: `yield` { #yield }

Деякі ресурси треба не лише створити, а й закрити: з'єднання з базою, файл. Залежність з `yield` робить це в одному місці:

```python
def get_db() -> Iterator[str]:
    LOG.append("відкрили з'єднання")
    try:
        yield "db-1"
    finally:
        LOG.append("закрили з'єднання")


@app.get("/count")
def count(db: Annotated[str, Depends(get_db)]) -> dict:
    ...
```

```text
   GET /count                     → 200 {'db': 'db-1', 'count': 3}
                                    журнал: ["відкрили з'єднання", 'ендпоінт працює з db-1', "закрили з'єднання"]
```

Код до `yield` — підготовка, значення після `yield` отримує ендпоінт, код після `yield` — прибирання, коли ендпоінт закінчив. `try/finally` гарантує прибирання і тоді, коли ендпоінт упав з винятком.

??? question "Подумай: прибирання виконується після ендпоінта. А до того, як клієнт отримав відповідь, чи після?"
    За замовчуванням — **після** відповіді. Для закриття файлу це добре: клієнт не чекає. А для `COMMIT` бази — небезпечно: клієнт отримає `201`, а `COMMIT` може впасти вже потім. Як це керується параметром `scope` — у наступному розділі: [Залежності: час життя і ліміти](dependencies_lifecycle.md#yield-timing).

## Крок 6. Підміна в тестах { #overrides }

Тестувати `/me` зі справжньою перевіркою токена незручно. Залежність можна підмінити, не чіпаючи жодного ендпоінта:

```python
app.dependency_overrides[get_current_user] = lambda: "тестовий користувач"
```

```text
   GET /me (без перевірки токена) → 200 {'user': 'тестовий користувач', 'token_len': 8}
                                    журнал: ['get_token', 'ендпоінт /me']
```

`get_current_user` у журналі немає: FastAPI викликав підміну замість неї. А `get_token` лишився, бо ендпоінт просить його ще й напряму. Після тесту підміну прибирають: `app.dependency_overrides.clear()`. Як це робити у фікстурах — [Тестування FastAPI](../07_testing/testing_fastapi.md).

## Усе разом: журнал одного запиту { #all-together }

Тепер — приклад, де працює все одразу: чотири залежності — перевірка ключа, з'єднання з `yield`, пагінація і «репозиторій», який сам залежить від з'єднання й пагінації:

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

Щоб відтворити цей приклад окремо, збережи попередній блок як `ex_deps.py`. Під імпортами додай `from fastapi.testclient import TestClient`, а в кінці файлу додай блок із викликами нижче. Запусти `python ex_deps.py`.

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

## Ресурс на весь час роботи сервера { #lifespan }

Залежність живе один запит. Пул з'єднань, HTTP-клієнт, модель машинного навчання мають жити, поки працює сервер: створити один раз при старті, закрити при зупинці. Для цього є `lifespan` і lifespan-залежності `Depends(..., scope="lifespan")` — [Залежності: час життя і ліміти](dependencies_lifecycle.md#lifespan).

## У News Hub { #news-hub }

| Залежність | Крок | Що дає |
|---|---|---|
| `StoreDep` → `get_store` | [2](../tutorials/02_fastapi_basics/depends_and_lifespan.md) | одне `NewsStore` на весь час роботи: `Depends(get_store, scope="lifespan")` |
| `get_scrapers` | 2 | словник скраперів; у тестах — фейк без мережі |
| `SessionDep` → `get_db` з `yield` | [3](../tutorials/03_sqlalchemy_alembic/index.md) | сесія бази на запит: `commit` після успіху, `rollback` при помилці ([час життя](dependencies_lifecycle.md#yield-timing)) |
| `RowDep` → `get_news_or_404` | [3](../tutorials/03_sqlalchemy_alembic/endpoint_inputs.md) | новина за `news_id` або `404` — до ендпоінта |
| `get_llm_client` | [7](../tutorials/07_llm_api/index.md) | клієнт LLM; у тестах — `FakeLLM` |
| `AdminDep` у `dependencies=[AdminDep]` | [8](../tutorials/08_security/index.md) | перевірка JWT: `401` / `403` до ендпоінта |

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `Depends(get_store())` — з дужками | функцію викликано один раз при імпорті, а не на кожен запит: `TypeError`, якщо їй потрібні аргументи | `Depends(get_store)` |
| `store = Depends(get_store)` без `Annotated` | працює, але залежність стоїть на місці значення за замовчуванням і не виноситься в псевдонім | `store: Annotated[NewsStore, Depends(get_store)]` або `StoreDep` |
| глобальна змінна замість залежності | тести бачать дані одне одного, підміна — лише `monkeypatch` | залежність + `dependency_overrides` |
| прибирання після `yield` без `try/finally` | при винятку ресурс не закривається | `try: yield x` / `finally: close()` або `with` |
| забули `app.dependency_overrides.clear()` | підміна з одного тесту протікає в інші | очищати у фікстурі після `yield` |
| залежність лише групує параметри запиту | зайвий шар | модель параметрів з `Query()` |

## Налагодження { #debugging }

- Додай тимчасовий журнал викликів, як `log` вище: так видно порядок, кешування і чи викликається прибирання.
- `/openapi.json` показує параметри залежностей як параметри ендпоінта (`skip`, `limit`, заголовок `x-api-key`). Звідти видно, що клієнт мусить передати.
- `AttributeError: 'State' object has no attribute ...` у тесті означає, що `lifespan` не запустився: потрібен `with TestClient(app)`.

## Безпека { #security }

- Перевірки доступу — залежностями: `dependencies=[Depends(verify_key)]` чи `AdminDep`. Вони виконуються до ендпоінта, і про них неможливо «забути» всередині функції.
- Секрети порівнюй `hmac.compare_digest`, а не `==`, щоб час порівняння не підказував, скільки символів збіглось. У прикладі вище `!=` — для простоти; у News Hub так не роблять ([крок 8](../tutorials/08_security/index.md)).
- `dependency_overrides` — лише для тестів. У робочому коді підміна перевірки доступу — діра.

## Перевір себе { #questions }

1. Що означає `x: Annotated[T, Depends(get_x)]`? Чому `get_x` без дужок?
2. Ендпоінт не має параметра `limit`, а `/docs` його показує. Звідки він?
3. Залежність потрібна двом іншим залежностям в одному запиті. Скільки разів вона виконається?
4. Чим `user: UserDep` у параметрах відрізняється від `dependencies=[Depends(get_current_user)]`?
5. Чому в прикладі «усе разом» при `422` з'єднання все одно відкрили?
6. Що підмінити в тесті, щоб агрегатор не ходив у мережу?
7. Як застосувати перевірку до всіх маршрутів під `/admin`, не дописуючи її в кожен?

??? success "Відповіді"

    1. Перед викликом ендпоінта виклич `get_x` і передай результат як `x`; `T` — тип для mypy і `/docs`. Без дужок, бо передаємо саму функцію: викликати її на кожен запит буде FastAPI.
    2. З залежності: FastAPI додає параметри всіх залежностей ендпоінта до його опису в OpenAPI.
    3. Один: у межах запиту результат кешується.
    4. У параметрах ендпоінт отримує значення (ім'я користувача). У `dependencies=[...]` залежність лише виконується — як перевірка, значення нікому не передається.
    5. FastAPI спершу обчислює всі залежності й параметри, збирає помилки і лише потім відповідає `422`. Тому `yield`-залежність має прибирати в `finally`.
    6. `app.dependency_overrides[get_scrapers]` — словник з фейковими скраперами, як у `tests/test_api.py`.
    7. `APIRouter(prefix="/admin", dependencies=[Depends(check)])` — докладно в розділі [Більший застосунок](routers.md).

## Що далі { #next }

[Залежності: час життя і ліміти](dependencies_lifecycle.md) — коли саме виконується прибирання після `yield`, ресурси на весь час роботи сервера і ліміт одночасних викликів.

**Джерела:** FastAPI — [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/) (розділ «Integrated with OpenAPI»), [Classes as Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/classes-as-dependencies/), [Sub-dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/sub-dependencies/), [Dependencies in path operation decorators](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-in-path-operation-decorators/), [Global Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/global-dependencies/), [Dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/), [Testing Dependencies with Overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/).

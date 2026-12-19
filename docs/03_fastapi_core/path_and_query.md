# Параметри шляху і запиту

> **Що ти винесеш з цього розділу.** Ти навчишся читати адресу запиту так, як її читає FastAPI: що в ній — частина шляху, що — рядок запиту після `?`, і як FastAPI вирішує, куди покласти кожне значення. Спершу вручну викличемо звичайну Python-функцію, потім передамо ті самі аргументи через URL і додамо правила `Path` та `Query`. Нижче окремо є лабораторні приклади, зокрема модель фільтрів. Код для лабораторної частини: [`examples/fastapi_core/path_query_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/path_query_demo.py). Запуск — `python path_query_demo.py`, увесь вивід нижче — справжній (FastAPI 0.168.1).

## 1. Що саме браузер надсилає?

Редактор відкриває новину №42 і хоче побачити лише перші 30 символів заголовка. Для цього навчальний API отримує:

```http
GET /news/42?max_chars=30 HTTP/1.1
```

Знайди в адресі знак `?`. Ліворуч — **шлях** `/news/42`: він каже, яку новину відкриваємо. Праворуч — **параметр запиту** `max_chars=30`: він уточнює, як повернути результат. Заміни `42` на `7`, і попросиш іншу новину. Заміни лише `30` на `15`, і попросиш інше представлення тієї самої новини.

Це ролі в **цьому** API. Сам по собі символ `?` не означає, що параметр можна пропустити. Обов’язковість визначає контракт ендпоінта.

## 2. Почнемо зі звичайної функції

У Python ми могли б передати обидва аргументи вручну:

```python
def read_news(news_id: int, max_chars: int = 80):
    return {"news_id": news_id, "max_chars": max_chars}


print(read_news(news_id=42, max_chars=30))
print(read_news(news_id=42))
```

Перший виклик дає `{'news_id': 42, 'max_chars': 30}`, другий — `{'news_id': 42, 'max_chars': 80}`. Ця функція ще не шукає новин: вона повертає аргументи, щоб було видно, що отримала. У Python джерело аргументів зрозуміле: їх передали ми самі.

## 3. Як FastAPI заповнює ті самі аргументи?

У вебзастосунку виклик робитиме FastAPI. Додамо до тієї самої функції маршрут:

```python title="params_app.py"
from fastapi import FastAPI

app = FastAPI()


@app.get("/news/{news_id}")
def read_news(news_id: int, max_chars: int = 80):
    return {"news_id": news_id, "max_chars": max_chars}
```

Спочатку FastAPI звіряє шлях `/news/42` із шаблоном `/news/{news_id}`. Ім’я `news_id` є у фігурних дужках, отже аргумент береться **зі шляху**. Імені `max_chars` у шаблоні немає; для цього простого параметра FastAPI шукає значення **після `?`**. Обидва значення приходять текстом, але анотації `int` підказують, як їх перетворити.

Коли підготовка вдалася, виклик можна уявити як `read_news(news_id=42, max_chars=30)`. Тобі не треба самому ділити URL на частини.

### Зроби запит самостійно

Збережи застосунок у `params_app.py`. Поруч створи `try_params.py` і запусти `python try_params.py` у середовищі з FastAPI й HTTPX:

```python title="try_params.py"
from fastapi.testclient import TestClient

from params_app import app

with TestClient(app) as client:
    response = client.get("/news/42", params={"max_chars": 30})
    print(response.status_code, response.json())
```

Побачиш `200 {'news_id': 42, 'max_chars': 30}`. Замінивши рядок виклику на `client.get("/news/42")`, отримаєш `max_chars=80`. А без номера, на `/news`, цей маленький застосунок поверне `404`: шаблон `/news/{news_id}` вимагає ще один сегмент шляху.

## 4. Навіщо тоді `Path()` і `Query()`?

У першій версії `/news/0?max_chars=5000` проходить. Для Python обидва числа коректні, але для нашого API вони неприйнятні. Тому тепер опишемо правила: ID має бути додатним, довжина прев’ю — від 1 до 200. **Заміни попередній вміст `params_app.py`** на:

```python title="params_app.py · з межами"
from typing import Annotated

from fastapi import FastAPI, Path, Query

app = FastAPI()


@app.get("/news/{news_id}")
def read_news(
    news_id: Annotated[int, Path(ge=1)],
    max_chars: Annotated[int, Query(ge=1, le=200)] = 80,
):
    return {"news_id": news_id, "max_chars": max_chars}
```

У цих прикладах FastAPI й так знає, де шукати обидва значення. `Path(ge=1)` і `Query(ge=1, le=200)` додають **обмеження**, а `= 80` лишається звичайним значенням за замовчуванням.

| Виклик через `client` | Що станеться |
|---|---|
| `client.get("/news/42", params={"max_chars": 30})` | `200`, обидва аргументи передано. |
| `client.get("/news/42")` | `200`, FastAPI підставив `80`. |
| `client.get("/news/0")` | `422`, у `loc` буде `["path", "news_id"]`. |
| `client.get("/news/42", params={"max_chars": 5000})` | `422`, у `loc` буде `["query", "max_chars"]`. |

Діагностувати помилку тепер можна за одним полем: `path` означає, що перевірка не пройшла в самому шляху; `query` означає, що не підійшло значення після `?`. `422` говорить про некоректний вхід. У справжньому API коректний номер, якого немає в базі, може дати `404`; наш навчальний маршрут базу не читає.

## 5. Де це в News Hub і як не сплутати з `Depends`

У [реальному `api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py) `GET /api/news/42` має параметр шляху `news_id`. А `GET /api/news?limit=5&lang=uk` бере `limit` і `lang` із рядка запиту. Параметр `q` у `GET /api/news/search?q=гривн` теж query, але **обов’язковий**: у підписі для нього немає значення за замовчуванням.

Запитай себе про кожен аргумент: **хто його дає?** `news_id` і `limit` надсилає клієнт. Репозиторій `repo` готує сервер через [`Depends`](dependencies.md). Не потрібно пояснювати сесію бази, щоб відповісти, де в URL знаходиться `limit`.

## Лабораторні приклади: каталог бібліотеки { #story }

Оксана робить API для бібліотеки. Андрій пише до нього мобільний застосунок. Перше, що йому потрібно, — показати одну книгу за номером і список книг сторінками.

Андрій питає: «Як мені попросити книгу номер 7? І як — другу сторінку списку по 10 книг?»

??? question "Подумай: де в адресі `https://library.example/books/7?lang=uk` номер книги, а де — побажання клієнта?"
    `/books/7` — це **шлях**: адреса самої книги, як номер квартири. `7` тут — частина адреси, без нього це вже інша адреса.

    `?lang=uk` — **рядок запиту** (query string): побажання до тієї самої адреси, як «принесіть українською». Його може й не бути, і адреса лишиться та сама.

Це розрізнення — головне в розділі. Усе інше — деталі, як FastAPI з ним працює.

## Крок 1. Параметр шляху { #path }

Найпростіший ендпоінт: номер книги — частина адреси.

```python
@app.get("/books/{book_id}")
def get_book(book_id: int) -> dict:
    return {"book_id": book_id, "type": type(book_id).__name__}
```

`{book_id}` у шляху — «тут буде змінна частина». Аргумент функції з **таким самим ім'ям** отримає її значення.

??? question "Подумай: з адреси приходить текст. Що отримає функція на `/books/7`: рядок `\"7\"` чи число `7`? А що буде на `/books/abc`?"
    ```text
       GET /books/7                           → 200 {'book_id': 7, 'type': 'int'}
       GET /books/abc                         → 422 [(['path', 'book_id'], 'Input should be a valid integer, unable to parse string as an integer')]
    ```

    На `/books/7` функція отримала **число**: анотація `book_id: int` каже FastAPI перетворити текст на `int`. На `/books/abc` перетворити не вдалось, і клієнт отримав `422` ще до виклику функції. `loc: ['path', 'book_id']` каже, **де** помилка: у шляху, у параметрі `book_id`.

Запам'ятай форму `loc`: перше слово — **звідки** FastAPI чекав значення (`path`, `query`, `body`, `header`). Далі в розділі ти побачиш усі варіанти.

### Обмеження для шляху: `Path` { #path-validation }

Номер книги `0` чи `-5` — теж числа, але книг з такими номерами не буває. Правило «від 1» записують поруч з типом:

```python
from typing import Annotated
from fastapi import Path


@app.get("/v2/books/{book_id}")
def get_book_v2(book_id: Annotated[int, Path(ge=1, description="номер книги, від 1")]) -> dict:
    return {"book_id": book_id}
```

```text
   GET /v2/books/0                        → 422 [(['path', 'book_id'], 'Input should be greater than or equal to 1')]
   GET /v2/books/2                        → 200 {'book_id': 2}
```

`Annotated[int, Path(ge=1)]` читається як «тип `int`, а до нього примітка для FastAPI: це шлях, і число не менше 1». `ge` — greater or equal, «не менше». Пара до нього — `le`, less or equal, «не більше»; є ще `gt` і `lt` — строго більше й менше.

!!! note "Чому `Annotated`"
    Документація FastAPI радить записувати правила саме так: тип і правила — в `Annotated[...]`, значення за замовчуванням — звичайне Python-значення після `=`. Старий запис `book_id: int = Path(ge=1)` теж працює, але ставить правило на місце значення за замовчуванням. Докладно — [Анотації типів → `Annotated`](../02_typing_and_pydantic/type_hints.md).

## Крок 2. Параметри рядка запиту { #query }

Тепер список сторінками. Номер сторінки — не частина адреси списку, а побажання. Тож — рядок запиту:

```python
@app.get("/books")
def list_books(skip: int = 0, limit: int = 10) -> list[dict]:
    return BOOKS[skip: skip + limit]
```

У шляху `/books` немає `{skip}` чи `{limit}`. Тому FastAPI шукає їх після `?`.

??? question "Подумай: що відповість сервер на кожен з чотирьох запитів? Особливо на останній, з одруківкою `limti`."
    ```text
       GET /books                             → 200 [{'id': 1, 'title': 'Dune', ...}, {'id': 2, 'title': 'Solaris', ...}, {'id': 3, 'title': 'Тигролови', ...}]
       GET /books?skip=1&limit=1              → 200 [{'id': 2, 'title': 'Solaris', 'year': 1961, 'lang': 'pl'}]
       GET /books?limit=abc                   → 422 [(['query', 'limit'], 'Input should be a valid integer, unable to parse string as an integer')]
       GET /books?limti=1                     → 200 [{'id': 1, ...}, {'id': 2, ...}, {'id': 3, ...}]
    ```

    - Без параметрів спрацювали значення за замовчуванням: `skip=0`, `limit=10`.
    - `limit=abc` — `422`, і тепер `loc` починається з `query`.
    - `limti=1` — **жодної помилки**. Невідомі параметри FastAPI просто ігнорує, тож одруківка мовчки дала «без обмеження». Як це виправити — у [кроці 6](#query-model).

### Обов'язковий, необов'язковий, так/ні { #required }

Значення за замовчуванням вирішує, чи обов'язковий параметр:

```python
@app.get("/search")
def search(q: str, lang: str | None = None, exact: bool = False) -> dict:
    return {"q": q, "lang": lang, "exact": exact}
```

| Запис | Що означає |
|---|---|
| `q: str` | значення за замовчуванням немає → **обов'язковий** |
| <code>lang: str &#124; None = None</code> | необов'язковий; не передали — `None` |
| `exact: bool = False` | необов'язковий; FastAPI розуміє `true`/`false`, `1`/`0`, `yes`/`no`, `on`/`off` |

```text
   GET /search?q=dune                     → 200 {'q': 'dune', 'lang': None, 'exact': False}
   GET /search                            → 422 [(['query', 'q'], 'Field required')]
   GET /search?q=dune&lang=en&exact=yes   → 200 {'q': 'dune', 'lang': 'en', 'exact': True}
   GET /search?q=dune&exact=maybe         → 422 [(['query', 'exact'], 'Input should be a valid boolean, unable to interpret input')]
```

??? question "Подумай: чому для `lang` недостатньо написати `lang: str | None`, без `= None`?"
    Бо обов'язковість вирішує **значення за замовчуванням**, а не тип. `str | None` каже лише «можна передати `None`». Без `= None` параметр лишається обов'язковим: клієнт мусить його передати, хай навіть порожнім. Те саме правило діє в моделях Pydantic — [Моделі Pydantic 2](../02_typing_and_pydantic/pydantic_models.md).

## Крок 3. Правила для рядка запиту: `Query` { #query-validation }

Андрій ненавмисно попросив `?limit=500`, і сервер віддав усю базу. Пошук за однією літерою `?q=s` теж знаходить майже все. Потрібні межі. Їх пишуть так само, як для шляху, лише замість `Path` — `Query`:

```python
@app.get("/v2/books")
def list_books_v2(
    q: Annotated[str | None, Query(min_length=2, max_length=50)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    lang: Literal["uk", "en", "pl"] | None = None,
) -> list[dict]:
    ...
```

- `limit: Annotated[int, Query(ge=1, le=100)] = 10` — три частини зліва направо: **тип** `int`, **правила** `Query(ge=1, le=100)`, **значення за замовчуванням** `10`.
- `Literal["uk", "en", "pl"]` — «лише одне з цих значень». Для переліку окремий `Query` не потрібен: правило вже в типі.

```text
   GET /v2/books?q=s                      → 422 [(['query', 'q'], 'String should have at least 2 characters')]
   GET /v2/books?limit=500                → 422 [(['query', 'limit'], 'Input should be less than or equal to 100')]
   GET /v2/books?lang=de                  → 422 [(['query', 'lang'], "Input should be 'uk', 'en' or 'pl'")]
   GET /v2/books?q=sol&lang=pl            → 200 [{'id': 2, 'title': 'Solaris', 'year': 1961, 'lang': 'pl'}]
```

??? question "Подумай: ми написали правила лише в коді. Звідки Андрій дізнається, що `limit` не може бути більшим за 100?"
    З документації, яку FastAPI будує з тих самих правил. Ось як він описав параметри в `/openapi.json` (і, отже, в `/docs`):

    ```text
       q      in=query required=False schema={'anyOf': [{'type': 'string', 'minLength': 2, 'maxLength': 50}, {'type': 'null'}], 'title': 'Q'}
       limit  in=query required=False schema={'type': 'integer', 'maximum': 100, 'minimum': 1, 'default': 10, 'title': 'Limit'}
       lang   in=query required=False schema={'anyOf': [{'enum': ['uk', 'en', 'pl'], 'type': 'string'}, {'type': 'null'}], 'title': 'Lang'}
    ```

    `le=100` став `maximum: 100`, `Literal` — `enum`. Перевірка й документація — один запис, тож розійтися вони не можуть. Докладно — [OpenAPI](openapi.md).

Що ще вміє `Query` (і `Path`): `pattern` — регулярний вираз для рядка, `description` — текст у `/docs`, `alias` — інше ім'я в адресі (`Query(alias="item-query")`, якщо ім'я з дефісом не може бути назвою змінної Python), `deprecated=True` — позначити параметр застарілим.

## Крок 4. Кілька значень одного параметра { #list }

Фільтр за кількома тегами: `?tag=sf&tag=classic`. Для цього тип — список, і `Query()` обов'язковий: без нього FastAPI вирішив би, що список — це тіло запиту.

```python
@app.get("/tags")
def tags(tag: Annotated[list[str], Query()] = []) -> dict:
    return {"tag": tag}
```

```text
   GET /tags?tag=sf&tag=classic           → 200 {'tag': ['sf', 'classic']}
   GET /tags                              → 200 {'tag': []}
```

`= []` у Python зазвичай небезпечний: один список на всі виклики. FastAPI копіює значення за замовчуванням для кожного запиту, тож тут це безпечно.

## Крок 5. Порядок маршрутів { #route-order }

Оксана додала ендпоінт «мій профіль» — `/users/me` — поруч з уже наявним `/users/{user_id}`:

```python
@app.get("/users/{user_id}")
def get_user(user_id: int) -> dict:
    return {"user_id": user_id}


@app.get("/users/me")                      # оголошено ПІСЛЯ
def me() -> dict:
    return {"user": "я"}
```

??? question "Подумай: що отримає Андрій на `GET /users/me`?"
    ```text
       GET /users/me                          → 422 [(['path', 'user_id'], 'Input should be a valid integer, unable to parse string as an integer')]
    ```

    Маршрути перевіряються **в порядку оголошення**, і перший збіг перемагає. `/users/me` підійшов під шаблон `/users/{user_id}` з `user_id="me"`. Далі FastAPI спробував перетворити `"me"` на `int` і відповів `422`. До `/users/me` справа не дійшла.

Ліки — конкретні шляхи оголошувати **перед** шляхами з параметрами:

```python
@app.get("/members/me")                    # конкретний — першим
def member_me() -> dict: ...


@app.get("/members/{member_id}")
def get_member(member_id: int) -> dict: ...
```

```text
   GET /members/me                        → 200 {'member': 'я'}
   GET /members/5                         → 200 {'member_id': 5}
```

У News Hub так само: `/api/news/search` оголошено **до** `/api/news/{news_id}`, з коментарем у коді ([крок 3](../tutorials/03_sqlalchemy_alembic/crud.md)).

## Крок 6. Багато параметрів — одна модель { #query-model }

Фільтрів стає дедалі більше: пошук, рік, сторінка, мова. Кожен — окремий параметр функції. А одруківку `limti` FastAPI досі мовчки ігнорує.

Документація FastAPI радить зібрати пов'язані параметри рядка запиту в **Pydantic-модель** і позначити її `Query()`:

```python
class BookFilter(BaseModel):
    model_config = {"extra": "forbid"}     # невідомий параметр → 422, а не мовчання

    q: str | None = Field(default=None, min_length=2)
    year_from: int = Field(default=0, ge=0)
    limit: int = Field(default=10, ge=1, le=100)


@app.get("/v3/books")
def list_books_v3(f: Annotated[BookFilter, Query()]) -> dict:
    return f.model_dump()
```

```text
   GET /v3/books?q=sol&year_from=1950     → 200 {'q': 'sol', 'year_from': 1950, 'limit': 10}
   GET /v3/books?limti=5                  → 422 [(['query', 'limti'], 'Extra inputs are not permitted')]
```

Адреса для клієнта не змінилась: `?q=sol&year_from=1950`, без жодного `f.`. Змінилось інше: правила живуть в одному класі, його можна використати в кількох ендпоінтах, а `extra="forbid"` нарешті ловить одруківки.

??? question "Подумай: чому б тоді не вмикати `extra=\"forbid\"` завжди?"
    Бо невідомий параметр не завжди помилка. Клієнти й проксі часом додають свої: мітки реклами (`?utm_source=...`), «ламачі кешу» (`?_=1734...`). Сувора модель відповіла б їм `422`. Вмикай `forbid` там, де клієнти — твої, і одруківка коштує дорожче за сумісність.

## Заголовки й cookies — так само { #headers }

Значення може прийти не лише з адреси. Заголовок і cookie оголошують тим самим способом, лише з іншою приміткою — `Header()` чи `Cookie()`:

```python
@app.get("/h")
def h(x_api_key: Annotated[str, Header()], session: Annotated[str | None, Cookie()] = None) -> dict:
    return {"x_api_key": x_api_key, "session": session}
```

```text
GET /h  (X-API-Key: k1, cookie session=s9) → {'x_api_key': 'k1', 'session': 's9'}
GET /h  (без заголовка)                    → 422 [(['header', 'x-api-key'], 'Field required')]
```

Ім'я змінної Python не може містити дефіс, а заголовки зазвичай пишуть через дефіс. Тому `Header()` сам перетворює підкреслення на дефіс: `x_api_key` ↔ `X-API-Key`. Регістр у заголовках не важить. Заголовки для перевірки доступу частіше читають у залежностях — [Залежності](dependencies.md#sub-dependencies).

## Як FastAPI вирішує, звідки взяти параметр { #where-from }

Тепер можна скласти все разом. Для кожного параметра функції FastAPI ставить ті самі питання по черзі:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;

    P["параметр функції"] --> A{"ім'я є<br>у шляху {…}?"}
    A -->|так| PATH["шлях<br>/books/{book_id}"]
    A -->|ні| M{"є примітка<br>Query, Header, Depends…?"}
    M -->|так| EXPL["звідти, куди<br>вказує примітка"]
    M -->|ні| B{"тип —<br>Pydantic-модель?"}
    B -->|так| BODY["тіло запиту<br>наступний розділ"]
    B -->|ні| QUERY["рядок запиту<br>?limit=5"]

    class P step
    class A,M,B decision
    class PATH,EXPL,BODY,QUERY success
```

Звідси два наслідки, які варто пам'ятати:

- **простий тип без примітки** (`int`, `str`, `bool`, `Literal`) — це рядок запиту;
- **модель без примітки** — це тіло запиту. Щоб модель стала рядком запиту, потрібен `Query()`, як у кроці 6.

## У News Hub { #news-hub }

| Прийом | Де |
|---|---|
| `Annotated[int, Query(ge=0)] = 0`, `Annotated[int, Query(ge=1, le=1000)] = 50` | `GET /api/news`: `skip`, `limit` ([крок 1](../tutorials/01_fastapi_basics/fastapi_app.md)) |
| <code>Literal["uk", "ru"] &#124; None</code> | `lang` у `GET /api/news` |
| обов'язковий `q` з `min_length=2, max_length=60` | `GET /api/news/search` ([крок 3](../tutorials/03_sqlalchemy_alembic/endpoint_inputs.md#query)) |
| параметр шляху `news_id: int` | `GET/PATCH/DELETE /api/news/{news_id}` ([крок 3](../tutorials/03_sqlalchemy_alembic/crud.md)) |
| конкретний шлях перед шляхом з параметром | `/api/news/search` перед `/api/news/{news_id}` |

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `/items/{id}` оголошено раніше за `/items/stats` | `/items/stats` → `422` | конкретні шляхи першими |
| <code>q: str &#124; None</code> без `= None` | параметр обов'язковий, `422` без нього | <code>q: str &#124; None = None</code> |
| `limit: int = 10` без меж | `?limit=1000000` вивантажує всю таблицю | `Annotated[int, Query(ge=1, le=100)] = 10` |
| `tags: list[str]` без `Query()` | FastAPI шукає список у тілі запиту | `Annotated[list[str], Query()] = []` |
| перевірки `if limit < 1: return {...}` у функції | клієнт отримує `200` з помилкою в тілі, `/docs` нічого не знає | правила в типі й `Query` |
| одруківка в імені параметра | мовчки ігнорується | модель з `extra="forbid"` там, де клієнти твої |

## Налагодження { #debugging }

- Отримав `422` — читай `detail[i].loc`: перший елемент каже, **звідки** FastAPI чекав значення. Часто проблема в тому, що ти передаєш його в інше місце.
- `/openapi.json` → `paths` → `parameters` показує, як FastAPI зрозумів кожен параметр: `"in": "path"` чи `"in": "query"`, обов'язковий чи ні.
- `type` у `detail` (`int_parsing`, `greater_than_equal`, `literal_error`, `missing`) зручно перевіряти в тестах — він не залежить від мови повідомлення.

## Безпека { #security }

- **Межі — завжди.** У кожного `limit` має бути `le`, у кожного рядка — `max_length`. Інакше один запит змусить сервер віддати чи обробити все. Це пункт OWASP API4 — [OWASP API Top 10](../08_security/owasp_api_top10.md).
- **Параметр шляху — ще не дозвіл.** `/users/{user_id}` з правильним числом не означає, що клієнт має право бачити цього користувача. Перевірку доступу роблять залежностями — [Залежності](dependencies.md), [Авторизація](../08_security/authorization.md).

## Перевір себе { #questions }

1. Чим параметр шляху відрізняється від параметра рядка запиту? Наведи приклад кожного.
2. `def f(limit: int = 10)` — звідки FastAPI бере `limit`? Що відповість на `?limit=abc`?
3. Як зробити параметр `q` обов'язковим? А необов'язковим, але таким, що може бути `None`?
4. Що означає кожна з трьох частин запису `limit: Annotated[int, Query(ge=1, le=100)] = 10`?
5. Чому `/users/me` після `/users/{user_id}` дає `422`, а не `404`?
6. Навіщо збирати параметри рядка запиту в модель?

??? success "Відповіді"

    1. Шлях — частина адреси ресурсу: `book_id` у `/books/7`. Рядок запиту — побажання після `?`: `limit` у `/books?limit=5`.
    2. З рядка запиту: ім'я не згадано в шляху, тип простий. На `?limit=abc` — `422`, `loc: ['query', 'limit']`.
    3. Обов'язковий — без значення за замовчуванням: `q: str`. Необов'язковий — `q: str | None = None`.
    4. Тип `int`; правила `Query(ge=1, le=100)` — «з рядка запиту, від 1 до 100»; значення за замовчуванням `10`.
    5. Запит збігся з першим оголошеним шаблоном `/users/{user_id}`, і `"me"` не перетворилось на `int`. До `/users/me` справа не дійшла.
    6. Щоб правила жили в одному класі, модель можна було використати в кількох ендпоінтах, а `extra="forbid"` ловив одруківки в іменах.

## Що далі { #next }

[Тіло запиту і валідація](request_body.md) — що робити, коли клієнт надсилає не пару чисел в адресі, а цілий документ: книгу з авторами й тегами.

**Джерела:** FastAPI — [Path Parameters](https://fastapi.tiangolo.com/tutorial/path-params/), [Query Parameters](https://fastapi.tiangolo.com/tutorial/query-params/), [Query Parameters and String Validations](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/), [Path Parameters and Numeric Validations](https://fastapi.tiangolo.com/tutorial/path-params-numeric-validations/), [Query Parameter Models](https://fastapi.tiangolo.com/tutorial/query-param-models/).

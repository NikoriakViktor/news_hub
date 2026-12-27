---
title: "FastAPI Annotated і Depends: звідки беруться параметри"
description: "Як FastAPI заповнює параметри ендпоінта: шлях, Query, тіло запиту й Depends на прикладі одного PATCH-запиту, від адреси до сесії бази і JSON."
---

# FastAPI Annotated і Depends: звідки беруться параметри

**Коротко.** FastAPI читає підпис функції й сам вирішує, звідки взяти кожен параметр. Ім'я, яке є в `{…}`, береться зі шляху, простий тип – з рядка запиту, модель Pydantic – з тіла, а `Depends` – з іншої функції. Запис `Annotated[NewsRow, Depends(...)]` означає: тип значення і хто його дає.

> Крок 3 · розділ 4 з 6. Код: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py), [`news_hub/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/db.py), [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/conftest.py).
> Теорія: [FastAPI: path і query параметри, різниця на прикладах](../../03_fastapi_core/path_and_query.md), [Тіло запиту](../../03_fastapi_core/request_body.md), [Залежності і `lifespan`](../../03_fastapi_core/dependencies.md).

> **Що ти винесеш з цього розділу.** Ендпоінти кроку 3 виглядають коротко: `async def update_news(body: NewsPatch, row: RowDep)`. Але за цим рядком FastAPI робить багато роботи: читає адресу й тіло, перевіряє їх Pydantic, відкриває сесію бази, шукає рядок, а в кінці перетворює об'єкт бази на JSON. У цьому розділі ти пройдеш цей шлях крок за кроком на одному запиті. Ти зрозумієш, що таке `Depends`, як читати `Annotated[NewsRow, Depends(get_news_or_404)]` і що означає `Query(min_length=2, max_length=60)`.

## Задача { #task }

Подивись на підписи трьох ендпоінтів кроку:

```python title="news_hub/api.py (фрагменти)"
async def search_news(
    repo: RepoDep,
    q: Annotated[str, Query(min_length=2, max_length=60, description="слово або частина слова")],
    limit: Annotated[int, Query(ge=1, le=100, description="скільки новин віддати")] = 20,
) -> list[NewsRow]:

async def scrape(
    request: ScrapeRequest,
    repo: RepoDep,
    scrapers: Annotated[dict[str, Scraper], Depends(get_scrapers)],
) -> ScrapeReport:

async def update_news(body: NewsPatch, row: RowDep) -> NewsRow:
```

Ці функції ніхто в коді не викликає. Їх викликає FastAPI, коли приходить запит. Але звідки він бере `repo`, `q`, `request`, `row`? Клієнт надсилає лише текст: адресу і, можливо, JSON. Сесії бази чи рядка `NewsRow` у запиті немає.

??? question "Подумай: у `scrape` параметр називається `request`. Це HTTP-запит — заголовки, адреса, IP клієнта?"
    Ні. FastAPI **не дивиться на ім'я** параметра, лише на його **тип**. `ScrapeRequest` — Pydantic-модель, отже це **тіло запиту** (JSON), уже перевірене. Ім'я могло б бути `body`, як в `update_news(body: NewsPatch, …)`, — для FastAPI різниці немає. Справжній об'єкт HTTP-запиту має тип `fastapi.Request`, і в цьому кроці його ніде не використано.

## Словник простими словами { #words }

Перш ніж іти далі, домовимось про слова.

| Слово | Простими словами | Приклад у кроці |
|---|---|---|
| **запит** | те, що клієнт надсилає: метод, адреса, інколи тіло. Для сервера це текст | `PATCH /api/news/169` + `{"category": "Економіка"}` |
| **маршрут** | пара «метод + шлях», до якої прив'язана функція | `@app.patch("/api/news/{news_id}")` |
| **ендпоінт** | твоя функція під декоратором; викликає її FastAPI | `update_news` |
| **параметр шляху** | частина адреси у фігурних дужках | `{news_id}` → `news_id = 169` |
| **параметр запиту** | усе після `?` в адресі; `Query(...)` додає правила | `?q=гривн&limit=2` |
| **тіло** | JSON у `POST`/`PATCH`; описується Pydantic-моделлю | `body: NewsPatch` |
| **Pydantic-модель** | клас з полями й правилами: текст → перевірка → об'єкт; не підходить → `422` | `NewsPatch`, `ScrapeRequest` |
| **`response_model`** | модель, через яку Pydantic пропускає **відповідь**: лише описані поля, у JSON | `response_model=NewsOut` |
| **залежність (`Depends`)** | «перед викликом ендпоінта виклич цю функцію і дай мені результат» | `repo: RepoDep` → FastAPI викличе `get_repo` |
| **`Annotated`** | тип + примітка: тип — для тебе й редактора, примітка — для FastAPI | `Annotated[NewsRow, Depends(get_news_or_404)]` |
| **`yield` у залежності** | до `yield` — «відкрити», після — «закрити»; ендпоінт працює посередині | `get_db`: сесія → `yield` → COMMIT |

## Ідея: хто дістає те, що потрібно функції? { #idea }

!!! tip "Інтерактивна схема"
    [Шлях одного запиту у FastAPI: middleware, роутер, залежності, Pydantic, 200 / 422 / 404 / 429](../../interactive/fastapi_request_flow.html){ target=_blank }

Поки що забудемо про FastAPI і базу. Звичайний Python:

```python
def get_message():
    return "Hello World"

def hello():
    message = get_message()      # сама вирішує, звідки взяти
    return message
```

Функція `hello()` **сама** викликає іншу функцію, щоб отримати потрібні їй дані. А тепер змінимо одну річ:

```python
def get_message():
    return "Hello World"

def hello(message):              # просто приймає аргумент
    return message

hello(get_message())             # хтось ЗЗОВНІ дає їй message
```

`hello()` більше не вирішує, звідки взяти повідомлення. Вона просто приймає його як аргумент. Це вже **впровадження залежностей** (Dependency Injection):

- **залежність** (dependency) — те, що потрібно функції для роботи: тут `message`;
- **впровадження** (injection) — функція не дістає залежність сама, її передають **ззовні**.

??? question "Подумай: у другому варіанті хтось має викликати `get_message()` і передати результат. Хто це робитиме в FastAPI, якщо ендпоінти викликаємо не ми?"
    Сам FastAPI. Саме для цього є `Depends`.

## Зміна 1: `Depends` — що потрібно функції і як це отримати { #by-hand }

### Найпростіший приклад { #hello }

```python
from typing import Annotated

from fastapi import FastAPI, Depends

app = FastAPI()

def get_message():
    return "Hello World"

@app.get("/")
def hello(message: Annotated[str, Depends(get_message)]):
    return message
```

Ми кажемо FastAPI: «Моїй функції потрібен аргумент `message`. Щоб його отримати, виклич `get_message`».

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1 · запит"]
        direction LR
        A["GET /"] --> B["FastAPI бачить<br>Depends(get_message)"]
    end
    subgraph S2 ["2 · залежність"]
        direction LR
        C["get_message()"] --> D["&quot;Hello World&quot;"]
    end
    subgraph S3 ["3 · ендпоінт"]
        direction LR
        E["hello(message=&quot;Hello World&quot;)"] --> F["200 &quot;Hello World&quot;"]
    end
    S1 --> S2 --> S3

    class A,B,C step
    class D warning
    class E,F success
```

Концептуально FastAPI робить за нас ось це:

```python
result = get_message()
hello(message=result)
```

Ось і вся базова суть `Depends`. Запуск через тестовий клієнт (у функції додано `print`):

```text
GET /
  get_message() викликано
  hello(message='Hello World')
  200 Hello World
```

Функцію `get_message` написали ми. FastAPI нічого не пише замість нас: він лише **вирішує, коли її викликати**, і передає результат у `hello`. Клієнт про `message` не знає нічого: у `/docs` такого параметра немає.

### Навіщо це в реальному проєкті { #why }

Три ендпоінти новинного порталу, і всім потрібна база. Методи бази тут умовні, щоб не ускладнювати приклад SQLAlchemy.

Без `Depends` кожен ендпоінт **сам** отримує доступ до бази:

```python
@app.get("/news")
def get_news():
    db = get_db()
    return db.get_all()

@app.get("/news/{id}")
def get_one_news(id: int):
    db = get_db()
    return db.get(id)

@app.delete("/news/{id}")
def delete_news(id: int):
    db = get_db()
    db.delete(id)
```

З `Depends` ендпоінти лише **оголошують**, що база їм потрібна:

```python
@app.get("/news")
def get_news(db: Annotated[Database, Depends(get_db)]):
    return db.get_all()

@app.get("/news/{id}")
def get_one_news(id: int, db: Annotated[Database, Depends(get_db)]):
    return db.get(id)

@app.delete("/news/{id}")
def delete_news(id: int, db: Annotated[Database, Depends(get_db)]):
    db.delete(id)
```

Тепер звідки береться база, вирішує одна функція `get_db`. А в тестах її можна підмінити, не чіпаючи жодного ендпоінта:

```python
app.dependency_overrides[get_db] = lambda: TestDatabase()
```

Справжню функцію FastAPI тоді не викликає зовсім. Перевірено на прикладі з `get_message`: з підміною `lambda: "Привіт з тесту"` рядок `get_message() викликано` не з'явився, а відповідь стала `Привіт з тесту`.

### Залежність може мати власну залежність { #graph }

```python
def get_db():
    return Database()

def get_repo(db: Annotated[Database, Depends(get_db)]):          # ← get_db
    return NewsRepository(db)

@app.get("/news")
def get_news(repo: Annotated[NewsRepository, Depends(get_repo)]):  # ← get_repo
    return repo.get_all()
```

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    A["get_db()<br>створює сесію бази"] --> B["get_repo(db)<br>створює репозиторій"]
    B --> C["get_news(repo)<br>отримує готовий репозиторій"]
    C --> D["список новин"]

    class A,B step
    class C warning
    class D success
```

FastAPI **сам визначає**, у якій послідовності викликати функції, щоб забезпечити всі залежності. Читає ланцюжок згори (`get_news` хоче `repo`, `repo` хоче `db`), а викликає знизу. Вивід:

```text
GET /news
  get_db(): Database()
  get_repo(db): NewsRepository(db)
  get_news(repo)
  200 [{'id': 1, 'title': 'Новина 1'}, {'id': 2, 'title': 'Новина 2'}]
```

Такий ланцюжок називають **графом залежностей** (Dependency Graph).

### З погляду архітектури { #ioc }

| Без Dependency Injection | З Dependency Injection |
|---|---|
| Я сам створюю потрібний об'єкт | Мені передають готовий об'єкт |
| Я знаю, як його створити | Я знаю, як його використовувати |
| Я керую залежностями | Залежностями керує зовнішній механізм |
| Складно підмінити в тестах | Легко підмінити в тестах |

Це принцип **Inversion of Control** (IoC) — інверсія керування. Раніше функція сама керувала отриманням своїх залежностей. Тепер цим керує FastAPI.

Що запам'ятати:

- **Dependency** — те, що потрібно функції для роботи.
- **Dependency Injection** — передавання потрібного об'єкта функції ззовні.
- **Depends** — механізм FastAPI, який сам отримує й передає залежності.
- **Dependency Graph** — ланцюжок пов'язаних залежностей.

### Те саме в кроці 3 { #news-hub-deps }

У кроці 3 ланцюжок той самий, лише довший і з базою даних. Щоб змінити новину, треба відкрити сесію, зробити репозиторій, знайти рядок (або відповісти `404`), змінити його і зберегти. Кожна з цих дій — окрема функція-залежність:

```python title="news_hub/api.py (фрагмент)"
SessionDep = Annotated[AsyncSession, Depends(get_db, scope="function")]   # сесія; після yield — COMMIT


def get_repo(session: SessionDep) -> NewsRepository:                      # ← get_db
    return NewsRepository(session)


RepoDep = Annotated[NewsRepository, Depends(get_repo)]


async def get_news_or_404(news_id: Annotated[int, Path(description="id новини в базі")],
                          repo: RepoDep) -> NewsRow:                      # ← get_repo
    row = await repo.get(news_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"новини {news_id} немає")
    return row


RowDep = Annotated[NewsRow, Depends(get_news_or_404)]
```

А ендпоінт лишився з самою роботою:

```python title="news_hub/api.py (фрагмент)"
async def update_news(body: NewsPatch, row: RowDep) -> NewsRow:
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    return row
```

Ось у якому порядку FastAPI викликає ці функції на `PATCH /api/news/169`:

| # | Що | Хто | Результат |
|---|---|---|---|
| 1 | відкрити сесію | `get_db()` до `yield` | `session = <AsyncSession>` |
| 2 | зробити репозиторій | `get_repo(session)` | `repo = <NewsRepository>` |
| 3 | знайти рядок або `404` | `await get_news_or_404(news_id=169, repo=repo)` | `row = <NewsRow id=169>` |
| 4 | сама робота | `await update_news(body=body, row=row)` | `row.category = "Економіка"` |
| 5 | зберегти або відкотити | `get_db()` після `yield` | `COMMIT` |

`row: RowDep` читай так: «FastAPI, перед тим як викликати мене, виклич `get_news_or_404` і дай мені те, що вона поверне».

??? question "Подумай: `get_news_or_404` повертає рядок або кидає `404`. Що буде з ендпоінтом, якщо рядка немає?"
    Ендпоінт **не викличеться**. Виняток вилетить із залежності, FastAPI перетворить його на відповідь `404 {"detail": "новини 999 немає"}`, а `get_db` побачить виняток і зробить ROLLBACK. Тому `update_news`, `get_news` і `delete_news` можуть не перевіряти, чи є рядок: якщо їх викликали, рядок точно є.

## Зміна 2: як читати `Annotated[…, Depends(…)]` { #annotated }

Розберемо `RowDep` по частинах:

```python
RowDep = Annotated[NewsRow, Depends(get_news_or_404)]
#  │         │        │          └── примітка для FastAPI: що викликати перед ендпоінтом
#  │         │        └── тип: для тебе, редактора і mypy (row.title, row.url…)
#  │         └── Annotated[тип, примітка] — тип з приміткою
#  └── звичайна змінна Python: коротке ім'я, щоб не писати все це в трьох ендпоінтах
```

Один рядок відповідає двом читачам:

| Хто читає | Що бачить |
|---|---|
| Python, редактор, mypy | `NewsRow` — примітку пропускають; підказки `row.title` працюють |
| FastAPI | `Depends(get_news_or_404)` — що викликати перед ендпоінтом |

Три записи нижче роблять одне й те саме:

```python
row: RowDep                                        # як у кроці
row: Annotated[NewsRow, Depends(get_news_or_404)]  # те саме, розгорнуто
row: NewsRow = Depends(get_news_or_404)            # старий запис — не пиши так
```

Старий запис теж працює, але `Depends` там стоїть на місці «значення за замовчуванням», і його не винесеш в одне ім'я. `Annotated` — запис, який радить документація FastAPI.

Ім'я-скорочення (`RowDep`, `RepoDep`) роблять, коли залежність потрібна в кількох ендпоінтах. `get_scrapers` потрібна лише в `scrape`, тому там `Annotated` записано на місці, без окремого імені:

```python
scrapers: Annotated[dict[str, Scraper], Depends(get_scrapers)],
```

??? question "Подумай: `get_scrapers` лише повертає словник `{"async": scrape_all_async, "sequential": scrape_sequential}`. Чому не імпортувати ці функції в ендпоінт напряму?"
    Щоб тести могли їх **підмінити**. `tests/conftest.py` робить так:

    ```python
    app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}
    ```

    Ендпоінт не змінюється, а тести не ходять у мережу. Так само підміняють `get_db` на тестову базу ([розділ 3](session_per_request.md#test-db)).

У `Annotated` кладуть не лише `Depends`. `news_id: Annotated[int, Path(description="id новини в базі")]` — той самий шаблон: тип `int`, примітка «з шляху, ось опис для `/docs`».

## Зміна 3: шлях одного запиту від тексту до JSON { #request-path }

Тепер зберемо все разом. Пройдемо `PATCH /api/news/169` з тілом `{"category": "Економіка"}`. Виводи нижче — на SQLite з `echo=True`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1 · запит"]
        direction LR
        C["PATCH /api/news/169"] --> R["FastAPI читає<br>підпис update_news"]
    end
    subgraph S2 ["2 · залежності"]
        direction LR
        D1["get_db<br>сесія, yield"] --> D2["get_repo<br>репозиторій"] --> D3{"get_news_or_404<br>рядок є?"}
    end
    subgraph S3 ["3 · Pydantic читає тіло"]
        direction LR
        P{"JSON → NewsPatch<br>правила ок?"}
    end
    subgraph S4 ["4 · робота і відповідь"]
        direction LR
        EP["update_news(body, row)"] --> OUT["NewsRow → NewsOut<br>→ JSON"] --> CM["UPDATE + COMMIT<br>200"]
    end
    E404["404 + ROLLBACK"]
    E422["422 + ROLLBACK"]
    S1 --> S2
    D3 -->|ні| E404
    D3 -->|так| S3
    P -->|ні| E422
    P -->|так| S4

    class C,R,D1,D2,EP step
    class D3,P decision
    class OUT warning
    class CM success
    class E404,E422 error
```

**1. Клієнт надсилає текст.** Для сервера `169` в адресі — рядок, а тіло — рядок JSON.

**2. Маршрут.** FastAPI знаходить функцію за методом і шляхом і читає її підпис: `body: NewsPatch` — з тіла, `row: RowDep` — із залежності.

**3–5. Залежності.** FastAPI розв'язує їх від найглибшої: `get_db` відкриває сесію й зупиняється на `yield`, `get_repo` загортає сесію в репозиторій, `get_news_or_404` отримує `news_id` (Pydantic перетворює `"169"` на `int 169`) і робить SELECT:

```text
BEGIN (implicit)
SELECT news.id, news.url, news.title, news.source, news.lang, news.category, news.published_time, news.scraped_at
FROM news
WHERE news.id = ?
```

**6. Pydantic читає тіло.** Текст `{"category": "Економіка"}` стає об'єктом:

```text
body = NewsPatch(title=None, category='Економіка')
body.model_dump(exclude_unset=True) → {'category': 'Економіка'}
```

Це **кордон довіри**: далі в код ідуть лише перевірені дані потрібних типів.

**7. Ендпоінт.** `update_news(body=body, row=row)` міняє `row.category` і повертає `row` — об'єкт бази `NewsRow`, а не JSON.

**8. Pydantic віддає.** `response_model=NewsOut` з `from_attributes=True`: Pydantic читає **атрибути** `NewsRow`, перевіряє їх і робить JSON. У відповідь іде лише те, що описано в `NewsOut`.

**9. COMMIT.** `get_db` продовжує після `yield`. Зміна атрибута стає SQL саме тут:

```text
UPDATE news SET category=? WHERE news.id = ?
COMMIT
```

**10. Відповідь:**

```text
200 {"title": "НБУ залишив облікову ставку без змін", "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html",
     "source": "rbc.ua", "lang": "uk", "category": "Економіка", "published_time": "14:00:00",
     "id": 169, "scraped_at": "2026-12-15T20:06:00"}
```

??? question "Подумай: тіло `{"title": "Коротко"}`. Який буде статус і чи побачимо в лозі SELECT?"
    `422`, і SELECT **буде**. Залежності розв'язуються раніше за тіло: `get_news_or_404` встигає знайти рядок, а вже потім Pydantic відкидає тіло. Ендпоінт не викликається, UPDATE немає, `get_db` робить ROLLBACK:

    ```text
    SQL BEGIN (implicit)
    SQL SELECT … FROM news WHERE news.id = ?
    SQL ROLLBACK
    422 {"detail": [{"type": "string_too_short", "loc": ["body", "title"],
                     "msg": "String should have at least 10 characters", "input": "Коротко", "ctx": {"min_length": 10}}]}
    ```

    Перший елемент `loc` — джерело помилки: `"body"`, `"query"` чи `"path"`.

## Зміна 4: `Query` — правила для рядка запиту { #query }

У пошуку два параметри рядка запиту:

```python
q: Annotated[str, Query(min_length=2, max_length=60, description="слово або частина слова")],
limit: Annotated[int, Query(ge=1, le=100, description="скільки новин віддати")] = 20,
```

Як FastAPI вирішує, що вони з рядка запиту: їх **немає в шляху**, і тип у них простий (`str`, `int`). `Query(...)` лише додає правила й опис.

| Частина | Що означає |
|---|---|
| `q: str` | у що перетворити текст з адреси |
| `Annotated[..., Query(...)]` | тип плюс правила; FastAPI читає правила з `Query`, mypy бачить просто `int` |
| `= 20` після `]` | значення за замовчуванням → параметр **необов'язковий** |
| немає `= ...` (як у `q`) | значення за замовчуванням немає → параметр **обов'язковий** |
| `min_length`, `max_length` | довжина рядка |
| `ge`, `le` | число ≥ (greater or equal) і ≤ (less or equal) |
| `description` | лише текст у `/docs`, нічого не перевіряє |

Без `Query` параметр теж працює: `limit: int = 20`. Але тоді немає меж, і `?limit=1000000` змусить базу віддати все.

Відповіді `GET /api/news/search`:

| Запит | Статус | Чому |
|---|---|---|
| `?q=гривн&limit=2` | `200` | `q="гривн"` (`str`), `limit=2` (`int`), правила пройдено |
| без `q` | `422` | `missing`, `loc: ["query", "q"]` |
| `?q=а` | `422` | `string_too_short`: «String should have at least 2 characters» |
| `?q=гривн&limit=abc` | `422` | `int_parsing`: «abc» не число |
| `?q=гривн&limit=0` | `422` | `greater_than_equal`: менше 1 |
| `?q=гривн&limit=500` | `422` | `less_than_equal`: більше 100 |

??? question "Подумай: на `?q=а` відповідь `422`. Чи відкривав FastAPI сесію бази?"
    Відкривав, але SQL не було. Перевірено, з журналом викликів залежностей:

    ```text
    get /api/news/search?q=а
      >> get_db: open
      >> get_repo
      >> get_db: close
      << 422
    ```

    Залежності FastAPI розв'язує разом з параметрами. Сесія відкрилась, але ендпоінт не викликався, тож до бази не пішов жоден запит.

## Пастка: «у мене `request` — це запит, візьму з нього заголовок» { #pitfall }

`request: ScrapeRequest` — тіло JSON, і `request.headers` там немає: `AttributeError`. Ім'я параметра для FastAPI нічого не означає. Хочеш справжній HTTP-запит — оголоси параметр типу `Request`:

```python
from fastapi import Request

async def handler(http_request: Request, body: ScrapeRequest): ...
```

## Підсумок і правило { #rule }

1. Ендпоінт викликає FastAPI. Перед викликом він читає підпис і для кожного параметра вирішує, звідки взяти значення.
2. Джерел чотири: **шлях** (ім'я є в `{…}`), **рядок запиту** (простий тип або `Query`), **тіло** (Pydantic-модель), **залежність** (`Depends`).
3. `Depends` — це код «до і після» ендпоінта, винесений в окремі функції: відкрити сесію, знайти рядок, зберегти. FastAPI викликає їх сам, від найглибшої.
4. Pydantic працює двічі: **на вході** (текст → перевірені об'єкти, інакше `422`) і **на виході** (`NewsRow` → `NewsOut` → JSON).

!!! tip "Правило"
    Ендпоінт робить лише свою роботу. Перевірку даних віддай Pydantic-моделям і `Query`, а спільні кроки «до і після» (сесія, пошук рядка, `404`, COMMIT) — залежностям.

## Перевір себе { #questions }

1. Звідки FastAPI бере значення параметра `limit: Annotated[int, Query(ge=1, le=100)] = 20`, а звідки — `request: ScrapeRequest`?
2. У `delete_news(row: RowDep, repo: RepoDep)` репозиторій потрібен двічі: напряму і всередині `RowDep`. Скільки разів викличеться `get_db`?
3. Що отримає клієнт на `GET /api/news/abc` і чи викличеться `get_news_or_404`?
4. Навіщо `get_scrapers` — залежність, якщо вона просто повертає словник?

??? success "Відповіді"

    1. `limit` — з рядка запиту після `?` (немає в шляху, тип `int`); `request` — з тіла JSON (тип — Pydantic-модель).
    2. Один раз: у межах одного запиту FastAPI кешує залежність. Обидва отримують ту саму сесію, тож знайти й видалити — одна транзакція.
    3. `422`, `int_parsing`, `loc: ["path", "news_id"]`. `get_news_or_404` не викличеться: її параметр `news_id` не пройшов перевірку.
    4. Щоб тести підмінили її через `app.dependency_overrides` фейковим скрапером і не ходили в мережу.

## Довідка { #reference }

| Ендпоінт | Шлях | Рядок запиту | Тіло | Залежності |
|---|---|---|---|---|
| `GET /api/news` | — | `skip`, `limit`, `category`, `source`, `lang` | — | `RepoDep` |
| `GET /api/news/search` | — | `q`, `limit` | — | `RepoDep` |
| `POST /api/scrape` | — | — | `ScrapeRequest` | `RepoDep`, `get_scrapers` |
| `POST /api/news` | — | — | `NewsCreate` | `RepoDep` |
| `GET /api/news/{news_id}` | `news_id` (у `get_news_or_404`) | — | — | `RowDep` |
| `PATCH /api/news/{news_id}` | `news_id` | — | `NewsPatch` | `RowDep` |
| `DELETE /api/news/{news_id}` | `news_id` | — | — | `RowDep`, `RepoDep` |

| Залежність | Залежить від | Дає |
|---|---|---|
| `get_db` (`SessionDep`) | — | сесію; після `yield` — COMMIT або ROLLBACK |
| `get_repo` (`RepoDep`) | `SessionDep` | `NewsRepository` з цією сесією |
| `get_news_or_404` (`RowDep`) | `news_id` зі шляху, `RepoDep` | `NewsRow` або `404` |
| `get_scrapers` | — | `{"async": …, "sequential": …}` |

**Далі:** [CRUD у FastAPI і SQLAlchemy: коди 201, 404 і 409](crud.md). Тепер, коли зрозуміло, що отримує ендпоінт, можна дописати решту дій з однією новиною і відповідати правильними кодами.

**Офіційна документація:** [Path Parameters](https://fastapi.tiangolo.com/uk/tutorial/path-params/) — частини адреси та їх типи; [Query Parameters](https://fastapi.tiangolo.com/uk/tutorial/query-params/) — параметри після `?`; [Request Body](https://fastapi.tiangolo.com/uk/tutorial/body/) — тіло запиту як модель Pydantic.

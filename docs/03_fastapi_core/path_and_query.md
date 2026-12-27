---
title: "FastAPI: path і query параметри, різниця на прикладах"
description: "Чим path параметр відрізняється від query параметра у FastAPI: Path і Query, необов'язкові параметри, списки, порядок маршрутів і модель фільтрів."
---

# FastAPI: path і query параметри, різниця на прикладах

**Коротко.** Path параметр стоїть у самій адресі й каже, **що** відкрити: `/notes/2`. Query параметр іде після `?` і уточнює, **як** показати: `?max_chars=7`. FastAPI розрізняє їх за назвою: є `{note_id}` в адресі маршруту – це path, немає – query. Значення за замовчуванням робить query параметр необов'язковим.

> **Що ти винесеш з цього розділу.** Ти навчишся читати адресу запиту так, як її читає FastAPI: що в ній — частина шляху, що — рядок запиту після `?`, і як FastAPI вирішує, куди покласти кожне значення. Спершу вручну викличемо звичайну Python-функцію, потім передамо ті самі аргументи через URL і додамо правила `Path` та `Query`. Нижче окремо є лабораторні приклади, зокрема модель фільтрів. Код для лабораторної частини: [`examples/fastapi_core/path_query_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/path_query_demo.py). Запуск — `python path_query_demo.py`, версії: FastAPI 0.168.4.

## 1. Що саме клієнт надсилає?

Тарасів віджет показує нотатку №2 і хоче побачити лише перші 7 символів назви: на маленькому екрані більше не вміщається. Для цього API нотаток отримує:

```http
GET /notes/2?max_chars=7 HTTP/1.1
```

Знайди в адресі знак `?`. Ліворуч — **шлях** `/notes/2`: він каже, яку нотатку відкриваємо. Праворуч — **параметр запиту** `max_chars=7`: він уточнює, як повернути результат. Заміни `2` на `3`, і попросиш іншу нотатку. Заміни лише `7` на `15`, і попросиш інше представлення тієї самої нотатки.

Це ролі в **цьому** API. Сам по собі символ `?` не означає, що параметр можна пропустити. Обов’язковість визначає контракт ендпоінта.

## 2. Почнемо зі звичайної функції

У Python ми могли б передати обидва аргументи вручну:

```python
def get_note(note_id: int, max_chars: int = 20) -> dict:
    return {"note_id": note_id, "max_chars": max_chars}


print(get_note(note_id=2, max_chars=7))
print(get_note(note_id=2))
```

Перший виклик дає `{'note_id': 2, 'max_chars': 7}`, другий — `{'note_id': 2, 'max_chars': 20}`. Ця функція ще не шукає нотаток: вона повертає аргументи, щоб було видно, що отримала. У Python джерело аргументів зрозуміле: їх передали ми самі.

## 3. Як FastAPI заповнює ті самі аргументи?

У вебзастосунку виклик робитиме FastAPI. Додамо до тієї самої функції маршрут:

```python title="params_app.py"
from fastapi import FastAPI

app = FastAPI()


@app.get("/notes/{note_id}")
def get_note(note_id: int, max_chars: int = 20) -> dict:
    return {"note_id": note_id, "max_chars": max_chars}
```

Спочатку FastAPI звіряє шлях `/notes/2` із шаблоном `/notes/{note_id}`. Ім’я `note_id` є у фігурних дужках, отже аргумент береться **зі шляху**. Імені `max_chars` у шаблоні немає; для цього простого параметра FastAPI шукає значення **після `?`**. Обидва значення приходять текстом, але анотації `int` підказують, як їх перетворити.

Коли підготовка вдалася, виклик можна уявити як `get_note(note_id=2, max_chars=7)`. Тобі не треба самому ділити URL на частини.

### Зроби запит самостійно

Збережи застосунок у `params_app.py`. Поруч створи `try_params.py` і запусти `python try_params.py` у середовищі з FastAPI й HTTPX:

```python title="try_params.py"
from fastapi.testclient import TestClient

from params_app import app

with TestClient(app) as client:
    response = client.get("/notes/2", params={"max_chars": 7})
    print(response.status_code, response.json())
```

Побачиш `200 {'note_id': 2, 'max_chars': 7}`. Замінивши рядок виклику на `client.get("/notes/2")`, отримаєш `max_chars=20`. А без номера, на `/notes`, цей маленький застосунок поверне `404`: шаблон `/notes/{note_id}` вимагає ще один сегмент шляху.

## 4. Навіщо тоді `Path()` і `Query()`?

У першій версії `/notes/0?max_chars=5000` проходить. Для Python обидва числа коректні, але для нашого API вони неприйнятні. Тому тепер опишемо правила: номер має бути додатним, довжина назви — від 1 до 100. **Заміни попередній вміст `params_app.py`** на:

```python title="params_app.py · з межами"
from typing import Annotated

from fastapi import FastAPI, Path, Query

app = FastAPI()


@app.get("/notes/{note_id}")
def get_note(
    note_id: Annotated[int, Path(ge=1)],
    max_chars: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict:
    return {"note_id": note_id, "max_chars": max_chars}
```

У цих прикладах FastAPI й так знає, де шукати обидва значення. `Path(ge=1)` і `Query(ge=1, le=100)` додають **обмеження**, а `= 20` лишається звичайним значенням за замовчуванням.

| Виклик через `client` | Що станеться |
|---|---|
| `client.get("/notes/2", params={"max_chars": 7})` | `200`, обидва аргументи передано. |
| `client.get("/notes/2")` | `200`, FastAPI підставив `20`. |
| `client.get("/notes/0")` | `422`, у `loc` буде `["path", "note_id"]`. |
| `client.get("/notes/2", params={"max_chars": 5000})` | `422`, у `loc` буде `["query", "max_chars"]`. |

Діагностувати помилку тепер можна за одним полем: `path` означає, що перевірка не пройшла в самому шляху; `query` означає, що не підійшло значення після `?`. `422` говорить про некоректний вхід. У справжньому API коректний номер, якого немає серед нотаток, дає `404` ([розділ 2 нотаток](../notes_tutorial/02_reading.md#not-found)); наш навчальний маршрут нотаток не читає.

## 5. Хто дає значення і як не сплутати з `Depends`

В [API нотаток](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_12_project/notes_app/routers/notes.py) `GET /notes/2` має параметр шляху `note_id`. А `GET /notes?limit=5&done=false` бере `limit` і `done` із рядка запиту. Обидва там **необов’язкові**: у підписі в них є значення за замовчуванням. Якби його не було, параметр після `?` став би **обов’язковим** — такий приклад є нижче, у [кроці 2](#required).

Запитай себе про кожен аргумент: **хто його дає?** `note_id` і `limit` надсилає клієнт. Сховище `storage`, у якому лежать нотатки, готує сервер через [`Depends`](dependencies.md). Не потрібно пояснювати, як влаштоване сховище, щоб відповісти, де в URL знаходиться `limit`.

## Лабораторні приклади: екран зі списком нотаток { #story }

Віджет працює. Тепер Тарас робить головний екран застосунку. Йому потрібно показати одну нотатку за номером і список нотаток сторінками: в Олени їх уже кілька десятків.

Тарас питає: «Як мені попросити нотатку номер 2? І як — другу сторінку списку по 10 нотаток?»

??? question "Подумай: де в адресі `https://notes.example/notes/2?max_chars=7` номер нотатки, а де — побажання клієнта?"
    `/notes/2` — це **шлях**: адреса самої нотатки, як номер квартири. `2` тут — частина адреси, без нього це вже інша адреса.

    `?max_chars=7` — **рядок запиту** (query string): побажання до тієї самої адреси, як «назву, будь ласка, коротко». Його може й не бути, і адреса лишиться та сама.

Це розрізнення — головне в розділі. Усе інше — деталі, як FastAPI з ним працює.

## Крок 1. Параметр шляху { #path }

Найпростіший ендпоінт: номер нотатки — частина адреси.

```python
@app.get("/notes/{note_id}")
def get_note(note_id: int) -> dict:
    return {"note_id": note_id, "type": type(note_id).__name__}
```

`{note_id}` у шляху — «тут буде змінна частина». Аргумент функції з **таким самим ім'ям** отримає її значення.

??? question "Подумай: з адреси приходить текст. Що отримає функція на `/notes/2`: рядок `"2"` чи число `2`? А що буде на `/notes/abc`?"
    ```text
       GET /notes/2                           → 200 {'note_id': 2, 'type': 'int'}
       GET /notes/abc                         → 422 [(['path', 'note_id'], 'Input should be a valid integer, unable to parse string as an integer')]
    ```

    На `/notes/2` функція отримала **число**: анотація `note_id: int` каже FastAPI перетворити текст на `int`. На `/notes/abc` перетворити не вдалось, і клієнт отримав `422` ще до виклику функції. `loc: ['path', 'note_id']` каже, **де** помилка: у шляху, у параметрі `note_id`.

Запам'ятай форму `loc`: перше слово — **звідки** FastAPI чекав значення (`path`, `query`, `body`, `header`). Далі в розділі ти побачиш усі варіанти.

### Обмеження для шляху: `Path` { #path-validation }

Номер нотатки `0` чи `-5` — теж числа, але нотаток з такими номерами не буває. Правило «від 1» записують поруч з типом:

```python
from typing import Annotated
from fastapi import Path


@app.get("/v2/notes/{note_id}")
def get_note_v2(note_id: Annotated[int, Path(ge=1, description="номер нотатки, від 1")]) -> dict:
    return {"note_id": note_id}
```

```text
   GET /v2/notes/0                        → 422 [(['path', 'note_id'], 'Input should be greater than or equal to 1')]
   GET /v2/notes/2                        → 200 {'note_id': 2}
```

`Annotated[int, Path(ge=1)]` читається як «тип `int`, а до нього примітка для FastAPI: це шлях, і число не менше 1». `ge` — greater or equal, «не менше». Пара до нього — `le`, less or equal, «не більше»; є ще `gt` і `lt` — строго більше й менше.

!!! note "Чому `Annotated`"
    Документація FastAPI радить записувати правила саме так: тип і правила — в `Annotated[...]`, значення за замовчуванням — звичайне Python-значення після `=`. Старий запис `note_id: int = Path(ge=1)` теж працює, але ставить правило на місце значення за замовчуванням. Докладно — [Анотації типів → `Annotated`](../02_typing_and_pydantic/type_hints.md).

## Крок 2. Параметри рядка запиту { #query }

Тепер список сторінками. Номер сторінки — не частина адреси списку, а побажання. Тож — рядок запиту:

```python
@app.get("/notes")
def list_notes(skip: int = 0, limit: int = 10) -> list[dict]:
    return NOTES[skip: skip + limit]
```

У шляху `/notes` немає `{skip}` чи `{limit}`. Тому FastAPI шукає їх після `?`.

??? question "Подумай: що відповість сервер на кожен з чотирьох запитів? Особливо на останній, з одруківкою `limti`."
    ```text
       GET /notes                             → 200 [{'id': 1, 'title': 'Купити молоко', ...}, {'id': 2, 'title': 'Вивчити FastAPI', ...}, {'id': 3, 'title': 'Подзвонити мамі', ...}]
       GET /notes?skip=1&limit=1              → 200 [{'id': 2, 'title': 'Вивчити FastAPI', 'done': False}]
       GET /notes?limit=abc                   → 422 [(['query', 'limit'], 'Input should be a valid integer, unable to parse string as an integer')]
       GET /notes?limti=1                     → 200 [{'id': 1, ...}, {'id': 2, ...}, {'id': 3, ...}]
    ```

    - Без параметрів спрацювали значення за замовчуванням: `skip=0`, `limit=10`.
    - `limit=abc` — `422`, і тепер `loc` починається з `query`.
    - `limti=1` — **жодної помилки**. Невідомі параметри FastAPI просто ігнорує, тож одруківка мовчки дала «без обмеження». Як це виправити — у [кроці 6](#query-model).

### Обов'язковий, необов'язковий, так/ні { #required }

Значення за замовчуванням вирішує, чи обов'язковий параметр:

```python
@app.get("/search")
def search(q: str, done: bool | None = None, exact: bool = False) -> dict:
    return {"q": q, "done": done, "exact": exact}
```

| Запис | Що означає |
|---|---|
| `q: str` | значення за замовчуванням немає → **обов'язковий** |
| <code>done: bool &#124; None = None</code> | необов'язковий; не передали — `None`, тобто «байдуже», а не «невиконані» |
| `exact: bool = False` | необов'язковий; FastAPI розуміє `true`/`false`, `1`/`0`, `yes`/`no`, `on`/`off` |

```text
   GET /search?q=молоко                   → 200 {'q': 'молоко', 'done': None, 'exact': False}
   GET /search                            → 422 [(['query', 'q'], 'Field required')]
   GET /search?q=молоко&done=false&exact=yes → 200 {'q': 'молоко', 'done': False, 'exact': True}
   GET /search?q=молоко&exact=maybe       → 422 [(['query', 'exact'], 'Input should be a valid boolean, unable to interpret input')]
```

??? question "Подумай: чому для `done` недостатньо написати `done: bool | None`, без `= None`?"
    Бо обов'язковість вирішує **значення за замовчуванням**, а не тип. `bool | None` каже лише «значенням може бути `None`». Без `= None` параметр лишається обов'язковим: клієнт мусить його передати. Те саме правило діє в моделях Pydantic — [Pydantic BaseModel: Field, model_validate і model_dump](../02_typing_and_pydantic/pydantic_models.md).

## Крок 3. Правила для рядка запиту: `Query` { #query-validation }

Тарас ненавмисно попросив `?limit=500`, і сервер віддав усі нотатки одразу. Пошук за однією літерою `?search=м` теж знаходить майже все. Потрібні межі. Їх пишуть так само, як для шляху, лише замість `Path` — `Query`:

```python
@app.get("/v2/notes")
def list_notes_v2(
    search: Annotated[str | None, Query(min_length=2, max_length=50)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    sort: Literal["id", "title"] = "id",
) -> list[dict]:
    ...
```

- `limit: Annotated[int, Query(ge=1, le=100)] = 10` — три частини зліва направо: **тип** `int`, **правила** `Query(ge=1, le=100)`, **значення за замовчуванням** `10`.
- `Literal["id", "title"]` — «лише одне з цих значень»: впорядкувати за номером або за назвою. Для переліку окремий `Query` не потрібен: правило вже в типі.

```text
   GET /v2/notes?search=м                 → 422 [(['query', 'search'], 'String should have at least 2 characters')]
   GET /v2/notes?limit=500                → 422 [(['query', 'limit'], 'Input should be less than or equal to 100')]
   GET /v2/notes?sort=color               → 422 [(['query', 'sort'], "Input should be 'id' or 'title'")]
   GET /v2/notes?search=ити&sort=title    → 200 [{'id': 2, 'title': 'Вивчити FastAPI', 'done': False}, {'id': 1, 'title': 'Купити молоко', 'done': False}, {'id': 3, 'title': 'Подзвонити мамі', 'done': True}]
```

??? question "Подумай: ми написали правила лише в коді. Звідки Тарас дізнається, що `limit` не може бути більшим за 100?"
    З документації, яку FastAPI будує з тих самих правил. Ось як він описав параметри в `/openapi.json` (і, отже, в `/docs`):

    ```text
       search in=query required=False schema={'anyOf': [{'type': 'string', 'minLength': 2, 'maxLength': 50}, {'type': 'null'}], 'title': 'Search'}
       limit  in=query required=False schema={'type': 'integer', 'maximum': 100, 'minimum': 1, 'default': 10, 'title': 'Limit'}
       sort   in=query required=False schema={'enum': ['id', 'title'], 'type': 'string', 'default': 'id', 'title': 'Sort'}
    ```

    `le=100` став `maximum: 100`, `Literal` — `enum`. Перевірка й документація — один запис, тож розійтися вони не можуть. Докладно — [OpenAPI](openapi.md).

Що ще вміє `Query` (і `Path`): `pattern` — регулярний вираз для рядка, `description` — текст у `/docs`, `alias` — інше ім'я в адресі (`Query(alias="max-chars")`, якщо ім'я з дефісом не може бути назвою змінної Python), `deprecated=True` — позначити параметр застарілим.

## Крок 4. Кілька значень одного параметра { #list }

Олена позначила на екрані дві нотатки, і Тарас хоче забрати їх одним запитом: `?note_id=1&note_id=3`. Для цього тип — список, і `Query()` обов'язковий: без нього FastAPI вирішив би, що список — це тіло запиту.

```python
@app.get("/pick")
def pick_notes(note_id: Annotated[list[int], Query()] = []) -> dict:
    return {"note_id": note_id, "titles": [n["title"] for n in NOTES if n["id"] in note_id]}
```

```text
   GET /pick?note_id=1&note_id=3          → 200 {'note_id': [1, 3], 'titles': ['Купити молоко', 'Подзвонити мамі']}
   GET /pick                              → 200 {'note_id': [], 'titles': []}
```

Кожен елемент списку FastAPI перетворив на `int` окремо, так само як одиночний параметр.

`= []` у Python зазвичай небезпечний: один список на всі виклики. FastAPI копіює значення за замовчуванням для кожного запиту, тож тут це безпечно.

## Крок 5. Порядок маршрутів { #route-order }

Тарас просить лічильник для головного екрана: скільки нотаток усього і скільки виконано. Дмитро додав ендпоінт `/notes/stats` поруч з уже наявним `/notes/{note_id}`:

```python
@app.get("/notes/{note_id}")
def get_note(note_id: int) -> dict:
    return {"note_id": note_id, "type": type(note_id).__name__}


@app.get("/notes/stats")                   # оголошено ПІСЛЯ
def notes_stats() -> dict:
    return {"total": len(NOTES), "done": sum(n["done"] for n in NOTES)}
```

??? question "Подумай: що отримає Тарас на `GET /notes/stats`?"
    ```text
       GET /notes/stats                       → 422 [(['path', 'note_id'], 'Input should be a valid integer, unable to parse string as an integer')]
    ```

    Маршрути перевіряються **в порядку оголошення**, і перший збіг перемагає. `/notes/stats` підійшов під шаблон `/notes/{note_id}` з `note_id="stats"`. Далі FastAPI спробував перетворити `"stats"` на `int` і відповів `422`. До функції `notes_stats` справа не дійшла.

Ліки — конкретні шляхи оголошувати **перед** шляхами з параметрами:

```python
@app.get("/notes/stats")                   # конкретний — першим
def notes_stats() -> dict: ...


@app.get("/notes/{note_id}")
def get_note(note_id: int) -> dict: ...
```

```text
   GET /notes/stats                       → 200 {'total': 3, 'done': 1}
   GET /notes/2                           → 200 {'note_id': 2}
```

## Крок 6. Багато параметрів — одна модель { #query-model }

Фільтрів стає дедалі більше: пошук, сторінка, «виконано», впорядкування. Кожен — окремий параметр функції. А одруківку `limti` FastAPI досі мовчки ігнорує.

Документація FastAPI радить зібрати пов'язані параметри рядка запиту в **Pydantic-модель** і позначити її `Query()`:

```python
class NoteFilter(BaseModel):
    model_config = {"extra": "forbid"}     # невідомий параметр → 422, а не мовчання

    search: str | None = Field(default=None, min_length=2)
    skip: int = Field(default=0, ge=0)
    limit: int = Field(default=10, ge=1, le=100)


@app.get("/v3/notes")
def list_notes_v3(f: Annotated[NoteFilter, Query()]) -> dict:
    return f.model_dump()
```

```text
   GET /v3/notes?search=мол&skip=1        → 200 {'search': 'мол', 'skip': 1, 'limit': 10}
   GET /v3/notes?limti=5                  → 422 [(['query', 'limti'], 'Extra inputs are not permitted')]
```

Адреса для клієнта не змінилась: `?search=мол&skip=1`, без жодного `f.`. Змінилось інше: правила живуть в одному класі, його можна використати в кількох ендпоінтах, а `extra="forbid"` нарешті ловить одруківки. Така сама модель, `Pagination`, є в [розділі 6 нотаток](../notes_tutorial/06_dependencies.md#query-model).

??? question "Подумай: чому б тоді не вмикати `extra="forbid"` завжди?"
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
    A -->|так| PATH["шлях<br>/notes/{note_id}"]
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

## Далі, у новинах { #news-hub }

Коли Дмитро візьметься за новинний агрегатор ([як до нього перейти](../notes_tutorial/next.md)), адреси він читатиме так само. У [реальному `api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py) `GET /api/news/42` має параметр шляху `news_id`, а `GET /api/news?limit=5&lang=uk` бере `limit` і `lang` із рядка запиту. Параметр `q` у `GET /api/news/search?q=гривн` теж query, але **обов’язковий**: у підписі для нього немає значення за замовчуванням. А репозиторій `repo` готує сервер через `Depends`, як сховище в нотатках.

| Прийом | Де |
|---|---|
| `Annotated[int, Query(ge=0)] = 0`, `Annotated[int, Query(ge=1, le=1000)] = 50` | `GET /api/news`: `skip`, `limit` ([крок 1](../tutorials/01_fastapi_basics/fastapi_app.md)) |
| <code>Literal["uk", "ru"] &#124; None</code> | `lang` у `GET /api/news` |
| обов'язковий `q` з `min_length=2, max_length=60` | `GET /api/news/search` ([крок 3](../tutorials/03_sqlalchemy_alembic/endpoint_inputs.md#query)) |
| параметр шляху `news_id: int` | `GET/PATCH/DELETE /api/news/{news_id}` ([крок 3](../tutorials/03_sqlalchemy_alembic/crud.md)) |
| конкретний шлях перед шляхом з параметром | `/api/news/search` перед `/api/news/{news_id}`, з коментарем у коді ([крок 3](../tutorials/03_sqlalchemy_alembic/crud.md)) |

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `/notes/{note_id}` оголошено раніше за `/notes/stats` | `/notes/stats` → `422` | конкретні шляхи першими |
| <code>search: str &#124; None</code> без `= None` | параметр обов'язковий, `422` без нього | <code>search: str &#124; None = None</code> |
| `limit: int = 10` без меж | `?limit=1000000` вивантажує всю таблицю | `Annotated[int, Query(ge=1, le=100)] = 10` |
| `note_id: list[int]` без `Query()` | FastAPI шукає список у тілі запиту | `Annotated[list[int], Query()] = []` |
| перевірки `if limit < 1: return {...}` у функції | клієнт отримує `200` з помилкою в тілі, `/docs` нічого не знає | правила в типі й `Query` |
| одруківка в імені параметра | мовчки ігнорується | модель з `extra="forbid"` там, де клієнти твої |

## Налагодження { #debugging }

- Отримав `422` — читай `detail[i].loc`: перший елемент каже, **звідки** FastAPI чекав значення. Часто проблема в тому, що ти передаєш його в інше місце.
- `/openapi.json` → `paths` → `parameters` показує, як FastAPI зрозумів кожен параметр: `"in": "path"` чи `"in": "query"`, обов'язковий чи ні.
- `type` у `detail` (`int_parsing`, `greater_than_equal`, `literal_error`, `missing`) зручно перевіряти в тестах — він не залежить від мови повідомлення.

## Безпека { #security }

- **Межі — завжди.** У кожного `limit` має бути `le`, у кожного рядка — `max_length`. Інакше один запит змусить сервер віддати чи обробити все. Це пункт OWASP API4 — [OWASP API Top 10](../08_security/owasp_api_top10.md).
- **Параметр шляху — ще не дозвіл.** `/notes/{note_id}` з правильним числом не означає, що клієнт має право бачити цю нотатку: вона може бути чужою. Перевірку доступу роблять залежностями — [Залежності](dependencies.md), [Авторизація](../08_security/authorization.md).

## Перевір себе { #questions }

1. Чим параметр шляху відрізняється від параметра рядка запиту? Наведи приклад кожного.
2. `def f(limit: int = 10)` — звідки FastAPI бере `limit`? Що відповість на `?limit=abc`?
3. Як зробити параметр `q` обов'язковим? А необов'язковим, але таким, що може бути `None`?
4. Що означає кожна з трьох частин запису `limit: Annotated[int, Query(ge=1, le=100)] = 10`?
5. Чому `/notes/stats` після `/notes/{note_id}` дає `422`, а не `404`?
6. Навіщо збирати параметри рядка запиту в модель?

??? success "Відповіді"

    1. Шлях — частина адреси ресурсу: `note_id` у `/notes/2`. Рядок запиту — побажання після `?`: `limit` у `/notes?limit=5`.
    2. З рядка запиту: ім'я не згадано в шляху, тип простий. На `?limit=abc` — `422`, `loc: ['query', 'limit']`.
    3. Обов'язковий — без значення за замовчуванням: `q: str`. Необов'язковий — `q: str | None = None`.
    4. Тип `int`; правила `Query(ge=1, le=100)` — «з рядка запиту, від 1 до 100»; значення за замовчуванням `10`.
    5. Запит збігся з першим оголошеним шаблоном `/notes/{note_id}`, і `"stats"` не перетворилось на `int`. До `/notes/stats` справа не дійшла.
    6. Щоб правила жили в одному класі, модель можна було використати в кількох ендпоінтах, а `extra="forbid"` ловив одруківки в іменах.

## Що далі { #next }

[Тіло запиту у FastAPI: Pydantic BaseModel і помилка 422](request_body.md) — що робити, коли клієнт надсилає не пару чисел в адресі, а цілий документ: нову нотатку зі списком покупок.

**Джерела:** FastAPI — [Path Parameters](https://fastapi.tiangolo.com/tutorial/path-params/), [Query Parameters](https://fastapi.tiangolo.com/tutorial/query-params/), [Query Parameters and String Validations](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/), [Path Parameters and Numeric Validations](https://fastapi.tiangolo.com/tutorial/path-params-numeric-validations/), [Query Parameter Models](https://fastapi.tiangolo.com/tutorial/query-param-models/).

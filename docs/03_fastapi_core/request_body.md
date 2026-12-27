---
title: "Тіло запиту у FastAPI: Pydantic BaseModel і помилка 422"
description: "Як FastAPI приймає JSON у тілі запиту: модель Pydantic BaseModel, вкладені моделі, PATCH і чому приходить 422 з полем loc. Приклади з виводом."
---

# Тіло запиту у FastAPI: Pydantic BaseModel і помилка 422

**Коротко.** Щоб прийняти JSON, опиши його класом від `BaseModel` і постав цей клас типом параметра ендпоінта. FastAPI прочитає тіло, перевірить усі поля й передасть у функцію готовий об'єкт. Якщо дані не підходять, клієнт отримає `422`, а `loc` у відповіді покаже, яке саме поле винне.

> **Що ти винесеш з цього розділу.** Ти побачиш, як клієнт надсилає серверу цілий документ — нотатку з назвою, позначкою «виконано», списком покупок — і скільки ручної роботи потрібно, щоб прийняти його без фреймворку. Потім та сама робота переїде в Pydantic-модель, а FastAPI під'єднає модель до HTTP: прочитає тіло, перевірить усі поля разом і відповість `422` з точним місцем кожної помилки. Наостанок — вкладені моделі, тіло разом з параметрами шляху й запиту і часткове оновлення `PATCH`. Код: [`examples/fastapi_core/body_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/body_demo.py), версії: FastAPI 0.168.4, Pydantic 2.14.

## Історія: нова нотатка з телефону { #story }

У [попередньому розділі](path_and_query.md) Тарас лише **читав** нотатки: номер в адресі, фільтри після `?`. Тепер Олена хоче **додати** нотатку з телефону. Назва, «виконано чи ні», список покупок, мітки — це вже не пара чисел, і в адресу таке не влізе.

??? question "Подумай: куди в HTTP-запиті покласти документ «нотатка»?"
    У **тіло** запиту. Адреса каже, *куди* надіслати (`POST /notes`), а тіло несе сам документ — найчастіше JSON:

    ```text
    POST /notes HTTP/1.1
    Content-Type: application/json

    {"title": "Купити хліб", "done": false}
    ```

    Будова запиту байт за байтом — у [Частині I](../01_http_and_rest/http_anatomy.md).

## Спершу — простий Python { #plain-python }

Сервер отримує тіло як **байти**. Прийняти нотатку без фреймворку — це розібрати JSON, перевірити кожне поле і вирішити, що відповісти:

```python title="body_demo.py (простий Python)"
def create_note_plain(raw_body: bytes) -> tuple[int, dict]:
    try:
        data = json.loads(raw_body)                                   # байти → словник
    except json.JSONDecodeError:
        return 400, {"error": "тіло не JSON"}
    title = data.get("title")
    if not isinstance(title, str) or not 1 <= len(title) <= 100:     # правила title
        return 400, {"error": "title: рядок 1–100 символів"}
    done = data.get("done", False)
    if not isinstance(done, bool):                                    # правила done
        return 400, {"error": "done: true або false"}
    return 201, {"title": title, "done": done}
```

Чотири тіла, які надіслав Тарас:

```text
   {"title": "Купити хліб", "done": false}  -> (201, {'title': 'Купити хліб', 'done': False})
   {"title": "", "done": "maybe"}           -> (400, {'error': 'title: рядок 1–100 символів'})
   not json                                 -> (400, {'error': 'тіло не JSON'})
   {"title": "Купити хліб", "done": "true"} -> (400, {'error': 'done: true або false'})
```

??? question "Подумай: у другому тілі помилкові обидва поля. Про скільки помилок дізнався Тарас? І чи справедлива відмова в четвертому?"
    Лише про одну: перевірка `title` повернула відповідь, і до `done` справа не дійшла. Тарас виправить назву, надішле знову і лише тоді дізнається про `done` — два кола замість одного.

    Четверта відмова — несправедлива. Позначка прийшла рядком `"true"` (так часто надсилають значення з форм), і ручна перевірка `isinstance(done, bool)` її відкинула, хоча перетворити `"true"` на `True` було б доречно.

## Проблема { #problem }

Ручна перевірка тіла болить у чотирьох місцях:

1. **Кожне правило — свій `if`.** Двадцять полів — двадцять `if`, і в кожному можна помилитись.
2. **Помилки приходять по одній.** Клієнт виправляє їх колами.
3. **Перетворення типів — теж вручну.** Або надто суворо, як з `"true"`, або надто м'яко.
4. **Формат помилки кожен ендпоінт вигадує сам.** І документацію для клієнта треба писати окремо — і вона застаріє.

## Як це вирішує Pydantic { #pydantic-solution }

Спершу без FastAPI — лише модель. Правила переїжджають з `if` у **типи**:

```python
class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    done: bool = False
```

Це та сама `NoteCreate`, що й у [розділах 3](../notes_tutorial/03_writing.md#create) і [5](../notes_tutorial/05_rules_docs.md) нотаток.

Ті самі чотири тіла через `NoteCreate.model_validate_json(...)`:

```text
   {"title": "Купити хліб", "done": false}  -> NoteCreate(title='Купити хліб', done=False)
   {"title": "", "done": "maybe"}           -> 2 помилки: [(('title',), 'String should have at least 1 character'), (('done',), 'Input should be a valid boolean, unable to interpret input')]
   not json                                 -> 1 помилки: [((), 'Invalid JSON: expected ident at line 1 column 2')]
   {"title": "Купити хліб", "done": "true"} -> NoteCreate(title='Купити хліб', done=True)
```

Розбір JSON, перевірку `title` і перевірку `done` зробила модель. Обидві помилки — разом, а рядок `"true"` став значенням `True`. Чому саме так перетворюються типи — [Pydantic strict mode: чому рядок стає числом і як вимкнути](../02_typing_and_pydantic/strict_mode.md).

Але Pydantic не знає про HTTP. Він не читає тіло запиту, не відповідає клієнту й не перетворює `ValidationError` на відповідь. Цю частину бере на себе FastAPI.

## Як це вирішує FastAPI { #solution }

У FastAPI досить оголосити параметр функції з типом моделі:

```python
@app.post("/notes", status_code=201)
def create_note(note: NoteCreate) -> NoteCreate:
    return note
```

??? question "Подумай: у шляху немає `{note}`, і тип — не простий. Звідки FastAPI візьме `note`?"
    З тіла запиту. Правило з [попереднього розділу](path_and_query.md#where-from): параметр, тип якого — Pydantic-модель, FastAPI шукає в **тілі** (JSON). Простий тип він шукав би в рядку запиту.

Ті самі чотири тіла, тепер справжніми HTTP-запитами:

```text
   {"title": "Купити хліб", "done": false}  -> 201 {'title': 'Купити хліб', 'done': False}
   {"title": "", "done": "maybe"}           -> 422 [(['body', 'title'], 'String should have at least 1 character'), (['body', 'done'], 'Input should be a valid boolean, unable to interpret input')]
   not json                                 -> 422 [(['body', 0], 'JSON decode error')]
   {"title": "Купити хліб", "done": "true"} -> 201 {'title': 'Купити хліб', 'done': True}
```

| Хто | Що робить |
|---|---|
| **Pydantic** | перевіряє й перетворює дані за моделлю: `NoteCreate`, `Field`, `bool`, `Literal` |
| **FastAPI** | вирішує, **звідки** взяти значення (шлях, рядок запиту, тіло); читає тіло; викликає Pydantic; перетворює помилки на `422` з `loc`; описує модель в OpenAPI |

`loc` тепер починається з `body` — помилка в тілі. Код `422 Unprocessable Content`: запит дійшов і зрозумілий, але дані не пройшли перевірку. Чим він відрізняється від `400` — [Коди відповідей HTTP: список, значення і коли який](../01_http_and_rest/status_codes.md).

### Як працює всередині { #inside }

Запит `POST /notes` з тілом `{"title": "", "done": "maybe"}`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1 · тіло → JSON"]
        direction LR
        A1["байти тіла"] --> A2["{'title': '', 'done': 'maybe'}"]
    end
    subgraph S2 ["2 · NoteCreate перевіряє кожне поле"]
        direction LR
        B1["title='': min_length=1"] --> B2["помилка 1"]
        B3["done='maybe': bool"] --> B4["помилка 2"]
    end
    subgraph S3 ["3 · помилки зібрано всі одразу"]
        direction LR
        C1["detail: 2 помилки<br>loc body.title, body.done"] --> C2["422"]
    end
    S1 --> S2 --> S3

    class A1,A2,B1,B3 step
    class B2,B4 warning
    class C1 decision
    class C2 error
```

Pydantic не зупиняється на першій помилці: клієнт одразу бачить **усі** проблеми запиту. Функція `create_note` при цьому не викликається — до неї доходять лише перевірені дані.

### Зайві поля { #extra }

Тарас надіслав ще й колір, якого сервер не знає: `{"title": "Купити хліб", "color": "yellow"}`.

```text
   зайве поле color                         -> 201 {'title': 'Купити хліб', 'done': False}
```

За замовчуванням модель **ігнорує** невідомі поля: `color` мовчки відкинуто (а `done`, якого Тарас не надіслав, отримав значення за замовчуванням). Якщо зайве поле — радше одруківка клієнта, ніж його право, вмикай `model_config = {"extra": "forbid"}`: тоді буде `422` з `Extra inputs are not permitted`. Приклад — у [кроці 3](#patch) нижче.

## Крок 1. Вкладені моделі й списки { #nested }

Олена збирається на базар. Її нотатка — це список: кілька пунктів, а в пункту — свої поля, текст і кількість. Модель може містити іншу модель і списки:

```python
class Item(BaseModel):
    text: str = Field(min_length=1)
    count: int | None = None


class NoteWithItems(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    items: list[Item] = Field(min_length=1)
    tags: set[str] = set()
```

```text
   два пункти, мітка двічі -> 201 {'title': 'На базар', 'items': [{'text': 'молоко', 'count': None}, {'text': 'яйця', 'count': 10}], 'tags': ['покупки', 'дім']}
   порожній текст пункту   -> 422 [(['body', 'items', 0, 'text'], 'String should have at least 1 character')]
   без пунктів             -> 422 [(['body', 'items'], 'List should have at least 1 item after validation, not 0')]
```

??? question "Подумай: що означає `loc: ['body', 'items', 0, 'text']`?"
    Шлях до помилки, як адреса в документі: тіло → список `items` → елемент номер `0` (перший) → поле `text`. Клієнт може підсвітити саме той рядок списку, який треба виправити.

`set[str]` прибрав повтор мітки `дім`: множина зберігає кожне значення один раз. Порядку вона не гарантує, тож у тебе мітки можуть стояти навпаки.

## Крок 2. Шлях, рядок запиту і тіло разом { #mixed }

Замінити нотатку номер 3 цілком (`PUT`) і заодно попросити сповістити інші пристрої Олени:

```python
@app.put("/notes/{note_id}")
def replace_note(note_id: int, note: NoteCreate, notify: Annotated[bool, Query()] = False) -> dict:
    ...
```

FastAPI розкладає параметри за тим самим правилом: `note_id` є в шляху, `note` — модель, тож тіло, `notify` — рядок запиту.

```text
   PUT /notes/3?notify=true -> 200 {'note_id': 3, 'notify': True, 'note': {'title': 'Подзвонити мамі ввечері', 'done': False}}
   PUT /notes/x (дві помилки) -> 422 [(['path', 'note_id'], 'Input should be a valid integer, unable to parse string as an integer'), (['body', 'title'], 'String should have at least 1 character')]
```

Помилки з різних місць запиту теж приходять разом: одна в `path`, друга в `body`.

## Крок 3. Часткове оновлення: `PATCH` { #patch }

Олена поставила галочку «виконано». Надсилати всю нотатку заради одного поля незручно — для цього є `PATCH`: «зміни лише те, що я надіслав». У моделі для `PATCH` усі поля необов'язкові:

```python
class NoteUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    title: str | None = Field(default=None, min_length=1, max_length=100)
    done: bool | None = None


@app.patch("/notes/1")
def update_note(changes: NoteUpdate) -> dict:
    fields = changes.model_dump(exclude_unset=True)  # лише поля, які клієнт справді надіслав
    STORED.update(fields)
    return {"changes": fields, "stored": STORED}
```

??? question "Подумай: навіщо `exclude_unset=True`? Що буде без нього, якщо надіслати лише `{"done": true}`?"
    Без нього `model_dump()` поверне **усі** поля, а ненадіслані — зі значенням за замовчуванням: `{'title': None, 'done': True}`. І назву нотатки буде стерто, хоча клієнт її не чіпав. `exclude_unset=True` залишає лише те, що справді прийшло в тілі.

```text
   {'done': True}        -> 200 {'changes': {'done': True}, 'stored': {'title': 'Купити молоко', 'done': True}}
   {'title': None}       -> 200 {'changes': {'title': None}, 'stored': {'title': None, 'done': True}}
   {'tittle': 'X'}       -> 422 [(['body', 'tittle'], 'Extra inputs are not permitted')]
```

Перший і третій рядки — як задумано: змінилась лише позначка «виконано», одруківку `tittle` спіймав `extra="forbid"`. А другий — пастка: клієнт **явно** надіслав `null`, і нотатка залишилась без назви.

??? question "Подумай: `title: str | None` дозволяє `None`, бо інакше поле не можна було б пропустити. Як тоді заборонити явний `null`, але дозволити пропуск?"
    Валідатором. Значення за замовчуванням валідатор не бачить, а явно надіслане — бачить:

    ```python
    class NoteUpdateSafe(NoteUpdate):
        @field_validator("title", "done")
        @classmethod
        def not_null(cls, value: object) -> object:
            if value is None:
                raise ValueError("не може бути null; щоб не змінювати поле, просто не надсилай його")
            return value
    ```

    ```text
       {'title': None}       -> 422 [(['body', 'title'], 'Value error, не може бути null; щоб не змінювати поле, просто не надсилай його')]
       {'done': True}        -> 200 {'changes': {'done': True}}
    ```

    Саме так зроблено `NoteUpdate` у [розділі 5 нотаток](../notes_tutorial/05_rules_docs.md): там валідатор живе в самій моделі. Про валідатори — [Pydantic field_validator, model_validator і computed_field](../02_typing_and_pydantic/validators.md).

## Тіло в документації { #openapi }

Модель потрапляє в `/openapi.json` як схема, і `/docs` показує її клієнту з прикладом і правилами:

```text
   {"properties": {"title": {"type": "string", "maxLength": 100, "minLength": 1, "title": "Title"}, "done": {"type": "boolean", "title": "Done", "default": false}}, "type": "object", "required": ["title"], "title": "NoteCreate"}
```

`Field(min_length=1)` став `minLength: 1`, `max_length=100` — `maxLength: 100`, `done: bool = False` — необов'язковим полем з `default: false`. Так само числові межі `ge` і `le` стають `minimum` і `maximum`. Ти написав правила один раз, а отримав і перевірку, і документацію.

## Далі, у новинах { #news-hub }

У новинному агрегаторі тіло запиту — не нотатка, а завдання «збери новини з цих сторінок» або виправлення вже зібраної новини. Прийоми ті самі:

| Прийом | Де |
|---|---|
| тіло — модель з валідатором | `ScrapeRequest` з `@field_validator("pages")` у `POST /api/scrape` ([крок 2](../tutorials/02_typing_pydantic/newsitem_in_api.md#pages); у [кроці 1](../tutorials/01_fastapi_basics/scrape_endpoint.md) — ще ручна перевірка) |
| обмеження списку | `pages: list[HttpUrl] = Field(max_length=20)` |
| `PATCH` з `exclude_unset=True` і забороною `null`, як у `NoteUpdateSafe` | `NewsPatch` у `PATCH /api/news/{news_id}` ([крок 3](../tutorials/03_sqlalchemy_alembic/crud.md)) |

## Помилка 422 та інші типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `def f(note: dict)` для тіла | немає перевірки полів і схеми в `/docs` | Pydantic-модель |
| `POST` з даними як `def f(title: str)` | `title` іде в рядок запиту, а не в тіло | модель у тілі |
| `model_dump()` без `exclude_unset=True` у `PATCH` | ненадіслані поля перезаписуються значеннями за замовчуванням | `model_dump(exclude_unset=True)` |
| <code>title: str &#124; None = None</code> у `PATCH` без валідатора | явний `null` стирає обов'язкове поле | валідатор, що відхиляє `None` |
| список без `max_length` | клієнт надсилає мільйон елементів | `Field(max_length=...)` |

## Налагодження { #debugging }

- `422` з `loc: ['body', 0]` і `JSON decode error` — тіло не JSON. Перевір заголовок `Content-Type: application/json` і лапки (у JSON — лише подвійні).
- `422` з `loc: ['body']` і `Field required` — тіла немає зовсім: клієнт надіслав `POST` без нього.
- Поля не змінюються в `PATCH` — подивись, що повертає `model_dump(exclude_unset=True)`: можливо, клієнт надсилає поле під іншим ім'ям.

## Безпека { #security }

- **Обмежуй розміри:** `max_length` для рядків і списків. Обмеження на весь розмір тіла — `max_body_size` ([Middleware](../06_middleware_cache_jobs/middleware.md)).
- **Валідатор перевіряє не лише формат, а й дозволеність.** У нотатках це майже не потрібно, а в новинах клієнт надсилає адресу, яку сервер потім відкриє сам: `only_rbc` у `ScrapeRequest` не пускає чужі домени — і цю перевірку треба писати точно: [крок 1 → SSRF](../tutorials/01_fastapi_basics/scrape_endpoint.md#ssrf), [крок 2 → `HttpUrl` у тілі](../tutorials/02_typing_pydantic/newsitem_in_api.md#pages).
- **Не приймай у тілі те, що клієнт змінювати не має права.** Модель на вхід (`NoteCreate`) не містить `id` чи власника нотатки — їх задає сервер. Це OWASP API3, mass assignment — [OWASP API Top 10](../08_security/owasp_api_top10.md).

## Перевір себе { #questions }

1. Звідки FastAPI бере `note` у `def f(note: NoteCreate)`? А `limit` у `def f(limit: int = 10)`?
2. Тіло має дві помилки. Скільки елементів буде в `detail`?
3. Що означає `loc: ['body', 'items', 0, 'text']`?
4. Що станеться з полем `color`, якого немає в моделі? Як зробити інакше?
5. Навіщо `exclude_unset=True` у `PATCH`?

??? success "Відповіді"

    1. `note` — Pydantic-модель, тож з тіла (JSON); `limit` — простий тип, тож з рядка запиту.
    2. Два: Pydantic збирає всі помилки одразу.
    3. Тіло → список `items` → перший елемент → поле `text`.
    4. Буде мовчки відкинуте. З `model_config = {"extra": "forbid"}` — `422`.
    5. Щоб у зміни потрапили лише надіслані поля, а не значення за замовчуванням для всіх інших.

## Що далі { #next }

[FastAPI response_model, статус коди й HTTPException](responses_and_errors.md) — що сервер повертає: форма відповіді, коди `201` і `204`, `404` через `HTTPException` і своя помилка предметної області.

**Джерела:** FastAPI — [Request Body](https://fastapi.tiangolo.com/tutorial/body/), [Body — Multiple Parameters](https://fastapi.tiangolo.com/tutorial/body-multiple-params/), [Body — Fields](https://fastapi.tiangolo.com/tutorial/body-fields/), [Body — Nested Models](https://fastapi.tiangolo.com/tutorial/body-nested-models/), [Body — Updates](https://fastapi.tiangolo.com/tutorial/body-updates/); Pydantic — [Models](https://docs.pydantic.dev/latest/concepts/models/).

# Тіло запиту і валідація

> **Що ти винесеш з цього розділу.** Ти побачиш, як клієнт надсилає серверу цілий документ — книгу з назвою, роком, авторами — і скільки ручної роботи потрібно, щоб прийняти його без фреймворку. Потім та сама робота переїде в Pydantic-модель, а FastAPI під'єднає модель до HTTP: прочитає тіло, перевірить усі поля разом і відповість `422` з точним місцем кожної помилки. Наостанок — вкладені моделі, тіло разом з параметрами шляху й запиту і часткове оновлення `PATCH`. Код: [`examples/fastapi_core/body_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/body_demo.py), вивід — справжній (FastAPI 0.168.1, Pydantic 2.14).

## Історія: нова книга в каталозі { #story }

У [попередньому розділі](path_and_query.md) Андрій лише **читав** каталог: номер книги в адресі, фільтри після `?`. Тепер бібліотекар хоче **додати** книгу. Назва, рік, автори, теги — це вже не пара чисел, і в адресу таке не влізе.

??? question "Подумай: куди в HTTP-запиті покласти документ «книга»?"
    У **тіло** запиту. Адреса каже, *куди* надіслати (`POST /books`), а тіло несе сам документ — найчастіше JSON:

    ```text
    POST /books HTTP/1.1
    Content-Type: application/json

    {"title": "Solaris", "year": 1961}
    ```

    Будова запиту байт за байтом — у [Частині I](../01_http_and_rest/http_anatomy.md).

## Спершу — простий Python { #plain-python }

Сервер отримує тіло як **байти**. Прийняти книгу без фреймворку — це розібрати JSON, перевірити кожне поле і вирішити, що відповісти:

```python title="body_demo.py (простий Python)"
def create_book_plain(raw_body: bytes) -> tuple[int, dict]:
    try:
        data = json.loads(raw_body)                                   # байти → словник
    except json.JSONDecodeError:
        return 400, {"error": "тіло не JSON"}
    title = data.get("title")
    if not isinstance(title, str) or not 1 <= len(title) <= 100:     # правила title
        return 400, {"error": "title: рядок 1–100 символів"}
    year = data.get("year")
    if not isinstance(year, int) or not 1450 <= year <= 2100:        # правила year
        return 400, {"error": "year: число 1450–2100"}
    return 201, {"title": title, "year": year}
```

Чотири тіла, які надіслав Андрій:

```text
   {"title": "Solaris", "year": 1961}     -> (201, {'title': 'Solaris', 'year': 1961})
   {"title": "", "year": 3000}            -> (400, {'error': 'title: рядок 1–100 символів'})
   not json                               -> (400, {'error': 'тіло не JSON'})
   {"title": "Solaris", "year": "1961"}   -> (400, {'error': 'year: число 1450–2100'})
```

??? question "Подумай: у другому тілі помилкові обидва поля. Про скільки помилок дізнався Андрій? І чи справедлива відмова в четвертому?"
    Лише про одну: перевірка `title` повернула відповідь, і до `year` справа не дійшла. Андрій виправить назву, надішле знову і лише тоді дізнається про рік — два кола замість одного.

    Четверта відмова — несправедлива. Рік прийшов рядком `"1961"`, і ручна перевірка `isinstance(year, int)` його відкинула, хоча перетворити `"1961"` на `1961` було б доречно.

## Проблема { #problem }

Ручна перевірка тіла болить у чотирьох місцях:

1. **Кожне правило — свій `if`.** Двадцять полів — двадцять `if`, і в кожному можна помилитись.
2. **Помилки приходять по одній.** Клієнт виправляє їх колами.
3. **Перетворення типів — теж вручну.** Або надто суворо, як з `"1961"`, або надто м'яко.
4. **Формат помилки кожен ендпоінт вигадує сам.** І документацію для клієнта треба писати окремо — і вона застаріє.

## Як це вирішує Pydantic { #pydantic-solution }

Спершу без FastAPI — лише модель. Правила переїжджають з `if` у **типи**:

```python
class BookIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    year: int = Field(ge=1450, le=2100)
```

Ті самі чотири тіла через `BookIn.model_validate_json(...)`:

```text
   {"title": "Solaris", "year": 1961}     -> BookIn(title='Solaris', year=1961)
   {"title": "", "year": 3000}            -> 2 помилки: [(('title',), 'String should have at least 1 character'), (('year',), 'Input should be less than or equal to 2100')]
   not json                               -> 1 помилки: [((), 'Invalid JSON: expected ident at line 1 column 2')]
   {"title": "Solaris", "year": "1961"}   -> BookIn(title='Solaris', year=1961)
```

Розбір JSON, перевірку `title` і перевірку `year` зробила модель. Обидві помилки — разом, а рядок `"1961"` став числом `1961`. Чому саме так перетворюються типи — [Режими lax і strict](../02_typing_and_pydantic/strict_mode.md).

Але Pydantic не знає про HTTP. Він не читає тіло запиту, не відповідає клієнту й не перетворює `ValidationError` на відповідь. Цю частину бере на себе FastAPI.

## Як це вирішує FastAPI { #solution }

У FastAPI досить оголосити параметр функції з типом моделі:

```python
@app.post("/books", status_code=201)
def create_book(book: BookIn) -> BookIn:
    return book
```

??? question "Подумай: у шляху немає `{book}`, і тип — не простий. Звідки FastAPI візьме `book`?"
    З тіла запиту. Правило з [попереднього розділу](path_and_query.md#where-from): параметр, тип якого — Pydantic-модель, FastAPI шукає в **тілі** (JSON). Простий тип він шукав би в рядку запиту.

Ті самі чотири тіла, тепер справжніми HTTP-запитами:

```text
   {"title": "Solaris", "year": 1961}     -> 201 {'title': 'Solaris', 'year': 1961}
   {"title": "", "year": 3000}            -> 422 [(['body', 'title'], 'String should have at least 1 character'), (['body', 'year'], 'Input should be less than or equal to 2100')]
   not json                               -> 422 [(['body', 0], 'JSON decode error')]
   {"title": "Solaris", "year": "1961"}   -> 201 {'title': 'Solaris', 'year': 1961}
```

| Хто | Що робить |
|---|---|
| **Pydantic** | перевіряє й перетворює дані за моделлю: `BookIn`, `Field`, `int`, `Literal` |
| **FastAPI** | вирішує, **звідки** взяти значення (шлях, рядок запиту, тіло); читає тіло; викликає Pydantic; перетворює помилки на `422` з `loc`; описує модель в OpenAPI |

`loc` тепер починається з `body` — помилка в тілі. Код `422 Unprocessable Content`: запит дійшов і зрозумілий, але дані не пройшли перевірку. Чим він відрізняється від `400` — [Коди відповідей](../01_http_and_rest/status_codes.md).

### Як працює всередині { #inside }

Запит `POST /books` з тілом `{"title": "", "year": 3000}`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1 · тіло → JSON"]
        direction LR
        A1["байти тіла"] --> A2["{'title': '', 'year': 3000}"]
    end
    subgraph S2 ["2 · BookIn перевіряє кожне поле"]
        direction LR
        B1["title='': min_length=1"] --> B2["помилка 1"]
        B3["year=3000: le=2100"] --> B4["помилка 2"]
    end
    subgraph S3 ["3 · помилки зібрано всі одразу"]
        direction LR
        C1["detail: 2 помилки<br>loc body.title, body.year"] --> C2["422"]
    end
    S1 --> S2 --> S3

    class A1,A2,B1,B3 step
    class B2,B4 warning
    class C1 decision
    class C2 error
```

Pydantic не зупиняється на першій помилці: клієнт одразу бачить **усі** проблеми запиту. Функція `create_book` при цьому не викликається — до неї доходять лише перевірені дані.

### Зайві поля { #extra }

Андрій надіслав ще й ціну: `{"title": "Dune", "year": 1965, "price": 10}`.

```text
   зайве поле price                       -> 201 {'title': 'Dune', 'year': 1965}
```

За замовчуванням модель **ігнорує** невідомі поля: `price` мовчки відкинуто. Якщо зайве поле — радше одруківка клієнта, ніж його право, вмикай `model_config = {"extra": "forbid"}`: тоді буде `422` з `Extra inputs are not permitted`. Приклад — у [кроці 3](#patch) нижче.

## Крок 1. Вкладені моделі й списки { #nested }

У книги буває кілька авторів, а в автора — свої поля. Модель може містити іншу модель і списки:

```python
class Author(BaseModel):
    name: str = Field(min_length=1)
    born: int | None = None


class BookFull(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    authors: list[Author] = Field(min_length=1)
    tags: set[str] = set()
```

```text
   два автори, тег двічі -> 201 {'title': 'Good Omens', 'authors': [{'name': 'Pratchett', 'born': None}, {'name': 'Gaiman', 'born': 1960}], 'tags': ['fantasy', 'humor']}
   порожнє ім'я автора   -> 422 [(['body', 'authors', 0, 'name'], 'String should have at least 1 character')]
   без авторів           -> 422 [(['body', 'authors'], 'List should have at least 1 item after validation, not 0')]
```

??? question "Подумай: що означає `loc: ['body', 'authors', 0, 'name']`?"
    Шлях до помилки, як адреса в документі: тіло → список `authors` → елемент номер `0` (перший) → поле `name`. Клієнт може підсвітити саме те поле форми, яке треба виправити.

`set[str]` прибрав повтор тегу `fantasy`: множина зберігає кожне значення один раз.

## Крок 2. Шлях, рядок запиту і тіло разом { #mixed }

Поставити книгу на полицю номер 3 і заодно попросити сповістити читачів:

```python
@app.put("/shelves/{shelf_id}/books")
def put_on_shelf(shelf_id: int, book: BookIn, notify: Annotated[bool, Query()] = False) -> dict:
    ...
```

FastAPI розкладає параметри за тим самим правилом: `shelf_id` є в шляху, `book` — модель, тож тіло, `notify` — рядок запиту.

```text
   PUT /shelves/3/books?notify=true -> 200 {'shelf_id': 3, 'notify': True, 'book': {'title': 'Solaris', 'year': 1961}}
   PUT /shelves/x/books (дві помилки) -> 422 [(['path', 'shelf_id'], 'Input should be a valid integer, unable to parse string as an integer'), (['body', 'title'], 'String should have at least 1 character')]
```

Помилки з різних місць запиту теж приходять разом: одна в `path`, друга в `body`.

## Крок 3. Часткове оновлення: `PATCH` { #patch }

Бібліотекар виправив лише рік. Надсилати всю книгу заради одного поля незручно — для цього є `PATCH`: «зміни лише те, що я надіслав». У моделі для `PATCH` усі поля необов'язкові:

```python
class BookPatch(BaseModel):
    model_config = {"extra": "forbid"}
    title: str | None = Field(default=None, min_length=1, max_length=100)
    year: int | None = Field(default=None, ge=1450, le=2100)


@app.patch("/books/1")
def patch_book(patch: BookPatch) -> dict:
    changes = patch.model_dump(exclude_unset=True)   # лише поля, які клієнт справді надіслав
    STORED.update(changes)
    return {"changes": changes, "stored": STORED}
```

??? question "Подумай: навіщо `exclude_unset=True`? Що буде без нього, якщо надіслати лише `{\"year\": 1966}`?"
    Без нього `model_dump()` поверне **усі** поля, а ненадіслані — зі значенням за замовчуванням: `{'title': None, 'year': 1966}`. І назву книги буде стерто, хоча клієнт її не чіпав. `exclude_unset=True` залишає лише те, що справді прийшло в тілі.

```text
   {'year': 1966}        -> 200 {'changes': {'year': 1966}, 'stored': {'title': 'Dune', 'year': 1966}}
   {'title': None}       -> 200 {'changes': {'title': None}, 'stored': {'title': None, 'year': 1966}}
   {'tittle': 'X'}       -> 422 [(['body', 'tittle'], 'Extra inputs are not permitted')]
```

Перший і третій рядки — як задумано: змінився лише рік, одруківку `tittle` спіймав `extra="forbid"`. А другий — пастка: клієнт **явно** надіслав `null`, і книга залишилась без назви.

??? question "Подумай: `title: str | None` дозволяє `None`, бо інакше поле не можна було б пропустити. Як тоді заборонити явний `null`, але дозволити пропуск?"
    Валідатором. Значення за замовчуванням валідатор не бачить, а явно надіслане — бачить:

    ```python
    class BookPatchSafe(BookPatch):
        @field_validator("title", "year")
        @classmethod
        def not_null(cls, value: object) -> object:
            if value is None:
                raise ValueError("поле не може бути null; не хочеш міняти — не передавай його")
            return value
    ```

    ```text
       {'title': None}       -> 422 [(['body', 'title'], 'Value error, поле не може бути null; не хочеш міняти — не передавай його')]
       {'year': 1966}        -> 200 {'changes': {'year': 1966}}
    ```

    Саме так зроблено `NewsPatch` у News Hub ([крок 3](../tutorials/03_sqlalchemy_alembic/crud.md)). Про валідатори — [Валідатори і computed_field](../02_typing_and_pydantic/validators.md).

## Тіло в документації { #openapi }

Модель потрапляє в `/openapi.json` як схема, і `/docs` показує її клієнту з прикладом і правилами:

```text
   {"properties": {"title": {"type": "string", "maxLength": 100, "minLength": 1, "title": "Title"}, "year": {"type": "integer", "maximum": 2100.0, "minimum": 1450.0, "title": "Year"}}, "type": "object", "required": ["title", "year"], "title": "BookIn"}
```

`Field(min_length=1)` став `minLength: 1`, `ge=1450` — `minimum`. Ти написав правила один раз, а отримав і перевірку, і документацію.

## У News Hub { #news-hub }

| Прийом | Де |
|---|---|
| тіло — модель з валідатором | `ScrapeRequest` з `@field_validator("pages")` у `POST /api/scrape` ([крок 2](../tutorials/02_typing_pydantic/newsitem_in_api.md#pages); у [кроці 1](../tutorials/01_fastapi_basics/scrape_endpoint.md) — ще ручна перевірка) |
| обмеження списку | `pages: list[HttpUrl] = Field(max_length=20)` |
| `PATCH` з `exclude_unset=True` і забороною `null` | `NewsPatch` у `PATCH /api/news/{news_id}` ([крок 3](../tutorials/03_sqlalchemy_alembic/crud.md)) |

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `def f(book: dict)` для тіла | немає перевірки полів і схеми в `/docs` | Pydantic-модель |
| `POST` з даними як `def f(url: str)` | `url` іде в рядок запиту, а не в тіло | модель у тілі |
| `model_dump()` без `exclude_unset=True` у `PATCH` | ненадіслані поля перезаписуються значеннями за замовчуванням | `model_dump(exclude_unset=True)` |
| <code>title: str &#124; None = None</code> у `PATCH` без валідатора | явний `null` стирає обов'язкове поле | валідатор, що відхиляє `None` |
| список без `max_length` | клієнт надсилає мільйон елементів | `Field(max_length=...)` |

## Налагодження { #debugging }

- `422` з `loc: ['body', 0]` і `JSON decode error` — тіло не JSON. Перевір заголовок `Content-Type: application/json` і лапки (у JSON — лише подвійні).
- `422` з `loc: ['body']` і `Field required` — тіла немає зовсім: клієнт надіслав `POST` без нього.
- Поля не змінюються в `PATCH` — подивись, що повертає `model_dump(exclude_unset=True)`: можливо, клієнт надсилає поле під іншим ім'ям.

## Безпека { #security }

- **Обмежуй розміри:** `max_length` для рядків і списків. Обмеження на весь розмір тіла — `max_body_size` ([Middleware](../06_middleware_cache_jobs/middleware.md)).
- **Валідатор перевіряє не лише формат, а й дозволеність.** `only_rbc` у `ScrapeRequest` не пускає чужі домени — і цю перевірку треба писати точно: [крок 1 → SSRF](../tutorials/01_fastapi_basics/scrape_endpoint.md#ssrf), [крок 2 → `HttpUrl` у тілі](../tutorials/02_typing_pydantic/newsitem_in_api.md#pages).
- **Не приймай у тілі те, що клієнт змінювати не має права.** Модель на вхід (`BookIn`) не містить `id` чи ролі користувача — їх задає сервер. Це OWASP API3, mass assignment — [OWASP API Top 10](../08_security/owasp_api_top10.md).

## Перевір себе { #questions }

1. Звідки FastAPI бере `book` у `def f(book: BookIn)`? А `limit` у `def f(limit: int = 10)`?
2. Тіло має дві помилки. Скільки елементів буде в `detail`?
3. Що означає `loc: ['body', 'authors', 0, 'name']`?
4. Що станеться з полем `price`, якого немає в моделі? Як зробити інакше?
5. Навіщо `exclude_unset=True` у `PATCH`?

??? success "Відповіді"

    1. `book` — Pydantic-модель, тож з тіла (JSON); `limit` — простий тип, тож з рядка запиту.
    2. Два: Pydantic збирає всі помилки одразу.
    3. Тіло → список `authors` → перший елемент → поле `name`.
    4. Буде мовчки відкинуте. З `model_config = {"extra": "forbid"}` — `422`.
    5. Щоб у зміни потрапили лише надіслані поля, а не значення за замовчуванням для всіх інших.

## Що далі { #next }

[Відповідь і помилки](responses_and_errors.md) — що сервер повертає: форма відповіді, коди `201` і `204`, `404` через `HTTPException` і своя помилка предметної області.

**Джерела:** FastAPI — [Request Body](https://fastapi.tiangolo.com/tutorial/body/), [Body — Multiple Parameters](https://fastapi.tiangolo.com/tutorial/body-multiple-params/), [Body — Fields](https://fastapi.tiangolo.com/tutorial/body-fields/), [Body — Nested Models](https://fastapi.tiangolo.com/tutorial/body-nested-models/), [Body — Updates](https://fastapi.tiangolo.com/tutorial/body-updates/); Pydantic — [Models](https://docs.pydantic.dev/latest/concepts/models/).

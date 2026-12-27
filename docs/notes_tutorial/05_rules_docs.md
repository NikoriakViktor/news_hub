---
title: "Валідація у FastAPI: Field, Query і опис для /docs"
description: "Як перевіряти дані у FastAPI: обмеження довжини через Field, межі чисел через Query з ge і le, помилка 422 і зрозумілий опис ендпоінтів у /docs."
---

# Валідація у FastAPI: Field, Query і опис для /docs { #rules-docs }

**Коротко.** Правила для полів моделі задає `Field(min_length=1, max_length=100)`, а для параметрів адреси – `Annotated[int, Query(ge=1, le=100)]`. Якщо дані їх порушують, FastAPI відповідає `422` ще до твого коду, а самі правила одразу видно в `/docs`.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 5 з 24 · [← 4. CRUD: PATCH і DELETE](04_crud.md) · [6. Depends: спільна перевірка →](06_dependencies.md)
> Код: [`examples/notes_api/api_09_validation_docs`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_09_validation_docs) — [`main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_09_validation_docs/main.py).
> Теорія: [Параметри шляху і запиту: правила `Query`](../03_fastapi_core/path_and_query.md#query-validation), [OpenAPI і `/docs`](../03_fastapi_core/openapi.md).

> **Що ти винесеш з цього розділу.** Ти навчишся записувати правила для даних там, де їх видно і серверу, і клієнту: `Field(min_length=1, max_length=100)` для полів моделі і `Annotated[int, Query(ge=1, le=100)] = 10` для параметрів рядка запиту. Ти побачиш, що порушене правило FastAPI зупиняє **до** твого коду, з точною адресою помилки. І ти перетвориш `/docs` з переліку адрес на справжню інструкцію для клієнта: заголовки `summary`, групи `tags`, описи полів і приклади.

## Де ми зараз { #where }

Після [розділу 4](04_crud.md) у Дмитра повний CRUD: `GET`, `POST`, `PATCH`, `DELETE`. Тарас уже підключив застосунок до API і тисне кнопки.

| Метод | Адреса | Що робить |
|---|---|---|
| `GET` | `/notes?search=&done=&limit=` | список |
| `GET` | `/notes/{note_id}` | одна нотатка |
| `POST` | `/notes` | створити |
| `PATCH` | `/notes/{note_id}` | змінити |
| `DELETE` | `/notes/{note_id}` | видалити |

## Історія: порожня нотатка і мінус одна { #story }

У понеділок Тарас пише Дмитрові: «У мене в списку з'явилась нотатка без тексту. Просто порожній рядок. І ще: я випадково передав `limit=-1`, і мені прийшли всі нотатки, крім останньої. Це так задумано?»

Дмитро відкриває код кроку 8 і перевіряє. Відповіді сервера `api_08_crud`:

```text
POST /notes {'title': ''}        -> 201 {"id":4,"title":"","done":false}
POST /notes {'title': 'яяя…'}    -> 201 {"id":5,"title":"яяяяяяяяяяяяяяяяяяяяяяяяяяяя…   (500 символів)
GET /notes?limit=0               -> 200 []
GET /notes?limit=-1              -> 200 [ … усі, крім останньої … ]
GET /notes?limit=100000          -> 200 [ … усі … ]
```

Сервер прийняв усе. Порожній текст — це рядок, тип `str` задоволений. `-1` — це ціле число, тип `int` задоволений. А в коді стоїть `result[:limit]`, і Python чесно виконав `result[:-1]` — «усе, крім останнього».

??? question "Подумай: тип `title: str` перевіряється. Чому ж порожня нотатка пройшла? І чому `limit=-1` — не помилка типу?"
    Тип відповідає на питання «**що це**?»: рядок чи число. Але не на питання «**яким воно має бути**?»: не порожнім, не довшим за 100 символів, від 1 до 100. `""` — повноцінний рядок, `-1` — повноцінне ціле число. Типу цього не видно.

    Потрібні **правила** понад тип. І записати їх треба так, щоб їх бачив не лише сервер, а й Тарас: інакше він дізнаватиметься про них методом спроб і помилок.

Дмитро міг би дописати в кожен ендпоінт `if not note.title: raise HTTPException(...)` і `if limit < 1 or limit > 100: ...`. Але згадує свій Django-сайт: там правила жили в самому описі поля форми — `forms.CharField(min_length=1, max_length=100)` — і форма перевіряла їх сама.

## Ідея: бланк з підказками на полях { #idea }

Уяви паперовий бланк у банку. Біля кожного поля дрібним шрифтом: «ПІБ — друкованими літерами, до 100 символів», «сума — від 1 до 100 000». Касир перевіряє бланк **до** того, як іде з ним у сховище. Неправильно заповнений бланк повертають одразу, з позначкою, яке поле не так.

??? question "Подумай: що в цій аналогії — касир, а що — підказки на полях?"
    **Підказки на полях** — правила, записані поруч з полем: `Field(min_length=1, max_length=100)`, `Query(ge=1, le=100)`. **Касир** — FastAPI разом з Pydantic: він перевіряє запит до того, як викликати твою функцію («сховище»). А **позначка на бланку** — відповідь `422` з `loc`: точна адреса поля, яке не так.

    І ще одне: ті самі підказки надруковані на бланку для клієнта. У FastAPI це `/docs` — там Тарас бачить «від 1 до 100» ще до першого запиту.

## Теорія: правила понад тип { #theory }

### Правила для поля моделі: `Field` { #field }

Поле моделі Pydantic може мати не лише тип, а й **правила** — їх записують у `Field(...)`:

```python
from pydantic import BaseModel, Field

class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100, description="текст нотатки", examples=["Купити хліб"])
    done: bool = Field(False, description="чи виконано")
```

| Що в `Field` | Що означає | Де видно |
|---|---|---|
| `min_length=1` | рядок не коротший за 1 символ | перевірка + `/docs` (`minLength`) |
| `max_length=100` | не довший за 100 | перевірка + `/docs` (`maxLength`) |
| перший аргумент `False` | значення за замовчуванням: поле необов'язкове | `/docs` (`default`) |
| без значення за замовчуванням | поле обов'язкове | `/docs` (`required`) |
| `description="..."` | опис поля | лише `/docs` |
| `examples=[...]` | приклад значення | лише `/docs`: кнопка **Try it out** підставить його |

Для чисел — `ge` (≥, greater or equal), `gt` (>), `le` (≤), `lt` (<). Для рядків ще є `pattern=` (регулярний вираз). Повний перелік — у [довіднику Pydantic](../02_typing_and_pydantic/README.md).

**Правила — частина опису даних, а не коду ендпоінта.** Модель `NoteCreate` використовується в `POST`, а `NoteUpdate` з тим самим `Field(None, min_length=1, max_length=100)` — у `PATCH`. Правило записане один раз біля поля і діє скрізь, де є модель.

### Правила для параметра рядка запиту: `Query` у `Annotated` { #query }

Параметр `limit` — не поле моделі, а параметр функції. Йому правила дають так:

```python
from typing import Annotated
from fastapi import Query

def list_notes(
    limit: Annotated[int, Query(ge=1, le=100, description="скільки нотаток віддати (1–100)")] = 10,
): ...
```

Розберемо запис по шматках:

```text
limit:  Annotated[ int,  Query(ge=1, le=100, ...) ]  = 10
 ^ ім'я           ^ тип  ^ правила і опис для FastAPI    ^ значення за замовчуванням
```

- **`Annotated[тип, ...]`** — стандартний запис Python (модуль `typing`): «тип `int`, а до нього — додаткові позначки». Python ці позначки ігнорує, а FastAPI їх читає.
- **`Query(...)`** — позначка «це параметр рядка запиту, і ось його правила». Ті самі `ge`, `le`, `min_length`, `max_length`, `description`, що й у `Field`.
- **`= 10`** — звичайне значення за замовчуванням Python. Не передали `?limit=` — буде 10.

Так радить офіційна документація FastAPI: правила — в `Annotated`, значення за замовчуванням — після `=`. Старий запис `limit: int = Query(10, ge=1)` ти зустрінеш у чужому коді; працює він так само, але в новому коді його не пишуть.

??? question "Подумай: чому `search` теж отримав правило `max_length=50`? Що поганого в пошуку на мільйон символів?"
    Кожен символ пошуку сервер порівнює з кожною нотаткою. Мільйон символів у `?search=` — це зайва робота для сервера і величезний рядок у логах. Обмеження довжини — дешевий захист від випадкових і навмисних «важких» запитів. Правило бачить і Тарас: його поле пошуку в застосунку теж обмежить 50 символами.

### Хто перевіряє і коли { #who-checks }

Перевіряє не твій код, а FastAPI — **до** виклику функції:

```mermaid
flowchart TD
    subgraph s1["1. Запит прийшов"]
        direction LR
        req["GET /notes?limit=0"]
    end
    subgraph s2["2. FastAPI читає параметри функції"]
        direction LR
        sig["limit: Annotated[int,<br>Query(ge=1, le=100)] = 10"]
    end
    subgraph s3["3. Перевірка"]
        direction LR
        t["'0' → int 0"] --> chk{"0 ≥ 1?"}
    end
    subgraph s4["4. Результат"]
        direction LR
        bad["422 greater_than_equal<br>loc: query, limit"]
        ok["виклик list_notes(limit=…)"]
    end
    s1 --> s2 --> s3
    chk -- ні --> bad
    chk -- так --> ok
    class req,sig,t step;
    class chk decision;
    class bad error;
    class ok success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Наслідок: всередині `list_notes` можна **довіряти** `limit` — він точно від 1 до 100. Жодних `if limit < 1` у коді.

### Закриваємо пастку з `null`: валідатор { #not-null }

У [розділі 4](04_crud.md#pitfall-null) `PATCH` з тілом `{"title": null}` ламав сервер з `500`. Причина: в `NoteUpdate` значення `None` означало дві різні речі — «поле не надіслали» і «надіслали `null`». `Field(min_length=1)` тут не допоможе: правила довжини діють лише на рядки, а `None` — не рядок.

??? question "Подумай: як відрізнити «не надіслали» від «надіслали `null`», якщо в обох випадках поле моделі дорівнює `None`?"
    Подивитись, **чи викликалась перевірка поля**. Якщо поле не надіслали, Pydantic бере значення за замовчуванням і за замовчуванням його **не перевіряє**. Якщо ж `null` прийшов у тілі — перевірка поля запускається з `None`. Отже, перевірка, яка бачить `None`, точно знає: клієнт надіслав `null` явно.

Таку власну перевірку поля пишуть декоратором `@field_validator` — це **валідатор**:

```python
class NoteUpdate(BaseModel):
    """Вхід для PATCH: надсилаєш лише те, що міняєш."""
    title: str | None = Field(None, min_length=1, max_length=100)
    done: bool | None = None

    @field_validator("title", "done")
    @classmethod
    def not_null(cls, value):
        """None означає «поле не надіслали». Явний null у тілі — помилка 422, а не «стерти поле»."""
        if value is None:
            raise ValueError("не може бути null; щоб не змінювати поле, просто не надсилай його")
        return value
```

| Рядок | Що означає |
|---|---|
| `@field_validator("title", "done")` | «виклич цю функцію для полів `title` і `done`, коли вони прийшли в даних» |
| `raise ValueError(...)` | перевірка не пройшла: Pydantic перетворить це на помилку `value_error`, FastAPI — на `422` |
| `return value` | перевірка пройшла: це значення ляже в поле |

Відповіді кроку `api_09_validation_docs` (`TestClient`):

```text
{"title": null} → 422 {"detail": [{"type": "value_error", "loc": ["body", "title"], "msg": "Value error, не може бути null; щоб не змінювати поле, просто не надсилай його", "input": null, "ctx": {"error": {}}}]}
{"done": null} → 422 {"detail": [{"type": "value_error", "loc": ["body", "done"], "msg": "Value error, не може бути null; щоб не змінювати поле, просто не надсилай його", "input": null, "ctx": {"error": {}}}]}
{"done": true} → 200 {"id": 1, "title": "Купити молоко", "done": true}
```

Тепер помилка там, де їй місце: **вхід** не пройшов перевірку — `422`, і клієнт з `msg` розуміє, що робити. До ендпоінта такий запит не доходить, дані не псуються. Цей валідатор живе в `NoteUpdate` у всіх наступних кроках, а в кроці з міграціями покриває й нове поле `content`. Більше про валідатори — [Pydantic BaseModel: Field, model_validate і model_dump](../02_typing_and_pydantic/pydantic_models.md) і [офіційно](https://docs.pydantic.dev/latest/concepts/validators/#field-validators).

### Документація: `summary`, `tags`, `description` { #docs }

Правила — половина роботи. Друга половина — щоб Тарас дізнався про них, не читаючи код Дмитра. FastAPI будує опис API (**OpenAPI**) за кодом і показує його на `/docs`. Що туди потрапляє:

| Де в коді | Що в `/docs` |
|---|---|
| `FastAPI(title=..., description=..., version=...)` | заголовок і опис усього API вгорі сторінки |
| `@app.get(..., summary="Список нотаток")` | короткий заголовок ендпоінта в списку |
| `@app.get(..., tags=["notes"])` | група: ендпоінти з однаковим тегом стоять разом |
| docstring функції | розгорнутий опис ендпоінта |
| `Field(description=..., examples=[...])` | опис і приклад поля в схемі моделі |
| `Query(ge=1, le=100, description=...)` | правила й опис параметра: `minimum`, `maximum` |

`/docs` — це лише гарна сторінка. Справжній опис — JSON на `/openapi.json`. Саме його читають генератори клієнтів, Postman, інші програми.

## Зміна в коді { #change }

[`main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_09_validation_docs/main.py) кроку 9 — той самий CRUD з кроку 8, з трьома змінами.

**1. Опис застосунку:**

```python
app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у пам'яті процесу.",
    version="0.9.0",
)
```

**2. Правила для полів моделей:**

```python
class NoteCreate(BaseModel):
    """Вхід для POST."""
    title: str = Field(min_length=1, max_length=100, description="текст нотатки", examples=["Купити хліб"])
    done: bool = Field(False, description="чи виконано")


class NoteUpdate(BaseModel):
    """Вхід для PATCH: надсилаєш лише те, що міняєш."""
    title: str | None = Field(None, min_length=1, max_length=100)
    done: bool | None = None

    @field_validator("title", "done")
    @classmethod
    def not_null(cls, value): ...   # тіло — вище, у розділі про null
```

**3. Правила для параметрів запиту і документація ендпоінтів:**

```python
@app.get("/notes", response_model=list[Note], tags=["notes"], summary="Список нотаток")
def list_notes(
    search: Annotated[str, Query(max_length=50, description="шукати текст у назві")] = "",
    done: Annotated[bool | None, Query(description="true — виконані, false — невиконані")] = None,
    limit: Annotated[int, Query(ge=1, le=100, description="скільки нотаток віддати (1–100)")] = 10,
):
    """Нотатки з пошуком, фільтром і обмеженням кількості."""
```

Новий ендпоінт `GET /health` з `tags=["system"]` — «сервер живий?». Його люблять системи моніторингу: раз на хвилину питають `/health` і чекають `200`.

Тіло функцій не змінилось ані рядком: правила й документація — у підписі та декораторі.

## Результат { #result }

Запуск з папки `examples/notes_api/api_09_validation_docs`: `fastapi dev`. Ті самі «погані» запити, що зламали крок 8 (запуск 2026-12-18, FastAPI 0.168):

```text
POST /notes {"title": ""}
→ 422 {"detail":[{"type":"string_too_short","loc":["body","title"],
       "msg":"String should have at least 1 character","input":"","ctx":{"min_length":1}}]}

POST /notes {"title": "яяя…"}   (101 символ)
→ 422 {"detail":[{"type":"string_too_long","loc":["body","title"],
       "msg":"String should have at most 100 characters", … ,"ctx":{"max_length":100}}]}

GET /notes?limit=0
→ 422 {"detail":[{"type":"greater_than_equal","loc":["query","limit"],
       "msg":"Input should be greater than or equal to 1","input":"0","ctx":{"ge":1}}]}

GET /notes?limit=101
→ 422 {"detail":[{"type":"less_than_equal","loc":["query","limit"],
       "msg":"Input should be less than or equal to 100","input":"101","ctx":{"le":100}}]}

GET /notes?search=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx   (51 символ)
→ 422 {"detail":[{"type":"string_too_long","loc":["query","search"],
       "msg":"String should have at most 50 characters", … ,"ctx":{"max_length":50}}]}

GET /notes?limit=2
→ 200 [{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false}]
```

Як читати помилку:

| Поле | Значення | Що каже |
|---|---|---|
| `loc` | `["body", "title"]` | де: у **тілі**, поле `title` |
| `loc` | `["query", "limit"]` | де: у **рядку запиту**, параметр `limit` |
| `type` | `string_too_short`, `greater_than_equal` | яке правило порушено — стабільна назва для програми |
| `msg` | `String should have at least 1 character` | те саме людською мовою |
| `input` | `"0"` | що саме прийшло (зверни увагу: з адреси — рядок `"0"`) |
| `ctx` | `{"ge": 1}` | параметри правила |

Застосунок Тараса може взяти `loc` і підсвітити червоним саме те поле, яке не так.

А ось що бачить у цей час консоль сервера:

```text
──► POST /notes   тіло: {"title": ""}
◄── 422 POST /notes · 7.4 мс   ← FastAPI відповів сам, наш код не викликався

──► GET /notes?limit=0
◄── 422 GET /notes?limit=0 · 2.3 мс   ← FastAPI відповів сам, наш код не викликався

──► GET /notes?limit=2
    ендпоінт list_notes(search='', done=None, limit=2)
◄── 200 GET /notes?limit=2 · 1.4 мс
```

Між `──►` і `◄──` для поганих запитів — порожньо: функції Дмитра навіть не викликались. «Касир» повернув бланк біля віконця.

### Що побачив Тарас у `/docs` { #result-docs }

Відкрий `http://127.0.0.1:8000/docs`. Ендпоінти тепер у двох групах — **notes** і **system**, у кожного короткий заголовок. Ось що лежить в `/openapi.json` (скорочено):

```text
info: {'title': 'Нотатки', 'description': "Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у пам'яті процесу.", 'version': '0.9.0'}

GET    /health            ['system'] Сервер працює
GET    /notes             ['notes']  Список нотаток
POST   /notes             ['notes']  Створити нотатку
GET    /notes/{note_id}   ['notes']  Одна нотатка
PATCH  /notes/{note_id}   ['notes']  Змінити нотатку
DELETE /notes/{note_id}   ['notes']  Видалити нотатку
```

Параметр `limit` у схемі:

```json
{
  "name": "limit",
  "in": "query",
  "required": false,
  "schema": {"type": "integer", "maximum": 100, "minimum": 1, "default": 10,
             "description": "скільки нотаток віддати (1–100)", "title": "Limit"},
  "description": "скільки нотаток віддати (1–100)"
}
```

Модель `NoteCreate`:

```json
{"properties": {"title": {"type": "string", "maxLength": 100, "minLength": 1, "title": "Title",
                          "description": "текст нотатки", "examples": ["Купити хліб"]},
                "done": {"type": "boolean", "title": "Done", "description": "чи виконано", "default": false}},
 "type": "object", "required": ["title"], "title": "NoteCreate", "description": "Вхід для POST."}
```

Рядок `ge=1, le=100` в коді Дмитра став `"minimum": 1, "maximum": 100` у документації Тараса. Одне джерело правди: правило змінилось у коді — змінилось і в `/docs`.

??? question "Подумай: правило `Field(min_length=1)` є і в `NoteCreate`, і в `NoteUpdate`. Що буде, якщо надіслати `PATCH /notes/1` з тілом `{}`?"
    `200`, нотатка не зміниться. У `NoteUpdate` поле `title` необов'язкове (`Field(None, ...)`). Правило `min_length=1` перевіряється лише тоді, коли поле **прийшло**. Немає поля — нема що перевіряти. А от `{"title": ""}` — `422 string_too_short`.

## Правило { #rule }

> **Тип каже «що це», правило — «яким воно має бути».** Правила пиши поруч з полем чи параметром — `Field(...)` для моделей, `Annotated[тип, Query(...)] = за_замовчуванням` для рядка запиту. Тоді FastAPI перевіряє їх до твого коду, а `/docs` показує їх клієнту. Ендпоінтам — `summary` і `tags`, застосунку — `title` і `description`.

## Як це в Django { #django }

| Що | Django | FastAPI |
|---|---|---|
| правило для поля | `forms.CharField(min_length=1, max_length=100)` у формі або `serializers.CharField(max_length=100)` у DRF | `Field(min_length=1, max_length=100)` у моделі Pydantic |
| довжина в базі | `models.CharField(max_length=100)` — колонка `VARCHAR(100)` | у цьому розділі бази ще немає; до неї дійдемо в [розділі 10](10_orm.md) |
| перевірити | `form.is_valid()` / `serializer.is_valid()` — **ти** викликаєш у view | FastAPI сам, до виклику функції |
| параметри `?limit=` | `int(request.GET.get("limit", 10))` + свої перевірки | `Annotated[int, Query(ge=1, le=100)] = 10` |
| помилка | форма з `form.errors`, DRF — `400 {"title": ["..."]}` | `422 {"detail": [{"loc": [...], "type": ..., "msg": ...}]}` |
| документація API | DRF + `drf-spectacular`, описи — через `@extend_schema` | `/docs` з типів і `Field`/`Query` автоматично |

Ідея та сама, що в Django-формах: правило живе біля поля. Різниця — у тому, **хто** запускає перевірку. У Django ти пишеш `if form.is_valid():` у view. У FastAPI перевірка — частина виклику функції: якщо ти в тілі функції, дані вже правильні. Як це влаштовано в Django — [форми](https://nikoriak.dev/notes_chat_app/04_forms_and_validation/django_forms_full/) і [серіалізатори DRF](https://nikoriak.dev/notes_chat_app/06_application_architecture/django_serializers_full/) в Django-книзі.

## Порівняння з попереднім кроком { #diff }

```bash
git diff --no-index examples/notes_api/api_08_crud/main.py examples/notes_api/api_09_validation_docs/main.py
```

Що побачиш у диффі:

- імпорти: `+ from typing import Annotated`, `Query`, `Field`, `field_validator`;
- `FastAPI(title=...)` → `FastAPI(title=..., description=..., version=...)`;
- `title: str` → `title: str = Field(min_length=1, max_length=100, ...)`;
- `NoteUpdate`: + валідатор `not_null`;
- `limit: int = 10` → `limit: Annotated[int, Query(ge=1, le=100, ...)] = 10`;
- у кожному декораторі: `+ tags=[...], summary="..."`;
- новий ендпоінт `GET /health`;
- тіла функцій — без змін.

## Перевір себе { #check }

??? question "1. `GET /notes?limit=abc` і `GET /notes?limit=0` — обидва `422`. Чим відрізняються їхні `type`?"
    `limit=abc` — `int_parsing`: це взагалі не число, тип не підходить. `limit=0` — `greater_than_equal`: число є, але порушує правило `ge=1`. Спершу перевіряється тип, потім правила.

??? question "2. Дмитро хоче, щоб пошук був не коротшим за 2 символи, якщо його передали. Що дописати?"
    `search: Annotated[str, Query(min_length=2, max_length=50, ...)] = ""`. Хитрість: значення за замовчуванням `""` правило не перевіряє — воно не прийшло від клієнта. А `?search=a` дасть `422 string_too_short`.

??? question "3. Де в `/docs` Тарас побачить, що `title` обов'язковий, а `done` — ні?"
    У схемі `NoteCreate`: `"required": ["title"]`, а `done` має `"default": false`. В інтерфейсі `/docs` обов'язкові поля позначені червоною зірочкою `*`.

??? question "4. Чому `tags` і `summary` не впливають на жоден запит, а все одно потрібні?"
    Вони лише для людей і програм, що читають опис API. Але без них `/docs` — список з десятків однакових на вигляд `GET`. Групи і заголовки роблять документацію інструкцією, а не переліком.

## Що далі { #next }

**Точка росту.** Правила є, документація є. Але Дмитро помічає повтор: виклик `find_note(note_id)` стоїть у трьох ендпоінтах — `get`, `patch`, `delete`. Забуде в четвертому — там замість `404` буде `500`. А правила `skip`/`limit` знадобляться ще в одному списку — копіювати? У [розділі 6](06_dependencies.md) FastAPI сам викликатиме спільний код перед ендпоінтом: **залежності**.

**Офіційна документація FastAPI:**

- [Параметри запиту та валідація рядків](https://fastapi.tiangolo.com/uk/tutorial/query-params-str-validations/) — `Annotated` і `Query(max_length=...)`; [числові правила](https://fastapi.tiangolo.com/uk/tutorial/path-params-numeric-validations/) — `ge`, `le`.
- [Тіло — поля](https://fastapi.tiangolo.com/uk/tutorial/body-fields/) — `Field` у моделях.
- [Налаштування операції шляху](https://fastapi.tiangolo.com/uk/tutorial/path-operation-configuration/) — `tags`, `summary`, опис з docstring.
- [Метадані й URL документації](https://fastapi.tiangolo.com/uk/tutorial/metadata/) — `title`, `description`, `version`.

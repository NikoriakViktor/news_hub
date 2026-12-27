---
title: "Pydantic field_validator, model_validator і computed_field"
description: "Валідатори Pydantic 2 з прикладами: field_validator before і after, model_validator для кількох полів, computed_field у відповіді і чому виникає помилка 500."
---

# Pydantic field_validator, model_validator і computed_field

**Коротко.** `@field_validator` перевіряє одне поле, `@model_validator` – кілька полів разом. Режим `before` бачить сирі дані, `after` – уже перетворені. Поганому значенню відповідай через `raise ValueError(...)` і завжди повертай результат. Обчислене поле до відповіді додає `@computed_field`.

> **Що ти винесеш з цього розділу.** Ти знатимеш чотири місця в конвеєрі перевірки Pydantic, куди можна вставити своє правило, і чим вони відрізняються. Ти побачиш на запуску, як правило «не на своєму місці» дає `500` замість `422`, мовчазний `None` у полі або пароль у тексті помилки. І ти навчишся додавати поля, які ніхто не надсилає, але які є у відповіді: `computed_field`.

## Історія: три баги за один тиждень { #problem }

Нотатки Олени стали докладнішими. Дмитро додав у модель `NoteCreate` тег, бюджет покупки, скільки вже витрачено, і дві дати: день нагадування і термін. Перевірки типів і `Field(gt=0)` уже є. Але за тиждень приходять три скарги.

1. **Понеділок.** Олена написала тег ` Кухня ` — з пробілом і великою літерою, бо так підставила клавіатура телефона. Нотатка збереглась, але у списку за тегом «кухня» її немає. Хоча тег той самий.
2. **Середа.** Нагадування «забрати посилку» прийшло на день пізніше за термін. Кожна дата окремо правильна, тож `Field` нічого не помітив.
3. **П'ятниця.** Дмитро виправив перший баг: дописав очищення тегу. Тепер застосунок Тараса, який надіслав тег числом (`2026`), отримує не `422`, а `500 Internal Server Error`. А в журналі помилок форми реєстрації з'явились паролі відкритим текстом.

`Field` перевіряє **одне поле одним простим правилом**: довжину, діапазон, шаблон. Але бувають правила складніші. Тег треба спершу очистити від пробілів. Нагадування має бути раніше за термін. А буває, що одне поле можна дізнатися лише з іншого. А деякі поля ніхто не надсилає — їх треба обчислити для відповіді.

Для цього в Pydantic 2 три інструменти, і кожен має своє місце в конвеєрі перевірки. Поставиш правило не туди — отримаєш `500` замість `422`, мовчазний `None` у полі або пароль у тексті помилки. Розгадку трьох багів отримаєш [наприкінці](#solution).

## Ідея: кухня ресторану { #idea }

Уяви кухню ресторану. Страва проходить кілька постів, і кожен пост перевіряє своє.

1. **Прийом продуктів.** Привезли ящик. У ньому може бути що завгодно: картопля, а може, цеглини. Тут продукти миють і чистять. Але спершу дивляться, **що** привезли: чистити цеглину ножем для картоплі — поганий план.
2. **Перевірка за стандартом.** «Це справді картопля, а не камінь? Вага в нормі?» Це автоматична перевірка, однакова для всіх.
3. **Кухар пробує інгредієнт.** Картопля точно картопля. Але чи свіжа? Тут перевіряють окремий продукт за правилами саме цього ресторану.
4. **Шеф дивиться на всю страву.** Кожен інгредієнт добрий. Але чи пасують вони разом? Солодкий соус до риби — ні.
5. **Ціна в меню.** Її не привозить постачальник. Її рахують для гостя, коли страву вже приготовано.

??? question "Подумай: на якому посту можна перевірити правило «десерт не дорожчий за основну страву»? А «почистити картоплю»?"
    - **«Десерт не дорожчий за основну страву»** — це правило між двома частинами. Його можна перевірити лише тоді, коли обидві вже готові й перевірені. Це пост 4, шеф.
    - **«Почистити картоплю»** — це підготовка сирого продукту. Пост 1, прийом. І спершу переконатися, що це картопля.

    У Pydantic ці п'ять постів мають свої назви. Їх ти побачиш у наступному розділі.

## Ментальна модель { #mental-model }

Ось ті самі пости, але в Pydantic. Дані проходять зліва направо:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    IN["сирі дані"] --> MB["model_validator<br>(mode='before')<br>увесь вхід, будь-що"]
    MB --> FB["field_validator<br>(mode='before')<br>сире значення поля"]
    FB --> T["тип і Field<br>(Pydantic)"]
    T --> FA["field_validator<br>(mode='after')<br>уже правильний тип"]
    FA --> MA["model_validator<br>(mode='after')<br>self з усіма полями"]
    MA --> OBJ["модель"]
    OBJ -->|"model_dump / відповідь"| CF["computed_field<br>обчислюється на виході"]

    class IN,OBJ step
    class MB,FB warning
    class T,FA,MA success
    class CF decision
```

Спершу кілька слів. **Валідатор** — це твоя функція, яку Pydantic викликає під час перевірки. Він отримує значення і або повертає його (можливо, зміненим), або кидає помилку. **Декоратор** — рядок з `@` над функцією; він каже Pydantic, коли й для чого цю функцію викликати.

| Інструмент | Отримує | Для чого |
|---|---|---|
| `@model_validator(mode="before")` | увесь вхід як є: `dict`, список, об'єкт, будь-що | перебудувати вхід: вивести поля з інших, прийняти інший формат |
| `@field_validator(..., mode="before")` | сире значення одного поля | нормалізувати перед перевіркою типу: обрізати, розбити рядок, витягти частину |
| `@field_validator(...)` (`mode="after"`) | значення вже потрібного типу | бізнес-правило для одного поля |
| `@model_validator(mode="after")` | `self` — модель з усіма перевіреними полями | правило між полями: `remind_on < due`, `spent <= budget` |
| `@computed_field` | `self` | поле лише для виводу: у `model_dump`, відповіді й схемі OpenAPI |

Колонки «before» позначено жовтим: там значення ще не перевірене, і код мусить бути готовим до будь-якого типу.

Прочитаймо таблицю разом з кухнею:

- **`model_validator(mode="before")`** — прийом усього ящика. На вході може бути словник, список, об'єкт з бази. Тут вхід перебудовують: наприклад, виводять поля з інших полів.
- **`field_validator(mode="before")`** — миття одного продукту. Отримує сире значення одного поля, ще до перевірки типу. Тут обрізають пробіли, розбивають рядки.
- **Тип і `Field`** — перевірка за стандартом. Її робить сам Pydantic.
- **`field_validator` (`mode="after"`, режим за замовчуванням)** — кухар пробує інгредієнт. Тип уже гарантований. Тут правила твого застосунку для одного поля.
- **`model_validator(mode="after")`** — шеф дивиться на всю страву. Отримує готову модель `self` з усіма перевіреними полями. Тут правила між полями.
- **`computed_field`** — ціна в меню. На вході її немає. Вона з'являється, коли модель перетворюють на словник чи JSON.

## Повний приклад { #example }

Ось модель Дмитра, вже з усіма правилами на своїх місцях. Код — [`examples/pydantic_v2/validators_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/validators_demo.py):

```python title="validators_demo.py (фрагмент)"
class NoteCreate(BaseModel):
    tag: str
    budget: Decimal = Field(gt=0)
    spent: Decimal = Field(default=Decimal(0), ge=0)
    remind_on: date
    due: date

    @field_validator("tag", mode="before")        # сире значення: може бути будь-чим
    @classmethod
    def normalize(cls, value: Any) -> Any:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("tag")                             # mode="after": уже str
    @classmethod
    def known_format(cls, value: str) -> str:
        if not value.isalnum() or len(value) < 3:
            raise ValueError("тег: щонайменше 3 літери чи цифри")
        return value

    @model_validator(mode="after")                     # усі поля вже перевірені
    def dates_and_budget(self) -> "NoteCreate":
        if self.remind_on >= self.due:
            raise ValueError("нагадування має бути раніше за термін")
        if self.spent > self.budget:
            raise ValueError("витрачено більше за бюджет")
        return self

    @computed_field                                    # не приймається на вході, з'являється на виході
    @property
    def left(self) -> Decimal:
        return self.budget - self.spent
```

Блок за блоком:

1. **Поля.** `budget` (бюджет) має бути більше нуля, `spent` (витрачено) — не менше нуля. Це прості правила, їм вистачає `Field`. `Decimal` — тип для точних дробових чисел (гроші), без похибок `float`.
2. **`normalize` (before).** Якщо прийшов рядок — обрізати пробіли (`strip`) і перевести в малі літери (`lower`). Якщо прийшло щось інше — повернути як є. Перевірку типу зробить Pydantic далі.
3. **`known_format` (after).** Тут `value` — точно `str`. Правило: лише літери й цифри (`isalnum`) і щонайменше 3 символи. Порушено — `raise ValueError(...)`.
4. **`dates_and_budget` (model after).** Тут є всі поля, тож можна порівнювати `remind_on` з `due` і `spent` з `budget`.
5. **`left` (computed_field).** Скільки грошей лишилось. Це поле ніхто не надсилає — модель рахує його сама.

`@classmethod` над `field_validator` означає, що метод отримує клас (`cls`), а не готовий об'єкт: під час перевірки поля об'єкта ще немає. А `model_validator(mode="after")` отримує вже готовий об'єкт — `self`.

Скрипт перевіряє модель на шести різних входах. Спробуй передбачити кілька результатів.

??? question "Подумай: `tag=123` (число). `normalize` бачить не рядок і повертає його без змін. Хто тоді дасть помилку і яку?"
    Сам Pydantic, на кроці перевірки типу: `string_type`. Число не перетворюється на рядок (див. [lax і strict](strict_mode.md#mental-model)). `before` лише готує значення, але тип не перевіряє.

??? question "Подумай: `remind_on > due` **і** `budget=-1` одночасно. Скільки помилок поверне Pydantic: одну чи дві?"
    Одну — про `budget`. `model_validator(mode="after")` не запускається, якщо хоч одне поле не пройшло: йому потрібні всі поля, а `budget` не готовий. Про дати клієнт дізнається лише після того, як виправить бюджет.

Вивід:

```text
--- 1. before → after → model_validator → computed_field
   правильна нотатка                        {'tag': 'кухня', 'budget': '500', 'spent': '150', 'remind_on': '2026-12-24', 'due': '2026-12-25', 'left': '350'}
   tag=123 (before пропустив не-str)        ValidationError [('string_type', ('tag',), 'Input should be a valid string')]
   tag='ab'                                 ValidationError [('value_error', ('tag',), 'Value error, тег: щонайменше 3 літери чи цифри')]
   remind_on > due                          ValidationError [('value_error', (), 'Value error, нагадування має бути раніше за термін')]
   remind_on > due і budget=-1              ValidationError [('greater_than', ('budget',), 'Input should be greater than 0')]
   left у вхідних даних                     Decimal('350')
```

Кожна помилка тут — трійка: код (`type`), шлях до поля (`loc`) і повідомлення (`msg`). Докладно про них — у розділі [`ValidationError`](validation_error.md#structure). Що видно з виводу:

- **`before` не перевіряє тип, а лише готує значення.** `123` він пропустив без змін, і далі помилку дав сам Pydantic (`string_type`). Якби `normalize` викликав `.strip()` без перевірки `isinstance`, був би `AttributeError` (див. [нижче](#mistakes-demo)).
- **`ValueError` у валідаторі стає `value_error`** з префіксом «Value error, » у повідомленні.
- **Помилка `model_validator` не має поля** в `loc` (`()`): вона стосується моделі цілком.
- **`model_validator(mode="after")` не запускається, якщо хоч одне поле не пройшло**: при `budget=-1` помилки про дати немає. Клієнт виправить бюджет і лише тоді побачить помилку про дати.
- **`computed_field` на вході ігнорується**: `left: 1` у вхідних даних нічого не змінив, результат — `350`.

## Порядок кількох валідаторів { #order }

На одному полі може бути кілька валідаторів. Скрипт оголошує на одному полі чотири: `before_1`, `before_2`, `after_1`, `after_2` — саме в такому порядку. Кожен лише друкує своє ім'я.

??? question "Подумай: у якому порядку вони надрукують свої імена?"
    ```text
    --- 2. порядок кількох валідаторів одного поля
          before_2 'x'
          before_1 'x'
          after_1 'x'
          after_2 'x'
    ```

    `before` — навпаки: останній оголошений іде першим. `after` — у порядку оголошення.

Валідатори `before` виконуються **у зворотному порядку** оголошення, `after` — у прямому. Якщо валідатори одного поля залежать один від одного, краще злити їх в один.

Чому так? Pydantic «загортає» кожен новий `before` довкола попередніх, як шари цибулі. Зовнішній шар (останній оголошений) бачить значення першим. Пам'ятати це не обов'язково — простіше не робити валідатори одного поля залежними один від одного.

## `model_validator(mode="before")`: інший формат входу { #model-before }

Іноді дані приходять зовсім не у формі словника. Наприклад, Тарас малює нотатки картками на дошці, і місце картки застосунок надсилає парою чисел `[1, 2]`, а не `{"x": 1, "y": 2}`. `model_validator(mode="before")` бачить **увесь вхід** і може перебудувати його:

```python title="validators_demo.py (фрагмент)"
class Point(BaseModel):
    x: int
    y: int

    @model_validator(mode="before")
    @classmethod
    def from_pair(cls, data: Any) -> Any:
        if isinstance(data, (list, tuple)) and len(data) == 2:   # [1, 2] → {"x": 1, "y": 2}
            return {"x": data[0], "y": data[1]}
        return data
```

??? question "Подумай: що станеться зі звичайним словником `{'x': 1, 'y': 2}`? Він не список, тож `if` не спрацює."
    Він піде далі без змін (`return data`), і Pydantic перевірить його як завжди. Обидва формати працюють:

    ```text
    --- 4. model_validator(mode='before'): вхід може бути не словником
       Point.model_validate([1, 2])             Point(x=1, y=2)
       Point.model_validate({'x': 1, 'y': 2})   Point(x=1, y=2)
    ```

На вході може бути що завгодно: словник, список, рядок з бази (`from_attributes`), `None`. Тому перша дія — перевірка типу, а все незнайоме повертається без змін, щоб помилку дав Pydantic.

## У FastAPI { #fastapi }

Тепер — ті самі валідатори в справжньому застосунку. Скрипт оголошує `POST /notes` з моделлю `NoteCreate` і реєстрацію `POST /users` з моделлю `UserCreate`. В `UserCreate` є `model_validator(mode="after")`, який перевіряє, що `password` і `password_repeat` збігаються.

??? question "Подумай: паролі не збіглися. FastAPI поверне `422` зі списком помилок. Що буде в ключі `input` цієї помилки — лише одне поле чи щось більше?"
    Усе тіло запиту, разом з обома паролями. Ось другий рядок виводу:

    ```text
    --- 5. у FastAPI
       {'tag': 'кухня', 'budget': '500', 'spent': '150', 'remind_on': '2026-12-24', 'due': '2026-12-25', 'left': '350'}
       422 {'type': 'value_error', 'loc': ['body'], 'msg': 'Value error, паролі не збігаються', 'input': {'username': 'olena', 'password': 'hunter2-secret', 'password_repeat': 'hunter3'}, 'ctx': {'error': {}}}
       OpenAPI: ['NoteCreate-Input', 'NoteCreate-Output']
       NoteCreate-Output.left: {'type': 'string', 'title': 'Left', 'readOnly': True} | required: True
       NoteCreate-Input має left: False
    ```

    `model_validator` перевіряє всю модель, тож і «значення, яке не пройшло» — це вся модель.

Розберемо вивід:

- **Помилка `model_validator` повертає в `input` усе тіло запиту** — тут обидва паролі відкритим текстом. У `field_validator` в `input` лише значення поля. Для форм з паролями — свій обробник помилок без `input` ([Формат помилок](../01_http_and_rest/errors.md#problem-details)).
- **`computed_field` розділив схему на дві**: `NoteCreate-Input` без `left` і `NoteCreate-Output`, де `left` обов'язковий і `readOnly`. У `/docs` клієнт бачить, що надсилати його не треба.
- `Decimal` у JSON — рядок (`'350'`), див. [Моделі Pydantic 2](pydantic_models.md#dump).

**OpenAPI** — це машинний опис API, з якого FastAPI будує сторінку `/docs`. `readOnly` у ньому означає «поле лише для читання: сервер його віддає, але не приймає».

## Валідатор як частина типу: `Annotated` { #annotated }

Якщо те саме правило потрібне в кількох моделях, його виносять у тип:

```python
from typing import Annotated
from pydantic import AfterValidator, BeforeValidator

Tag = Annotated[str, BeforeValidator(lambda v: v.strip().lower() if isinstance(v, str) else v),
                AfterValidator(check_tag)]

class NoteCreate(BaseModel):
    tag: Tag
```

`Tag` — це `str` з двома «прикріпленими» валідаторами. Тепер кожна модель, де є поле типу `Tag` (`NoteCreate`, `NoteUpdate`), отримує і очищення, і перевірку. Писати їх знову не треба. (`check_tag` тут — твоя функція з правилом, як `known_format` вище.)

Порядок той самий: `BeforeValidator` — до перевірки типу, `AfterValidator` — після. Так зроблено `CORS_ORIGINS` у [Помилка CORS у FastAPI: що це і як виправити](../06_middleware_cache_jobs/cors.md#settings), тільки через `field_validator`.

## Розгадка історії { #solution }

Повернімось до трьох багів Дмитра.

??? question "Подумай: куди мав поставити кожне правило Дмитро, щоб усі три баги зникли?"
    1. **Тег з пробілами** — `field_validator(mode="before")`: очистити рядок до перевірки. Перший рядок — `isinstance(value, str)`, інакше повернути як є.
    2. **Нагадування після терміну** — `model_validator(mode="after")`: правило між двома полями, коли обидва вже перевірені.
    3. **`500` і паролі в журналі.** `500` — бо в `before` він викликав `.strip()` без `isinstance`, і число дало `AttributeError` (Справа 2 нижче). Паролі — бо помилка `model_validator` у формі реєстрації кладе в `input` усе тіло. Потрібен власний обробник помилок без `input`.

    Саме так і побудовано `NoteCreate` у прикладі вище: усі три правила на своїх місцях.

## У сервері нотаток { #notes-validators }

У готовому сервері нотаток валідатор один — `not_null` у моделі `NoteUpdate` ([CRUD](../notes_tutorial/04_crud.md)). Це `field_validator` у режимі `after`, і стоїть він на трьох полях одразу: `title`, `done`, `content`. Його правило: поле можна не надсилати, але не можна надіслати `null`. Для решти правил нотаток вистачає `Field`.

## Далі, у новинах { #news-hub }

News Hub — складніший проєкт книги: він сам збирає новини з чужих сайтів, і дані там приходять у різних форматах. Тож валідатори потрібні на кожному посту. Схема показує шлях однієї новини від HTML до перевіреної моделі.

!!! tip "Інтерактивна схема"
    [Від HTML до NewsItem: перевірені новини і rejected](../interactive/parser_validation_flow.html){ target=_blank }

`NewsItem` у `models.py` ([крок 2](../tutorials/02_typing_pydantic/index.md)) використовує всі різновиди:

| Валідатор | Що робить |
|---|---|
| `@model_validator(mode="before")` `derive_from_url` | `source`, `lang` і `category` в HTML немає — бере їх з URL (`urlsplit`). Спершу `if not isinstance(data, dict) or not isinstance(data.get("url"), str): return data` |
| `@field_validator("published_time", mode="before")` | стрічка дає `"14:19"`, а атрибут `<time datetime>` — `"2024-05-08T10:30:00"`; з другого бере лише час |
| `@field_validator("url")` (after) | `url` уже `HttpUrl`, тож `url.host` є; пропускає лише дозволені сайти |
| `@field_validator("pages")` у `ScrapeRequest` (`api.py`) | сервер завантажує лише сторінки rbc.ua: захист від SSRF ([крок 8](../tutorials/08_security/index.md)) |

Зверни увагу, як кожен валідатор стоїть на своєму посту:

- `derive_from_url` — на прийомі всього ящика: він дописує у вхід поля, яких там немає. І першим ділом перевіряє, що це словник з рядком `url`.
- Валідатор `published_time` — миття продукту: перетворює два різні формати часу на один.
- Валідатор `url` — кухар: тип `HttpUrl` уже гарантований, тож можна спокійно брати `url.host`.

**SSRF** (Server-Side Request Forgery, підробка запиту від імені сервера) — атака, коли клієнт змушує сервер завантажити адресу, яку обрав зловмисник, наприклад внутрішню службу.

`computed_field` у News Hub немає: похідні поля (`source`, `lang`, `category`) обчислюються один раз на вході й зберігаються в базі, а не на кожній відповіді.

## Пастки { #mistakes-demo }

Кожна пастка тут — правило «не на своєму посту» або без потрібної деталі. Скрипт перевіряє їх запуском. Спробуй передбачити наслідок.

### Справа 1: валідатор без `return` { #trap-no-return }

Валідатор поля `title: str` перевіряє значення, але забули написати `return value`.

??? question "Подумай: яке значення буде в полі `title` після перевірки?"
    ```text
    --- 3. типові помилки
       валідатор без return                     None
    ```

    **Забули `return`** — поле `title: str` мовчки стало `None`. Без помилки й попередження. Функція в Python без `return` повертає `None`, і Pydantic чесно записує це в поле.

    **Правило:** завжди `return value`.

### Справа 2: `before` без `isinstance` { #trap-isinstance }

Валідатор `before` викликає `value.strip()` без перевірки типу. Клієнт надсилає `tag=5` — число.

??? question "Подумай: що отримає клієнт — `422` чи щось інше?"
    ```text
       before без isinstance, tag=5             AttributeError: 'int' object has no attribute 'strip'  ← не ValidationError
    ```

    **`before` без `isinstance`** — `AttributeError` не є `ValueError`, і Pydantic його не перехоплює. У FastAPI це `500`:

    ```text
    /unsafe tag=5 → 500 Internal Server Error
    ```

    Pydantic перетворює на помилку перевірки лише `ValueError`, `AssertionError` і `PydanticCustomError`. Усе інше — падіння.

    **Правило:** `isinstance` першим рядком; незнайоме — повернути як є.

### Справа 3: `assert` замість `raise` { #trap-assert }

Правило «важливість має бути додатною» записали коротко: `assert value > 0, "важливість має бути додатною"`.

??? question "Подумай: це працює? А чи працюватиме завжди?"
    Працює:

    ```text
       assert у валідаторі                      ValidationError [('assertion_error', ('priority',), 'Assertion failed, важливість має бути додатною')]
    ```

    **`assert` працює, але `python -O` прибирає всі `assert`**, і правило зникне в продакшні. Ключ `-O` (оптимізація) іноді вмикають у робочих запусках. Тоді рядка з `assert` для Python просто немає.

    **Правило:** `raise ValueError(...)`.

### Справа 4: інше поле через `info.data` { #trap-info-data }

У `field_validator` для `remind_on` хтось хоче порівняти його з `due` і бере `info.data["due"]`. `info.data` — словник уже перевірених полів. Поле `due` оголошене **нижче** за `remind_on`.

??? question "Подумай: що буде в `info.data` у валідаторі `remind_on`?"
    ```text
          info.data у валідаторі remind_on: {}
       info.data з полем, оголошеним нижче      KeyError: 'due'  ← не ValidationError
    ```

    Порожній словник. **`info.data` в `field_validator`** містить лише поля, оголошені **вище** й уже перевірені. `due` оголошено нижче за `remind_on` — `KeyError`, тобто знову `500`. Правила між полями — у `model_validator(mode="after")`, де є всі поля.

    **Правило:** `model_validator(mode="after")`.

### Справа 5: дві речі, які лише виглядають як помилки { #trap-myths }

У поясненнях з інтернету (і в згенерованих ШІ відповідях) часто пишуть, що без `@classmethod` чи без `@property` «нічого не працюватиме». Pydantic 2.14 насправді їх прощає:

??? question "Подумай: що станеться, якщо забути `@classmethod` над `@field_validator` або `@property` під `@computed_field`?"
    - **`@field_validator` без `@classmethod`** працює: Pydantic сам робить метод класовим. `@classmethod` пишуть заради mypy й читача.
    - **`@computed_field` без `@property`** теж працює в рантаймі. Але mypy бачить метод: `n: int = a.size` → «expression has type "Callable[[], int]"». Тому `@computed_field` + `@property` завжди разом.

    **Правило:** `@computed_field` + `@property`.

### Справа 6: важке обчислення в `computed_field` { #trap-heavy }

У `computed_field` хтось робить запит до бази або довгий підрахунок.

??? question "Подумай: скільки разів виконається цей запит?"
    Щоразу, коли модель перетворюють на словник чи JSON: кожен `model_dump` і кожна відповідь. `computed_field` нічого не запам'ятовує.

    **Правило:** обчислити заздалегідь або `functools.cached_property`.

### Усі пастки разом { #mistakes }

Ось ці справи — і ще дві з розділу — в одній таблиці:

| Помилка | Наслідок | Як правильно |
|---|---|---|
| валідатор без `return` | поле мовчки стає `None` | завжди `return value` |
| `before` без перевірки типу | `AttributeError`/`TypeError` → `500` | `isinstance` першим рядком; незнайоме — повернути як є |
| `info.data["інше_поле"]` | `KeyError` → `500`, якщо поле нижче або не пройшло | `model_validator(mode="after")` |
| `assert` для правил | зникає з `python -O` | `raise ValueError(...)` |
| правило між полями в `field_validator` | залежить від порядку полів | `model_validator(mode="after")` |
| `@computed_field` без `@property` | mypy вважає поле методом | `@computed_field` + `@property` |
| важкі обчислення чи запити в `computed_field` | виконуються при кожному `model_dump` і відповіді | обчислити заздалегідь або `functools.cached_property` |
| `@validator` / `@root_validator` з Pydantic 1 | `PydanticDeprecatedSince20` | `@field_validator` / `@model_validator` |

Останній рядок — про старий код. У Pydantic 1 валідатори називались `@validator` і `@root_validator`. У Pydantic 2 вони ще працюють, але з попередженням `PydanticDeprecatedSince20` («застаріло з версії 2.0»).

## Безпека { #security }

- **Помилка `model_validator` — це все тіло в `input`.** Паролі й токени підуть у відповідь `422` і в журнали, якщо їх туди пишуть як є.
- **Перевірки безпеки — в `after`.** У `before` значення ще може бути будь-якого типу, і перевірка рядка пропустить список чи число. У `after` тип гарантований: `url.host` у News Hub береться з уже розібраного `HttpUrl`, а не з рядка.
- **`500` з валідатора — теж витік і DoS-ризик.** `AttributeError` на неочікуваному типі дає трасування в журналі й необроблену помилку на кожен такий запит.
- **Повідомлення `ValueError` іде клієнту.** Не вставляй у нього внутрішні дані (`f"ключ {secret} не підходить"`).

**DoS** (Denial of Service, відмова в обслуговуванні) — атака, коли сервер змушують витрачати ресурси на погані запити, доки він не перестане відповідати добрим.

## Підсумок { #summary }

1. **У конвеєрі перевірки п'ять постів**: `model_validator(before)` → `field_validator(before)` → тип і `Field` → `field_validator(after)` → `model_validator(after)`. Плюс `computed_field` на виході.
2. **`before` готує, `after` перевіряє.** У `before` значення може бути будь-якого типу: спершу `isinstance`, незнайоме — повернути як є.
3. **Правила між полями — у `model_validator(mode="after")`**, а не через `info.data`. Він не запускається, якщо якесь поле не пройшло.
4. **Лише `ValueError`, `AssertionError` і `PydanticCustomError` стають `422`.** Будь-який інший виняток у валідаторі — `500`.
5. **Помилка `model_validator` кладе в `input` усе тіло** — разом з паролями.

## Перевір себе { #questions }

1. Чим `field_validator(mode="before")` відрізняється від `mode="after"` за тим, що він отримує?
2. Де писати правило «`remind_on` раніше за `due`» і чому не в `field_validator`?
3. Що станеться з полем, якщо валідатор не повернув значення?
4. Чому `AttributeError` у валідаторі дає `500`, а `ValueError` — `422`?
5. Чи прийме модель поле `left` з вхідних даних? Що побачить клієнт у схемі OpenAPI?
6. У якому порядку виконаються два `before` і два `after` валідатори одного поля?
7. Чому помилка `model_validator` у формі реєстрації небезпечна?

??? success "Відповіді"

    1. `before` — сире значення будь-якого типу; `after` — значення вже потрібного типу, після `Field`.
    2. У `model_validator(mode="after")`: там усі поля перевірені. У `field_validator` `info.data` має лише поля, оголошені вище.
    3. Стане `None` без жодної помилки.
    4. Pydantic перетворює на помилку перевірки лише `ValueError`, `AssertionError` і `PydanticCustomError`; решта винятків — падіння.
    5. Ні, ігнорує. У схемі дві моделі: `-Input` без поля і `-Output`, де воно `readOnly`.
    6. `before` — у зворотному порядку оголошення, `after` — у прямому.
    7. `input` помилки містить усе тіло, разом з паролями.

## Довідка { #reference }

Копії таблиць з розділу для швидкого пошуку.

### Інструменти { #reference-tools }

| Інструмент | Отримує | Для чого |
|---|---|---|
| `@model_validator(mode="before")` | увесь вхід як є: `dict`, список, об'єкт, будь-що | перебудувати вхід: вивести поля з інших, прийняти інший формат |
| `@field_validator(..., mode="before")` | сире значення одного поля | нормалізувати перед перевіркою типу: обрізати, розбити рядок, витягти частину |
| `@field_validator(...)` (`mode="after"`) | значення вже потрібного типу | бізнес-правило для одного поля |
| `@model_validator(mode="after")` | `self` — модель з усіма перевіреними полями | правило між полями: `remind_on < due`, `spent <= budget` |
| `@computed_field` | `self` | поле лише для виводу: у `model_dump`, відповіді й схемі OpenAPI |

### Що стає помилкою перевірки { #reference-exceptions }

| Виняток у валідаторі | Результат | `type` |
|---|---|---|
| `ValueError` | `ValidationError` → у FastAPI `422` | `value_error` |
| `AssertionError` (`assert`) | `ValidationError` → `422`, але зникає з `python -O` | `assertion_error` |
| `PydanticCustomError` | `ValidationError` → `422` | твій власний |
| будь-який інший (`AttributeError`, `KeyError`, `TypeError`…) | падіння → у FastAPI `500` | — |

### Типові помилки { #reference-mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| валідатор без `return` | поле мовчки стає `None` | завжди `return value` |
| `before` без перевірки типу | `AttributeError`/`TypeError` → `500` | `isinstance` першим рядком; незнайоме — повернути як є |
| `info.data["інше_поле"]` | `KeyError` → `500`, якщо поле нижче або не пройшло | `model_validator(mode="after")` |
| `assert` для правил | зникає з `python -O` | `raise ValueError(...)` |
| правило між полями в `field_validator` | залежить від порядку полів | `model_validator(mode="after")` |
| `@computed_field` без `@property` | mypy вважає поле методом | `@computed_field` + `@property` |
| важкі обчислення чи запити в `computed_field` | виконуються при кожному `model_dump` і відповіді | обчислити заздалегідь або `functools.cached_property` |
| `@validator` / `@root_validator` з Pydantic 1 | `PydanticDeprecatedSince20` | `@field_validator` / `@model_validator` |

Вивід `validators_demo.py` перевірено 2026-12-24 на Pydantic 2.14.4 і FastAPI 0.168.4: він збігається з наведеним у розділі.

## Що далі { #next }

Валідатори пишеш ти. Але для багатьох поширених правил уже є готові типи: адреса сайту, email, дата з часовим поясом. Про них — [Pydantic HttpUrl, EmailStr і datetime: як перевіряти](special_types.md).

**Джерела:** Pydantic — [Validators](https://docs.pydantic.dev/latest/concepts/validators/) (розділи «Field validators», «Model validators», «Ordering of validators», «Raising validation errors»), [Fields — The computed_field decorator](https://docs.pydantic.dev/latest/concepts/fields/#the-computed_field-decorator), [JSON Schema — mode](https://docs.pydantic.dev/latest/concepts/json_schema/); FastAPI — [Separate Input and Output Schemas](https://fastapi.tiangolo.com/how-to/separate-openapi-schemas/).

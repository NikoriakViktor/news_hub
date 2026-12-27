---
title: "Pydantic BaseModel: Field, model_validate і model_dump"
description: "Що таке Pydantic BaseModel і як ним користуватися: Field, model_validate, model_dump, exclude_unset для PATCH, from_attributes і зміни після Pydantic 1."
---

# Pydantic BaseModel: Field, model_validate і model_dump

**Коротко.** Модель Pydantic – це клас від `BaseModel`, поля якого мають типи. `Model.model_validate(data)` перевіряє вхідні дані й створює об'єкт, а `model.model_dump()` повертає словник. Для JSON бери `model_dump(mode="json")`, а для `PATCH` – `model_dump(exclude_unset=True)`.

> **Що ти винесеш з цього розділу.** Ти знатимеш обидва напрямки роботи моделі: як вона **перевіряє** дані на вході (`model_validate`) і як **віддає** їх на виході (`model_dump`). Ти побачиш на запусках, чому `PATCH` затирає поля, чому `json.dumps` падає на моделі і як не віддати клієнту хеш пароля. А якщо в тебе є код на Pydantic 1, ти знатимеш, що в ньому зламається мовчки.

## Спершу — простий Python { #plain-python }

Дмитро пише сервер нотаток. Дані ззовні для нього — словник: його дав JSON запиту з застосунку Тараса чи вебформа, з якої пише Олена. Перевіримо нотатку без жодної бібліотеки. У неї три поля: назва, термін і позначка «зроблено»:

```python title="plain_note.py"
from datetime import date


def check_note(raw: dict) -> dict:
    """Перевірка нотатки руками: кожне правило — свій if."""
    title = raw.get("title")
    if not isinstance(title, str):
        raise ValueError("title: має бути рядком")
    title = title.strip()
    if not 1 <= len(title) <= 100:
        raise ValueError("title: від 1 до 100 символів")
    due = raw.get("due")
    try:
        due = date.fromisoformat(due)    # з JSON дата прийде текстом
    except (TypeError, ValueError):
        raise ValueError("due: має бути дата РРРР-ММ-ДД") from None
    done = raw.get("done", False)
    if done in ("true", "1"):            # з форми чи рядка запиту прийде текст
        done = True
    elif done in ("false", "0"):
        done = False
    if not isinstance(done, bool):
        raise ValueError("done: має бути true/false")
    return {"title": title, "due": due, "done": done}
```

```text
{"title": "  Купити молоко  ", "due": "2026-12-25", "done": "true"}
  -> {'title': 'Купити молоко', 'due': datetime.date(2026, 12, 25), 'done': True}
{"title": "", "due": "завтра"}
  -> помилка: title: від 1 до 100 символів
```

Понад двадцять рядків на три поля. І вже видно, що болить:

- **помилки по одній**: у другому прикладі зіпсовані і `title`, і `due`, а клієнт дізнався лише про `title`;
- **результат — знову словник**: редактор не підкаже `note.title`, а друкарську помилку `note["titel"]` побачиш лише під час роботи;
- **перетворення руками**: `"true"` → `True`, текст → дата, обрізати пробіли — кожне таке правило треба згадати і написати;
- **правила розкидані** по `if`: щоб дізнатися, якою має бути нотатка, треба прочитати весь код.

## Як це вирішує Pydantic { #pydantic-solution }

Ті самі правила — оголошенням класу:

```python title="pyd_note.py"
from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class NoteCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)   # обрізати пробіли

    title: str = Field(min_length=1, max_length=100)        # рядок, від 1 до 100 символів
    due: date                                               # справжня дата
    done: bool = False                                      # "true" → True сам
```

```text
{"title": "  Купити молоко  ", "due": "2026-12-25", "done": "true"}
  -> NoteCreate(title='Купити молоко', due=datetime.date(2026, 12, 25), done=True)
{"title": "", "due": "завтра"}
  -> 2 помилки: [('title', 'String should have at least 1 character'),
                 ('due', 'Input should be a valid date or datetime, invalid character in year')]
```

| Простий Python | Pydantic |
|---|---|
| кожне правило — свій `if` | правило — тип і `Field(...)` у полі класу |
| перша помилка зупиняє перевірку | **усі** помилки разом, кожна з місцем (`loc`) |
| результат — словник | результат — об'єкт `NoteCreate` з підказками редактора |
| перетворення (`"true"` → `True`, пробіли) пишеш сам | робить модель за типом і `ConfigDict` |
| щоб зрозуміти правила, читай увесь код | правила видно в одному класі |

Модель **перевіряє** дані на вході (`model_validate`) і **віддає** їх на виході (`model_dump`). Обидва напрямки — далі в цьому розділі. А FastAPI потім лише викликає цю саму модель для тіла кожного запиту — [тіло запиту і валідація](../03_fastapi_core/request_body.md#plain-python).

## Історія: оновлення, яке зіпсувало нотатку { #story }

У Дмитра є ендпоінт `PATCH /notes/{note_id}`: він має змінити **лише** ті поля, які надіслав клієнт. Модель тіла проста — жодне поле не обов'язкове:

```python
class NoteUpdate(BaseModel):
    title: str | None = Field(None, min_length=1)
    content: str | None = None
    done: bool = False
```

Олена відмітила нотатку «Купити молоко» зробленою, а потім дописала в неї «2,5 %». Застосунок Тараса надіслав `{"content": "2,5 %"}`. Текст змінився. Але назва нотатки стала `null`, а сама нотатка раптом знову «не зроблена».

Дмитро читає код і бачить: він записує в базу `patch.model_dump()`. Він міняє його на `model_dump(exclude_none=True)` — «не записувати `None`». Назва більше не зникає. Але позначка «зроблено» й далі злітає після кожної зміни тексту: `done: False` записується, хоча його ніхто не надсилав.

Тоді Дмитро пробує `model_dump(exclude_defaults=True)` — «не записувати значення за замовчуванням». Зміна тексту тепер чиста. Зате Олена більше не може зняти позначку «зроблено»: тіло `{"done": false}` просто нічого не змінює.

До того ж Дмитро хоче покласти готову модель у кеш Redis через `json.dumps(model.model_dump())` і отримує `TypeError`.

Три проблеми — і всі про те, як модель **віддає** дані. Розгадку отримаєш [наприкінці](#solution), і до неї ти дійдеш сам.

## Крок 1. Ідея: приймальня і пакувальня { #idea }

Уяви пункт прийому посилок.

- **Приймальня.** Тобі приносять коробку з написом «книга, до 2 кг». Працівник відкриває, зважує, перевіряє. Якщо всередині цегла — посилку не приймають і кажуть, що саме не так. Якщо все добре — посилка тепер «перевірена», і далі з нею працюють спокійно.
- **Пакувальня.** Перевірену посилку треба кудись відправити. Для сусіднього відділу її можна віддати як є. Для авіапошти — переупакувати за суворими правилами: лише дозволені матеріали. А в накладну вписують лише ті речі, які справді є в посилці.

Модель Pydantic — це обидві кімнати. Приймальня — перевірка на вході. Пакувальня — перетворення на виході.

??? question "Подумай: на виході ти хочеш віддати «лише те, що клієнт надіслав у `PATCH`». Яку інформацію модель мусить для цього пам'ятати з приймальні?"
    Не лише значення полів, а й **які поля прийшли**. Значення `None` у полі може означати дві різні речі: «клієнт надіслав `null`» або «клієнт це поле не надсилав, і спрацювало значення за замовчуванням». Pydantic справді це пам'ятає — побачиш у [кроці 6](#exclude-unset).

## Крок 2. Ментальна модель: два напрямки { #mental-model }

Дані приходять ззовні як словники й рядки: JSON запиту, рядок з бази, відповідь LLM, файл знімка. Код далі хоче працювати з об'єктами, у яких поля мають обіцяні типи й обмеження. Модель Pydantic — це місце, де одне перетворюється на інше: **перевірка на вході** (`model_validate`) і **перетворення на виході** (`model_dump`). Обидва напрямки мають параметри, від яких залежить, чи потрапить `null` у базу, чи піде хеш пароля клієнту і чи впаде `json.dumps`. Окремо — ті, хто переходить з Pydantic 1: частина старого коду працює з попередженням, а частина поводиться інакше без жодного попередження.

Ось обидва напрямки на одній схемі:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;

    IN["dict, JSON, об'єкт з атрибутами"] -->|"model_validate<br>model_validate_json"| M["модель:<br>типи + обмеження Field"]
    IN -->|"не пройшло"| E["ValidationError"]
    M -->|"model_dump()"| PY["dict з об'єктами Python:<br>datetime, UUID, Decimal"]
    M -->|"model_dump(mode='json')"| JS["dict лише з типами JSON"]
    M -->|"model_dump_json()"| STR["рядок JSON"]

    class IN step
    class M,PY,JS,STR success
    class E error
```

Прочитаймо схему зліва направо:

- **Вхід.** `model_validate` приймає словник або об'єкт з атрибутами. `model_validate_json` приймає рядок JSON і розбирає його сам. Якщо дані не підходять, виникає `ValidationError` — виняток (помилка Python), у якому перелічено **всі** проблеми.
- **Модель.** Об'єкт, у якого поля мають обіцяні типи й обмеження з `Field`.
- **Вихід.** Три способи віддати дані. `model_dump()` — словник з об'єктами Python. `model_dump(mode="json")` — словник лише з тим, що є в JSON. `model_dump_json()` — одразу готовий рядок JSON.

Якщо ти бачив Pydantic 1, назви там були інші. Ось повна відповідність:

| Задача | Pydantic 2 | Pydantic 1 |
|---|---|---|
| перевірити словник | `Model.model_validate(data)` | `Model.parse_obj(data)` |
| перевірити рядок JSON | `Model.model_validate_json(text)` | `Model.parse_raw(text)` |
| перевірити об'єкт з атрибутами (ORM) | `model_validate(obj)` + `ConfigDict(from_attributes=True)` | `from_orm(obj)` + `Config.orm_mode` |
| у словник | `model_dump()` | `.dict()` |
| у рядок JSON | `model_dump_json()` | `.json()` |
| копія зі змінами | `model_copy(update=...)` | `.copy(update=...)` |
| JSON Schema | `Model.model_json_schema()` | `Model.schema()` |
| налаштування | `model_config = ConfigDict(...)` | `class Config:` |
| валідатор поля / моделі | `@field_validator` / `@model_validator` | `@validator` / `@root_validator` |
| перевірити не-модель (`list[X]`, `TypedDict`) | `TypeAdapter(list[X]).validate_python(...)` | `parse_obj_as(list[X], ...)` |

Кілька термінів з таблиці:

- **ORM** (object-relational mapping) — бібліотека, яка показує рядки бази як об'єкти Python. У сервері нотаток це SQLAlchemy.
- **JSON Schema** — стандартний машинний опис того, яким має бути JSON. FastAPI будує з нього `/docs`.
- **Валідатор** — твоя власна функція перевірки поля чи всієї моделі. Докладно — у розділі [Валідатори](validators.md).
- **`TypeAdapter`** — «модель без моделі»: перевіряє будь-який тип, наприклад `list[X]`, без окремого класу.

Усі методи Pydantic 2 починаються з `model_`. Так вони не конфліктують з твоїми полями: поле `json` чи `copy` у моделі — не проблема.

## Крок 3. `Field`: обмеження { #field }

Почнемо з приймальні. `Field(...)` додає до поля обмеження: найменшу довжину, межі числа, шаблон. Приклад — [`examples/pydantic_v2/models_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/models_demo.py):

```python title="models_demo.py (фрагмент)"
class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    budget: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    color: str = Field(pattern=r"^#[0-9a-f]{6}$")
    tags: list[str] = Field(default_factory=list, max_length=5)
```

Крім назви, тут три нові поля — щоб побачити обмеження для різних типів. Прочитаймо їх:

- `title` — рядок від 1 до 100 символів.
- `budget` — скільки грошей треба на справу з нотатки. `Decimal` (точне десяткове число, без похибок `float`), більше нуля (`gt` — greater than), щонайбільше 10 цифр, з них 2 після коми.
- `color` — колір картки за **регулярним виразом** (шаблоном рядка): `#` і шість шістнадцяткових цифр, наприклад `#ffcc00`.
- `tags` — список не довший за 5 елементів. `default_factory=list` створює новий порожній список для кожного об'єкта.

Скрипт надсилає в модель погані дані у **всіх чотирьох** полях одразу: `{"title": "", "budget": -10, "color": "червоний", "tags": ["a"] * 6}`.

??? question "Подумай: Pydantic зупиниться на першій помилці чи покаже всі чотири? І що буде в `input` для бюджету — `-10` чи `-10.0`?"
    Усі чотири. Кожен рядок — тип помилки, шлях до поля і значення, яке прийшло:

    ```text
    --- 1. Field: обмеження
       ('string_too_short', ('title',), '')
       ('greater_than', ('budget',), -10)
       ('string_pattern_mismatch', ('color',), 'червоний')
       ('too_long', ('tags',), ['a', 'a', 'a', 'a', 'a', 'a'])
    ```

Помилки зібрано всі одразу, а не до першої: клієнт виправляє запит за один раз. `input` — значення, яке надіслав клієнт, без змін (`-10`, а не `-10.0`).

Ось усі параметри `Field`, які трапляються найчастіше:

| Для чого | Параметри `Field` |
|---|---|
| числа | `gt`, `ge`, `lt`, `le`, `multiple_of`; для `Decimal` — `max_digits`, `decimal_places` |
| рядки | `min_length`, `max_length`, `pattern` |
| списки, множини | `min_length`, `max_length` — кількість елементів |
| значення за замовчуванням | `default`, `default_factory` (для `list`, `dict` і всього змінюваного) |
| імена в JSON | `alias`, `validation_alias`, `serialization_alias` |
| документація | `description`, `examples`, `title` — потрапляють у `/docs` |
| вивід | `exclude=True` — ніколи не потрапляє в `model_dump` |

Розшифруймо скорочення. `gt` — більше (greater than), `ge` — більше або дорівнює, `lt` — менше, `le` — менше або дорівнює, `multiple_of` — кратне. **Аліас** (alias) — інше ім'я поля в JSON: наприклад, у Python `published_at`, а в JSON `publishedAt`. `validation_alias` діє лише на вході, `serialization_alias` — лише на виході.

## Крок 4. `model_dump`: `mode="python"` і `mode="json"` { #dump }

Тепер пакувальня. Нотатку з посиланням на рецепт віддають назовні. Модель `Note` має поля шести різних типів: `UUID` (унікальний ідентифікатор), `str`, `Decimal`, `datetime`, `HttpUrl` (адреса) і `set` (множина). Скрипт порівнює `model_dump()` і `model_dump(mode="json")` для кожного поля.

??? question "Подумай: що з цих шести значень можна покласти в `json.dumps` без помилки?"
    Лише `str`. Ліворуч — тип у `model_dump()`, праворуч — що дає `mode="json"`:

    ```text
    --- 2. model_dump(): mode='python' проти mode='json'
       id         UUID      → '6f1c0a2e-8f4b-4e7e-9a77-2a1f3c4d5e6f'
       title      str       → 'Купити на борщ'
       budget     Decimal   → '350.50'
       created_at datetime  → '2026-11-11T12:05:00Z'
       link       HttpUrl   → 'https://recipes.example/'
       tags       set       → ['кухня']
       json.dumps(model_dump()): Object of type UUID is not JSON serializable
       model_dump_json(): {"id":"6f1c0a2e-8f4b-4e7e-9a77-2a1f3c4d5e6f","title":"Купити на борщ","budget":" ...
    ```

    `json.dumps` упав на першому ж незнайомому типі — `UUID`. Модуль `json` знає лише рядки, числа, `True`/`False`, `None`, списки й словники.

- **`model_dump()`** (режим `python`) лишає об'єкти Python: `UUID`, `Decimal`, `datetime`, `HttpUrl`, `set`. Зручно далі в коді, але `json.dumps` на цьому падає.
- **`model_dump(mode="json")`** — лише типи JSON. `Decimal` стає **рядком** `"350.50"` (не числом, щоб не втратити точність). `datetime` з UTC — рядком ISO 8601 з `Z`. `set` — списком. `HttpUrl` — нормалізованою адресою з `/` у кінці.
- **`model_dump_json()`** — одразу рядок JSON, швидше за `json.dumps(model_dump(mode="json"))`. Так зручно класти модель у Redis.

Два терміни звідси. **ISO 8601** — міжнародний формат запису дати й часу: `2026-11-11T12:05:00Z`. Літера `Z` означає UTC — всесвітній час без зсуву. **Нормалізована адреса** — адреса, зведена до одного стандартного вигляду. Докладно — у розділі [URL, email і дати](special_types.md).

FastAPI сам перетворює модель у JSON для відповіді. `mode="json"` потрібен, коли словник іде **не** у відповідь FastAPI: у Redis, черги, `JSONResponse`, файл.

## Крок 5. `model_validate` з об'єкта: `from_attributes` { #from-attributes }

Рядок з бази приходить не словником, а **об'єктом з атрибутами**: `row.id`, `row.username`. У прикладі рядок таблиці користувачів імітує простий `dataclass` `UserRow` з трьома полями: `id`, `username` і `password_hash`. Дві моделі мають лише `id` і `username`: `User` з `ConfigDict(from_attributes=True)` і `UserNoAttrs` без нього.

```python title="models_demo.py (фрагмент)"
@dataclass
class UserRow:                  # замість рядка з бази: об'єкт з атрибутами, не словник
    id: int
    username: str
    password_hash: str


class User(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
```

??? question "Подумай: що дасть `User.model_validate(row)`? А `UserNoAttrs.model_validate(row)`? І чи потрапить у результат `password_hash`?"
    ```text
    --- 3. model_validate з об'єкта
       from_attributes=True: id=1 username='olena'
       без from_attributes: model_type
    ```

    З `from_attributes` модель прочитала атрибути об'єкта. Без нього — помилка `model_type`: «я чекала словник або модель». `password_hash` у результат не потрапив: у моделі такого поля немає.

Рядок з бази (`NoteRow` і `UserRow` у сервері нотаток) — об'єкт з атрибутами, а не словник. Без `ConfigDict(from_attributes=True)` модель його не прийме. Поля, яких у моделі немає (`password_hash` в `UserRow`), не потрапляють у результат: модель відповіді — ще й фільтр.

`ConfigDict` — це налаштування моделі. Про `from_attributes` з вкладеними моделями й async-базою — у розділі [`ConfigDict`](config_dict.md#from-attributes).

## Крок 6. `exclude_unset` і `PATCH` { #exclude-unset }

`PATCH` має змінити лише ті поля, які клієнт передав. Для цього модель пам'ятає, що саме передали (`model_fields_set`):

Це та сама модель `NoteUpdate` з історії: `title` і `content` за замовчуванням `None`, `done` — `False`. Скрипт надсилає три різні тіла і для кожного друкує чотири варіанти `model_dump` і `model_fields_set` — множину полів, які справді прийшли.

- `exclude_unset=True` — відкинути поля, яких **не було** в тілі.
- `exclude_defaults=True` — відкинути поля, значення яких **дорівнює** значенню за замовчуванням.
- `exclude_none=True` — відкинути поля, значення яких **`None`**.

??? question "Подумай: тіло `{"content": "2,5 %"}`. Який з чотирьох варіантів дасть рівно `{'content': '2,5 %'}`?"
    Два — `exclude_unset` і `exclude_defaults`. `model_dump()` дав `title: None` і `done: False`, яких ніхто не надсилав. Саме це й затерло нотатку Олени. `exclude_none` лишив `done: False`.

    ```text
       тіло {"content": "2,5 %"}   model_dump()={'title': None, 'content': '2,5 %', 'done': False}
                                   exclude_unset={'content': '2,5 %'}  exclude_defaults={'content': '2,5 %'}  exclude_none={'content': '2,5 %', 'done': False}  fields_set={'content'}
    ```

??? question "Подумай: тіло `{"done": false}` — клієнт свідомо знімає позначку «зроблено». Котрий варіант збереже цю зміну?"
    Лише `exclude_unset` (і `exclude_none`, але випадково: `False` — не `None`). `exclude_defaults` відкинув `done`, бо `False` дорівнює значенню за замовчуванням. Зміна зникла.

    ```text
       тіло {"done": false}        model_dump()={'title': None, 'content': None, 'done': False}
                                   exclude_unset={'done': False}  exclude_defaults={}  exclude_none={'done': False}  fields_set={'done'}
    ```

??? question "Подумай: а тіло `{"title": null}`? Поле передали, але значення — `null`."
    `exclude_unset` пропустив `None`: поле ж передали.

    ```text
       тіло {"title": null}        model_dump()={'title': None, 'content': None, 'done': False}
                                   exclude_unset={'title': None}  exclude_defaults={}  exclude_none={'done': False}  fields_set={'title'}
    ```

    Тепер у базу піде `title = None`. Що з цим робити — нижче.

Ось увесь вивід разом:

```text
--- 4. exclude_unset, exclude_defaults, exclude_none
   тіло {"content": "2,5 %"}   model_dump()={'title': None, 'content': '2,5 %', 'done': False}
                               exclude_unset={'content': '2,5 %'}  exclude_defaults={'content': '2,5 %'}  exclude_none={'content': '2,5 %', 'done': False}  fields_set={'content'}
   тіло {"title": null}        model_dump()={'title': None, 'content': None, 'done': False}
                               exclude_unset={'title': None}  exclude_defaults={}  exclude_none={'done': False}  fields_set={'title'}
   тіло {"done": false}        model_dump()={'title': None, 'content': None, 'done': False}
                               exclude_unset={'done': False}  exclude_defaults={}  exclude_none={'done': False}  fields_set={'done'}
```

І таблиця, яка зводить усі чотири варіанти:

| Параметр | Що відкидає | Для `PATCH` |
|---|---|---|
| нічого | — | **ні**: `title: None` і `done: False` перезапишуть те, що в базі |
| `exclude_unset=True` | поля, яких не було в тілі | **так** — єдиний правильний |
| `exclude_defaults=True` | поля зі значенням, що дорівнює значенню за замовчуванням | ні: `{"done": false}` — свідома зміна, а вона зникла |
| `exclude_none=True` | поля зі значенням `None` | ні: лишився `done: False`, якого ніхто не передавав |

**Явний `null` — пастка `exclude_unset`.** Тіло `{"title": null}` дало `{'title': None}`: поле передали, отже воно «set». Якщо колонка в базі `NOT NULL` чи модель відповіді вимагає рядок, буде `500`, а не `422`. Тип `str | None = None` тут означає «можна не передавати», але дозволяє й `null`. Заборонити `null`, зберігши необов'язковість, можна валідатором:

```python title="models_demo.py (фрагмент)"
class NoteUpdateSafe(BaseModel):
    title: str | None = Field(None, min_length=1)
    content: str | None = None

    @field_validator("title", "content")
    @classmethod
    def not_null(cls, value: str | None) -> str:
        if value is None:                 # валідатор не бачить значення за замовчуванням — лише передане
            raise ValueError("поле можна не передавати, але не можна передати null")
        return value
```

Прочитаймо валідатор:

- `@field_validator("title", "content")` — «запускай цю функцію для полів `title` і `content`».
- `@classmethod` — валідатор належить класу, а не окремому об'єкту: об'єкта ще немає, його саме перевіряють.
- Якщо прийшло `None`, валідатор кидає `ValueError`. Pydantic перетворює його на помилку перевірки з типом `value_error`.

??? question "Подумай: порожнє тіло `{}`. Поле `title` має значення за замовчуванням `None`. Чи не впаде валідатор і на ньому?"
    Не впаде:

    ```text
    --- 4b. явний null у PATCH
       без тіла: {}
       {'title': None}: [('value_error', ('title',), None)] Value error, поле можна не передавати, але не можна передати null
    ```

Валідатор поля не запускається для значення за замовчуванням (`validate_default=False`), тому порожнє тіло проходить, а явний `null` — ні.

## Крок 7. Що віддає `model_dump`: підкласи й `exclude` { #output }

Ще два питання пакувальні: що буде, коли в поле поклали «більший» об'єкт, і як сховати поле назавжди.

У прикладі `Admin` — підклас `User` з додатковим полем `password_hash`. Модель `NoteWithOwner` — нотатка разом з власником — має два поля: `owner: User` і `any_owner: SerializeAsAny[User]`. В обидва кладуть того самого `Admin`.

??? question "Подумай: поле оголошене як `User`, а в нього поклали `Admin` з `password_hash`. Чи піде хеш у `model_dump()`?"
    У звичайному полі — ні. У `SerializeAsAny` — так:

    ```text
    --- 5. підклас у полі базового типу
       {'owner': {'id': 1, 'username': 'dmytro'}, 'any_owner': {'id': 1, 'username': 'dmytro', 'password_hash': '$argon2id$...'}}
    --- 6. Field(exclude=True)
       {'username': 'olena'}
    ```

    Другий блок — модель `Account` з `password_hash: str = Field(exclude=True)`. Поле є в моделі, але у вивід не потрапило.

- **Поле типу `User`, у яке поклали `Admin`**, віддає лише поля `User`. Pydantic 1 віддавав усі поля підкласу, разом з `password_hash`. Стару поведінку повертає `SerializeAsAny[User]` — і разом з нею витік.
- **`Field(exclude=True)`** — поле є в моделі, але ніколи не потрапляє у вивід. Надійніше — окрема модель відповіді без цього поля, як `User` у сервері нотаток: у ній лише `id` і `username`.

## Розгадка історії { #solution }

Повернімось до Дмитра.

??? question "Подумай: як Дмитрові записати в базу лише те, що надіслав застосунок, і нічого не втратити?"
    - **`model_dump(exclude_unset=True)`.** Він відкидає лише ті поля, яких не було в тілі. `{"content": "2,5 %"}` дасть рівно `{'content': '2,5 %'}`, а `{"done": false}` — рівно `{'done': False}`.
    - `exclude_none` не підходить: він лишає `done: False`, якого ніхто не надсилав. `exclude_defaults` не підходить: він губить свідоме `{"done": false}`.
    - **Валідатор `not_null`** закриває останню щілину: явний `{"title": null}` дає `422` ще на вході, а не `500` у базі.
    - **Для Redis** — `model_dump_json()` або `model_dump(mode="json")`. Тоді `UUID`, `datetime` і `Decimal` стануть рядками, і `json.dumps` не знадобиться.

У готовому сервері нотаток саме так: `update_note` передає в сховище `changes.model_dump(exclude_unset=True)`, а валідатор `not_null` забороняє явний `null` ([CRUD](../notes_tutorial/04_crud.md)).

## Крок 8. Міграція з Pydantic 1 { #migration }

Багато коду в інтернеті й у старих проєктах написано на Pydantic 1. Що з ним станеться на Pydantic 2? [`examples/pydantic_v2/migration_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/migration_demo.py) — той самий код, запущений на Pydantic 1.10 і 2.14:

Спершу — вивід на Pydantic 1. Це «як було»:

```text
=== Pydantic 1.10.27
--- перетворення типів
   title=123 (int → str)                   '123'
   priority='5' (str → int)                5
   priority=1.5 (float → int)              1
   priority=True (bool → int)              1
   Optional[str] без content               Note(title='a', priority=1, content=None)
--- старі методи
   .dict()                                 {'title': 'a', 'priority': 1, 'content': None}
   .json()                                 '{"title": "a", "priority": 1, "content": null}'
   .parse_obj({...})                       Note(title='a', priority=1, content=None)
   .copy(update=...)                       2
   .schema()['required']                   ['title', 'priority']
--- class Config: orm_mode
   Config.orm_mode + from_orm()            Out(title='a')
--- @validator
   @validator                              'a'
--- підклас у полі базового типу
   NoteWithOwner(owner=Admin(...)).dict()  {'owner': {'username': 'o', 'password_hash': 'h'}}
```

Pydantic 1 був дуже поступливим: число `123` ставало рядком, `1.5` мовчки обрізалось до `1`, а `Optional[str]` без значення ставав необов'язковим.

??? question "Подумай: які з цих рядків на Pydantic 2 дадуть інший результат? Спробуй вгадати хоча б три."
    ```text
    === Pydantic 2.14.4
    --- перетворення типів
       title=123 (int → str)                   ValidationError: string_type
       priority='5' (str → int)                5
       priority=1.5 (float → int)              ValidationError: int_from_float
       priority=True (bool → int)              1
       Optional[str] без content               ValidationError: missing
    --- старі методи
       .dict()                                 {'title': 'a', 'priority': 1, 'content': None}  ⚠ PydanticDeprecatedSince20
       .json()                                 '{"title":"a","priority":1,"content":null}'  ⚠ PydanticDeprecatedSince20
       .parse_obj({...})                       Note(title='a', priority=1, content=None)  ⚠ PydanticDeprecatedSince20
       .copy(update=...)                       2  ⚠ PydanticDeprecatedSince20
       .schema()['required']                   ['title', 'priority', 'content']  ⚠ PydanticDeprecatedSince20
       .model_dump()                           {'title': 'a', 'priority': 1, 'content': None}
       .model_copy(update=...)                 '2'
    --- class Config: orm_mode
       Config.orm_mode + from_orm()            PydanticUserError: You must set the config attribute `from_attributes=True` to use from_or  ⚠ PydanticDeprecatedSince20
    --- @validator
       @validator                              'a'  ⚠ PydanticDeprecatedSince20
    --- підклас у полі базового типу
       NoteWithOwner(owner=Admin(...)).dict()  {'owner': {'username': 'o'}}  ⚠ PydanticDeprecatedSince20
    ```

    Позначка `⚠ PydanticDeprecatedSince20` означає «працює, але застаріло з версії 2.0».

Три групи змін:

1. **Працює, але з попередженням** — старі методи `.dict()`, `.json()`, `.parse_obj()`, `.copy()`, `.schema()`, `@validator`. Попередження `PydanticDeprecatedSince20`, видалення обіцяно в Pydantic 3. Заміна — механічна, за таблицею вище.
2. **Змінилося мовчки** — без попередження, лише інший результат:
    - **`int` більше не стає рядком** (`string_type`), а `1.5` не обрізається до `1` (`int_from_float`). Рядок `"5"` у ціле й `True` в `1` Pydantic 2 і далі перетворює (докладніше — [Pydantic strict mode: чому рядок стає числом і як вимкнути](strict_mode.md));
    - **`Optional[str]` без значення за замовчуванням тепер обов'язкове.** У Pydantic 1 `Optional` сам додавав `= None`;
    - **підклас віддає лише поля оголошеного типу**;
    - **`model_copy(update=...)` не перевіряє значення**: поле `priority: int` отримало рядок `'2'`. `.copy` у Pydantic 1 теж не перевіряв, але від `model_*` цього легко чекати. Для перевірки — `Model.model_validate({**old.model_dump(), **changes})`.
3. **Ламається з оманливим повідомленням** — `class Config: orm_mode = True`. Pydantic 2 попереджає «'orm_mode' has been renamed to 'from_attributes'», але сам не перейменовує: у `model_config` лишається `{'orm_mode': True}`, і `from_orm` / `model_validate` з об'єкта падає. Треба писати `model_config = ConfigDict(from_attributes=True)`.

Друга група — найнебезпечніша. Тести, які перевіряють лише «нема винятку», її не помітять. Після міграції варто прогнати тести з даними на межі: числа рядком, дробові числа в цілих полях, пропущені `Optional`-поля.

## У сервері нотаток { #notes-models }

Прийоми з розділу мають своє місце в готовому сервері нотаток:

| Що | Де |
|---|---|
| `Field(min_length=1, max_length=100)` на назві | `NoteCreate` у `schemas.py` ([правила і `/docs`](../notes_tutorial/05_rules_docs.md)) |
| `model_dump(exclude_unset=True)` для `PATCH`, валідатор `not_null` | `update_note`, модель `NoteUpdate` ([CRUD](../notes_tutorial/04_crud.md)) |
| `model_validate` з рядка бази, `from_attributes=True` | `Note` з `NoteRow`, `User` з `UserRow` ([ORM](../notes_tutorial/10_orm.md)) |
| `model_dump()` у конструктор рядка бази | `NoteRow(**data.model_dump(), owner_id=...)` у `storage.py` ([чиї нотатки](../notes_tutorial/16_owner.md)) |
| модель відповіді без `password_hash` | `User`: лише `id` і `username` ([вхід](../notes_tutorial/15_auth.md)) |

## Далі, у новинах { #news-hub }

News Hub — складніший проєкт книги: він збирає новини з чужих сайтів. Моделі там працюють так само, лише джерел даних більше — HTML, відповідь LLM, файл знімка:

| Що | Де |
|---|---|
| `Field(min_length=10, max_length=300)` на заголовку | `NewsItem` у `models.py` ([крок 2](../tutorials/02_typing_pydantic/index.md)) |
| `model_validate` з рядка бази, `from_attributes=True` | `NewsOut`, `SourceOut` в `api.py` ([крок 3](../tutorials/03_sqlalchemy_alembic/index.md)) |
| `model_dump(exclude_unset=True)` для `PATCH` | `update_news`, модель `NewsPatch` (крок 3) |
| `model_validate_json` / `model_dump_json` | аналіз LLM: відповідь моделі й кеш у Redis ([крок 7](../tutorials/07_llm_api/index.md)) |
| `model_dump(exclude_none=True)` | статус фонової задачі в Redis ([крок 4](../tutorials/04_middleware_redis/index.md)) — там `None` означає «ще немає», і не зберігати його правильно |
| `TypeAdapter(list[RawNews])` | перевірка знімка `rbc_news_snapshot.json` (крок 2) |
| `max_length` на кожному рядку з запиту | `TokenRequest.password` (`max_length=1000`), `SourceCreate.url`, `NewsPatch` |

Зверни увагу на `exclude_none` у статусі задачі. Для `PATCH` він поганий, а тут — правильний. Там `None` означає «результату ще немає», і зберігати порожнє поле немає сенсу. Параметр не «добрий» чи «поганий» сам по собі: важить, що означає `None` у твоїх даних.

## Пастки { #mistakes }

Кожна пастка тут — неправильне пакування або забута перевірка. Спробуй передбачити наслідок.

### Справа 1: модель у Redis через `json.dumps` { #json-dumps }

Код кладе модель у кеш: `redis.set(key, json.dumps(model.model_dump()))`.

??? question "Подумай: у моделі є поле `id: UUID`. Що станеться?"
    `TypeError: Object of type UUID is not JSON serializable` — ти бачив це в [кроці 4](#dump). Те саме з `datetime`, `Decimal`, `HttpUrl`.

    **Правило:** `model.model_dump_json()` або `model.model_dump(mode="json")`.

### Справа 2: «розумний» `exclude_none` у `PATCH` { #patch-exclude }

Розробник знає, що `model_dump()` затирає поля, і пише `exclude_none=True` або `exclude_defaults=True`.

??? question "Подумай: що зламається в кожному з двох варіантів?"
    - `exclude_none` пропускає непередані поля зі значенням не `None` (`done: False`) і відкидає свідомо переданий `null`.
    - `exclude_defaults` губить свідому зміну на значення за замовчуванням (`{"done": false}`).

    **Правило:** для `PATCH` — лише `exclude_unset=True`. А якщо `null` заборонений — валідатор, як `NoteUpdateSafe`.

### Справа 3: перевірена копія, яка нічого не перевірила { #model-copy }

Код бере перевірену модель і застосовує зміни з запиту: `note.model_copy(update=changes)`.

??? question "Подумай: у `changes` прийшло `{"priority": "2"}`, а поле `priority: int`. Що буде в копії?"
    Рядок `'2'` — ти бачив це в міграції: `.model_copy(update=...) '2'`. `model_copy` не перевіряє значення взагалі.

    **Правило:** для даних ззовні — `Model.model_validate({**old.model_dump(), **changes})`.

### Справа 4: `orm_mode`, який «перейменовано» { #orm-mode }

Код з Pydantic 1 має `class Config: orm_mode = True`. Pydantic 2 пише попередження «'orm_mode' has been renamed to 'from_attributes'».

??? question "Подумай: якщо Pydantic сам каже «перейменовано», то він і перейменував?"
    Ні. Ключ лишається `orm_mode`, а `from_attributes` не вмикається. `from_orm` падає з `PydanticUserError`.

    **Правило:** `model_config = ConfigDict(from_attributes=True)`.

### Справа 5: спільний список за замовчуванням { #mutable-default }

У звичайному класі Python є відома пастка: `def __init__(self, tags=[])`. А чи є вона в моделях Pydantic?

```python
class Plain:
    def __init__(self, tags=[]):
        self.tags = tags


class Model(BaseModel):
    tags: list[str] = []


a, b = Plain(), Plain()
a.tags.append("x")
print("звичайний клас:", b.tags)

m1, m2 = Model(), Model()
m1.tags.append("x")
print("модель Pydantic:", m2.tags)
```

??? question "Подумай: додали `"x"` у перший об'єкт. Що побачимо в другому — у звичайному класі й у моделі?"
    ```text
    звичайний клас: ['x']
    модель Pydantic: []
    ```

    У звичайному класі обидва об'єкти ділять **один** список: значення за замовчуванням створюється один раз. Pydantic копіює `[]` для кожного об'єкта, тож у моделі пастки немає.

    **Правило:** у моделях `[]` безпечний, але `default_factory=list` зрозуміліший і працює скрізь, зокрема в `dataclass`.

### Усі пастки разом { #mistakes-summary }

Ось ці справи, а також пастки з кроків вище, — в одній таблиці:

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `model_dump()` без параметрів у `PATCH` | поля, яких не передали, перезаписуються `None` і значеннями за замовчуванням | `exclude_unset=True` |
| `exclude_none` або `exclude_defaults` у `PATCH` | свідомо передане `false` / `0` зникає, або непередане потрапляє | `exclude_unset=True` |
| <code>str &#124; None = None</code> у `PATCH` без перевірки на `null` | `{"title": null}` доходить до бази — `500` | валідатор, що забороняє `None` |
| `json.dumps(model.model_dump())` | `TypeError` на `UUID`, `datetime`, `Decimal` | `model_dump(mode="json")` або `model_dump_json()` |
| `class Config: orm_mode = True` у Pydantic 2 | `from_orm` / `model_validate` з об'єкта падає, попри «renamed» у попередженні | `model_config = ConfigDict(from_attributes=True)` |
| чекати, що `Optional[X]` необов'язкове | `422 Field required` після міграції | <code>X &#124; None = None</code> |
| `model_copy(update=...)` для даних ззовні | значення не перевіряються | `model_validate` зі зміненим словником |
| `default=[]` замість `default_factory=list` у звичайному класі | спільний список на всі екземпляри | у моделях Pydantic `[]` безпечний (копіюється), але `default_factory` зрозуміліший і працює скрізь |
| `SerializeAsAny` «щоб віддавало все» | службові поля підкласу йдуть клієнту | окрема модель відповіді |

## Налагодження { #debugging }

Коли модель поводиться не так, як ти чекав, почни з цього:

- **`model_fields_set`** показує, які поля передали: перше, що варто подивитися, коли `PATCH` змінює не те.
- **`exc.errors()`** — список з `type`, `loc`, `msg`, `input`. `type` стабільний між версіями Pydantic, за ним і перевіряють у тестах, а не за `msg`.
- **Попередження міграції** — `python -W error::DeprecationWarning -m pytest` перетворить усі `PydanticDeprecatedSince20` на помилки й покаже кожне старе місце.
- **`Model.model_json_schema()`** — що саме перевіряє модель; FastAPI бере схему звідти.

## Безпека { #security }

Модель — не лише зручність, а й захист. Ось на що звернути увагу:

- **Окрема модель відповіді — головний захист від витоку.** `User` і `Note` не мають полів, яких клієнт не повинен бачити, і `from_attributes` бере з рядка бази лише їх. `Field(exclude=True)` і `SerializeAsAny` — пам'ятати, що робить кожен.
- **`max_length` на кожному рядку й списку з запиту.** Без нього в базу чи до LLM потрапить рядок на мегабайти. Але `max_length` перевіряється вже **після** того, як тіло прочитане й розібране. Від величезних тіл захищає ліміт розміру запиту, який спрацьовує до розбору: `max_body_size` у FastAPI 0.164+ ([крок 8](../tutorials/08_security/security_tests.md#body-limit)) і `client_max_body_size 1m` у nginx ([крок 11](../tutorials/11_compose_deploy/index.md)).
- **`input` у `ValidationError`** містить надіслане значення, разом з паролями: не пиши `exc.errors()` у журнал як є ([Формат помилок](../01_http_and_rest/errors.md#naive)).
- **Явний `null` і `PATCH`**: якщо `null` для поля заборонений бізнес-правилом, перевіряй це в моделі, а не сподівайся на `NOT NULL` у базі — це `500` замість `422`.

## Підсумок { #summary }

1. **Модель працює в два боки:** `model_validate` перевіряє вхід, `model_dump` пакує вихід. Помилки на вході збираються всі одразу.
2. **`model_dump()` лишає об'єкти Python.** Для JSON поза FastAPI — `mode="json"` або `model_dump_json()`.
3. **Для `PATCH` — лише `exclude_unset=True`.** Явний `null` при цьому проходить, тому забороняй його валідатором.
4. **Модель відповіді — фільтр.** Поля, яких у ній немає, не підуть клієнту. `SerializeAsAny` цей фільтр вимикає.
5. **Pydantic 2 змінив поведінку мовчки** в кількох місцях: `int` не стає рядком, `Optional` без `= None` обов'язковий, `orm_mode` не працює.

## Перевір себе { #questions }

1. Чим `model_dump()` відрізняється від `model_dump(mode="json")` для `Decimal` і `datetime`?
2. Який параметр `model_dump` правильний для `PATCH` і чому не `exclude_none`?
3. Що потрапить у `model_dump(exclude_unset=True)`, якщо тіло — `{"title": null}`?
4. Що треба, щоб `model_validate` прийняв рядок з бази SQLAlchemy?
5. Які три зміни Pydantic 2 не дають жодного попередження, а лише інший результат?
6. Чому `class Config: orm_mode = True` у Pydantic 2 не працює, хоча попередження каже «renamed»?
7. Чому `max_length` не захищає від тіла запиту на 100 МБ?

??? success "Відповіді"

    1. `model_dump()` лишає `Decimal` і `datetime`; `mode="json"` дає рядки: `"350.50"` і `"2026-11-11T12:05:00Z"`.
    2. `exclude_unset=True`: відкидає лише непередані поля. `exclude_none` пропустить непередані поля, що мають значення не `None` (`done: False`), і відкине свідомо переданий `null`.
    3. `{"title": None}` — поле передали, отже воно в `model_fields_set`.
    4. `model_config = ConfigDict(from_attributes=True)`.
    5. Будь-які дві-три з: `int` не стає рядком; `float` з дробовою частиною не стає `int`; `Optional[X]` без значення за замовчуванням обов'язкове; підклас віддає лише поля оголошеного типу.
    6. Pydantic лише попереджає, а ключ лишається `orm_mode`, і `from_attributes` не вмикається.
    7. Перевірка йде після того, як тіло прочитане й розібране; обмежувати розмір треба до розбору: `max_body_size` у FastAPI 0.164+ або `client_max_body_size` у nginx.

## Довідка { #reference }

Копії таблиць з розділу для швидкого пошуку.

### Pydantic 2 і Pydantic 1 { #reference-methods }

| Задача | Pydantic 2 | Pydantic 1 |
|---|---|---|
| перевірити словник | `Model.model_validate(data)` | `Model.parse_obj(data)` |
| перевірити рядок JSON | `Model.model_validate_json(text)` | `Model.parse_raw(text)` |
| перевірити об'єкт з атрибутами (ORM) | `model_validate(obj)` + `ConfigDict(from_attributes=True)` | `from_orm(obj)` + `Config.orm_mode` |
| у словник | `model_dump()` | `.dict()` |
| у рядок JSON | `model_dump_json()` | `.json()` |
| копія зі змінами | `model_copy(update=...)` | `.copy(update=...)` |
| JSON Schema | `Model.model_json_schema()` | `Model.schema()` |
| налаштування | `model_config = ConfigDict(...)` | `class Config:` |
| валідатор поля / моделі | `@field_validator` / `@model_validator` | `@validator` / `@root_validator` |
| перевірити не-модель (`list[X]`, `TypedDict`) | `TypeAdapter(list[X]).validate_python(...)` | `parse_obj_as(list[X], ...)` |

### Параметри `Field` { #reference-field }

| Для чого | Параметри `Field` |
|---|---|
| числа | `gt`, `ge`, `lt`, `le`, `multiple_of`; для `Decimal` — `max_digits`, `decimal_places` |
| рядки | `min_length`, `max_length`, `pattern` |
| списки, множини | `min_length`, `max_length` — кількість елементів |
| значення за замовчуванням | `default`, `default_factory` (для `list`, `dict` і всього змінюваного) |
| імена в JSON | `alias`, `validation_alias`, `serialization_alias` |
| документація | `description`, `examples`, `title` — потрапляють у `/docs` |
| вивід | `exclude=True` — ніколи не потрапляє в `model_dump` |

### `model_dump` для `PATCH` { #reference-patch }

| Параметр | Що відкидає | Для `PATCH` |
|---|---|---|
| нічого | — | **ні**: `title: None` і `done: False` перезапишуть те, що в базі |
| `exclude_unset=True` | поля, яких не було в тілі | **так** — єдиний правильний |
| `exclude_defaults=True` | поля зі значенням, що дорівнює значенню за замовчуванням | ні: `{"done": false}` — свідома зміна, а вона зникла |
| `exclude_none=True` | поля зі значенням `None` | ні: лишився `done: False`, якого ніхто не передавав |

### Типові помилки { #mistakes-table }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `model_dump()` без параметрів у `PATCH` | поля, яких не передали, перезаписуються `None` і значеннями за замовчуванням | `exclude_unset=True` |
| `exclude_none` або `exclude_defaults` у `PATCH` | свідомо передане `false` / `0` зникає, або непередане потрапляє | `exclude_unset=True` |
| <code>str &#124; None = None</code> у `PATCH` без перевірки на `null` | `{"title": null}` доходить до бази — `500` | валідатор, що забороняє `None` |
| `json.dumps(model.model_dump())` | `TypeError` на `UUID`, `datetime`, `Decimal` | `model_dump(mode="json")` або `model_dump_json()` |
| `class Config: orm_mode = True` у Pydantic 2 | `from_orm` / `model_validate` з об'єкта падає, попри «renamed» у попередженні | `model_config = ConfigDict(from_attributes=True)` |
| чекати, що `Optional[X]` необов'язкове | `422 Field required` після міграції | <code>X &#124; None = None</code> |
| `model_copy(update=...)` для даних ззовні | значення не перевіряються | `model_validate` зі зміненим словником |
| `default=[]` замість `default_factory=list` у звичайному класі | спільний список на всі екземпляри | у моделях Pydantic `[]` безпечний (копіюється), але `default_factory` зрозуміліший і працює скрізь |
| `SerializeAsAny` «щоб віддавало все» | службові поля підкласу йдуть клієнту | окрема модель відповіді |

### У новинах: News Hub { #news-hub-table }

| Що | Де |
|---|---|
| `Field(min_length=10, max_length=300)` на заголовку | `NewsItem` у `models.py` ([крок 2](../tutorials/02_typing_pydantic/index.md)) |
| `model_validate` з рядка бази, `from_attributes=True` | `NewsOut`, `SourceOut` в `api.py` ([крок 3](../tutorials/03_sqlalchemy_alembic/index.md)) |
| `model_dump(exclude_unset=True)` для `PATCH` | `update_news`, модель `NewsPatch` (крок 3) |
| `model_validate_json` / `model_dump_json` | аналіз LLM: відповідь моделі й кеш у Redis ([крок 7](../tutorials/07_llm_api/index.md)) |
| `model_dump(exclude_none=True)` | статус фонової задачі в Redis ([крок 4](../tutorials/04_middleware_redis/index.md)) — там `None` означає «ще немає», і не зберігати його правильно |
| `TypeAdapter(list[RawNews])` | перевірка знімка `rbc_news_snapshot.json` (крок 2) |
| `max_length` на кожному рядку з запиту | `TokenRequest.password` (`max_length=1000`), `SourceCreate.url`, `NewsPatch` |

Виводи `models_demo.py` і `migration_demo.py` і порівняння `plain_note.py` з `pyd_note.py` перевірено 2026-12-24 на Pydantic 2.14.4, а `migration_demo.py` — ще й на 1.10.27.

## Що далі { #next }

У міграції ти бачив дивну річ: `"5"` Pydantic перетворює на `5`, а `123` на `"123"` — уже ні. Хто вирішує, що можна перетворити, а що ні, і як вимкнути будь-які перетворення? Це — [Pydantic strict mode: чому рядок стає числом і як вимкнути](strict_mode.md).

**Джерела:** Pydantic — [Models](https://docs.pydantic.dev/latest/concepts/models/), [Fields](https://docs.pydantic.dev/latest/concepts/fields/), [Serialization](https://docs.pydantic.dev/latest/concepts/serialization/) (розділи «model_dump», «Serializing with duck-typing / SerializeAsAny»), [Validators](https://docs.pydantic.dev/latest/concepts/validators/), [Conversion Table](https://docs.pydantic.dev/latest/concepts/conversion_table/), [Migration Guide](https://docs.pydantic.dev/latest/migration/); FastAPI — [Body — Updates: Partial updates with PATCH](https://fastapi.tiangolo.com/tutorial/body-updates/).

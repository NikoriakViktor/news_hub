---
title: "Pydantic ConfigDict: extra forbid, frozen, from_attributes"
description: "Налаштування моделі Pydantic через ConfigDict: extra ignore, forbid та allow, захист від зайвих полів, frozen, validate_assignment і from_attributes для ORM."
---

# Pydantic ConfigDict: extra forbid, frozen, from_attributes

**Коротко.** `model_config = ConfigDict(...)` задає поведінку моделі. `extra="forbid"` відхиляє зайві поля з кодом `422`, `frozen=True` забороняє змінювати об'єкт, а `from_attributes=True` дозволяє створити модель з рядка бази. За замовчуванням зайві поля мовчки відкидаються.

> **Що ти винесеш з цього розділу.** Ти знатимеш, як налаштування моделі вирішують три питання: що робити з полями, яких у моделі немає; чи можна змінювати модель після перевірки; і як будувати модель з рядка бази, а не зі словника. Ти побачиш на запусках, як одне слово в налаштуваннях робить клієнта адміністратором, а інше перетворює `200` на `500`.

## Історія: три нові адміни { #story }

Нотатками користується вже не лише Олена, тож Дмитро додає в API реєстрацію. Модель тіла запиту проста. Щоб не відволікатися на пароль, лишимо тільки ім'я:

```python
class UserCreate(BaseModel):
    username: str
```

А в базі в користувача є ще поле `is_admin`, за замовчуванням `False`. Ендпоінт створює рядок бази одним рядком коду: `UserRow(**body.model_dump())`.

Дмитро прикидається хитрим клієнтом і надсилає `{"username": "stranger", "is_admin": true}`. Нічого не відбувається: `stranger` — звичайний користувач. «Безпечно», — каже він Тарасові.

Через місяць Тарас хоче бачити в журналі, які зайві поля шлють старі версії його застосунку. Він надсилає Дмитрові правку — один рядок налаштувань у `UserCreate`: `model_config = ConfigDict(extra="allow")`. Тести зелені, і Дмитро приймає правку.

Ще через тиждень у базі три нові адміністратори, яких ніхто не призначав.

Хто винен: Тарас з одним рядком налаштувань чи Дмитро з `UserRow(**body.model_dump())`? Розгадку отримаєш [наприкінці](#solution), і до неї ти дійдеш сам.

## Крок 1. Ідея: інструкція для охоронця { #idea }

Уяви охоронця на вході до офісу. У нього є список запрошених і **інструкція**. Інструкція відповідає на питання, яких у списку немає:

- **Хтось прийшов з людиною, якої немає в списку.** Варіанти: мовчки не пустити її (і нікому не казати); голосно відмовити всім і пояснити чому; пустити й записати в окремий журнал.
- **Після перевірки** гостю дають бейдж. Чи можна потім переписати на бейджі ім'я? Інструкція може сказати «бейдж заламінований — не можна».
- **Гість не приніс анкету, а показав паспорт.** Чи можна переписати дані з паспорта, а не з анкети?

Список запрошених — це поля моделі. Інструкція — це **налаштування моделі**.

??? question "Подумай: охоронець з інструкцією «пускати всіх, хто прийшов разом із запрошеним, і записувати в журнал». Що може піти не так?"
    Охоронець пустить кого завгодно, аби той прийшов «разом» із запрошеним. Журнал це не зупинить, лише покаже після. У моделі це `extra="allow"`: зайві поля не відкидаються, а йдуть далі разом з перевіреними. Саме це сталося в історії.

## Крок 2. Ментальна модель: шлях даних через налаштування { #mental-model }

Клієнт надсилає `{"username": "stranger", "is_admin": true}`, а в моделі є лише `username`. Що буде з `is_admin`: мовчки зникне, дасть 422 чи дійде до бази? Перевірена нотатка далі передається з функції у функцію, і якась із них може змінити заголовок уже після перевірки. Модель відповіді треба побудувати з рядка SQLAlchemy, а не зі словника. Усе це вирішує не код полів, а налаштування моделі — `model_config = ConfigDict(...)`. Помилка в налаштуванні дає або дірку в безпеці, або 500 там, де мало бути 200.

Ось шлях даних через усі три налаштування:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;

    IN["вхід: dict, JSON<br>або об'єкт ORM"] --> A{"об'єкт?"}
    A -->|"так, from_attributes=True"| B["читає атрибути<br>(і лінивий зв'язок!)"]
    A -->|"так, без from_attributes"| X["model_type"]
    A -->|"dict"| C{"зайве поле?"}
    B --> C
    C -->|"ignore"| M["модель без нього"]
    C -->|"forbid"| F["extra_forbidden → 422"]
    C -->|"allow"| E["модель + model_extra"]
    M --> Z{"frozen?"}
    E --> Z
    Z -->|"так"| H["присвоєння → frozen_instance<br>hash() працює"]
    Z -->|"ні"| N["присвоєння без перевірки<br>(якщо немає validate_assignment)"]

    class IN,B,M,N step
    class A,C,Z decision
    class E,H success
    class X,F error
```

Прочитаймо схему зліва направо:

1. **Що прийшло?** Якщо об'єкт (наприклад, рядок бази), модель читає його атрибути, але лише з `from_attributes=True`. Без цього — помилка `model_type`.
2. **Чи є зайві поля?** Що з ними робити, каже налаштування `extra`: `ignore` (відкинути мовчки), `forbid` (помилка) або `allow` (зберегти).
3. **Чи можна змінювати модель після перевірки?** Каже `frozen`. Якщо ні — будь-яке присвоєння дає помилку `frozen_instance`.

`ConfigDict(...)` — звичайний словник, але з описаними ключами: IDE і mypy підказують назви й ловлять одруківки. Налаштування дочірнього класу **зливаються** з батьківськими, а не замінюють їх.

Ось п'ять ключів, які трапляються найчастіше:

| Ключ | За замовчуванням | Що робить |
|---|---|---|
| `extra` | `"ignore"` (`BaseSettings` — `"forbid"`) | що робити з полями, яких немає в моделі |
| `frozen` | `False` | заборонити присвоєння; зробити модель хешованою |
| `from_attributes` | `False` | приймати об'єкти з атрибутами (рядки ORM, dataclass) |
| `validate_assignment` | `False` | перевіряти значення при `model.field = ...` |
| `str_strip_whitespace` | `False` | обрізати пробіли в усіх рядкових полях |

Кілька слів з таблиці:

- **`BaseSettings`** — модель для налаштувань застосунку з пакета `pydantic-settings`. Про неї — розділ [Налаштування](settings.md).
- **Хешована модель** — модель, від якої можна взяти `hash()`. Такі об'єкти можна класти в множину `set` або робити ключами словника.
- **ORM** (object-relational mapping) — бібліотека, яка показує рядки бази як об'єкти Python. У нотатках це SQLAlchemy ([розділ 10](../notes_tutorial/10_orm.md)).
- **`dataclass`** — простий клас Python з полями, створений декоратором `@dataclass`.

## Крок 3. `extra`: чужі поля { #extra }

Приклад — [`examples/pydantic_v2/config_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/config_demo.py). Три моделі з одним полем `username` відрізняються лише налаштуванням `extra`:

```python title="config_demo.py (фрагмент)"
class Ignore(BaseModel):
    username: str


class Forbid(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str


class Allow(BaseModel):
    model_config = ConfigDict(extra="allow")
    username: str
```

Вхід для всіх — `{"username": "olena", "is_admin": True}`.

??? question "Подумай: що зробить з `is_admin` кожна з трьох моделей? І чи з'явиться `is_admin` у `model_dump()` моделі `Allow`?"
    ```text
    --- 1. extra: що буде з полем, якого немає в моделі
       "ignore" (за замовчуванням)                Ignore(username='olena')
       "forbid"                                   ValidationError: extra_forbidden ('is_admin',) — Extra inputs are not permitted
       "allow": модель                            Allow(username='olena', is_admin=True)
       "allow": model_extra                       {'is_admin': True}
       "allow": model_dump()                      {'username': 'olena', 'is_admin': True}
    ```

    `Allow` не лише зберіг `is_admin`, а й віддав його в `model_dump()`. Ніякої перевірки типу при цьому не було: у моделі ж немає опису цього поля.

Скрипт друкує ще й JSON Schema обох моделей — машинний опис, з якого FastAPI будує `/docs`:

```text
   JSON Schema "forbid"                       {"additionalProperties": false, "properties": {"username": {"title": "Username", "type": "string"}}, "required": ["username"], "title": "Forbid", "type": "object"}
   JSON Schema "allow"                        {"additionalProperties": true, "properties": {"username": {"title": "Username", "type": "string"}}, "required": ["username"], "title": "Allow", "type": "object"}
```

`additionalProperties` — «чи дозволені інші поля, крім описаних». Клієнт бачить це в `/docs` і знає контракт заздалегідь.

- **`"ignore"`** — зайве поле мовчки зникає. Безпечно, але одруківка клієнта (`"titel"` замість `"title"`) теж зникає, і клієнт не дізнається, чому заголовок не змінився.
- **`"forbid"`** — `extra_forbidden`; у FastAPI — 422 з `loc` `["body", "is_admin"]`. У JSON Schema і `/docs` — `additionalProperties: false`, тож клієнт бачить контракт.
- **`"allow"`** — зайві поля зберігаються в `model_extra` і **потрапляють у `model_dump()`** без жодної перевірки. Корисно для проксі й логування сирих даних, небезпечно для тіла запиту.

Коли що: тіло запиту на запис — `"forbid"` (одруківки видно одразу); відповідь чужого API — `"ignore"` (API додасть поле — і наш код не впаде); дані, які треба переслати далі без змін, — `"allow"`.

## Крок 4. Масове присвоєння { #mass-assignment }

Тепер — головне питання історії. Що буде, коли `model_dump()` іде прямо в конструктор рядка бази? Модель бази `UserRow` має поле `is_admin`. Скрипт пробує атаку `{"username": "stranger", "is_admin": True}` чотирма способами:

```python title="config_demo.py (фрагмент)"
attack = {"username": "stranger", "is_admin": True}
print("--- 8. масове присвоєння: UserRow(**body.model_dump())")
show("ignore → is_admin", lambda: UserRow(**UserCreate.model_validate(attack).model_dump()).is_admin)
show("allow → is_admin", lambda: UserRow(**UserCreateAllow.model_validate(attack).model_dump()).is_admin)
show("forbid", lambda: UserCreateForbid.model_validate(attack))
show("сирий dict з request.json()", lambda: UserRow(**attack).is_admin)
```

Запис `UserRow(**словник)` означає «передай кожен ключ словника як іменований аргумент». Тобто `UserRow(username="stranger", is_admin=True)`.

??? question "Подумай: у якому з чотирьох випадків `stranger` стане адміном?"
    У двох: з `"allow"` і з сирим словником.

    ```text
    --- 8. масове присвоєння: UserRow(**body.model_dump())
       ignore → is_admin                          None
       allow → is_admin                           True
       forbid                                     ValidationError: extra_forbidden ('is_admin',) — Extra inputs are not permitted
       сирий dict з request.json()                True
       POST /users (forbid) → 422 extra_forbidden ['body', 'is_admin']
    ```

    `None` у першому рядку означає «атрибут не задано»: під час запису база поставить значення за замовчуванням `False`. Останній рядок — той самий `"forbid"` у справжньому маршруті FastAPI: клієнт отримує `422`.

Mass assignment (OWASP API3:2023, «Broken Object Property Level Authorization») — клієнт задає поле, якого не мав би задавати: `is_admin`, `owner_id`, `price`. З Pydantic-моделлю `UserRow(**body.model_dump())` безпечний **лише тому, що** в моделі немає `is_admin`, а `extra` не `"allow"`. Дві дороги до дірки:

1. `extra="allow"` у моделі запиту — і `model_dump()` передає `is_admin` у конструктор ORM;
2. `data = await request.json()` і `UserRow(**data)` — модель взагалі не бере участі.

Окремі моделі на вхід (`UserCreate`) і вихід (`User`) з явним списком полів — головний захист; `"forbid"` додає видимість.

**OWASP** — відкрита спільнота з безпеки вебзастосунків. Її список «API Security Top 10» — десять найчастіших дір в API. Масове присвоєння там на третьому місці.

## Розгадка історії { #solution }

Повернімось до Дмитра й Тараса.

??? question "Подумай: хто винен у трьох нових адмінах?"
    Обоє, і ось як саме.

    - Код Дмитра `UserRow(**body.model_dump())` був безпечним **лише випадково**: поки в моделі немає `is_admin` і `extra` не `"allow"`. Безпека трималася на одному налаштуванні, про яке ніхто не думав.
    - Правка Тараса змінила це налаштування. `extra="allow"` поклав `is_admin` у `model_dump()`, а звідти — прямо в конструктор рядка бази.

    Що виправити:

    1. **Не передавати `model_dump()` у конструктор бази цілком.** Або явний список полів (`UserRow(username=body.username)`), або окрема модель запиту, у якій точно немає службових полів.
    2. **`extra="forbid"` у моделях запиту на запис.** Тоді спроба надіслати `is_admin` дає `422` і видна в журналі.
    3. **Для журналу зайвих полів — не `"allow"` у моделі, яка йде в базу.** Тимчасово `"allow"` можна ставити лише там, де `model_dump()` нікуди не записується.

## Крок 5. `frozen`: заборона змін { #frozen }

Друге питання інструкції: чи можна змінити модель після перевірки. Ось модель `FrozenNote` з `frozen=True` і полем-списком `tags`, модель `Point` з двома числами, і `Account`, де заморожене лише одне поле:

```python title="config_demo.py (фрагмент)"
class FrozenNote(BaseModel):
    model_config = ConfigDict(frozen=True)
    title: str
    tags: list[str] = []


class Point(BaseModel):
    model_config = ConfigDict(frozen=True)
    x: int
    y: int


class Account(BaseModel):
    id: int = Field(frozen=True)
    username: str
```

??? question "Подумай: `note.title = ...` заборонено. А `note.tags.append("чужий")`? І чи можна обійти заборону через `model_copy(update={"title": 42})`?"
    ```text
    --- 2. frozen
       note.title = ...                           ValidationError: frozen_instance ('title',) — Instance is frozen
       note.tags.append(...) — вкладене           ['дім', 'чужий']
       model_copy(update=...)                     FrozenNote(title=42, tags=['дім', 'чужий'])
       hash(Point) і множина                      2
       hash(FrozenNote) — у полі list             TypeError: unhashable type: 'list'
       Field(frozen=True): account.id = 2         ValidationError: frozen_field ('id',) — Field is frozen
       Field(frozen=True): account.username = 'b' b
    ```

    `append` спрацював, а `model_copy` створив копію з числом `42` у полі `title: str`. Заборона стосується лише прямого присвоєння атрибуту моделі.

Рядок `hash(Point) і множина 2` означає: у множину поклали три точки, дві з них однакові, і лишилось дві.

- **Присвоєння — `ValidationError` типу `frozen_instance`**, не `AttributeError` чи `TypeError`. Якщо таке трапиться всередині маршруту — це 500, а не 422: помилка не з запиту.
- **Заморожування неглибоке.** `note.tags.append(...)` працює: заморожена модель, а не список у ній. Для справжньої незмінності — `tuple[str, ...]` і `frozenset`.
- **`model_copy(update=...)` обходить і `frozen`, і перевірку**: `title=42` у моделі, де `title: str`. Створити змінену копію правильно — `FrozenNote.model_validate({**note.model_dump(), "title": ...})`.
- **Хешованість.** `frozen=True` додає `__hash__`, і моделі можна класти в `set` чи ключі `dict` — дублікати зникають. Але лише якщо всі поля хешовані: `list` у полі дає `TypeError` при `hash()`.
- **`Field(frozen=True)`** заморожує одне поле (`frozen_field`) — для `id`, який після створення не змінюється, поки решта полів редагується.

`tuple[str, ...]` — кортеж рядків будь-якої довжини. `frozenset` — незмінна множина. Обидва не мають методів, які змінюють вміст, і обидва хешовані.

## Крок 6. Присвоєння без `frozen`: `validate_assignment` { #validate-assignment }

А якщо модель не заморожена? Дмитро додає нотаткам важливість числом. Дві моделі з полем `priority: int`: `Loose` без налаштувань, `Checked` з `validate_assignment=True`.

??? question "Подумай: `model.priority = "висока"`. Що зробить кожна з моделей? А `Checked` з `"5"`?"
    ```text
    --- 3. присвоєння без frozen: перевіряється лише з validate_assignment
       Loose: priority = 'висока'                 Loose(priority='висока')
       Checked: priority = 'висока'               ValidationError: int_parsing ('priority',) — Input should be a valid integer, unable to parse string as an integer
       Checked: priority = '5' (lax)              Checked(priority=5)
    ```

За замовчуванням Pydantic перевіряє дані **лише при створенні**. `model.priority = "висока"` мовчки ламає тип: модель, яку «перевірили», вже не відповідає своїм анотаціям. `validate_assignment=True` перевіряє кожне присвоєння (у lax-режимі — `"5"` стане `5`), ціною повільнішого присвоєння. Або `frozen=True`, і змінювати не можна взагалі.

**Lax-режим** — нестрогий режим Pydantic, у якому рядок `"5"` можна перетворити на число `5`. Про нього — розділ [Pydantic strict mode: чому рядок стає числом і як вимкнути](strict_mode.md).

## Крок 7. Успадкування { #inheritance }

Налаштування переходять від батька до дочірнього класу. Але як: замінюються чи додаються?

```python title="config_demo.py (фрагмент)"
class Base(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)
    title: str


class Child(Base):
    model_config = ConfigDict(from_attributes=True)
```

??? question "Подумай: `Child` оголосив лише `from_attributes`. Чи заморожений він?"
    Так:

    ```text
    --- 4. успадкування: конфіг дочірнього класу зливається з батьківським
       Child.model_config                         {'frozen': True, 'str_strip_whitespace': True, 'from_attributes': True}
       Child(title='  x  ').title = ...           ValidationError: frozen_instance ('title',) — Instance is frozen
    ```

`Child` оголосив лише `from_attributes`, але успадкував `frozen` і `str_strip_whitespace`. Скасувати батьківське налаштування можна лише явно: `ConfigDict(frozen=False)`.

## Крок 8. `from_attributes` і SQLAlchemy { #from-attributes }

Третє питання інструкції: дані «з паспорта», тобто з об'єкта, а не зі словника.

Основи — на сторінці [Моделі Pydantic 2](pydantic_models.md#from-attributes), там само — чому `class Config: orm_mode = True` у Pydantic 2 не працює. Тут — вкладені зв'язки й async.

У прикладі дві таблиці SQLAlchemy: користувачі (`UserRow`, з `password_hash`) і нотатки (`NoteRow`). У нотатки є **зв'язок** `owner` — атрибут, через який SQLAlchemy дістає пов'язаний рядок з іншої таблиці. Моделі відповіді:

```python title="config_demo.py (фрагмент)"
class User(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str


class Note(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    owner: User


class UserNoConfig(BaseModel):            # без from_attributes
    id: int
    username: str
```

Ще два терміни. **Лінивий зв'язок** (lazy loading): SQLAlchemy не завантажує власника разом з нотаткою, а робить окремий запит до бази в момент, коли хтось читає `note.owner`. **`selectinload`** — опція запиту «завантаж цей зв'язок одразу, разом з основними рядками».

??? question "Подумай: нотатку завантажено **з** `selectinload(NoteRow.owner)`. Чи спрацює вкладена модель `UserNoConfig` без `from_attributes`? І чи потрапить `password_hash` у результат `Note`?"
    ```text
    --- 5. from_attributes з SQLAlchemy
       вкладений owner із selectinload            Note(id=1, title='Купити молоко', owner=User(id=1, username='olena'))
       вкладена модель без from_attributes        ValidationError: model_type ('owner',) — Input should be a valid dictionary or instance of UserNoConfig
       password_hash у результаті?                False
    ```

    Вкладена модель без `from_attributes` не прийняла об'єкт. `password_hash` у результаті немає: його немає в `User`.

??? question "Подумай: а тепер нотатку завантажено **без** `selectinload`, в async-сесії. Pydantic читає `note.owner`. Що станеться?"
    ```text
    --- 6. async: ліниве завантаження зв'язку
       без selectinload → note.owner              ValidationError: get_attribute_error ('owner',) — Error extracting attribute: StatementError: (sqlalchemy.exc.MissingGreenlet) greenlet_spawn has
       UserWithNotes без selectinload             ValidationError: get_attribute_error ('notes',) — Error extracting attribute: StatementError: (sqlalchemy.exc.MissingGreenlet) greenlet_spawn has
    ```

    Читання атрибута запустило запит до бази. А в async-коді SQLAlchemy не може виконати запит «непомітно», посеред звичайного читання атрибута. Звідси `MissingGreenlet`.

??? question "Подумай: маршрут FastAPI повертає нотатку з `response_model=Note`, а сесія вже закрита. Що отримає клієнт — `422`, `500` чи порожнього власника?"
    ```text
    --- 7. маршрут FastAPI: response_model з від'єднаним об'єктом
       GET /notes/1 → 500 Internal Server Error
       причина                                    ResponseValidationError: get_attribute_error ('response', 'owner') — Error extracting attribute: DetachedInstanceError: Parent instance <No
    ```

    `500`. Об'єкт «від'єднаний» від сесії (detached), тож завантажити власника вже нема як. Помилка сталася при перевірці **відповіді**, а не запиту, тому це не `422`.

Ось увесь вивід цього кроку разом:

```text
--- 5. from_attributes з SQLAlchemy
   вкладений owner із selectinload            Note(id=1, title='Купити молоко', owner=User(id=1, username='olena'))
   вкладена модель без from_attributes        ValidationError: model_type ('owner',) — Input should be a valid dictionary or instance of UserNoConfig
   password_hash у результаті?                False
--- 6. async: ліниве завантаження зв'язку
   без selectinload → note.owner              ValidationError: get_attribute_error ('owner',) — Error extracting attribute: StatementError: (sqlalchemy.exc.MissingGreenlet) greenlet_spawn has
   UserWithNotes без selectinload             ValidationError: get_attribute_error ('notes',) — Error extracting attribute: StatementError: (sqlalchemy.exc.MissingGreenlet) greenlet_spawn has
--- 7. маршрут FastAPI: response_model з від'єднаним об'єктом
   GET /notes/1 → 500 Internal Server Error
   причина                                    ResponseValidationError: get_attribute_error ('response', 'owner') — Error extracting attribute: DetachedInstanceError: Parent instance <No
```

- **`from_attributes` потрібен кожній вкладеній моделі.** `Note` з ним, а `UserNoConfig` без — `model_type` на полі `owner`.
- **Pydantic читає атрибут — SQLAlchemy виконує запит.** Для лінивого зв'язку (`lazy="select"`, за замовчуванням) звернення `note.owner` — це SQL. В async-сесії неявний SQL неможливий: `MissingGreenlet`. Якщо сесію вже закрито — `DetachedInstanceError`. Pydantic загортає обидві в `get_attribute_error`, а в маршруті це `ResponseValidationError` → **500**.
- **Розв'язок — завантажити зв'язки в запиті**: `select(NoteRow).options(selectinload(NoteRow.owner))`. Щоб забуте завантаження падало одразу і зрозуміло, а не в Pydantic, — `relationship(lazy="raise")`.
- **Модель відповіді — фільтр.** `password_hash` є в рядку `UserRow`, але його немає в `User` — і в результаті теж.
- **Цикли.** `UserWithNotes` → `notes: list[Note]` → `owner: User` — без `notes` усередині. Модель відповіді визначає, наскільки глибоко Pydantic іде зв'язками; модель, що посилається сама на себе через зв'язки ORM, означає один запит на кожен рівень і ризик нескінченної рекурсії.

## Далі, у новинах { #news-hub }

News Hub — складніший проєкт книги. Крім запитів, туди приходять HTML чужих сайтів і відповіді LLM, тож налаштувань потрібно більше. Ось де в News Hub стоїть кожне налаштування і навіщо:

| Налаштування | Де | Навіщо |
|---|---|---|
| `frozen=True, str_strip_whitespace=True` | `NewsItem` у `models.py` ([крок 2](../tutorials/02_typing_pydantic/index.md)) | новина, яку перевірив парсер, не змінюється по дорозі до бази; пробіли з HTML обрізаються |
| `from_attributes=True` | `NewsOut`, `SourceOut` в `api.py` ([крок 3](../tutorials/03_sqlalchemy_alembic/index.md)) | відповідь будується з `NewsRow` / `SourceRow` |
| `extra="forbid"` | `NewsAnalysis` в `analysis.py` ([крок 7](../tutorials/07_llm_api/index.md)) | відповідь LLM із зайвим полем — це не те, що ми просили |
| `extra` за замовчуванням (`"ignore"`) | `NewsPatch`, `SourceCreate` | `{"id": 5}` у тілі `PATCH` мовчки ігнорується |

Кілька деталей з коду:

- `NewsOut(NewsItem)` успадковує `frozen=True` і `str_strip_whitespace=True` — модель відповіді теж незмінна.
- У `NewsRow` немає зв'язків, тому пастки з лінивим завантаженням у News Hub немає. З'явиться зв'язок (`news.source`) — потрібен `selectinload` у репозиторії.
- `PATCH /api/news/{id}` робить `setattr(row, field, value)` для кожного поля з `body.model_dump(exclude_unset=True)`. Це масове присвоєння, і безпечне воно лише тому, що в `NewsPatch` два поля і `extra` не `"allow"`. Змінити `NewsPatch` на `extra="allow"` — і клієнт зможе переписати `id` чи `scraped_at`.
- Для `NewsAnalysis` `extra="forbid"` має ціну: `additionalProperties: false` у JSON Schema, яку бачить і модель LLM. Коментар у `llm.py` фіксує, що старіше поле Gemini `response_schema` таку схему відхиляє з 400, тому News Hub передає її в `response_json_schema`, яке приймає повну JSON Schema.

Третя деталь — це рівно історія Дмитра й Тараса, лише з `setattr` замість конструктора. Тепер ти знаєш, яке одне слово відділяє `PATCH` від дірки.

## Пастки { #mistakes }

Кожна пастка тут — налаштування, від якого чекали більшого, ніж воно дає. Спробуй передбачити наслідок.

### Справа 1: «заморожена» нотатка, яку змінили { #frozen-shallow }

Модель нотатки має `frozen=True` і поле `tags: list[str]`. Розробник вважає, що нотатку вже ніхто не змінить.

??? question "Подумай: які два способи змінити таку модель ти бачив у кроці 5?"
    - `note.tags.append(...)` — заморожування неглибоке, список усередині змінюється.
    - `note.model_copy(update={...})` — створює копію з будь-якими значеннями, без перевірки.

    **Правило:** для незмінних колекцій — `tuple` і `frozenset`; для зміненої копії — `model_validate({**m.model_dump(), ...})`.

### Справа 2: модель у множині { #unhashable }

Розробник хоче прибрати дублікати нотаток: `set(notes)`. Модель заморожена, але в ній є поле `list`.

??? question "Подумай: що станеться?"
    `TypeError: unhashable type: 'list'` — як з `hash(FrozenNote)` у кроці 5. `frozen=True` додає `__hash__`, але хеш рахується з усіх полів, а список хешу не має.

    **Правило:** у моделях, які кладуть у `set` чи ключі `dict`, — лише хешовані типи полів.

### Справа 3: перевірена модель з неправильним типом { #assignment }

Модель без налаштувань перевірили при створенні. Потім код робить `note.priority = form_value`, де `form_value` — рядок з форми.

??? question "Подумай: чи перевірить Pydantic це присвоєння?"
    Ні — ти бачив `Loose(priority='висока')` у кроці 6. Модель тепер не відповідає своїм анотаціям, і помилка вилізе далеко від місця, де її зробили.

    **Правило:** `validate_assignment=True` або `frozen=True`.

### Справа 4: швидкий у тестах, `500` у продакшні { #lazy-relationship }

Маршрут повертає рядок бази з `response_model`, у моделі відповіді є вкладений об'єкт зі зв'язку. Синхронні тести проходять. Після переходу на async-сесію маршрут дає `500`.

??? question "Подумай: що саме падає і як це виправити?"
    Pydantic читає лінивий зв'язок, SQLAlchemy пробує виконати запит в async-сесії — `MissingGreenlet`, або після закриття сесії — `DetachedInstanceError`. Обидва стають `get_attribute_error` і `ResponseValidationError` → `500`.

    **Правило:** `selectinload` у запиті; `lazy="raise"` у зв'язку, щоб забуте завантаження падало одразу і зрозуміло.

### Усі пастки разом { #mistakes-summary }

Ось ці справи, а також масове присвоєння з історії, — в одній таблиці:

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `extra="allow"` у моделі запиту + `Row(**body.model_dump())` | клієнт задає `is_admin` | окрема модель запиту; `"forbid"` або `"ignore"` |
| `Row(**await request.json())` | масове присвоєння без жодної перевірки | тіло — через модель Pydantic |
| розраховувати, що `frozen` захищає вкладені списки | `note.tags.append(...)` працює | `tuple`, `frozenset` |
| `model_copy(update=...)` для зміни замороженої моделі | нове значення не перевіряється | `model_validate({**m.model_dump(), ...})` |
| `hash()` моделі з полем `list` | `TypeError: unhashable type` | хешовані типи полів |
| присвоєння без `validate_assignment` | модель з невірним типом | `validate_assignment=True` або `frozen=True` |
| вкладена модель без `from_attributes` | `model_type` | `from_attributes=True` у кожній |
| лінивий зв'язок в async | `MissingGreenlet` → 500 | `selectinload`; `lazy="raise"` |
| `class Config: orm_mode = True` | у Pydantic 2 не працює | `ConfigDict(from_attributes=True)` |

## Налагодження { #debugging }

Коли налаштування «не працює», почни з того, яке налаштування діє насправді:

- **Яке налаштування діє насправді?** `Model.model_config` — повний словник після злиття з батьківськими класами.
- **`get_attribute_error` у відповіді або 500 з `ResponseValidationError`** — дивись текст помилки: `MissingGreenlet` — зв'язок не завантажено в async; `DetachedInstanceError` — об'єкт повернули після закриття сесії.
- **Що прийшло зайвого?** Тимчасово `extra="allow"` і `model.model_extra` — але не в моделі, що йде в базу.

## Безпека { #security }

Налаштування моделі — частина захисту. Ось що з них випливає:

- **Модель запиту — білий список полів.** Те, чого в ній немає, клієнт не задасть, поки `extra` не `"allow"`.
- **`"forbid"` у тілі запиту** — не захист сам по собі (захищає білий список), але робить спроби видимими: 422 у журналі замість мовчазного ігнорування.
- **Модель відповіді — білий список того, що бачить клієнт.** `password_hash` не потрапить у відповідь, поки його немає в моделі. З об'єкта ORM зайві атрибути не читаються навіть з `extra="allow"`, але зі словника `"allow"` пропустить усе — тому моделям відповіді `"allow"` не ставлять.
- **`frozen` — захист від помилки в нашому коді, не від атаки**: `model_copy`, `object.__setattr__` і вкладені списки його обходять.

## Підсумок { #summary }

1. **`extra` вирішує долю чужих полів:** `"ignore"` мовчки відкидає, `"forbid"` дає `422`, `"allow"` зберігає і віддає в `model_dump()`.
2. **`Row(**body.model_dump())` безпечний лише з білим списком полів** і без `"allow"`. Сирий `request.json()` у конструкторі — завжди дірка.
3. **`frozen` неглибокий** і обходиться через `model_copy`. Він захищає від помилок, а не від атак.
4. **Без `validate_assignment` присвоєння не перевіряється.** Налаштування дочірнього класу зливаються з батьківськими.
5. **`from_attributes` потрібен кожній вкладеній моделі,** а зв'язки треба завантажувати в запиті, інакше в async буде `500`.

## Перевір себе { #questions }

1. Що буде з полем `is_admin` у тілі запиту при `extra="ignore"`, `"forbid"`, `"allow"`?
2. Чому `UserRow(**body.model_dump())` безпечний з `"ignore"` і небезпечний з `"allow"`?
3. Яку помилку дає присвоєння замороженій моделі і чому всередині маршруту це 500?
4. Чому `note.tags.append("x")` працює для `frozen=True`?
5. Коли `hash()` замороженої моделі падає?
6. Що перевіряє Pydantic при `model.priority = "висока"` без додаткових налаштувань?
7. Дочірній клас оголосив `ConfigDict(from_attributes=True)`. Чи заморожений він, якщо батько `frozen=True`?
8. Чому `Note.model_validate(row)` в async-коді дає `MissingGreenlet` і як це виправити?

??? success "Відповіді"

    1. Зникне; `extra_forbidden` → 422; збережеться в `model_extra` і потрапить у `model_dump()`.
    2. З `"ignore"` `model_dump()` містить лише оголошені поля; з `"allow"` — і `is_admin`.
    3. `ValidationError` типу `frozen_instance`. Помилка виникла не при розборі запиту, тож FastAPI не перетворює її на 422.
    4. Заморожування неглибоке: заборонене присвоєння атрибуту, а не зміна об'єкта в ньому.
    5. Коли якесь поле має нехешований тип (`list`, `dict`).
    6. Нічого: без `validate_assignment=True` присвоєння не перевіряється.
    7. Так: налаштування зливаються.
    8. Pydantic читає `owner`, SQLAlchemy намагається виконати лінивий запит синхронно в async-сесії. `selectinload(NoteRow.owner)` у запиті; `lazy="raise"`, щоб помилка була зрозумілою.

## Довідка { #reference }

Копії таблиць з розділу для швидкого пошуку.

### Ключі `ConfigDict` { #reference-keys }

| Ключ | За замовчуванням | Що робить |
|---|---|---|
| `extra` | `"ignore"` (`BaseSettings` — `"forbid"`) | що робити з полями, яких немає в моделі |
| `frozen` | `False` | заборонити присвоєння; зробити модель хешованою |
| `from_attributes` | `False` | приймати об'єкти з атрибутами (рядки ORM, dataclass) |
| `validate_assignment` | `False` | перевіряти значення при `model.field = ...` |
| `str_strip_whitespace` | `False` | обрізати пробіли в усіх рядкових полях |

### Типові помилки { #mistakes-table }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `extra="allow"` у моделі запиту + `Row(**body.model_dump())` | клієнт задає `is_admin` | окрема модель запиту; `"forbid"` або `"ignore"` |
| `Row(**await request.json())` | масове присвоєння без жодної перевірки | тіло — через модель Pydantic |
| розраховувати, що `frozen` захищає вкладені списки | `note.tags.append(...)` працює | `tuple`, `frozenset` |
| `model_copy(update=...)` для зміни замороженої моделі | нове значення не перевіряється | `model_validate({**m.model_dump(), ...})` |
| `hash()` моделі з полем `list` | `TypeError: unhashable type` | хешовані типи полів |
| присвоєння без `validate_assignment` | модель з невірним типом | `validate_assignment=True` або `frozen=True` |
| вкладена модель без `from_attributes` | `model_type` | `from_attributes=True` у кожній |
| лінивий зв'язок в async | `MissingGreenlet` → 500 | `selectinload`; `lazy="raise"` |
| `class Config: orm_mode = True` | у Pydantic 2 не працює | `ConfigDict(from_attributes=True)` |

### Далі, у новинах { #news-hub-table }

| Налаштування | Де | Навіщо |
|---|---|---|
| `frozen=True, str_strip_whitespace=True` | `NewsItem` у `models.py` ([крок 2](../tutorials/02_typing_pydantic/index.md)) | новина, яку перевірив парсер, не змінюється по дорозі до бази; пробіли з HTML обрізаються |
| `from_attributes=True` | `NewsOut`, `SourceOut` в `api.py` ([крок 3](../tutorials/03_sqlalchemy_alembic/index.md)) | відповідь будується з `NewsRow` / `SourceRow` |
| `extra="forbid"` | `NewsAnalysis` в `analysis.py` ([крок 7](../tutorials/07_llm_api/index.md)) | відповідь LLM із зайвим полем — це не те, що ми просили |
| `extra` за замовчуванням (`"ignore"`) | `NewsPatch`, `SourceCreate` | `{"id": 5}` у тілі `PATCH` мовчки ігнорується |

Вивід `config_demo.py` перевірено 2026-12-24 на Pydantic 2.14.4, FastAPI 0.168.4 і SQLAlchemy 2.1.10.

## Що далі { #next }

Ти вже бачив кілька дверей, якими дані заходять у застосунок: тіло запиту, рядок бази, відповідь LLM. Наступне питання — **як не пропустити жодних**: де саме ставити перевірку і що вважати «чужим».

[Де перевіряти дані в застосунку: Pydantic на вході](trust_boundary.md) — усі двері, якими дані заходять у News Hub, і що перевіряється на кожних.

**Джерела:** Pydantic — [Configuration](https://docs.pydantic.dev/latest/api/config/) (`extra`, `frozen`, `from_attributes`, `validate_assignment`), [Models — Extra data](https://docs.pydantic.dev/latest/concepts/models/#extra-data), [Models — Faux immutability](https://docs.pydantic.dev/latest/concepts/models/#faux-immutability), [Models — Arbitrary class instances](https://docs.pydantic.dev/latest/concepts/models/#arbitrary-class-instances); SQLAlchemy — [Asyncio: preventing implicit IO](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html#preventing-implicit-io-when-using-asyncsession), [Relationship loading techniques](https://docs.sqlalchemy.org/en/20/orm/queryguide/relationships.html); [OWASP API3:2023 Broken Object Property Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa3-broken-object-property-level-authorization/).

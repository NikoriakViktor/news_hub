---
title: "Анотації типів у Python: Optional, Annotated, Protocol"
description: "Анотації типів у Python з прикладами: що перевіряє mypy, а що FastAPI і Pydantic, різниця між Optional і необов'язковим полем, Annotated і Protocol."
---

# Анотації типів у Python: Optional, Annotated, Protocol

**Коротко.** Анотація типу каже, яке значення очікується: `def get(note_id: int) -> Note`. Сам Python її не перевіряє, це роблять інші: `mypy` – до запуску, FastAPI і Pydantic – під час запиту. Запис `str | None` дозволяє `null`, але поле стає необов'язковим лише зі значенням за замовчуванням.

> **Що ти винесеш з цього розділу.** Ти знатимеш, що в одної анотації типу два читачі: `mypy` перевіряє код до запуску, а FastAPI і Pydantic перевіряють дані під час запиту. Ти побачиш на запусках, що кожен з них ловить і що пропускає. І ти більше не сплутаєш «поле може бути `null`» з «поле можна не передавати».

## Історія: «необов'язкове» поле, яке вимагають { #story }

Дмитро пише на FastAPI сервер нотаток, Тарас — мобільний застосунок до нього. Першою нотатками користується Олена, мама Дмитра, і вона попросила дві речі: позначати, що важливе, і записувати термін. Дмитро додав у модель нотатки важливість `priority` і термін `due`. Термін є не в кожної нотатки, тож він вирішив зробити його необов'язковим:

```python
due: str | None      # термін: може бути, а може й ні
```

Тарас надсилає нотатку без терміну: `{"title": "Купити молоко", "priority": "normal"}`. Сервер відповідає `422`, а в тілі — `"missing"` для поля `due`.

Тарас пише Дмитрові: «У тебе ж написано `| None`. Чому ти вимагаєш поле, якого немає?» Дмитро перевіряє код програмою `mypy`, і та не має претензій. «Типи правильні, — каже Дмитро. — Мабуть, клієнт щось не так шле».

Того ж дня Тарас пише собі маленьку допоміжну функцію `def double(x: int) -> int` і випадково передає туди рядок. Python не свариться. «Дивно, — думає Тарас. — У сервері анотації перевіряються, а тут — ні?»

Обидві загадки мають одну причину: анотацію читають **різні** читачі, і кожен бачить у ній своє. Розгадку отримаєш [наприкінці](#solution), і до неї ти дійдеш сам.

## Крок 1. Ідея: один напис — два читачі { #idea }

Уяви квиток на потяг: «вагон 5, місце 12». Цей напис читають двоє.

- **Диспетчер** перевіряє розклад і план посадки ще **до** відправлення. Він помітить, що два квитки продано на одне місце. Але самих пасажирів він не бачить.
- **Провідник** стоїть біля дверей вагона і дивиться на **справжній** квиток кожного пасажира, який заходить. Усередині потяга, коли пасажир переходить з вагона у вагон, квитків ніхто не перевіряє.

У Python **анотація типу** — це такий напис: підказка, якого типу змінна, параметр чи результат функції. Наприклад, `def double(x: int) -> int` каже: «`x` — ціле число, результат — теж».

- Диспетчер — це **mypy**: окрема програма, яка читає код до запуску і шукає місця, де код суперечить анотаціям.
- Провідник — це **FastAPI і Pydantic**: вони перевіряють справжні дані під час роботи програми. Але лише «біля дверей»: на вході в маршрут і в полях моделі.
- Усередині звичайних функцій анотацій **ніхто не перевіряє**. Python лише зберігає їх у спеціальному атрибуті `__annotations__`.

??? question "Подумай: що поверне `double("ab")`, якщо `def double(x: int) -> int: return x * 2`? Python кине помилку?"
    Не кине. Ось результат і словник анотацій функції.

    ```text
    --- звичайна функція: анотації не перевіряються
       'abab' {'x': <class 'int'>, 'return': <class 'int'>}
    ```

    Python виконав `"ab" * 2` і отримав `'abab'`. Анотації він зберіг у `double.__annotations__`, але не перевіряв. Перевірки під час роботи (кажуть: **у рантаймі**, від англ. runtime) тут немає. Саме це й помітив Тарас.

## Крок 2. Ментальна модель: хто що читає { #mental-model }

Ось обидва читачі на одній схемі. Анотація завжди потрапляє до `mypy`. А до FastAPI/Pydantic — лише тоді, коли стоїть у «дверях»: у параметрі чи типі відповіді маршруту або в полі моделі.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    A["анотація в коді"] --> M["mypy: до запуску,<br>по всьому коду"]
    A --> P{"де стоїть?"}
    P -->|"параметр або тип відповіді<br>маршруту; поле моделі"| R["FastAPI / Pydantic:<br>перевірка даних під час запиту"]
    P -->|"звичайна функція,<br>змінна"| N["рантайм не перевіряє<br>(лише __annotations__)"]

    class A step
    class P decision
    class M,R success
    class N warning
```

Тепер — сім анотацій, які трапляються найчастіше. Спершу коротко поясню кожен запис, а потім покажу таблицю.

- <code>X &#124; None</code> — «або `X`, або `None`». У JSON `None` пишеться як `null`.
- `list[str]` — список, у якому лише рядки.
- `Literal["a", "b"]` — «лише одне з цих значень». Будь-яке інше значення — помилка.
- `Annotated[T, ...]` — тип `T` плюс **метадані**: додаткові відомості для інших інструментів. Наприклад, `Annotated[str, Field(min_length=1)]` — «рядок, і Pydantic має перевірити, що він не порожній».
- `TypedDict` — словник з **відомими** ключами і типами значень.
- `Protocol` — опис «які методи має мати об'єкт», без наслідування. Підходить будь-який об'єкт, що має ці методи.
- **Тип відповіді** `-> Model` — що повертає функція-маршрут. FastAPI використовує його як `response_model`: модель, через яку проходить відповідь клієнту.

??? question "Подумай: `Annotated[str, Field(min_length=1)]`. Що з цього запису бачить `mypy`, а що — Pydantic?"
    `mypy` бачить лише `str`: метадані йому нецікаві. Pydantic читає метадані й перевіряє довжину. Тому одна анотація працює для обох читачів, і жоден не заважає іншому.

Ось як кожну анотацію бачать обидва читачі:

| Анотація | FastAPI / Pydantic під час роботи | mypy |
|---|---|---|
| <code>X &#124; None</code> | дозволяє `null`; **обов'язковість задає `= None`, а не <code>&#124; None</code>** | вимагає перевірити `None` перед використанням |
| `list[str]` | перевіряє кожен елемент; схема `array` з `items` | перевіряє, що в список кладуть рядки |
| `Literal["a", "b"]` | приймає лише ці значення (`literal_error`); схема `enum` | забороняє інші значення; ловить пропущену гілку |
| `Annotated[T, ...]` | читає метадані: `Query`, `Depends`, `Field`, `AfterValidator` | бачить лише `T`, метадані ігнорує |
| `TypedDict` | перевіряє словник із фіксованими ключами, як модель | перевіряє ключі й типи значень |
| `Protocol` | **не перевіряє**; як тип залежності в `Depends` — працює, бо залежність FastAPI не перевіряє | перевіряє, що об'єкт має потрібні методи |
| тип відповіді `-> Model` | фільтрує й перевіряє відповідь (`response_model`) | перевіряє, що функція повертає `Model` |

Прочитаймо таблицю повільно, рядок за рядком:

- **<code>X &#124; None</code>.** Для Pydantic це «значення може бути `null`». Але **не** «поле можна не передавати». Чи можна поле пропустити, вирішує лише значення за замовчуванням `= None`. Для `mypy` це «перш ніж користуватися значенням, перевір, що воно не `None`».
- **`list[str]`.** Pydantic перевіряє **кожен** елемент списку. У схемі OpenAPI (машинному описі API, з якого FastAPI будує сторінку `/docs`) це `array` з описом елементів `items`.
- **`Literal`.** Pydantic приймає лише перелічені значення, інакше помилка `literal_error`. У схемі це `enum` — список дозволених значень. `mypy` не дасть передати інше значення і помітить, якщо ти забув обробити одне з них.
- **`Annotated`.** Pydantic і FastAPI читають метадані: `Query` (параметр з рядка запиту), `Depends` (залежність), `Field` (обмеження поля), `AfterValidator` (власна перевірка після стандартної). `mypy` бачить лише перший аргумент.
- **`TypedDict`.** Pydantic перевіряє такий словник так само, як модель. `mypy` перевіряє ключі й типи значень у коді.
- **`Protocol`.** Pydantic його **не перевіряє** і схеми з нього не будує. Як тип **залежності** він працює, бо результат залежності FastAPI взагалі не перевіряє.
- **Тип відповіді.** FastAPI пропускає повернене значення через цю модель: перевіряє його й відкидає зайві поля.

## Крок 3. Що бачить рантайм { #runtime }

Перевіримо таблицю запуском. Приклад — [`examples/type_hints/runtime_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/type_hints/runtime_app.py). Це маленький сервер нотаток, як у Дмитра:

```python title="runtime_app.py (фрагмент)"
Priority = Literal["low", "normal", "high"]


class NoteCreate(BaseModel):
    title: Annotated[str, Field(min_length=1)]   # Annotated: тип для mypy + обмеження для Pydantic
    priority: Priority
    remind_at: str | None = None                 # можна не передавати, можна передати null
    due: str | None                              # можна передати null, але НЕ можна не передати
    tags: list[str] = []


@app.post("/notes", status_code=201)
def create_note(note: NoteCreate, notifier: Annotated[Notifier, Depends(get_notifier)]) -> Note:
    row = {"id": len(NOTES) + 1, **note.model_dump(), "secret": "internal"}
    ...
    return row                                   # FastAPI сам зробить Note


@app.get("/raw")
def raw_notes() -> list[dict[str, Any]]:         # тип відповіді без схеми: віддасть усе, що є
    return NOTES
```

Прочитаймо його простими словами:

- `Priority` — псевдонім для `Literal` з трьома рівнями важливості. Його можна використовувати як звичайний тип.
- `NoteCreate` — модель тіла запиту. `remind_at` (коли нагадати) і `due` (термін) мають однаковий тип <code>str &#124; None</code>, але лише в `remind_at` є `= None`. Обидва поки що звичайні рядки: справжні дати з'являться в розділі [URL, email і дати](special_types.md).
- `create_note` повертає словник з полем `secret`, хоча обіцяє `Note`. У `Note` лише `id`, `title`, `priority`.
- `notifier` — залежність з типом `Protocol` `Notifier`. До неї повернемося в [окремому кроці](#protocol).
- `raw_notes` обіцяє «список словників з будь-якими значеннями» (`Any` — особливий тип «що завгодно»).

Скрипт [`runtime_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/type_hints/runtime_demo.py) надсилає запити через тестовий клієнт FastAPI і друкує, що повернулося. Спершу передбач результат, потім розгорни.

??? question "Подумай: `create_note` повертає словник з `"secret": "internal"`. Чи побачить клієнт це поле?"
    Не побачить:

    ```text
       notifier: нова нотатка 'Купити молоко'
    --- POST /notes → 201
       {"id": 1, "title": "Купити молоко", "priority": "normal"}
    ```

    Перший рядок надрукувала залежність `notifier`: вона спрацювала. А у відповіді — лише поля `Note`.

    **`-> Note` — не лише для mypy.** Функція повернула словник з `secret`, а клієнт отримав тільки поля `Note`. FastAPI (з версії 0.89) робить тип відповіді маршруту `response_model`.

??? question "Подумай: клієнт надіслав `priority: "urgent"`. Що відповість сервер?"
    ```text
    --- priority поза Literal → 422
       [["literal_error", ["body", "priority"], "Input should be 'low', 'normal' or 'high'"]]
    ```

    `Literal` пропускає лише три значення. Кожна помилка тут — це три частини: тип помилки (`literal_error`), шлях до поля (`loc`: тіло → `priority`) і повідомлення.

??? question "Подумай: клієнт не надіслав `due` зовсім. Тип — <code>str &#124; None</code>. Що буде?"
    ```text
    --- без due (str | None без = None) → 422
       [["missing", ["body", "due"], "Field required"]]
    ```

    **`due: str | None` без `= None` — обов'язкове поле.** `| None` дозволяє передати `null`, а не пропустити поле. Необов'язковим поле робить лише значення за замовчуванням.

??? question "Подумай: `tags: [1, 2]` при типі `list[str]`. Скільки помилок поверне сервер — одну на список чи по одній на елемент?"
    ```text
    --- tags: [1, 2] → 422
       [["string_type", ["body", "tags", 0], "Input should be a valid string"], ["string_type", ["body", "tags", 1], "Input should be a valid string"]]
    ```

    **`list[str]`** — помилка на кожен елемент окремо, з індексом у `loc`. Клієнт бачить, який саме елемент поганий: `0` і `1`.

??? question "Подумай: у маршруті `GET /notes` параметр `limit: Annotated[int, Query(ge=1, le=50)] = 10`. Клієнт просить `limit=99`. Що буде?"
    ```text
    --- GET /notes?priority=high&limit=99 → 422
       [["less_than_equal", ["query", "limit"], "Input should be less than or equal to 50"]]
    ```

    **`Annotated[int, Query(ge=1, le=50)]`** — обмеження з метаданих спрацювало для query-параметра. `ge` означає «більше або дорівнює», `le` — «менше або дорівнює». `loc` починається з `query`: параметр прийшов з рядка запиту.

??? question "Подумай: а `GET /raw` з типом відповіді `-> list[dict[str, Any]]`? Чи сховається `secret` тепер?"
    ```text
    --- GET /raw (-> list[dict]) → 200
       [{"id": 1, "title": "Купити молоко", "priority": "normal", "remind_at": null, "due": null, "tags": ["дім"], "secret": "internal"}]
    ```

    **`-> list[dict[str, Any]]`** — схеми полів немає, і `secret` пішов клієнту. Тип відповіді фільтрує лише тоді, коли описує поля.

??? question "Подумай: Тарас малює нотатки картками на дошці й надсилає місце картки. Тіло запиту описано `TypedDict` `Point` з полями `x: int` і `y: int`. Маршрут `move` додає одиницю до кожної координати. Клієнт надсилає `{"x": 1, "y": "2"}` — `y` рядком. Що буде? А якщо `y` не надіслати?"
    ```text
    --- POST /points (TypedDict) → 200
       {"x": 2, "y": 3}
    --- POST /points без y → 422
       [["missing", ["body", "y"], "Field required"]]
    ```

    **`TypedDict` як тіло запиту** перевіряється як модель, і `"y": "2"` перетворилось на `2` (нестрогий режим Pydantic). Далі маршрут додав по одиниці: `x` 1 → 2, `y` 2 → 3. Без `y` — `missing`, як у звичайної моделі. Що таке нестрогий режим — у розділі [Pydantic strict mode: чому рядок стає числом і як вимкнути](strict_mode.md).

Ось увесь вивід разом, як його друкує скрипт:

```text
--- POST /notes → 201
   {"id": 1, "title": "Купити молоко", "priority": "normal"}
--- priority поза Literal → 422
   [["literal_error", ["body", "priority"], "Input should be 'low', 'normal' or 'high'"]]
--- без due (str | None без = None) → 422
   [["missing", ["body", "due"], "Field required"]]
--- tags: [1, 2] → 422
   [["string_type", ["body", "tags", 0], "Input should be a valid string"], ["string_type", ["body", "tags", 1], "Input should be a valid string"]]
--- GET /notes?priority=high&limit=99 → 422
   [["less_than_equal", ["query", "limit"], "Input should be less than or equal to 50"]]
--- GET /raw (-> list[dict]) → 200
   [{"id": 1, "title": "Купити молоко", "priority": "normal", "remind_at": null, "due": null, "tags": ["дім"], "secret": "internal"}]
--- POST /points (TypedDict) → 200
   {"x": 2, "y": 3}
--- POST /points без y → 422
   [["missing", ["body", "y"], "Field required"]]
```

Підсумуймо, що показав запуск:

- **`-> Note` — не лише для mypy.** Функція повернула словник з `secret`, а клієнт отримав тільки поля `Note`. FastAPI (з версії 0.89) робить тип відповіді маршруту `response_model`.
- **`-> list[dict[str, Any]]`** — схеми полів немає, і `secret` пішов клієнту.
- **`due: str | None` без `= None` — обов'язкове поле.** `| None` дозволяє передати `null`, а не пропустити поле. Необов'язковим поле робить лише значення за замовчуванням.
- **`list[str]`** — помилка на кожен елемент окремо, з індексом у `loc`.
- **`Annotated[int, Query(ge=1, le=50)]`** — обмеження з метаданих спрацювало для query-параметра.
- **`TypedDict` як тіло запиту** перевіряється як модель, і `"y": "2"` перетворилось на `2` (нестрогий режим Pydantic).

## Крок 4. Що бачить схема OpenAPI { #openapi }

FastAPI будує з анотацій ще й **схему OpenAPI** — машинний опис усього API. З неї генерується сторінка `/docs`, а інші програми за нею генерують клієнтів. Той самий скрипт друкує, що потрапило в схему.

??? question "Подумай: `remind_at: str | None = None` і `due: str | None`. Чим відрізнятимуться їхні описи в схемі?"
    Самі описи — нічим. Різниця лише в списку обов'язкових полів `required`:

    ```text
    --- OpenAPI
       NoteCreate.priority: {"type": "string", "enum": ["low", "normal", "high"], "title": "Priority"}
       NoteCreate.remind_at: {"anyOf": [{"type": "string"}, {"type": "null"}], "title": "Remind At"}
       NoteCreate.due: {"anyOf": [{"type": "string"}, {"type": "null"}], "title": "Due"}
       NoteCreate.tags: {"items": {"type": "string"}, "type": "array", "title": "Tags", "default": []}
       NoteCreate.title: {"type": "string", "minLength": 1, "title": "Title"}
       NoteCreate.required: ['title', 'priority', 'due']
       Point: {"properties": {"x": {"type": "integer", "title": "X"}, "y": {"type": "integer", "title": "Y"}}, "type": "object", "required": ["x", "y"], "title": "Point"}
    ```

`remind_at` і `due` мають однакову схему (`anyOf` з `null`). Різниця лише в `required`, і саме її задає `= None`. `Field(min_length=1)` з `Annotated` став `minLength`, `Literal` — `enum`. Назва поля стала `title` у схемі: `remind_at` → `Remind At`.

Розберімо слова зі схеми:

- `anyOf` — «будь-що з переліченого»: або рядок, або `null`.
- `enum` — список дозволених значень. Так у схемі виглядає `Literal`.
- `minLength` — найменша довжина рядка. Так виглядає `Field(min_length=1)`.
- `items` — опис елементів масиву, `default` — значення за замовчуванням.
- `required` — список полів, без яких запит не пройде.

Тобто клієнт, який читає `/docs`, бачить ту саму відповідь на питання Тараса: `due` є в `required`.

## Крок 5. Що бачить лише mypy { #mypy }

Тепер обернений бік. [`examples/type_hints/mypy_only.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/type_hints/mypy_only.py) — код з помилками, які Python виконує мовчки. Ось він повністю, з номерами рядків, бо `mypy` посилатиметься на них:

```python title="mypy_only.py" linenums="1"
"""Помилки, які бачить лише mypy: python mypy_only.py пройде, mypy --strict mypy_only.py — ні.

    mypy --strict mypy_only.py
"""
from typing import Annotated, Literal, Protocol

from pydantic import Field
from typing_extensions import TypedDict

Priority = Literal["low", "normal", "high"]


class Point(TypedDict):
    x: int
    y: int


class Notifier(Protocol):
    def send(self, text: str) -> None: ...


class EmailNotifier:
    def send(self, text: str, to: str) -> None:      # зайвий обов'язковий параметр — уже не Notifier
        print(f"{to}: {text}")


def notify(notifier: Notifier) -> None:
    notifier.send("готово")


def set_priority(priority: Priority) -> None:
    print("priority:", priority)


def first_letter(name: str | None) -> str:
    return name[0]                                   # name може бути None


def label(priority: Priority) -> str:
    if priority == "low":
        return "колись"
    elif priority == "normal":
        return "звичайна"
    # "high" забули: функція поверне None


Title = Annotated[str, Field(min_length=1)]
bad_title: Title = 42                                # для mypy Annotated[str, ...] — просто str; Field тут нічого не перевіряє


def shout(title: Title) -> str:
    return title.upper()


point: Point = {"x": 1, "yy": 2}                     # одруківка в ключі
set_priority("urgent")                               # не з Literal
print("рантайм пройшов до кінця:", point, label("high"))
notify(EmailNotifier())                              # падає лише тут, у рантаймі: TypeError
```

??? question "Подумай: у файлі шість помилок. Скільки з них Python помітить, коли просто виконає файл?"
    Лише одну, і то в самому кінці:

    ```text
    $ python mypy_only.py
    priority: urgent
    рантайм пройшов до кінця: {'x': 1, 'yy': 2} None
    Traceback (most recent call last):
      ...
    TypeError: EmailNotifier.send() missing 1 required positional argument: 'to'
    ```

    `"urgent"` надруковано, словник з одруківкою створено, `label("high")` повернув `None` замість рядка. Python упав лише тоді, коли дійшов до виклику `send` без потрібного аргументу.

??? question "Подумай: а що скаже `mypy --strict` — ще до запуску?"
    Знайде все:

    ```text
    $ mypy --strict mypy_only.py
    mypy_only.py:36: error: Value of type "str | None" is not indexable  [index]
    mypy_only.py:39: error: Missing return statement  [return]
    mypy_only.py:48: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
    mypy_only.py:55: error: Missing key "y" for TypedDict "Point"  [typeddict-item]
    mypy_only.py:55: error: Extra key "yy" for TypedDict "Point"  [typeddict-unknown-key]
    mypy_only.py:56: error: Argument 1 to "set_priority" has incompatible type "Literal['urgent']"; expected "Literal['low', 'normal', 'high']"  [arg-type]
    mypy_only.py:58: error: Argument 1 to "notify" has incompatible type "EmailNotifier"; expected "Notifier"  [arg-type]
    mypy_only.py:58: note: Following member(s) of "EmailNotifier" have conflicts:
    mypy_only.py:58: note:     Expected:
    mypy_only.py:58: note:         def send(self, text: str) -> None
    mypy_only.py:58: note:     Got:
    mypy_only.py:58: note:         def send(self, text: str, to: str) -> None
    Found 7 errors in 1 file (checked 1 source file)
    ```

    `--strict` — найсуворіший режим `mypy`: кожна функція має мати анотації, і жодного неявного `Any`. Рядок 55 дав дві помилки (немає `y`, зайвий `yy`), тому разом сім.

Зведемо обидва запуски в одну таблицю. Ліворуч — номер рядка, посередині — що побачив `mypy`, праворуч — що зробив Python:

| Рядок | Що зловив mypy | Що зробив Python |
|---|---|---|
| 36 | `name[0]`, де <code>name: str &#124; None</code> | нічого: функцію не викликали з `None` — поки що |
| 39 | `label()` для `Literal` без гілки `"high"` | повернув `None` замість рядка |
| 48 | `bad_title: Annotated[str, Field(min_length=1)] = 42` | нічого: `Field` поза моделлю нічого не перевіряє |
| 55 | одруківка `"yy"` у ключі `TypedDict` | створив словник з одруківкою |
| 56 | `"urgent"` поза `Literal` | надрукував `priority: urgent` |
| 58 | `EmailNotifier` не відповідає `Protocol Notifier` | `TypeError` — лише в момент виклику |

??? question "Подумай: чому для забутої гілки `"high"` у рядку 39 `mypy` пише «Missing return statement», а не щось на кшталт «забули `high`»?"
    `mypy` міркує так: якщо `priority` — це `"high"`, то жодна з умов не спрацює, і функція дійде до кінця. А в кінці немає `return`, хоча функція обіцяє `str`.

Перевірку вичерпності для `Literal` (рядок 39) mypy дає як «Missing return statement»: він бачить, що для `"high"` функція доходить до кінця без `return`. Точніший спосіб — `assert_never(priority)` в останній гілці.

`assert_never` — функція з модуля `typing`. Її ставлять туди, куди код **не повинен** дійти. Якщо якесь значення `Literal` не оброблене, `mypy` покаже помилку саме в цьому рядку і назве пропущене значення.

## Крок 6. `Protocol`: інтерфейс для коду, не для даних { #protocol }

`Protocol` описує, які методи має мати об'єкт, без наслідування: `PrintNotifier` не наслідує `Notifier`, але підходить, бо має `send(text)`. Це перевірка для mypy. Pydantic і FastAPI з ним як зі схемою даних працювати не можуть. Чому — побачиш за хвилину.

Таку перевірку «за формою» називають **структурною типізацією**: важить не родовід класу, а те, які методи в нього є. Звідси спокуса: а що, як описати `Protocol`-ом і дані запиту?

??? question "Подумай: що станеться, якщо поставити `Protocol` полем моделі Pydantic або типом тіла запиту FastAPI?"
    Застосунок навіть не запуститься:

    ```text
    --- Protocol як поле моделі
       PydanticSchemaGenerationError: Unable to generate pydantic-core schema for <class '__main__.Notifier'>. Set `arbitrary_types_allowed=True` in the model_config to ignore this error or implement `__get_pydantic_core_schema__` on your type to fully support it.
    --- Protocol як тіло запиту
       FastAPIError: Invalid args for response field! Hint: check that <class '__main__.Notifier'> is a valid Pydantic field type. ...
    ```

    Повний текст другої помилки довший. Ось він без скорочень, з того самого запуску:

    ```text
       FastAPIError: Invalid args for response field! Hint: check that <class '__main__.Notifier'> is a valid Pydantic field type. If you are using a return type annotation that is not a valid Pydantic field (e.g. Union[Response, dict, None]) you can disable generating the response model from the type annotation with the path operation decorator parameter response_model=None. Read more: https://fastapi.tiangolo.com/tutorial/response-model/
    ```

Обидві помилки — під час оголошення, ще до першого запиту. «Сирий словник у бізнес-логіці» тут не вийде: застосунок просто не запуститься.

Але як тип **залежності** `Protocol` працює: `notifier: Annotated[Notifier, Depends(get_notifier)]` у `create_note` вище. FastAPI не перевіряє, що повертає залежність. Анотація там для mypy і для того, хто читає код. Так у сервері нотаток влаштований `LLMClient` — мовна модель, яку можна підмінити ([справжня мовна модель](../notes_tutorial/19_llm.md)).

Ось як це виглядає в `runtime_app.py`:

```python title="runtime_app.py (фрагмент)"
class Notifier(Protocol):
    def send(self, text: str) -> None: ...


class PrintNotifier:                              # не наслідує Notifier — підходить за формою
    def send(self, text: str) -> None:
        print("   notifier:", text)


def get_notifier() -> Notifier:
    return PrintNotifier()
```

Правило просте: **дані** описує `BaseModel` (або `TypedDict`), а **сервіси й залежності** — `Protocol`.

## Крок 7. `Annotated`: тип першим, метадані — далі { #annotated }

`Annotated` має сувору будову: спершу тип, потім будь-яка кількість метаданих. Що буде, якщо переплутати порядок?

??? question "Подумай: хтось написав `Annotated[Depends(get_db), str]` — метадані першими. А хтось — `Annotated[int]`, без метаданих. Що станеться?"
    Обидва варіанти падають:

    ```text
    --- Annotated з метаданими на першому місці
       AttributeError: 'Depends' object has no attribute '__qualname__'
       Annotated[int]: Annotated[...] should be used with at least two arguments (a type and an annotation).
    ```

`Annotated[Depends(get_db), str]` падає під час оголошення маршруту з незрозумілим `AttributeError`. Порядок завжди `Annotated[тип, метадані...]`. Без метаданих `Annotated` не має сенсу, і Python не дає його створити.

`Annotated` — рекомендований FastAPI спосіб з версії 0.95. Старий запис `limit: int = Query(10, ge=1)` працює й не дає попереджень, але `Annotated` краще: значення за замовчуванням лишається звичайним Python-значенням, і функцію можна викликати поза FastAPI. Те саме з Pydantic: `constr(min_length=3)` у Pydantic 2.13 працює без попереджень, але документація радить `Annotated[str, StringConstraints(...)]` або `Annotated[str, Field(...)]`, бо mypy не розуміє `constr(...)` як тип.

Перевірено й на Pydantic 2.14: `constr` і далі працює без жодного попередження.

```text
--- constr у Pydantic 2
   попереджень: []
   працює: string_too_short
```

Чому ж тоді не `constr`? `constr(min_length=3)` — це **виклик функції** на місці типу. `mypy` не може зрозуміти, який тип вона поверне, і перестає перевіряти поле. `Annotated[str, ...]` для `mypy` — чесний `str`.

## Розгадка історії { #solution }

Повернімось до Дмитра й Тараса.

??? question "Подумай: чому сервер вимагав `due`, хоча там написано `| None`? І чому `mypy` мовчав?"
    Бо `| None` відповідає на інше питання. Воно каже «значення може бути `null`». А «поле можна не передавати» каже лише значення за замовчуванням `= None`. Ти бачив це на запуску: `due` без `= None` дав `missing`, а в схемі опинився в `required`.

    `mypy` мовчав, бо для нього все правильно: тип описано чесно. Помилка не в типах, а в тому, **як Pydantic читає** цей тип. Це бачить лише другий читач.

    Виправлення — одне слово:

    ```python
    due: str | None = None      # можна не передавати, можна передати null
    ```

??? question "Подумай: а чому `double("ab")` пройшов без помилки, хоча в сервері анотації перевіряються?"
    Бо `double` — звичайна функція, а не маршрут і не модель. Провідник стоїть лише біля дверей. Усередині Python анотацій не перевіряє. Тут допоможе `mypy` (до запуску) або `@validate_call` з Pydantic, якщо перевірка потрібна саме під час роботи.

### У сервері нотаток { #notes-annotations }

Ті самі анотації стоять у готовому сервері нотаток, який будується [розділ за розділом](../notes_tutorial/index.md):

| Анотація | Де | Для кого |
|---|---|---|
| <code>X &#124; None</code> | `NoteUpdate` (`title`, `done`, `content`) і фільтр <code>done: bool &#124; None = None</code> у списку ([CRUD](../notes_tutorial/04_crud.md)) | FastAPI: поле можна не передавати; mypy змушує перевірити `None` |
| тип відповіді `-> Note`, `-> list[Note]` | усі маршрути нотаток ([створення нотатки](../notes_tutorial/03_writing.md)) | FastAPI (`response_model`), mypy |
| `Annotated[..., Depends(...)]` | `SessionDep`, `StorageDep`, `NoteDep`, `CurrentUser` ([залежності](../notes_tutorial/06_dependencies.md)) | FastAPI |
| `Protocol LLMClient` | `llm.py`: справжня модель і підставна для тестів, без спільного базового класу ([мовна модель](../notes_tutorial/19_llm.md)) | лише mypy; FastAPI бачить його в `Depends` і не перевіряє |

### Далі, у новинах { #news-hub }

News Hub — складніший проєкт цієї книги: він збирає новини з чужих сайтів. Анотації там ті самі, лише дверей більше. Ось де працює кожна й для якого читача вона там стоїть:

| Анотація | Де | Для кого |
|---|---|---|
| `TypedDict RawNews` | `parser.py`: новина так, як її дає HTML, лише рядки ([крок 2](../tutorials/02_typing_pydantic/index.md)) | mypy в парсері; Pydantic — у `snapshot.py` через `TypeAdapter(list[RawNews])` |
| `Literal` | `ScrapeRequest.source`/`mode`, `NewsItem.lang`, `JobStatus.status`, теми й тональність аналізу LLM | FastAPI (`422` і `enum` у `/docs`), mypy |
| <code>X &#124; None</code> | <code>published_time: time &#124; None</code> — у 31 зі 168 новин часу немає | mypy змушує перевірити `None` |
| `Annotated[..., Depends(...)]` | `SessionDep`, `RedisDep`, `LLMDep` у `api.py` | FastAPI |
| `Protocol LLMClient` | `llm.py`: `GeminiClient`, `AnthropicClient`, `FakeLLM` для тестів — без спільного базового класу | лише mypy; FastAPI бачить його в `Depends` і не перевіряє |

Крок 2 показує різницю на парсері: [`before_dict.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/examples/before_dict.py) з `list[dict]` і [`after_typed.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/examples/after_typed.py) з `RawNews` і `NewsItem`.

??? question "Подумай: в `after_typed.py` функція `headline` читає `item["titel"]` (одруківка), а `hour` — `item.published_time.hour`. Що з цього знайде `mypy --strict`?"
    Обидві помилки, і ще одну:

    ```text
    $ mypy --strict examples/after_typed.py
    examples/after_typed.py:7: error: Returning Any from function declared to return "str"  [no-any-return]
    examples/after_typed.py:7: error: TypedDict "RawNews" has no key "titel"  [typeddict-item]
    examples/after_typed.py:7: note: Did you mean "title"?
    examples/after_typed.py:11: error: Item "None" of "time | None" has no attribute "hour"  [union-attr]
    Found 3 errors in 1 file (checked 1 source file)
    ```

    Третя помилка — наслідок першої. Ключа `"titel"` немає, тож `mypy` не знає типу значення і вважає його `Any`. А функція обіцяє `str`, і `--strict` це помічає.

З `dict` ту саму одруківку `"titel"` mypy пропускає.

## Пастки { #mistakes }

Кожна пастка тут — анотація, яку прочитали не тим читачем. Спробуй передбачити наслідок.

### Справа 1: «список чого завгодно» { #bare-list }

У моделі написано `items: list` — без того, що всередині.

??? question "Подумай: що Pydantic прийме в таке поле? І що побачить клієнт у `/docs`?"
    Будь-що:

    ```text
    --- bare list
       [1, 'a', None] {'items': {}, 'title': 'Items', 'type': 'array'}
    ```

    Число, рядок і `None` в одному списку. У схемі `items: {}` — «елементи будь-які». Клієнт не знає, що надсилати.

    **Правило:** завжди вказуй тип елементів: `list[str]`.

### Справа 2: `TypedDict` з `typing` на старому Python { #runtime-gotchas }

У двох пастках рантайму код виглядає правильно, а ламається лише на певній версії чи в певному місці. Перша — `TypedDict` з модуля `typing`, а не з `typing_extensions`.

**`TypedDict` з `typing` на Python < 3.12:**

??? question "Подумай: той самий клас `Point(TypedDict)` з `from typing import TypedDict`. Що скаже Pydantic на Python 3.10 і на 3.12?"
    ```text
    (3, 10) PydanticUserError Please use `typing_extensions.TypedDict` instead of `typing.TypedDict` on Python < 3.12.
    (3, 12) {'x': 1}
    ```

    На 3.10 — помилка, на 3.12 — працює (і рядок `"1"` став числом `1`). Повний текст помилки на 3.10 має ще посилання:

    ```text
    For further information visit https://errors.pydantic.dev/2.14/u/typed-dict-version
    ```

Тому в `runtime_app.py` і в News Hub `TypedDict` імпортовано з `typing_extensions` — так код працює на будь-якій версії.

`typing_extensions` — пакет, який приносить нові можливості `typing` на старіші версії Python. Pydantic встановлює його сам.

### Справа 3: модель, яка стала query-параметром { #future-annotations }

**`from __future__ import annotations` і клас усередині функції.** З цим імпортом анотації зберігаються рядками, і FastAPI шукає `NoteCreate` за назвою в глобальній області модуля. Клас, оголошений усередині функції, він не знаходить. Помилки при цьому немає, параметр просто стає іншим:

```python title="future_gotcha.py (фрагмент)"
from __future__ import annotations
...
def make_app() -> FastAPI:
    class NoteCreate(BaseModel):
        title: str
    app = FastAPI()
    @app.post("/notes")
    def create_note(note: NoteCreate) -> NoteCreate:
        return note
    return app
```

??? question "Подумай: клієнт надсилає правильне тіло `{"title": "Купити молоко"}`. Що відповість сервер?"
    ```text
    $ python future_gotcha.py
    422 {"detail":[{"type":"missing","loc":["query","note"],"msg":"Field required","input":null}]}
    ```

Тіло запиту правильне, але FastAPI чекає `note` у **query**. Моделі для маршрутів оголошують на рівні модуля — тоді анотації-рядки знаходяться.

Чому так? FastAPI вирішує, звідки брати параметр, за його типом. Модель — з тіла, простий тип — з рядка запиту. Тут FastAPI бачить рядок `"NoteCreate"`, не знаходить такої назви в модулі, і не розпізнає модель. А нерозпізнаний тип він вважає простим.

### Справа 4: сортування, яке приймає що завгодно { #sort-literal }

Параметр сортування списку описано як `sort: str`, і код підставляє його в запит до бази.

??? question "Подумай: чим це загрожує, і яка анотація закриває дірку ще до твого коду?"
    `str` пропускає будь-яке значення, і воно доходить до коду, що будує запит до бази. `Literal["title", "-title"]` дозволяє лише два значення: решту FastAPI відкине з `422`, і в `/docs` клієнт побачить `enum`.

    **Правило:** все, що стає частиною запиту до бази (поле сортування, напрям, назва таблиці), — `Literal`. Докладніше — у розділі [Колекції](../01_http_and_rest/collections.md).

### Усі пастки разом { #mistakes-summary }

Ось ці справи, а також помилки з кроків вище, — в одній таблиці:

| Помилка | Наслідок | Як правильно |
|---|---|---|
| <code>x: str &#124; None</code> і чекати, що поле необов'язкове | `422 Field required` | <code>x: str &#124; None = None</code> |
| `items: list` без параметра | будь-які елементи; у схемі `items: {}` | `list[str]` |
| `-> list[dict]` або `-> dict` у маршруті | клієнт отримує всі поля, включно зі службовими | `-> list[Note]` |
| `Protocol` як поле моделі чи тіло | застосунок не запускається | `BaseModel` для даних; `Protocol` — для залежностей і сервісів |
| `Annotated[Depends(...), T]` | `AttributeError` під час оголошення | `Annotated[T, Depends(...)]` |
| `Annotated[str, Field(...)]` у звичайній функції | нічого не перевіряється | `@validate_call` або модель |
| `typing.TypedDict` на Python 3.10–3.11 | `PydanticUserError` | `typing_extensions.TypedDict` |
| модель усередині функції з `from __future__ import annotations` | тіло стає query-параметром, `422` | моделі — на рівні модуля |
| `str` для параметра сортування | будь-яке значення доходить до коду, що будує запит до бази | `Literal["title", "-title"]` ([Колекції](../01_http_and_rest/collections.md)) |

## Налагодження { #debugging }

Коли анотація «не спрацювала», спершу з'ясуй, **який читач** мав її прочитати:

- **`/docs` або `/openapi.json`** — найшвидший спосіб побачити, як FastAPI зрозумів параметр: `in: query` замість тіла одразу видно.
- **`422` з `loc: ["query", ...]` для того, що мало бути тілом** — тип не розпізнано як модель: див. `from __future__ import annotations` вище.
- **`reveal_type(x)`** у коді й `mypy` покаже, який тип бачить mypy; `typing.get_type_hints(func, include_extras=True)` — що бачить рантайм, разом з метаданими `Annotated`.
- **`mypy --strict`** у CI ловить те, що тести можуть пропустити: `None`, одруківки в ключах, невідповідність `Protocol`.

## Безпека { #security }

Анотації — це й частина захисту, якщо знати, хто їх перевіряє:

- **Тип відповіді маршруту — фільтр полів.** `-> Note` гарантує, що пароль чи службове поле не підуть клієнту, навіть якщо функція їх повернула. `dict` такої гарантії не дає.
- **`Literal` для всього, що стає частиною запиту до бази**: поле сортування, напрям, назва таблиці. Список дозволених значень перевіряє FastAPI до твого коду.
- **mypy не захищає від даних ззовні.** Анотація `note: Point` у звичайній функції нічого не перевіряє під час роботи. Дані з мережі, файлу чи LLM проходять через модель Pydantic або `TypeAdapter`: так у News Hub перевіряють збережений знімок новин.

## Підсумок { #summary }

1. **В анотації два читачі.** `mypy` перевіряє код до запуску. FastAPI і Pydantic перевіряють дані під час роботи, але лише в маршрутах і моделях.
2. **У звичайній функції анотації ніхто не перевіряє** під час роботи. `double("ab")` повертає `'abab'`.
3. **`| None` — про `null`, `= None` — про обов'язковість.** Поле без значення за замовчуванням обов'язкове.
4. **Тип відповіді маршруту — фільтр.** `-> Model` відкидає зайві поля, `-> dict` — ні.
5. **`Protocol` — для сервісів, `BaseModel` — для даних.** `Annotated` — завжди тип першим.

## Перевір себе { #questions }

1. Чим `x: str | None` відрізняється від `x: str | None = None` для FastAPI?
2. Що FastAPI робить з типом відповіді `-> Note`, крім підказки для mypy?
3. Чому `Protocol` не можна використати як тип тіла запиту, але можна як тип залежності?
4. Що бачить mypy в `Annotated[str, Field(min_length=1)]`?
5. Як mypy показує, що для одного зі значень `Literal` забули гілку?
6. Чому `TypedDict` краще імпортувати з `typing_extensions`?
7. Чому з `from __future__ import annotations` модель, оголошена в функції, стає query-параметром?

??? success "Відповіді"

    1. Перше — обов'язкове поле, яке можна передати як `null`; друге — необов'язкове.
    2. Використовує як `response_model`: перевіряє відповідь і відкидає поля, яких у моделі немає.
    3. Для тіла потрібна схема даних, а `Protocol` описує методи; FastAPI падає під час оголошення. Результат залежності FastAPI не перевіряє, тож там анотація — лише для mypy.
    4. Просто `str`; метадані ігнорує.
    5. «Missing return statement»: функція для пропущеного значення доходить до кінця без `return`. Точніше — `assert_never` в останній гілці.
    6. Pydantic приймає `typing.TypedDict` лише на Python 3.12+; `typing_extensions` працює на будь-якій версії.
    7. Анотація стає рядком `"NoteCreate"`, FastAPI не знаходить такої назви в модулі й не розпізнає модель, тож вважає параметр query.

## Довідка { #reference }

Копії таблиць з розділу для швидкого пошуку.

### Хто що читає { #reference-readers }

| Анотація | FastAPI / Pydantic під час роботи | mypy |
|---|---|---|
| <code>X &#124; None</code> | дозволяє `null`; **обов'язковість задає `= None`, а не <code>&#124; None</code>** | вимагає перевірити `None` перед використанням |
| `list[str]` | перевіряє кожен елемент; схема `array` з `items` | перевіряє, що в список кладуть рядки |
| `Literal["a", "b"]` | приймає лише ці значення (`literal_error`); схема `enum` | забороняє інші значення; ловить пропущену гілку |
| `Annotated[T, ...]` | читає метадані: `Query`, `Depends`, `Field`, `AfterValidator` | бачить лише `T`, метадані ігнорує |
| `TypedDict` | перевіряє словник із фіксованими ключами, як модель | перевіряє ключі й типи значень |
| `Protocol` | **не перевіряє**; як тип залежності в `Depends` — працює, бо залежність FastAPI не перевіряє | перевіряє, що об'єкт має потрібні методи |
| тип відповіді `-> Model` | фільтрує й перевіряє відповідь (`response_model`) | перевіряє, що функція повертає `Model` |

### Типові помилки { #mistakes-table }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| <code>x: str &#124; None</code> і чекати, що поле необов'язкове | `422 Field required` | <code>x: str &#124; None = None</code> |
| `items: list` без параметра | будь-які елементи; у схемі `items: {}` | `list[str]` |
| `-> list[dict]` або `-> dict` у маршруті | клієнт отримує всі поля, включно зі службовими | `-> list[Note]` |
| `Protocol` як поле моделі чи тіло | застосунок не запускається | `BaseModel` для даних; `Protocol` — для залежностей і сервісів |
| `Annotated[Depends(...), T]` | `AttributeError` під час оголошення | `Annotated[T, Depends(...)]` |
| `Annotated[str, Field(...)]` у звичайній функції | нічого не перевіряється | `@validate_call` або модель |
| `typing.TypedDict` на Python 3.10–3.11 | `PydanticUserError` | `typing_extensions.TypedDict` |
| модель усередині функції з `from __future__ import annotations` | тіло стає query-параметром, `422` | моделі — на рівні модуля |
| `str` для параметра сортування | будь-яке значення доходить до коду, що будує запит до бази | `Literal["title", "-title"]` ([Колекції](../01_http_and_rest/collections.md)) |

### У новинах: News Hub { #news-hub-table }

| Анотація | Де | Для кого |
|---|---|---|
| `TypedDict RawNews` | `parser.py`: новина так, як її дає HTML, лише рядки ([крок 2](../tutorials/02_typing_pydantic/index.md)) | mypy в парсері; Pydantic — у `snapshot.py` через `TypeAdapter(list[RawNews])` |
| `Literal` | `ScrapeRequest.source`/`mode`, `NewsItem.lang`, `JobStatus.status`, теми й тональність аналізу LLM | FastAPI (`422` і `enum` у `/docs`), mypy |
| <code>X &#124; None</code> | <code>published_time: time &#124; None</code> — у 31 зі 168 новин часу немає | mypy змушує перевірити `None` |
| `Annotated[..., Depends(...)]` | `SessionDep`, `RedisDep`, `LLMDep` у `api.py` | FastAPI |
| `Protocol LLMClient` | `llm.py`: `GeminiClient`, `AnthropicClient`, `FakeLLM` для тестів — без спільного базового класу | лише mypy; FastAPI бачить його в `Depends` і не перевіряє |

Виводи `runtime_demo.py`, `mypy_only.py`, `future_gotcha.py` і `mypy --strict` перевірено 2026-12-24 на FastAPI 0.168.4, Pydantic 2.14.4 і mypy 2.5 (Python 3.12). Випадок `TypedDict` на Python 3.10 і вивід mypy для `after_typed.py` — із запуску 2026-12-10.

## Що далі { #next }

Тепер ти знаєш, що Pydantic перевіряє дані лише в моделях і маршрутах. Природне наступне питання — **як влаштована сама модель**: як вона приймає словник, JSON чи рядок бази, як віддає дані назад і що змінилося після Pydantic 1. Це — [Pydantic BaseModel: Field, model_validate і model_dump](pydantic_models.md).

**Джерела:** [Python — typing](https://docs.python.org/3/library/typing.html); PEP [604](https://peps.python.org/pep-0604/) (`X | Y`), [585](https://peps.python.org/pep-0585/) (`list[str]`), [586](https://peps.python.org/pep-0586/) (`Literal`), [589](https://peps.python.org/pep-0589/) (`TypedDict`), [593](https://peps.python.org/pep-0593/) (`Annotated`), [544](https://peps.python.org/pep-0544/) (`Protocol`), [563](https://peps.python.org/pep-0563/) (`from __future__ import annotations`); FastAPI — [Python Types Intro](https://fastapi.tiangolo.com/python-types/), [Response Model — Return Type](https://fastapi.tiangolo.com/tutorial/response-model/), [Query Parameters and String Validations](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/); Pydantic — [Types](https://docs.pydantic.dev/latest/concepts/types/), [Fields](https://docs.pydantic.dev/latest/concepts/fields/), [Standard Library Types — TypedDict](https://docs.pydantic.dev/latest/api/standard_library_types/); [mypy — Protocols and structural subtyping](https://mypy.readthedocs.io/en/stable/protocols.html), [Literal types — exhaustiveness checking](https://mypy.readthedocs.io/en/stable/literal_types.html#exhaustiveness-checking).

---
title: "Pydantic ValidationError: як прочитати і показати помилку"
description: "Що означає ValidationError у Pydantic: ключі loc, msg, type та input, як зробити зрозумілі повідомлення для форми і чому помилка дає 500 замість 422."
---

# Pydantic ValidationError: як прочитати і показати помилку

**Коротко.** `ValidationError` містить список помилок: `loc` показує поле, `type` – код для програми, `msg` – текст. Отримай його через `e.errors()` і переклади за `type`. Не віддавай клієнту `input`, бо там може бути пароль. Якщо модель створює твій власний код, помилка дасть `500`, а не `422`.

> **Що ти винесеш з цього розділу.** Ти знатимеш, з чого складається кожна помилка перевірки Pydantic і який її ключ для чого: для програми, для людини чи «обережно, витік». Ти напишеш обробник, який перетворює список помилок на зрозумілі українські повідомлення під полями форми. І ти побачиш, коли `ValidationError` стає не `422`, а `500`, і як цього уникнути.

## Історія: форма, яка говорить англійською { #problem }

Тарас робить вебверсію свого застосунку: форму нотатки зі списком покупок, якою користуватиметься Олена. Бекенд Дмитра на FastAPI вже перевіряє дані. Коли щось не так, він відповідає `422` і довгим списком англійською: `"Input should be greater than or equal to 1"`. Олена не розуміє, що виправляти.

Тарас просить Дмитра: «Дай мені помилки по полях і українською». Дмитро пише власний обробник і віддає `JSONResponse({"errors": exc.errors()})`. Обробник падає з `500`. Дмитро обходить це, але за тиждень знаходить у журналах паролі користувачів відкритим текстом. А ендпоінт імпорту нотаток, де модель перевіряється всередині коду, на погані дані відповідає `500 Internal Server Error`, хоча мав би `422`.

Три різні проблеми — і в усіх одне джерело: Дмитро не знав, що саме лежить усередині `ValidationError`. Розберемо його по ключах. Розгадку отримаєш [наприкінці](#solution).

## Ідея: акт техогляду { #idea }

Уяви техогляд автомобіля. Майстер перевіряє все й лише потім видає акт. Він не зупиняється на першій несправності: інакше ти їздив би на техогляд п'ять разів.

Кожен рядок акта має кілька колонок:

1. **Код несправності** — `B-204`. Його розуміє комп'ютер сервісу і будь-який інший майстер.
2. **Вузол** — «передня ліва гальмівна колодка». Точне місце.
3. **Опис** — короткий текст для майстра, професійною мовою.
4. **Що виміряли** — «товщина 1 мм».
5. **Норма** — «не менше 3 мм».

Власникові авто майстер не показує код `B-204`. Він каже: «Передня ліва колодка: замініть, лишилось 1 мм із 3». Цю фразу він склав з коду, вузла й норми.

??? question "Подумай: акт техогляду лежить на столі в приймальні. Яка з п'яти колонок може бути небезпечною, якщо її побачить сторонній?"
    «Що виміряли». У ній — фактичні дані про твоє авто. У техогляді це «1 мм», а в помилці форми входу це був би твій пароль: значення, яке не пройшло перевірку.

    Помилка Pydantic влаштована так само, як рядок акта. І колонка «що виміряли» там теж є. Вона й стала причиною паролів у журналі Дмитра.

## Ментальна модель { #mental-model }

Коли дані не пройшли перевірку, Pydantic не зупиняється на першій помилці: він збирає всі й кидає один `ValidationError`. Кожна помилка — словник з кількох ключів. Частина з них для програми (`type`, `loc`), частина для людини (`msg`), а частина небезпечна (`input`, `ctx`). FastAPI віддає цей список клієнту як є, англійською і разом з тим, що клієнт надіслав.

| Ключ | Що це | Для кого | Обережно |
|---|---|---|---|
| `type` | машинний код: `missing`, `string_too_short`, `greater_than_equal`, `value_error`… | програма: за ним перекладають і перевіряють у тестах | стабільний між версіями, на відміну від `msg` |
| `loc` | шлях до поля: `("items", 1, "qty")`; у FastAPI першим іде джерело — `body`, `query`, `path`, `header`, `cookie` | програма: до якого поля форми прив'язати | `()` або `("body",)` — помилка всієї моделі |
| `msg` | повідомлення англійською | розробник | для `ValueError` — з префіксом «Value error, » |
| `input` | значення, яке не пройшло | налагодження | **паролі й токени**; `bytes` після `model_validate_json` |
| `ctx` | параметри правила: `{"ge": 1}`, `{"min_length": 12}`, `{"pattern": ...}` | переклад повідомлень | для `ValueError` — `{"error": ValueError(...)}`, об'єкт, а не JSON |
| `url` | посилання на документацію типу помилки | розробник | FastAPI його не віддає |

Порівняймо з актом техогляду:

- **`type`** — код несправності. Не змінюється між версіями Pydantic, тож за ним можна перекладати і перевіряти в тестах.
- **`loc`** (від location, «місце») — вузол. Це кортеж: назви полів і номери елементів у списках. `("items", 1, "qty")` означає «поле `qty` другого елемента списку `items`» (нумерація з нуля).
- **`msg`** — опис для майстра. Англійською, і текст може змінитися з новою версією Pydantic.
- **`input`** — що виміряли. Саме значення, яке не пройшло. Тут можуть бути паролі.
- **`ctx`** (від context) — норма. Параметри правила: `{"ge": 1}` означає «не менше 1».
- **`url`** — посилання на сторінку документації про цей тип помилки.

Ще одна річ, яку треба знати: **хто** кидає помилку і що з нею буде. У FastAPI є три різні винятки:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;

    A["параметри й тіло маршруту"] -->|"FastAPI перевіряє сам"| R["RequestValidationError → 422"]
    B["Model.model_validate(...)<br>у твоєму коді"] -->|"ніхто не перехопив"| P["pydantic.ValidationError → 500"]
    C["відповідь не пройшла response_model"] --> S["ResponseValidationError → 500"]

    class A,B,C step
    class R success
    class P,S error
```

- **`RequestValidationError`** — FastAPI сам перевірив параметри й тіло запиту, і вони не пройшли. Винен клієнт: `422`.
- **`pydantic.ValidationError`** — модель перевіряв твій код. FastAPI не знає, звідки ці дані, тож не перехоплює виняток: `500`.
- **`ResponseValidationError`** — відповідь сервера не відповідає `response_model`. Винен сервер: `500`.

??? question "Подумай: чому FastAPI не перетворює кожен `pydantic.ValidationError` на `422` автоматично? Це ж здавалося б зручніше."
    Бо `422` означає «клієнте, виправ свій запит». А `ValidationError` у твоєму коді може прийти з будь-якого джерела: рядок з бази, відповідь іншого сервісу, відповідь LLM. Якщо не пройшли дані сервера, клієнт нічого не виправить. Чесна відповідь тоді — `5xx`. FastAPI не може вгадати, звідки дані, тож вирішувати тобі.

## Усі ключі на прикладі { #structure }

Подивимось на справжні помилки. Код — [`examples/pydantic_v2/validation_error_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/validation_error_demo.py):

```python title="validation_error_demo.py (фрагмент)"
class Item(BaseModel):                               # пункт списку в нотатці
    text: str = ""
    color: str = Field(pattern=r"^#[0-9a-f]{6}$")
    qty: int = Field(ge=1, le=1000)


class NoteCreate(BaseModel):
    title: str
    items: list[Item] = Field(min_length=1)
    tag: str | None = None
    # title: field_validator → ValueError("назва з самих пробілів")
    # tag: field_validator → PydanticCustomError("tag_unknown", "Тега «{tag}» немає", {"tag": value})
```

Що тут перевіряється:

- **`color`** (кольорова позначка пункту) — шаблон `^#[0-9a-f]{6}$`: `#` і шість шістнадцяткових цифр. Наприклад, `#cc0033`.
- **`qty`** (кількість) — від 1 до 1000.
- **`items`** — список пунктів, щонайменше один.
- **`title`** — власний валідатор кидає `ValueError`, якщо в назві самі пробіли.
- **`tag`** — власний валідатор кидає `PydanticCustomError`: помилку з **власним** кодом `tag_unknown`.

Скрипт перевіряє нотатку з чотирма проблемами: `title` — два пробіли; перший пункт правильний (буряк, `#cc0033`, 5 штук); другий має `color="білий"` і `qty=0`; тег — `"дача"`, а такого тегу немає.

??? question "Подумай: скільки помилок буде і який `loc` матиме помилка кількості в другому пункті?"
    Чотири: `title`, `color` другого пункту, `qty` другого пункту і `tag`. Шлях до кількості — `('items', 1, 'qty')`: поле `items`, елемент з номером 1 (другий, бо рахуємо з нуля), поле `qty`.

```text
--- 1. exc.errors(): усі ключі
   title='NoteCreate' error_count=4
   {'type': 'value_error', 'loc': ('title',), 'msg': 'Value error, назва з самих пробілів', 'input': '  ', 'ctx': {'error': ValueError('назва з самих пробілів')}, 'url': 'https://errors.pydantic.dev/2.14/v/value_error'}
   {'type': 'string_pattern_mismatch', 'loc': ('items', 1, 'color'), 'msg': "String should match pattern '^#[0-9a-f]{6}$'", 'input': 'білий', 'ctx': {'pattern': '^#[0-9a-f]{6}$'}, 'url': 'https://errors.pydantic.dev/2.14/v/string_pattern_mismatch'}
   {'type': 'greater_than_equal', 'loc': ('items', 1, 'qty'), 'msg': 'Input should be greater than or equal to 1', 'input': 0, 'ctx': {'ge': 1}, 'url': 'https://errors.pydantic.dev/2.14/v/greater_than_equal'}
   {'type': 'tag_unknown', 'loc': ('tag',), 'msg': 'Тега «дача» немає', 'input': 'дача', 'ctx': {'tag': 'дача'}}
```

- **`loc` для вкладених даних** — шлях з індексом списку: `('items', 1, 'qty')`. Перший пункт правильний, тож помилок для `items.0` немає.
- **`ValueError` з валідатора** дає загальний `type: value_error`, а сам об'єкт винятку кладе в `ctx.error`.
- **`PydanticCustomError`** дає власний `type` (`tag_unknown`) і `ctx` з параметрами повідомлення. За таким кодом фронтенд може розрізнити помилки, а не розбирати текст. `url` для власних типів немає.
- `exc.title` — назва моделі, `exc.error_count()` — кількість помилок.

??? question "Подумай: у першій помилці `ctx` — це `{'error': ValueError('назва з самих пробілів')}`. Чим це загрожує, якщо віддати список помилок як JSON?"
    `ValueError(...)` — це об'єкт Python, а не рядок чи число. JSON не вміє його записати. Спроба перетворити такий список на JSON впаде. Саме це сталося з першим обробником Дмитра. Перевіримо в наступному розділі.

## Що можна викинути і що падає { #serialize }

Метод `exc.errors()` має три параметри, які прибирають частину ключів: `include_url`, `include_context`, `include_input`. А ще є два способи отримати JSON: стандартний `json.dumps(...)` і вбудований `exc.json()`. Скрипт пробує всі.

```text
--- 2. errors(include_url=False, include_context=False, include_input=False)
   {'type': 'value_error', 'loc': ('title',), 'msg': 'Value error, назва з самих пробілів'}
   {'type': 'string_pattern_mismatch', 'loc': ('items', 1, 'color'), 'msg': "String should match pattern '^#[0-9a-f]{6}$'"}
   {'type': 'greater_than_equal', 'loc': ('items', 1, 'qty'), 'msg': 'Input should be greater than or equal to 1'}
   {'type': 'tag_unknown', 'loc': ('tag',), 'msg': 'Тега «дача» немає'}
--- 3. json.dumps(exc.errors()) і exc.json()
   json.dumps: Object of type ValueError is not JSON serializable
   exc.json(): [{"type":"value_error","loc":["title"],"msg":"Value error, назва з самих пробілів","input":"  ","ctx":{"error" ...
--- 4. input — bytes, якщо перевіряли model_validate_json(bytes)
   json_invalid loc=() input=b'{"title": "TODO"'
```

Розберемо три частини виводу:

1. **Без `url`, `ctx` і `input`** лишаються тільки `type`, `loc` і `msg`. Такий список безпечно віддавати і легко перетворити на JSON.
2. **`json.dumps`** падає: `ValueError` у `ctx` не серіалізується. **Серіалізація** — перетворення об'єкта на текст (тут — на JSON). А `exc.json()` справляється: він сам перетворює об'єкт винятку на рядок.
3. **`model_validate_json(bytes)`** — перевірка, де вхід — сирі байти JSON. Тут JSON обірваний (немає закривальної дужки), тож помилка `json_invalid`. А в `input` лежать ті самі сирі байти `b'...'`, і це теж не JSON.

- **`exc.errors()` не можна просто покласти в `json.dumps` чи `JSONResponse`**: `ctx.error` — об'єкт винятку. Варіанти: `exc.json()`, `jsonable_encoder(exc.errors())` (FastAPI так робить і перетворює виняток на `{}`) або `include_context=False`.
- **`model_validate_json(bytes)`** кладе в `input` сирі `bytes` — теж не JSON. Для таких місць викликають `error.errors(include_url=False, include_context=False, include_input=False)`.

## Повідомлення для людини { #friendly }

Фронтенду потрібна не таблиця помилок, а текст під кожним полем, мовою користувача. `type` і `ctx` дають усе для перекладу. Це точно те, що робить майстер на техогляді: з коду й норми складає фразу для власника.

```python title="validation_error_demo.py (фрагмент)"
UK = {
    "missing": "Обов'язкове поле",
    "string_too_short": "Щонайменше {min_length} символів",
    "string_pattern_mismatch": "Не відповідає формату",
    "greater_than_equal": "Має бути не менше {ge}",
    "less_than_equal": "Має бути не більше {le}",
    "too_short": "Потрібно щонайменше {min_length} елемент(и)",
    "int_parsing": "Має бути цілим числом",
}


def to_user(errors: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Помилки → {"поле": ["повідомлення українською"]}; без input, без внутрішніх об'єктів."""
    result: dict[str, list[str]] = {}
    for error in errors:
        loc = [str(part) for part in error["loc"] if part not in ("body", "query", "path", "header", "cookie")]
        field = ".".join(loc) or "__all__"
        template = UK.get(error["type"])
        message = template.format(**error.get("ctx", {})) if template else error["msg"].removeprefix("Value error, ")
        result.setdefault(field, []).append(message)
    return result


@app.exception_handler(RequestValidationError)
async def friendly(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse({"errors": to_user(exc.errors())}, status_code=422)
```

Рядок за рядком:

1. **`UK`** — словник перекладів: код помилки → шаблон фрази. У шаблоні `{ge}`, `{min_length}` — місця для параметрів з `ctx`.
2. **`loc = [...]`** — шлях до поля без джерела (`body`, `query`…). Номери списків перетворюються на рядки.
3. **`field = ".".join(loc) or "__all__"`** — шлях через крапку: `items.1.qty`. Порожній шлях (помилка всієї моделі) — `__all__`.
4. **`template.format(**error.get("ctx", {}))`** — підставити параметри в шаблон: «Має бути не менше {ge}» + `{"ge": 1}` = «Має бути не менше 1».
5. **Якщо перекладу немає** — взяти англійський `msg` і прибрати префікс «Value error, ». Так власні повідомлення з `ValueError` (вони вже українською) теж працюють.
6. **`@app.exception_handler(RequestValidationError)`** — реєструє цей обробник для всіх помилок перевірки запиту.

??? question "Подумай: у відповіді обробника є лише назва поля й повідомлення. Чого там свідомо немає?"
    Немає `input` і `ctx`. Отже, ні пароль, ні об'єкт винятку туди не потраплять. І JSON-серіалізація не впаде.

Ось три запити через цей обробник:

```text
--- 5. обробник RequestValidationError: повідомлення для людини
   POST /notes → {'errors': {'title': ['назва з самих пробілів'], 'items.1.color': ['Не відповідає формату'], 'items.1.qty': ['Має бути не менше 1'], 'tag': ['Тега «дача» немає']}}
   GET /search → {'errors': {'limit': ['Має бути цілим числом'], 'x-request-id': ['Щонайменше 8 символів']}}
   POST /users → {'errors': {'password': ['Щонайменше 12 символів']}}
```

- **`POST /notes`** — та сама нотатка з чотирма помилками. Кожна тепер під своїм полем і українською.
- **`GET /search`** — помилки не з тіла, а з query-параметра (`limit=x`) і заголовка (`X-Request-ID: 1`).
- **`POST /users`** (реєстрація) — пароль `hunter2` закороткий. Перевірка «паролі збігаються» навіть не запускалась: вона в `model_validator`, а він чекає, доки пройдуть усі поля.

- **Переклад за `type`, параметри з `ctx`**: «Має бути не менше {ge}» + `{"ge": 1}`. Не за `msg`: англійський текст може змінитися з версією Pydantic, `type` — ні.
- **Без `input` і без `ctx` у відповіді**: обидва ключі з цього обробника не виходять, тож ні пароль, ні об'єкт винятку туди не потраплять. Порівняй з наївним фільтром «приховати `input`, якщо в назві поля є `password`»: помилка `model_validator` має `loc: ["body"]`, і фільтр за назвою поля її пропустить ([нижче](#model-validator-input)).
- **Джерело (`body`, `query`, `header`) прибрано з назви поля**: фронтенду потрібне `items.1.qty`. Для заголовків FastAPI пише назву з дефісом (`x-request-id`).
- Коли перекладу немає, лишається `msg` — краще англійське повідомлення, ніж жодного.

Повна заміна формату помилок усього API (RFC 9457) — на сторінці [Формат помилок](../01_http_and_rest/errors.md#problem-details).

## Помилка `model_validator`: усе тіло в `input` { #model-validator-input }

Тепер про паролі в журналі Дмитра. Скрипт створює другий застосунок, **без** власного обробника, і надсилає форму реєстрації, де паролі не збігаються. Пароль цього разу довгий, тож перевірка полів проходить і запускається `model_validator`.

??? question "Подумай: стандартна відповідь FastAPI для помилки «паролі не збігаються». Яке поле буде в `loc` і що буде в `input`?"
    ```text
    --- 7. стандартний detail FastAPI і model_validator: що в input
       [{'type': 'value_error', 'loc': ['body'], 'msg': 'Value error, паролі не збігаються', 'input': {'username': 'olena', 'password': 'correct horse battery', 'password_repeat': 'x'}, 'ctx': {'error': {}}}]
    ```

    `loc` — лише `['body']`: помилка стосується всієї моделі, а не одного поля. А в `input` — усе тіло запиту.

Стандартна відповідь FastAPI для помилки рівня моделі віддає в `input` **усе тіло**, разом з паролем. `ctx.error` став `{}`: так `jsonable_encoder` перетворює об'єкт винятку.

Ось чому фільтр «ховати `input`, якщо поле називається `password`» не рятує: назва поля тут — `body`.

## `ValidationError` у твоєму коді — це `500` { #inside-route }

Тепер ендпоінт імпорту. Він приймає довільний словник і перевіряє його моделлю всередині функції:

```python title="validation_error_demo.py (фрагмент)"
@app.post("/import")
def import_raw(payload: dict[str, Any]) -> dict[str, int]:
    note = NoteCreate.model_validate(payload)     # ValidationError усередині маршруту — не RequestValidationError
    return {"items": len(note.items)}
```

??? question "Подумай: на погану нотатку FastAPI відповість `422`, як для моделі в сигнатурі?"
    Ні:

    ```text
    --- 6. ValidationError усередині маршруту
       POST /import → 500 Internal Server Error
    ```

    Для FastAPI тіло — просто `dict`, і воно пройшло. А `ValidationError` виник уже в твоєму коді.

FastAPI перехоплює лише `RequestValidationError` — помилки параметрів і тіла, які перевіряв сам. `pydantic.ValidationError` з `model_validate` у твоєму коді — звичайний необроблений виняток. Два способи:

- перехопити на місці й кинути `HTTPException(422, detail=exc.errors(include_url=False, include_context=False))`;
- або описати тіло моделлю в сигнатурі маршруту, щоб перевіряв FastAPI.

Обробник `@app.exception_handler(ValidationError)` теж спрацює, але для **всіх** `ValidationError`, зокрема від некоректних даних з бази чи відповіді LLM, де винен не клієнт, а сервер.

## Розгадка історії { #solution }

Повернімось до Дмитра й трьох його проблем.

??? question "Подумай: що саме мав зробити Дмитро у кожному з трьох випадків?"
    1. **`500` в обробнику.** `exc.errors()` містить `ValueError` у `ctx.error`, і `JSONResponse` не може його серіалізувати. Треба не віддавати сирий список, а перекласти його функцією на кшталт `to_user`: лише поле й текст.
    2. **Паролі в журналі.** Ключ `input` — сирі дані. Для помилки `model_validator` це все тіло. Власний обробник не має віддавати `input` взагалі, а не ховати його «за назвою поля».
    3. **`500` в імпорті.** `NoteCreate.model_validate` усередині маршруту кидає `pydantic.ValidationError`, а не `RequestValidationError`. Потрібен `try` → `HTTPException(422, ...)` або модель у сигнатурі.

    А Тарас отримує те, що просив: `{"errors": {"items.1.qty": ["Має бути не менше 1"]}}`.

## У сервері нотаток { #notes-errors }

Сервер нотаток віддає стандартний `detail` FastAPI, без власного обробника. Для нотаток цього досить, а для реєстрації — уже ні: у `POST /users` у тілі є пароль, і закороткий пароль повернеться в `input`. Обробник `to_user` з цього розділу закриває саме цю щілину.

А тести перевіряють код відповіді й поле, а не текст повідомлення ([тестування](../notes_tutorial/17_testing.md)).

## Далі, у новинах { #news-hub }

News Hub — складніший проєкт книги: він збирає новини з чужих сайтів і просить LLM їх аналізувати. Там добре видно, що та сама `ValidationError` буває з вини різних сторін. На схемі — шлях новини від HTML до перевіреної моделі, і куди потрапляють ті, що перевірку не пройшли.

!!! tip "Інтерактивна схема"
    [Від HTML до NewsItem: перевірені новини і rejected](../interactive/parser_validation_flow.html){ target=_blank }

| Де | Що робить |
|---|---|
| усі маршрути | стандартний `detail` FastAPI ([Формат помилок](../01_http_and_rest/errors.md#news-hub)) |
| `create_news` ([крок 3](../tutorials/03_sqlalchemy_alembic/index.md)) | вручну додана новина проходить ту саму модель, що й новина з парсера: `NewsItem.from_raw(...)` у `try`, `ValidationError` → `HTTPException(422, detail=error.errors(include_url=False, include_context=False))` |
| webhook збору ([крок 8](../tutorials/08_security/index.md)) | `model_validate_json(body)`; `include_input=False`, бо `input` — `bytes` |
| аналіз LLM | `NewsAnalysis.model_validate_json(reply.text)`; `ValidationError` тут — провина LLM, а не клієнта, тому `InvalidLLMOutput` → `502` ([крок 7](../tutorials/07_llm_api/index.md)) |
| тести | перевіряють `type` і `loc`, а не `msg`: `{error["loc"][0] for error in response.json()["detail"]} == {"title", "url"}` |

Зверни увагу на два рядки:

- **Аналіз LLM.** Тут `ValidationError` означає «модель LLM відповіла не за схемою». Клієнт не винен, тож це не `422`, а `502` — «сервер отримав погану відповідь від іншого сервісу».
- **Тести.** Вони перевіряють, **які поля** не пройшли (`loc`), а не англійський текст. Оновлення Pydantic не зламає такі тести.

## Пастки { #traps }

Кожна пастка тут — один ключ помилки, використаний не за призначенням. Спробуй передбачити наслідок.

### Справа 1: сирий список у `JSONResponse` { #trap-json }

Обробник повертає `JSONResponse({"errors": exc.errors()})`. Одне з полів має власний валідатор з `ValueError`.

??? question "Подумай: що отримає клієнт?"
    `500`. У `ctx.error` лежить об'єкт `ValueError`, а JSON його не вміє записати.

    **Правило:** `include_context=False`, `exc.json()` або `jsonable_encoder`.

### Справа 2: `input` у журналі { #trap-input }

Щоб «краще налагоджувати», усі помилки перевірки пишуть у журнал цілком.

??? question "Подумай: що опиниться в журналі після невдалої спроби входу?"
    Пароль — у ключі `input`. А журнали читає більше людей і систем, ніж базу даних.

    **Правило:** не віддавати `input`; або `include_input=False`.

### Справа 3: фільтр за назвою поля { #trap-filter }

Хтось вирішив: «Сховаю `input`, якщо в назві поля є `password`».

??? question "Подумай: які помилки цей фільтр пропустить?"
    Помилки `model_validator`. У них `loc: ["body"]`, а в `input` — усе тіло, разом з паролем.

    **Правило:** не віддавати `input` взагалі.

### Справа 4: `model_validate` без `try` { #trap-try }

Маршрут приймає `dict` і перевіряє його моделлю всередині.

??? question "Подумай: який код отримає клієнт за поганих даних?"
    `500` замість `422`. FastAPI перехоплює лише свій `RequestValidationError`.

    **Правило:** `try` → `HTTPException(422, ...)` або модель у сигнатурі.

### Справа 5: не той виняток в обробнику { #trap-handler }

Хтось пише `@app.exception_handler(ValidationError)`, щоб «перекласти помилки запиту».

??? question "Подумай: помилки запиту зміняться? А що станеться з помилками, коли не пройшов рядок з бази?"
    Помилки запиту — ні: FastAPI кидає для них `RequestValidationError`, а не `ValidationError`. Зате помилки сервера (рядок з бази, відповідь LLM) раптом стануть `422`, ніби винен клієнт.

    **Правило:** `RequestValidationError` для запитів.

### Справа 6: тести за текстом повідомлення { #trap-msg }

Тест перевіряє: `assert error["msg"] == "Input should be greater than or equal to 1"`.

??? question "Подумай: коли цей тест зламається, хоча код не змінювався?"
    Після оновлення Pydantic, якщо зміниться англійський текст. А `type` (`greater_than_equal`) стабільний.

    **Правило:** за `type` і `ctx`.

### Справа 7: `bytes` у відповіді { #trap-bytes }

Webhook перевіряє тіло через `model_validate_json(body)` і віддає `exc.errors(include_url=False, include_context=False)`.

??? question "Подумай: що станеться, якщо тіло — обірваний JSON?"
    `500`: в `input` лежать сирі `bytes`, і вони не серіалізуються в JSON.

    **Правило:** `include_input=False`.

### Усі пастки разом { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `JSONResponse({"errors": exc.errors()})` | `500`, коли в `ctx` є `ValueError` | `include_context=False`, `exc.json()` або `jsonable_encoder` |
| віддати `input` клієнту чи в журнал | паролі й токени у відповіді та логах | не віддавати `input`; або `include_input=False` |
| ховати `input` за назвою поля (`"password" in field`) | помилка `model_validator` (`loc: ["body"]`) віддає все тіло | не віддавати `input` взагалі |
| `model_validate` у маршруті без `try` | `500` замість `422` | `try` → `HTTPException(422, ...)` або модель у сигнатурі |
| `@app.exception_handler(ValidationError)` замість `RequestValidationError` | помилки запиту він не змінює; зате помилки сервера стають `422` | `RequestValidationError` для запитів |
| переклад або перевірка в тестах за `msg` | ламається з оновленням Pydantic | за `type` і `ctx` |
| `include_input=False` забули при `model_validate_json(bytes)` | `500`: `bytes` не серіалізуються | `include_input=False` |

## Безпека { #security }

- **`input` — головний витік.** Він є в стандартній відповіді FastAPI. Для форм входу й реєстрації — власний обробник без `input`.
- **`loc` розкриває структуру моделей.** Для публічних API це прийнятно (структура й так в OpenAPI), для внутрішніх моделей, перевірених у коді, — ні: `include_input=False` і короткий `detail`.
- **Великі тіла повертаються назад.** Рядок на мегабайт, що не пройшов `max_length`, повернеться в `input` повністю. Ще одна причина не віддавати `input`.
- **`ValidationError` від даних сервера — не `422`.** Якщо не пройшла відповідь LLM чи рядок з бази, клієнт не винен: `5xx` і журнал, а не «виправте запит».

## Підсумок { #summary }

1. **`ValidationError` збирає всі помилки**, а не першу. Кожна — словник з ключами `type`, `loc`, `msg`, `input`, `ctx`, `url`.
2. **`type` і `loc` — для програми.** За ними перекладають, прив'язують до полів форми й перевіряють у тестах. `msg` змінюється з версіями.
3. **`input` і `ctx` — обережно.** `input` містить паролі й усе тіло для `model_validator`. `ctx` може містити об'єкт винятку, який ламає JSON.
4. **Повідомлення для людини** = переклад за `type` + параметри з `ctx`, без `input`.
5. **`422` лише для помилок клієнта.** `ValidationError` у твоєму коді без `try` — `500`; дані сервера, що не пройшли, — `5xx`.

## Перевір себе { #questions }

1. Які ключі має помилка в `exc.errors()` і який з них використовувати для перекладу?
2. Що буде в `loc` для помилки в полі `qty` другого пункту списку `items`? А в FastAPI?
3. Чому `JSONResponse({"errors": exc.errors()})` може дати `500`?
4. Що потрапить в `input`, якщо не пройшов `model_validator(mode="after")`?
5. Чому `NoteCreate.model_validate(...)` усередині маршруту дає `500`, а модель у сигнатурі — `422`?
6. Навіщо `PydanticCustomError`, якщо є `ValueError`?

??? success "Відповіді"

    1. `type`, `loc`, `msg`, `input`, `ctx`, `url`. Для перекладу — `type` і параметри з `ctx`.
    2. `('items', 1, 'qty')`; у FastAPI — `['body', 'items', 1, 'qty']`.
    3. Для `ValueError` у `ctx.error` лежить об'єкт винятку, який не серіалізується в JSON.
    4. Усе тіло запиту.
    5. FastAPI перехоплює лише `RequestValidationError` від своєї перевірки; `pydantic.ValidationError` з твого коду — необроблений виняток.
    6. Власний `type` (наприклад, `tag_unknown`) і `ctx` з параметрами: клієнт розрізняє помилки за кодом, а не за текстом.

## Довідка { #reference }

Копії таблиць з розділу для швидкого пошуку.

### Ключі помилки { #reference-keys }

| Ключ | Що це | Для кого | Обережно |
|---|---|---|---|
| `type` | машинний код: `missing`, `string_too_short`, `greater_than_equal`, `value_error`… | програма: за ним перекладають і перевіряють у тестах | стабільний між версіями, на відміну від `msg` |
| `loc` | шлях до поля: `("items", 1, "qty")`; у FastAPI першим іде джерело — `body`, `query`, `path`, `header`, `cookie` | програма: до якого поля форми прив'язати | `()` або `("body",)` — помилка всієї моделі |
| `msg` | повідомлення англійською | розробник | для `ValueError` — з префіксом «Value error, » |
| `input` | значення, яке не пройшло | налагодження | **паролі й токени**; `bytes` після `model_validate_json` |
| `ctx` | параметри правила: `{"ge": 1}`, `{"min_length": 12}`, `{"pattern": ...}` | переклад повідомлень | для `ValueError` — `{"error": ValueError(...)}`, об'єкт, а не JSON |
| `url` | посилання на документацію типу помилки | розробник | FastAPI його не віддає |

### Три винятки у FastAPI { #reference-exceptions }

| Виняток | Звідки | Код |
|---|---|---|
| `RequestValidationError` | FastAPI перевірив параметри й тіло маршруту | `422` |
| `pydantic.ValidationError` | `Model.model_validate(...)` у твоєму коді, ніхто не перехопив | `500` |
| `ResponseValidationError` | відповідь не пройшла `response_model` | `500` |

### Типові помилки { #reference-mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `JSONResponse({"errors": exc.errors()})` | `500`, коли в `ctx` є `ValueError` | `include_context=False`, `exc.json()` або `jsonable_encoder` |
| віддати `input` клієнту чи в журнал | паролі й токени у відповіді та логах | не віддавати `input`; або `include_input=False` |
| ховати `input` за назвою поля (`"password" in field`) | помилка `model_validator` (`loc: ["body"]`) віддає все тіло | не віддавати `input` взагалі |
| `model_validate` у маршруті без `try` | `500` замість `422` | `try` → `HTTPException(422, ...)` або модель у сигнатурі |
| `@app.exception_handler(ValidationError)` замість `RequestValidationError` | помилки запиту він не змінює; зате помилки сервера стають `422` | `RequestValidationError` для запитів |
| переклад або перевірка в тестах за `msg` | ламається з оновленням Pydantic | за `type` і `ctx` |
| `include_input=False` забули при `model_validate_json(bytes)` | `500`: `bytes` не серіалізуються | `include_input=False` |

Вивід `validation_error_demo.py` перевірено 2026-12-24 на Pydantic 2.14.4 і FastAPI 0.168.4: він збігається з наведеним у розділі.

## Що далі { #next }

[.env файл у Python: pydantic-settings і BaseSettings](settings.md) — ті самі моделі й ті самі `ValidationError`, але дані приходять не з запиту, а зі змінних середовища при старті.

**Джерела:** Pydantic — [Validation Errors](https://docs.pydantic.dev/latest/errors/validation_errors/), [Errors — ValidationError](https://docs.pydantic.dev/latest/api/pydantic_core/#pydantic_core.ValidationError), [Validators — Raising validation errors](https://docs.pydantic.dev/latest/concepts/validators/#raising-validation-errors); FastAPI — [Handling Errors — Override request validation exceptions](https://fastapi.tiangolo.com/tutorial/handling-errors/#override-request-validation-exceptions).

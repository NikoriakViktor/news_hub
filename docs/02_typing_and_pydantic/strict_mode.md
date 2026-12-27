---
title: "Pydantic strict mode: чому рядок стає числом і як вимкнути"
description: "Pydantic сам перетворює рядок 5 на число 5. Коли це помилка, як увімкнути strict для поля, моделі чи виклику і чому у FastAPI strict на всю модель шкодить."
---

# Pydantic strict mode: чому рядок стає числом і як вимкнути

**Коротко.** За замовчуванням Pydantic працює в режимі lax: рядок `"5"` стає числом `5`, якщо нічого не губиться. Режим strict приймає лише точний тип. Вмикай його точково, наприклад `StrictBool` для прапорця: strict на всій моделі у FastAPI відхиляє правильні дати й `UUID`.

> **Що ти винесеш з цього розділу.** Ти знатимеш, які значення Pydantic перетворює сам, а які відхиляє, і чому правило тут одне: «перетворювати лише без втрати інформації». Ти побачиш чотири способи ввімкнути суворий режим і дізнаєшся, який з них сильніший. А ще — чому strict на всю модель у FastAPI ламає правильні запити і де він справді потрібен.

## Історія: VIP, якого ніхто не призначав { #problem }

Знайомі Дмитра тримають невеликий готель, і він пише для них API бронювань. Модель бронювання проста: кількість гостей, дата заїзду і прапорець `vip`. Запити приходять з двох місць: з мобільного застосунку, який зробив Тарас (JSON), і з форми партнерського сайту. Форма надсилає все рядками, бо в HTML-формі інших типів немає.

Одного дня господарі помічають: у звичайного гостя стоїть позначка VIP. Дмитро знаходить запит. Форма партнера надіслала `"vip": "on"` — так браузер позначає увімкнений прапорець. Pydantic побачив поле типу `bool` і рядок `"on"` і **перетворив** його на `True`. Ніхто не призначав гостю VIP свідомо.

Дмитро вирішує: «Більше ніяких перетворень». Він вмикає суворий режим на всю модель: `ConfigDict(strict=True)`. Тепер `"on"` справді відхиляється. Але наступного ранку мобільний застосунок перестає бронювати взагалі. Кожен запит отримує `422`, навіть цілком правильний: `{"guests": 2, "start": "2026-12-01"}`.

Перетворення шкодить в одному місці, а його вимкнення — в іншому. Щоб розібратися, треба знати, що саме Pydantic перетворює, як це вимкнути точково і чому FastAPI поводиться інакше, ніж обіцяє документація. Розгадку отримаєш [наприкінці](#solution).

## Ідея: два операціоністи в банку { #idea }

Уяви банк. Ти просиш операціоніста заповнити бланк переказу. У бланку є клітинка «сума, цілі гривні».

Перший операціоніст поблажливий. Ти кажеш «п'ять», пишеш на папірці « 5 » з пробілами чи «5.0» — він однаково впише в клітинку `5`. Сенс однозначний, нічого не губиться.

Другий операціоніст суворий. Він приймає лише бланк, де в клітинці вже стоїть число. Папірець з текстом «5» він поверне: «Заповніть як слід».

Pydantic уміє працювати обома способами. Поблажливий режим називається **lax** (англ. «нестрогий»), і він увімкнений за замовчуванням. Суворий — **strict**. Перетворення значення з одного типу в інший тут називають **coercion** (приведення типу).

??? question "Подумай: навіть поблажливий операціоніст на щось має відповісти «ні». Які з цих прохань він має відхилити: «5.50 грн» у клітинку для цілих гривень, «так» у клітинку «так/ні»?"
    Обидва.

    - **«5.50»** у клітинку для цілих гривень — це втрата 50 копійок. Округлити мовчки означає змінити суму. Тому навіть lax відмовляє.
    - **«так»** — Pydantic не знає українських слів. Для нього це незрозумілий рядок, а не «так». Він не вгадує, а відмовляє.

    Головне правило lax: **перетворювати, лише якщо сенс однозначний і нічого не губиться**. Далі ти побачиш це правило на запуску.

## Ментальна модель { #mental-model }

Ось як два режими поводяться з типовими значеннями:

| | lax (за замовчуванням) | strict |
|---|---|---|
| ідея | прийняти значення, якщо його **однозначно** можна перетворити | прийняти лише значення потрібного типу |
| `"5"` → `int` | `5` | помилка `int_type` |
| `5.5` → `int` | помилка `int_from_float` — дробову частину Pydantic 2 не відкидає | помилка |
| `123` → `str` | помилка `string_type` — число в рядок Pydantic 2 не перетворює | помилка |
| виняток | — | у **JSON** рядки дозволені для `date`, `datetime`, `UUID`, `Decimal` (у JSON немає таких типів). Але FastAPI цей виняток не використовує, див. [нижче](#fastapi) |

Прочитаймо таблицю повільно:

- **Ідея.** Lax — поблажливий операціоніст. Strict — суворий: приймає лише значення, яке вже має потрібний тип.
- **`"5"` → `int`.** Рядок з цифрою lax перетворює на число `5`. Strict відмовляє з кодом помилки `int_type` («очікувався `int`»).
- **`5.5` → `int`.** Тут відмовляють обидва режими. Lax не відкидає дробову частину мовчки, бо це втрата інформації. Код помилки — `int_from_float`.
- **`123` → `str`.** Теж відмовляють обидва. Pydantic 2 не перетворює число на рядок. (Pydantic 1 це робив, тож у старих прикладах ти можеш побачити інше.)
- **Виняток для JSON.** У форматі JSON є лише рядки, числа, `true`/`false`, `null`, списки й об'єкти. Дати, UUID чи `Decimal` у JSON можна записати тільки рядком. Тому strict при розборі JSON дозволяє рядок для цих типів. Але, як побачимо, FastAPI цим винятком не користується.

Кожен код помилки (`int_type`, `int_from_float`…) — це значення ключа `type` у помилці перевірки. Як читати помилки цілком — у розділі [`ValidationError`](validation_error.md#structure).

## Що перетворює lax { #lax }

Перевіримо на запуску. Скрипт [`examples/pydantic_v2/strict_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/strict_demo.py) бере пару «тип ← значення» і перевіряє її двічі: у lax і в strict. Для перевірки окремого типу (без моделі) він використовує `TypeAdapter` — обгортку, яка вміє перевірити будь-який тип, а не лише модель.

Перш ніж дивитися на вивід, спробуй передбачити кілька рядків.

??? question "Подумай: що lax зробить з `' 5 '` (з пробілами) для `int`? З `True` для `int`? З `2` для `bool`? З `b'cheese'` (байти) для `str`?"
    - `' 5 '` → `5`. Пробіли довкола числа нічого не означають, тож lax їх прибирає.
    - `True` → `1`. У Python `bool` — це різновид `int`, і `True` дорівнює `1`. Нічого не губиться.
    - `2` для `bool` → помилка `bool_parsing`. «Так» — це `1`, «ні» — `0`. А `2` неоднозначне.
    - `b'cheese'` → `'cheese'`. Байти, які можна прочитати як текст, lax перетворює на рядок.

    У strict-режимі відмовляють усі чотири: жодне значення не має потрібного типу.

Ось повний вивід. Ліва колонка — тип і значення, середня — результат lax, права — результат strict. Знак `✗` означає помилку, поруч — її код.

```text
--- 1. lax: що Pydantic перетворює сам (validate_python)
   int       ← '5'                                        lax: 5                                  strict: ✗ int_type
   int       ← ' 5 '                                      lax: 5                                  strict: ✗ int_type
   int       ← 5.0                                        lax: 5                                  strict: ✗ int_type
   int       ← 5.5                                        lax: ✗ int_from_float                   strict: ✗ int_type
   int       ← True                                       lax: 1                                  strict: ✗ int_type
   int       ← '5.0'                                      lax: 5                                  strict: ✗ int_type
   float     ← '1.5'                                      lax: 1.5                                strict: ✗ float_type
   float     ← 3                                          lax: 3.0                                strict: 3.0
   str       ← 123                                        lax: ✗ string_type                      strict: ✗ string_type
   str       ← b'cheese'                                  lax: 'cheese'                           strict: ✗ string_type
   bool      ← 'true'                                     lax: True                               strict: ✗ bool_type
   bool      ← 'yes'                                      lax: True                               strict: ✗ bool_type
   bool      ← 'on'                                       lax: True                               strict: ✗ bool_type
   bool      ← '1'                                        lax: True                               strict: ✗ bool_type
   bool      ← 1                                          lax: True                               strict: ✗ bool_type
   bool      ← 2                                          lax: ✗ bool_parsing                     strict: ✗ bool_type
   bool      ← 'так'                                      lax: ✗ bool_parsing                     strict: ✗ bool_type
   date      ← '2026-12-01'                               lax: datetime.date(2026, 12, 1)         strict: ✗ date_type
   datetime  ← 1700000000                                 lax: datetime.datetime(2023, 11, 14, 22, 13, 20, tzinfo=TzInfo(0)) strict: ✗ datetime_type
   UUID      ← '6f1c0a2e-8f4b-4e7e-9a77-2a1f3c4d5e6f'     lax: UUID('6f1c0a2e-8f4b-4e7e-9a77-2a1f3c4d5e6f') strict: ✗ is_instance_of
   Decimal   ← 0.1                                        lax: Decimal('0.1')                     strict: ✗ is_instance_of
   list      ← ('1', 2)                                   lax: [1, 2]                             strict: ✗ list_type
```

Рядок `validate_python` у заголовку означає: значення прийшли як об'єкти Python (рядок, число, кортеж), а не як текст JSON. Це важливо, і ми повернемось до цього у [FastAPI](#fastapi).

Правило lax — **перетворювати лише без втрати інформації**:

- рядок з числом, навіть з пробілами чи `"5.0"`, стає `int`; `5.0` теж, а `5.5` — ні;
- `bool` приймає `true/false`, `yes/no`, `on/off`, `1/0` (рядки й числа), але не `2` і не `"так"`;
- рядок ISO 8601 — `date`/`datetime`; число — Unix-час у UTC;
- `int` → `float` дозволено навіть у strict: ціле число — коректний `float`;
- кортеж — список, елементи перетворюються кожен окремо.

Два терміни з цього списку:

- **ISO 8601** — міжнародний формат дат: рік-місяць-день, `2026-12-01`. Саме його очікує Pydantic у рядку дати.
- **Unix-час** — кількість секунд від 1 січня 1970 року за UTC. Число `1700000000` — це 14 листопада 2023 року, 22:13:20 за UTC. Тому у виводі стоїть `tzinfo=TzInfo(0)`: часовий пояс з нульовим зсувом.

??? question "Подумай: чому `float ← 3` проходить навіть у strict, хоча `3` — це `int`, а не `float`?"
    Бо будь-яке ціле число можна записати як дробове без втрат: `3` і `3.0` — те саме значення. Суворий режим забороняє *сумнівні* перетворення, а це не сумнівне. Обернене — `5.0` у `int` — strict уже не приймає: тип інший, хоч значення й ціле.

Повна таблиця — [Conversion Table](https://docs.pydantic.dev/latest/concepts/conversion_table/) у документації Pydantic.

## Як увімкнути strict { #enable }

Strict можна ввімкнути на чотирьох рівнях: для одного поля, через тип поля, для всієї моделі або для одного виклику перевірки. Ось усі чотири в одному фрагменті:

```python title="strict_demo.py (фрагмент)"
class Account(BaseModel):
    number: int = Field(strict=True)              # 1. поле
    pin: Annotated[int, Strict()]                 # 2. Annotated + Strict() (або StrictInt)
    balance: float                                # lax


class StrictAccount(BaseModel):
    model_config = ConfigDict(strict=True)        # 3. уся модель
    number: int
    balance: float = Field(strict=False)          # виняток для одного поля

StrictAccount.model_validate(data, strict=False)  # 4. параметр виклику
```

Рядок за рядком:

1. **`Field(strict=True)`** — суворе саме це поле. Решта моделі лишається lax.
2. **`Annotated[int, Strict()]`** — суворість стає частиною типу. `Annotated` дозволяє «прикріпити» до типу додаткові правила. Такий тип можна дати іменем і використати в багатьох моделях.
3. **`ConfigDict(strict=True)`** — сувора вся модель. Окреме поле можна повернути до lax через `Field(strict=False)`.
4. **`model_validate(data, strict=...)`** — режим для одного конкретного виклику перевірки.

У скрипті всі спроби отримують однакові дані: `{"number": "42", "pin": "1234", "balance": "10.5"}`. Усі три значення — рядки.

??? question "Подумай: `number` має `Field(strict=True)`. Хтось викликає `Account.model_validate(data, strict=False)`. Хто переможе — автор поля чи той, хто викликав перевірку?"
    Переможе виклик. Вивід:

    ```text
    --- 3. чотири способи увімкнути strict і що сильніше
       Account (Field strict + Strict())                    ✗ [('number', 'int_type'), ('pin', 'int_type')]
       StrictAccount (ConfigDict strict, balance lax)       ✗ [('number', 'int_type')]
       StrictAccount, number=42                             StrictAccount(number=42, balance=10.5)
       StrictAccount.model_validate(..., strict=False)      StrictAccount(number=42, balance=10.5)
       Account.model_validate(..., strict=False)            Account(number=42, pin=1234, balance=10.5)
       Account.model_validate(number=42, pin=1234, strict=True) ✗ [('balance', 'float_type')]
    ```

    У п'ятому рядку `number` прийняв рядок `"42"`, хоча автор моделі написав `Field(strict=True)`. Параметр виклику сильніший за все.

Розберемо кожен рядок виводу:

- **Рядок 1.** `Account` відхилив `number` і `pin` — обидва суворі. `balance` пройшов: він lax і прийняв `"10.5"`.
- **Рядок 2.** `StrictAccount` відхилив лише `number`. `balance` має виняток `Field(strict=False)`.
- **Рядок 3.** Коли `number` — справжнє число `42`, модель створюється.
- **Рядки 4–5.** `strict=False` у виклику вимикає суворість і моделі, і полів.
- **Рядок 6.** `strict=True` у виклику, навпаки, робить суворими всі поля. Навіть `balance` тепер відхиляє рядок `"10.5"`.

Висновки:

- `Field(strict=False)` на полі перекриває `strict=True` моделі: `balance` прийняв `"10.5"`.
- **Параметр виклику `strict=` перекриває все**, навіть `Field(strict=True)`: з `strict=False` поле `number` прийняло `"42"`. Тож `strict=False` у виклику вимикає захист, який автор моделі вважав обов'язковим.
- Готові типи: `StrictInt`, `StrictFloat`, `StrictStr`, `StrictBool`, `StrictBytes` — те саме, що `Annotated[int, Strict()]`.

## Strict у FastAPI { #fastapi }

Тепер повернімось до Дмитра. Ось модель бронювання з суворим режимом на всю модель і маршрут зі суворим query-параметром. **Query-параметр** — це значення з рядка запиту в адресі, після `?`: у `/rooms?floor=3` це `floor`.

```python title="strict_demo.py (фрагмент)"
class Booking(BaseModel):
    model_config = ConfigDict(strict=True)
    guests: int
    start: date
    vip: StrictBool = False


@app.get("/rooms")
def rooms(floor: Annotated[int, Query(strict=True)] = 1) -> dict[str, int]: ...
```

Спершу перевіримо самий Pydantic, без FastAPI. У Pydantic є два способи перевірити дані:

- **`validate_python`** — дані вже розібрані: це словники, рядки й числа Python.
- **`validate_json`** — дані ще текст JSON. Pydantic сам розбирає їх і одразу перевіряє.

??? question "Подумай: strict, тип `date`, значення — рядок `"2026-12-01"`. Чи буде різниця між `validate_python` і `validate_json`?"
    Буде. Ось вивід:

    ```text
    --- 2. strict у Python і в JSON: рядок дати
       date     validate_python(strict) ✗ date_type            validate_json(strict) datetime.date(2026, 12, 1)
       UUID     validate_python(strict) ✗ is_instance_of       validate_json(strict) UUID('6f1c0a2e-8f4b-4e7e-9a77-2a1f3c4d5e6f')
       Decimal  validate_python(strict) ✗ is_instance_of       validate_json(strict) Decimal('0.10')
       int      validate_python(strict) ✗ int_type             validate_json(strict) ✗ int_type
    ```

    У Python рядок — не дата, тож strict відмовляє. У JSON дату інакше як рядком не запишеш, тож strict її приймає. Те саме з `UUID` і `Decimal`. А для `int` винятку немає: у JSON є справжні числа, і `"5"` у лапках — це рядок.

Тепер — те саме через FastAPI. Скрипт надсилає три тіла до `POST /bookings` і один запит до `GET /rooms`.

??? question "Подумай: тіло `{"guests": 2, "start": "2026-12-01"}` — правильний JSON: число й дата-рядок. Що відповість FastAPI з моделлю `ConfigDict(strict=True)`?"
    ```text
    --- 4. strict у FastAPI
       POST /bookings JSON-число і дата-рядок    → 422 [('start', 'date_type')]
       POST /bookings guests: "2"                → 422 [('guests', 'int_type'), ('start', 'date_type')]
       POST /bookings vip: 1                     → 422 [('start', 'date_type'), ('vip', 'bool_type')]
       GET /rooms?floor=3 (Query strict=True)   → 422 [('floor', 'int_type')]
    ```

    `422`. Правильний запит відхилено через дату. Саме це й сталося в Дмитра з мобільним застосунком.

Чому так? Розберемо по черзі.

**Strict на всю модель у FastAPI відхиляє правильний запит**: `{"guests": 2, "start": "2026-12-01"}` → `422 date_type`. `model_validate_json` у strict-режимі прийняв би рядок дати. Але FastAPI спершу розбирає JSON у словник, а потім перевіряє його як об'єкти Python (`validate_python` у `fastapi/_compat/v2.py`), і виняток для JSON не діє. Те саме з `UUID` і `Decimal`.

Інакше кажучи, документація Pydantic не бреше: у `validate_json` виняток є. Просто FastAPI до нього не доходить. Коли модель отримує дані, це вже не текст JSON, а словник Python, де дата — звичайний рядок.

**`Query(strict=True)` для числа відхиляє кожен запит.** У адресі немає типів, `?floor=3` — завжди рядок `"3"`. Те саме з `Path`, `Header`, `Cookie` і формами.

??? question "Подумай: а `vip: 1` у третьому запиті? Чому тут дві помилки, а не одна?"
    `start` — та сама проблема з датою. А `vip` має тип `StrictBool`: він приймає лише справжні `true` чи `false`. Число `1` — не `bool`, тож `bool_type`. Це якраз той захист, якого хотів Дмитро: прапорець не вмикається «випадково» числом чи рядком.

Практичне правило для FastAPI: strict — **точково на полях тіла**, де перетворення небезпечне (`StrictBool` для прапорців, `StrictInt` для сум і кількостей), а не `ConfigDict(strict=True)` на всю модель і не на query/path.

## Розгадка історії { #solution }

Повернімось до Дмитра. У нього дві проблеми, і обидві тепер зрозумілі.

??? question "Подумай: як Дмитрові закрити дірку з `"vip": "on"` і не зламати мобільний застосунок?"
    Прибрати `ConfigDict(strict=True)` з усієї моделі. Зробити суворим **лише** прапорець: `vip: StrictBool = False`. Дати й кількість гостей лишаються lax.

    Тоді JSON з датою-рядком проходить, а `"on"`, `"yes"` чи `1` у `vip` — ні. Партнерська форма має надсилати справжнє `true`, або сервер має явно перетворити `"on"` сам, свідомо, в одному місці.

Перевіримо ту саму ідею на маленькій моделі. `Member` — lax, `SafeMember` — з `StrictBool`:

```python
from pydantic import BaseModel, StrictBool, ValidationError

class Member(BaseModel):
    name: str
    is_admin: bool

class SafeMember(BaseModel):
    name: str
    is_admin: StrictBool

for value in ["yes", "on", 1]:
    print(Member.model_validate({"name": "Olena", "is_admin": value}))
try:
    SafeMember.model_validate({"name": "Olena", "is_admin": "yes"})
except ValidationError as error:
    print(error.errors()[0]["type"], "→", error.errors()[0]["msg"])
print(SafeMember.model_validate({"name": "Olena", "is_admin": True}))
```

```text
name='Olena' is_admin=True
name='Olena' is_admin=True
name='Olena' is_admin=True
bool_type → Input should be a valid boolean
name='Olena' is_admin=True
```

Три різні «майже так» — і три адміністратори. `StrictBool` пропускає лише справжнє `True`.

## Далі, у новинах { #news-hub }

У складнішому проєкті книги, News Hub, strict немає, і lax там працює на користь:

- `published_time: time | None` приймає `"10:30"` з HTML і перетворює на `time` ([крок 2](../tutorials/02_typing_pydantic/index.md));
- query-параметр `limit` у `GET /api/news` і пошуку — рядок з адреси, які lax перетворює на `int`, а `Query(ge=..., le=...)` обмежує;
- відповідь LLM перевіряється `model_validate_json` ([крок 7](../tutorials/07_llm_api/index.md)): модель може повернути число рядком, і lax це виправить. Межі задають `Literal` і `Field`, а не strict.

??? question "Подумай: чому в News Hub не знадобився `StrictBool`?"
    У тілах запитів News Hub немає прапорців, від яких залежать права. Хто адміністратор, вирішує не поле в JSON, а перевірений токен ([крок 8](../tutorials/08_security/index.md)). Тож lax-перетворення тут нічого небезпечного не відкриває.

## Пастки { #traps }

Кожна пастка тут — неправильне очікування від одного з двох режимів. Спробуй передбачити наслідок.

### Справа 1: strict на всю модель тіла { #trap-model }

Розробник хоче «максимальної безпеки» і пише `ConfigDict(strict=True)` на модель тіла FastAPI. У моделі є поле `start: date`.

??? question "Подумай: що отримає клієнт, який надіслав правильну дату `"2026-12-01"`?"
    `422 date_type`. FastAPI перевіряє словник через `validate_python`, і виняток для дат у JSON не діє. Те саме з `UUID` і `Decimal`.

    **Правило:** strict точково: `StrictInt`, `StrictBool`.

### Справа 2: strict на query-параметр { #trap-query }

Хтось пише `page: Annotated[int, Query(strict=True)]`, «щоб у номер сторінки не приходив текст».

??? question "Подумай: які запити пройдуть?"
    Жоден. В адресі все — рядки, `?page=2` дає `"2"`, а strict-`int` рядок не приймає. Те саме з `Path`, `Header` і `Cookie`.

    **Правило:** lax + обмеження `ge`/`le`/`Literal`.

### Справа 3: strict на робочому API { #trap-live }

Публічне API працює рік. Команда вирішує ввімкнути strict на кількох полях.

??? question "Подумай: хто постраждає першим?"
    Клієнти, які весь цей час слали числа рядками (`"guests": "2"`). Для них усе працювало, і раптом — `422`.

    **Правило:** нова версія API або поступово, з моніторингом `int_type` у журналах.

### Справа 4: ціна з копійками в полі `int` { #trap-float }

Поле `price: int`. Клієнт надсилає `12.99` і чекає, що lax просто відкине копійки.

??? question "Подумай: що зробить lax?"
    Помилка `int_from_float`. І це правильно: мовчки втратити 99 копійок гірше, ніж відмовити.

    **Правило:** якщо потрібні копійки — `Decimal`, а не `int`/`float`.

### Справа 5: число в текстовому полі { #trap-str }

Поле `code: str`. Клієнт надсилає `123` без лапок.

??? question "Подумай: lax перетворить `123` на `"123"`?"
    Ні, `string_type`. Pydantic 2 не перетворює числа на рядки.

    **Правило:** клієнт надсилає рядок, або `Field(coerce_numbers_to_str=True)`.

### Справа 6: «щоб пройшло» { #trap-call }

Тест падає з `int_type`. Хтось «виправляє» його так: `Model.model_validate(data, strict=False)`.

??? question "Подумай: що ще вимкнув цей виклик, крім суворості моделі?"
    Усі `Field(strict=True)` на полях теж. Параметр виклику сильніший за все, тож захист, який автор моделі вважав обов'язковим, зник.

    **Правило:** виправити дані, а не режим.

### Усі пастки разом { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `ConfigDict(strict=True)` на модель тіла FastAPI з `date`/`UUID`/`Decimal` | правильні запити → `422` | strict точково: `StrictInt`, `StrictBool` |
| `strict=True` на `Query`/`Path`/`Header` | жоден запит не проходить | lax + обмеження `ge`/`le`/`Literal` |
| увімкнути strict на робочому публічному API | клієнти, що слали числа рядками, отримують `422` | нова версія API або поступово, з моніторингом `int_type` у журналах |
| чекати, що lax обріже `12.99` до `12` | `int_from_float` — і це правильно | якщо потрібні копійки — `Decimal`, а не `int`/`float` |
| чекати, що lax перетворить `123` на `"123"` | `string_type` | клієнт надсилає рядок, або `Field(coerce_numbers_to_str=True)` |
| `model_validate(data, strict=False)` «щоб пройшло» | вимикає й `Field(strict=True)` | виправити дані, а не режим |

## Безпека { #security }

- **Прапорці доступу — `StrictBool`.** У lax `"yes"`, `"on"`, `"1"` і `1` стають `True`. Якщо значення збирає інший сервіс або форма, легко отримати `True` там, де ніхто його не надсилав свідомо.
- **Гроші — `Decimal` з `max_digits`/`decimal_places`, не `float`.** Lax не втрачає дробову частину (`5.5` → помилка для `int`), але `float` сам по собі втрачає точність.
- **Strict не замінює обмежень.** `StrictInt` прийме `-1_000_000`; межі задають `ge`/`le`, `Literal`, `max_length`.

## Підсумок { #summary }

1. **Lax — режим за замовчуванням.** Він перетворює значення, лише коли сенс однозначний і нічого не губиться: `"5"` → `5`, але `5.5` → помилка.
2. **Strict приймає лише потрібний тип.** Увімкнути його можна на полі, у типі (`StrictBool`), на моделі або в одному виклику. **Виклик сильніший за все.**
3. **У FastAPI strict на всю модель ламає дати, `UUID` і `Decimal`**, бо FastAPI перевіряє словник, а не текст JSON. На query/path/header strict ламає все.
4. **Strict — точково**: `StrictBool` для прапорців, `StrictInt` для кількостей. Межі значень задають `ge`/`le`/`Literal`, а не strict.

## Перевір себе { #questions }

1. Що зробить lax з `"5"`, `5.5` і `123` для полів `int`, `int` і `str`?
2. Які рядки lax приймає як `True` для `bool`?
3. Чому `ConfigDict(strict=True)` у моделі тіла FastAPI відхиляє рядок дати, хоча документація Pydantic каже, що в JSON strict його приймає?
4. Чому `Query(strict=True)` для `int` не має сенсу?
5. Що сильніше: `Field(strict=True)` чи `model_validate(..., strict=False)`?
6. Де в API доречний `StrictBool`?

??? success "Відповіді"

    1. `5`; помилка `int_from_float`; помилка `string_type`.
    2. `"true"`, `"yes"`, `"on"`, `"1"` (і їхні варіанти в іншому регістрі); також число `1`.
    3. FastAPI розбирає JSON сам і перевіряє словник через `validate_python`, а виняток для дат діє лише у `validate_json`.
    4. Query-параметр завжди рядок, тож strict-`int` не пройде ніколи.
    5. Параметр виклику: `strict=False` у `model_validate` перекриває навіть `Field(strict=True)`.
    6. Для прапорців, від яких залежать права чи дії: `is_admin`, `confirm`, `notify`.

## Довідка { #reference }

Копії таблиць з розділу для швидкого пошуку.

### Lax і strict { #reference-modes }

| | lax (за замовчуванням) | strict |
|---|---|---|
| ідея | прийняти значення, якщо його **однозначно** можна перетворити | прийняти лише значення потрібного типу |
| `"5"` → `int` | `5` | помилка `int_type` |
| `5.5` → `int` | помилка `int_from_float` — дробову частину Pydantic 2 не відкидає | помилка |
| `123` → `str` | помилка `string_type` — число в рядок Pydantic 2 не перетворює | помилка |
| виняток | — | у **JSON** рядки дозволені для `date`, `datetime`, `UUID`, `Decimal`; FastAPI цей виняток не використовує |

### Як увімкнути strict { #reference-enable }

| Спосіб | Діє на | Сила |
|---|---|---|
| `Field(strict=True)` | одне поле | перекриває модель |
| `Annotated[int, Strict()]`, `StrictInt`, `StrictBool`… | поле з цим типом | як `Field` |
| `ConfigDict(strict=True)` | уся модель | слабше за поле |
| `model_validate(data, strict=...)` | один виклик | **сильніше за все** |

### Типові помилки { #reference-mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `ConfigDict(strict=True)` на модель тіла FastAPI з `date`/`UUID`/`Decimal` | правильні запити → `422` | strict точково: `StrictInt`, `StrictBool` |
| `strict=True` на `Query`/`Path`/`Header` | жоден запит не проходить | lax + обмеження `ge`/`le`/`Literal` |
| увімкнути strict на робочому публічному API | клієнти, що слали числа рядками, отримують `422` | нова версія API або поступово, з моніторингом `int_type` у журналах |
| чекати, що lax обріже `12.99` до `12` | `int_from_float` — і це правильно | якщо потрібні копійки — `Decimal`, а не `int`/`float` |
| чекати, що lax перетворить `123` на `"123"` | `string_type` | клієнт надсилає рядок, або `Field(coerce_numbers_to_str=True)` |
| `model_validate(data, strict=False)` «щоб пройшло» | вимикає й `Field(strict=True)` | виправити дані, а не режим |

Вивід `strict_demo.py` перевірено 2026-12-24 на Pydantic 2.14.4 і FastAPI 0.168.4.

## Що далі { #next }

Lax і strict вирішують, **якого типу** значення пройде. Але часто правило складніше за тип: тег нотатки треба спершу очистити від пробілів, а день нагадування має бути не пізніше за термін. Для цього — [Pydantic field_validator, model_validator і computed_field](validators.md).

**Джерела:** Pydantic — [Strict Mode](https://docs.pydantic.dev/latest/concepts/strict_mode/), [Conversion Table](https://docs.pydantic.dev/latest/concepts/conversion_table/), [Standard Library Types — Booleans](https://docs.pydantic.dev/latest/api/standard_library_types/#booleans); FastAPI — [Query Parameters and String Validations](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/).

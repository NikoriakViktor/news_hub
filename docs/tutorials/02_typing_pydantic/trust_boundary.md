---
title: "Валідація даних у Python: як відсіяти погані записи"
description: "Як перевірити список даних через Pydantic і не зупинитися на першій помилці: правильні записи окремо, відхилені з причинами, TypeAdapter для JSON-файлу."
---

# Валідація даних у Python: як відсіяти погані записи

**Коротко.** Перевіряй дані ззовні один раз, на вході: кожен запис пропусти через модель Pydantic, правильні збережи, а відхилені поклади окремо разом з причиною. Лови лише `ValidationError`, бо інші винятки означають помилку в коді. Далі програма працює тільки з перевіреними об'єктами.

> Крок 2 · розділ 3 з 4. Код: [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/models.py), [`news_hub/snapshot.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/snapshot.py), [`tests/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/02_typing_pydantic/tests).
> Теорія: [Pydantic ValidationError: як прочитати і показати помилку](../../02_typing_and_pydantic/validation_error.md), [Валідатори](../../02_typing_and_pydantic/validators.md).

> **Що ти винесеш з цього розділу.** Ти перевіриш не одну новину, а цілий список, і нічого не загубиш: добрі новини підуть далі, погані — окремо, з причинами. Ти перевіриш і сам файл знімка через `TypeAdapter`, побачиш, де межа довіри ще має дірку, і закріпиш усе тестами.

## Історія: парсер, який зламався непомітно { #story }

Уяви: News Hub працює вже місяць. Щоранку парсер збирає стрічку, а дашборд показує новини. Одного дня rbc.ua змінює розмітку сторінки. Тепер половина посилань дає замість заголовка «Читати далі», а час — у новому форматі.

Що побачить команда? Залежить від того, як код поводиться з поганими новинами. Якщо він їх тихо викидає, дашборд просто стане порожнішим. Ніхто не помітить, що парсер зламався, доки хтось не спитає: «А чому новин так мало вже тиждень?»

`NewsItem` уміє перевірити **одну** новину. Але що робити з цілим списком, у якому частина новин погана? Наприкінці розділу ти побачиш, як `validate_news` [робить кожну відхилену новину видимою](#result) — разом з тим, що саме з нею не так.

## Ідея: відділ контролю якості { #idea }

На заводі в кінці конвеєра стоїть контролер якості. Коли деталь бракована, він може зробити три речі:

1. **Викинути в смітник** і нікому не казати. Конвеєр працює, але ніхто не знає, що верстат почав псувати кожну другу деталь.
2. **Зупинити весь конвеєр** на першій бракованій деталі. Добрі деталі, що йшли слідом, теж не потрапляють на склад.
3. **Відкласти в окремий ящик з біркою**: «тріщина, розмір не той». Добрі деталі йдуть далі, а інженер бачить ящик браку і причини.

??? question "Подумай: який з трьох варіантів відповідає коду `try: ... except: continue`, а який — коду без `try` взагалі?"
    `try: … except: continue` — це варіант 1, смітник. Погана новина зникає без сліду.

    Код без `try` — варіант 2. Перша ж `ValidationError` зупинить обробку, і всі добрі новини після неї теж пропадуть.

    Нам потрібен варіант 3: ящик з бірками.

## Задача: ні смітника, ні зупинки { #task }

`NewsItem` уміє перевірити **одну** новину. Але парсер повертає їх десятки, і серед них можуть бути погані. Що з ними робити?

- Пропустити мовчки (`try: … except: continue`) — і ніхто не дізнається, що парсер зламався, коли сайт змінив розмітку.
- Впасти на першій поганій — і втратити всі добрі.

Потрібно третє: перевірені — окремо, відхилені — окремо **з причинами**. Відхилене можна показати, записати в журнал чи порахувати. І так само перевіряти будь-яке джерело «сирих» новин, зокрема файл знімка.

Подивимось, як виглядає «смітник» на ділі. Дві справжні новини зі знімка й одна зіпсована:

```python
from news_hub.models import NewsItem
from news_hub.snapshot import load_snapshot

raw_news = load_snapshot()
broken = {"title": "Коротко", "url": "https://example.com/ukr/news/x.html",
          "category": "", "description": "", "datetime": "25:99"}
kept = []
for raw in raw_news[:2] + [broken]:
    try:
        kept.append(NewsItem.from_raw(raw))
    except Exception:
        continue
print("збережено:", len(kept))
```

??? question "Подумай: що надрукує цей код? І що ти з цього виводу дізнаєшся про зіпсовану новину?"
    ```text
    збережено: 2
    ```

    Нічого. Ні що вона була, ні що з нею не так. Три проблеми в одній новині (заголовок, домен, час) зникли без сліду. Саме це й треба виправити.

## Зміна 1: `validate_news` і `Rejected` { #validate-news }

!!! tip "Інтерактивна схема"
    [Від HTML до NewsItem: перевірені новини і rejected](../../interactive/parser_validation_flow.html){ target=_blank }

Парсер відсіює лише посилання, що точно не новини (текст коротший за 10 символів — пункти меню на кшталт «Новини»). Усе інше перевіряє `NewsItem`, а `validate_news` розділяє результат на дві купки.

«Бірка» для відхиленої новини — теж модель Pydantic, `Rejected`. У ній два поля: що прийшло (`raw`) і чому не прийняли (`errors`).

```python title="news_hub/models.py — Rejected і validate_news"
class Rejected(BaseModel):
    """Новина, яку не пропустила перевірка, і чому."""
    raw: RawNews
    errors: list[str]


def validate_news(raw_items: list[RawNews]) -> tuple[list[NewsItem], list[Rejected]]:
    """Розділяє сирі новини на перевірені й відхилені — нічого не губиться мовчки."""
    valid: list[NewsItem] = []
    rejected: list[Rejected] = []
    for raw in raw_items:
        try:
            valid.append(NewsItem.from_raw(raw))
        except ValidationError as error:
            messages = [f"{'.'.join(map(str, e['loc'])) or 'item'}: {e['msg']}" for e in error.errors()]
            rejected.append(Rejected(raw=raw, errors=messages))
    return valid, rejected
```

Рядок за рядком:

1. **`valid` і `rejected`** — дві порожні купки на старті.
2. **`for raw in raw_items`** — кожну сиру новину пробуємо перетворити на `NewsItem`.
3. **`try: valid.append(...)`** — вийшло: новина йде в купку перевірених.
4. **`except ValidationError as error`** — не вийшло: перетворюємо кожну помилку на короткий рядок «поле: пояснення».
5. **`rejected.append(Rejected(...))`** — кладемо в другу купку сиру новину разом зі списком причин.
6. **`return valid, rejected`** — повертаємо обидві купки.

Кожен запис докладно:

| Запис | Що означає |
|---|---|
| `-> tuple[list[NewsItem], list[Rejected]]` | функція завжди повертає дві частини; mypy не дасть забути про другу |
| `except ValidationError` | ловимо **лише** помилки перевірки; інший виняток (баг у коді) не маскується |
| `'.'.join(map(str, e['loc']))` | шлях до поля: `title`, а для вкладених — `raw.url`; порожній `loc` (помилка всієї моделі) → `item` |
| `Rejected(raw=raw, …)` | сирі дані зберігаються як є — видно, *що саме* прийшло |
| `raw: RawNews` у Pydantic-моделі | `TypedDict` може бути полем моделі: Pydantic перевірить і його ключі |

??? question "Подумай: чому `except ValidationError`, а не просто `except Exception`? Що змінилося б?"
    `ValidationError` — очікувана подія: прийшли погані дані. Будь-який інший виняток — це баг у нашому коді, наприклад одруківка в `from_raw`. З `except Exception` такий баг потрапив би в купку «відхилених новин» і виглядав би як проблема з даними. А він має впасти голосно, щоб його виправили.

??? question "Подумай: `loc` — це кортеж, наприклад `('title',)`. Навіщо `'.'.join(map(str, ...))`, а не просто `e['loc'][0]`?"
    Бо `loc` буває довшим. Для вкладених даних це шлях: `('raw', 'url')` стане `raw.url`. Для списків у шляху є числа (індекси), тому `map(str, ...)` спершу перетворює все на рядки. А якщо `loc` порожній (помилка всієї моделі, а не одного поля), `or 'item'` дає хоч якесь ім'я.

Покроково — на двох справжніх новинах зі знімка і одній зіпсованій:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. вхід: list of RawNews"]
        direction LR
        I1["Реформа ЗСУ"] ~~~ I2["У Путіна заявили…"] ~~~ I3["Коротко<br>example.com · 25:99"]
    end
    subgraph S2 ["2. для кожної: NewsItem.from_raw"]
        direction LR
        T1["ValidationError?"]
    end
    subgraph S3 ["3. розподіл"]
        direction LR
        Y1["ні → valid<br>2 NewsItem"] ~~~ N1["так → Rejected<br>raw + 3 причини"]
    end
    subgraph S4 ["4. результат"]
        direction LR
        R1["tuple: valid, rejected<br>2 і 1"]
    end
    S1 --> S2 --> S3 --> S4

    class I1,I2,I3 step
    class T1 decision
    class Y1 success
    class N1 error
    class R1 warning
```

## Розгадка: увесь знімок і зіпсовані дані { #result }

Тепер проженемо через `validate_news` увесь знімок, а потім ті самі три новини, що зникли в «смітнику»:

```python
from collections import Counter

from news_hub.models import validate_news
from news_hub.snapshot import load_snapshot

raw_news = load_snapshot()
valid, rejected = validate_news(raw_news)
print("перевірених:", len(valid), "| відхилених:", len(rejected))
print(Counter((n.source, n.lang, n.category) for n in valid))
print("без часу публікації:", sum(n.published_time is None for n in valid))

broken = {"title": "Коротко", "url": "https://example.com/ukr/news/x.html",
          "category": "", "description": "", "datetime": "25:99"}
valid, rejected = validate_news(raw_news[:2] + [broken])
print(len(valid), "перевірених;", rejected[0].errors)
```

??? question "Подумай: стартовий парсер працював місяцями. Скільки новин знімка відхилить перевірка? І що тепер видно про зіпсовану новину?"
    ```text
    перевірених: 168 | відхилених: 0
    Counter({('rbc.ua', 'ru', 'Новини'): 137, ('rbc.ua', 'uk', 'Новини'): 30, ('auto.rbc.ua', 'ru', 'Новини'): 1})
    без часу публікації: 31
    2 перевірених; ['title: String should have at least 10 characters', 'url: Value error, очікуємо новину з rbc.ua', 'published_time: Input should be in a valid time format, hour value is outside expected range of 0-23']
    ```

    Жодної. А зіпсована новина тепер не зникла: вона лежить у `rejected` з усіма трьома причинами.

Увесь знімок пройшов перевірку — стартовий парсер збирав коректні новини. Але тепер це **доведено** кодом і тестом `test_snapshot_is_valid`, а не припущено. А 31 новина без часу — та сама 31 з порожнім `datetime` з [розділу 1](type_hints_typeddict.md#task): тепер це `None`, і `mypy` змушує його обробити.

Ось і розгадка історії. Коли rbc.ua змінить розмітку, у `rejected` з'являться десятки записів з однаковою причиною, і це видно одразу. Порожніти дашборд мовчки вже не буде.

`Rejected` — теж модель, тож її можна віддати як JSON:

```python
_, rejected = validate_news([{"title": "Коротко", "url": "https://www.rbc.ua/ukr/news/x.html",
                              "category": "", "description": "", "datetime": ""}])
print(rejected[0].model_dump())
```

```text
{'raw': {'title': 'Коротко', 'url': 'https://www.rbc.ua/ukr/news/x.html', 'category': '', 'description': '', 'datetime': ''}, 'errors': ['title: String should have at least 10 characters']}
```

## Зміна 2: знімок теж перевіряється — `TypeAdapter` { #type-adapter }

Ми домовились: усе, що прийшло ззовні, — «сире». А файл знімка — він ззовні чи ні?

??? question "Подумай: файл `rbc_news_snapshot.json` лежить у нашому ж репозиторії. Чи можна вірити йому без перевірки?"
    Не варто. Знімок — це теж дані ззовні: файл можна відредагувати руками чи зберегти іншою версією парсера. Якщо в ньому зникне ключ чи з'явиться число замість рядка, краще дізнатися про це при завантаженні, а не десь далеко в коді.

Перевірити словник з описаними ключами можна і без моделі. `TypedDict` Pydantic уміє перевірити через **`TypeAdapter`** — обгортку, яка робить з будь-якого типу (не лише з моделі) перевірку. Так `snapshot.py` перевіряє структуру файлу, перш ніж віддати його далі:

```python title="news_hub/snapshot.py"
SNAPSHOT = Path(__file__).resolve().parent.parent / "data" / "rbc_news_snapshot.json"
_RAW_LIST = TypeAdapter(list[RawNews])       # TypedDict теж можна перевірити Pydantic-ом


def load_snapshot(path: Path = SNAPSHOT) -> list[RawNews]:
    """JSON-файл → список RawNews; неправильна структура файлу — ValidationError."""
    return _RAW_LIST.validate_python(json.loads(path.read_text(encoding="utf-8")))
```

Дві деталі цього коду:

- `TypeAdapter(list[RawNews])` створюється **один раз** на рівні модуля: побудова схеми перевірки — дорожча за саму перевірку.
- `SNAPSHOT` рахується від файлу `snapshot.py`, а не від поточної папки: `load_snapshot()` працює, звідки б не запустили код.

Тепер зіпсуємо файл: приберемо ключ `description` і запишемо число замість рядка в `datetime`.

```python
import json, tempfile
from pathlib import Path

from pydantic import ValidationError

from news_hub.snapshot import load_snapshot

bad = Path(tempfile.mkdtemp()) / "bad.json"
bad.write_text(json.dumps([{"title": "Заголовок новини", "url": "https://www.rbc.ua/ukr/news/a.html",
                            "category": "", "datetime": 1419}]), encoding="utf-8")
try:
    load_snapshot(bad)
except ValidationError as error:
    print(error.error_count(), "помилки")
    for e in error.errors():
        print("  ", e["loc"], "→", e["msg"])
```

??? question "Подумай: скільки помилок буде? І з чого почнеться `loc`, якщо помилка в першому елементі списку?"
    ```text
    2 помилки
       (0, 'description') → Field required
       (0, 'datetime') → Input should be a valid string
    ```

    `loc` тепер починається з індексу в списку: `(0, 'description')` — нульовий запис, ключ `description`.

??? question "Подумай: а чи відхилить `load_snapshot` новину із заголовком «Коротко» або з домену example.com?"
    Ні. Для `RawNews` перевіряються лише **форма** й типи: усі ключі на місці і всі значення — рядки. Правила новини (довжина заголовка, домен) — справа `NewsItem`. Це два різні рівні перевірки: спершу «чи це взагалі запис потрібної форми», потім «чи це хороша новина».

## Архітектура: межа довіри { #architecture }

Зберемо все разом. Ось як дані проходять через межу і що відбувається з ними далі в книзі:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph BEFORE ["крок 1: словники скрізь"]
        direction LR
        H0["HTML rbc.ua"] --> P0["parse_rbc_news<br>list of dict"] --> U0["NewsStore, GET /api/news<br>сміття, KeyError"]
    end
    subgraph AFTER ["крок 2: перевірка на межі"]
        direction LR
        H1["HTML або знімок"] --> P1["parse_rbc_news<br>list of RawNews"] --> V["NewsItem<br>validate_news"]
        V -- "відхилені + причини" --> R["Rejected"]
        V -- "перевірені" --> OK["далі лише NewsItem"]
    end
    subgraph NEXT ["наступні кроки"]
        direction LR
        A["API, цей крок"] ~~~ D["база, крок 3"] ~~~ G["LLM, крок 7"] ~~~ B["бот, крок 9"]
    end
    BEFORE --> AFTER --> NEXT

    class H0,H1,P1 step
    class P0,U0 error
    class V warning
    class R error
    class OK,A,D,G,B success
```

- **Межа довіри.** Усе, що прийшло ззовні (HTML, файл, тіло запиту), — «сире» (`RawNews`, лише рядки). Перевірка відбувається **один раз** — у `NewsItem`. Далі код працює з гарантіями: `url` — справжній URL з rbc.ua, `lang` — `"uk"` або `"ru"`, `published_time` — `time` або `None`.
- **Два інструменти — два моменти.** `mypy` ловить помилки в *коді* до запуску; Pydantic — помилки в *даних* під час роботи. Одне не замінює інше.
- **Модель — контракт.** API ([наступний розділ](newsitem_in_api.md)), база ([крок 3](../03_sqlalchemy_alembic/index.md)), LLM ([крок 7](../07_llm_api/index.md)) і бот ([крок 9](../09_telegram_bot/index.md)) отримуватимуть `NewsItem`, а не словник: змінимо модель — mypy і тести покажуть усі місця, які це зачепило.

## Межа ще не ідеальна { #not-yet }

Перевірка `only_rbc` — це `url.host.endswith("rbc.ua")`: «домен закінчується на rbc.ua». Вона пропускає піддомени (`auto.rbc.ua` — так і треба). А що ще закінчується на ці літери?

```python
NewsItem.model_validate({"title": "Заголовок для перевірки", "url": "https://fakerbc.ua/ukr/news/x.html"})
```

??? question "Подумай: домен `fakerbc.ua` — чужий. Модель його відхилить?"
    Ні, новина створюється без помилки:

    ```text
    NewsItem(title='Заголовок для перевірки', url=HttpUrl('https://fakerbc.ua/ukr/news/x.html'), source='fakerbc.ua', lang='uk', category='Новини', published_time=None)
    ```

    `fakerbc.ua` закінчується на `rbc.ua`. Перевірка дивиться на літери, а не на межу між частинами домену.

Поки дані приходять лише з нашого парсера, це не біда. Але в API те саме правило стереже `pages` у `POST /api/scrape`, а адреси туди надсилає клієнт. Тоді це вже дірка — її знайде покриття гілок тестами в [кроці 5](../05_api_testing/index.md).

## Тести і mypy { #tests }

Усе, що ми перевірили руками, закріплено тестами. Тест — це той самий експеримент, який запускається автоматично після кожної зміни. Якщо хтось колись зламає виведення категорії чи `frozen`, тест упаде.

| Тест | Що закріплює |
|---|---|
| `test_fields_derived_from_url` | `source`, `lang`, `category` з URL; `"14:19"` → `time` |
| `test_subdomain_is_parsed_not_replaced` | `auto.rbc.ua` → `source="auto.rbc.ua"`, а не зіпсована категорія |
| `test_empty_time_is_none` | `datetime=""` → `published_time is None` |
| `test_invalid_values` (4 випадки) | короткий заголовок, чужий домен, не URL, `25:99` — помилка саме в потрібному полі |
| `test_model_is_frozen` | присвоєння → `ValidationError` |
| `test_validate_news_keeps_rejected` | одна перевірена, одна відхилена з причиною `title:` |
| `test_snapshot_is_valid` | увесь знімок: `(168, 0)` |
| `test_containers_strategy`, `test_links_strategy_splits_time` | обидві стратегії парсера на демо-розмітці |

??? question "Подумай: `test_invalid_values` має 4 випадки, і серед них немає `fakerbc.ua`. Чому всі тести зелені, хоча дірка з попереднього розділу є?"
    Тести перевіряють лише те, що в них написано. Випадку «чужий домен, що закінчується на rbc.ua» серед них немає, тож і падати нічому. Зелені тести означають «описане працює», а не «помилок немає». Саме тому в кроці 5 з'явиться вимір покриття гілок.

```text
$ pytest -q -p no:cacheprovider
.........................                                                [100%]
25 passed in 1.03s
$ mypy --strict news_hub
Success: no issues found in 7 source files
```

Дванадцять із 25 тестів — про модель і парсер, решта перевіряє API. Час виконання залежить від машини.

## Підсумок і правило { #rule }

1. Погані дані не можна ні викидати мовчки, ні дозволяти їм зупиняти обробку. `validate_news` розділяє: перевірені окремо, відхилені окремо з причинами.
2. Ловити треба лише `ValidationError`: інші винятки — баги в коді, і вони мають падати голосно.
3. Файл знімка — теж дані ззовні. `TypeAdapter` перевіряє форму будь-якого типу, зокрема `list[RawNews]`, без окремої моделі.
4. Межа довіри — одне місце, де «сире» стає перевіреним. Далі по проєкту ходить лише `NewsItem`.
5. Межа може мати дірки (`fakerbc.ua`), і зелені тести їх не покажуть, доки не напишеш тест саме на цей випадок.

!!! tip "Правило"
    Дані ззовні — «сирі». Перевіряй їх **один раз** на вході, далі передавай лише моделі. А те, що перевірку не пройшло, не викидай мовчки: поверни разом з причинами, щоб це можна було побачити й виправити.

## Перевір себе { #questions }

1. Що поверне `validate_news([])`?
2. Парсер повернув 50 новин, а `validate_news` — `(10, 40)`. Про що це найімовірніше говорить і де шукати причину?
3. У `from_raw` хтось написав `raw["titel"]`. Що станеться з `validate_news` і чому це добре?
4. Чому `TypeAdapter(list[RawNews])` створено на рівні модуля, а не всередині `load_snapshot`?

??? success "Відповіді"

    1. `([], [])` — дві порожні купки. Функція завжди повертає обидві частини.
    2. Що сайт змінив розмітку або формат і парсер почав збирати не те. Причини лежать у `rejected[i].errors`: якщо в більшості з них однакове поле, з нього й починай.
    3. Буде `KeyError`, а не `ValidationError`. `except ValidationError` його не зловить, тож `validate_news` впаде одразу. Це добре: баг у коді не сховається серед «відхилених новин».
    4. Побудова схеми перевірки дорожча за саму перевірку. На рівні модуля вона відбувається один раз, а не при кожному виклику.

## Довідка { #reference }

Копії таблиць з розділу для швидкого пошуку.

| Запис | Що означає |
|---|---|
| `-> tuple[list[NewsItem], list[Rejected]]` | функція завжди повертає дві частини |
| `except ValidationError` | ловимо **лише** помилки перевірки |
| `'.'.join(map(str, e['loc']))` | шлях до поля; порожній `loc` → `item` |
| `Rejected(raw=raw, …)` | сирі дані зберігаються як є |
| `raw: RawNews` у Pydantic-моделі | `TypedDict` може бути полем моделі |
| `TypeAdapter(list[RawNews])` | перевірка типу без моделі; створювати один раз на рівні модуля |

## Що далі { #next }

Типи стережуть код, модель — дані, а межа довіри нічого не губить. Але поки що це все живе всередині Python: Тарас бачить той самий `GET /api/news`, що й у кроці 1. Наступний розділ — [FastAPI і Pydantic: як замінити dict моделлю в API](newsitem_in_api.md): модель стає відповіддю сервісу, і болі кроку 1 закриваються один за одним.

**Офіційна документація:** [Pydantic: Models](https://pydantic.dev/docs/validation/latest/concepts/models/) — перевірка й серіалізація; [Pydantic: Validators](https://pydantic.dev/docs/validation/latest/concepts/validators/) — власні правила.

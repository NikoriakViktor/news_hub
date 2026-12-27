---
title: "FastAPI і Pydantic у проєкті: як перевіряти дані"
description: "Як додати Pydantic у проєкт на FastAPI: від словників до моделі NewsItem, перевірка коду mypy, перевірка даних під час роботи. Крок 2 агрегатора новин."
---

# FastAPI і Pydantic у проєкті: як перевіряти дані

**Коротко.** Заміни словники моделлю Pydantic: вона або створюється з правильними даними, або пояснює, що не так. Помилки в коді до запуску шукає `mypy` за анотаціями типів, а погані дані під час роботи зупиняє Pydantic. Потрібні обидва, і на цьому кроці додамо їх в агрегатор новин.

> **Код кроку:** [`steps/02_typing_pydantic`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/02_typing_pydantic).
>
> **Передумови:** [Крок 1. Перший API на FastAPI](../01_fastapi_basics/index.md) — сервіс над словниками і його болі; класи й `@classmethod`.

> **Що ти винесеш з цього кроку.** Ти візьмеш робочий, але «довірливий» сервіс з кроку 1 і навчиш його не вірити даним на слово. Помилки в коді знаходитиме `mypy` ще до запуску. Помилки в даних зупинятиме модель Pydantic `NewsItem`. Погані новини не зникатимуть мовчки: ти бачитимеш кожну разом з причиною. А `/docs` нарешті дізнається, які поля в новини.
>
> **Як читати.** На сторінках є питання «Подумай». Спершу дай відповідь сам, хоч навмання, і лише потім розгорни підказку. Тримай код кроку відкритим поруч: кожен вивід у книзі можна повторити.

## Де ми зараз { #where }

Після кроку 1 News Hub — HTTP-сервіс. `POST /api/scrape` збирає новини, `GET /api/news` віддає їх з фільтрами, `/docs` описує API. FastAPI бездоганно перевіряє **запит**: `limit=0` чи `lang=en` до коду не доходять.

Але новина всередині — словник з парсера, і через тиждень роботи Тарас приніс п'ять скарг ([Чому не dict: 5 проблем](../01_fastapi_basics/pains.md)):

| Біль кроку 1 | Вивід |
|---|---|
| сміття доходить до клієнта | новина «Коротко» і час `25:99` — у стрічці |
| словник нічого не обіцяє | новина без `category` → `GET /api/news?category=…` падає `500`, `KeyError: 'category'` |
| `/docs` не знає полів новини | `{'type': 'object', 'additionalProperties': True}` |
| мова й джерело — з шматка рядка | `/rus/news/ukr/1.html` → `uk`; категорія скрізь `''` |
| ручна перевірка тіла | два формати `422`; `ftp://www.rbc.ua/x` проходить |

FastAPI сам цього не вирішить: він перевіряє лише те, що описано типами, а новина типом не описана. Цей крок дає їй опис.

Для Дмитра це не дрібниця. Він будує фільтр, щоб у стрічці було менше шуму, а не більше. «Коротко» замість заголовка чи час `25:99` — це той самий шум, тільки вже з його власного сервісу. Фільтр має відсіювати биті записи на вході й чесно казати, що відкинув і чому.

## Проблема: словник нічого не обіцяє { #problem }

Почнімо з найменшого з болів. Новина — словник з п'ятьма рядками: `title`, `url`, `category`, `description`, `datetime`. Уяви, що тебе попросили просту функцію: показати заголовок великими літерами. Ти пишеш `item["titel"].upper()` — з одруківкою, як це буває о другій ночі.

??? question "Подумай: коли саме ти дізнаєшся про одруківку `titel`? Коли зберігаєш файл, коли запускаєш програму чи коли виконання дійде до цього рядка?"
    Лише тоді, коли рядок справді виконається:

    ```text
    KeyError: 'titel'
    ```

    Словник не знає, які ключі «правильні». Для нього `titel` — такий самий ключ, як `title`, просто його немає. Тож помилка чекає на запуск. А запуск — це часто найгірший момент: робота, справжні дані, користувачі.

Одруківка — лише перша з бід. Ось що ще ховається в даних стрічки:

- ключ може бути з одруківкою чи відсутнім: `item["titel"]` чи `item["category"]` — це `KeyError` під час запуску, як `500` у кроці 1;
- значення буває порожнім рядком: у знімку `category` і `description` порожні **в усіх** 168 новин;
- «дата» — це лише `"14:19"` або взагалі `""`;
- URL буває з чужого домену чи піддомену, і код, що «ріже» його як рядок, тихо помиляється.

??? question "Подумай: це одна проблема чи дві? Чим одруківка `titel` відрізняється від порожнього `datetime`?"
    Це **дві різні** проблеми.

    - Одруківка `titel` — помилка в **коді**. Її написав програміст. Вона є незалежно від того, які новини прийшли сьогодні.
    - Порожній `datetime` — особливість **даних**. Код може бути бездоганним, а сайт завтра віддасть щось нове.

    Тож потрібні дві речі: щоб помилки в коді знаходились **до** запуску, і щоб помилки в даних не проходили **далі** парсера.

## Ідея: склад, коректор і контролер { #idea }

Уяви склад, куди щодня приїжджають вантажівки з коробками.

- Перш ніж склад відкриється, **коректор** читає інструкції для працівників. Він помічає: «тут написано "візьми коробку з полиці Б-7", а полиці Б-7 немає». Коректор не бачить сьогоднішніх коробок. Він перевіряє лише, чи інструкції узгоджені між собою.
- Біля воріт стоїть **контролер**. Він відкриває кожну коробку, яка приїхала, і звіряє її з накладною. Бите й чуже він не пускає на склад, а відкладає з актом: що саме не так.
- Після воріт працівники **не перевіряють** коробки вдруге. Вони знають: усе, що всередині, пройшло контроль.

??? question "Подумай: хто з них у Python — `mypy`, а хто — Pydantic?"
    **`mypy` — коректор.** Він читає код до запуску й шукає місця, де код суперечить сам собі: ключ, якого немає в описі новини, забутий випадок «значення може бути `None`».

    **Pydantic — контролер біля воріт.** Він перевіряє справжні дані під час роботи: чи заголовок не закороткий, чи URL справді з rbc.ua, чи «14:19» — справжній час.

    Ворота — це **межа довіри**: місце, де «сирі» дані ззовні стають перевіреними. Одне не замінює іншого. Коректор не побачить битої коробки, а контролер не виправить помилку в інструкції.

## Що додаємо { #what }

Два рефакторинги стартового коду:

1. **Анотації типів.** Це підказки в коді: якого типу параметр чи результат. Їх читає `mypy` до запуску.
2. **Pydantic-модель `NewsItem`.** Вона перевіряє дані під час роботи. Pydantic — фундамент FastAPI, тож ця сама модель стане й відповіддю API.

| Що | Де | Розділ |
|---|---|---|
| анотації всіх функцій парсера, `list[dict]` → `list[RawNews]` (`TypedDict`), `mypy` | `news_hub/parser.py`, `examples/` | [Python TypedDict і mypy: як описати словник типами](type_hints_typeddict.md) |
| модель `NewsItem`: `Field`, `HttpUrl`, `Literal`, валідатори, `frozen`, JSON і JSON Schema | `news_hub/models.py` | [Pydantic приклад: модель новини з валідаторами](newsitem_model.md) |
| `validate_news` і `Rejected`: перевірені окремо, відхилені з причинами; знімок через `TypeAdapter` | `news_hub/models.py`, `news_hub/snapshot.py` | [Валідація даних у Python: як відсіяти погані записи](trust_boundary.md) |
| `NewsItem` в API: `response_model`, звіт з `rejected`, `HttpUrl` у тілі, моделі `Stats` і `ScrapeReport` | `news_hub/api.py`, `store.py` | [FastAPI і Pydantic: як замінити dict моделлю в API](newsitem_in_api.md) |

## Архітектура: було → стало { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["крок 1: словники скрізь"]
        direction LR
        H0["HTML rbc.ua"] --> P0["parse_rbc_news<br>list of dict"] --> S0["NewsStore<br>dict як є"] --> U0["GET /api/news<br>сміття, KeyError, object без полів"]
    end
    subgraph NEW ["крок 2: перевірка на межі"]
        direction LR
        H1["HTML або знімок"] --> P1["parser.py, snapshot.py<br>list of RawNews"] --> V["models.py<br>NewsItem, validate_news"]
        V -- "відхилені + причини" --> R["Rejected → звіт"]
        V -- "перевірені" --> OK["NewsStore → GET /api/news<br>list of NewsItem"]
    end
    OLD --> NEW

    class H0,H1,P1 step
    class P0,S0,U0 error
    class V warning
    class R error
    class OK success
```

Прочитай схему як шлях однієї новини:

- **Межа довіри.** Усе, що прийшло ззовні (HTML, файл, тіло HTTP-запиту), — «сире»: `RawNews`, лише рядки. Перевірка відбувається **один раз** — у `NewsItem`. Далі код працює з гарантіями.
- **Два інструменти — два моменти.** `mypy` ловить помилки в *коді* до запуску. Pydantic ловить помилки в *даних* під час роботи.
- **Нічого не губиться мовчки.** `validate_news` повертає не лише перевірені новини, а й відхилені з причинами.

??? question "Подумай: чому перевірка стоїть одразу після парсера, а не в `GET /api/news`, звідки новини йдуть до Тараса?"
    Бо місць використання стане багато: API, база (крок 3), бот (крок 9). Перевірок було б стільки ж, і кожна могла б трохи відрізнятися. А в кроці 1 ми бачили, що буває, коли сховище вже прийняло кривий словник: `500` на фільтрі. Одна перевірка на вході — і всі наступні кроки отримують уже `NewsItem`. Як працівники складу після воріт: їм не треба знати правил контролю, досить знати, що контроль був.

## Файли кроку { #files }

| Файл | Що в ньому | Новий? |
|---|---|---|
| [`news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/parser.py) | `parse_rbc_news` з анотаціями, `RawNews` (`TypedDict`), дві стратегії розбору окремими функціями | змінений |
| [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/models.py) | `NewsItem`, `Rejected`, `validate_news`, словники `CATEGORIES` і `LANGS` | новий |
| [`news_hub/snapshot.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/snapshot.py) | `load_snapshot` — знімок через `TypeAdapter(list[RawNews])` | змінений |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/api.py) | `response_model=list[NewsItem]`, `ScrapeReport`, `Stats`, `pages: list[HttpUrl]` з валідатором | змінений |
| [`news_hub/store.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/store.py) | `NewsStore` зберігає `NewsItem`; `guess_lang` і `guess_source` більше не потрібні | змінений |
| [`news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/scraper.py) | `PageResult` і `ScrapeOutcome` — моделі Pydantic, новини — `list[RawNews]` | змінений |
| [`examples/before_dict.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/examples/before_dict.py), [`after_typed.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/examples/after_typed.py) | ті самі помилки з `dict` і з типами — що бачить `mypy` | новий |
| [`tests/test_models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/tests/test_models.py) | тести моделі: поля з URL, піддомен, `None`, неправильні значення, `frozen`, `validate_news`, знімок | новий |
| [`tests/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/tests/test_api.py) | тести API; болі кроку 1 перевернуто: схема `NewsItem` у `/docs`, мова з розібраного URL | змінений |

## Порядок читання { #reading-order }

1. [Python TypedDict і mypy: як описати словник типами](type_hints_typeddict.md) — що насправді є в даних, `RawNews`, що бачить `mypy`, а чого не бачить.
2. [Pydantic приклад: модель новини з валідаторами](newsitem_model.md) — поля, обмеження, валідатори, `ValidationError`, JSON Schema.
3. [Валідація даних у Python: як відсіяти погані записи](trust_boundary.md) — `validate_news`, `Rejected`, знімок через `TypeAdapter`, тести.
4. [FastAPI і Pydantic: як замінити dict моделлю в API](newsitem_in_api.md) — модель у відповіді, звіт з відхиленими, `HttpUrl` у тілі; болі кроку 1 закрито.
5. [Контрольна точка](checkpoint.md) — перевірка, практика, самоперевірка, чого Pydantic не вирішить.

Теорія до кроку — [Частина III. Типи і Pydantic](../../02_typing_and_pydantic/README.md).

## Запуск { #run }

З папки кроку `steps/02_typing_pydantic`:

```bash
pip install -r requirements.txt
pytest -q                   # 25 passed
mypy --strict news_hub      # Success: no issues found in 7 source files
fastapi dev                 # → http://127.0.0.1:8000/docs
python -c "from news_hub.snapshot import load_snapshot; from news_hub.models import validate_news; print([len(x) for x in validate_news(load_snapshot())])"
```

??? question "Подумай: остання команда друкує список з двох чисел. Що це за числа, якщо `validate_news` повертає перевірені й відхилені новини?"
    Вона друкує `[168, 0]`: 168 перевірених новин і 0 відхилених. Стартовий парсер збирав коректні новини. Але тепер це не припущення, а факт, перевірений кодом.

Свіжа стрічка — коли `www.rbc.ua` доступний з твоєї мережі. Вивід тут не наводимо: він залежить від того, що сьогодні на сайті.

```python
import requests
from news_hub.parser import parse_rbc_news
from news_hub.models import validate_news

html = requests.get("https://www.rbc.ua/ukr/news/", headers={"User-Agent": "EduScraper/1.0"}, timeout=15).text
valid, rejected = validate_news(parse_rbc_news(html))
```

`requests` не входить у `requirements.txt` кроку. Встанови його окремо (`pip install requests`), якщо хочеш спробувати.

## Що далі { #next }

Почни з розділу [Анотації і `TypedDict`](type_hints_typeddict.md) і йди за [порядком читання](#reading-order); крок закриває [контрольна точка](checkpoint.md). А після кроку — ось що далі.

Після цього кроку сервіс вірить лише перевіреним даним, а `/docs` описує новину до поля. Лишилась друга слабкість з кроку 1: після перезапуску сховище порожнє. [Крок 3. База даних: SQLAlchemy і Alembic](../03_sqlalchemy_alembic/index.md) замінить `NewsStore` на базу з тими самими методами — і та сама модель `NewsItem` стане межею між базою і API.

**Офіційна документація:** [Python Types Intro](https://fastapi.tiangolo.com/uk/python-types/) — анотації типів; [Pydantic: Models](https://pydantic.dev/docs/validation/latest/concepts/models/) — перевірка й серіалізація.

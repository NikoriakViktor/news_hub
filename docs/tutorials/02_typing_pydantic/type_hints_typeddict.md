---
title: "Python TypedDict і mypy: як описати словник типами"
description: "TypedDict у Python на прикладі: чому dict нічого не гарантує, як mypy знаходить одруківку в ключі, що дає X | None і чим TypedDict відрізняється від Pydantic."
---

# Python TypedDict і mypy: як описати словник типами

**Коротко.** `TypedDict` описує словник з відомими ключами: які поля є і якого вони типу. Тоді `mypy` знайде одруківку в ключі ще до запуску. Під час роботи `TypedDict` нічого не перевіряє, це звичайний `dict`. Якщо дані приходять ззовні, потрібна модель Pydantic.

> Крок 2 · розділ 1 з 4. Код: [`news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/parser.py), [`examples/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/02_typing_pydantic/examples).
> Теорія: [Анотації типів у Python: Optional, Annotated, Protocol](../../02_typing_and_pydantic/type_hints.md).

> **Що ти винесеш з цього розділу.** Ти подивишся, що стартовий парсер зібрав насправді, і опишеш форму новини типом `RawNews`. Після цього `mypy` сам знаходитиме одруківки в ключах і забуті `None` — ще до запуску. І ти точно знатимеш, чого анотації **не** вміють.

## Історія: дві функції, які «пройшли перевірку» { #story }

Перше завдання в News Hub просте: на дашборді показати новину як «14 — ЗАГОЛОВОК». Потрібні дві маленькі функції: `headline` — заголовок великими літерами, і `hour` — година публікації числом. Ось як їх пишуть поверх словників зі стартового парсера:

```python title="examples/before_dict.py"
def parse() -> list[dict]:
    return [{"title": "Реформа ЗСУ", "url": "https://www.rbc.ua/rus/news/reforma-zsu", "datetime": ""}]


def headline(item: dict) -> str:
    return item["titel"].upper()          # одруківка в ключі


def hour(item: dict) -> int:
    return int(item["datetime"][:2])      # "" → ValueError, але mypy мовчить
```

У коді вже стоять анотації (`item: dict`, `-> str`), і програма **mypy** перевіряє їх до запуску. Її вердикт:

```text
$ mypy examples/before_dict.py
Success: no issues found in 1 source file
```

«Жодних проблем». Але обидві функції зламані: у `headline` одруківка в ключі, а `hour` впаде на новині без часу. Чому перевірка нічого не побачила? І що змінити, щоб побачила? Наприкінці розділу ти змусиш `mypy` знайти [обидві помилки](#mypy). Почнемо з того, що лежить у даних.

## Крок 1. Подивимось на дані { #task }

Перш ніж щось типізувати, подивимось, що стартовий парсер **насправді** зібрав. Відкрий Python-консоль у папці `steps/02_typing_pydantic`:

```python
import json
from collections import Counter
from urllib.parse import urlsplit

news = json.loads(open("data/rbc_news_snapshot.json", encoding="utf-8").read())
print("новин:", len(news), "| ключі:", list(news[0]))
print("перша:", news[1])
print("порожніх category:", sum(not n["category"] for n in news),
      "| description:", sum(not n["description"] for n in news),
      "| datetime:", sum(not n["datetime"] for n in news))
print("формати datetime:", Counter(len(n["datetime"]) for n in news))
print("домени:", Counter(urlsplit(n["url"]).hostname for n in news))
print("шляхи:", Counter("/".join(urlsplit(n["url"]).path.split("/")[1:3]) for n in news))
```

Що тут відбувається, рядок за рядком:

- `json.loads(...)` читає файл знімка в список словників;
- `sum(not n["category"] for n in news)` рахує новини, де `category` порожня: порожній рядок `""` вважається «хибним», тож `not ""` дає `True`, а `True` рахується як 1;
- `Counter(len(n["datetime"]) ...)` групує новини за довжиною рядка часу;
- `urlsplit(url)` ділить URL на частини: `hostname` (домен) і `path` (шлях).

??? question "Подумай: стартовий парсер працював і збирав новини. Як гадаєш, скільки зі 168 новин мають заповнену `category`?"
    Жодна:

    ```text
    новин: 168 | ключі: ['title', 'url', 'category', 'description', 'datetime']
    перша: {'title': 'У Путіна заявили, що вихід на мирну угоду з Україною "займе багато часу"', 'url': 'https://www.rbc.ua/rus/news/putina-zayavili-shcho-vihid-mirnu-ugodu-ukrayinoyu-1778325455.html', 'category': '', 'description': '', 'datetime': '14:19'}
    порожніх category: 168 | description: 168 | datetime: 31
    формати datetime: Counter({5: 137, 0: 31})
    домени: Counter({'www.rbc.ua': 167, 'auto.rbc.ua': 1})
    шляхи: Counter({'rus/news': 138, 'ukr/news': 30})
    ```

    `category` і `description` **порожні завжди**: стрічка новин їх просто не містить. Ключ є, а значення — `""`.

??? question "Подумай: категорії в HTML немає. А де вона все ж «захована»? Подивись на рядок «шляхи»."
    В адресі новини: `https://www.rbc.ua/rus/news/…`. Перша частина шляху — мова (`rus` або `ukr`), друга — розділ сайту (`news`). Тож категорію й мову доведеться **виводити з URL**. Це зробить модель у [наступному розділі](newsitem_model.md).

??? question "Подумай: формати `datetime` — `{5: 137, 0: 31}`. Що станеться з `int(item["datetime"][:2])` з нашої історії на кожному з двох форматів?"
    Рядок довжини 5 — це `"14:19"`. Для нього `[:2]` дає `"14"`, і `int` повертає 14. Дати там немає, лише час `"HH:MM"`.

    Рядок довжини 0 — це `""`. Для нього `[:2]` дає теж `""`, а `int("")` падає:

    ```text
    ValueError: invalid literal for int() with base 10: ''
    ```

    Таких новин 31. Функція `hour` зламається на кожній з них.

Ще одна деталь з виводу: одна новина прийшла з піддомену `auto.rbc.ua`, а не з `www.rbc.ua`. Код, який «ріже» URL як рядок, на ній помилиться. Цей випадок ти розбереш у [«Знайди помилку»](checkpoint.md#find-bug).

Підсумок розвідки: зі словником `list[dict]` усе це з'ясовується лише під час запуску. Задача розділу — описати форму новини так, щоб помилки в коді, який з нею працює, знаходились **до** запуску.

## Крок 2. Ідея: етикетка на коробці { #idea }

Уяви, що на кожній коробці на складі є етикетка: «тут п'ять рядків: title, url, category, description, datetime». Працівник читає інструкцію «візьми з коробки `titel`». Коректор, який звіряє інструкції з етикетками, одразу каже: «такого в коробці не буває».

Але етикетка — лише напис. Вона не заважає комусь покласти в коробку камінь. Щоб це помітити, коробку треба відкрити.

??? question "Подумай: якщо етикетка — це анотація типу, а коректор — `mypy`, то що з цього вміє помітити `mypy`: одруківку в ключі чи число замість рядка в справжніх даних?"
    Лише одруківку в ключі. `mypy` читає код і порівнює його з «етикетками». Справжніх даних він не бачить: вони з'являються лише під час роботи програми. Тримай цю межу в голові — до неї ми повернемося [наприкінці розділу](#runtime).

## Крок 3. Анотації типів { #annotations }

**Анотація типу** — підказка в коді, якого типу змінна, параметр чи результат функції. Наприклад, `def headline(item: RawNews) -> str` каже: «параметр `item` — це `RawNews`, результат — рядок».

Python цю підказку **не перевіряє** під час роботи. Перевіряє окрема програма — **mypy**. Вона запускається до програми, як лінтер, і шукає місця, де код суперечить анотаціям.

Найпростіші анотації — це назви типів: `title: str`, `count: int`. Для колекцій у квадратних дужках пишуть, що всередині: `list[str]` — список рядків, `dict[str, str]` — словник, де і ключі, і значення — рядки.

Дві анотації в цьому кроці особливо важливі:

- `X | None` означає «або `X`, або `None`». Наприклад, `published_time: time | None` — час публікації, якого може не бути.
- `Literal["uk", "ru"]` означає «лише одне з цих значень». Так ми опишемо мову новини.

??? question "Подумай: поле `published_time` має тип `time | None`. Що це змушує робити код, який читає `item.published_time.hour`?"
    Спершу перевірити, що значення не `None`. Інакше `mypy` скаже, що в `None` немає атрибута `hour`. Анотація чесно описує дані: у 31 новини часу немає. І `mypy` не дасть про це забути. Ти побачиш це в [розгадці](#mypy).

Ось усі записи, які трапляються в агрегаторі. Читай таблицю так: ліворуч — як записати, посередині — що це означає, праворуч — де саме це стоїть у коді News Hub.

| Запис | Що означає | Приклад з агрегатора |
|---|---|---|
| `str`, `int`, `bool` | простий тип | `title: str` |
| `list[str]` | список рядків | `ITEM_SELECTORS: list[tuple[str, str]]` |
| `dict[str, str]` | словник: ключ → значення | `CATEGORIES: dict[str, str]` |
| `set[str]` | множина | `seen_urls: set[str]` |
| <code>X &#124; None</code> | або `X`, або `None` | <code>published_time: time &#124; None</code>, <code>_find_tag(...) -&gt; Tag &#124; None</code> |
| `Literal["uk", "ru"]` | лише ці значення | `lang` |
| `TypedDict` | словник з **відомими** ключами й типами | `RawNews` |
| `Callable[[Tag], bool]` | функція: аргументи → результат | фільтр тегів у `_find_tag` |

Два рядки таблиці варто пояснити окремо. `tuple[str, str]` — кортеж рівно з двох рядків: у `ITEM_SELECTORS` це пара «тег, CSS-клас». `Callable[[Tag], bool]` — «функція, яка приймає `Tag` і повертає `bool`». Так у `_find_tag` описано умову пошуку: ти передаєш маленьку функцію-фільтр, а `_find_tag` застосовує її до тегів.

## Крок 4. `RawNews` замість `dict` { #rawnews }

`dict` без уточнень — це «будь-які ключі, будь-які значення». Нам потрібен словник з **відомими** ключами. Для цього є `TypedDict`: клас, який описує, які ключі має словник і якого типу їхні значення.

Новина з парсера лишається словником, але тепер з **описаними** ключами:

```diff title="news_hub/parser.py (фрагмент)"
+class RawNews(TypedDict):
+    """Одна новина так, як її дає HTML: лише рядки, ще не перевірені."""
+    title: str
+    url: str
+    category: str
+    description: str
+    datetime: str
+
+
-def parse_rbc_news(html: str) -> list[dict]:
+def parse_rbc_news(html: str) -> list[RawNews]:
     """HTML сторінки rbc.ua → список сирих новин."""
     soup = BeautifulSoup(html, "html.parser")
-    news_list = []
-    seen_urls = set()
+    seen_urls: set[str] = set()
+    # Стратегія 2 — якщо контейнерів немає або вони нічого не дали
+    return _parse_containers(soup, seen_urls) or _parse_links(soup, seen_urls)
```

Прочитаймо зміни:

1. **`class RawNews(TypedDict)`** — опис новини: п'ять ключів, і всі значення — рядки. Слово «Raw» (сирий) нагадує: це дані такими, як їх дав HTML, ще без перевірки.
2. **`-> list[RawNews]`** — функція тепер обіцяє список саме таких словників, а не «якихось».
3. **`seen_urls: set[str]`** — множина вже бачених адрес, щоб не додати новину двічі. Анотація каже, що там лише рядки.
4. **Останній рядок** — вибір стратегії. Спершу пробуємо контейнери (`_parse_containers`). Якщо вони повернули порожній список, оператор `or` бере результат другої стратегії (`_parse_links`).

Крім `RawNews`, у `parser.py` змінилося ще кілька речей. Головне з них: логіку розбору **не змінено**. Ми міняли підписи функцій, а не те, що вони роблять. Тому 168 новин знімка — ті самі.

| Зміна | Навіщо |
|---|---|
| анотації всіх функцій і констант (`ITEM_SELECTORS: list[tuple[str, str]]`, `seen_urls: set[str]`) | `mypy --strict` перевіряє весь модуль |
| дві стратегії — окремі функції `_parse_containers` і `_parse_links` | кожну легше читати й тестувати; `parse_rbc_news` лише вибирає |
| пошук тегів — у <code>_find_tag(item, match) -&gt; Tag &#124; None</code> | `find()` у BeautifulSoup може повернути не `Tag`; `isinstance` один раз, а не в кожному місці |
| логіку розбору **не змінено** | рефакторинг підписів, а не поведінки: 168 новин знімка — ті самі |

??? question "Подумай: навіщо винести пошук тегів у `_find_tag(item, match) -> Tag | None`, а не кликати `item.find(...)` прямо?"
    Метод `find()` у BeautifulSoup може повернути не лише тег (`Tag`), а й інші об'єкти або `None`. Для `mypy --strict` це означає: перед кожним використанням треба перевірити, що прийшов справді тег. `_find_tag` робить цю перевірку (`isinstance`) **один раз**, а решта коду отримує чесне `Tag | None`.

Подивимось, як працює вибір стратегії. Візьмемо HTML з трьома посиланнями і без контейнерів новин:

```python
from news_hub.parser import parse_rbc_news

html = ('<a href="/rus/news/putina-1778325455.html">14:19 У Путіна заявили про мирну угоду</a>'
        '<a href="/ukr/news/">Новини</a>'
        '<a href="https://auto.rbc.ua/rus/news/speka-1.html">Спека після холодів: як уберегтися</a>')
for n in parse_rbc_news(html):
    print(n)
```

??? question "Подумай: скільки новин поверне парсер? Яке посилання він відкине, і чи відкине новину з чужого піддомену `auto.rbc.ua`?"
    Дві новини:

    ```text
    {'title': 'У Путіна заявили про мирну угоду', 'url': 'https://www.rbc.ua/rus/news/putina-1778325455.html', 'category': '', 'description': '', 'datetime': '14:19'}
    {'title': 'Спека після холодів: як уберегтися', 'url': 'https://auto.rbc.ua/rus/news/speka-1.html', 'category': '', 'description': '', 'datetime': ''}
    ```

    Відкинуто лише пункт меню «Новини»: його текст коротший за 10 символів. Новину з `auto.rbc.ua` парсер пропустив. Він відсіює лише те, що точно не новина. Перевіряти решту — справа `NewsItem` з [наступного розділу](newsitem_model.md).

    Зверни увагу ще на дві речі. Час `14:19` відрізано від заголовка й покладено в `datetime`. Відносне посилання `/rus/news/…` стало повним `https://www.rbc.ua/rus/news/…`.

Ось той самий шлях на схемі:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. стратегія 1: _parse_containers"]
        direction LR
        C1["ITEM_SELECTORS<br>div.newsline__item, …"] --> C2["нічого не знайдено"] --> C3["повертає []"]
    end
    subgraph S2 ["2. [] or …: стратегія 2, _parse_links"]
        direction LR
        L1["усі a з /news/ у href"] --> L2["3 посилання"]
    end
    subgraph S3 ["3. кожне посилання"]
        direction LR
        A1["14:19 У Путіна заявили…<br>час відрізано"] ~~~ A2["Новини<br>коротше 10 символів"] ~~~ A3["Спека після холодів…<br>auto.rbc.ua, без часу"]
    end
    subgraph S4 ["4. результат"]
        direction LR
        R1["list of RawNews<br>2 новини"]
    end
    S1 --> S2 --> S3 --> S4

    class C1,L1,L2 step
    class C2,C3 warning
    class A1,A3 decision
    class A2 error
    class R1 success
```

!!! warning "`TypedDict` і Pydantic на Python 3.10–3.11"
    `RawNews` імпортується з `typing_extensions`, а не з `typing`. Pydantic перевіряє `TypedDict` з `typing` лише на Python 3.12+. На Python 3.10 той самий клас з `from typing import TypedDict` у `TypeAdapter(list[RawNews])` дає:

    ```text
    pydantic.errors.PydanticUserError: Please use `typing_extensions.TypedDict` instead of `typing.TypedDict` on Python < 3.12.
    ```

    `typing_extensions` встановлюється разом із Pydantic і є в `requirements.txt` кроку. З ним усі 25 тестів кроку проходять і на 3.11, і на 3.12.

## Розгадка: що бачить `mypy` { #mypy }

Повернімося до двох зламаних функцій з історії. Ось вони ж, але з новими типами: `headline` отримує `RawNews`, а `hour` — модель `NewsItem` з наступного розділу, де час — це `time | None`:

```python title="examples/after_typed.py"
from news_hub.models import NewsItem
from news_hub.parser import RawNews


def headline(item: RawNews) -> str:
    return item["titel"].upper()          # та сама одруківка


def hour(item: NewsItem) -> int:
    return item.published_time.hour       # у 31 новини часу немає (None)
```

??? question "Подумай: що тепер скаже `mypy`? Скільки помилок він знайде і в яких рядках?"
    Обидві:

    ```text
    $ mypy examples/before_dict.py
    Success: no issues found in 1 source file
    $ mypy examples/after_typed.py
    examples/after_typed.py:7: error: TypedDict "RawNews" has no key "titel"  [typeddict-item]
    examples/after_typed.py:7: note: Did you mean "title"?
    examples/after_typed.py:11: error: Item "None" of "time | None" has no attribute "hour"  [union-attr]
    Found 2 errors in 1 file (checked 1 source file)
    ```

    - Для `dict` будь-який ключ «правильний», тому `mypy` мовчав, а помилка чекала на запуск.
    - З `TypedDict` `mypy` знає ключі й навіть підказує `Did you mean "title"?`.
    - `time | None` змушує обробити `None` — саме той випадок, який у справжніх даних трапляється 31 раз.

Ось і розгадка. `mypy` у першій версії не був сліпим. Йому просто **нічого не повідомили**: анотація `dict` означає «тут може бути що завгодно». Перевірка така точна, наскільки точний опис даних.

Весь пакет перевіряється в найсуворішому режимі:

```text
$ mypy --strict news_hub
Success: no issues found in 7 source files
```

`--strict` вмикає найсуворіші перевірки: кожна функція має анотації, і жодного неявного `Any`. `Any` — це особливий тип «що завгодно»: з ним `mypy` перестає перевіряти.

??? question "Подумай: а що скаже `--strict` про той самий `before_dict.py`, з яким звичайний режим не мав претензій?"
    Тепер він уже не «чистий»:

    ```text
    $ mypy --strict examples/before_dict.py
    examples/before_dict.py:4: error: Missing type arguments for generic type "dict"  [type-arg]
    examples/before_dict.py:8: error: Missing type arguments for generic type "dict"  [type-arg]
    examples/before_dict.py:9: error: Returning Any from function declared to return "str"  [no-any-return]
    examples/before_dict.py:12: error: Missing type arguments for generic type "dict"  [type-arg]
    Found 4 errors in 1 file (checked 1 source file)
    ```

    `mypy` вимагає сказати, що в `dict` (`Missing type arguments`). І помічає `Returning Any`: функція обіцяє `str`, а повертає «що завгодно» зі словника. Тобто `--strict` прямо каже: `dict` без параметрів нічого не гарантує.

## Пастка: анотації — не перевірка під час роботи { #runtime }

Ми описали новину типом. Здається, тепер у `RawNews` не потрапить нічого зайвого. Перевіримо. Запишемо в `RawNews` число замість заголовка і `None` замість адреси. Коментар `# type: ignore` просить `mypy` не скаржитися на цей рядок: так ми імітуємо дані, які прийшли ззовні й `mypy` не бачив.

```python
from news_hub.parser import RawNews

item: RawNews = {"title": 42, "url": None, "category": "", "description": "", "datetime": ""}  # type: ignore
print(type(item), item["title"], item["url"])
```

??? question "Подумай: Python кине помилку чи спокійно створить такий словник?"
    Спокійно створить:

    ```text
    <class 'dict'> 42 None
    ```

    Під час роботи `RawNews` — звичайний `dict`. Анотації — лише підказки, і Python їх не перевіряє.

**Правило з цього випадку:** дані з інтернету не читали нашого коду й анотацій. Їх треба **перевіряти під час роботи**. Це робить Pydantic — у [наступному розділі](newsitem_model.md). Докладніше, що з анотацій бачить сам Python під час роботи, а що лише `mypy`, — [у теорії](../../02_typing_and_pydantic/type_hints.md#runtime).

!!! tip "Поглиблено"
    [typing — Support for type hints](https://docs.python.org/3/library/typing.html), [mypy: Type hints cheat sheet](https://mypy.readthedocs.io/en/stable/cheat_sheet_py3.html), [TypedDict](https://docs.python.org/3/library/typing.html#typing.TypedDict), [PEP 604 (`X | None`)](https://peps.python.org/pep-0604/), [FastAPI: Python Types Intro](https://fastapi.tiangolo.com/python-types/) — навіщо FastAPI анотації.

## Підсумок і правило { #rule }

1. Анотація типу — підказка про форму даних. Python її не перевіряє, а `mypy` перевіряє код до запуску.
2. `mypy` такий точний, наскільки точний твій опис. Голий `dict` означає «що завгодно», і `mypy` мовчить.
3. `TypedDict` описує словник з відомими ключами. Тоді одруківку в ключі видно до запуску, ще й з підказкою.
4. `X | None` чесно каже «значення може не бути», і `mypy` змушує обробити цей випадок.
5. Анотації перевіряють **код**, а не **дані**. Для даних потрібна перевірка під час роботи.

!!! tip "Правило"
    Опиши форму даних типом (`TypedDict`, `X | None`, `Literal`), а не тримай її в голові. Тоді одруківку в ключі чи забутий `None` знайде `mypy` до запуску, а не `KeyError` у роботі. Але пам'ятай: анотації перевіряють **код**, а не **дані**.

## Перевір себе { #questions }

1. У функції `def city(item: dict) -> str: return item["sity"]` є одруківка. Чи знайде її `mypy` у звичайному режимі? А якщо замінити `dict` на `TypedDict` з ключем `city`?
2. Парсер отримав HTML з посиланням `<a href="/ukr/news/x.html">Спорт</a>`. Чи потрапить воно в результат `parse_rbc_news`? Чому?
3. Чому `datetime` у `RawNews` має тип `str`, а не `time`?
4. Ти пишеш `print(item.published_time.hour)` і `mypy` скаржиться на `union-attr`. Як виправити код?

??? success "Відповіді"

    1. У звичайному режимі — ні: для `dict` будь-який ключ «правильний». З `TypedDict` — так, як з `titel` у `after_typed.py`: `has no key "sity"` і підказка `Did you mean "city"?`.
    2. Ні. Текст «Спорт» коротший за 10 символів, тож парсер вважає його пунктом меню, а не новиною.
    3. `RawNews` описує дані такими, як їх дав HTML: там лише рядки, і часто ще й порожні. Перетворити рядок на справжній час (і відкинути `"25:99"`) — робота перевірки, тобто `NewsItem`.
    4. Спершу обробити `None`: `if item.published_time is not None: print(item.published_time.hour)`.

## Довідка { #reference }

Копії таблиць з розділу для швидкого пошуку.

| Запис | Що означає | Приклад з агрегатора |
|---|---|---|
| `str`, `int`, `bool` | простий тип | `title: str` |
| `list[str]` | список рядків | `ITEM_SELECTORS: list[tuple[str, str]]` |
| `dict[str, str]` | словник: ключ → значення | `CATEGORIES: dict[str, str]` |
| `set[str]` | множина | `seen_urls: set[str]` |
| <code>X &#124; None</code> | або `X`, або `None` | <code>published_time: time &#124; None</code>, <code>_find_tag(...) -&gt; Tag &#124; None</code> |
| `Literal["uk", "ru"]` | лише ці значення | `lang` |
| `TypedDict` | словник з **відомими** ключами й типами | `RawNews` |
| `Callable[[Tag], bool]` | функція: аргументи → результат | фільтр тегів у `_find_tag` |

Що змінилося в `parser.py`, крім `RawNews`:

| Зміна | Навіщо |
|---|---|
| анотації всіх функцій і констант (`ITEM_SELECTORS: list[tuple[str, str]]`, `seen_urls: set[str]`) | `mypy --strict` перевіряє весь модуль |
| дві стратегії — окремі функції `_parse_containers` і `_parse_links` | кожну легше читати й тестувати; `parse_rbc_news` лише вибирає |
| пошук тегів — у <code>_find_tag(item, match) -&gt; Tag &#124; None</code> | `find()` у BeautifulSoup може повернути не `Tag`; `isinstance` один раз, а не в кожному місці |
| логіку розбору **не змінено** | рефакторинг підписів, а не поведінки: 168 новин знімка — ті самі |

**Поглиблено:** [typing — Support for type hints](https://docs.python.org/3/library/typing.html), [mypy: Type hints cheat sheet](https://mypy.readthedocs.io/en/stable/cheat_sheet_py3.html), [TypedDict](https://docs.python.org/3/library/typing.html#typing.TypedDict), [PEP 604 (`X | None`)](https://peps.python.org/pep-0604/), [FastAPI: Python Types Intro](https://fastapi.tiangolo.com/python-types/) — навіщо FastAPI анотації.

Вивід у розділі перевірено 2026-12-09 на Pydantic 2.14 і mypy з `requirements.txt` кроку.

## Що далі { #next }

`mypy` тепер стереже код, але дані під час роботи все ще ніхто не перевіряє: `{"title": 42}` проходить мовчки. Природне наступне питання — як зробити об'єкт, який **або перевірений, або не створений**: [Pydantic приклад: модель новини з валідаторами](newsitem_model.md).

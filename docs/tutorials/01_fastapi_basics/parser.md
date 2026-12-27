---
title: "Парсер новин на Python: приклад з BeautifulSoup"
description: "Як написати парсер новин на Python: пошук карток і посилань у HTML, запасна стратегія, дата й повна адреса, видалення дублікатів і тести без мережі."
---

# Парсер новин на Python: приклад з BeautifulSoup

**Коротко.** Парсер новин бере HTML сторінки, знаходить у ньому картки новин і дістає заголовок, адресу й час. Верстка чужого сайту змінюється, тому тримай список селекторів і запасний варіант – пошук за посиланнями. Парсер лише дістає рядки, а перевіряє їх уже модель Pydantic.

> Крок 1 · розділ 3 з 7. Код: [`news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/parser.py), [`tests/test_parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/tests/test_parser.py).
> Теорія: [Парсинг сайту на Python: BeautifulSoup з прикладами](../../01_http_and_rest/html_parsing.md), [Веб скрапінг: чи це законно, robots.txt і правила](../../01_http_and_rest/scraping_responsibly.md).

> **Що ти винесеш з цього розділу.** Сховище є, але звідки в ньому новини? Їх дає `parse_rbc_news` — стартовий парсер, з якого почався проєкт. Ти пройдеш його рядок за рядком на справжньому фрагменті стрічки rbc.ua, запустиш із Python і побачиш, як він обирає між двома стратегіями, де бере заголовок, адресу й час і де помиляється. Після цього `POST /api/scrape` у наступному розділі перестане бути чорною скринькою.

## Задача { #task }

У [розділі 2](depends_and_lifespan.md) ендпоінти отримали сховище через `Depends`. Наповнювати його буде `POST /api/scrape` ([розділ 4](scrape_endpoint.md)): скрапер завантажує сторінки rbc.ua, а з HTML новини дістає `parse_rbc_news(html) -> list[dict]`.

Цей парсер написали до FastAPI, і він лишається в проєкті до кінця книги. Перш ніж будувати над ним API, треба розуміти, що саме він повертає і коли може повернути не те. Як подивитися на стрічку в браузері перед тим, як писати такий парсер, — [Chrome DevTools: вкладки Network і Elements для парсингу](../../01_http_and_rest/browser_devtools.md).

??? question "Подумай: парсер отримав сторінку rbc.ua. Що він має знайти на ній, щоб скласти одну новину? Де ці дані можуть лежати в HTML?"
    Заголовок (текст посилання чи заголовка `h2`/`h3`), адресу (атрибут `href`), рубрику (якийсь `span` з класом на кшталт `category`), короткий опис (`p`) і час (тег `<time>` або текст «14:19»). Усе це лежить усередині блоку однієї новини. Головне питання — як знайти цей блок, якщо його клас ти не контролюєш.

## Ідея: сортувальник пошти { #idea }

Уяви сортувальника на пошті. Більшість листів — у стандартних конвертах з полями «кому», «адреса», «індекс»: їх він розбирає за полями. Але інколи приходить лист у саморобному конверті, де все написано одним рядком. Сортувальник не викидає його, а читає як є і витягає хоча б адресу.

`parse_rbc_news` працює так само:

| Пошта | Парсер |
|---|---|
| стандартні конверти з полями | **контейнери**: блоки новин з відомими CSS-класами (`ITEM_SELECTORS`), з рубрикою, описом, часом |
| список відомих форматів конвертів | `ITEM_SELECTORS` — кілька варіантів верстки |
| саморобний конверт, один рядок | **посилання**: будь-яке `<a href="…/news/…">` з текстом «21:24 Заголовок» |
| той самий лист двічі не реєструють | `seen_urls`: адреса новини, яку вже бачили, пропускається |

## Файл і запуск { #files }

Увесь парсер — один файл, 130 рядків: [`news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/parser.py). Працюватимемо з двома збереженими сторінками, на яких у [кроці 5](../05_api_testing/html_fixtures.md) запрацюють тести:

| Файл | Що там |
|---|---|
| [`steps/05_api_testing/tests/fixtures/rbc_newsline_item.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/rbc_newsline_item.html) | справжній фрагмент стрічки rbc.ua з інспектора браузера: `div.item > a > span.time` |
| [`steps/05_api_testing/tests/fixtures/demo_newsline.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/demo_newsline.html) | демо-розмітка з контейнерами `div.newsline__item` і тегом `<time datetime>` |

Як запускались приклади цієї сторінки: з папки `steps/01_fastapi_basics`, Python 3.12 і віртуальне середовище з `requirements.txt` кроку (beautifulsoup4 4.15.0). Кожен фрагмент — окремий файл, запущений як `python - < файл.py`, щоб пакет `news_hub` з поточної папки знаходився без встановлення.

Перший запуск — увесь парсер на справжньому фрагменті:

```python
from pathlib import Path

from news_hub.parser import parse_rbc_news

FIXTURES = Path("../05_api_testing/tests/fixtures")
html = (FIXTURES / "rbc_newsline_item.html").read_text(encoding="utf-8")
for news in parse_rbc_news(html):
    print(news)
```

```text
{'title': 'США хочуть підкупити кубинців безплатним інтернетом, - AP', 'url': 'https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html', 'category': '', 'description': '', 'datetime': '02:06'}
```

Одна новина, п'ять рядків-ключів. Рубрики й опису немає, час — «02:06». Звідки саме це взялося — далі.

## Зміна 1: дерево і вибір стратегії { #strategy }

Функція, з якої все починається, — у кінці файлу:

```python title="news_hub/parser.py (фрагмент)"
def parse_rbc_news(html: str) -> list[dict]:
    """HTML сторінки rbc.ua → список сирих новин."""
    soup = BeautifulSoup(html, "html.parser")
    seen_urls: set[str] = set()
    # Стратегія 2 — якщо контейнерів немає або вони нічого не дали
    return _parse_containers(soup, seen_urls) or _parse_links(soup, seen_urls)
```

Прочитаймо:

- `BeautifulSoup(html, "html.parser")` будує з рядка **дерево** тегів. `"html.parser"` — вбудований у Python парсер; чому саме він — [Парсинг HTML → який парсер](../../01_http_and_rest/html_parsing.md#parsers).
- `seen_urls` — одна множина на обидві стратегії: адреси новин, які вже потрапили в результат.
- `A or B` повертає `A`, якщо він «істинний», інакше `B`. Порожній список хибний, тож запасна стратегія викликається, лише коли контейнери нічого не дали.

Стратегія контейнерів починається з пошуку блоків новин:

```python title="news_hub/parser.py (фрагмент)"
ITEM_SELECTORS: list[tuple[str, str]] = [
    ("div", "newsline__item"),
    ("li", "newsline__item"),
    ("div", "news-feed__item"),
    ("div", "news-item"),
    ("article", "news-item"),
    ("article", "article-item"),
]
...
def _parse_containers(soup: BeautifulSoup, seen_urls: set[str]) -> list[dict]:
    """Стратегія 1: специфічні CSS-класи контейнерів новин."""
    items: list[Tag] = []
    for tag, cls in ITEM_SELECTORS:
        found = [t for t in soup.find_all(tag, class_=cls) if isinstance(t, Tag)]
        if found:
            items = found
            break
```

`soup.find_all("div", class_="newsline__item")` — усі `div`, серед класів яких є `newsline__item`. Перша пара, що щось знайшла, перемагає. Що знаходить кожна пара на справжньому фрагменті?

```python
from pathlib import Path

from bs4 import BeautifulSoup

from news_hub.parser import ITEM_SELECTORS

html = Path("../05_api_testing/tests/fixtures/rbc_newsline_item.html").read_text(encoding="utf-8")
soup = BeautifulSoup(html, "html.parser")
print(type(soup).__name__, "| перший тег:", soup.find(True).name)
for tag, cls in ITEM_SELECTORS:
    print(f"find_all({tag!r}, class_={cls!r}) →", len(soup.find_all(tag, class_=cls)))
```

??? question "Подумай: у фрагменті rbc.ua блок новини — `div.item`. Скільки контейнерів знайде список?"
    ```text
    BeautifulSoup | перший тег: html
    find_all('div', class_='newsline__item') → 0
    find_all('li', class_='newsline__item') → 0
    find_all('div', class_='news-feed__item') → 0
    find_all('div', class_='news-item') → 0
    find_all('article', class_='news-item') → 0
    find_all('article', class_='article-item') → 0
    ```

    Жодного. Клас `item` у списку немає, тож `_parse_containers` повертає `[]`, і справжню розмітку rbc.ua розбирає **запасна** стратегія. `soup.find(True)` — перший **тег**: коментар на початку файлу тегом не є.

## Зміна 2: запасна стратегія — посилання { #links }

```python title="news_hub/parser.py (фрагмент)"
def _parse_links(soup: BeautifulSoup, seen_urls: set[str]) -> list[dict]:
    """Стратегія 2: пряме сканування посилань /news/ (текст «21:24 Заголовок»)."""
    news_list: list[dict] = []
    for a in soup.find_all("a", href=True):
        if not isinstance(a, Tag):
            continue
        href = str(a.get("href") or "")
        if "/news/" not in href:
            continue

        raw_text = a.get_text(separator=" ", strip=True)
        title = re.sub(r"^\d{1,2}:\d{2}\s*", "", raw_text).strip()
        if len(title) < 10:
            continue

        full_url = _absolute(href)
        if full_url in seen_urls:
            continue
        seen_urls.add(full_url)

        time_match = re.match(r"^(\d{1,2}:\d{2})", raw_text)
        news_list.append({"title": title, "url": full_url, "category": "", "description": "",
                          "datetime": time_match.group(1) if time_match else ""})
    return news_list
```

Пройдемо його руками на тому самому фрагменті:

```python
import re
from pathlib import Path

from bs4 import BeautifulSoup

from news_hub.parser import _absolute

html = Path("../05_api_testing/tests/fixtures/rbc_newsline_item.html").read_text(encoding="utf-8")
soup = BeautifulSoup(html, "html.parser")
links = soup.find_all("a", href=True)
print("посилань з href:", len(links))
a = links[0]
href = str(a.get("href") or "")
print("'/news/' in href:", "/news/" in href)
raw_text = a.get_text(separator=" ", strip=True)
print("raw_text:", repr(raw_text))
title = re.sub(r"^\d{1,2}:\d{2}\s*", "", raw_text).strip()
print("title:   ", repr(title), "| довжина:", len(title))
print("url:     ", _absolute(href))
print("час:     ", re.match(r"^(\d{1,2}:\d{2})", raw_text).group(1))
```

```text
посилань з href: 1
'/news/' in href: True
raw_text: '02:06 США хочуть підкупити кубинців безплатним інтернетом, - AP'
title:    'США хочуть підкупити кубинців безплатним інтернетом, - AP' | довжина: 57
url:      https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html
час:      02:06
```

Рядок за рядком:

- `find_all("a", href=True)` — лише посилання, у яких **є** `href`. `<a name="top">` без адреси сюди не потрапить.
- `"/news/" not in href` — відсіює меню, рекламу, посилання на розділи. Новини rbc.ua мають у шляху `/news/`.
- `get_text(separator=" ", strip=True)` — текст посилання і всіх його нащадків: час у `<span class="time">` і заголовок поруч. `strip=True` прибирає відступи кожного шматка, а `separator=" "` ставить між ними пробіл. Без нього вийшло б «02:06США» ([`get_text` докладно](../../01_http_and_rest/html_parsing.md#get-text)).
- `re.sub(r"^\d{1,2}:\d{2}\s*", "", …)` — відрізає час **на початку** рядка. Регулярний вираз тут працює з готовим текстом, а не з HTML.
- `len(title) < 10` — коротке посилання («Ще», «Усі новини») новиною не вважається.
- `_absolute(href)` — повна адреса; `seen_urls` — без дублікатів.
- `datetime` — лише «HH:MM» з початку тексту. Дати в стрічці посилань немає.

## Зміна 3: контейнер — поле за полем { #containers }

Тепер демо-розмітка, де контейнери є:

```python
from pathlib import Path

from news_hub.parser import parse_rbc_news

html = Path("../05_api_testing/tests/fixtures/demo_newsline.html").read_text(encoding="utf-8")
for news in parse_rbc_news(html):
    print(news)
```

```text
{'title': 'Уряд затвердив новий бюджет на 2024 рік', 'url': 'https://www.rbc.ua/ukr/news/2024/1234/', 'category': 'Економіка', 'description': '', 'datetime': '2024-05-08T10:30:00'}
{'title': 'Збірна України перемогла у фіналі', 'url': 'https://www.rbc.ua/ukr/news/2024/5678/', 'category': 'Спорт', 'description': '', 'datetime': '2024-05-08T09:15:00'}
```

Тут є рубрика і повна дата. Усередині кожного контейнера парсер шукає теги через дві маленькі функції:

```python title="news_hub/parser.py (фрагмент)"
def _classes(tag: Tag) -> str:
    return " ".join(tag.get_attribute_list("class"))


def _find_tag(item: Tag, match: Callable[[Tag], bool]) -> Tag | None:
    found = item.find(match)
    return found if isinstance(found, Tag) else None
```

- `_classes` — усі класи тегу одним рядком. `class` у HTML багатозначний (`class="title big"` — два класи), і BeautifulSoup віддає його списком.
- `_find_tag` — `item.find(функція)`: перший нащадок, для якого функція повернула `True`, або `None`.

А ось поля:

```python title="news_hub/parser.py (фрагмент)"
        title_tag = (
            _find_tag(item, lambda t: t.name == "a" and "title" in _classes(t))
            or _find_tag(item, lambda t: t.name in ("h2", "h3"))
            or _find_tag(item, lambda t: t.name == "a")
        )
        ...
        href = _item_href(title_tag, item)
        if not href:                          # картка без жодного посилання — новину нікуди вести
            continue
        ...
        cat_tag = _find_tag(item, lambda t: t.name in ("span", "div", "a") and any(
            key in _classes(t) for key in ("categor", "rubric", "section")))
        ...
        desc_tag = _find_tag(item, lambda t: t.name == "p") or _find_tag(
            item, lambda t: t.name == "div" and any(k in _classes(t) for k in ("desc", "lead", "anons", "text")))
        ...
        time_tag = _find_tag(item, lambda t: t.name == "time")
        if time_tag:
            dt = str(time_tag.get("datetime") or "") or time_tag.get_text(strip=True)
```

Що кожна лямбда знаходить у першому контейнері демо-розмітки:

```python
from pathlib import Path

from bs4 import BeautifulSoup

from news_hub.parser import _classes, _find_tag, _item_href

html = Path("../05_api_testing/tests/fixtures/demo_newsline.html").read_text(encoding="utf-8")
soup = BeautifulSoup(html, "html.parser")
item = soup.find_all("div", class_="newsline__item")[0]

title_tag = _find_tag(item, lambda t: t.name == "a" and "title" in _classes(t))
print("title_tag:", title_tag.name, title_tag.get_attribute_list("class"), "→", repr(title_tag.get_text(strip=True)))
print("href:     ", repr(_item_href(title_tag, item)))
cat_tag = _find_tag(item, lambda t: t.name in ("span", "div", "a") and any(
    key in _classes(t) for key in ("categor", "rubric", "section")))
print("cat_tag:  ", cat_tag.name, cat_tag.get_attribute_list("class"), "→", repr(cat_tag.get_text(strip=True)))
print("desc_tag: ", _find_tag(item, lambda t: t.name == "p"))
time_tag = _find_tag(item, lambda t: t.name == "time")
print("time_tag: ", repr(time_tag.get("datetime")), "| текст:", repr(time_tag.get_text(strip=True)))
```

```text
title_tag: a ['newsline__item-title'] → 'Уряд затвердив новий бюджет на 2024 рік'
href:      '/ukr/news/2024/1234/'
cat_tag:   span ['newsline__item-category'] → 'Економіка'
desc_tag:  None
time_tag:  '2024-05-08T10:30:00' | текст: '08 травня 2024, 10:30'
```

- **Заголовок** — три спроби по черзі через `or`: посилання з «title» у класі, потім `h2`/`h3`, потім будь-яке посилання. `"title" in _classes(t)` — пошук **підрядка**: `newsline__item-title` підходить, хоч класу `title` там немає.
- **Адреса** — `_item_href`: якщо заголовок сам є посиланням, `href` береться з нього; якщо це `h2`/`h3`, — з `<a href>` усередині заголовка, а якщо й там немає, — з першого `<a href>` контейнера. Контейнер без жодного посилання пропускається. Розбір на трьох картках — у теорії: [адреса новини](../../01_http_and_rest/html_parsing.md#item-href).
- **Рубрика** — тег, у класах якого є `categor`, `rubric` чи `section`. Підрядок `categor` ловить і `category`, і `categories`.
- **Опис** — `p` або `div` з `desc`/`lead`/`anons`/`text` у класі. У демо-розмітці його немає: `description` — `""`. Якщо опис дослівно збігся із заголовком, парсер теж ставить `""`.
- **Час** — спершу атрибут `datetime` (машинний формат), і лише якщо його немає — текст тегу. «08 травня 2024, 10:30» довелося б розбирати з назвою місяця, а `2024-05-08T10:30:00` уже готовий. `dt[:19]` при записі обрізає пояс і частки секунди.

## Результат: усі кроки на одній схемі { #trace }

Ось шлях справжнього фрагмента через `parse_rbc_news`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1. дерево"]
        direction LR
        A1["rbc_newsline_item.html"] --> A2["BeautifulSoup<br>html.parser"]
    end
    subgraph S2["2. _parse_containers"]
        direction LR
        B1["6 пар ITEM_SELECTORS"] --> B2["усі → 0<br>повертає []"]
    end
    subgraph S3["3. _parse_links"]
        direction LR
        C1["find_all('a', href=True)<br>1 посилання"] --> C2{"'/news/' in href?"}
        C2 -- так --> C3["raw_text: '02:06 США…'"]
    end
    subgraph S4["4. поля"]
        direction LR
        D1["title: 'США хочуть…'<br>57 символів"] --> D2["datetime: '02:06'<br>url: повний"]
    end
    S1 --> S2 --> S3 --> S4

    class A1,A2,B1,C1 step
    class B2 error
    class C2 decision
    class C3 warning
    class D1,D2 success
```

Як ці словники потім стають перевіреними `NewsItem` або відхиленими — інтерактивна схема:

!!! tip "Інтерактивна схема"
    [Від HTML до NewsItem: перевірені новини і rejected](../../interactive/parser_validation_flow.html){ target=_blank }

### Знімок: що парсер зібрав зі справжнього сайту { #snapshot }

Файл `data/rbc_news_snapshot.json` — 168 новин, які `parse_rbc_news` колись зібрала з живого rbc.ua. Подивимось на них уважніше:

```python
import json
import re
from pathlib import Path

news = json.loads(Path("data/rbc_news_snapshot.json").read_text(encoding="utf-8"))
tail = [n for n in news if re.search(r"\d{2}\.\d{2}\.\d{4}, \d{2}:\d{2}$", n["title"])]
print(len(news), "новин, з датою в кінці заголовка:", len(tail))
print(tail[0]["title"], "| datetime:", repr(tail[0]["datetime"]))
```

??? question "Подумай: у всіх 168 новин `category` — порожній рядок. Яка стратегія їх зібрала? І що буде із заголовком, де дата стоїть не на початку, а в кінці?"
    Посилання: лише вона ставить `category: ""` завжди. Контейнерів на сторінках rbc.ua список `ITEM_SELECTORS` не знайшов.

    ```text
    168 новин, з датою в кінці заголовка: 11
    Під молоток. Чому Зеленський вимагає негайної приватизації "Сенс Банку" Сб 09.05.2026, 08:00 | datetime: ''
    ```

    Регулярний вираз відрізає час лише **на початку** тексту. Тут дата в кінці, тож вона лишилась у заголовку, а `datetime` порожній. 11 зі 168 — не помилка коду, а межа простого правила. Парсер не скаже про це ні словом: для нього це звичайний рядок довжиною понад 10 символів.

Це перший натяк на біль, з якого почнеться [крок 2](../02_typing_pydantic/index.md): що лежить у словнику з парсера, ніхто не перевіряє.

## Тести парсера { #tests }

У кроці 1 парсер має два тести — по одному на стратегію ([`tests/test_parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/tests/test_parser.py)): `test_containers_strategy` на демо-розмітці в рядку (і на двох картках `div.news-feed__item > h3 > a`: у кожної своя адреса) і `test_links_strategy_splits_time` на одному посиланні «14:19 У Путіна заявили…».

```bash
pytest tests/test_parser.py -q
```

```text
2 passed in 0.06s
```

HTML у цих тестах — рядки, які автор тесту написав сам. Чому цього мало і як тести переїдуть на збережені сторінки — [крок 5: збережені сторінки замість рядків](../05_api_testing/html_fixtures.md).

!!! note "Версія beautifulsoup4"
    `requirements.txt` дозволяє `beautifulsoup4>=4.12`. На 4.12 `get_attribute_list("class")` для тегу без класу повертає `[None]`, і `_classes` цього кроку падає з `TypeError`. Приклади цієї сторінки запускались на 4.15.0, де для такого тегу повертається `[]`. Знайде і виправить це прогін тестів на мінімальних версіях у [кроці 5](../05_api_testing/min_versions.md).

## Де парсер слабкий { #limits }

Парсер робить свою роботу, але його межі варто знати заздалегідь. Кожну з них розібрано в теорії:

| Межа | Що буває | Де розібрано |
|---|---|---|
| сайт перейменував клас контейнера | новини є, але без рубрики й часу: спрацювала запасна стратегія | [запасна стратегія](../../01_http_and_rest/html_parsing.md#fallback) |
| `"title" in _classes(t)` — підрядок | може схопити `subtitle-link` | [функція-фільтр](../../01_http_and_rest/html_parsing.md#function-filter) |
| `_absolute` знає лише корінь сайту | `//cdn…`, `../x.html`, `x.html` дають зламану адресу | [відносні адреси](../../01_http_and_rest/html_parsing.md#urls) |
| дата не на початку тексту | дата в заголовку, `datetime` порожній | [час](../../01_http_and_rest/html_parsing.md#time) |
| розбір у корутині | на важких сторінках цикл подій стоїть | [розбір — це процесор](../../01_http_and_rest/html_parsing.md#cpu) |
| словник без перевірки | сміття з сайту йде далі | [межа довіри](../../01_http_and_rest/html_parsing.md#trust-boundary), [крок 2](../02_typing_pydantic/trust_boundary.md) |

## Правило { #rule }

!!! tip "Правило"
    Парсер чужого сайту знає кілька варіантів розмітки (`ITEM_SELECTORS`) і має запасну стратегію, бо верстку ніхто не обіцяв. Він лише дістає рядки: адресу — повною і без дублікатів, час — з атрибута `datetime`, якщо він є. Перевіряти їх — не його робота.

## Підсумок { #summary }

1. **`parse_rbc_news` = дерево + дві стратегії.** Спершу контейнери зі списку `ITEM_SELECTORS`, а якщо їх немає — посилання з `/news/`.
2. **Справжню розмітку rbc.ua розбирає запасна стратегія:** у знімку всі 168 новин без рубрики.
3. **Поля в контейнері шукаються функціями** (`_find_tag`) за підрядками в класах: гнучко, але неточно.
4. **Час — спершу атрибут `datetime`, потім текст;** у посиланнях — лише «HH:MM» з початку.
5. **Результат — словники з рядками.** Що в них правда, парсер не знає.

## Перевір себе { #self-check }

1. Чому `parse_rbc_news` пише `_parse_containers(...) or _parse_links(...)`, а не викликає обидві й склеює результат?
2. Посилання `<a href="/ukr/news/1.html">Ще</a>` — потрапить у результат? Чому?
3. Що стане з полем `datetime`, якщо в контейнері `<time>` без атрибута `datetime` і з текстом «10:30»?
4. На сторінці та сама новина двічі: спершу без часу, потім з часом. Що буде в результаті?
5. Чому в знімку `category` порожня в усіх 168 новин?

??? success "Відповіді"

    1. Контейнери дають повніші дані (рубрика, опис, час), а посилання — лише запасний варіант. Якби працювали обидві, стратегія посилань додала б у результат усе з `/news/` поза контейнерами: блок «Головне», меню, рекомендації. Посилання всередині контейнерів відсіяв би спільний `seen_urls`, але це зайва робота.
    2. Ні: заголовок «Ще» коротший за 10 символів.
    3. `"10:30"`: атрибута немає, тож береться `get_text(strip=True)`.
    4. Лише перша, без часу: адреса вже в `seen_urls`, друга згадка пропускається.
    5. Їх зібрала стратегія посилань, а вона рубрики не знає: контейнерів зі списку `ITEM_SELECTORS` на сторінках rbc.ua немає.

## Помилки та проблеми { #pitfalls }

**Адреса з тегу заголовка.** Здається природним брати `href` з того ж тегу, що дав заголовок. Але заголовок буває `<h3>` без `href`: тоді кожна картка отримує адресу `https://www.rbc.ua`, і `seen_urls` залишає лише першу новину — без жодної помилки. Тому адресу шукає окрема функція `_item_href` (див. [Зміну 3](#containers)), а `test_containers_strategy` перевіряє дві картки `h3 > a` з різними адресами. Докладніше — [у теорії](../../01_http_and_rest/html_parsing.md#pitfalls).

**Далі:** [Збір через API](scrape_endpoint.md) — `POST /api/scrape`. Тепер ти знаєш, що робить парсер; час дати Тарасові кнопку «оновити», яка запускає скрапер і парсер за HTTP-запитом.

**Офіційна документація:** [Beautiful Soup](https://www.crummy.com/software/BeautifulSoup/bs4/doc/) — пошук по HTML.

---
title: "Парсинг сайту на Python: BeautifulSoup з прикладами"
description: "Парсинг HTML на Python з BeautifulSoup: find, find_all і CSS-селектори, текст та атрибути, відносні посилання і що робити, коли сайт змінює розмітку."
---

# Парсинг сайту на Python: BeautifulSoup з прикладами

**Коротко.** BeautifulSoup перетворює HTML на дерево, у якому легко шукати. Створи `soup = BeautifulSoup(html, "html.parser")`, знайди елементи через `soup.select("a.title")` або `find_all`, забери текст методом `get_text()`, а посилання – з атрибута `href`. Знайдене ще треба перевірити.

> **Що ти винесеш з цього розділу.** HTTP-клієнт приніс сторінку. Тепер з цього рядка треба дістати новини: заголовок, адресу, рубрику, час. Ти побачиш HTML так, як його бачить парсер, — деревом, і навчишся ходити цим деревом з BeautifulSoup: шукати через `find`/`find_all` і CSS-селектори, читати текст і атрибути, перетворювати відносні адреси на повні. А ще зрозумієш, чому парсер News Hub має два способи шукати новини, чому розбір — це робота процесора, яка зупиняє цикл подій, і чому все, що дав парсер, ще треба перевірити.
>
> Усі приклади працюють на справжньому парсері News Hub ([`steps/01_fastapi_basics/news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/parser.py)) і на збережених сторінках з [`steps/05_api_testing/tests/fixtures/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/05_api_testing/tests/fixtures). Мережа не потрібна. Вивід справжній: Python 3.12, beautifulsoup4 4.15.0, lxml 6.2.1, html5lib 1.1, aiohttp 3.14.5; приклади запускались з кореня репозиторію (ті, що імпортують `news_hub`, — з папки кроку).

## Історія: стрічка, яка схудла за ніч { #problem }

Дмитро підтримує збирач News Hub. Учора він приносив з rbc.ua новини з рубрикою й часом публікації. Сьогодні вранці новини є, але рубрики порожні, а час зник. Помилок у журналі немає, тести зелені.

Ще одна дивина: у знімку стрічки є заголовок «Під молоток. Чому Зеленський вимагає негайної приватизації "Сенс Банку" Сб 09.05.2026, 08:00». Дата приклеїлась до заголовка, а поле `datetime` порожнє.

Один знайомий програміст каже: «Сайт змінив верстку, перепиши парсер». Інший: «Візьми інший парсер, `lxml` швидший». Третій: «Просто регулярним виразом по HTML».

Що насправді сталося і що з цим робити? Щоб відповісти, треба спершу побачити сторінку очима парсера. [Наприкінці](#trace) ти простежиш роботу `parse_rbc_news` крок за кроком і зрозумієш обидві дивини.

## Ідея на високому рівні: HTML — це дерево { #mental-model }

Браузер не читає HTML як текст зліва направо. Він будує з нього **дерево**: кожен тег — вузол, вкладені теги — його діти, текст — листки. Це дерево називають DOM (Document Object Model). Ти бачиш його в інспекторі браузера (F12 → Elements).

Ось справжній фрагмент стрічки rbc.ua, скопійований з інспектора ([`rbc_newsline_item.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/rbc_newsline_item.html)):

```html title="tests/fixtures/rbc_newsline_item.html"
<!-- Фрагмент стрічки rbc.ua: розмітка скопійована з інспектора браузера.
     Шлях у DOM: #app > div > div.left-col > div.newsline > div > div.nano-content > div.item -->
<html><body><div id="app"><div class="left-col"><div class="newsline"><div><div class="nano-content">
<div class="item">
                        <a href="https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html">
                            <span class="time">02:06</span>
                            США хочуть підкупити кубинців безплатним інтернетом, - AP                                                  </a>
                    </div>
</div></div></div></div></div></body></html>
```

А так його бачить парсер:

```mermaid
graph TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    D["[document]<br>BeautifulSoup"] --> H["html"] --> B["body"] --> APP["div#app"]
    APP --> LC["div.left-col"] --> NL["div.newsline"] --> DV["div"] --> NC["div.nano-content"]
    NC --> IT["div.item<br>одна новина"]
    IT --> A["a href=…/rus/news/…html<br>посилання на новину"]
    A --> W1["пробіли й перенос<br>NavigableString"]
    A --> SP["span.time"]
    A --> T2["'США хочуть підкупити…'<br>текст заголовка"]
    SP --> T1["'02:06'"]

    class D,H,B,APP,LC,NL,DV,NC step
    class IT,A warning
    class W1 error
    class SP,T1,T2 success
```

Три речі на цій схемі знадобляться далі:

- **Новина — це піддерево.** Усе, що належить новині, лежить під `div.item`. Знайшов вузол новини — шукаєш усередині нього, а не по всій сторінці.
- **Текст — окремі вузли.** У `<a>` троє дітей: рядок з пробілів, тег `span` і рядок із заголовком. Час і заголовок — сусіди, а не одне ціле.
- **Пробіли — теж вузли.** Перенесення рядків і відступи з розмітки стають рядками в дереві. Через них «наступний сусід» часто виявляється порожнечею ([нижче](#navigation)).

## Спершу — простий Python { #plain-python }

У стандартній бібліотеці є `html.parser.HTMLParser`. Він не будує дерева: читає розмітку зліва направо і викликає твої методи на кожен відкритий тег, шматок тексту й закритий тег. Дістанемо з фрагмента посилання і його текст:

```python title="plain_links.py"
from html.parser import HTMLParser
from pathlib import Path

html = Path("steps/05_api_testing/tests/fixtures/rbc_newsline_item.html").read_text(encoding="utf-8")


class NewsLinks(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_link = False
        self.href = ""
        self.parts: list[str] = []
        self.news: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.in_link, self.href, self.parts = True, dict(attrs).get("href", ""), []

    def handle_data(self, data):
        if self.in_link:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.in_link:
            self.in_link = False
            self.news.append((self.href, " ".join(p.strip() for p in self.parts if p.strip())))


parser = NewsLinks()
parser.feed(html)
for href, text in parser.news:
    print(repr(text))
    print(href)
```

```text
'02:06 США хочуть підкупити кубинців безплатним інтернетом, - AP'
https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html
```

Працює. Але це три методи, три змінні стану і прапорець `in_link` — лише щоб узяти текст одного тегу.

??? question "Подумай: тепер треба брати лише посилання всередині `div.item`, а час окремо — з `span.time`. Що доведеться додати в цей клас?"
    Стек відкритих тегів: на кожен `handle_starttag` класти тег у стек, на кожен `handle_endtag` знімати, і щоразу перевіряти, чи є серед предків `div` з класом `item`. Ще один прапорець для «зараз усередині `span.time`». Окремо — розбір атрибута `class`, бо `class="item active"` — це два класи. А якщо в розмітці забули закрити тег, стек розійдеться з реальною вкладеністю, і все поїде.

    Кожне нове поле — ще стан і ще перевірки. Код росте швидше, ніж кількість полів.

## Проблема { #pain }

Потоковий парсер бачить HTML як **послідовність подій**, а нам потрібні **відношення**: «посилання всередині новини», «час поруч із заголовком», «найближчий контейнер вище». Будувати дерево руками в кожному скрапері — дорого й крихко. Регулярні вирази гірші ще: вони не знають про вкладеність, лапки в атрибутах, коментарі й незакриті теги.

Потрібна бібліотека, яка один раз будує дерево (навіть з поламаної розмітки) і дає зручні способи по ньому ходити.

## Як це вирішує BeautifulSoup { #bs4-solution }

BeautifulSoup (пакет `beautifulsoup4`, імпорт `bs4`) бере розмітку, віддає її парсеру, будує з результату дерево об'єктів Python і дає методи пошуку. Те саме завдання:

```python
from pathlib import Path

from bs4 import BeautifulSoup

html = Path("steps/05_api_testing/tests/fixtures/rbc_newsline_item.html").read_text(encoding="utf-8")
soup = BeautifulSoup(html, "html.parser")
for link in soup.select("div.item > a[href]"):
    print(repr(link.get_text(" ", strip=True)))
    print(link["href"])
    print("час:", link.select_one("span.time").get_text())
```

```text
'02:06 США хочуть підкупити кубинців безплатним інтернетом, - AP'
https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html
час: 02:06
```

Один рядок пошуку замість класу зі станом, і новий критерій — «лише всередині `div.item`», «час окремо» — це зміна селектора, а не нова логіка.

Чотири типи об'єктів, з якими ти працюватимеш:

| Об'єкт | Що це | Приклад з фрагмента |
|---|---|---|
| `BeautifulSoup` | увесь документ, корінь дерева | `soup` |
| `Tag` | тег з ім'ям, атрибутами й дітьми | `<a href="…">`, `<span class="time">` |
| `NavigableString` | текстовий вузол | `'02:06'`, `'\n'` |
| `Comment` | HTML-коментар (підклас `NavigableString`) | `<!-- Фрагмент стрічки … -->` |

Далі — по кроках, від байтів з мережі до готового словника новини.

## Крок 1. Байти, текст і кодування { #encoding }

Мережею приходять **байти**. Щоб отримати HTML-рядок, їх треба декодувати, і для цього потрібне кодування. Його повідомляє сервер у заголовку `Content-Type: text/html; charset=…` або сама сторінка в `<meta charset="…">`.

У News Hub це робить `aiohttp`: `fetch_one` у [`scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/scraper.py) викликає `await resp.text()` і передає парсеру вже рядок. Що буде, якщо сайт віддає текст у Windows-1251? Локальний сервер віддає ту саму сторінку двічі: з `charset` у заголовку і без нього.

??? question "Подумай: `charset` у заголовку немає. Що зробить `resp.text()`? А той самий виклик з `errors='replace'`?"
    ```text
    --- 1. aiohttp resp.text()
    with-charset | Content-Type: text/html; charset=windows-1251 | get_encoding(): cp1251
       text(): Уряд затвердив новий бюджет
       text(errors='replace'): Уряд затвердив новий бюджет
    no-charset | Content-Type: text/html | get_encoding(): utf-8
       text(): UnicodeDecodeError invalid continuation byte
       text(errors='replace'): ���� ��������� ����� ������
    ```

    З `charset` усе правильно. Без нього aiohttp 3.14 бере UTF-8, і на байтах Windows-1251 `text()` падає з `UnicodeDecodeError`. `errors="replace"` рятує від винятку, але не від кракозябр: кожен кириличний символ став «�». Парсер отримає рядок без жодного слова.

BeautifulSoup уміє приймати й **байти**. Тоді кодування визначає він сам: шукає `<meta charset>`, а якщо його немає — вгадує за вмістом (модуль `UnicodeDammit`, з установленим charset-normalizer, у цьому середовищі 3.5.3). Визначене кодування лежить у `soup.original_encoding`:

```text
--- 2. BeautifulSoup з байтів
байти без meta           original_encoding=windows-1251   → Уряд затвердив новий бюджет
байти + from_encoding    original_encoding=windows-1251   → Уряд затвердив новий бюджет
байти з <meta charset>   original_encoding=windows-1251   → Уряд затвердив новий бюджет
рядок (str)              original_encoding=None           → Уряд затвердив новий бюджет
```

Вгадало. Але вгадування — це статистика, і на короткому тексті вона помиляється. Те саме з одним словом:

```python
d = "<p>Ціни</p>".encode("cp1251")
print(BeautifulSoup(d, "html.parser").original_encoding, BeautifulSoup(d, "html.parser").p.get_text())
```

```text
big5 硈膻
```

Китайське кодування замість кирилиці. Тому кодування, яке ти знаєш, задають явно:

- в aiohttp: `await resp.text(encoding="cp1251")`;
- у BeautifulSoup: `BeautifulSoup(raw_bytes, "html.parser", from_encoding="cp1251")`;
- якщо рядок уже декодовано, `from_encoding` ігнорується: `original_encoding` для `str` — `None`.

!!! note "Що обрав News Hub"
    rbc.ua віддає `Content-Type: text/html; charset=utf-8`, тож `resp.text()` декодує правильно. Але один битий байт у UTF-8 валив `text()` разом з усім збором, тому з кроку 5 скрапер пише `resp.text(errors="replace")` ([крок 5](../tutorials/05_api_testing/fake_server.md#finding), [HTTP-клієнти → кракозябри](http_clients.md#body)).

**Правило:** парсер отримує або правильно декодований рядок, або байти з відомим `from_encoding`. Не покладайся на вгадування для коротких сторінок.

## Крок 2. Який парсер: `html.parser`, `lxml`, `html5lib` { #parsers }

BeautifulSoup сам не розбирає HTML. Він бере **парсер** і будує дерево з його результату. Другий аргумент конструктора — якраз вибір парсера:

| Парсер | Як підключити | Сильні сторони | Слабкі сторони |
|---|---|---|---|
| `"html.parser"` | вбудований у Python | нічого не треба встановлювати | повільніший за `lxml` |
| `"lxml"` | `pip install lxml` (C-бібліотека) | дуже швидкий | зовнішня залежність з C-кодом |
| `"html5lib"` | `pip install html5lib` | розбирає так, як браузер (алгоритм HTML5) | дуже повільний |

На правильному HTML усі три дають однакове дерево. Різниця — на **поламаному**. Документація BeautifulSoup показує її на найменшому прикладі `<a></p>`:

```text
--- 1. <a></p>
html.parser  <a></a>
lxml         <html><body><a></a></body></html>
html5lib     <html><head></head><body><a><p></p></a></body></html>
```

`html.parser` просто викинув зайвий `</p>`. `lxml` теж, але ще й додав `html` і `body`. `html5lib` зробив, як браузер: побачив `</p>` без пари і створив порожній `<p>`.

Тепер ближче до життя: стрічка, де забули закрити `<a>` і `<li>`:

```python
broken = ('<ul><li class="newsline__item"><a href="/ukr/news/1.html">Перша новина дня'
          '<li class="newsline__item"><a href="/ukr/news/2.html">Друга новина дня</ul>')
for name in ("html.parser", "lxml", "html5lib"):
    soup = BeautifulSoup(broken, name)
    items = soup.find_all("li", class_="newsline__item")
    print(f"{name:12} li: {len(items)} | перший li: {items[0].get_text(' | ', strip=True)!r}")
```

??? question "Подумай: скільки елементів `li` знайде кожен парсер? І що буде в тексті першого?"
    ```text
    html.parser  li: 2 | перший li: 'Перша новина дня | Друга новина дня'
    lxml         li: 2 | перший li: 'Перша новина дня | Друга новина дня'
    html5lib     li: 2 | перший li: 'Перша новина дня'
    ```

    Усі знайшли два `li`. Але `html.parser` і `lxml` поклали другий `li` **всередину** першого: незакритий `<a>` «з'їв» усе до кінця списку. `html5lib` закрив перший `li`, коли побачив другий, — як браузер.

Чим це обертається для News Hub? Справжній `parse_rbc_news` (він використовує `html.parser`) на цій розмітці:

```text
Перша новина дняДруга новина дня → https://www.rbc.ua/ukr/news/1.html
Друга новина дня → https://www.rbc.ua/ukr/news/2.html
```

А стратегія контейнерів того самого парсера на дереві від `html5lib`:

```text
Перша новина дня → https://www.rbc.ua/ukr/news/1.html
Друга новина дня → https://www.rbc.ua/ukr/news/2.html
```

Перша новина отримала склеєний заголовок двох новин. Жодної помилки: просто інше дерево.

Чому тоді News Hub бере `html.parser`? Розмітка rbc.ua правильна (браузерний інспектор показує те саме дерево), а `html.parser` не потребує жодної залежності з C-кодом. Швидкість на справжній сторінці стрічки (https://www.rbc.ua/ukr/news, збережена 19.12.2026, 125 КБ, найкращий з п'яти запусків) теж не проблема:

```text
html.parser      9 мс
lxml             6 мс
html5lib        21 мс
parse_rbc_news    10 мс, новин 32
```

**Правило:** парсер обирають свідомо і **пишуть явно** — `BeautifulSoup(html, "html.parser")`. Без другого аргументу BeautifulSoup бере найкращий з установлених: у цьому середовищі `BeautifulSoup("<a></p>")` мовчки дав `<html><body><a></a></body></html>`, тобто взяв `lxml`, і beautifulsoup4 4.15.0 не попередив жодним словом. На машині без `lxml` той самий код візьме `html.parser`, і дерево вийде іншим. Якщо сайт віддає поламану розмітку — бери `html5lib` (як браузер) або `lxml` (швидко) і перевір тестом на збереженій сторінці.

## Крок 3. Шукати: `find`/`find_all` чи `select` { #find-and-select }

У BeautifulSoup дві мови пошуку. Перша — методи з аргументами:

- `find(name, attrs, …)` — перший збіг або `None`;
- `find_all(name, attrs, …)` — список усіх збігів (порожній, якщо нічого);
- `class_="…"` — пошук за класом (з підкресленням, бо `class` — зарезервоване слово Python);
- `href=True` — «атрибут є, будь-яке значення».

Друга — **CSS-селектори**, як у таблиці стилів чи `document.querySelector` у браузері:

- `select(css)` — список усіх збігів;
- `select_one(css)` — перший збіг або `None`.

Селектори розбирає пакет soupsieve, який встановлюється разом з beautifulsoup4.

Демо-розмітка з контейнерами [`demo_newsline.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/demo_newsline.html):

```html title="tests/fixtures/demo_newsline.html"
<!-- Демо-розмітка стрічки: контейнери newsline__item -->
<html><body>
  <div class="newsline">
    <div class="newsline__item">
      <a class="newsline__item-title" href="/ukr/news/2024/1234/">
        Уряд затвердив новий бюджет на 2024 рік
      </a>
      <span class="newsline__item-category">Економіка</span>
      <time class="newsline__item-date" datetime="2024-05-08T10:30:00">
        08 травня 2024, 10:30
      </time>
    </div>
    <div class="newsline__item">
      <a class="newsline__item-title" href="/ukr/news/2024/5678/">
        Збірна України перемогла у фіналі
      </a>
      <span class="newsline__item-category">Спорт</span>
      <time class="newsline__item-date" datetime="2024-05-08T09:15:00">
        08 травня 2024, 09:15
      </time>
    </div>
  </div>
</body></html>
```

Те саме двома мовами:

```python
print(len(soup.find_all("div", class_="newsline__item")), len(soup.select("div.newsline__item")))
print(soup.find("a", class_="newsline__item-title")["href"], "|", soup.select_one("a.newsline__item-title")["href"])
print([t["datetime"] for t in soup.select("div.newsline__item > time[datetime]")])
print(soup.select_one("div.newsline__item:nth-of-type(2) span").get_text(strip=True))
print(soup.find("article"), soup.select_one("article"), soup.find_all("article"), soup.select("article"))
```

```text
2 2
/ukr/news/2024/1234/ | /ukr/news/2024/1234/
['2024-05-08T10:30:00', '2024-05-08T09:15:00']
Спорт
None None [] []
```

Останній рядок — головна пастка: `find` і `select_one` повертають `None`, якщо нічого не знайшли. Наступний `.get_text()` на `None` дасть `AttributeError` десь посеред циклу. Тому парсер News Hub перевіряє кожен результат (`if title_tag is None: continue`).

Селектори, які трапляються найчастіше:

| Селектор | Що знаходить | Те саме через `find_all` |
|---|---|---|
| `a` | усі теги `a` | `find_all("a")` |
| `.time` | теги з класом `time` | `find_all(class_="time")` |
| `div.item` | `div` з класом `item` | `find_all("div", class_="item")` |
| `#app` | тег з `id="app"` | `find_all(id="app")` |
| `a[href]` | `a`, у яких є `href` | `find_all("a", href=True)` |
| `time[datetime]` | `time` з атрибутом `datetime` | `find_all("time", datetime=True)` |
| `a[href*="/news/"]` | `href` містить `/news/` | `find_all("a", href=re.compile("/news/"))` |
| `a[href^="https://"]` | `href` починається з `https://` | функція-фільтр |
| `div.item a` | `a` будь-де всередині `div.item` | `div.find_all("a")` для кожного `div` |
| `div.item > a` | `a` — пряма дитина `div.item` | `div.find_all("a", recursive=False)` |
| `span.time + a` | `a` одразу після `span.time` | `find_next_sibling("a")` |
| `li:nth-of-type(2)` | другий `li` серед сусідів | `find_all("li")[1]` (якщо всі сусіди) |

### Функція-фільтр: як шукає `_find_tag` { #function-filter }

Третій спосіб — передати в `find` **функцію**. BeautifulSoup викличе її для кожного тегу і поверне перший, для якого вона дала `True`. Так шукає парсер News Hub:

```python title="news_hub/parser.py (фрагмент)"
def _classes(tag: Tag) -> str:
    return " ".join(tag.get_attribute_list("class"))


def _find_tag(item: Tag, match: Callable[[Tag], bool]) -> Tag | None:
    found = item.find(match)
    return found if isinstance(found, Tag) else None

...
        title_tag = (
            _find_tag(item, lambda t: t.name == "a" and "title" in _classes(t))
            or _find_tag(item, lambda t: t.name in ("h2", "h3"))
            or _find_tag(item, lambda t: t.name == "a")
        )
```

- `_classes` склеює всі класи тегу в рядок: `"newsline__item-title"`.
- `"title" in _classes(t)` — пошук **підрядка**, а не класу. Тому парсер знаходить і `newsline__item-title`, і `card-title`, не знаючи точної назви.
- `isinstance(found, Tag)` — для mypy: `find` оголошений так, що може повернути й текстовий вузол.

??? question "Подумай: підрядок «title» — гнучко. Що він знайде в посиланні з класом `subtitle-link`?"
    ```text
    <a class="newsline__item-title">x</a>      _classes='newsline__item-title'     'title' in: True  | клас 'title': False
    <a class="subtitle-link">x</a>             _classes='subtitle-link'            'title' in: True  | клас 'title': False
    <a class="title big">x</a>                 _classes='title big'                'title' in: True  | клас 'title': True
    ```

    `subtitle-link` теж містить «title». Пошук підрядка — компроміс: він переживе перейменування `newsline__item-title` на `feed-title`, але може схопити не той тег. Точний клас перевіряють так: `"title" in tag.get_attribute_list("class")`, або `class_="title"`, або селектор `.title`.

**Як обрати:** `select` — коли структуру можна описати одним селектором (`div.item > a[href]`): коротко, і той самий селектор можна перевірити в консолі браузера (`document.querySelectorAll("div.item > a[href]")`). `find`/`find_all` з функцією — коли умова не вміщається в CSS: «підрядок у класі», «текст довший за 10 символів», «будь-який з кількох тегів».

### Адреса новини: `_item_href` { #item-href }

Заголовок і адреса — різні задачі. Заголовок може знайтися як `<h2>`/`<h3>`, а `href` буває лише в `<a>`. Тому адресу парсер шукає окремо, від заголовка до всієї картки:

```python title="news_hub/parser.py (фрагмент)"
def _item_href(title_tag: Tag, item: Tag) -> str:
    """Посилання новини: сам заголовок-<a>, інакше <a href> усередині заголовка, інакше перше <a href> картки.

    Заголовок часто знаходиться як <h2>/<h3> — у нього немає href, посилання лежить усередині або поруч.
    """
    for link in (title_tag, title_tag.find("a", href=True), item.find("a", href=True)):
        if isinstance(link, Tag) and link.name == "a" and link.get("href"):
            return str(link.get("href"))
    return ""

...
        href = _item_href(title_tag, item)
        if not href:                          # картка без жодного посилання — новину нікуди вести
            continue
        full_url = _absolute(href)
```

Перевіримо на трьох картках `div.news-feed__item > h3`: дві з посиланням у заголовку, одна без посилання:

```python
from bs4 import BeautifulSoup

from news_hub.parser import _item_href, parse_rbc_news

html = """
<div class="news-feed__item"><h3><a href="/ukr/news/budget-1.html">Уряд затвердив новий бюджет</a></h3></div>
<div class="news-feed__item"><h3><a href="/ukr/news/final-2.html">Збірна України перемогла у фіналі</a></h3></div>
<div class="news-feed__item"><h3>Заголовок картки без посилання</h3></div>"""
soup = BeautifulSoup(html, "html.parser")
for item in soup.find_all("div", class_="news-feed__item"):
    heading = item.find("h3")
    print("h3 href:", repr(heading.get("href")), "→ _item_href:", repr(_item_href(heading, item)))
for news in parse_rbc_news(html):
    print(news["title"], "|", news["url"])
```

```text
h3 href: None → _item_href: '/ukr/news/budget-1.html'
h3 href: None → _item_href: '/ukr/news/final-2.html'
h3 href: None → _item_href: ''
Уряд затвердив новий бюджет | https://www.rbc.ua/ukr/news/budget-1.html
Збірна України перемогла у фіналі | https://www.rbc.ua/ukr/news/final-2.html
```

- У `<h3>` атрибута `href` немає: `get("href")` дає `None`. Адресу дає `<a>` усередині заголовка.
- `link.name == "a"` — адресу беремо лише з посилання, навіть якщо якийсь інший тег має атрибут `href`.
- Картку без жодного `<a href>` парсер пропускає: новина без адреси нікуди не веде, і її неможливо відрізнити від інших за `url`.

## Крок 4. Сайт змінить розмітку: список селекторів і запасна стратегія { #fallback }

Розмітку чужого сайту ніхто тобі не обіцяв. Редакція перейменує клас, і селектор `div.newsline__item` перестане щось знаходити. Тому парсер News Hub захищається двічі.

**Перший захист — список відомих контейнерів.** `ITEM_SELECTORS` — пари (тег, клас), які траплялись на сайті в різних версіях верстки. Береться перша пара, що щось знайшла:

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
    for tag, cls in ITEM_SELECTORS:
        found = [t for t in soup.find_all(tag, class_=cls) if isinstance(t, Tag)]
        if found:
            items = found
            break
```

Зверни увагу: `class_="newsline__item"` порівнює **окремий клас цілком**. Він знаходить `<div class="newsline__item">` і `<div class="newsline__item active">`, але не `<span class="newsline__item-category">`. Це не підрядок, як у `_classes`.

**Другий захист — запасна стратегія.** Якщо жоден контейнер не знайшовся (або дав нуль новин), `parse_rbc_news` бере всі посилання, де в адресі є `/news/`:

```python title="news_hub/parser.py (фрагмент)"
def parse_rbc_news(html: str) -> list[dict]:
    """HTML сторінки rbc.ua → список сирих новин."""
    soup = BeautifulSoup(html, "html.parser")
    seen_urls: set[str] = set()
    # Стратегія 2 — якщо контейнерів немає або вони нічого не дали
    return _parse_containers(soup, seen_urls) or _parse_links(soup, seen_urls)
```

`or` повертає перший «істинний» операнд: порожній список хибний, тож `_parse_links` викликається, лише коли контейнери нічого не дали.

Три сторінки: справжній фрагмент rbc.ua, демо-розмітка з контейнерами і та сама демо-розмітка, де клас контейнера перейменовано на `feed-item`:

??? question "Подумай: яка стратегія спрацює на кожній сторінці? І що втратить третя?"
    ```text
    --- rbc_newsline_item
      збіги ITEM_SELECTORS: немає
      _parse_containers: 0 | _parse_links: 1
       {'title': 'США хочуть підкупити кубинців безплатним інтернетом, - AP', 'url': 'https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html', 'category': '', 'description': '', 'datetime': '02:06'}
    --- demo_newsline
      збіги ITEM_SELECTORS: ['div.newsline__item']
      _parse_containers: 2 | _parse_links: 2
       {'title': 'Уряд затвердив новий бюджет на 2024 рік', 'url': 'https://www.rbc.ua/ukr/news/2024/1234/', 'category': 'Економіка', 'description': '', 'datetime': '2024-05-08T10:30:00'}
       {'title': 'Збірна України перемогла у фіналі', 'url': 'https://www.rbc.ua/ukr/news/2024/5678/', 'category': 'Спорт', 'description': '', 'datetime': '2024-05-08T09:15:00'}
    --- demo, клас перейменовано
      збіги ITEM_SELECTORS: немає
      _parse_containers: 0 | _parse_links: 2
       {'title': 'Уряд затвердив новий бюджет на 2024 рік', 'url': 'https://www.rbc.ua/ukr/news/2024/1234/', 'category': '', 'description': '', 'datetime': ''}
       {'title': 'Збірна України перемогла у фіналі', 'url': 'https://www.rbc.ua/ukr/news/2024/5678/', 'category': '', 'description': '', 'datetime': ''}
    ```

    Справжня розмітка rbc.ua не має жодного контейнера зі списку: її розбирає запасна стратегія. Після перейменування класу новини не зникли, але **рубрика й час пропали**: посилання знає лише адресу й текст, а рубрика й `<time>` лежать у контейнері поруч з ним.

Це і є перша дивина з [історії](#problem): «новини є, рубрик немає» означає, що контейнери перестали знаходитись і спрацювала запасна стратегія. Деградація м'яка, але тиха: помилки немає. Щоб її помітити, тести працюють на збережених сторінках ([крок 5](../tutorials/05_api_testing/html_fixtures.md)), а звіт збору показує кількість відхилених новин ([межа довіри](#trust-boundary)).

## Крок 5. Ходити деревом: батьки, діти, сусіди { #navigation }

Іноді знайти тег — пів справи: потрібен його контейнер, діти чи сусід. Ось усі напрямки на справжньому фрагменті:

```python
item = soup.find("div", class_="item")
link = item.find("a")
for child in link.contents:                      # діти: список
    print(type(child).__name__, repr(child)[:60])

time_tag = soup.find("span", class_="time")
print([p.name + ("." + ".".join(p.get("class")) if p.get("class") else "") for p in time_tag.parents])
print("next_sibling:        ", repr(time_tag.next_sibling)[:70])
print("next_element:        ", repr(time_tag.next_element))
print("find_next_sibling(): ", time_tag.find_next_sibling())
print("previous_sibling:    ", repr(time_tag.previous_sibling))
```

```text
NavigableString '\n'
Tag <span class="time">02:06</span>
NavigableString '\n                            США хочуть підкупити кубинців
['a', 'div.item', 'div.nano-content', 'div', 'div.newsline', 'div.left-col', 'div', 'body', 'html', '[document]']
next_sibling:         '\n                            США хочуть підкупити кубинців безплатни
next_element:         '02:06'
find_next_sibling():  None
previous_sibling:     '\n'
```

Що тут видно:

- **`.contents`** — прямі діти списком, **`.children`** — те саме ітератором, **`.descendants`** — усі нащадки на будь-якій глибині.
- **`.parent`** — один рівень вгору, **`.parents`** — увесь ланцюжок до кореня. Саме цей шлях записано в коментарі фікстури: `#app > div > div.left-col > …`.
- **`.next_sibling`** — наступний вузол того самого батька, **будь-який**: тут це текстовий вузол із заголовком. Тегів-сусідів після `span` немає, тому `find_next_sibling()` дає `None`.
- **`.next_element`** — наступний вузол **у порядку розбору документа**. Для тегу це його власна перша дитина (`'02:06'`), а не сусід.

### Пастка пробілів { #whitespace }

На демо-розмітці після `<a>` іде `<span>` з рубрикою. Сусід?

```python
a = soup.select_one("a.newsline__item-title")
print("next_sibling:       ", repr(a.next_sibling))
print("find_next_sibling():", a.find_next_sibling())
print("find_next_sibling('time'):", a.find_next_sibling("time")["datetime"])
```

```text
next_sibling:        '\n'
find_next_sibling(): <span class="newsline__item-category">Економіка</span>
find_next_sibling('time'): 2024-05-08T10:30:00
```

`.next_sibling` — рядок з пробілів між `</a>` і `<span>`. `.next_sibling` і `.next_element` **не пропускають** текстові вузли з пробілами; їх пропускають `find_next_sibling()`, `find_previous_sibling()` і решта `find_*`, бо шукають теги. Тому `a.next_sibling.get_text()` — типова помилка: на правильній сторінці вона дає порожній рядок або `AttributeError`.

!!! note "Скільки пробілів у такому вузлі"
    У цьому запуску `html.parser` і `lxml` віддали вузол з пробілів як `'\n'`, а `html5lib` — як `'\n      '`, з усіма відступами. Порівнювати такі вузли з конкретним рядком не варто: перевіряй `isinstance(node, Tag)` або бери `find_next_sibling()`.

## Крок 6. Текст і атрибути { #text-and-attrs }

### `get_text`: `separator` і `strip` { #get-text }

Текст тегу — це текст усіх його нащадків разом. Як саме їх склеїти, вирішують два аргументи:

```python
print("get_text():          ", repr(a.get_text())[:60], "…")
print("strip=True:          ", repr(a.get_text(strip=True)))
print("separator=' ', strip:", repr(a.get_text(separator=" ", strip=True)))
```

??? question "Подумай: у посиланні rbc.ua два текстові шматки — «02:06» у `span` і заголовок. Що дасть `get_text(strip=True)` без `separator`?"
    ```text
    get_text():           '\n02:06\n                            США хочуть підкупити к …
    strip=True:           '02:06США хочуть підкупити кубинців безплатним інтернетом, - AP'
    separator=' ', strip: '02:06 США хочуть підкупити кубинців безплатним інтернетом, - AP'
    ```

    - `get_text()` — усе як є, з переносами й відступами.
    - `strip=True` обрізає пробіли **кожного шматка** і склеює їх без роздільника: «02:06США».
    - `separator=" "` вставляє пробіл між шматками.

    Тому `_parse_links` пише `a.get_text(separator=" ", strip=True)`: час і заголовок розділені пробілом, і регулярний вираз `^\d{1,2}:\d{2}\s*` відрізає час акуратно.

Далі `_parse_links` ділить рядок на час і заголовок:

```python title="news_hub/parser.py (фрагмент)"
        raw_text = a.get_text(separator=" ", strip=True)
        title = re.sub(r"^\d{1,2}:\d{2}\s*", "", raw_text).strip()
        ...
        time_match = re.match(r"^(\d{1,2}:\d{2})", raw_text)
```

```text
без часу:             'США хочуть підкупити кубинців безплатним інтернетом, - AP'
час:                  02:06
```

Регулярний вираз тут доречний: він працює не з HTML, а з **текстом**, який уже дістав BeautifulSoup.

### Атрибути: `tag["x"]`, `.get()`, `get_attribute_list()` { #attributes }

```python
t = soup.find("time")
print(t.get("datetime"), t.get("data-id"), repr(t.get("data-id", "")))
print(t["class"], t.get_attribute_list("class"), t.get_attribute_list("data-id"))
t["data-id"]
```

```text
2024-05-08T10:30:00 None ''
['newsline__item-date'] ['newsline__item-date'] []
KeyError: 'data-id'
```

- `tag["x"]` — як словник: немає атрибута — `KeyError`.
- `tag.get("x")` — `None` або значення за замовчуванням. `_item_href` у парсері News Hub перевіряє `link.get("href")`: і `None`, і порожній `href` означають «тут адреси немає, шукай далі» ([адреса новини](#item-href)).
- **`class` — багатозначний атрибут.** `t["class"]` — **список**, бо `class="title big"` означає два класи. Так само `rel`, `headers`, `accept-charset`. А `id` — завжди рядок.
- `get_attribute_list("x")` — завжди список, навіть для однозначного атрибута. Для відсутнього атрибута beautifulsoup4 4.15 дає `[]`, а 4.12 давав `[None]`, і `" ".join([None])` падав з `TypeError`. Цю різницю версій знайшов прогін тестів на мінімальних залежностях ([крок 5](../tutorials/05_api_testing/min_versions.md)); тепер `_classes` відкидає порожні значення.

!!! warning "`str(tag)` — це зовнішній HTML"
    `str(tag)` повертає тег **разом** з його власною розміткою: `'<span class="time">02:06</span>'`. Внутрішня розмітка без самого тегу — `tag.decode_contents()`, текст — `tag.get_text()`. Деякі довідники називають `str(tag)` «inner HTML» — це неправда.

## Крок 7. Відносні адреси: `_absolute` і `urljoin` { #urls }

У демо-розмітці `href="/ukr/news/2024/1234/"` — адреса **відносна**: її рахують від адреси сторінки. Парсер News Hub доповнює її так:

```python title="news_hub/parser.py (фрагмент)"
BASE_URL = "https://www.rbc.ua"


def _absolute(href: str) -> str:
    return href if href.startswith("http") else BASE_URL + href
```

Для `href`, що починається з `/`, це працює. А стандартна бібліотека має для цього `urllib.parse.urljoin(адреса_сторінки, href)`, яка застосовує правила RFC 3986. Порівняймо на різних формах `href` зі сторінки `https://www.rbc.ua/ukr/news/`:

??? question "Подумай: де `_absolute` помилиться? Подивись на `//static…`, `../`, `budget.html` і `http-guide.html`."
    ```text
    /ukr/news/2024/1234/                 _absolute: https://www.rbc.ua/ukr/news/2024/1234/       urljoin: https://www.rbc.ua/ukr/news/2024/1234/
    https://www.rbc.ua/rus/news/x.html   _absolute: https://www.rbc.ua/rus/news/x.html           urljoin: https://www.rbc.ua/rus/news/x.html
    //static.rbc.ua/img/1.jpg            _absolute: https://www.rbc.ua//static.rbc.ua/img/1.jpg  urljoin: https://static.rbc.ua/img/1.jpg
    ../economic/budget.html              _absolute: https://www.rbc.ua../economic/budget.html    urljoin: https://www.rbc.ua/ukr/economic/budget.html
    budget.html                          _absolute: https://www.rbc.uabudget.html                urljoin: https://www.rbc.ua/ukr/news/budget.html
    http-guide.html                      _absolute: http-guide.html                              urljoin: https://www.rbc.ua/ukr/news/http-guide.html
    ?page=2                              _absolute: https://www.rbc.ua?page=2                    urljoin: https://www.rbc.ua/ukr/news/?page=2
    ```

    - `//static.rbc.ua/…` — адреса «без схеми»: схема береться від сторінки. `_absolute` приклеїв її до домену rbc.ua.
    - `../economic/…` і `budget.html` — відносно **поточної папки** сторінки. `_absolute` знає лише корінь сайту і склеїв `rbc.ua` з `budget.html` в один «домен».
    - `http-guide.html` починається з літер `http` — `_absolute` вирішив, що адреса вже повна.

На rbc.ua всі посилання стрічки або повні, або від кореня (`/ukr/news/…`), тому `_absolute` поки що не помиляється. Але це знання про один сайт, а не правило. Для будь-якого іншого джерела пиши `urljoin(str(resp.url), href)`: `resp.url` — адреса після всіх перенаправлень, і саме від неї браузер рахує відносні посилання (якщо на сторінці немає `<base href>`).

Що буде з `https://www.rbc.uabudget.html`, якщо така адреса таки з'явиться? Її не пропустить модель `NewsItem` ([межа довіри](#trust-boundary)): домен не rbc.ua.

## Крок 8. Дублікати й час { #dedupe-and-time }

### Дублікати за адресою { #dedupe }

Та сама новина буває на сторінці двічі: у блоці «Головне» і в стрічці. Парсер тримає множину `seen_urls` і пропускає адресу, яку вже бачив:

```python
html = """
<div class="top"><a href="/ukr/news/budget-1.html">Уряд затвердив новий бюджет</a></div>
<div class="feed">
  <a href="https://www.rbc.ua/ukr/news/budget-1.html">14:19 Уряд затвердив новий бюджет</a>
  <a href="/ukr/news/sport-2.html">14:05 Збірна України перемогла у фіналі</a>
</div>"""
for news in parse_rbc_news(html):
    print(news["datetime"] or "—", news["title"], news["url"])
```

```text
— Уряд затвердив новий бюджет https://www.rbc.ua/ukr/news/budget-1.html
14:05 Збірна України перемогла у фіналі https://www.rbc.ua/ukr/news/sport-2.html
```

Дві речі:

- **Порівнюються повні адреси.** `/ukr/news/budget-1.html` і `https://www.rbc.ua/ukr/news/budget-1.html` — одна новина, бо перевірка йде **після** `_absolute`. Порівнюй адреси лише в одній формі.
- **Перша перемагає.** Перша згадка не мала часу, друга мала. Залишилась перша — без часу. Порядок на сторінці впливає на результат.

Дублікати між **сторінками** (та сама новина на `/ukr/news/` і на головній) прибирає вже скрапер: `_outcome` у `scraper.py` робить те саме з `seen` за `url`.

### Час: атрибут чи текст { #time }

Час публікації трапляється у двох формах:

| Де | Приклад | Що дає |
|---|---|---|
| атрибут `<time datetime="…">` | `datetime="2024-05-08T10:30:00"` | машинний формат ISO 8601: дата, час, іноді пояс |
| текст | `«08 травня 2024, 10:30»`, `«02:06»` | для людей: формат залежить від сайту й мови |

Парсер бере атрибут, якщо він є, і лише тоді текст:

```python title="news_hub/parser.py (фрагмент)"
        time_tag = _find_tag(item, lambda t: t.name == "time")
        if time_tag:
            dt = str(time_tag.get("datetime") or "") or time_tag.get_text(strip=True)
```

Атрибут `datetime` для того й існує: його пишуть для програм. Текст «08 травня 2024, 10:30» довелося б розбирати з назвою місяця. У стратегії посилань атрибута немає: час — лише «02:06» на початку тексту.

Друга дивина з [історії](#problem) звідси. Регулярний вираз знає лише час **на початку** тексту. На деяких сторінках rbc.ua дата стоїть у кінці: «… "Сенс Банку" Сб 09.05.2026, 08:00». Такий заголовок проходить з датою всередині, а `datetime` лишається порожнім. У знімку `data/rbc_news_snapshot.json` таких 11 зі 168 ([розбір у туторіалі](../tutorials/01_fastapi_basics/parser.md#snapshot)).

Різні форми часу — проблема вже не парсера, а моделі: як `NewsItem` перетворює `"2024-05-08T10:30:00"` і `"02:06"` на `time`, розібрано в [кроці 5](../tutorials/05_api_testing/html_fixtures.md#finding).

## Крок 9. Розбір — це процесор: `SoupStrainer` і цикл подій { #cpu }

Завантаження сторінки — це **очікування** мережі: `await` віддає цикл подій іншим задачам. А розбір HTML — **обчислення**: BeautifulSoup на чистому Python проходить кожен символ і створює об'єкт на кожен вузол. Поки він рахує, цикл подій стоїть ([Чому сервер зависає](../04_async/blocking_code.md)).

Скільки це коштує? Справжня сторінка стрічки (125 КБ) розбиралась 10 мс: більша її частина — скрипти, а тегів небагато. Щоб побачити, де межа, візьмемо **синтетичну** сторінку: справжній фрагмент `div.item` повторено 200 разів (з різними адресами) серед 3000 рекламних блоків, 365 КБ і 9602 теги.

```python
for label, fn in (
    ("html.parser", lambda: BeautifulSoup(page, "html.parser")),
    ("lxml", lambda: BeautifulSoup(page, "lxml")),
    ("html.parser + SoupStrainer('a')", lambda: BeautifulSoup(page, "html.parser", parse_only=SoupStrainer("a", href=True))),
    ("lxml + SoupStrainer('a')", lambda: BeautifulSoup(page, "lxml", parse_only=SoupStrainer("a", href=True))),
):
    seconds, soup = best(fn)                     # найкращий з 5 запусків
    print(f"{label:34} {seconds * 1000:6.0f} мс | тегів у дереві: {len(soup.find_all(True))}")
```

```text
сторінка: 365 КБ
--- 1. розбір: парсер і SoupStrainer
html.parser                           149 мс | тегів у дереві: 9602
lxml                                   62 мс | тегів у дереві: 9602
html.parser + SoupStrainer('a')        48 мс | тегів у дереві: 400
lxml + SoupStrainer('a')               30 мс | тегів у дереві: 400
parse_rbc_news (html.parser)          177 мс | новин: 200
```

**`SoupStrainer`** («ситечко») каже BeautifulSoup, які теги взагалі класти в дерево. Він приймає ті самі аргументи, що `find_all`, і передається як `parse_only=`. Тут у дереві лишились тільки `a` з `href` і їхні діти (`span.time`): 400 тегів замість 9602. Розбір утричі швидший, пам'яті менше, а пошук — по маленькому дереву.

Обмеження `SoupStrainer`:

- з `html5lib` він не працює: той перебудовує дерево по ходу і розбирає документ цілком;
- те, що відсіяно, назавжди втрачено. Для `_parse_links` ситечка `SoupStrainer("a", href=True)` досить, а `_parse_containers` шукає `div` і `article` — він з таким деревом нічого б не знайшов.

Тепер — що бачить решта сервера. Поруч з розбором працює «пульс»: задача, яка кожні 5 мс засинає і записує, наскільки пізніше прокинулась.

```python
async def in_loop():
    return parse_rbc_news(page)                          # обчислення просто в корутині


async def in_thread():
    return await asyncio.to_thread(parse_rbc_news, page)  # в окремому потоці
```

??? question "Подумай: розбір триває 0.17 с. На скільки затримається пульс у кожному варіанті?"
    ```text
    --- 2. цикл подій під час розбору
    parse_rbc_news у циклі               173 мс, новин 200 | найдовша затримка циклу:  173 мс
    asyncio.to_thread(parse_rbc_news)    201 мс, новин 200 | найдовша затримка циклу:   15 мс
    ```

    У циклі пульс стояв увесь час розбору: 173 мс, коли сервер не відповідав **нікому**. У потоці цикл живий: затримка 15 мс. Не нуль, бо BeautifulSoup — чистий Python і тримає GIL, а цикл подій мусить його відбирати ([GIL](../04_async/concurrency_basics.md#gil)). Сам розбір у потоці навіть трохи довший.

У News Hub `fetch_one` викликає `parse_rbc_news(html)` прямо в корутині. Для сімох справжніх сторінок по ~10 мс це прийнятно. Якщо сторінок стануть сотні або вони будуть важкими — розбір переносять у `asyncio.to_thread` (FastAPI має для того самого `run_in_threadpool`), а при великому навантаженні — у пул процесів ([Чому сервер зависає → процесор](../04_async/blocking_code.md#cpu)). Як виміряти, чи це вже потрібно, — [лаг циклу](../04_async/blocking_code.md#lag).

## Крок 10. Розібране — ще не перевірене: межа довіри { #trust-boundary }

!!! tip "Інтерактивна схема"
    [Від HTML до NewsItem: перевірені новини і rejected](../interactive/parser_validation_flow.html){ target=_blank }

Парсер дістає з розмітки **рядки**. Він не знає, чи `"99:99"` — час, чи адреса справді веде на rbc.ua, чи заголовок не сміття. Усе, що він дав, — дані з чужого сайту, і їм не можна вірити більше, ніж самому сайту.

Тому в News Hub парсер віддає сирі словники (з кроку 2 — тип `RawNews`), а перевіряє їх модель Pydantic `NewsItem`. `validate_news` ділить результат на перевірені новини й відхилені з причинами ([Де перевіряти дані](../02_typing_and_pydantic/trust_boundary.md#html)):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    H["HTML<br>чужий сайт"] --> P["parse_rbc_news<br>BeautifulSoup"] --> R["RawNews<br>лише рядки"]
    R --> V{"validate_news<br>NewsItem"}
    V -- так --> N["NewsItem<br>HttpUrl, time, lang"]
    V -- ні --> J["Rejected<br>рядок + причини"]

    class H,P step
    class R warning
    class V decision
    class N success
    class J error
```

Дві фікстури і зламана адреса з [кроку 7](#urls) через парсер і модель кроку 2:

```text
02_typing_pydantic: сирих 4 → NewsItem 1, Rejected 3
  NewsItem: США хочуть підкупити кубинців  | ru Новини 02:06:00
  Rejected: https://www.rbc.ua/ukr/news/2024/1234/ ['published_time: Input should be in a valid time format, invalid time separator, expected `:`']
  Rejected: https://www.rbc.ua/ukr/news/2024/5678/ ['published_time: Input should be in a valid time format, invalid time separator, expected `:`']
  Rejected: https://www.rbc.uabudget.html ['url: Value error, очікуємо новину з rbc.ua', 'lang: Field required', 'category: Field required']
```

І те саме з моделлю кроку 5, яка вже вміє брати час з ISO-рядка:

```text
05_api_testing: сирих 4 → NewsItem 3, Rejected 1
  NewsItem: США хочуть підкупити кубинців  | ru Новини 02:06:00
  NewsItem: Уряд затвердив новий бюджет на | uk Економіка 10:30:00
  NewsItem: Збірна України перемогла у фін | uk Спорт 09:15:00
  Rejected: https://www.rbc.uabudget.html ['url: Value error, очікуємо новину з rbc.ua', 'lang: Field required', 'category: Field required']
```

Парсер у обох випадках однаковий. Різниця лише в тому, що модель приймає. А зламана адреса не дійшла до бази в жодному: межа довіри страхує парсер від його ж помилок.

**Правило:** парсер дістає, модель перевіряє. Не додавай перевірки «чи правильний час» у парсер і не віддавай словник з парсера далі без моделі.

## Покроково: `parse_rbc_news` на справжньому фрагменті { #trace }

Зберемо все разом. Ось що відбувається, коли `parse_rbc_news` отримує фрагмент `rbc_newsline_item.html`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1. BeautifulSoup(html, 'html.parser')"]
        direction LR
        A1["рядок HTML<br>з коментарем"] --> A2["дерево: div.item<br>> a > span.time"]
    end
    subgraph S2["2. _parse_containers: ITEM_SELECTORS"]
        direction LR
        B1["div.newsline__item … article.article-item<br>6 пар"] --> B2{"знайшлось<br>хоч щось?"}
        B2 -- ні --> B3["items = []<br>повертає []"]
    end
    subgraph S3["3. [] or _parse_links(...)"]
        direction LR
        C1["[] — хибне"] --> C2["запасна стратегія<br>seen_urls = {}"]
    end
    subgraph S4["4. find_all('a', href=True)"]
        direction LR
        D1["1 посилання"] --> D2{"'/news/' in href?"}
        D2 -- так --> D3["беремо"]
    end
    subgraph S5["5. текст → заголовок і час"]
        direction LR
        E1["get_text(' ', strip=True)<br>'02:06 США хочуть…'"] --> E2["re.sub: 'США хочуть…'<br>57 символів ≥ 10"]
    end
    subgraph S6["6. адреса і дублікати"]
        direction LR
        F1["_absolute(href)<br>уже https://…"] --> F2{"url у seen_urls?"}
        F2 -- ні --> F3["додати в seen_urls"]
    end
    subgraph S7["7. результат"]
        direction LR
        G1["title: 'США хочуть…'<br>url: …1778194920.html"] --> G2["category: '', description: ''<br>datetime: '02:06'"]
    end
    S1 --> S2 --> S3 --> S4 --> S5 --> S6 --> S7

    class A1,A2,B1,C2,D1,E1,F1 step
    class B2,D2,F2 decision
    class B3,C1 error
    class D3,E2,F3 warning
    class G1,G2 success
```

Тепер обидві дивини з [історії](#problem) пояснені:

- **«Рубрики й час зникли»** — контейнери зі списку `ITEM_SELECTORS` перестали знаходитись (крок 2 схеми), і спрацювала запасна стратегія посилань, яка знає лише адресу й текст. Виправлення — додати нову пару в `ITEM_SELECTORS` (і фікстуру з новою розміткою), а не переписувати парсер.
- **«Дата в заголовку»** — регулярний вираз кроку 5 схеми знає лише час на початку тексту.

Порада взяти `lxml` не допомогла б: розмітка правильна, дерево однакове. Регулярний вираз по всьому HTML — тим паче.

## Як обрати: `select` чи `find`, який парсер { #choose }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"розмітка<br>поламана?"} -- так --> P1["html5lib<br>або lxml + тест"]
    Q1 -- ні --> Q2{"можна ставити<br>C-залежності?"}
    Q2 -- так --> P2["lxml<br>найшвидший"]
    Q2 -- ні --> P3["html.parser<br>вбудований"]
    P1 --> Q3
    P2 --> Q3
    P3 --> Q3
    Q3{"умову можна<br>написати CSS?"} -- так --> S1["select / select_one"]
    Q3 -- ні --> S2["find / find_all<br>з функцією"]
    S1 --> Q4{"сайт міняє<br>розмітку?"}
    S2 --> Q4
    Q4 -- так --> S3["список селекторів<br>+ запасна стратегія"]
    Q4 -- ні --> S4["один селектор<br>+ тест на фікстурі"]

    class Q1,Q2,Q3,Q4 decision
    class P1 warning
    class P2,P3,S1,S2,S4 step
    class S3 success
```

А чи потрібен BeautifulSoup узагалі, чи в сайту є RSS або API, — на наступній сторінці: [Веб скрапінг: правила → як обрати](scraping_responsibly.md#choose).

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `BeautifulSoup(html)` без парсера | на іншій машині інший парсер і інше дерево | завжди другий аргумент: `"html.parser"`, `"lxml"` |
| `soup.find(...).get_text()` без перевірки | `AttributeError: 'NoneType'` посеред циклу | `tag = soup.find(...)`; `if tag is None: continue` |
| `tag["href"]` | `KeyError` на тезі без атрибута | `tag.get("href")` або `find_all("a", href=True)` |
| `href` з тегу заголовка | у `<h3>` немає `href`: усі картки отримують ту саму адресу, дублікати відкидаються | адреса — з `<a href>`: сам заголовок, `<a>` у ньому, перше `<a>` картки ([`_item_href`](#item-href)) |
| `"title" in tag["class"]` як рядок | `tag["class"]` — список; підрядок не шукається | `get_attribute_list("class")`; точний клас — `class_=`, `.title` |
| `get_text(strip=True)` на кількох шматках | «02:06США» — шматки злиплись | `get_text(separator=" ", strip=True)` |
| `tag.next_sibling` як наступний тег | рядок з пробілів | `find_next_sibling()` |
| `str(tag)` як «текст» або «внутрішній HTML» | текст з розміткою самого тегу | `get_text()`; внутрішній HTML — `decode_contents()` |
| `BASE_URL + href` | `rbc.uabudget.html`, `rbc.ua//static…` | `urljoin(str(resp.url), href)` |
| дублікати порівнюються до нормалізації адреси | відносна й повна адреса — дві «різні» новини | порівнювати після `urljoin` |
| вгадування кодування на короткій сторінці | `big5` замість `windows-1251` | `resp.text(encoding=…)`, `from_encoding=` |
| `SoupStrainer` разом з `html5lib` | ситечко ігнорується, розбирається все | `html.parser` або `lxml` |
| регулярний вираз по HTML | ламається на вкладеності, лапках, коментарях | регулярний вираз — лише по тексту, який дав парсер |
| розбір важких сторінок у `async def` | цикл подій стоїть увесь час розбору | `asyncio.to_thread` / `run_in_threadpool` |
| словник з парсера одразу в базу | сміття з чужого сайту в API | `RawNews` → `NewsItem`, відхилене — у `Rejected` |

## Налагодження { #debugging }

- **Спершу подивись на сторінку в DevTools.** Як знайти новину в Elements, порівняти `Ctrl+U` з деревом після JavaScript, перевірити селектор у консолі і зберегти фрагмент як фікстуру — [Chrome DevTools: вкладки Network і Elements для парсингу](browser_devtools.md).
- **Подивись, що отримав парсер, а не що бачить браузер.** Збережи `html` у файл і відкрий його. Інспектор браузера показує дерево **після** JavaScript, а скрапер бачить те, що прийшло мережею (`Ctrl+U` у браузері, «переглянути код сторінки»).
- **Перевір селектор у браузері.** `document.querySelectorAll("div.item > a[href]").length` у консолі DevTools — те саме, що `len(soup.select(...))`, якщо сторінка не змінюється скриптами.
- **Подивись дерево.** `print(tag.prettify())` — тег з відступами; `[p.name for p in tag.parents]` — шлях до кореня.
- **Нуль новин без помилки** — по черзі: чи сторінка взагалі та (статус, `<title>`), чи знайшовся хоч один контейнер з `ITEM_SELECTORS`, чи посилання містять `/news/`.
- **Новини без рубрики й часу** — ознака запасної стратегії: контейнери не знайшлись.
- **Кракозябри** — подивись `resp.headers["Content-Type"]` і `soup.original_encoding`.

## Безпека { #security }

- **HTML з чужого сайту — недовірений вхід.** Текст, який дістав парсер, може містити що завгодно, навіть `<script>` усередині атрибута. Перед показом у HTML (сайт, Telegram) його екранують ([крок 9: екранування](../tutorials/09_telegram_bot/html_replies.md)); перед збереженням — перевіряють моделлю.
- **Посилання зі сторінки — не дозвіл туди йти.** Якщо скрапер іде за `href`, знайденими на чужій сторінці, адресу перевіряють так само, як адресу від користувача: схема, домен, IP після DNS ([SSRF: що це за атака і як захистити API на Python](../08_security/ssrf_and_outbound.md)). Інакше сторінка може «попросити» сервер сходити на `http://localhost:6379`.
- **Розмір і час.** Сторінку на 200 МБ BeautifulSoup повністю покладе в пам'ять і рахуватиме хвилинами. Обмежуй розмір відповіді до розбору ([HTTP-клієнти → потоком і зі стелею](http_clients.md#streaming)).

## У News Hub { #news-hub }

| Де | Що з цієї сторінки | Крок |
|---|---|---|
| `parser.py`: `parse_rbc_news` | `html.parser`; `ITEM_SELECTORS` + запасна стратегія посилань; `find` з функцією (`_find_tag`); адреса з `<a href>` (`_item_href`); `get_text(separator=" ", strip=True)`; `seen_urls`; `<time datetime>` перед текстом | [1](../tutorials/01_fastapi_basics/parser.md) |
| `parser.py`: `RawNews` | сирий результат парсера має тип, але не перевірений | [2](../tutorials/02_typing_pydantic/type_hints_typeddict.md) |
| `models.py`: `NewsItem`, `validate_news` | межа довіри: перевірені новини й `Rejected` | [2](../tutorials/02_typing_pydantic/trust_boundary.md) |
| `tests/fixtures/*.html` | збережені сторінки замість рядків у тестах | [5](../tutorials/05_api_testing/html_fixtures.md) |
| `parser.py`: `_classes` | `get_attribute_list` різниться між версіями bs4 | [5](../tutorials/05_api_testing/min_versions.md) |
| `scraper.py`: `resp.text(errors="replace")` | один битий байт не валить збір | [5](../tutorials/05_api_testing/fake_server.md#finding) |
| `rss.py`: `_clean_description` | `BeautifulSoup(raw, "html.parser").get_text()` — HTML з опису RSS у чистий текст | [6](../tutorials/06_ai_dev_tools/index.md) |

## Підсумок { #summary }

1. **HTML — дерево.** Теги — вузли, текст і пробіли — теж вузли. Новина — піддерево: знайди контейнер і шукай усередині.
2. **Парсер обирають явно.** На правильній розмітці всі однакові; на поламаній `html.parser` і `lxml` будують інше дерево, ніж `html5lib` і браузер.
3. **`select` для структури, `find` з функцією для умов.** `find` і `select_one` повертають `None` — перевіряй.
4. **Сайт змінить розмітку.** Список селекторів і запасна стратегія дають м'яку деградацію; тести на збережених сторінках роблять її помітною.
5. **Текст — `get_text(separator, strip)`, атрибут — `.get()`, адреса — `urljoin`.**
6. **Розбір — обчислення.** Він зупиняє цикл подій; важке — в `asyncio.to_thread`. `SoupStrainer` зменшує дерево.
7. **Парсер дістає, модель перевіряє.**

## Перевір себе { #questions }

1. Чому регулярний вираз — погана заміна парсеру HTML, але в `_parse_links` він доречний?
2. Що повертають `find`, `find_all`, `select_one` і `select`, коли нічого не знайдено?
3. Чим `class_="newsline__item"` відрізняється від `"newsline__item" in _classes(tag)`?
4. Чому `get_text(strip=True)` склеїв «02:06США»? Як виправити?
5. `tag.next_sibling` повернув `'\n'`. Чому? Що написати замість нього?
6. Сторінка `https://example.com/news/today/` містить `href="../archive/1.html"`. Яку адресу дасть `urljoin`? А `_absolute` з `BASE_URL = "https://example.com"`?
7. Чому News Hub бере `html.parser`, а не `lxml`? Коли варто взяти `html5lib`?
8. Розбір сторінки триває 0.2 с у `async def`. Що відчують інші клієнти сервера? Як це виправити?
9. Новини перестали мати рубрику, але кількість та сама. Що сталося і де шукати?
10. Чому парсер не перевіряє, що час — справжній час?

??? success "Відповіді"

    1. Регулярний вираз не бачить вкладеності, не розуміє лапок в атрибутах, коментарів, незакритих тегів. У `_parse_links` він працює з **текстом**, який уже дістав BeautifulSoup: «02:06 Заголовок» — це рядок, а не розмітка.
    2. `find` і `select_one` — `None`; `find_all` і `select` — порожній список.
    3. `class_=` порівнює окремий клас цілком: `newsline__item` так, `newsline__item-category` ні. `in _classes(tag)` шукає підрядок у склеєних класах і знайде обидва.
    4. `strip=True` обрізає кожен текстовий шматок і склеює їх без роздільника. `get_text(separator=" ", strip=True)`.
    5. Наступний вузол — рядок з пробілів між тегами; `.next_sibling` не пропускає текстові вузли. `find_next_sibling()` або `find_next_sibling("span")`.
    6. `urljoin` — `https://example.com/news/archive/1.html`. `_absolute` — `https://example.com../archive/1.html`.
    7. Розмітка rbc.ua правильна, `html.parser` вбудований (без C-залежності), а на справжній сторінці різниця 9 мс проти 6 мс. `html5lib` — коли розмітка поламана і потрібне дерево, як у браузері.
    8. Сервер не відповідатиме **нікому** ці 0.2 с: цикл подій зайнятий. `await asyncio.to_thread(parse, html)` або `run_in_threadpool`; для великого навантаження — пул процесів.
    9. Контейнери з `ITEM_SELECTORS` не знаходяться, спрацювала запасна стратегія посилань. Збережи свіжу сторінку, знайди новий клас контейнера в інспекторі, додай пару в `ITEM_SELECTORS` і фікстуру в тести.
    10. Бо це відповідальність моделі: парсер дістає рядки, `NewsItem` перевіряє і пояснює, чому відхилив. Так перевірка одна для всіх джерел (HTML, RSS), а відхилене видно у звіті.

### Спробуй сам: нова розмітка стрічки { #practice-feed-card }

Уяви, що rbc.ua перейшов на картки. Збережи розмітку у фікстуру `tests/fixtures/feed_card.html` у копії кроку 5:

```html title="tests/fixtures/feed_card.html"
<!-- Вправа: вигадана нова розмітка стрічки — картки article.feed-card, заголовок у h3 > a -->
<html><body>
  <section class="feed">
    <article class="feed-card">
      <h3 class="feed-card__heading"><a href="/ukr/news/2024/4321/">Кабмін ухвалив нову програму житла</a></h3>
      <span class="feed-card__rubric">Суспільство</span>
      <time datetime="2024-05-09T08:05:00">09 травня, 08:05</time>
    </article>
    <article class="feed-card">
      <h3 class="feed-card__heading"><a href="/ukr/news/2024/8765/">Нацбанк залишив облікову ставку без змін</a></h3>
      <span class="feed-card__rubric">Економіка</span>
      <time datetime="2024-05-09T07:40:00">09 травня, 07:40</time>
    </article>
  </section>
</body></html>
```

Зараз `parse_rbc_news` бачить тут лише посилання:

```text
{'title': 'Кабмін ухвалив нову програму житла', 'url': 'https://www.rbc.ua/ukr/news/2024/4321/', 'category': '', 'description': '', 'datetime': ''}
{'title': 'Нацбанк залишив облікову ставку без змін', 'url': 'https://www.rbc.ua/ukr/news/2024/8765/', 'category': '', 'description': '', 'datetime': ''}
```

Рубрики й часу немає — знайома ознака запасної стратегії ([крок 4](#fallback)): жоден контейнер з `ITEM_SELECTORS` не знайшовся.

**Критерії перевірки:**

- перша новина — `{'title': 'Кабмін ухвалив нову програму житла', 'url': 'https://www.rbc.ua/ukr/news/2024/4321/', 'category': 'Суспільство', 'description': '', 'datetime': '2024-05-09T08:05:00'}`;
- обидві картки дають дві новини з різними адресами;
- новий тест у `tests/unit/test_parser.py` на фікстурі `feed_card`;
- усі тести кроку зелені (`pytest -q`), `mypy --strict news_hub` без помилок.

??? tip "Підказка"
    Досить однієї зміни — нової пари `("article", "feed-card")` в `ITEM_SELECTORS`. Решту парсер уже вміє: заголовок знайде друга лямбда (`h2`/`h3`), адресу — `_item_href` з `<a>` усередині `h3`, рубрику — підрядок `rubric` у класі `feed-card__rubric`, час — атрибут `datetime`. У копії кроку 5 з цією зміною й одним новим тестом: `93 passed`, `mypy --strict`: `Success: no issues found in 12 source files`.

**Ускладнення: посилання обгортає заголовок.** Друга версія карток (`tests/fixtures/feed_card_wrapped.html`): рубрика тепер теж посилання і стоїть першою, а посилання новини обгортає `h3`:

```html title="tests/fixtures/feed_card_wrapped.html"
<!-- Вправа: картка, де рубрика — посилання перед заголовком, а посилання новини обгортає h3 -->
<html><body>
  <section class="feed">
    <article class="feed-card">
      <a class="feed-card__rubric" href="/ukr/rubric/society/">Суспільство</a>
      <a class="feed-card__link" href="/ukr/news/2024/4321/"><h3>Кабмін ухвалив нову програму житла</h3></a>
      <time datetime="2024-05-09T08:05:00">09 травня, 08:05</time>
    </article>
    <article class="feed-card">
      <a class="feed-card__rubric" href="/ukr/rubric/society/">Суспільство</a>
      <a class="feed-card__link" href="/ukr/news/2024/8765/"><h3>Уряд продовжив програму «єОселя»</h3></a>
      <time datetime="2024-05-09T07:40:00">09 травня, 07:40</time>
    </article>
  </section>
</body></html>
```

З парою `("article", "feed-card")` з першої частини парсер дає одну новину замість двох:

```text
{'title': 'Кабмін ухвалив нову програму житла', 'url': 'https://www.rbc.ua/ukr/rubric/society/', 'category': 'Суспільство', 'description': '', 'datetime': '2024-05-09T08:05:00'}
```

**Критерії перевірки:**

- дві новини з адресами `https://www.rbc.ua/ukr/news/2024/4321/` і `https://www.rbc.ua/ukr/news/2024/8765/`;
- тест на фікстурі `feed_card_wrapped`; тест з першої частини й решта тестів кроку зелені, `mypy --strict news_hub` без помилок.

??? tip "Підказка"
    Чому адреса — сторінка рубрики? У `h3` немає `href`, усередині нього посилання теж немає, тож `_item_href` взяв перше `<a href>` картки — посилання рубрики. Друга картка отримала ту саму адресу, і `seen_urls` її відкинув. Посилання новини тут — **предок** заголовка: додай `title_tag.find_parent("a", href=True)` у кортеж `_item_href` перед `item.find("a", href=True)` ([ходити деревом](#navigation)). У копії кроку 5 з обома частинами: `94 passed`, `mypy --strict`: `Success: no issues found in 12 source files`.

## Довідка { #reference }

Копії для швидкого пошуку. Пояснення — в основному тексті. Таблиця селекторів — у [кроці 3](#find-and-select), помилки — у [таблиці](#mistakes).

### Методи BeautifulSoup { #reference-methods }

| Що треба | Метод | Нічого немає |
|---|---|---|
| перший збіг | `find(name, attrs, **kw)`, `select_one(css)` | `None` |
| усі збіги | `find_all(...)`, `select(css)` | `[]` |
| лише прямі діти | `find_all(..., recursive=False)`, `select("x > y")` | `[]` |
| наступний / попередній **тег**-сусід | `find_next_sibling(...)`, `find_previous_sibling(...)` | `None` |
| найближчий предок | `find_parent(...)` | `None` |
| будь-який наступний вузол | `.next_sibling`, `.next_element` | `None` |
| текст | `get_text(separator="", strip=False)` | `""` |
| атрибут | `tag["x"]` / `tag.get("x", default)` / `get_attribute_list("x")` | `KeyError` / `default` / `[]` |
| зовнішній / внутрішній HTML | `str(tag)` / `tag.decode_contents()` | |
| розібрати лише частину | `BeautifulSoup(html, parser, parse_only=SoupStrainer(...))` | |

### Парсери { #reference-parsers }

| | `html.parser` | `lxml` | `html5lib` |
|---|---|---|---|
| встановлення | вбудований | `pip install lxml` | `pip install html5lib` |
| швидкість (сторінка rbc.ua, 125 КБ) | 9 мс | 6 мс | 21 мс |
| `<a></p>` | `<a></a>` | `<html><body><a></a></body></html>` | `<html><head></head><body><a><p></p></a></body></html>` |
| незакриті `<li><a>` | вкладає другий `li` в перший | вкладає другий `li` в перший | закриває перший `li`, як браузер |
| `SoupStrainer` | так | так | ні |

## Помилки та проблеми { #pitfalls }

**`href` з тегу заголовка.** Найкоротший код — взяти адресу з того ж тегу, що дав заголовок: `title_tag.get("href")`. Він працює, поки заголовок — посилання (`a.newsline__item-title`). Але щойно заголовок знаходиться як `<h2>`/`<h3>`, `href` у нього немає: кожна картка отримує порожню адресу, `_absolute("")` перетворює її на `https://www.rbc.ua`, і `seen_urls` залишає лише першу новину. Помилки немає, стрічка просто схудла до однієї новини. Тому News Hub шукає адресу окремо від заголовка ([`_item_href`](#item-href)): сам заголовок-`<a>`, `<a href>` усередині нього, перше `<a href>` картки, а картку без посилання пропускає. Тест на таку розмітку — дві картки `div.news-feed__item > h3 > a` і дві новини з різними адресами (`test_containers_strategy` у [`tests/unit/test_parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/unit/test_parser.py)).

## Що далі { #next }

Ти вмієш дістати новини з HTML. Але чи можна їх звідти брати, як часто і чи немає зручнішого способу? [Веб скрапінг: чи це законно, robots.txt і правила](scraping_responsibly.md): robots.txt, умови сайту, темп запитів, чесний `User-Agent`, кеш, RSS і API замість HTML — і що робити, коли сторінку малює JavaScript.

**Джерела:** [Beautiful Soup Documentation](https://www.crummy.com/software/BeautifulSoup/bs4/doc/) (Differences between parsers, Multi-valued attributes, Going sideways, Searching the tree, CSS selectors, get_text, Encodings, Parsing only part of a document); [Soup Sieve](https://facelessuser.github.io/soupsieve/); Python — [`html.parser`](https://docs.python.org/3/library/html.parser.html), [`urllib.parse.urljoin`](https://docs.python.org/3/library/urllib.parse.html#urllib.parse.urljoin), [`asyncio.to_thread`](https://docs.python.org/3/library/asyncio-task.html#asyncio.to_thread); [RFC 3986 §5 — Reference Resolution](https://www.rfc-editor.org/rfc/rfc3986#section-5); [MDN — `<time>`](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/time); [aiohttp — Client Reference: `ClientResponse.text`](https://docs.aiohttp.org/en/stable/client_reference.html#aiohttp.ClientResponse.text).

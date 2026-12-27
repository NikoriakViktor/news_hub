---
title: "Chrome DevTools: вкладки Network і Elements для парсингу"
description: "Як підготувати парсинг сайту через Chrome DevTools: знайти елемент в Elements, перевірити селектор у Console, побачити запити й JSON у вкладці Network."
---

# Chrome DevTools: вкладки Network і Elements для парсингу

**Коротко.** Перед парсингом відкрий сторінку в браузері й натисни F12. Порівняй HTML з мережі (`Ctrl+U`) з деревом у вкладці Elements: якщо потрібних даних у першому немає, їх додав JavaScript. Тоді шукай готовий JSON у вкладці Network, часто він замінює весь парсинг.

> **Що ти винесеш з цього розділу.** Перш ніж писати скрапер, подивись на сторінку так, як на неї дивиться браузер, і так, як дивитиметься твій код. Ти навчишся бачити три різні речі під однією адресою: HTML, що прийшов мережею (`Ctrl+U`), дерево DOM після JavaScript (F12 → Elements) і запити, які сторінка робить сама (Network). Ти знайдеш новину в дереві, прочитаєш її шлях і атрибути, перевіриш селектор у консолі, подивишся заголовки й JSON у вкладці Network, збережеш фрагмент як фікстуру для тестів і переконаєшся, що BeautifulSoup знаходить у ньому стільки ж новин, скільки браузер.
>
> Код: [`examples/browser_devtools/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/browser_devtools) — демо-стрічка, яку малює JavaScript, локальний сервер і скрипти, що роблять те саме, що ти робиш руками в DevTools. Мережа не потрібна: сервер слухає лише `127.0.0.1`, фікстури лежать у [`steps/05_api_testing/tests/fixtures/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/05_api_testing/tests/fixtures). Знімків екрана DevTools тут немає. Замість них — справжній вивід скриптів: ті самі вирази JavaScript, виконані в Chromium через Playwright. Python 3.12, beautifulsoup4 4.15.0, requests 2.34.2, playwright 1.66.0, Chromium 160.

## Історія: спершу подивитись { #problem }

Після 24 лютого Дмитро вирішив, що його фільтр почнеться з одного джерела, якому він довіряє, — стрічки rbc.ua. Була ніч, редактор уже відкритий, і руки самі тягнулися написати `soup.select(...)` навмання. Але він пам'ятав, як бот Тараса зламався від нового дизайну сайту: хтось колись написав селектори, не подивившись, на чому вони тримаються. Тож першим ділом Дмитро відкрив стрічку в браузері, натиснув F12 і поставив собі три питання: де в розмітці лежить одна новина, чи є вона в HTML, що приходить мережею, і які запити сторінка робить сама. Десять хвилин у DevTools вирішили, яким буде парсер.

??? question "Подумай: Дмитро бачить новину на екрані. Чому цього ще мало, щоб писати парсер?"
    Екран показує результат: HTML, стилі й JavaScript разом. Скрапер отримує лише першу частину — HTML, який віддав сервер. Новина на екрані могла:

    - прийти в HTML — тоді BeautifulSoup її побачить;
    - з'явитися пізніше, коли скрипт сторінки завантажив JSON, — тоді в HTML її немає;
    - бути видимою завдяки CSS (великі літери, приховані елементи), і текст на екрані не збігається з текстом у розмітці.

    Щоб знати, що отримає код, треба подивитись на кожен шар окремо. Для цього в кожному браузері є інструменти розробника.

## Ідея на високому рівні: три погляди на одну сторінку { #mental-model }

Одна адреса — три різні речі:

| Погляд | Де в браузері | Що це | Що з цього бачить Python |
|---|---|---|---|
| **HTML з мережі** | `Ctrl+U` або `view-source:` перед адресою | байти, які віддав сервер на `GET` сторінки | `requests.get(url).text`, `await resp.text()` в aiohttp |
| **DOM після JavaScript** | F12 → Elements (у Firefox — Inspector) | дерево, яке браузер побудував з HTML і потім змінив скриптами | лише справжній браузер: Playwright, Selenium |
| **Запити сторінки** | F12 → Network | усі запити: сам документ, стилі, скрипти, JSON | будь-який з них можна повторити HTTP-клієнтом |

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    SRV["сервер сайту"] -- "GET /" --> RAW["HTML з мережі<br>Ctrl+U: «Завантаження…»"]
    RAW --> SCR["requests + BeautifulSoup<br>0 новин"]
    RAW --> JS["браузер виконує app.js"]
    JS -- "fetch" --> API["GET api/news.json<br>Network → Fetch/XHR"]
    API --> DOM["DOM після JavaScript<br>Elements: 4 новини"]
    API --> CL["requests.get(json)<br>4 новини без HTML"]

    class SRV,RAW,JS step
    class SCR error
    class API warning
    class DOM,CL success
```

Скрапер з HTTP-клієнтом бачить лише лівий шлях: HTML з мережі. Інспектор Elements показує правий: дерево **після** скриптів. Якщо новини є лише справа — BeautifulSoup на HTML їх не знайде, хоч би який селектор ти написав. Числа на схемі — справжній вивід демо-стрічки нижче.

## Спершу — простий Python { #plain-python }

Що отримає скрапер, можна дізнатися і без браузера: завантажити сторінку стандартною бібліотекою і пошукати в тексті. Демо-сторінка з [`examples/browser_devtools/site/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/browser_devtools/site) працює на `python demo_server.py` (адреса `http://127.0.0.1:8765/`):

```python title="plain_view.py"
from urllib.request import urlopen

with urlopen("http://127.0.0.1:8765/", timeout=5) as resp:
    print(resp.status, resp.headers["Content-Type"])
    html = resp.read().decode("utf-8")
print(len(html), "символів")
print("news-item__title" in html)
print([line.strip() for line in html.splitlines() if "<li " in line or "<script" in line])
```

```text
200 text/html
460 символів
False
['<li class="feed__loading">Завантаження…</li>', '<script src="app.js"></script>']
```

У браузері на цій сторінці чотири новини. У HTML з мережі — 460 символів, один пункт списку «Завантаження…» і скрипт `app.js`. Новин немає.

??? question "Подумай: що цей вивід каже, а чого не каже? Що робити далі, маючи лише `urlopen` і `print`?"
    Каже: у HTML новин немає, і є скрипт, який, мабуть, їх домальовує.

    Не каже: звідки скрипт бере новини, як вони виглядатимуть у дереві, які в них класи й атрибути. Далі довелося б завантажити `app.js`, прочитати чужий JavaScript, знайти в ньому адресу JSON, завантажити й ту. На справжній сторінці на 125 КБ з десятком скриптів це години пошуку текстом.

## Проблема { #pain }

Скрапер, написаний наосліп, ламається мовчки: `soup.select(...)` повертає `[]`, і незрозуміло чому. Селектор неправильний? Новини малює JavaScript? Сторінка прийшла в іншому кодуванні? Сайт віддав сторінку-заглушку для ботів? З самого Python кожну гіпотезу перевіряти довго: завантажити, зберегти, прочитати, повторити.

Браузер уже знає відповіді на всі ці питання: він побудував дерево, виконав скрипти і записав кожен запит. Потрібен лише спосіб це побачити.

## Як це вирішують DevTools { #devtools }

Інструменти розробника вбудовані в кожен браузер. Відкриваються клавішею F12 або `Ctrl+Shift+I` (на macOS `Cmd+Option+I`). Правий клік по елементу → «Переглянути код» (Chrome) або «Дослідити елемент» (Firefox) відкриває їх одразу на цьому елементі.

Для скрапера потрібні чотири вкладки:

| Вкладка (Chrome / Firefox) | Що показує | Питання, на яке відповідає |
|---|---|---|
| **Elements** / **Inspector** | дерево DOM зараз: теги, класи, атрибути | де лежить новина і як до неї дістатися селектором |
| **Console** | JavaScript у контексті сторінки | скільки елементів знаходить мій селектор |
| **Network** | усі запити сторінки, заголовки, тіла відповідей | що прийшло мережею, звідки взялися дані |
| `Ctrl+U` (окрема вкладка, не DevTools) | HTML саме так, як його віддав сервер | чи є новина в тому, що отримає скрапер |

Далі — ті самі шість кроків, які зробив Дмитро: на справжньому фрагменті стрічки rbc.ua і на демо-стрічці, яку малює JavaScript.

## Крок 1. Elements: знайти новину в дереві { #elements }

Правий клік на заголовку новини → «Переглянути код». Вкладка Elements відкривається з виділеним тегом. Внизу панелі — рядок «хлібних крихт», шлях від кореня до виділеного елемента. Для часу новини в стрічці rbc.ua він закінчується так:

```text
div.item > a > span.time
```

Так і з'явився фрагмент [`rbc_newsline_item.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/rbc_newsline_item.html): його скопійовано з інспектора, а шлях записано в коментарі.

```html title="tests/fixtures/rbc_newsline_item.html (початок)"
<!-- Фрагмент стрічки rbc.ua: розмітка скопійована з інспектора браузера.
     Шлях у DOM: #app > div > div.left-col > div.newsline > div > div.nano-content > div.item -->
<html><body><div id="app"><div class="left-col"><div class="newsline"><div><div class="nano-content">
<div class="item">
                        <a href="https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html">
                            <span class="time">02:06</span>
```

Що читати в Elements, коли дивишся на новину:

- **Тег і класи** — `div.item`, `span.time`. Клас — це ім'я, яке дав елементу розробник сайту. Він каже, **що** це, і саме на ньому тримається добрий селектор.
- **Атрибути** — `href` у посиланні (адреса новини), `class`, а в розмітці з тегом `<time>` ще й `datetime` з машинним часом, як у демо-фікстурі [`demo_newsline.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/demo_newsline.html): `<time class="newsline__item-date" datetime="2024-05-08T10:30:00">`.
- **Вкладеність** — у rbc.ua час і заголовок лежать **усередині** одного `<a>`: `span.time` і текст заголовка — сусіди. Тому парсеру доведеться ділити текст посилання на час і заголовок ([Парсинг HTML → текст](html_parsing.md#text-and-attrs)).
- **Контейнер** — найближчий предок, у якому є все про одну новину. Тут це `div.item`. Знайшов контейнер — шукаєш усередині нього ([HTML — це дерево](html_parsing.md#mental-model)).

`Ctrl+Shift+C` (на macOS `Cmd+Shift+C`) вмикає вибір елемента мишею: наводиш на новину на сторінці — і Elements показує її тег.

### «Copy selector»: зручно, але крихко { #copy-selector }

Правий клік на тезі в Elements → Copy → **Copy selector** (у Firefox — Copy → CSS Selector) дає готовий селектор. Браузер будує його з того, що робить елемент унікальним **зараз**: `id`, якщо є, класи, а коли їх не вистачає, — номер серед сусідів (`:nth-child(2)`). Такий селектор відповідає на питання «де цей елемент сьогодні», а не «що це».

Перевіримо на демо-стрічці. Позиційний селектор другої новини проти змістовного, написаного за класами, — на сторінці як є, після того як згори прийшла нова новина, і після того як верстальник обгорнув стрічку в `<main>` ([`04_selectors.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/04_selectors.py)):

```text
--- 1. сторінка як є
  'body > ul > li:nth-child(2) > a': 1 → '07:40 Демо: у місті оновили розклад приміських автобусів'
  'li.news-item > a.news-item__title': 4 новин, перша: '07:05 Демо: синоптики обіцяють сніг у вихідні'
--- 2. згори з'явилась нова новина
  'body > ul > li:nth-child(2) > a': 1 → '07:05 Демо: синоптики обіцяють сніг у вихідні'
  'li.news-item > a.news-item__title': 5 новин, перша: '09:10 Демо: нова новина згори'
--- 3. стрічку обгорнули в <main>
  'body > ul > li:nth-child(2) > a': 0 → нічого
  'li.news-item > a.news-item__title': 5 новин, перша: '09:10 Демо: нова новина згори'
```

Позиційний селектор після нової новини **тихо** вказав на іншу новину, а після обгортки — на ніщо. Змістовний пережив обидві зміни.

Довгий шлях з коментаря фікстури теж позиційний. На самій фікстурі, де обгортки скорочено, він уже нічого не знаходить (вивід [`03_console.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/03_console.py)):

```text
> document.querySelectorAll("#app > div > div.left-col > div.newsline > div > div.nano-content > div.item").length
  0
> document.querySelectorAll("#app > div.left-col > div.newsline > div > div.nano-content > div.item").length
  1
> document.querySelectorAll("div.item > a[href]").length
  1
```

Один зайвий `div` у ланцюжку — і нуль. Короткий `div.item > a[href]` залежить лише від класу контейнера і того, що посилання — його пряма дитина.

??? question "Подумай: «Copy selector» дав `#feed > li:nth-child(3) > a`. Він знаходить потрібну новину. Що з ним буде завтра вранці?"
    Стрічка новин — це список, до якого постійно додаються елементи згори. Завтра третім буде інший пункт, і селектор поверне іншу новину. Помилки не буде: просто не та новина.

    Скопійований селектор годиться як **підказка**, з якого тегу й класу почати. У код іде селектор, написаний за змістом: `li.news-item > a.news-item__title` — «посилання-заголовок у пункті новини», без номерів.

**Правило:** у парсер іде селектор за класами й атрибутами, а не за позицією. Номер серед сусідів (`nth-child`) і довгі ланцюжки від `#app` — ознаки селектора, який зламається від першої зміни сторінки.

## Крок 2. `Ctrl+U` проти Elements: новина в HTML чи її домалював JavaScript? { #view-source }

Elements показує дерево **зараз**: після того як скрипти сторінки додали, прибрали чи змінили елементи (і після твоїх власних правок в інспекторі). Скрапер з HTTP-клієнтом отримує інше — HTML, який віддав сервер. Його показує `Ctrl+U` («Переглянути код сторінки») або адреса з `view-source:` попереду: `view-source:http://127.0.0.1:8765/`.

Перевірка займає хвилину: відкрий `Ctrl+U`, натисни `Ctrl+F` і шукай текст заголовка, який бачиш на екрані.

- **Знайшовся** — новина є в HTML з мережі. BeautifulSoup її побачить.
- **Не знайшовся** — її домалював JavaScript. Іди у вкладку Network шукати, звідки ([крок 4](#network)).

Ось як виглядає ця різниця в коді. Три погляди на демо-стрічку ([`01_raw_vs_dom.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/01_raw_vs_dom.py)):

```python title="01_raw_vs_dom.py (скорочено)"
SELECTOR = "li.news-item > a.news-item__title"

resp = requests.get(base, timeout=5)                      # 1. як Ctrl+U
soup = BeautifulSoup(resp.content, "html.parser")
print(len(soup.select(SELECTOR)))

page.goto(base)                                           # 2. як F12 → Elements
page.wait_for_selector(SELECTOR)
print(page.evaluate(f"document.querySelectorAll({SELECTOR!r}).length"))

data = requests.get(base + "api/news.json", timeout=5).json()   # 3. як Network → Fetch/XHR
```

```text
--- 1. Що бачить скрапер: requests + BeautifulSoup (як Ctrl+U)
статус: 200 | Content-Type: text/html
resp.encoding: ISO-8859-1 | resp.text: Ð¡ÑÑÑÑÐºÐ° Ð½Ð¾Ð²Ð¸Ð½ (Ð´Ð
soup.original_encoding: utf-8
soup.select('li.news-item > a.news-item__title'): 0
#feed у сирому HTML: Завантаження…
--- 2. Що бачить браузер: DOM після JavaScript (як F12 → Elements)
document.querySelectorAll('li.news-item > a.news-item__title').length: 4
BeautifulSoup(page.content()).select(...): 4
--- 3. Звідки DOM узяв новини: JSON (як Network → Fetch/XHR)
items: 4
  07:05 Демо: синоптики обіцяють сніг у вихідні → /news/101-snih.html
  07:40 Демо: у місті оновили розклад приміських автобусів → /news/102-avtobusy.html
  08:15 Демо: бібліотека подовжила години роботи взимку → /news/103-biblioteka.html
  08:50 Демо: школярі зібрали обласний турнір із шахів → /news/104-shakhy.html
```

Той самий селектор: 0 у HTML з мережі, 4 у DOM, 4 в JSON. Селектор правильний — неправильне місце, де шукали.

Зверни увагу на другий рядок виводу. Сервер віддав `Content-Type: text/html` **без** `charset`. Для `text/*` без кодування requests бере ISO-8859-1, і `resp.text` перетворився на кракозябри. Браузер такого не покаже: він знайшов `<meta charset="utf-8">` у самій сторінці. BeautifulSoup, якому дали **байти** (`resp.content`), зробив так само: `original_encoding: utf-8`. Тому в Network варто подивитись і на `charset` у заголовку відповіді ([крок 4](#network); [Парсинг HTML → кодування](html_parsing.md#encoding), [HTTP-клієнти → кракозябри](http_clients.md#body)).

??? question "Подумай: `BeautifulSoup(page.content())` знайшов 4 новини. Чому б тоді не брати завжди сторінку з Playwright і не морочитися з Network?"
    Можна, але це найдорожчий шлях. Playwright запускає справжній браузер: окремий процес, сотні мегабайтів пам'яті, завантаження стилів, скриптів і всього, що тягне сторінка. Кожна сторінка — секунди замість мілісекунд.

    А дані, з яких браузер малює новини, вже лежать у JSON: один запит, жодного HTML і жодного селектора. Браузер без вікна — останній варіант, коли інших немає ([Скрапінг відповідально → JavaScript](scraping_responsibly.md#javascript)).

У стрічці rbc.ua новини є в HTML з мережі: справжня сторінка `/ukr/news` дала `parse_rbc_news` 32 новини без браузера ([Скрапінг відповідально → JavaScript](scraping_responsibly.md#javascript)). Тому парсер News Hub працює на BeautifulSoup.

!!! tip "Вимкнути JavaScript"
    У Chrome: DevTools → `Ctrl+Shift+P` (меню команд) → «Disable JavaScript», потім онови сторінку. Що лишилося на екрані — приблизно те, що отримає скрапер. У Firefox те саме — налаштування `javascript.enabled` в `about:config`.

## Крок 3. Console: перевірити селектор до Python { #console }

Консоль виконує JavaScript **у контексті сторінки**: їй доступне те саме дерево, що в Elements. Тому селектор зручно перевірити тут, перш ніж писати Python.

Нижче — вирази, які вводять у консоль, і що вони повертають. Їх виконано в Chromium на збереженій фікстурі rbc.ua і на демо-сторінках ([`03_console.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/03_console.py)); у виводі значення показано як рядки Python (`'…'`).

### Скільки елементів знаходить селектор { #count }

```text
> document.querySelectorAll("div.item > a[href]").length
  1
> document.querySelector("div.item span.time").textContent
  '02:06'
```

- `document.querySelectorAll(css)` — усі збіги (`NodeList`), `.length` — їх кількість. Відповідає `soup.select(css)`.
- `document.querySelector(css)` — перший збіг або `null`. Відповідає `soup.select_one(css)`.

У самій консолі DevTools є скорочення: `$$("div.item")` — те саме, що `querySelectorAll`, але одразу масив, `$("div.item")` — `querySelector`, `$0` — елемент, виділений зараз в Elements. Це **Console Utilities API**: їх дає консоль, а не сторінка. Код сторінки (і Playwright, який виконує JavaScript як сторінка) їх не бачить:

```text
> typeof $$
  'undefined'
```

Тому в консолі пиши як хочеш, а в код, що виконується на сторінці, — `document.querySelectorAll`.

### `getAttribute` проти властивості { #attributes }

```text
> document.querySelector("a.newsline__item-title").getAttribute("href")
  '/ukr/news/2024/1234/'
> document.querySelector("a.newsline__item-title").href
  'file:///ukr/news/2024/1234/'
```

Фікстура відкрита з диска (`file://`), і в цьому видно різницю:

- `getAttribute("href")` — значення **як написано в розмітці**: `/ukr/news/2024/1234/`. Саме його дасть BeautifulSoup: `tag.get("href")`.
- властивість `.href` — адреса, **уже розв'язана** відносно адреси сторінки. Браузер доклеїв до неї `file://`. На сайті там була б повна адреса сайту.

Якщо в консолі ти бачиш повну адресу через `.href`, а в Python отримуєш відносну — це не помилка Python. Відносну адресу доповнюють самі: `urljoin(адреса_сторінки, href)` ([Парсинг HTML → відносні адреси](html_parsing.md#urls)).

Так само з атрибутом часу: `getAttribute("datetime")` дає `'2024-05-08T10:30:00'`, а в Python — `tag.get("datetime")`.

### `textContent` проти `innerText` { #text }

Текст елемента браузер віддає двома способами, і вони різні:

```text
> JSON.stringify(document.querySelector("div.item > a").textContent.slice(0, 75))
  '"\\n                            02:06\\n                            США хочуть п"'
> document.querySelector("div.item > a").textContent.length
  456
> JSON.stringify(document.querySelector("div.item > a").innerText)
  '"02:06 США хочуть підкупити кубинців безплатним інтернетом, - AP"'
> document.querySelector("div.item > a").innerText.length
  63
```

- **`textContent`** — увесь текст нащадків, як він є в розмітці: з переносами й відступами. 456 символів, з яких заголовок — менше сотні.
- **`innerText`** — текст **так, як його бачить людина на екрані**: браузер застосував CSS і склеїв пробіли. 63 символи.

`innerText` залежить від стилів. На демо-стрічці джерело новини має `text-transform: uppercase`, а ідентифікатор — `display: none`:

```text
> document.querySelector(".news-item__source").textContent
  'demo.local'
> document.querySelector(".news-item__source").innerText
  'DEMO.LOCAL'
> JSON.stringify(document.querySelector("li.news-item").textContent)
  '"07:05 Демо: синоптики обіцяють сніг у вихідніdemo.localid 101"'
> JSON.stringify(document.querySelector("li.news-item").innerText)
  '"07:05 Демо: синоптики обіцяють сніг у вихідніDEMO.LOCAL"'
```

`innerText` переписав `demo.local` великими літерами і викинув прихований `id 101`. У розмітці ні того, ні іншого немає: це робота CSS.

??? question "Подумай: у консолі `innerText` дав рівний заголовок «02:06 США хочуть…». Дмитро записав його як очікуваний результат тесту парсера. Що отримає BeautifulSoup?"
    BeautifulSoup не знає про CSS і не рахує, як текст виглядає на екрані. Його `get_text()` ближчий до `textContent`: увесь текст з переносами й відступами. Щоб отримати рівний рядок, у Python пишуть `get_text(" ", strip=True)` ([Парсинг HTML → get_text](html_parsing.md#get-text)).

    А якби на сайті був `text-transform: uppercase`, тест з рядком з `innerText` чекав би великих літер, яких у розмітці немає. Еталон для тестів беруть з розмітки (`textContent`, `getAttribute`), а не з екрана.

| Консоль браузера | BeautifulSoup | Що спільне |
|---|---|---|
| `document.querySelectorAll(css).length` | `len(soup.select(css))` | кількість збігів |
| `document.querySelector(css)` | `soup.select_one(css)` | перший збіг або «нічого» (`null` / `None`) |
| `el.getAttribute("href")` | `tag.get("href")` | атрибут як у розмітці |
| `el.href` | `urljoin(url_сторінки, tag.get("href"))` | повна адреса |
| `el.textContent` | `tag.get_text()` | весь текст з пробілами (майже: див. [крок 6](#python-check)) |
| `el.innerText` | немає відповідника | текст після CSS |
| `$$(css)`, `$(css)`, `$0` | немає | лише консоль DevTools |

## Крок 4. Network: які запити робить сторінка { #network }

Вкладку Network відкривають **до** завантаження сторінки: вона записує запити, лише поки відкрита. Відкрий DevTools → Network і онови сторінку (`F5`). Корисні перемикачі вгорі:

- **Preserve log** (Firefox: «Persist Logs») — не стирати список при переході на іншу сторінку;
- **Disable cache** — завантажувати все наново, як перший відвідувач (діє, поки DevTools відкриті);
- фільтри типів: **Doc** — сам HTML, **Fetch/XHR** — запити, які зробив JavaScript (у Firefox — HTML і XHR);
- **Throttling** («No throttling» → «Slow 4G» тощо) — повільна мережа.

### Список запитів { #requests }

Ось що записала б вкладка Network для демо-стрічки. Playwright підписався на кожну відповідь сторінки ([`02_network.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/02_network.py)):

```python
responses = []
page.on("response", responses.append)
page.goto(base)
page.wait_for_selector("li.news-item")
for r in responses:
    print(r.request.resource_type, r.url, r.status, r.headers.get("content-type"), r.headers.get("cache-control"))
```

```text
--- 1. Усі відповіді, які отримала сторінка
тип        шлях               статус Content-Type                     Cache-Control
document   /                  200    text/html                        no-cache
stylesheet /style.css         200    text/css                         
script     /app.js            200    text/javascript                  
fetch      /api/news.json     200    application/json                 max-age=60
```

Чотири рядки — та сама таблиця, що в Network: тип, адреса, статус, тип вмісту. Рядок `fetch /api/news.json` — відповідь на питання «звідки новини». Клікни на нього в DevTools: вкладка Preview покаже JSON деревом, Response — як текст, Headers — заголовки запиту й відповіді.

Порядок запитів у часі виглядає так:

```mermaid
sequenceDiagram
    participant B as Браузер
    participant S as Сервер 127.0.0.1:8765
    B->>S: GET / (document)
    S-->>B: 200 text/html, Set-Cookie, «Завантаження…»
    B->>S: GET /style.css (stylesheet)
    S-->>B: 200 text/css
    B->>S: GET /app.js (script)
    S-->>B: 200 text/javascript
    Note over B: app.js виконується
    B->>S: GET /api/news.json (fetch) + Cookie
    S-->>B: 200 application/json, 4 новини
    Note over B: app.js малює 4 li.news-item у DOM
```

Скрапер з HTTP-клієнтом робить лише перший запит. Браузер — усі чотири.

### Запит документа: заголовки { #document }

Клікни на перший рядок (`document`). У вкладці Headers видно все, що треба знати перед написанням скрапера:

- **Status Code** — `200`; а якщо `301`/`302`, то сторінка живе за іншою адресою ([Коди відповідей HTTP: список, значення і коли який](status_codes.md));
- **Content-Type** — тип і `charset`. Тут `text/html` без `charset`: саме це дало кракозябри в `resp.text` ([крок 2](#view-source));
- **Cache-Control**, `ETag`, `Last-Modified` — як часто сторінку має сенс завантажувати ([Скрапінг відповідально → кеш](scraping_responsibly.md#caching));
- **Set-Cookie** — сервер почав сесію;
- **Request Headers → User-Agent** — як назвався браузер;
- колонка **Size** — скільки байтів прийшло (стиснених) і скільки займає ресурс.

```text
--- 2. Документ: хто питав
User-Agent браузера: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) HeadlessChrome/160.0.8195.19 Safari/537.36
User-Agent requests: python-requests/2.34.2
Set-Cookie у відповіді: demo_session=dmytro-demo-123; Path=/; HttpOnly; SameSite=Lax
```

Браузер і requests назвались по-різному, і сервер це бачить. Тому сторінка, яку ти бачиш у браузері, і сторінка, яку отримав скрапер, можуть відрізнятися: деякі сайти віддають ботам іншу розмітку або `403`. Підставляти в скрапер рядок браузера — маскування; чесний `User-Agent` називає бота і дає контакт ([Скрапінг відповідально → `User-Agent`](scraping_responsibly.md#user-agent)).

### JSON, з якого сторінка малює себе { #json }

Фільтр **Fetch/XHR** залишає лише запити, які зробив JavaScript. Тут це `api/news.json`: у ньому вже є все, що потім з'явиться в DOM, — час, заголовок, адреса, машинний час. Його можна взяти HTTP-клієнтом без HTML і без селекторів (вивід `01_raw_vs_dom.py` у [кроці 2](#view-source): `items: 4`).

Але це **внутрішній** інтерфейс сайту. Ніхто не обіцяв, що він не зміниться завтра, і на нього поширюються ті самі правила, що на HTML: умови використання, темп запитів, чесний `User-Agent` ([Скрапінг відповідально](scraping_responsibly.md#javascript)).

### «Copy as cURL» і чому з нього треба прибрати сесію { #copy-as-curl }

Правий клік на запиті → Copy → **Copy as cURL** (у Firefox — Copy Value → Copy as cURL) копіює команду `curl`, яка повторює запит **з усіма заголовками браузера**. Зручно, щоб відтворити запит у терміналі. Небезпечно, бо в цих заголовках — твоя сесія.

Ось що потрапляє в таку команду для запиту JSON. Її зібрано із заголовків, які Chromium справді надіслав; рядок з кнопки DevTools виглядає подібно:

```text
--- 3. Запит JSON: що скопіює «Copy as cURL»
curl http://127.0.0.1:8765/api/news.json -H 'accept: */*' -H 'accept-encoding: gzip, deflate, br, zstd' -H 'connection: keep-alive' -H 'cookie: demo_session=dmytro-demo-123' -H 'host: 127.0.0.1:8765' -H 'referer: http://127.0.0.1:8765/' -H 'sec-ch-ua: "Chromium";v="160", "HeadlessChrome";v="160", "Not)A;Brand";v="99"' -H 'sec-ch-ua-mobile: ?0' -H 'sec-ch-ua-platform: "Linux"' -H 'sec-fetch-dest: empty' -H 'sec-fetch-mode: cors' -H 'sec-fetch-site: same-origin' -H 'user-agent: Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) HeadlessChrome/160.0.8195.19 Safari/537.36'
cookie у запиті JSON: demo_session=dmytro-demo-123
без сесії: curl http://127.0.0.1:8765/api/news.json -H 'accept: */*'
```

У команді є `cookie: demo_session=…`. На демо-сервері це вигадане значення. На справжньому сайті, де ти залогінений, там лежить токен сесії: з ним будь-хто діє від твого імені, поки сесія жива ([HTTP-запит → cookie](http_anatomy.md#cookies)).

??? question "Подумай: cookie має прапорець `HttpOnly`. Чому ж вона опинилась у команді `curl`?"
    `HttpOnly` ховає cookie від **JavaScript на сторінці**: `document.cookie` її не покаже, і чужий скрипт (XSS) її не прочитає. Але браузер усе одно додає її до кожного запиту на сайт: для цього cookie і існує. DevTools показує запити такими, якими вони пішли мережею, тож cookie видно і в Network, і в «Copy as cURL».

    `HttpOnly` захищає від скрипта, а не від того, хто сам скопіював запит і вставив його в код.

Правила для скопійованих запитів:

- перед тим як вставити команду в код, обговорення чи чат, прибери `Cookie`, `Authorization` та інші токени. Скраперу публічної стрічки вони не потрібні: якщо запит без них не працює, це вже не публічні дані;
- ніколи не коміть такі команди в репозиторій: історія git пам'ятає їх і після видалення файлу;
- якщо сесія таки потрапила назовні — вийди з облікового запису на сайті (сервер зазвичай анулює сесію) і зміни пароль, якщо там був токен входу;
- те саме стосується **HAR-файлів** (Network → «Save all as HAR»): це повний запис запитів, і в ньому можуть бути cookie й токени.

### Повільна мережа і вимкнений кеш { #throttling }

**Disable cache** і **Throttling** показують сторінку очима першого відвідувача на слабкому зв'язку. DevTools роблять це командами протоколу Chrome DevTools, і Playwright може надіслати ті самі команди:

```python
cdp = page2.context.new_cdp_session(page2)
cdp.send("Network.enable")
cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
cdp.send("Network.emulateNetworkConditions",
         {"offline": False, "latency": 400, "downloadThroughput": -1, "uploadThroughput": -1})
page2.goto(base, wait_until="domcontentloaded")
```

```text
--- 4. Повільна мережа і вимкнений кеш (те, що роблять Throttling і Disable cache)
після DOMContentLoaded: новин 0 | #feed: Завантаження…
після fetch: новин 4 | минуло ≈1651 мс
```

(Час залежить від машини.) Коли HTML уже розібрано, новин ще немає: користувач бачить «Завантаження…», поки не прийде JSON. Це той самий стан, у якому сторінку назавжди бачить скрапер без браузера. Повільна мережа — зручний спосіб побачити, що на сторінці з'являється пізніше за HTML.

## Крок 5. Зберегти фрагмент як фікстуру { #fixture }

Коли новину знайдено, Дмитро зберігає її розмітку у файл: на ньому працюватимуть тести, без сайту і без мережі ([крок 5: збережені сторінки](../tutorials/05_api_testing/html_fixtures.md)).

В Elements: правий клік на контейнері новини (`div.item`) → Copy → **Copy outerHTML** (у Firefox — Copy → Outer HTML). Буфер обміну отримує тег разом з усім вмістом. Його вставляють у файл і **одразу** дописують коментар: звідки фрагмент і де він лежав у дереві. Саме так з'явилась [`rbc_newsline_item.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/rbc_newsline_item.html): «розмітка скопійована з інспектора браузера», шлях у DOM — у коментарі, відступи — як в інспекторі. Обгортки `#app … div.nano-content` додано руками, щоб фрагмент мав ту саму вкладеність, що на сайті; одну з них при цьому пропущено, тому довгий шлях з коментаря на фікстурі нічого не знаходить ([крок 1](#copy-selector)).

Те саме автоматично на демо-стрічці ([`05_save_fixture.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/05_save_fixture.py)):

```python
outer_html = page.locator("#feed").evaluate("el => el.outerHTML")   # Copy outerHTML
OUT.write_text(
    "<!-- Фрагмент демо-стрічки: outerHTML елемента #feed після JavaScript.\n"
    f"     Шлях у DOM: body > ul#feed. Селектор новини: {SELECTOR} -->\n"
    + outer_html + "\n",
    encoding="utf-8",
)
soup = BeautifulSoup(OUT.read_text(encoding="utf-8"), "html.parser")
print("у браузері:", in_browser, "| у BeautifulSoup:", len(soup.select(SELECTOR)))
```

```text
збережено: fixtures/demo_feed.html (1529 байтів)
у браузері: 4 | у BeautifulSoup: 4
  2026-12-19T07:05:00+02:00 | 07:05 Демо: синоптики обіцяють сніг у вихідні | /news/101-snih.html
  2026-12-19T07:40:00+02:00 | 07:40 Демо: у місті оновили розклад приміських автобусів | /news/102-avtobusy.html
  2026-12-19T08:15:00+02:00 | 08:15 Демо: бібліотека подовжила години роботи взимку | /news/103-biblioteka.html
  2026-12-19T08:50:00+02:00 | 08:50 Демо: школярі зібрали обласний турнір із шахів | /news/104-shakhy.html
```

!!! warning "outerHTML з Elements — це DOM після JavaScript"
    Скопійоване з Elements — це дерево **зараз**, а не те, що прийшло мережею. Для rbc.ua це те саме: новини є в HTML з мережі. Для демо-стрічки — ні: у `fixtures/demo_feed.html` чотири новини, а скрапер з requests отримає «Завантаження…». Тест на такій фікстурі буде зеленим, а скрапер на сайті знайде нуль. Для сторінок, які малює JavaScript, фікстура — це те, що отримує твій код: збережений `resp.text` або JSON з Network.

??? question "Подумай: що записати в коментар фікстури, щоб через пів року зрозуміти, звідки вона?"
    Адресу сторінки, дату збереження і спосіб: «Copy outerHTML з Elements» чи «`resp.text` з requests» — бо це різні речі. Шлях у DOM і селектор, на який розраховує парсер. Якщо щось скорочено чи змінено руками (як обгортки в `rbc_newsline_item.html`), — теж записати. Без цього наступний, хто оновлюватиме фікстуру після редизайну сайту, не знатиме, що саме порівнювати.

## Крок 6. Перевірка в Python: той самий селектор, та сама кількість { #python-check }

Останній крок: переконатися, що селектор з консолі працює в BeautifulSoup на збереженому файлі так само. Ті самі файли, ті самі селектори ([`03_console.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/browser_devtools/03_console.py)):

```python
soup = BeautifulSoup((FIXTURES / "rbc_newsline_item.html").read_text(encoding="utf-8"), "html.parser")
link = soup.select_one("div.item > a")
print(len(soup.select("div.item > a[href]")))
print(soup.select_one("div.item span.time").get_text())
print(link.get("href"))
print(len(link.get_text()))
print(link.get_text(" ", strip=True))
```

```text
--- BeautifulSoup: ті самі селектори на тих самих файлах
len(soup.select("div.item > a[href]")): 1
soup.select_one("div.item span.time").get_text(): '02:06'
link.get("href"): 'https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html'
len(link.get_text()): 428
link.get_text(" ", strip=True): '02:06 США хочуть підкупити кубинців безплатним інтернетом, - AP'
len(demo.select("div.newsline__item")): 2
demo.select_one("time").get("datetime"): '2024-05-08T10:30:00'
demo.select_one("a.newsline__item-title").get("href"): '/ukr/news/2024/1234/'
```

| Що | Консоль Chromium | BeautifulSoup |
|---|---|---|
| `div.item > a[href]` у фікстурі rbc.ua | 1 | 1 |
| час | `'02:06'` | `'02:06'` |
| `href` | повна адреса rbc.ua | та сама |
| `div.newsline__item` у демо-фікстурі | 2 | 2 |
| `datetime` | `'2024-05-08T10:30:00'` | `'2024-05-08T10:30:00'` |
| довжина тексту посилання | `textContent`: 456 | `get_text()`: 428 |

Кількість, атрибути й час збіглися. Не збіглася лише довжина «сирого» тексту: 456 проти 428. Різниця — 28 пробілів відступу перед `<span class="time">`. Браузер тримає цей текстовий вузол як є, а BeautifulSoup з `html.parser` замінює вузол, який складається лише з пробілів і містить перенос рядка, одним `'\n'` (ти бачив цей `'\n'` у [Парсинг HTML → ходити деревом](html_parsing.md#navigation)). Тому порівнюють кількість елементів, атрибути й очищений текст (`get_text(" ", strip=True)`), а не довжину сирого тексту.

**Правило:** селектор готовий для парсера, коли консоль браузера і BeautifulSoup на збереженій фікстурі дають ту саму кількість елементів і ті самі атрибути. Після цього — тест на фікстурі ([крок 5: збережені сторінки](../tutorials/05_api_testing/html_fixtures.md)).

## Покроково: Дмитро дивиться на стрічку rbc.ua { #trace }

Усі шість кроків на фрагменті `rbc_newsline_item.html`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1. Elements: правий клік на заголовку"]
        direction LR
        A1["span.time '02:06'"] --> A2["шлях<br>div.item > a > span.time"]
    end
    subgraph S2["2. Ctrl+U, Ctrl+F: заголовок"]
        direction LR
        B1{"«США хочуть…»<br>є в HTML?"} -- так --> B2["BeautifulSoup<br>без браузера"]
    end
    subgraph S3["3. Console"]
        direction LR
        C1["querySelectorAll<br>div.item > a[href]"] --> C2["length: 1"]
    end
    subgraph S4["4. Network: document"]
        direction LR
        D1["200, text/html<br>charset=utf-8"] --> D2["cookie не потрібна<br>публічна стрічка"]
    end
    subgraph S5["5. Copy outerHTML"]
        direction LR
        E1["div.item"] --> E2["rbc_newsline_item.html<br>+ коментар зі шляхом"]
    end
    subgraph S6["6. BeautifulSoup на фікстурі"]
        direction LR
        F1["soup.select<br>div.item > a[href]"] --> F2["1, як у консолі"]
    end
    S1 --> S2 --> S3 --> S4 --> S5 --> S6

    class A1,C1,E1,F1 step
    class B1 decision
    class A2,C2,D1 warning
    class B2,D2,E2,F2 success
```

`charset=utf-8` у кроці 4 — заголовок справжньої сторінки rbc.ua ([Парсинг HTML → кодування](html_parsing.md#encoding)).

## Як обрати: що каже DevTools про майбутній скрапер { #choose }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"новина є<br>в Ctrl+U?"} -- так --> P1["HTTP-клієнт<br>+ BeautifulSoup"]
    Q1 -- ні --> Q2{"Network → Fetch/XHR:<br>є JSON з новинами?"}
    Q2 -- так --> P2["HTTP-клієнт до JSON<br>без cookie, з правилами сайту"]
    Q2 -- ні --> Q3{"дані в script<br>ld+json, __NEXT_DATA__?"}
    Q3 -- так --> P3["BeautifulSoup<br>+ json.loads"]
    Q3 -- ні --> P4["Playwright<br>браузер без вікна"]
    P1 --> R["селектор за класами<br>фікстура + тест"]

    class Q1,Q2,Q3 decision
    class P1,P2,R success
    class P3 step
    class P4 warning
```

Чи можна брати ці дані взагалі, як часто і чи немає RSS — [Скрапінг відповідально → як обрати](scraping_responsibly.md#choose).

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| селектор написано за деревом з Elements, а новини малює JavaScript | requests отримує «Завантаження…», `select` дає `[]` | спершу `Ctrl+U` + `Ctrl+F`; якщо новини там немає — JSON з Network |
| «Copy selector» з `nth-child` прямо в парсер | після нової новини — інша новина, після редизайну — нуль, без помилки | селектор за класами й атрибутами: `li.news-item > a.news-item__title` |
| довгий шлях від `#app` | зайвий чи пропущений `div` — і нуль | найкоротший селектор від контейнера новини |
| очікуваний текст у тесті взято з `innerText` | великі літери чи прихований текст від CSS, яких немає в розмітці | еталон з `textContent` / `getAttribute`; у Python `get_text(" ", strip=True)` |
| адресу з `el.href` вважають тим, що дасть Python | у Python відносна адреса | `getAttribute("href")` у консолі; у Python `urljoin` |
| `$$` чи `$0` у коді, що виконується на сторінці | `ReferenceError` / `undefined` | `document.querySelectorAll` |
| «Copy as cURL» з `Cookie` вставлено в код чи репозиторій | чужий отримує твою сесію; git пам'ятає її після видалення | прибрати `Cookie`, `Authorization`; публічним даним сесія не потрібна |
| фікстура — outerHTML з Elements для сторінки на JavaScript | тест зелений, скрапер на сайті знаходить нуль | фікстура — те, що отримує код: `resp.text` або JSON |
| фікстура без коментаря | через пів року невідомо, звідки вона і що оновлювати | адреса, дата, спосіб збереження, шлях і селектор у коментарі |
| `resp.text` без перевірки `charset` | кракозябри, хоча браузер показує все правильно | дивись `Content-Type` у Network; давай BeautifulSoup байти або задай кодування |
| Network відкрито після завантаження | порожній список запитів | відкрий Network, потім онови сторінку; Preserve log |

## Налагодження { #debugging }

- **Браузер показує новини, скрапер — нуль.** `Ctrl+U` + `Ctrl+F` по заголовку. Немає — Network → Fetch/XHR. Є — порівняй `User-Agent`: можливо, сайт віддав скраперу іншу сторінку; збережи `resp.text` у файл і відкрий його.
- **Селектор у консолі знаходить, BeautifulSoup — ні.** Ти перевіряв на DOM, а Python отримав HTML з мережі. Виконай той самий селектор на збереженому `resp.text`, а не на живій сторінці.
- **Кількість збігається, текст ні.** Подивись `textContent`, а не `innerText`; у Python — `get_text(" ", strip=True)`.
- **Не видно запиту JSON.** Онови сторінку з відкритою вкладкою Network; увімкни Preserve log, якщо сторінка перенаправляє; дані можуть приходити при прокрутці чи кліку «ще».
- **Кракозябри.** Network → запит документа → `Content-Type`. Немає `charset` — шукай `<meta charset>` у `Ctrl+U` і давай BeautifulSoup байти.
- **Сторінка в DevTools не така, як учора.** Вимкни розширення браузера (вони теж змінюють DOM) або відкрий сторінку у вікні інкогніто.

## Безпека { #security }

- **Cookie і токени зі скопійованих запитів.** «Copy as cURL», «Copy as fetch» і HAR-файли несуть твою сесію. Перед тим як ділитися, прибери `Cookie` і `Authorization`. Не коміть їх.
- **Не вставляй у консоль код, якого не розумієш.** Консоль виконує JavaScript від твого імені на відкритому сайті, разом з твоєю сесією. «Встав це в консоль, щоб отримати бонус» — класичне шахрайство (self-XSS). Chrome попереджає про це і просить спершу ввести `allow pasting`.
- **HTML і JSON з чужого сайту — недовірені дані**, навіть якщо в DevTools усе виглядає охайно. Межа довіри — модель після парсера ([Парсинг HTML → межа довіри](html_parsing.md#trust-boundary)).

## У News Hub { #news-hub }

| Де | Що з цієї сторінки |
|---|---|
| [`tests/fixtures/rbc_newsline_item.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/rbc_newsline_item.html) | фрагмент, скопійований з інспектора, зі шляхом у коментарі |
| `parser.py`: `parse_rbc_news` | новини rbc.ua є в HTML з мережі, тож парсер працює на BeautifulSoup без браузера ([Крок 1 → Парсер](../tutorials/01_fastapi_basics/parser.md)) |
| `scraper.py`: `HEADERS` | бот називає себе сам, а не копіює `User-Agent` браузера ([Скрапінг відповідально](scraping_responsibly.md#user-agent)) |
| [`examples/browser_devtools/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/browser_devtools) | демо-стрічка на JavaScript: три погляди, Network, консоль, фікстура, тест без мережі |

## Підсумок { #summary }

1. **Одна адреса — три погляди:** HTML з мережі (`Ctrl+U`), DOM після JavaScript (Elements), запити сторінки (Network). Скрапер з HTTP-клієнтом бачить лише перший.
2. **Elements показує, що це і де.** Селектор у парсер пишуть за класами й атрибутами; «Copy selector» з `nth-child` — лише підказка.
3. **`Ctrl+U` + `Ctrl+F` за хвилину кажуть**, чи вистачить BeautifulSoup.
4. **Консоль перевіряє селектор:** `querySelectorAll(...).length` = `len(soup.select(...))`. `getAttribute` і `textContent` — як у розмітці; `.href` і `innerText` — після браузера.
5. **Network показує статус, `charset`, `User-Agent`, кеш і JSON**, з якого сторінка малює себе. «Copy as cURL» несе твою сесію — прибери її.
6. **Фікстура — копія того, що отримує код,** з коментарем: звідки, коли, як.
7. **Готово, коли консоль і BeautifulSoup на фікстурі дають те саме.**

## Перевір себе { #questions }

1. Які три різні речі можна побачити під однією адресою і де кожну з них у браузері?
2. Як за хвилину перевірити, чи знайде BeautifulSoup новину, яку ти бачиш на екрані?
3. Чому `body > ul > li:nth-child(2) > a` гірший за `li.news-item > a.news-item__title`, якщо обидва сьогодні знаходять потрібну новину?
4. Консоль: `el.href` дає `https://site/ukr/news/1/`, а BeautifulSoup — `/ukr/news/1/`. Хто помиляється?
5. Чим `textContent` відрізняється від `innerText`? Який з них ближчий до `get_text()` і чому еталон тесту беруть з нього?
6. Що треба зробити з командою з «Copy as cURL», перш ніж вставити її в код? Чому `HttpOnly` тут не допомагає?
7. Ти зберіг outerHTML з Elements як фікстуру, тест зелений, а на сайті скрапер знаходить нуль. Що сталося?

??? success "Відповіді"

    1. HTML з мережі — `Ctrl+U` або `view-source:`; DOM після JavaScript — F12 → Elements (Inspector); запити сторінки — F12 → Network.
    2. Відкрити `Ctrl+U` і шукати текст заголовка через `Ctrl+F`. Є — BeautifulSoup знайде; немає — новину домальовує JavaScript, шукай JSON у Network → Fetch/XHR.
    3. Позиційний селектор залежить від порядку й вкладеності: нова новина згори — і він вказує на іншу, обгортка `<main>` — і на ніщо (вивід `04_selectors.py`). Змістовний тримається на класах, які означають «пункт новини» і «заголовок».
    4. Ніхто. `.href` — адреса, розв'язана браузером відносно сторінки; BeautifulSoup віддає атрибут як у розмітці, як `getAttribute("href")`. У Python доповнюють `urljoin`.
    5. `textContent` — увесь текст розмітки з пробілами; `innerText` — текст після CSS, як на екрані (великі літери від `text-transform`, без прихованих елементів). `get_text()` ближчий до `textContent`, бо BeautifulSoup не знає CSS; тому еталон з `innerText` може не збігтися з тим, що бачить парсер.
    6. Прибрати `Cookie`, `Authorization` і інші токени і не комітити. `HttpOnly` ховає cookie від JavaScript сторінки, але браузер додає її до кожного запиту, і DevTools показують запити такими, якими вони пішли мережею.
    7. Елементи на сторінці малює JavaScript: Elements показав DOM після скриптів, а скрапер отримує HTML з мережі без новин. Фікстура для такої сторінки — збережений `resp.text` або JSON, а скрапер — до JSON.

## Помилки та проблеми { #pitfalls }

**Довгий шлях з коментаря фікстури як селектор.** У коментарі `rbc_newsline_item.html` записано шлях з інспектора: `#app > div > div.left-col > …`. Обгортки у фікстурі скорочено, і цей шлях на ній дає `0`, а `div.item > a[href]` — `1`. Шлях у коментарі — довідка «де це лежало», а не селектор для коду.

**Сирий текст різної довжини.** На тому самому фрагменті `textContent` має 456 символів, а `get_text()` — 428: BeautifulSoup з `html.parser` згортає вузол з одних пробілів і переносу в `'\n'`. Порівнюй кількість елементів, атрибути й очищений текст, а не довжину.

**Кракозябри лише в Python.** Демо-сервер (як і `python -m http.server`) віддає `Content-Type: text/html` без `charset`. Браузер бере кодування з `<meta charset>`, а `requests` для `text/*` — ISO-8859-1. Рішення — дати BeautifulSoup байти (`resp.content`) або задати кодування явно.

## Що далі { #next }

Ти знаєш, де лежить новина, чи є вона в HTML і який селектор її знаходить. Тепер — як ходити цим деревом у Python: парсери, `find` і `select`, текст, атрибути, відносні адреси й запасна стратегія на випадок нової верстки — [Парсинг сайту на Python: BeautifulSoup з прикладами](html_parsing.md).

**Джерела:** MDN — [What are browser developer tools?](https://developer.mozilla.org/en-US/docs/Learn_web_development/Howto/Tools_and_setup/What_are_browser_developer_tools), [`Document.querySelectorAll()`](https://developer.mozilla.org/en-US/docs/Web/API/Document/querySelectorAll), [`Node.textContent`](https://developer.mozilla.org/en-US/docs/Web/API/Node/textContent) (розділ «Differences from innerText»), [`HTMLElement.innerText`](https://developer.mozilla.org/en-US/docs/Web/API/HTMLElement/innerText), [`Element.getAttribute()`](https://developer.mozilla.org/en-US/docs/Web/API/Element/getAttribute), [`HTMLAnchorElement.href`](https://developer.mozilla.org/en-US/docs/Web/API/HTMLAnchorElement/href), [`Set-Cookie`](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie); Chrome DevTools — [View and change the DOM](https://developer.chrome.com/docs/devtools/dom), [Console Utilities API reference](https://developer.chrome.com/docs/devtools/console/utilities), [Inspect network activity](https://developer.chrome.com/docs/devtools/network), [Network features reference](https://developer.chrome.com/docs/devtools/network/reference), [Disable JavaScript](https://developer.chrome.com/docs/devtools/javascript/disable); Firefox DevTools — [Page Inspector](https://firefox-source-docs.mozilla.org/devtools-user/page_inspector/), [Web Console Helpers](https://firefox-source-docs.mozilla.org/devtools-user/web_console/helpers/), [Network Monitor](https://firefox-source-docs.mozilla.org/devtools-user/network_monitor/); [Playwright for Python](https://playwright.dev/python/) (Network events, `CDPSession`); [Requests — Response Content (encoding)](https://requests.readthedocs.io/en/latest/user/quickstart/#response-content); [Beautiful Soup Documentation](https://www.crummy.com/software/BeautifulSoup/bs4/doc/).

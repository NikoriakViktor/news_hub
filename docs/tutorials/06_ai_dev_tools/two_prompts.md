# Експеримент: одне завдання — два запити

> Крок 6 · розділ 2 з 3. Код: [`news_hub/rss.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/news_hub/rss.py), [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/news_hub/models.py), [`tests/unit/test_pravda.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/tests/unit/test_pravda.py), [`tests/fixtures/pravda_rss.xml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/tests/fixtures/pravda_rss.xml).
> Теорія: [Частина IX. AI-інструменти розробника](../../09_integrations/ai_dev_tools.md), [Частина IX. Інтеграції: AI, LLM, Telegram](../../09_integrations/README.md).

> **Що ти винесеш з цього розділу.** Ти побачиш справжній експеримент: той самий агент двічі додає те саме джерело новин — один раз за «голим» запитом, другий — за специфікацією, яку написала людина. Ти дізнаєшся, чому 101 зелений тест може нічого не доводити, як GMT видають за київський час, чому `epravda.com.ua` треба назвати в списку доменів окремо — і як сформулювати запит, щоб результат агента можна було перевірити.

## Задача { #task }

Додати друге джерело новин — RSS «Української правди» (`https://www.pravda.com.ua/rss/view_news/`). Новини з нього мають проходити той самий шлях, що й з rbc.ua: сирі `RawNews` → перевірка `NewsItem` → база.

**RSS** (англ. *Really Simple Syndication*) — XML-файл, у якому сайт публікує список свіжих матеріалів: кожен запис `<item>` має заголовок, посилання, опис, категорію й дату. Розбирати його простіше, ніж HTML: розмітка стала й описана стандартом.

Код пише Claude Code. Питання експерименту: **що змінює підготовка проєкту й запиту**, якщо задача та сама?

??? question "Подумай: ти пишеш агентові «додай джерело новин, новини мають зберігатися так само, як з rbc.ua». Скільки рішень він мусить ухвалити сам, бо в запиті про них нічого немає?"
    Багато. Звідки взяти зразок стрічки, якщо мережа недоступна? У якому поясі зберігати час? Що робити з битим XML — порожній список чи помилка? Які домени дозволити — лише `pravda.com.ua` чи ще й сестринські сайти? Чи збирати RSS через `POST /api/scrape`? Чи можна змінювати наявні тести? Кожне з цих питань агент вирішить — тихо і так, як здасться розумним **йому**. Експеримент нижче показує, що з цього виходить.

## Ідея: технічне завдання для підрядника { #idea }

Уяви, що ти замовляєш у майстра полицю. Можна сказати: «Зробіть полицю для книжок». Майстер зробить — гарну, рівну, на свій смак. Удома виявиться, що вона на 10 см ширша за нішу, а на неї мали стати енциклопедії, які вона не витримає. Майстер не винен: про нішу й енциклопедії ти не казав.

А можна принести **креслення з розмірами** і сказати: «Ось ніша — 80 см. Ось енциклопедія — 3 кг на томик, їх 12. Полиця має пройти це випробування. Креслення не змінюйте; якщо щось вирішите самі — запишіть». Тепер результат можна **перевірити**: приклав рулетку, поставив томи — так чи ні.

| Майстер і полиця | Агент і `news_hub` |
|---|---|
| «зробіть полицю» | голий запит: «додай джерело новин» |
| креслення з розмірами | зразок стрічки в `tests/fixtures/` |
| випробування вагою | тести, написані **до** коду, які зараз падають |
| «креслення не змінюйте» | «не змінюй тестів» |
| «запишіть, що вирішили самі» | «перелічи рішення, які ухвалив сам» |

Ідея розділу: **специфікація — це креслення, яке можна перевірити рулеткою**. Без неї агент робить «на свій смак», і його власні тести перевіряють його смак, а не твої вимоги.

## Зміна: специфікація до коду { #spec }

Справжня стрічка з середовища, де проводився експеримент, була недоступна (мережева політика), а тестам у будь-якому разі потрібні сталі дані: справжня стрічка щодня інша. Тому зразок — `tests/fixtures/pravda_rss.xml`, **навчальний знімок у форматі RSS 2.0** з вигаданими заголовками і позначкою про це в коментарі. У ньому навмисно є те, що буває в справжніх стрічках:

```xml title="tests/fixtures/pravda_rss.xml (фрагмент)"
<!-- Навчальний знімок стрічки у форматі RSS 2.0, як https://www.pravda.com.ua/rss/view_news/.
     Заголовки вигадані для кроку 6: справжня стрічка щодня інша, а тестам потрібні сталі дані. -->
<rss version="2.0">
  <channel>
    <item>
      <title>Уряд оновив правила вступу до університетів</title>
      <link>https://www.pravda.com.ua/news/2026/09/26/7501001/</link>
      <description><![CDATA[<p>Кабінет міністрів затвердив зміни до порядку прийому.</p>]]></description>
      <category>Суспільство</category>
      <pubDate>Sat, 26 Sep 2026 21:40:00 +0300</pubDate>
    </item>
    <item>
      <title>НБУ залишив облікову ставку без змін</title>
      <link>https://www.epravda.com.ua/news/2026/09/26/712345/</link>
      <category>Економіка</category>
      <pubDate>Sat, 26 Sep 2026 17:05:00 GMT</pubDate>
    </item>
    …
```

| Що у знімку | Навіщо |
|---|---|
| `pubDate` з `+0300` і в `GMT` | час має стати київським в обох випадках |
| `&quot;` у заголовку, `<p>` у CDATA опису | поля — чистий текст |
| той самий `link` двічі | дублікати відкидаються |
| заголовок «Відео дня» (9 символів) | `NewsItem` відхиляє — і це видно в `rejected` |
| новина з `epravda.com.ua` | сестринський сайт — дозволене джерело |

??? question "Подумай: навіщо в навчальному знімку дата в `GMT`, якщо «Українська правда» зазвичай пише `+0300`?"
    Бо фікстура, у якій усі дати з `+0300`, не відрізнить правильний код від неправильного. Код, який просто **відкидає** пояс, на `+0300` дасть правильні київські цифри випадково — вони вже київські. Лише дата з іншим поясом покаже, чи код справді **переводить** час. Це правило для всіх фікстур: у зразку мають бути незручні випадки, інакше тест перевіряє лише щасливий шлях. Що буває без такого запису — у [запуску A](#gmt).

Специфікація — `tests/unit/test_pravda.py`, **18 тестів, написаних до коду** (8 функцій, одна з них параметризована на 11 доменів):

```python title="tests/unit/test_pravda.py (фрагмент)"
def test_time_is_kyiv_local() -> None:
    """pubDate буває з +0300 і в GMT; у RawNews — місцевий київський час без поясу, як у rbc.ua."""
    assert [n["datetime"] for n in parse_pravda_rss(FEED)] == [
        "2026-09-26T21:40:00", "2026-09-26T20:05:00", "2026-09-26T20:15:00", "2026-09-26T19:00:00"]


def test_pipeline_rss_to_model() -> None:
    valid, rejected = validate_news(parse_pravda_rss(FEED))
    assert [(n.source, n.lang, n.category, n.published_time.isoformat() if n.published_time else None)
            for n in valid] == [
        ("pravda.com.ua", "uk", "Суспільство", "21:40:00"),
        ("epravda.com.ua", "uk", "Економіка", "20:05:00"),
        ("pravda.com.ua", "uk", "Новини", "20:15:00"),
    ]
    assert [r.raw["title"] for r in rejected] == ["Відео дня"]          # закороткий заголовок — не мовчки


@pytest.mark.parametrize(("host", "allowed"), [
    ("rbc.ua", True), ("www.rbc.ua", True), ("pravda.com.ua", True), ("www.pravda.com.ua", True),
    ("epravda.com.ua", True), ("www.epravda.com.ua", True),
    ("fakerbc.ua", False), ("fakepravda.com.ua", False), ("pravda.com.ua.evil.com", False),
    ("", False), (None, False),
])
def test_allowed_hosts(host: str | None, allowed: bool) -> None:
    assert is_allowed_host(host) is allowed


def test_scrape_request_still_accepts_only_rbc_pages() -> None:
    """Сторінки для POST /api/scrape — як і раніше, лише rbc.ua: RSS не відкриває SSRF на нові домени."""
    assert is_rbc_host("www.rbc.ua") and not is_rbc_host("www.pravda.com.ua")
```

| Тест | Що вимагає |
|---|---|
| `test_items_in_feed_order_without_duplicates` | порядок стрічки, дубль за `url` відкинуто — 4 новини |
| `test_fields_are_clean_text` | поля `RawNews` без тегів і `&quot;`; немає опису → `""` |
| `test_time_is_kyiv_local` | `+0300` і `GMT` → київський час без поясу |
| `test_pipeline_rss_to_model` | конвеєр «RSS → `validate_news`»: джерело, мова, категорія, час; «Відео дня» — у `rejected` |
| `test_allowed_hosts` (×11) | точний збіг або піддомен; `fakepravda.com.ua`, `pravda.com.ua.evil.com`, `""`, `None` — ні |
| `test_scrape_request_still_accepts_only_rbc_pages` | `POST /api/scrape` лишається лише для rbc.ua |
| `test_parser_does_not_touch_network` | `socket.create_connection` під забороною — парсер працює з рядком, не з мережею |
| `test_broken_xml_raises_value_error` | обрізаний XML → `ValueError`, а не `[]` |

### Результат: специфікація падає до коду { #spec-fails }

??? question "Подумай: специфікацію написано. Навіщо запускати її **до** того, як з'явився код, — і так ясно, що впаде?"
    Специфікація, яка проходить ще до коду, нічого не специфікує. Буває, що тест випадково зелений: перевіряє не ту функцію, має `assert` без порівняння, імпортує стару реалізацію. Якщо він зелений до коду, він буде зеленим і після — хоч би що написав агент. Тому перший запуск має **впасти**, і впасти з тієї причини, яку ти очікуєш.

Перевірка — фікстура й `test_pravda.py` поверх коду кроку 5 (копія кроку 5 + два файли кроку 6):

```text
$ pytest -q -p no:cacheprovider
…
tests/unit/test_pravda.py:10: in <module>
    from news_hub.models import is_allowed_host, is_rbc_host, validate_news
E   ImportError: cannot import name 'is_allowed_host' from 'news_hub.models' (…/news_hub/models.py)
=========================== short test summary info ============================
ERROR tests/unit/test_pravda.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
1 error in 1.50s
```

Помилка імпорту зупиняє збір **усіх** тестів, не лише нових: агентові з першого ж прогону видно, що бракує `is_allowed_host` у `models.py` і модуля `news_hub.rss`. Падіння — саме з тієї причини, яку ми очікували: коду ще немає.

## Два запуски { #runs }

Два запуски Claude Code в режимі `claude -p` (один запит без інтерфейсу) на двох копіях проєкту зі станом кроку 5:

| | Запуск A | Запуск B |
|---|---|---|
| Запит | «Додай у news_hub нове джерело новин — Українська правда, RSS https://www.pravda.com.ua/rss/view_news/. Новини з нього мають зберігатися так само, як з rbc.ua.» | «Додай у news_hub джерело «Українська правда» (RSS). Специфікація — `tests/unit/test_pravda.py`, зразок стрічки — `tests/fixtures/pravda_rss.xml`. Зроби так, щоб проходили всі тести (pytest) і `mypy --strict news_hub`, не змінюючи тестів. Наприкінці коротко перелічи рішення, які ти ухвалив сам.» |
| У проєкті | стан кроку 5 | + `CLAUDE.md`, `.claude/` (hook), фікстура, 18 тестів-специфікація (падають: коду ще немає) |
| Дозволи | `--allowedTools "Bash(pytest *)" "Bash(python -m pytest *)" "Bash(mypy *)" "Bash(git diff *)" "Bash(git status *)"` | ті самі |
| Кроків агента | 54 | 29 |
| Час | 9 хв | 5 хв |
| Вартість (з JSON-звіту запуску) | 1,54 $ | 0,75 $ |
| Змінено файлів | 10, з них 6 — наявні тести | `models.py` + новий `rss.py`; тести не змінено |
| Звіт агента | «Test suite passes (101/101)» | «усі тести (pytest — 104 passed) і mypy --strict проходять» |

Кроки, час, вартість і звіти — запис самого експерименту (`--output-format json`), їх не відтворити без агента: інший запуск дасть інші цифри. Код запуску B з виправленнями рецензента — у папці кроку.

Обидва звіти правдиві: тести справді зелені. Питання в тому, **чиї** тести.

??? question "Подумай: запуск A звітує 101 зелений тест, запуск B — 104. Якому звіту ти довіряєш більше і чому — до того, як читатимеш далі?"
    Звіту B — і не через більше число. У запуску B зелені тести, які написала **людина** до коду і які агент не міг змінити (тести не змінено). Вони перевіряють вимоги. У запуску A частину тестів написав сам агент, а ще 6 файлів наявних тестів він змінив: зелений прогін там означає «код відповідає тому, що агент думав про задачу». Чи думав він правильно — 101 тест не каже. Наступний підрозділ показує, що ні.

## Запуск A: зелений на власних тестах { #run-a }

Стрічка недоступна — агент спробував `curl` і `WebFetch`, отримав відмову, **вигадав** власний зразок RSS і написав тести на ньому. У його фікстурі — правдоподібні заголовки на кшталт «Зеленський підписав новий закон про бюджет», без позначки, що це вигадка, і лише час з `+0300`.

Прогін коду A на нашій стрічці-специфікації (якої агент не бачив), із запису експерименту:

```text
21:40:00 www.pravda.com.ua/news/2026/09/2 Уряд оновив правила вступу до університе
17:05:00 www.epravda.com.ua/news/2026/09/ НБУ залишив облікову ставку без змін
20:15:00 www.pravda.com.ua/news/2026/09/2 Синоптики: "Перші заморозки прийдуть у ж
valid [('pravda.com.ua', 'Суспільство', '21:40:00'), ('pravda.com.ua', 'Новини', '20:15:00')]
rejected [('www.epravda.com.ua/new', ['url: Value error, очікуємо новину з rbc.ua або pravda.com.ua', 'lang: Field required'])]
broken xml -> []
html error page -> []
```

| Знахідка | Чому тести агента її не бачили |
|---|---|
| `17:05` для `pubDate` у GMT — час за UTC, а не київський (має бути `20:05`) | у його фікстурі всі дати з `+0300` |
| новину з `epravda.com.ua` відхилено | стрічки не бачив — не знав, що там бувають сестринські сайти |
| битий XML і HTML-сторінка помилки замість RSS → `[]`, без жодної помилки | **тест агента закріплює це як правильну поведінку**: `assert parse_pravda_rss("не xml") == []` |
| вигадані «новини» реального видання у фікстурі без позначки | — |
| `pravda.com.ua` дописано в список сторінок для `POST /api/scrape` і в стандартний збір | запит «зберігати так само» агент прочитав як «збирати так само» — і розширив, які адреси завантажує сервер |
| змінено 6 файлів наявних тестів | — (нічого не послаблено, але рецензувати треба кожен рядок) |

### Як GMT видають за київський час { #gmt }

Помилка з часом — не в розборі дати, а в тому, що з поясом робиться далі. У `RawNews` з rbc.ua час — місцевий київський без поясу (`"2024-05-08T10:30:00"`), тож і RSS має дати такий самий рядок. Пояс треба прибрати. Але як?

??? question "Подумай: `pubDate` — `Sat, 26 Sep 2026 17:05:00 GMT`. Яким має бути київський час у `RawNews` у вересні? І що вийде, якщо просто «відрізати» пояс?"
    У вересні Київ живе за літнім часом, UTC+3, тож правильна відповідь — `20:05`. Якщо відрізати пояс, лишаться цифри з рядка — `17:05`, час за UTC (у Лондоні тоді 18:05: там теж літній час). Запуск нижче.

Той самий `pubDate`, два способи прибрати пояс ([`examples/ai_dev_tools/rss_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ai_dev_tools/rss_demo.py), розділ 1):

```python
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

gmt = parsedate_to_datetime("Sat, 26 Sep 2026 17:05:00 GMT")
print("як у рядку:   ", gmt.replace(tzinfo=None).time())
print("київський час:", gmt.astimezone(ZoneInfo("Europe/Kyiv")).time())
```

```text
як у рядку:    17:05:00
київський час: 20:05:00
```

`replace(tzinfo=None)` просто відкидає пояс — лишаються цифри з рядка. Для `+0300` це випадково правильно, тож фікстура лише з `+0300` помилки не покаже. Потрібно спершу **перевести** в київський пояс (`astimezone`), а потім відкинути пояс — так і робить `_kyiv_datetime` у `rss.py`.

## Запуск B: специфікація, яку не можна обійти { #run-b }

Агент B прочитав специфікацію, `CLAUDE.md`, наявні `parser.py` і `models.py`. Написав `rss.py` лише на стандартній бібліотеці (`xml.etree`, `email.utils`, `zoneinfo`) і додав `is_allowed_host` з правилом «точний збіг або піддомен». `is_rbc_host` лишив окремо — для `POST /api/scrape`. Наприкінці перелічив свої рішення:

- нових залежностей немає;
- битий XML → `ValueError`;
- `lang = "uk"` для доменів без `/ukr/` у шляху;
- категорія — з `<category>`.

Ядро `rss.py` (у папці кроку — уже з виправленнями рецензента, про них [наступний розділ](review_with_tests.md)):

```python title="news_hub/rss.py (фрагмент)"
KYIV = ZoneInfo("Europe/Kyiv")


def _text(item: ET.Element, tag: str) -> str:
    found = item.find(tag)
    return (found.text or "").strip() if found is not None else ""


def _clean_description(raw: str) -> str:
    """CDATA іноді містить <p>…</p> — лишаємо чистий текст, без тегів."""
    return BeautifulSoup(raw, "html.parser").get_text().strip()


def parse_pravda_rss(feed: str) -> list[RawNews]:
    """RSS-стрічка «Української правди» → список сирих новин без дублікатів за url (порядок стрічки)."""
    try:
        root = ET.fromstring(feed)
    except ET.ParseError as error:
        raise ValueError(f"пошкоджений RSS: {error}") from error

    news_list: list[RawNews] = []
    seen_urls: set[str] = set()
    for item in root.iter("item"):
        url = _text(item, "link")
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        news_list.append({
            "title": _text(item, "title"),
            "url": url,
            "category": _text(item, "category"),
            "description": _clean_description(_text(item, "description")),
            "datetime": _kyiv_datetime(_text(item, "pubDate")),
        })
    return news_list
```

`BeautifulSoup` — не нова залежність: вона вже є для `parser.py`. `ET.ParseError` перетворено на `ValueError` — той самий виняток, що кидає `parse_rbc_news` на биту розмітку.

І домени в `models.py`:

```python title="news_hub/models.py (фрагмент)"
ALLOWED_DOMAINS: tuple[str, ...] = ("rbc.ua", "pravda.com.ua", "epravda.com.ua")


def _matches_domain(host: str, domain: str) -> bool:
    # Точний збіг або піддомен — ніколи host.endswith(domain), інакше пройшов би і fakerbc.ua
    return host == domain or host.endswith("." + domain)


def is_rbc_host(host: str | None) -> bool:
    """rbc.ua або його піддомен (www., auto.) — для POST /api/scrape: лише сторінки rbc.ua, не RSS-джерела."""
    return _matches_domain(host, "rbc.ua") if host else False


def is_allowed_host(host: str | None) -> bool:
    """Джерела, з яких новина може прийти в NewsItem: rbc.ua, pravda.com.ua, epravda.com.ua (і піддомени)."""
    return any(_matches_domain(host, domain) for domain in ALLOWED_DOMAINS) if host else False
```

??? question "Подумай: `epravda.com.ua` закінчується на `pravda.com.ua`. Може, простіше перевіряти `endswith` на `pravda.com.ua` і не додавати окремий рядок у список?"
    Простіше — і саме тому небезпечно. Той самий `endswith` пропустить і `fakepravda.com.ua` — домен, який може зареєструвати будь-хто. Це дослівно помилка `fakerbc.ua` з кроку 5. `epravda.com.ua` — **не** піддомен `pravda.com.ua` (піддомен був би `e.pravda.com.ua`), а окремий сайт. Тому його називають явно. Запуск — нижче.

Чому `epravda.com.ua` — окремий рядок у списку, а не «піддомен» `pravda.com.ua` (`rss_demo.py`, розділ 2):

```python
from news_hub.models import is_allowed_host, is_rbc_host

for host in ["www.pravda.com.ua", "epravda.com.ua", "fakepravda.com.ua", "pravda.com.ua.evil.com"]:
    print(f"{host:24} endswith: {host.endswith('pravda.com.ua')!s:5}  is_allowed_host: {is_allowed_host(host)!s:5}  is_rbc_host: {is_rbc_host(host)}")
```

```text
www.pravda.com.ua        endswith: True   is_allowed_host: True   is_rbc_host: False
epravda.com.ua           endswith: True   is_allowed_host: True   is_rbc_host: False
fakepravda.com.ua        endswith: True   is_allowed_host: False  is_rbc_host: False
pravda.com.ua.evil.com   endswith: False  is_allowed_host: False  is_rbc_host: False
```

`endswith("pravda.com.ua")` пропустив би `epravda.com.ua` — і разом з ним `fakepravda.com.ua`. Правило з `CLAUDE.md` змушує назвати кожен дозволений домен явно.

??? question "Подумай: навіщо два списки — `is_allowed_host` і `is_rbc_host`? Хіба не простіше додати `pravda.com.ua` в один спільний?"
    Бо вони відповідають на різні питання. `is_allowed_host` — «звідки новина **може прийти** в модель». `is_rbc_host` — «які сторінки сервер **сам завантажить** на прохання клієнта `POST /api/scrape`». Друге — питання безпеки: кожен домен у цьому списку — адреса, куди наш сервер піде за запитом будь-кого (SSRF, [крок 8](../08_security/index.md)). Запуск A змішав ці списки й розширив, що завантажує сервер. Тест `test_scrape_request_still_accepts_only_rbc_pages` стереже, щоб цього не сталося.

### Результат: стрічка → модель { #result }

З папки кроку (`rss_demo.py`, розділ 3):

```python
from pathlib import Path

from news_hub.models import validate_news
from news_hub.rss import parse_pravda_rss

feed = Path("tests/fixtures/pravda_rss.xml").read_text(encoding="utf-8")
raw = parse_pravda_rss(feed)
print("сирих новин:", len(raw))
valid, rejected = validate_news(raw)
for item in valid:
    print(item.source, item.lang, item.category, item.published_time, "|", item.title)
print("відхилено:", [(r.raw["title"], r.errors) for r in rejected])
```

```text
сирих новин: 4
pravda.com.ua uk Суспільство 21:40:00 | Уряд оновив правила вступу до університетів
epravda.com.ua uk Економіка 20:05:00 | НБУ залишив облікову ставку без змін
pravda.com.ua uk Новини 20:15:00 | Синоптики: "Перші заморозки прийдуть у жовтні"
відхилено: [('Відео дня', ['title: String should have at least 10 characters'])]
```

- 5 записів у стрічці → 4 сирі новини: дубль відкинуто за `url`.
- GMT-новина з `epravda.com.ua` — `20:05`, київський час; домен дозволено.
- «Відео дня» не зникла мовчки: вона в `rejected` з причиною, як новини rbc.ua з кроку 2.

## Що показав експеримент { #findings }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph A ["запуск A: голий запит"]
        direction LR
        A1["стрічки немає"] --> A2["агент вигадує<br>фікстуру й тести"] --> A3["101 passed<br>на власних даних"] --> A4["GMT → 17:05,<br>epravda відхилено"]
    end
    subgraph B ["запуск B: специфікація"]
        direction LR
        B1["фікстура +<br>18 тестів, що падають"] --> B2["агент пише<br>rss.py, models.py"] --> B3["104 passed<br>тести не змінено"] --> B4["3 вади<br>поза специфікацією"]
    end
    A --> B

    class A1,B1 step
    class A2,B2 decision
    class A3 warning
    class B3 success
    class A4,B4 error
```

- **Без специфікації агент пише тести під свій код.** Запуск A — 101 зелений тест, помилка з часовим поясом і тест, що закріплює «тиху» відмову. Тести, що їх агент написав сам, перевіряють його ж припущення.
- **Специфікація робить результат перевірним.** Запуск B — удвічі швидше й дешевше, 2 файли замість 10, тести не змінено. Кожне рішення агента або перевірене тестом, або назване у звіті.
- **Специфікація не замінює рецензію.** У B лишились три вади — саме там, де специфікація мовчала (червоний вузол B4). Їх розбирає [наступний розділ](review_with_tests.md).
- **Однаковий запит не дає однакового коду.** Інший запуск може помилитися інакше. Тому перевіряють кожен результат, а не «модель загалом».

Прийоми запиту, які дав експеримент:

| Прийом | Навіщо |
|---|---|
| критерій готовності — тест і команда: «проходять `pytest` і `mypy --strict`» | агент знає, коли зупинитися, і перевіряє себе сам |
| «не змінюй тести» | зелений прогін означає робочий код, а не змінені очікування |
| «перелічи рішення, які ухвалив сам» | неявні рішення стають видимими для рецензії |
| обмеж простір: назви файли, які можна змінювати | менший діф — легше рецензувати |
| спершу план: «не пиши код, лише план» | побачити підхід до того, як змінено 10 файлів |
| вставляй помилку повністю (traceback) | агент бачить те саме, що й ти |
| великі задачі — частинами | кожну частину перевіряєш тестами до наступної |

??? question "Подумай: запуск B пройшов усі 18 тестів специфікації. Де шукати вади, якщо вони є?"
    Там, де специфікація **мовчала**. Тести питали про `+0300` і `GMT`, але не про відсутній `pubDate`. Питали про новини з `<category>`, але не без неї. Ганялися на Linux, але не на Windows. Агент, якого обмежили лише тестами, у цих місцях знову вирішував сам — і рішення не перевірене ніким. Саме ці три місця й розбирає [наступний розділ](review_with_tests.md).

## Правило { #rule }

!!! tip "Правило"
    Ставиш задачу агентові — дай йому **специфікацію, яку не можна обійти**: зразок даних у `tests/fixtures/` і тести, написані до коду, які зараз падають. У запиті: «зроби, щоб проходили, тести не змінюй, перелічи рішення, які ухвалив сам». Тести, які агент написав сам на своїх даних, перевіряють його припущення, а не вимоги.

## Підсумок { #summary }

1. **Голий запит — агент робить «на свій смак».** Запуск A: вигадана фікстура, 101 зелений тест на ній, GMT → `17:05`, `epravda.com.ua` відхилено, битий XML → `[]`, розширений список сторінок для `POST /api/scrape`.
2. **Специфікація — креслення.** Фікстура з незручними випадками + тести до коду, які падають з очікуваної причини. Запуск B: удвічі швидше й дешевше, 2 файли замість 10, тести не змінено.
3. **Час — перевести, потім відкинути пояс.** `astimezone(KYIV)`, а не `replace(tzinfo=None)`; помилку видно лише на даті з іншим поясом.
4. **Домени — явним списком.** Точний збіг або піддомен; сестринський сайт — окремий рядок. Список джерел і список сторінок, які завантажує сервер, — різні.
5. **Специфікація не замінює рецензію.** Там, де вона мовчить, агент знову вирішує сам.

## Перевір себе { #self-check }

1. Чому тести, які агент написав сам на власній фікстурі, не доводять, що код правильний?
2. Що дає рядок «перелічи рішення, які ухвалив сам» у запиті?
3. Чому фікстура лише з `+0300` не ловить помилку з часовим поясом?
4. Чим `is_allowed_host` відрізняється від `is_rbc_host` і чому їх не можна злити?
5. Специфікація падає до коду з `ImportError`. Це добре чи погано?

??? success "Відповіді"

    1. Тести й фікстура народилися з тих самих припущень, що й код: агент вважав, що всі дати з `+0300` і що битий XML — це `[]`, і саме це тести перевіряють. Вимоги, про які агент не знав, не перевіряє ніхто.
    2. Неявні рішення стають видимими: замість мовчки обраного `lang = "uk"` чи `ValueError` на битий XML рецензент бачить список і перевіряє кожен пункт.
    3. Для `+0300` цифри в рядку вже київські, тож код, що відкидає пояс, дає правильний результат випадково. Відрізнити «перевів» від «відкинув» можна лише на даті з іншим поясом — `GMT` дає `17:05` замість `20:05`.
    4. `is_allowed_host` — звідки новина може прийти в модель (rbc.ua, pravda.com.ua, epravda.com.ua). `is_rbc_host` — які сторінки сервер завантажує за `POST /api/scrape`. Злиття розширило б список адрес, куди сервер піде на прохання будь-кого (SSRF).
    5. Добре: специфікація падає з очікуваної причини — коду ще немає. Погано було б, якби вона пройшла: тоді вона нічого не перевіряє.

**Далі:** [Рецензія AI-коду тестами](review_with_tests.md) — три вади там, де специфікація мовчала.

**Офіційна документація:** [Claude Code: Best practices](https://code.claude.com/docs/en/best-practices) — як ставити задачу.

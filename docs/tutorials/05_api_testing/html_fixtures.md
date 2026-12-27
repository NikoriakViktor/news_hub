---
title: "Як тестувати парсер на Python: збережені HTML-сторінки"
description: "Тести для парсера на Python без мережі: HTML-файли у tests/fixtures, фікстура для читання, фабрика тестових даних і перевірка парсера разом з моделлю."
---

# Як тестувати парсер на Python: збережені HTML-сторінки

**Коротко.** Збережи справжню сторінку сайту у файл `tests/fixtures/назва.html` і передавай її парсеру в тесті: мережа не потрібна, а розмітка справжня. Обов'язково додай тест, у якому результат парсера йде в модель Pydantic: він знаходить помилки, яких не видно, коли частини перевіряють окремо.

> Крок 5 · розділ 2 з 7. Код: [`tests/fixtures/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/05_api_testing/tests/fixtures), [`tests/factories.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/factories.py), [`tests/unit/test_pipeline.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/unit/test_pipeline.py), [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/models.py).
> Теорія: [Фікстури й тестові дані](../../07_testing/fixtures.md); [Парсинг сайту на Python: BeautifulSoup з прикладами](../../01_http_and_rest/html_parsing.md); [тестові дані й фікстури](https://nikoriak.dev/notes_chat_app/08_testing_and_quality/test_data_and_fixtures_full/) у Django-книзі.

> **Що ти винесеш з цього розділу.** Ти перенесеш HTML з рядків у коді тестів у справжні збережені сторінки і зробиш фабрику, яка дає правильну тестову новину з одним зміненим полем. Головне — ти напишеш тест, що з'єднує парсер і модель на одній сторінці, і він знайде помилку, яку пропустили і тести парсера, і тести моделі. А потім виправиш її валідатором Pydantic.

## Задача { #task }

Тести парсера в кроках 1–4 містили HTML прямо в коді — рядки, які автор тесту придумав сам. Такий рядок перевіряє, що парсер розуміє **уявлення автора** про сторінку, а не саму сторінку. Коли rbc.ua змінить розмітку, тест цього не помітить: рядок у тесті лишиться старим.

??? question "Подумай: rbc.ua завтра перейменує клас `newsline__item` на `feed-item`. Тест парсера з рядком `<div class="newsline__item">…</div>` у коді — що він покаже?"
    Він лишиться зеленим. Рядок у тесті ніхто не змінив, і парсер на ньому працює так само. А на справжньому сайті парсер уже нічого не знаходить.

    Тест перевіряє рядок, а не сайт. Щоб помітити зміну сайту, тест має працювати на **копії справжньої сторінки** — і цю копію треба оновлювати, коли сайт змінюється.

Друга незручність — у тестах моделі. Кожен тест повторював той самий словник з п'ятьма полями, хоча перевіряв одне:

```python
NewsItem.from_raw({"title": "Коротко", "url": "https://www.rbc.ua/ukr/news/budget-1.html",
                   "category": "", "description": "", "datetime": "14:19"})
```

Що тут перевіряється — короткий заголовок? Неправильний `url`? Щоб зрозуміти, треба порівняти словник з іншими тестами поле за полем.

## Ідея: зразки в лабораторії { #idea }

Лабораторія, що перевіряє воду, не описує пробу словами «прозора, трохи солона». Вона зберігає **саму пробу** в пронумерованій пробірці. Будь-хто може взяти її і перевірити ще раз. Коли джерело зміниться, беруть нову пробу.

А для навчання лаборантів є **еталонний розчин**: відомий склад, у який навмисно додають одну домішку. Видно одразу, що саме перевіряють.

| Лабораторія | Тести News Hub |
|---|---|
| проба в пробірці | збережена сторінка в `tests/fixtures/*.html` |
| нова проба, коли змінилось джерело | новий файл, коли змінилась розмітка сайту |
| еталонний розчин з однією домішкою | фабрика `make_raw(title="Коротко")`: правильна новина, змінене одне поле |
| перевірити, чи проба проходить увесь аналіз | тест конвеєра: сторінка → парсер → модель |

## Зміна 1: розмітка у файлах { #fixture-files }

Розмітка тепер лежить у `tests/fixtures/`:

| Файл | Що там | Стратегія парсера |
|---|---|---|
| `rbc_newsline_item.html` | **справжній** фрагмент стрічки rbc.ua, скопійований з інспектора браузера: `div.item > a > span.time` | посилання (`_parse_links`): контейнерів `newsline__item` немає |
| `demo_newsline.html` | демо-розмітка з контейнерами `newsline__item`, час в атрибуті `<time datetime="…">` | контейнери |

Нагадаємо: парсер з кроку 1 має дві **стратегії**. Якщо на сторінці є блоки `newsline__item` — він читає їх («контейнери»). Якщо немає — бере всі посилання на новини («посилання»). Тому фікстур дві: по одній на кожну стратегію.

```html title="tests/fixtures/rbc_newsline_item.html (скорочено)"
<!-- Фрагмент стрічки rbc.ua: розмітка скопійована з інспектора браузера.
     Шлях у DOM: #app > div > div.left-col > div.newsline > div > div.nano-content > div.item -->
<div class="item">
    <a href="https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html">
        <span class="time">02:06</span>
        США хочуть підкупити кубинців безплатним інтернетом, - AP          </a>
</div>
```

Коментар на початку файлу каже, звідки розмітка і де вона лежала на сторінці. Без нього за пів року ніхто не згадає, справжня це сторінка чи вигадана.

Файл видно в браузері. Коли сайт змінить розмітку, його замінюють свіжою збереженою сторінкою, і тести показують, що саме зламалось. А ще один файл можуть читати різні тести: тести парсера, тест конвеєра і [фейковий HTTP-сервер](fake_server.md).

Фікстура віддає вміст за назвою:

```python title="tests/conftest.py (фрагмент)"
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def html() -> Callable[[str], str]:
    """html("demo_newsline") → вміст tests/fixtures/demo_newsline.html."""
    return lambda name: (FIXTURES / f"{name}.html").read_text(encoding="utf-8")
```

Прочитаймо:

- `Path(__file__).parent` — папка, де лежить сам `conftest.py`, тобто `tests/`. До неї додаємо `fixtures`.
- фікстура `html` повертає не рядок, а **функцію** (`lambda name: …`). Тест викликає її з назвою файлу без розширення.
- `.read_text(encoding="utf-8")` — явне кодування: на Windows за замовчуванням інше, і кирилиця зіпсувалася б.

```python title="tests/unit/test_parser.py (фрагмент)"
def test_real_rbc_markup_links_strategy(html: Callable[[str], str]) -> None:
    """Справжній фрагмент стрічки: div.item > a > span.time — контейнерів newsline__item немає."""
    assert parse_rbc_news(html("rbc_newsline_item")) == [{
        "title": "США хочуть підкупити кубинців безплатним інтернетом, - AP",
        "url": "https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html",
        "category": "", "description": "", "datetime": "02:06"}]
```

??? question "Подумай: навіщо рахувати шлях від `conftest.py` (`Path(__file__).parent`), а не просто написати `Path("tests/fixtures")`?"
    `Path("tests/fixtures")` — шлях відносно **поточної папки**, з якої запустили pytest. З папки кроку він працює. А якщо запустити тести з `tests/` або IDE запустить їх зі своєї робочої папки, шлях укаже в нікуди — `FileNotFoundError`.

    `Path(__file__).parent` рахується від місця самого файлу, тож `pytest` працює однаково з папки кроку, з `tests/` чи з IDE.

Фікстура повертає функцію, а не рядок: так один тест може прочитати кілька сторінок.

Рядки в коді тесту не зникли зовсім. Для крихітних випадків — «картка без заголовка чи посилання», «той самий `url` двічі» — короткий рядок у `parametrize` читається краще за окремий файл:

```python title="tests/unit/test_parser.py (фрагмент)"
@pytest.mark.parametrize(("html_page", "titles"), [
    (item("<span>без посилання й заголовка</span>") + item("<h3>Заголовок картки без посилання</h3>") + GOOD,
     ["Уряд затвердив новий бюджет"]),                                          # картка без <a href> — теж
    (item('<a class="title" href="/ukr/news/s.html">Коротко</a>') + GOOD, ["Уряд затвердив новий бюджет"]),
    (GOOD + GOOD, ["Уряд затвердив новий бюджет"]),                              # той самий url двічі
    ...
], ids=["no-title-or-link", "short-title", "duplicate-url", "links-skip-rules"])
def test_what_parser_skips(html_page: str, titles: list[str]) -> None:
```

`item(...)` — маленька допоміжна функція в тому ж файлі: загортає шматок HTML у `<div class="newsline__item">…</div>`. `GOOD` — одна правильна новина. `ids=[...]` — назви випадків, які pytest покаже у звіті замість `html_page0`, `html_page1`.

Межа проста: **справжня сторінка** — у файл, **штучний межовий випадок** — рядком поруч з тестом.

## Зміна 2: фабрика тестових даних { #factory }

```python title="tests/factories.py"
def make_raw(**overrides: str) -> RawNews:
    """make_raw(title="Коротко") — сира новина, як її дає парсер, з одним зміненим полем."""
    item: RawNews = {"title": "Уряд затвердив новий бюджет", "url": "https://www.rbc.ua/ukr/news/budget-1.html",
                     "category": "", "description": "", "datetime": "14:19"}
    return {**item, **overrides}  # type: ignore[typeddict-item]
```

Як це працює:

- `**overrides` збирає всі іменовані аргументи у словник: `make_raw(title="Коротко")` → `overrides == {"title": "Коротко"}`.
- `{**item, **overrides}` — новий словник: спершу всі поля за замовчуванням, потім поверх них — змінені. Однакові ключі бере з `overrides`.
- `# type: ignore[typeddict-item]` — mypy не може довести, що в `overrides` лише поля `RawNews`; тест відповідає за це сам.

Справжній виклик:

```python
from tests.factories import make_raw

print(make_raw())
print(make_raw(title="Коротко"))
```

```text
{'title': 'Уряд затвердив новий бюджет', 'url': 'https://www.rbc.ua/ukr/news/budget-1.html', 'category': '', 'description': '', 'datetime': '14:19'}
{'title': 'Коротко', 'url': 'https://www.rbc.ua/ukr/news/budget-1.html', 'category': '', 'description': '', 'datetime': '14:19'}
```

Фабрика за замовчуванням дає **правильну** новину. Тест змінює лише поле, яке перевіряє, і читач одразу бачить, про що тест:

```python title="tests/unit/test_models.py (фрагмент)"
@pytest.mark.parametrize(("field", "value", "loc"), [
    ("title", "Коротко", "title"),
    ("url", "https://example.com/ukr/news/x.html", "url"),
    ("url", "https://www.fakerbc.ua/ukr/news/x.html", "url"),       # крок 5: endswith("rbc.ua") його пропускав
    ("url", "не посилання", "url"),
    ("datetime", "25:99", "published_time"),
])
def test_invalid_values(field, value, loc):
    with pytest.raises(ValidationError) as error:
        NewsItem.from_raw(make_raw(**{field: value}))
    assert loc in {e["loc"][0] for e in error.value.errors()}
```

`make_raw(**{field: value})` — та сама фабрика, але ім'я поля береться зі змінної: `**{"title": "Коротко"}` перетворюється на `title="Коротко"`. Останній рядок перевіряє, що помилка саме в очікуваному полі (`loc` — «location», де помилка).

??? question "Подумай: чому важливо, що фабрика за замовчуванням дає саме **правильну** новину, а не порожній словник?"
    Тест `("title", "Коротко", "title")` хоче довести: «короткий заголовок відхиляється». Якби інші поля теж були неправильні, модель відхилила б новину й так — через `url` чи час. Тест був би зеленим, але нічого не довів би.

    Коли все інше правильне, відмова може статися **лише** через змінене поле. Справжній виклик:

    ```python
    NewsItem.from_raw(make_raw(title="Коротко"))
    ```

    ```text
    [(('title',), 'String should have at least 10 characters')]
    ```

    Одна помилка, рівно в полі `title`.

`factories.py` — звичайний модуль, а не фікстура: його імпортують (`from tests.factories import make_raw`) і викликають з різними аргументами в одному тесті. Ним користуються і тести моделі, і тести скрапера.

## Зміна 3: тест конвеєра { #pipeline }

**Конвеєр** — ланцюжок, де вихід одного кроку стає входом наступного. У News Hub: сторінка → `parse_rbc_news` → сирі `RawNews` → `validate_news` → `NewsItem`.

Найважливіший новий тест. Тести парсера перевіряють лише парсер, тести моделі — лише модель, кожен на своїх даних. Тест конвеєра з'єднує їх на збереженій сторінці: **те, що дає парсер, модель має прийняти**.

```python title="tests/unit/test_pipeline.py"
@pytest.mark.parametrize(("page", "expected"), [
    ("rbc_newsline_item", [("США хочуть підкупити кубинців безплатним інтернетом, - AP", "ru", "02:06:00")]),
    ("demo_newsline", [("Уряд затвердив новий бюджет на 2024 рік", "uk", "10:30:00"),
                       ("Збірна України перемогла у фіналі", "uk", "09:15:00")]),
])
def test_every_parsed_item_passes_the_model(html: Callable[[str], str], page: str,
                                            expected: list[tuple[str, str, str]]) -> None:
    valid, rejected = validate_news(parse_rbc_news(html(page)))
    assert rejected == []
    assert [(n.title, n.lang, n.published_time.isoformat() if n.published_time else "") for n in valid] == expected
```

Рядок за рядком:

- `parse_rbc_news(html(page))` — справжній парсер на справжній збереженій сторінці;
- `validate_news(...)` — справжня модель; повертає два списки: прийняті й відхилені;
- `assert rejected == []` — **жодна** новина, яку дав парсер, не має бути відхилена;
- останній рядок — що саме вийшло: заголовок, мова, час.

Він досі unit: бази, Redis і мережі немає, лише дві чисті функції. «Unit» означає «без зовнішніх ресурсів», а не обов'язково «одна функція».

## Результат: перша знахідка { #finding }

??? question "Подумай: тести парсера зелені, тести моделі зелені. Чи може тест, що з'єднує дві перевірені частини, впасти?"
    Може. На коді кроку 4 цей тест падає, хоча тести парсера й моделі зелені:

    ```text
    FAILED tests/unit/test_pipeline.py::test_every_parsed_item_passes_the_model[demo_newsline-expected1]
    E       AssertionError: assert [Rejected(raw...pected `:`'])] == []
    E         Left contains 2 more items, first extra item: Rejected(raw={'title': 'Уряд затвердив новий бюджет на 2024 рік', 'url': 'https://www.rbc.ua/ukr/news/2024/1234/', 'ca...08T10:30:00'},
    ```

    Кожна частина правильна **на своїх даних**. А дані, які одна віддає іншій, ніхто не перевіряв.

Обидві новини з `demo_newsline` модель **відхилила**. Парсер бере час з атрибута `<time datetime="2024-05-08T10:30:00">` — це дата й час, а поле `published_time: time` приймає лише час:

```text
'2024-05-08T10:30:00' → Input should be in a valid time format, invalid time separator, expected `:`
'2024-05-08T09:15:00' → Input should be in a valid time format, invalid time separator, expected `:`
```

Pydantic читає рядок як час `ГГ:ХХ:СС`. Після `2024` він чекає двокрапку, а бачить `-` — звідси «invalid time separator, expected `:`».

Шлях одного рядка часу через конвеєр — до і після виправлення:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. demo_newsline.html"]
        direction LR
        H1["time datetime=<br>2024-05-08T10:30:00"]
    end
    subgraph S2 ["2. parse_rbc_news"]
        direction LR
        P1["datetime:<br>'2024-05-08T10:30:00'"]
    end
    subgraph S3 ["3а. NewsItem кроку 4"]
        direction LR
        M1{"published_time: time<br>це час?"} -- ні --> M2["ValidationError<br>→ rejected"]
    end
    subgraph S4 ["3б. NewsItem кроку 5"]
        direction LR
        N1{"рядок з 'T'?"} -- так --> N2["datetime.fromisoformat<br>.time() → 10:30"] --> N3["published_time<br>10:30:00"]
    end
    S1 --> S2 --> S3
    S2 --> S4

    class H1,P1 step
    class M1,N1 decision
    class M2 error
    class N2 step
    class N3 success
```

`validate_news` таку новину не губить мовчки, а кладе в `rejected` з причиною. Але на сайті з контейнерами `newsline__item` звіт `POST /api/scrape` показував би «знайдено N, збережено 0».

## Виправлення: валідатор `mode="before"` { #fix }

Нам треба, щоб модель приймала обидва формати: «14:19» зі стрічки і «2024-05-08T10:30:00» з атрибута. Pydantic дає для цього **валідатор поля** — функцію, яку він викликає для конкретного поля.

```python title="news_hub/models.py (фрагмент)"
@field_validator("published_time", mode="before")
@classmethod
def time_from_iso_datetime(cls, value: Any) -> Any:
    """Стрічка дає «14:19», а атрибут <time datetime> — «2024-05-08T10:30:00»: беремо час."""
    if isinstance(value, str) and "T" in value:
        try:
            return datetime.fromisoformat(value).time()
        except ValueError:
            return value                    # хай помилку сформулює сама перевірка поля
    return value
```

Прочитаймо:

- `@field_validator("published_time", mode="before")` — «виклич цю функцію для поля `published_time` **до** звичайної перевірки типу»;
- `isinstance(value, str) and "T" in value` — лише рядок з літерою `T` між датою і часом (так виглядає формат ISO 8601);
- `datetime.fromisoformat(value).time()` — розібрати дату й час і взяти лише час;
- усе інше повертається як є — далі Pydantic перевіряє його звичайним способом.

| Рішення | Чому |
|---|---|
| `mode="before"` | валідатор отримує сирий рядок **до** того, як Pydantic спробує перетворити його на `time` |
| `"T" in value` | «14:19» іде далі без змін; змінюється лише ISO-рядок з датою |
| `except ValueError: return value` | битий ISO-рядок не ховається: перевірка поля поверне звичайну помилку `published_time` |

??? question "Подумай: що станеться, якщо замість `mode="before"` написати `mode="after"`?"
    `after`-валідатор викликається **після** перевірки типу. Але перевірка типу на рядку `"2024-05-08T10:30:00"` уже впаде з «invalid time separator». До нашої функції справа не дійде. Тому перетворювати сирі дані треба саме **до** перевірки.

Тести на обидва формати і на битий рядок:

```python title="tests/unit/test_models.py (фрагмент)"
@pytest.mark.parametrize(("value", "expected"), [
    ("14:19", "14:19:00"),
    ("2024-05-08T10:30:00", "10:30:00"),       # атрибут <time datetime> — знайдено тестом конвеєра (крок 5)
    ("", None),
])
def test_published_time_formats(value, expected): ...


def test_broken_iso_datetime_is_rejected():
    with pytest.raises(ValidationError) as error:
        NewsItem.from_raw(make_raw(datetime="2024-13-45T99:99:00"))
    assert error.value.errors()[0]["loc"] == ("published_time",)
```

Другий тест стереже `except ValueError: return value`. Тринадцятий місяць і 99 хвилин — битий ISO-рядок. Він не має перетворитися на «немає часу» мовчки: модель має відхилити новину з помилкою саме в `published_time`.

Чому окремі тести парсера й моделі цю помилку пропустили — розбір у [контрольній точці](checkpoint.md#find-bug).

## Правило { #rule }

!!! tip "Правило"
    Справжню розмітку тримай у файлах `tests/fixtures/`, а не в рядках тесту, і оновлюй її, коли сайт змінюється. Коли дві частини з'єднані даними (парсер → модель), потрібен хоча б один тест, у якому вихід першої справді йде на вхід другої.

## Підсумок { #summary }

1. **Справжня сторінка — у файл** `tests/fixtures/*.html`, з коментарем, звідки вона. Штучний межовий випадок — коротким рядком у `parametrize`.
2. **Фікстура `html("назва")`** читає файл за шляхом від `conftest.py`, тож працює з будь-якої папки запуску.
3. **Фабрика `make_raw(**зміни)`** дає правильну новину; тест змінює одне поле, і відмова можлива лише через нього.
4. **Тест конвеєра** пускає вихід парсера на вхід моделі. Він знайшов, що модель відхиляла кожну новину з `<time datetime="…">`.
5. **`field_validator(..., mode="before")`** перетворює сирі дані до перевірки типу; битий рядок усе одно відхиляється.

## Перевір себе { #check }

1. Коли HTML краще тримати у файлі, а коли — рядком у тесті?
2. Що поверне `make_raw(url="не посилання")` і що з цим зробить `NewsItem.from_raw`?
3. Чому тест конвеєра — unit, хоча він перевіряє дві частини?
4. Навіщо в `time_from_iso_datetime` гілка `except ValueError: return value`, а не `return None`?

??? success "Відповіді"

    1. Справжня розмітка сайту — у файл: її видно в браузері, її оновлюють, її читають кілька тестів. Крихітний штучний випадок («посилання без заголовка») — рядком поруч з тестом, бо так його легше прочитати.
    2. Правильну новину, у якій `url` — рядок `"не посилання"`, а решта полів за замовчуванням. `from_raw` кине `ValidationError` з помилкою в полі `url`.
    3. Бо в ньому немає зовнішніх ресурсів: ні бази, ні Redis, ні мережі, лише дві чисті функції на файлі з диска.
    4. `return None` перетворив би битий час на «часу немає», і новина з поламаними даними пройшла б мовчки. `return value` віддає рядок звичайній перевірці поля, і та відхиляє новину з помилкою в `published_time`.

**Далі:** [Як замокати aiohttp у pytest: AsyncMock і patch](mock_network.md) — `fetch_one` без інтернету. Парсер і модель тепер перевірені разом. Але код, що **завантажує** сторінки з rbc.ua, досі не виконує жоден тест.

**Офіційна документація:** [pytest: Fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html) — підготовка даних; [pytest: Parametrize](https://docs.pytest.org/en/stable/how-to/parametrize.html) — один тест, багато даних.

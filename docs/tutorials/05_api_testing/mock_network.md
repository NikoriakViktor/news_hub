---
title: "Як замокати aiohttp у pytest: AsyncMock і patch"
description: "Як тестувати мережевий код без інтернету: MagicMock для async with, AsyncMock для await, side_effect для тайм-ауту й 403, і чому patch іноді не діє."
---

# Як замокати aiohttp у pytest: AsyncMock і patch

**Коротко.** Щоб перевірити мережевий код без інтернету, передай функції підроблену сесію: `MagicMock` для `async with` і `AsyncMock` для `await`. Помилку мережі створює `side_effect`. Якщо `patch` не діє, його поставлено не на той модуль: заміняй ім'я там, де функцію викликають.

> Крок 5 · розділ 3 з 7. Код: [`tests/unit/test_scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/unit/test_scraper.py), [`news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/scraper.py).
> Теорія: [Mock, stub і fake](../../07_testing/test_doubles.md); [Mock і patch](https://nikoriak.dev/notes_chat_app/08_testing_and_quality/mocking_and_patching_full/) у Django-книзі; Python — [where to patch](https://docs.python.org/3/library/unittest.mock.html#where-to-patch), [`AsyncMock`](https://docs.python.org/3/library/unittest.mock.html#unittest.mock.AsyncMock).
> Приклади до розділу: [`examples/testing/step05/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing/step05) (`plain_patch.py`, `mock_errors.py`, `patch_where_used.py`).

> **Що ти винесеш з цього розділу.** Ти перевіриш код, що ходить в інтернет, без інтернету: замість справжнього `aiohttp.ClientSession` тест підставить мок, який «відповідає» 403, тайм-аутом чи обривом з'єднання за командою. Ти зрозумієш, чому мок треба ставити на ім'я там, де функцію **шукають**, а не там, де її **визначено**, — і побачиш, як неправильний патч тихо не діє. Наприкінці ти знатимеш, де межа моку: що він бачить, а чого — ні.

## Задача { #task }

У [попередньому розділі](html_fixtures.md) парсер і модель почали перевірятися разом, на справжній сторінці. Але є шматок коду, якого не торкається жоден тест. Це `fetch_one` — функція, що завантажує одну сторінку з rbc.ua:

```python title="news_hub/scraper.py (фрагмент)"
async def fetch_one(session: aiohttp.ClientSession, url: str, t0: float) -> tuple[PageResult, list[RawNews]]:
    start = time.perf_counter() - t0
    error = None
    items: list[RawNews] = []
    try:
        async with session.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            resp.raise_for_status()
            html = await resp.text(errors="replace")   # один битий байт ≠ втрачена сторінка
        items = parse_rbc_news(html)
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        error = f"{type(e).__name__}: {e}"
    end = time.perf_counter() - t0
    return PageResult(url=url, start=round(start, 3), end=round(end, 3), count=len(items), error=error), items
```

У кроці 4 API-тести підміняють увесь скрапер заглушкою (`dependency_overrides[get_scrapers]`), тож `fetch_one` не виконується ніколи. А саме тут живе обіцянка, яку ми дали в кроці 2: **сторінка з помилкою — 403, тайм-аут, обрив з'єднання — стає рядком `PageResult` з `error`, а не винятком на весь збір.** Сім сторінок у списку, одна відповіла 403 — користувач має отримати новини з решти шести.

Чому б не перевірити це на справжньому rbc.ua?

??? question "Подумай: тест викликає `fetch_one` зі справжнім `aiohttp.ClientSession` на `https://www.rbc.ua/ukr/news/`. Назви три причини, чому такий тест поганий."
    1. **Без інтернету він червоний.** У потязі, у CI без мережі, на машині колеги за проксі — тест падає, хоча код правильний.
    2. **Він залежить від чужого сервера.** Сьогодні rbc.ua відповідає 200, завтра — 403 для ботів або 503 під навантаженням. Результат тесту змінюється без жодної зміни в коді: такий тест називають **нестабільним** (англ. *flaky*).
    3. **Він не перевіряє те, що треба.** Нам важливо, що станеться при 403 і тайм-ауті. А попросити rbc.ua «відповідай мені зараз 403» неможливо: помилкові гілки справжній сервер покаже лише випадково.

    Тест, який залежить від погоди, перестають запускати. Потрібен спосіб сказати коду «мережа відповіла 403» — і щоб це сталося точно і щоразу.

## Ідея: актор замість гостя { #idea }

Уяви репетицію весілля. Справжній гість приходить, коли захоче, каже, що захоче, і може взагалі не прийти. Репетирувати з ним сцену «гість зомлів» неможливо: не попросиш же. Тому на репетиції роль гостя грає актор зі сценарієм: «на третій репліці — падаєш». Актор робить рівно те, що написано, і стільки разів, скільки треба.

| Репетиція | Тест `fetch_one` |
|---|---|
| справжній гість: непередбачуваний | rbc.ua: 200, 403, тайм-аут — як вийде |
| актор зі сценарієм | **мок** `ClientSession`: відповідає так, як сказав тест |
| «на третій репліці — падаєш» | `side_effect = ClientResponseError(403)` |
| після репетиції актор іде додому | після тесту мок зникає, код працює зі справжньою мережею |

**Мок** (англ. *mock* — «імітація») — об'єкт, що прикидається справжнім і відповідає так, як скаже тест. Детально про види підмін (mock, stub, fake, spy) — у [теорії](../../07_testing/test_doubles.md).

Але є одна тонкість, без якої актор не потрапить на сцену. Про неї — у [Зміні 3](#patch-where-used). Спершу подивимось на неї без жодних бібліотек.

## Спершу — простий Python { #plain-python }

Підміна функції в Python — це просто присвоєння нового значення імені. Модуль — об'єкт, його функції — атрибути. Можна написати `parser.parse_rbc_news = щось_інше`, і з цієї миті ім'я вказуватиме на інше.

`scraper.py` імпортує парсер так:

```python title="news_hub/scraper.py (фрагмент)"
from .parser import RawNews, parse_rbc_news
```

Спробуймо «підмінити» парсер присвоєнням у двох різних місцях (`examples/testing/step05/plain_patch.py`, з папки кроку: `PYTHONPATH=. python ../../examples/testing/step05/plain_patch.py`):

```python
from news_hub import parser, scraper

calls: list[str] = []


def fake_parse(html: str) -> list[dict[str, str]]:
    calls.append(html)
    return [{"title": "фейкова новина"}]


real = parser.parse_rbc_news
print("одна функція, два імені:", scraper.parse_rbc_news is parser.parse_rbc_news)

parser.parse_rbc_news = fake_parse          # «підмінили» там, де функцію ВИЗНАЧЕНО
print("після parser.parse_rbc_news = fake → scraper бачить fake:", scraper.parse_rbc_news is fake_parse)
parser.parse_rbc_news = real                # прибрати за собою треба вручну

scraper.parse_rbc_news = fake_parse         # підмінили там, де функцію ШУКАЮТЬ
print("після scraper.parse_rbc_news = fake → scraper бачить fake:", scraper.parse_rbc_news is fake_parse)
scraper.parse_rbc_news = real               # забудеш цей рядок — fake лишиться для всіх наступних тестів
print("повернули справжню:", scraper.parse_rbc_news is real)
```

??? question "Подумай: перед запуском — що надрукує другий рядок? Підміна в `parser` вплине на `scraper`?"
    Не вплине. Вивід:

    ```text
    одна функція, два імені: True
    після parser.parse_rbc_news = fake → scraper бачить fake: False
    після scraper.parse_rbc_news = fake → scraper бачить fake: True
    повернули справжню: True
    ```

    `from .parser import parse_rbc_news` не створює «посилання на ім'я в іншому модулі». Він бере **об'єкт** функції і записує його в **нове** ім'я в модулі `scraper`. Тепер є два імені — `parser.parse_rbc_news` і `scraper.parse_rbc_news`, — що вказують на одну функцію. Присвоєння в `parser` перевішує лише першу табличку; друга далі вказує на справжню функцію.

Цей простий експеримент показує дві болячки ручної підміни:

- **легко підмінити не те ім'я**, і код, що тестується, підміни не побачить;
- **легко забути повернути** справжню функцію: якщо тест упаде між підміною і поверненням, рядок `= real` не виконається, і підміна «протече» в усі наступні тести.

А ще саморобний `fake_parse` вміє лише одне: повернути новину й записати виклик. Щоб «кинути виняток», «повернути інше на другому виклику», «перевірити аргументи», його довелося б дописувати щоразу. Усе це вже вміє `unittest.mock` зі стандартної бібліотеки.

## Зміна 1: мок `ClientSession` { #mock-session }

`fetch_one` отримує сесію параметром. Це зручно: тесту не треба нічого патчити, досить передати замість справжньої сесії мок.

Але `fetch_one` користується сесією не просто: `async with session.get(...) as resp`, потім `resp.raise_for_status()`, потім `await resp.text(...)`. Мок має пережити всі три кроки. Ось фабрика такого мока:

```python title="tests/unit/test_scraper.py (фрагмент)"
def fake_session(html: str = "", error: BaseException | None = None) -> mock.MagicMock:
    """Замість aiohttp.ClientSession: session.get(...) — async-контекст, що віддає відповідь з html.

    error — виняток, який «кине мережа»: з raise_for_status (статус 4xx/5xx) або з самого запиту.
    """
    response = mock.MagicMock()
    response.text = mock.AsyncMock(return_value=html)
    session = mock.MagicMock()
    if isinstance(error, aiohttp.ClientResponseError):
        response.raise_for_status.side_effect = error
    elif error is not None:
        session.get.side_effect = error
    session.get.return_value.__aenter__.return_value = response
    return session


def http_error(status: int) -> aiohttp.ClientResponseError:
    return aiohttp.ClientResponseError(request_info=mock.MagicMock(real_url=URL), history=(), status=status,
                                      message="Forbidden")
```

Розберемо цеглинки, з яких він складений:

| Запис | Що означає |
|---|---|
| `MagicMock()` | будь-який атрибут і будь-який виклик повертає новий мок; підтримує `async with`: `__aenter__` / `__aexit__` у нього — `AsyncMock` |
| `AsyncMock(return_value=html)` | `await response.text()` поверне `html` |
| `session.get.return_value.__aenter__.return_value = response` | `async with session.get(...) as resp` → `resp is response` |
| `side_effect = error` | замість повернення — кинути виняток |

Найзаплутаніший рядок — третій. Прочитаймо його так, як його виконує Python:

1. `session.get(url, ...)` — виклик мока повертає `session.get.return_value` (ще один мок).
2. `async with <той мок> as resp` — Python викликає `await <той мок>.__aenter__()`, і результат стає `resp`.
3. Ми сказали, що `__aenter__` повертає `response`, — отже, `resp is response`.

??? question "Подумай: чому для 403 `side_effect` ставиться на `response.raise_for_status`, а для обриву з'єднання — на `session.get`?"
    Бо так поводиться справжня мережа. Сервер, що відповів 403, **відповів**: з'єднання було, статус прийшов, і помилку кидає `raise_for_status()` уже всередині `async with`. А при обриві з'єднання чи тайм-ауті відповіді немає взагалі: виняток летить із самого `session.get(...)`. Мок, що кидав би 403 «з повітря» на `session.get`, перевіряв би не той шлях коду, яким іде справжній 403.

Шлях `fetch_one` з моком, коли сервер «відповів» 403:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. session.get(url, headers, timeout)"]
        direction LR
        A1["MagicMock<br>запит не йде в мережу"] --> A2["__aenter__ → response"]
    end
    subgraph S2 ["2. resp.raise_for_status()"]
        direction LR
        B1["side_effect"] --> B2["ClientResponseError<br>403"]
    end
    subgraph S3 ["3. except ClientError"]
        direction LR
        C1["error = 'ClientResponseError: 403, …'"]
    end
    subgraph S4 ["4. результат"]
        direction LR
        D1["PageResult(count=0, error=…)<br>items = []"]
    end
    S1 --> S2 --> S3 --> S4

    class A1,A2,B1 warning
    class B2 error
    class C1 step
    class D1 success
```

Перший тест — щасливий шлях: мок «віддає» маленьку сторінку з однією новиною.

```python title="tests/unit/test_scraper.py (фрагмент)"
@pytest.mark.asyncio
async def test_ok_page_is_parsed() -> None:
    session = fake_session('<a href="/ukr/news/a-1.html">14:19 Уряд затвердив новий бюджет</a>')
    page, items = await scraper.fetch_one(session, URL, t0=0.0)
    assert (page.count, page.error) == (1, None)
    assert items[0]["title"] == "Уряд затвердив новий бюджет"
    session.get.assert_called_once_with(URL, headers=scraper.HEADERS, timeout=mock.ANY)   # з User-Agent
```

Останній рядок — вміння, якого немає в саморобного `fake_parse`. Мок запам'ятовує кожен виклик, а `assert_called_once_with` перевіряє, що виклик був рівно один і з такими аргументами. `mock.ANY` дорівнює будь-чому: об'єкт `ClientTimeout` тут не важливий, а `headers` — важливий (без `User-Agent` rbc.ua відповідає ботам 403).

## Зміна 2: три помилки мережі в одному тесті { #network-errors }

Тепер, коли мок уміє «падати» за командою, один параметризований тест перевіряє всі три поломки:

```python title="tests/unit/test_scraper.py (фрагмент)"
@pytest.mark.asyncio
@pytest.mark.parametrize(("error", "expected"), [
    (http_error(403), "ClientResponseError: 403"),
    (asyncio.TimeoutError(), "TimeoutError"),
    (aiohttp.ClientConnectionError("Connection reset by peer"), "ClientConnectionError: Connection reset"),
], ids=["403", "timeout", "connection-reset"])
async def test_network_errors_become_page_error(error: BaseException, expected: str) -> None:
    """Сторінка з помилкою — не виняток на весь збір, а PageResult з error і нулем новин."""
    page, items = await scraper.fetch_one(fake_session(error=error), URL, t0=0.0)
    assert (page.count, items) == (0, [])
    assert page.error is not None and page.error.startswith(expected)
```

`ids=[...]` дає випадкам зрозумілі імена: у звіті буде `test_network_errors_become_page_error[timeout]`, а не `[error1-TimeoutError]`.

`@pytest.mark.asyncio` (пакет `pytest-asyncio`) запускає тест-корутину в циклі подій. Сам pytest не вміє виконувати `async def`.

??? question "Подумай: що зробить pytest з `async def test_...`, якщо забути `@pytest.mark.asyncio`? Пропустить тест, виконає його чи впаде?"
    Впаде — і це добре. Справжній прогін тимчасового тесту без маркера:

    ```text
    async def functions are not natively supported.
    You need to install a suitable plugin for your async framework, for example:
      - anyio
      - pytest-asyncio
    FAILED tests/unit/test_tmp.py::test_forgot_marker - Failed: async def functio...
    ```

    Старіші версії pytest лише попереджали й позначали такий тест пройденим, хоча він не виконувався. Тепер це помилка: тест, що нічого не перевірив, не може бути зеленим.

Ті самі три поломки поза pytest — щоб побачити, **що саме** потрапляє в `error` (`examples/testing/step05/mock_errors.py`):

```python
import asyncio

import aiohttp

from news_hub import scraper
from tests.unit.test_scraper import URL, fake_session, http_error

for error in (http_error(403), asyncio.TimeoutError(), aiohttp.ClientConnectionError("Connection reset by peer")):
    page, items = asyncio.run(scraper.fetch_one(fake_session(error=error), URL, t0=0.0))
    print(f"{page.count} новин, error = {page.error!r}")

page, items = asyncio.run(scraper.fetch_one(fake_session("<html></html>"), URL, t0=0.0))
print(f"200 з порожньою сторінкою: {page.count} новин, error = {page.error!r}")
```

```text
0 новин, error = "ClientResponseError: 403, message='Forbidden', url='https://www.rbc.ua/ukr/news/'"
0 новин, error = 'TimeoutError: '
0 новин, error = 'ClientConnectionError: Connection reset by peer'
200 з порожньою сторінкою: 0 новин, error = None
```

Зверни увагу на останній рядок: «0 новин» буває і без помилки — сторінка просто порожня. Саме тому `PageResult` має окреме поле `error`: за ним видно, **чому** новин нуль.

## Зміна 3: patch where used { #patch-where-used }

Сесію ми передали параметром. Але `fetch_one` викликає ще й `parse_rbc_news`, а його параметром не передаси. Щоб перевірити, що `fetch_one` віддає парсеру саме той HTML, який прийшов з мережі, парсер треба підмінити **ззовні**.

Для цього є `mock.patch`: він тимчасово замінює ім'я в модулі на мок і **сам** повертає справжнє значення після `with` — навіть якщо тест упав. Друга болячка з [простого Python](#plain-python) зникає. А перша лишається: patch теж міняє лише **одне** ім'я в **одному** модулі.

??? question "Подумай: після `from .parser import parse_rbc_news` у `scraper.py` — який рядок для `mock.patch` правильний: `"news_hub.parser.parse_rbc_news"` чи `"news_hub.scraper.parse_rbc_news"`?"
    `"news_hub.scraper.parse_rbc_news"`. Перевірка (`examples/testing/step05/patch_where_used.py`):

    ```python
    from unittest import mock

    from news_hub import parser, scraper

    print("одна функція, два імена:", scraper.parse_rbc_news is parser.parse_rbc_news)
    with mock.patch("news_hub.parser.parse_rbc_news") as fake:
        print("patch news_hub.parser  → scraper бачить мок:", scraper.parse_rbc_news is fake)
    with mock.patch("news_hub.scraper.parse_rbc_news") as fake:
        print("patch news_hub.scraper → scraper бачить мок:", scraper.parse_rbc_news is fake)
    print("після with — знову справжня:", scraper.parse_rbc_news is parser.parse_rbc_news)
    ```

    ```text
    одна функція, два імена: True
    patch news_hub.parser  → scraper бачить мок: False
    patch news_hub.scraper → scraper бачить мок: True
    після with — знову справжня: True
    ```

    `fetch_one` шукає `parse_rbc_news` у глобальних іменах **свого** модуля, тобто в `scraper`. Звідси правило з документації Python: *patch where it is used* — «патч там, де ім'я використовують», а не там, де його визначено.

Ось як виглядають обидва імені до патча і після кожного з двох варіантів:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["імпорт: from .parser import parse_rbc_news"]
        direction LR
        P1["news_hub.parser<br>parse_rbc_news"] --> F1["функція<br>parse_rbc_news"]
        C1["news_hub.scraper<br>parse_rbc_news"] --> F1
    end
    subgraph S2 ["patch('news_hub.parser.parse_rbc_news')"]
        direction LR
        P2["news_hub.parser<br>parse_rbc_news"] --> M2["Mock"]
        C2["news_hub.scraper<br>parse_rbc_news"] --> F2["справжня функція"]
        FO2["fetch_one шукає<br>у scraper"] --> C2
    end
    subgraph S3 ["patch('news_hub.scraper.parse_rbc_news')"]
        direction LR
        P3["news_hub.parser<br>parse_rbc_news"] --> F3["справжня функція"]
        C3["news_hub.scraper<br>parse_rbc_news"] --> M3["Mock"]
        FO3["fetch_one шукає<br>у scraper"] --> C3
    end
    S1 --> S2 --> S3

    class P1,C1,F1,P3,F3 step
    class P2,M2 warning
    class C2,F2,FO2 error
    class C3,M3,FO3 success
```

Тест `test_patch_where_used` закріплює обидва випадки:

```python title="tests/unit/test_scraper.py (фрагмент)"
@pytest.mark.asyncio
async def test_patch_where_used() -> None:
    """Одна функція — два імені: news_hub.parser.parse_rbc_news і news_hub.scraper.parse_rbc_news."""
    fake = [make_raw()]
    with mock.patch("news_hub.parser.parse_rbc_news", return_value=fake) as where_defined:
        _, items = await scraper.fetch_one(fake_session("<html></html>"), URL, t0=0.0)
    assert (where_defined.called, items) == (False, [])          # scraper цю підміну не побачив

    with mock.patch("news_hub.scraper.parse_rbc_news", return_value=fake) as where_used:
        _, items = await scraper.fetch_one(fake_session("<html></html>"), URL, t0=0.0)
    where_used.assert_called_once_with("<html></html>")
    assert items == fake
```

Після патча `news_hub.parser` мок не викликано жодного разу, і `fetch_one` розібрав сторінку справжнім парсером (порожній `<html></html>` → `[]`). `make_raw()` — фабрика з [попереднього розділу](html_fixtures.md#factory).

??? question "Подумай: перша половина тесту не перевіряє, чи викликано мок, а лише дивиться на `items`. Яку помилку ти отримаєш, якщо написати її «наївно» — з `assert_called_once_with`?"
    Справжній прогін:

    ```python
    with mock.patch("news_hub.parser.parse_rbc_news", return_value=[make_raw()]) as fake:
        _, items = await scraper.fetch_one(fake_session("<html></html>"), URL, t0=0.0)
    fake.assert_called_once_with("<html></html>")
    ```

    ```text
    E           AssertionError: Expected 'parse_rbc_news' to be called once. Called 0 times.
    ```

    «Called 0 times» — головна ознака патча не в тому місці. Набагато гірше, коли тест **не** перевіряє виклик мока: тоді код тихо працює зі справжньою функцією, тест зелений, а ти думаєш, що перевірив логіку з підміною.

## Зміна 4: мок іншої функції того ж модуля { #mock-fetch-one }

Те саме правило діє, коли тест перевіряє `scrape_all_async` — склеювання результатів кількох сторінок без дублікатів. Мережа тут не потрібна взагалі, тож підміняємо цілий `fetch_one` там, де його шукає `scrape_all_async`, — у модулі `scraper`:

```python title="tests/unit/test_scraper.py (фрагмент)"
same = make_raw(url="https://www.rbc.ua/ukr/news/same.html")
other = make_raw(url="https://www.rbc.ua/ukr/news/other.html")

async def fake_fetch(session: object, url: str, t0: float) -> tuple[scraper.PageResult, list[scraper.RawNews]]:
    items = [same] if url.endswith("/a/") else [same, other]
    ...

with mock.patch("news_hub.scraper.fetch_one", side_effect=fake_fetch):
    outcome = await scraper.scrape_all_async(["https://x/a/", "https://x/b/"])
assert [p.count for p in outcome.pages] == [1, 2]
assert [n["url"] for n in outcome.news] == [same["url"], other["url"]]     # «same» — один раз
```

`side_effect` тут — не виняток, а **функція**: мок викликає її з тими самими аргументами і повертає її результат. Так «відповідь сторінки» залежить від `url`: сторінка `a` дає одну новину, сторінка `b` — дві, і одна з них та сама, що на сторінці `a`.

??? question "Подумай: `fetch_one` і `scrape_all_async` лежать в одному файлі. Навіщо тоді `mock.patch("news_hub.scraper.fetch_one")`, хіба не можна просто `scraper.fetch_one = fake_fetch`?"
    Можна — це та сама підміна, що в простому Python, і ім'я правильне: `scrape_all_async` шукає `fetch_one` у глобальних іменах модуля `scraper`. Але прибирати за собою довелося б вручну. `mock.patch` повертає справжню функцію навіть тоді, коли тест упав посередині, — тож підміна не протече в наступні тести.

## Результат { #result }

```text
$ pytest -q -p no:cacheprovider tests/unit/test_scraper.py
......                                                                   [100%]
6 passed in 0.33s
$ pytest -q -p no:cacheprovider --cov=news_hub tests/unit/test_scraper.py | grep scraper.py
news_hub/scraper.py         49      4      6      0    93%   91-94
```

Шість тестів: щасливий шлях, три помилки мережі, «patch where used» і склеювання сторінок. У кроці 4 `scraper.py` був покритий на 43%; шість мок-тестів дають 93%. Лишились рядки 91–94 — `scrape_sequential`: його виконують тести [фейкового сервера](fake_server.md). Що означають стовпчики звіту — у розділі [Звіт pytest-cov](coverage.md).

## Межа моку { #limits }

Мок перевіряє **твою логіку навколо** залежності: що ти робиш з відповіддю, з помилкою, з якими аргументами викликаєш. Але все, що робить сама залежність, під моком не виконується.

??? question "Подумай: `response.text` у нашому моку — `AsyncMock(return_value=html)`. Що робить справжній `resp.text()` такого, чого мок не робить?"
    Справжній `resp.text()` отримує з мережі **байти** і **декодує** їх у рядок за кодуванням із заголовка `Content-Type`. Мок одразу віддає готовий рядок: декодування немає. А ще під моком немає з'єднання, заголовків, які отримав сервер, справжнього статусу і справжнього тайм-ауту. Якщо помилка ховається в одному з цих місць, мок її не побачить у принципі — хоч скільки тестів напиши. У [наступному розділі](fake_server.md) саме так і станеться.

## Правило { #rule }

!!! tip "Правило"
    Мокай лише зовнішню межу (мережа, пошта, платежі, час), а не власний код. Патч ставиться на ім'я там, де його **шукає** код, що тестується: після `from .parser import parse_rbc_news` у `scraper.py` — це `news_hub.scraper.parse_rbc_news`, а не `news_hub.parser.parse_rbc_news`. Перевіряй, що мок викликано: «Called 0 times» — ознака патча не в тому місці.

## Підсумок { #summary }

1. **Мережа в тесті — погана ідея:** тест залежить від інтернету й чужого сервера, а помилкові гілки (403, тайм-аут) не відтворити на замовлення.
2. **Мок грає роль за сценарієм:** `MagicMock` для `async with`, `AsyncMock` для `await`, `side_effect` — щоб кинути виняток або відповісти функцією; `assert_called_once_with` — щоб перевірити аргументи.
3. **Залежність параметром мокати найпростіше:** `fetch_one(session, ...)` отримує мок сесії без жодного патча.
4. **`from X import f` створює нове ім'я.** `mock.patch` міняє одне ім'я в одному модулі — тому патч там, де ім'я шукають. І повертає справжнє значення сам, навіть якщо тест упав.
5. **Мок не бачить того, що робить сама залежність:** декодування, заголовків, статусу, тайм-ауту.

## Перевір себе { #check }

1. Чому для 403 виняток кидає `raise_for_status`, а для тайм-ауту — `session.get`?
2. Тест патчить `news_hub.parser.parse_rbc_news` і перевіряє `fake.assert_called_once()`. Що побачиш і що виправити?
3. Уяви модуль `news_hub/digest.py`, який робить `from news_hub import scraper` і викликає `scraper.scrape_all_async(...)`. Що патчити в тесті `digest`: `news_hub.digest.scrape_all_async` чи `news_hub.scraper.scrape_all_async`?
4. Чому `mock.patch` у `with` кращий за присвоєння `scraper.fetch_one = fake`?
5. Назви дві речі, які мок `ClientSession` не перевіряє.

??? success "Відповіді"

    1. Бо так поводиться справжня мережа: при 403 відповідь прийшла, і помилку кидає перевірка статусу; при тайм-ауті відповіді немає, і виняток летить із самого запиту.
    2. `AssertionError: Expected 'parse_rbc_news' to be called once. Called 0 times.` `scraper.py` має власне ім'я `parse_rbc_news`; патчити треба `news_hub.scraper.parse_rbc_news`.
    3. `news_hub.scraper.scrape_all_async`. Модуль `digest` не має власного імені `scrape_all_async`: він щоразу бере атрибут з об'єкта модуля `scraper`. Отже, ім'я шукають у `news_hub.scraper`. Правило те саме — «де шукають», — просто тут шукають в іншому модулі.
    4. `mock.patch` повертає справжнє значення навіть тоді, коли тест упав між підміною і поверненням. Ручне присвоєння легко «забути» повернути, і підміна протече в наступні тести.
    5. Будь-які дві з: декодування байтів у рядок, справжнє з'єднання, заголовки, які отримав сервер, справжній статус, справжній тайм-аут.

**Далі:** [Mock server на Python: локальний HTTP-сервер у тестах](fake_server.md) — що лежить між запитом і рядком HTML. Мок дав `scraper.py` 93% покриття, і всі шість тестів зелені. Але одна справжня сторінка з одним «битим» байтом досі валить увесь збір — і жоден мок цього не покаже.

---
title: "Mock server на Python: локальний HTTP-сервер у тестах"
description: "Як підняти локальний HTTP-сервер у тестах на Python через aiohttp TestServer: справжні заголовки, 403 і тайм-аут, коли він кращий за мок і де його межа."
---

# Mock server на Python: локальний HTTP-сервер у тестах

**Коротко.** Локальний сервер у тесті віддає справжні байти, заголовки й коди, тому знаходить помилки, яких мок не бачить: неправильне кодування, тайм-аут, відмову `403`. В `aiohttp` для цього є `TestServer`. Мок лишай для перевірки власної логіки навколо виклику.

> Крок 5 · розділ 4 з 7. Код: [`tests/integration/test_scraper_server.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_scraper_server.py), [`news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/scraper.py), [`tests/integration/test_async_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_async_api.py).
> Теорія: [Mock, stub і fake](../../07_testing/test_doubles.md); aiohttp — [Testing, `TestServer`](https://docs.aiohttp.org/en/stable/testing.html).
> Приклади до розділу: [`examples/testing/step05/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing/step05) (`plain_http_server.py`, `broken_bytes.py`, `gather_vs_queue.py`, `fakeredis_race.py`).

> **Що ти винесеш з цього розділу.** Ти піднімеш у тесті справжній HTTP-сервер на `127.0.0.1`, який віддає збережені сторінки, і пустиш на нього скрапер без жодної підміни. Цей тест знайде другу помилку кроку: одна сторінка з одним «битим» байтом валила весь збір, а мок цього не бачив і не міг побачити. Ти зрозумієш різницю між моком і фейком, навчишся вибирати між ними — і побачиш, що фейк теж має межу: гонку на fakeredis не видно, її показує лише справжній Redis.

## Задача { #task }

[Мок](mock_network.md) дав `scraper.py` 93% покриття, і всі шість тестів зелені. Але згадай, як він влаштований: `response.text` у ньому — `AsyncMock(return_value=html)`, тобто **вже готовий рядок**. Усе, що стоїть **між** запитом і рядком HTML, під моком не виконується:

- з'єднання і заголовки запиту;
- статус відповіді і `raise_for_status`;
- **декодування байтів** у рядок;
- тайм-аут.

Мок перевірив, що `fetch_one` робить з відповіддю. А чи вміє він її **отримати** — ні.

??? question "Подумай: справжня сторінка приходить з мережі байтами. Що може піти не так між «байти прийшли» і «рядок HTML готовий»?"
    Байти треба декодувати за кодуванням, яке сервер назвав у заголовку `Content-Type: text/html; charset=utf-8`. А сервер може збрехати: оголосити UTF-8, а надіслати сторінку, в якій трапився байт, неможливий в UTF-8 (обрізаний банер, вставка зі старої бази в cp1251, збій CDN). Тоді `bytes.decode("utf-8")` кидає `UnicodeDecodeError`. Мок цього не покаже: у ньому немає байтів, а отже, немає й декодування.

Треба запустити справжній `aiohttp` повністю — з'єднання, заголовки, байти, декодування, тайм-аути, — але без інтернету і без залежності від rbc.ua.

## Ідея: тренажер замість макета { #idea }

Пілот-курсант спершу вчиться на картонному макеті кабіни: де яка ручка, що натиснути при пожежі двигуна. Макет — як мок: ти сам кажеш «зараз пожежа», і перевіряєш, чи правильно реагуєш. Але як літак **поводиться** у відповідь на твої дії, макет не покаже.

Тому далі курсант сідає в льотний тренажер. Там справжні прилади, справжня фізика польоту, справжні відмови — але літак не злітає, і ніхто не ризикує. Помилку, яку на макеті не видно (ручку потягнув правильно, але надто різко), тренажер покаже.

| Навчання пілота | Тести скрапера |
|---|---|
| картонний макет: ти сам кажеш, що сталося | **мок** `ClientSession`: тест сам вирішує, що «відповіла мережа» |
| тренажер: справжні прилади, але на землі | **фейк**: справжній HTTP-сервер, але на `127.0.0.1` |
| справжній політ | rbc.ua в інтернеті |
| тренажер теж щось спрощує | фейк має межі: fakeredis не показує гонок ([нижче](#fakeredis-limit)) |

**Фейк** (англ. *fake* — «підробка») — справжня, але спрощена реалізація залежності, що працює локально. Не «відповідає за сценарієм», а **поводиться** як справжня: на HTTP-запит повертає HTTP-відповідь з байтами, заголовками і статусом.

## Спершу — простий Python { #plain-python }

Свій «сайт» можна підняти самою стандартною бібліотекою: `http.server` віддає байти, `urllib` їх забирає. Зробимо дві сторінки: правильну і з байтом `0xff` наприкінці (`examples/testing/step05/plain_http_server.py`):

```python
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

PAGES = {"/good/": "<p>Новина</p>".encode(), "/broken/": "<p>Новина</p>".encode() + b"<p>\xff</p>"}


class Site(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = PAGES.get(self.path, b"")
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:      # без рядка журналу на кожен запит
        pass


server = HTTPServer(("127.0.0.1", 0), Site)          # порт 0 — будь-який вільний
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}"
print("сервер:", base)

for path in ("/good/", "/broken/"):
    raw = urllib.request.urlopen(base + path).read()
    print(f"{path:9} {len(raw)} байтів", end="  ")
    try:
        print("decode():", raw.decode("utf-8"))
    except UnicodeDecodeError as error:
        print(f"decode(): {type(error).__name__}; decode(errors='replace'): {raw.decode('utf-8', errors='replace')}")
server.shutdown()
```

```text
сервер: http://127.0.0.1:39115
/good/    19 байтів  decode(): <p>Новина</p>
/broken/  27 байтів  decode(): UnicodeDecodeError; decode(errors='replace'): <p>Новина</p><p>�</p>
```

Номер порту в тебе буде інший: `0` просить у системи будь-який вільний.

??? question "Подумай: що з цього саморобного сервера незручно тягнути в кожен тест скрапера?"
    - **Потік і зупинка вручну:** `threading.Thread`, `serve_forever`, `shutdown` — забудеш `shutdown`, і порт лишиться зайнятим до кінця прогону.
    - **Синхронний сервер:** `http.server` обслуговує запити по одному, тож «дві повільні сторінки одночасно» на ньому не перевіриш — а саме це обіцяє `scrape_all_async`.
    - **Ручні маршрути:** словник `PAGES` і `if` у `do_GET` замість нормальної маршрутизації.

    Ідея правильна — справжні байти через справжнє з'єднання, — а оформлення громіздке. У `aiohttp` для цього є готовий `TestServer`: асинхронний, з маршрутами, і зупиняється сам наприкінці `async with`.

А другий рядок виводу — вже відповідь на «Подумай» із [задачі](#task): `decode()` на сторінці з `0xff` кидає `UnicodeDecodeError`, а `errors="replace"` ставить замість поганого байта символ `�` і зберігає решту тексту.

## Зміна: сервер на `127.0.0.1` з фікстур { #test-server }

Фікстура `site` піднімає сервер з `aiohttp.test_utils` і віддає сторінки з `tests/fixtures/` ([збережені сторінки](html_fixtures.md)). `scrape_all_async` і `fetch_one` працюють проти нього **без жодної підміни** — змінюється лише адреса:

```python title="tests/integration/test_scraper_server.py (фрагмент)"
DELAY = 0.3          # «повільна» сторінка — щоб побачити різницю між gather і чергою
SEEN_AGENTS = web.AppKey("seen_agents", list[str])     # які User-Agent побачив сервер


@pytest_asyncio.fixture
async def site(html: Callable[[str], str]) -> AsyncIterator[TestServer]:
    seen_agents: list[str] = []

    async def page(name: str, request: web.Request) -> web.Response:
        seen_agents.append(request.headers.get("User-Agent", ""))
        return web.Response(text=html(name), content_type="text/html")

    async def feed(request: web.Request) -> web.Response:
        return await page("rbc_newsline_item", request)

    async def slow(request: web.Request) -> web.Response:
        await asyncio.sleep(DELAY)
        return await page("demo_newsline", request)

    async def forbidden(request: web.Request) -> web.Response:
        return web.Response(status=403, text="<h1>403 Forbidden</h1>", content_type="text/html")

    async def broken_bytes(request: web.Request) -> web.Response:       # сервер обіцяє UTF-8, а байт 0xff — ні
        body = html("rbc_newsline_item").encode() + b"<p>\xff</p>"
        return web.Response(body=body, content_type="text/html", charset="utf-8")

    app = web.Application()
    app.router.add_get("/ukr/news/", feed)
    app.router.add_get("/slow-1/", slow)
    app.router.add_get("/slow-2/", slow)
    app.router.add_get("/forbidden/", forbidden)
    app.router.add_get("/broken/", broken_bytes)
    app[SEEN_AGENTS] = seen_agents
    async with TestServer(app) as server:       # вільний порт на 127.0.0.1
        yield server


def urls(server: TestServer, *paths: str) -> list[str]:
    return [str(server.make_url(path)) for path in paths]
```

Прочитаймо по шматках:

| Запис | Що означає |
|---|---|
| `@pytest_asyncio.fixture` | async-фікстура: код до `yield` — старт сервера, після — зупинка |
| `TestServer(app)` | справжній HTTP-сервер aiohttp на вільному порту `127.0.0.1` |
| `server.make_url("/ukr/news/")` | `http://127.0.0.1:<порт>/ukr/news/` |
| `web.AppKey(...)` | типізований ключ для даних у `web.Application`: сюди сервер записує, що він побачив |
| `html(name)` | фікстура з кореневого `conftest.py`: вміст `tests/fixtures/<name>.html` |

П'ять маршрутів — п'ять ситуацій, які справжній rbc.ua показав би лише випадково: звичайна сторінка, дві повільні, 403 і сторінка з битим байтом. Тепер вони трапляються щоразу, коли тест попросить.

Мок і фейк поруч:

| | Мок (`unit/test_scraper.py`) | Фейк (`integration/test_scraper_server.py`) |
|---|---|---|
| що підміняється | `session.get`, `resp.text` | лише адреса сайту |
| HTTP-з'єднання, заголовки | ні | так |
| статус і `raise_for_status` | задає тест (`side_effect`) | справжній статус 403 |
| байти → рядок | ні: рядок готовий | так: `resp.text()` декодує |
| тайм-аут | виняток задає тест | справжній `ClientTimeout` |
| шар | unit (0.22–0.33 с на 6 тестів) | integration (1.05 с на 5 тестів) |

??? question "Подумай: фейковий сервер — на `127.0.0.1`, без інтернету. Чому ж ці тести лежать в `integration/`, а не в `unit/`?"
    Бо в них є справжній зовнішній ресурс: HTTP-сервер і справжнє з'єднання через мережевий стек системи. «Unit» у цьому проєкті означає «без бази, Redis і мережі», а локальна мережа — теж мережа. До того ж ці тести повільніші: два з них навмисно чекають по 0.3 с.

## Результат: друга знахідка { #finding }

Перший же прогін знайшов помилку, якої мок не бачив. Відтворимо її окремим скриптом, який сам піднімає сервер з двома сторінками (`examples/testing/step05/broken_bytes.py`, з папки кроку: `PYTHONPATH=. python ../../examples/testing/step05/broken_bytes.py`):

```python
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer

from news_hub import scraper

HERE = Path(__file__).parent
FEED = (HERE / "rbc_newsline_item.html").read_bytes()


async def good(request: web.Request) -> web.Response:
    return web.Response(body=FEED, content_type="text/html", charset="utf-8")


async def broken(request: web.Request) -> web.Response:
    return web.Response(body=FEED + b"<p>\xff</p>", content_type="text/html", charset="utf-8")


async def main() -> None:
    app = web.Application()
    app.router.add_get("/good/", good)
    app.router.add_get("/broken/", broken)
    async with TestServer(app) as server:
        async with aiohttp.ClientSession() as session, session.get(server.make_url("/broken/")) as resp:
            try:
                await resp.text()                                   # так було до кроку 5
            except UnicodeDecodeError as error:
                print(f"resp.text(): {type(error).__name__}; це aiohttp.ClientError? "
                      f"{isinstance(error, aiohttp.ClientError)}")
        try:
            outcome = await scraper.scrape_all_async([str(server.make_url(p)) for p in ("/broken/", "/good/")])
            print("scrape_all_async:", [(urlsplit(p.url).path, p.count, p.error) for p in outcome.pages])
        except Exception as error:
            print("scrape_all_async:", type(error).__name__)

asyncio.run(main())
```

??? question "Подумай: `fetch_one` кроку 4 ловить `aiohttp.ClientError` і `asyncio.TimeoutError`. Що станеться з `/good/`, якщо `/broken/` кине `UnicodeDecodeError`?"
    Запуск з папки кроку 4 і з папки кроку 5:

    ```text title="news_hub кроку 4"
    resp.text(): UnicodeDecodeError; це aiohttp.ClientError? False
    scrape_all_async: UnicodeDecodeError
    ```

    ```text title="news_hub кроку 5"
    resp.text(): UnicodeDecodeError; це aiohttp.ClientError? False
    scrape_all_async: [('/broken/', 1, None), ('/good/', 1, None)]
    ```

    `UnicodeDecodeError` — не `aiohttp.ClientError`, тож `except` у `fetch_one` його не ловив. Виняток вилітав з корутини, `asyncio.gather` передавав його нагору — і **весь** `scrape_all_async` падав. Новина зі сторінки `/good/`, яка завантажилась чудово, губилась разом з рештою. Одна сторінка з одним байтом — і користувач отримує 500 замість новин з шести справних сторінок.

Покроково — що відбувалось у кроці 4 і що відбувається тепер:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. gather: /broken/ і /good/ одночасно"]
        direction LR
        G1["fetch_one /broken/"] ~~~ G2["fetch_one /good/<br>1 новина"]
    end
    subgraph S2 ["2. крок 4: resp.text()"]
        direction LR
        A1["байт 0xff"] --> A2["UnicodeDecodeError"] --> A3{"ClientError або<br>TimeoutError?"}
        A3 -- ні --> A4["виняток летить<br>з gather"]
    end
    subgraph S3 ["3. крок 4: результат"]
        direction LR
        R1["scrape_all_async падає<br>новини /good/ втрачено"]
    end
    subgraph S4 ["2'. крок 5: resp.text(errors='replace')"]
        direction LR
        B1["байт 0xff"] --> B2["символ заміни"] --> B3["parse_rbc_news<br>1 новина"]
    end
    subgraph S5 ["3'. крок 5: результат"]
        direction LR
        R2["обидві сторінки<br>count=1, error=None"]
    end
    S1 --> S2 --> S3
    S1 --> S4 --> S5

    class G1,G2,A1,B1 step
    class A2 error
    class A3 decision
    class A4,R1 error
    class B2 warning
    class B3 step
    class R2 success
```

Виправлення — один аргумент:

```diff title="news_hub/scraper.py: fetch_one"
-            html = await resp.text()
+            html = await resp.text(errors="replace")   # один битий байт ≠ втрачена сторінка
```

`errors="replace"` — той самий параметр, що в `bytes.decode` з [простого Python](#plain-python): поганий байт стає символом `�`, решта сторінки — звичайним текстом, і парсер знаходить у ній новину.

??? question "Подумай: а чи не краще додати `UnicodeDecodeError` у `except` і зробити з нього `error` сторінки, як з 403?"
    Тоді сторінка не валила б збір, але **губила б свої новини**: `count=0, error="UnicodeDecodeError: ..."`. А в ній, крім одного байта, усе правильно — і заголовки, і посилання. `errors="replace"` зберігає новини, бо проблема в одному символі, а не в усій сторінці. Помилкою сторінки варто робити те, після чого читати нічого: 403, тайм-аут, обрив з'єднання.

Під моком цієї помилки не видно в принципі: декодування там немає. Тести кроку 5 на коді кроку 4 це підтверджують — усі шість мок-тестів зелені, падає лише фейковий:

```text
FAILED tests/integration/test_scraper_server.py::test_undecodable_page_does_not_kill_scrape
E       UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position 1080: invalid start byte
```

## Що ще перевіряє фейк { #more-tests }

Крім битих байтів, фейк перевіряє ще чотири речі, які під моком задає сам тест:

| Тест | Що доводить |
|---|---|
| `test_real_http_round_trip` | запит справді пройшов, а сервер побачив `User-Agent` з `scraper.HEADERS` |
| `test_403_is_page_error_others_survive` | справжній 403 → `error` у своєї сторінки, друга сторінка зберегла новину |
| `test_gather_is_concurrent_queue_is_not` | дві «повільні» сторінки: `gather` швидший за `2 × DELAY`, черга — ні |
| `test_timeout_is_page_error` | справжній `ClientTimeout` спрацьовує і стає `error` сторінки |

```python title="tests/integration/test_scraper_server.py (фрагмент)"
@pytest.mark.asyncio
async def test_real_http_round_trip(site: TestServer) -> None:
    outcome = await scraper.scrape_all_async(urls(site, "/ukr/news/"))
    assert [(p.count, p.error) for p in outcome.pages] == [(1, None)]
    assert outcome.news[0]["datetime"] == "02:06"
    assert site.app[SEEN_AGENTS] == [scraper.HEADERS["User-Agent"]]        # заголовки справді пішли
```

У моку ми перевіряли, що `session.get` **викликали** з `headers=HEADERS`. Тут перевіряємо, що сервер ці заголовки **отримав**. Різниця тонка, але справжня: між викликом і сервером стоїть `aiohttp`, і якби він, скажімо, не передав заголовок, мок був би зеленим, а фейк — червоним.

### Асинхронність, перевірена тестом { #gather }

У [кроці 1](../01_fastapi_basics/async_measurements.md) ми вимірювали `gather` проти черги вручну, на справжньому rbc.ua. Тепер це перевіряє тест, а не людина з секундоміром:

```python title="tests/integration/test_scraper_server.py (фрагмент)"
@pytest.mark.asyncio
async def test_gather_is_concurrent_queue_is_not(site: TestServer) -> None:
    pages = urls(site, "/slow-1/", "/slow-2/")
    together = await scraper.scrape_all_async(pages)
    one_by_one = await scraper.scrape_sequential(pages)
    assert together.total_time < 2 * DELAY <= one_by_one.total_time
    assert len(together.news) == len(one_by_one.news) == 2          # обидві сторінки — ті самі 2 новини
```

??? question "Подумай: дві сторінки, кожна відповідає через 0.3 с. Скільки займе `gather`, а скільки — черга?"
    `gather` — приблизно 0.3 с: обидва запити чекають одночасно. Черга — приблизно 0.6 с: другий запит починається, лише коли закінчився перший. Запуск (`examples/testing/step05/gather_vs_queue.py`):

    ```text
    gather: 0.30 с, по черзі: 0.60 с, новин: 2 і 2
    ```

    Тест не порівнює з точними числами (на повільній машині буде 0.31 і 0.62), а лише з межею `2 × DELAY`. Так він стабільний і водночас ловить головне: якщо хтось «оптимізує» `scrape_all_async` у цикл з `await`, тест упаде.

### Тайм-аут без очікування { #timeout }

Тайм-аут у `fetch_one` — 15 с, а чекати 15 с у тесті не годиться. Тест підміняє `ClientTimeout` там, де його шукає `fetch_one` (те саме [«patch where used»](mock_network.md#patch-where-used)), через `monkeypatch`:

```python title="tests/integration/test_scraper_server.py (фрагмент)"
@pytest.mark.asyncio
async def test_timeout_is_page_error(site: TestServer, monkeypatch: pytest.MonkeyPatch) -> None:
    """Тайм-аут 15 с у тесті не чекаємо: підміняємо ClientTimeout там, де його шукає fetch_one."""
    real_timeout = scraper.aiohttp.ClientTimeout
    monkeypatch.setattr(scraper.aiohttp, "ClientTimeout", lambda total: real_timeout(total=DELAY / 3))
    outcome = await scraper.scrape_all_async(urls(site, "/slow-1/"))
    assert outcome.pages[0].error is not None and outcome.pages[0].error.startswith("TimeoutError")
```

`fetch_one` пише `aiohttp.ClientTimeout(total=15)` — шукає ім'я `ClientTimeout` в об'єкті модуля `aiohttp`. Тест підміняє його на функцію, що повертає справжній `ClientTimeout`, але на 0.1 с замість 15. Повільна сторінка відповідає через 0.3 с — і справжній механізм тайм-ауту aiohttp спрацьовує.

`monkeypatch.setattr` — вбудована фікстура pytest: як `mock.patch`, але повертає старе значення сама після тесту. `scraper.aiohttp` — це той самий об'єкт модуля `aiohttp`, тому підміна діє глобально до кінця тесту; на сусідні тести вона не впливає.

??? question "Подумай: це теж підміна. Чим тоді цей тест кращий за мок, де `session.get.side_effect = asyncio.TimeoutError()`?"
    Мок **оголошує** тайм-аут: «уяви, що він стався». Тут тайм-аут **стається**: aiohttp справді чекає відповіді, справді рахує час і справді перериває запит. Ми змінили лише число — 0.1 с замість 15, — а весь механізм справжній. Якби, наприклад, `timeout` випадково не передавався в `session.get`, мок цього не помітив би, а цей тест чекав би 0.3 с і отримав би відповідь замість тайм-ауту.

## Межа фейку: fakeredis і гонка { #fakeredis-limit }

Тренажер — не політ. Фейк теж щось спрощує, і треба знати, що саме.

Інтеграційні тести застосунку працюють на **fakeredis** — Redis у пам'яті процесу. Він підтримує ті самі команди, що й справжній, але з однією важливою різницею: fakeredis виконує команду одразу і **не віддає керування** циклу подій. Справжній клієнт Redis надсилає команду мережею і, поки чекає відповіді, віддає керування іншим корутинам.

??? question "Подумай: лічильник «прочитати значення → додати 1 → записати» викликають 10 корутин одночасно. Що буде на fakeredis і що на справжньому Redis?"
    Перевіримо (`examples/testing/step05/fakeredis_race.py`): «наївний» лічильник з двох команд (`GET`, потім `SET`) проти однієї атомарної `INCR`, по 10 одночасних викликів.

    ```python
    import asyncio
    import sys

    import fakeredis
    from redis.asyncio import Redis


    async def naive_hit(redis: Redis, key: str) -> None:     # прочитати → +1 → записати
        count = int(await redis.get(key) or 0) + 1
        await redis.set(key, count)


    async def run(redis: Redis) -> tuple[str, str]:
        await redis.delete("naive", "atomic")
        await asyncio.gather(*(naive_hit(redis, "naive") for _ in range(10)))
        await asyncio.gather(*(redis.incr("atomic") for _ in range(10)))
        result = (await redis.get("naive"), await redis.get("atomic"))
        await redis.aclose()
        return result

    print("fakeredis:     naive, atomic =", asyncio.run(run(fakeredis.FakeAsyncRedis(decode_responses=True))))
    if len(sys.argv) > 1:
        print("Redis-сервер:  naive, atomic =", asyncio.run(run(Redis.from_url(sys.argv[1], decode_responses=True))))
    ```

    ```text
    $ python fakeredis_race.py redis://localhost:6379/15
    fakeredis:     naive, atomic = ('10', '10')
    Redis-сервер:  naive, atomic = ('3', '10')
    ```

    На fakeredis «наївний» лічильник дорахував до 10: гонки не видно. На справжньому Redis 7 — 3. Три прогони поспіль дали 3, 2 і 3: число залежить від машини й випадку, але майже ніколи не 10.

Чому так: поки корутина A чекає відповіді на `GET`, корутина B встигає надіслати свій `GET` і прочитати **те саме** значення. Обидві додають 1 і записують однакове число — один виклик «зникає»:

```mermaid
sequenceDiagram
    participant A as корутина A
    participant B as корутина B
    participant R as Redis-сервер
    A->>R: GET naive
    B->>R: GET naive
    R-->>A: 0
    R-->>B: 0
    A->>R: SET naive 1
    B->>R: SET naive 1
    Note over R: два виклики, лічильник 1
    A->>R: INCR atomic
    B->>R: INCR atomic
    R-->>A: 1
    R-->>B: 2
    Note over R: одна команда, гонки немає
```

Це прямо стосується rate limit з кроку 4. Його тест на одночасних запитах ([`httpx.AsyncClient`](async_client.md#rate-limit)) зелений на fakeredis — але він був би зеленим і з «наївним» лічильником. Ми перевірили це, підставивши в `RateLimiter.hit` лічильник з `GET`, потім `SET`, і запустивши той самий тест на обох Redis:

```text
== fakeredis
1 passed in 0.08s
== TEST_REDIS_URL=redis://…/15
E       assert [422, 422, 42...422, 422, ...] == [422, 422, 42...422, 429, ...]
E         At index 5 diff: 422 != 429
1 failed in 0.17s
```

На справжньому Redis «наївний» ліміт пропустив усі 10 запитів замість 5. Тому атомарність rate limit доводить **лише** прогін з `TEST_REDIS_URL` — про це сказано в docstring тесту, і так ці тести запускає CI у [кроці 12](../12_ci_cd/index.md).

## Як обрати підміну { #choose }

Тепер у нас три інструменти: мок, фейк і справжній сервер. Як вибрати для конкретної залежності:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"залежність — твій код?<br>парсер, модель, репозиторій"}
    Q2{"є локальний аналог?<br>SQLite, fakeredis, TestServer"}
    Q3{"перевіряєш гонки чи<br>SQL конкретної бази?"}
    R1["виклич справжній<br>не мокай"]
    R2["мок лише на зовнішній межі<br>мережа, email, платежі, час"]
    R3["фейк у звичайному прогоні"]
    R4["справжній сервер<br>TEST_DATABASE_URL, TEST_REDIS_URL"]

    Q1 -- так --> R1
    Q1 -- ні --> Q2
    Q2 -- ні --> R2
    Q2 -- так --> Q3
    Q3 -- ні --> R3
    Q3 -- так --> R4

    class Q1,Q2,Q3 decision
    class R1,R3,R4 success
    class R2 warning
```

У `news_hub` це виглядає так:

- парсер і модель — справжні завжди;
- `aiohttp` у unit-тестах — мок, в integration — проти `TestServer`;
- база — SQLite у пам'яті, а для SQL PostgreSQL — `TEST_DATABASE_URL`;
- Redis — fakeredis, а для гонок — `TEST_REDIS_URL`.

Справжній прогін на PostgreSQL 16 і Redis 7 (обидва в Docker):

```text
$ TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test \
  TEST_REDIS_URL=redis://localhost:6379/15 pytest -q -p no:cacheprovider
92 passed in 9.84s
```

## Правило { #rule }

!!! tip "Правило"
    Мок перевіряє твою логіку навколо залежності, фейк — що твій код справді працює з нею. Коли між запитом і результатом є обробка (декодування, заголовки, тайм-аути), потрібен фейк. І знай межу фейку: те, чого він не вміє (гонки на fakeredis), доводить лише справжній сервер.

## Підсумок { #summary }

1. **Фейк поводиться, а не відповідає за сценарієм:** `TestServer` на `127.0.0.1` віддає справжні байти, заголовки і статуси.
2. **Друга знахідка:** сторінка з одним невалідним байтом UTF-8 валила весь збір, бо `UnicodeDecodeError` — не `aiohttp.ClientError`. Виправлення — `resp.text(errors="replace")`.
3. **Фейк перевіряє те, що мок лише оголошує:** заголовки, які отримав сервер, справжній 403, справжній тайм-аут, справжню одночасність `gather`.
4. **Межа фейку:** fakeredis не віддає керування циклу подій, тож гонок на ньому не буває. Атомарність доводить лише справжній Redis.
5. **Вибір:** свій код — справжній; є локальний аналог — фейк; гонки й SQL конкретної бази — справжній сервер; інакше — мок на зовнішній межі.

## Перевір себе { #check }

1. Назви дві речі, які перевіряє фейковий сервер і не перевіряє мок `ClientSession`.
2. Чому `UnicodeDecodeError` губив новини **всіх** сторінок, а не лише битої?
3. Чому виправлення — `errors="replace"`, а не ще один `except`?
4. Тест rate limit на одночасних запитах зелений. Чому цього недостатньо, щоб сказати «ліміт атомарний»?
5. Яку підміну обрати для SMTP-сервера, що надсилає листи, і чому?

??? success "Відповіді"

    1. Будь-які дві з: декодування байтів, заголовки, які справді отримав сервер, справжній статус 403, справжній тайм-аут, справжня одночасність запитів.
    2. `fetch_one` не ловив його (це не `aiohttp.ClientError`), і `asyncio.gather` передавав виняток нагору — увесь `scrape_all_async` падав, і результати решти сторінок губились разом з ним.
    3. `except` зробив би з битої сторінки `error` з нулем новин. А в ній неправильний лише один байт: `errors="replace"` зберігає всі її новини.
    4. На fakeredis гонки не буває в принципі: той самий тест пройшов би і з «наївним» лічильником. Атомарність доводить лише прогін зі справжнім Redis (`TEST_REDIS_URL`).
    5. Є локальні фейки SMTP (сервер у пам'яті, що збирає листи), але найчастіше досить мока на зовнішній межі: функція «надіслати лист» — це межа, і тест перевіряє, що її викликано з правильним адресатом і текстом. Справжній SMTP у тестах не потрібен: лист піде справжній людині.

**Далі:** [httpx AsyncClient у тестах: паралельні запити до FastAPI](async_client.md) — тест і застосунок в одному циклі подій. Ми щойно сказали, що тест rate limit шле запити **одночасно**. Але `TestClient`, яким ми тестуємо API з кроку 2, так не вміє. Час познайомитися з асинхронним клієнтом.

**Офіційна документація:** [http.server](https://docs.python.org/3/library/http.server.html) — простий сервер для тестів; [pytest: Fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html) — підготовка даних.

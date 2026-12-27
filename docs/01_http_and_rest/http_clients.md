---
title: "Python requests, httpx чи aiohttp: що обрати, приклади"
description: "Порівняння requests, httpx і aiohttp на прикладах: GET-запит, тайм-аут, повтори, пул з'єднань, багато запитів одночасно і тестування HTTP-клієнта."
---

# Python requests, httpx чи aiohttp: що обрати, приклади

**Коротко.** Для простого скрипта бери `requests`, для асинхронного застосунку на FastAPI – `httpx`, для великої кількості одночасних запитів підійде й `aiohttp`. З будь-яким клієнтом завжди став тайм-аут: у `requests` його немає за замовчуванням, і програма може чекати відповіді без кінця.

> **Що ти винесеш з цього розділу.** Досі наш сервер лише відповідав. Тепер він сам піде до чужих серверів. Ти побачиш, що ховається за одним рядком `requests.get(url)`, де саме запит може зависнути чи впасти і як цьому запобігти. Ти зможеш обрати між `requests`, `httpx` і `aiohttp` і написати клієнт, який не підведе News Hub уночі.

## Історія: збирач, який то повільний, то вічний { #problem }

Дмитро пише для News Hub збирач новин. Він має забирати сторінки з чужого новинного сайту. Поки сторінок сім, але Дмитро хоче двадцять, а згодом сотні.

Перша версія Дмитра — звичайний цикл:

```python
pages = []
for url in urls:
    pages.append(requests.get(url).json())
```

На ноутбуці все працює. А далі починаються дивні речі:

1. **Повільно.** Двадцять сторінок, кожна відповідає за пів секунди, і збір триває десять секунд.
2. **Вічно.** Одного разу сайт «задумався», і збір не закінчився взагалі. Не впав з помилкою, а просто стояв, доки Дмитро не перезапустив сервер.
3. **Мовчки неправильно.** Одна сторінка зникла з сайту, і програма впала з `KeyError: 'title'` десь далеко від запиту.

Дмитро питає знайомих програмістів. Один радить: «Візьми `asyncio.gather`, відправ усі запити одночасно». Інший каже: «Просто додай повтори». Третій: «`requests` застарів, бери `httpx`. Чи `aiohttp`?»

Хто з них правий і що саме треба змінити? Чужий сервер не обіцяє нічого: може не відповісти зовсім, відповідати по байту, повернути `503`, перенаправити, надіслати текст у Windows-1251 чи файл на 200 МБ. Усі ці випадки ми відтворимо на локальному сервері, без інтернету. А [наприкінці](#solution) ти сам збереш збирач, який витримає їх усі.

## Ідея на високому рівні: кур'єр з листом { #mental-model }

У розділі [HTTP-запит зсередини](http_anatomy.md) ми домовились: HTTP-запит — це лист. HTTP-клієнт — це **кур'єрська служба**, яка цей лист доставляє і приносить відповідь.

??? question "Подумай: що має зробити кур'єр, щоб доставити лист і повернутися з відповіддю? Де він може застрягти?"
    Приблизно такі кроки:

    1. **Взяти машину в гаражі.** Якщо всі машини в роботі — чекати, доки якась повернеться.
    2. **Доїхати до адресата.** Знайти адресу на мапі, проїхати дорогою, показати посвідчення на вході. Адресата може не бути вдома, а дорога може бути перекрита.
    3. **Віддати лист.**
    4. **Чекати відповідь.** Адресат може писати її годину. Або диктувати по слову раз на хвилину.
    5. **Принести відповідь і прочитати її.** Вона може бути відмовою («такого тут немає») або написана незнайомою мовою.

    На кожному кроці потрібне своє правило «скільки чекати». І на кожному свій вид невдачі.

Справжній HTTP-клієнт робить ті самі п'ять кроків. На кожному свій тайм-аут і свій виняток:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph K1["1. взяти з'єднання з пулу"]
        direction LR
        P1["client.get('/news')"] --> P2{"є вільне<br>з'єднання?"}
        P2 -- ні --> P3["чекати на пул<br>PoolTimeout"]
    end
    subgraph K2["2. з'єднатися: DNS → TCP → TLS"]
        direction LR
        C1["127.0.0.1:8741"] --> C2["ConnectError<br>ConnectTimeout, SSLError"]
    end
    subgraph K3["3. надіслати запит"]
        direction LR
        W1["GET /news HTTP/1.1<br>заголовки, тіло"] --> W2["WriteTimeout"]
    end
    subgraph K4["4. чекати й читати відповідь"]
        direction LR
        R1["статус + заголовки<br>тіло частинами"] --> R2["ReadTimeout<br>між байтами"]
    end
    subgraph K5["5. розібрати"]
        direction LR
        D1{"raise_for_status():<br>2xx?"} -- так --> D2["bytes → str → json()"]
        D1 -- ні --> D3["HTTPStatusError"]
    end
    K1 --> K2 --> K3 --> K4 --> K5

    class P1,C1,W1,R1 step
    class P2,D1 decision
    class P3,W2,R2 warning
    class C2,D3 error
    class D2 success
```

Кілька нових слів:

- **DNS** — перетворює ім'я сайту на IP-адресу. Як знайти адресу на мапі.
- **TCP** — надійний канал між двома програмами. Встановлюється «рукостисканням»: три повідомлення туди й назад.
- **TLS** — шифрування для `https`. Ще одне рукостискання, під час якого клієнт перевіряє сертифікат сервера. Як посвідчення на вході.
- **Пул з'єднань** — «гараж» клієнта: вже відкриті з'єднання, які клієнт тримає й віддає наступним запитам.

Що варто запам'ятати з цієї схеми:

- **Крок 1 є лише у клієнта з пулом.** `requests.Session`, `httpx.Client`, `aiohttp.ClientSession` тримають відкриті з'єднання. Якщо з'єднання вже є, кроку 2 немає зовсім.
- **Крок 2 — найдорожчий.** Нове з'єднання — це DNS, рукостискання TCP і для `https` ще рукостискання TLS: кілька обмінів «туди й назад» до першого байта запиту.
- **Кроки 4 і 5 — окремі.** Статус приходить раніше за тіло. Бібліотека може повернути відповідь, а тіло ще тільки йде мережею.
- **`404` чи `503` — не виняток.** Запит відбувся, відповідь прийшла. Виняток буде лише після `raise_for_status()` (крок 5 схеми).

Тепер видно, чому `requests.get(url)` лише **виглядає** як виклик функції. Насправді це DNS, TCP, TLS, очікування, читання тіла й декодування. На кожному кроці щось може піти не так. І тоді або програма зависає назавжди, або один збій валить увесь збір, або повтор створює дубль замовлення. Усі три сценарії ми побачимо наживо.

Три бібліотеки, між якими обирає Дмитро, — три кур'єрські служби з різним характером. Головна різниця між ними — **модель роботи**. Синхронний клієнт поки чекає відповідь, тримає весь потік: нічого іншого цей потік не робить. Асинхронний клієнт на час очікування віддає керування циклу подій, і той встигає обслужити інші задачі.

| | `requests` | `httpx` | `aiohttp` |
|---|---|---|---|
| модель | синхронна: потік чекає відповідь | синхронна (`Client`) і асинхронна (`AsyncClient`), той самий інтерфейс | лише асинхронна (`ClientSession`) |
| клієнт з пулом | `requests.Session` | `httpx.Client` / `httpx.AsyncClient` | `aiohttp.ClientSession` |
| у `async def` FastAPI | блокує цикл подій ([виміри](../tutorials/01_fastapi_basics/async_measurements.md)) | `AsyncClient` — так | так |

Решта відмінностей (тайм-аути, перенаправлення, кодування, винятки) — дрібніші, але саме вони кусаються. Їх ти побачиш на кожному кроці.

## Крок 1. Перший запит трьома бібліотеками { #basics }

Код — у [`examples/http_clients`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/http_clients). Кожен скрипт сам запускає у фоновому потоці «чужий сайт» [`server.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/server.py). Це FastAPI + uvicorn на `127.0.0.1:8741` з адресами на всі випадки життя: `/news`, `/slow`, `/flaky`, `/old-news`, `/cp1251`, `/big` тощо.

Почнемо з найпростішого: попросити список новин і одну новину, якої немає.

```python title="basics.py (фрагмент)"
response = requests.get(f"{BASE}/news", timeout=5)
print(response.status_code, response.headers["content-type"], response.json())
missing = requests.get(f"{BASE}/news/42", timeout=5)
print("404 без винятку:", missing.status_code, missing.ok, missing.json())
missing.raise_for_status()                                   # → requests.HTTPError

with httpx.Client(base_url=BASE) as client:                  # base_url: далі лише шляхи
    client.get("/news/42").raise_for_status()                # → httpx.HTTPStatusError

async with aiohttp.ClientSession(base_url=BASE) as session:
    async with session.get("/news") as resp:                 # відповідь — контекстний менеджер
        print(resp.status, resp.content_type, await resp.json())   # тіло читаємо через await
```

Порядково:

- `requests.get(...)` — синхронний виклик: програма стоїть, доки не прийде відповідь.
- `httpx.Client(base_url=BASE)` — клієнт, який пам'ятає початок адреси. Далі пишемо лише шляхи.
- `aiohttp.ClientSession` — асинхронний клієнт. І сама відповідь, і читання тіла тут через `async with` та `await`.
- `raise_for_status()` — «якщо статус не 2xx, кинь виняток».

??? question "Подумай: сервер відповів `404`. Кине `requests.get` виняток чи поверне відповідь?"
    Поверне відповідь. Ось вивід:

    ```text
    --- requests (синхронний)
    200 application/json [{'id': 1, 'title': 'Ціни на пальне'}, {'id': 2, 'title': 'Погода в Києві'}]
    404 без винятку: 404 False {'detail': 'новину 42 не знайдено'}
    raise_for_status → HTTPError — 404 Client Error: Not Found for url: http://127.0.0.1:8741/news/42
    User-Agent: python-requests/2.34.2
    params= → http://127.0.0.1:8741/echo?district=%D0%9F%D0%BE%D0%B4%D1%96%D0%BB&limit=5
    json= → application/json 49 b'{"title": "\\u041f\\u0440\\u0438\\u0432\\u0456\\u0442"}'
    --- httpx.Client (синхронний)
    200 HTTP/1.1 [{'id': 1, 'title': 'Ціни на пальне'}, {'id': 2, 'title': 'Погода в Києві'}]
    raise_for_status → HTTPStatusError 404 {'detail': 'новину 42 не знайдено'}
    User-Agent: python-httpx/0.29.0
    json= → application/json 24 b'{"title":"\xd0\x9f\xd1\x80\xd0\xb8\xd0\xb2\xd1\x96\xd1\x82"}'
    --- httpx.AsyncClient
    200 [{'id': 1, 'title': 'Ціни на пальне'}, {'id': 2, 'title': 'Погода в Києві'}]
    --- aiohttp.ClientSession
    200 application/json [{'id': 1, 'title': 'Ціни на пальне'}, {'id': 2, 'title': 'Погода в Києві'}]
    raise_for_status → ClientResponseError 404 Not Found
    User-Agent: Python/3.12 aiohttp/3.14.5
    ```

    **Жодна бібліотека не кидає виняток на `404`.** З погляду кур'єра все добре: лист доставлено, відповідь принесено. Те, що у відповіді написано «такого немає», — вже твоя справа. `missing.ok` дорівнює `False`, а в тілі `{'detail': ...}`, а не новина. Виняток з'являється лише після `raise_for_status()`.

Це вже пояснює третю біду Дмитра. Програма не перевірила статус, взяла `{'detail': ...}` за новину і впала з `KeyError` в іншому місці. Цю справу ми ще [розберемо до кінця](#practice).

У виводі є ще кілька корисних дрібниць:

- **`params=`** кодує рядок запиту сам. Кирилиця стала байтами UTF-8 через `%`. Склеювати `?district=` руками не треба.
- **`User-Agent` за замовчуванням** називає бібліотеку і її версію. Деякі сайти таких клієнтів відсікають, тож свій клієнт представляється сам (див. [У News Hub](#news-hub)).
- **`response.headers`** не залежить від регістру: `headers["Content-Type"]` і `headers["content-type"]` дають те саме.

??? question "Подумай: `requests` і `httpx` надіслали той самий словник із заголовком «Привіт» через `json=`. Чому в одного тіло 49 байтів, а в іншого 24?"
    Подивись на самі байти у виводі вище. `requests` екранує кирилицю: кожна літера стає послідовністю `П` (6 символів). `httpx` пише UTF-8 як є: кожна кирилична літера — 2 байти.

    Обидва варіанти — правильний JSON. Сервер прочитає їх однаково. А заголовок `Content-Type: application/json` обидві бібліотеки ставлять самі.

Кожна бібліотека має свої імена винятків. Але логіка однакова: виняток називає **крок схеми**, на якому кур'єр застряг. Нікого немає за адресою — крок 2. Не дочекались відповіді — крок 4. Відповідь прийшла, але це `4xx`/`5xx` — крок 5, і лише після `raise_for_status()`. У кожної бібліотеки є **спільний предок** усіх своїх винятків. Його й ловлять, коли хочуть «будь-яку мережеву проблему».

| Що сталося | `requests` | `httpx` | `aiohttp` |
|---|---|---|---|
| спільний предок | `RequestException` | `HTTPError` (мережа — `TransportError`) | `ClientError` |
| нікого немає за адресою | `ConnectionError` | `ConnectError` | `ClientConnectorError` |
| не встигли з'єднатися | `ConnectTimeout` | `ConnectTimeout` | `ConnectionTimeoutError` |
| не встигли прочитати | `ReadTimeout` | `ReadTimeout` | `SocketTimeoutError`; `total` — `TimeoutError` |
| збій TLS: сертифікат, протокол | `SSLError` | `ConnectError` | `ClientConnectorCertificateError`, `ClientConnectorSSLError` |
| 4xx/5xx після `raise_for_status()` | `HTTPError` | `HTTPStatusError` | `ClientResponseError` |
| тіло — не JSON | `JSONDecodeError` | `json.JSONDecodeError` | `ContentTypeError` (не той `Content-Type`) |

`aiohttp` за тайм-аут `total` кидає `asyncio.TimeoutError`. З Python 3.11 це той самий клас, що `TimeoutError`; у 3.10 — окремий, тому News Hub ловить обидва (`except (aiohttp.ClientError, asyncio.TimeoutError)`).

## Крок 2. Скільки чекати: тайм-аути { #timeouts }

Тепер друга біда Дмитра: збір, що стояв вічно.

### Без тайм-ауту — вічно { #no-timeout }

[`timeouts.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/timeouts.py) запускає `requests.get` без `timeout` на сторінку, яка відповідає за 30 с, і перевіряє через 3 с, чи запит ще чекає.

??? question "Подумай: скільки чекає `requests`, якщо ти не вказав `timeout`? А `httpx` і `aiohttp`?"
    ```text
    --- без тайм-ауту
    requests.get(url) без timeout: через 3 с ще чекає? True
    тайм-аути за замовчуванням: httpx Timeout(timeout=5.0) | aiohttp ClientTimeout(total=300, connect=None, sock_read=None, sock_connect=30, ceil_threshold=5)
    ```

    - **`requests` тайм-ауту не має взагалі.** Він чекає, доки операційна система не закриє з'єднання, а це можуть бути години.
    - **`httpx`** дає 5 с на кожну фазу: з'єднання, читання, запис, пул.
    - **`aiohttp`** дає `total=300` (5 хвилин на весь запит) і `sock_connect=30`.

    Ось і причина «вічного» збору Дмитра: `requests.get(url)` без `timeout`.

| Бібліотека | Тайм-аут за замовчуванням |
|---|---|
| `requests` | **немає**: чекає, доки ОС не закриє з'єднання, а це можуть бути години |
| `httpx` | 5 с на кожну фазу: з'єднання, читання, запис, пул |
| `aiohttp` | `total=300` (5 хвилин на весь запит), `sock_connect=30` |

І зависає не лише цей запит. Синхронний воркер, потік чи задача Celery стоять разом із ним. Кілька таких «вічних» запитів — і всі воркери зайняті, хоча сервер нічого не робить.

### Connect, read, total { #timeout-kinds }

Повернімось до кур'єра. «Не можу доїхати» і «доїхав, а адресат довго пише відповідь» — дві різні проблеми. Тому й тайм-аути різні:

- **connect** — скільки чекати, поки з'єднання встановиться (крок 2 схеми);
- **read** — скільки чекати на відповідь (крок 4);
- **total** — стеля на весь запит від початку до кінця.

??? question "Подумай: сервера на порту немає зовсім. Це буде тайм-аут з'єднання чи щось інше? Скільки часу це займе?"
    ```text
    --- сервер не відповідає (read)
    requests timeout=1, /slow?delay=3            ReadTimeout                  за 1.0 с
    httpx за замовчуванням (5 с), /slow?delay=3  відповідь 200                за 3.0 с
    httpx за замовчуванням (5 с), /slow?delay=8  ReadTimeout                  за 5.0 с
    --- немає кому відповісти (connect)
    requests, закритий порт 8799                 ConnectionError              за 0.0 с
    httpx, закритий порт 8799                    ConnectError                 за 0.0 с
    httpx connect=1, переповнена черга з'єднань  ConnectTimeout               за 1.0 с
    ```

    (Час — з одного запуску, у тебе може трохи відрізнятися.)

    **Закритий порт — миттєва відмова, а не тайм-аут.** Операційна система одразу відповідає «тут ніхто не слухає». Як двері з табличкою «Зачинено»: чекати нема чого.

    **`ConnectTimeout`** буває, коли пакети з'єднання йдуть у порожнечу: сервер перевантажений, фаєрвол мовчки їх відкидає, адреса недосяжна. Як дорога, з якої ніхто не повертається. Скрипт відтворює це сокетом, який слухає порт, але ніколи не приймає з'єднань.

Тайм-аути задають окремо, бо з'єднання має бути швидким, а відповідь буває довгою:

- `requests.get(url, timeout=(3, 10))` — 3 с на з'єднання і 10 на читання;
- `httpx.Timeout(10, connect=3)`;
- `aiohttp.ClientTimeout(total=15, sock_connect=3)`.

### Read-тайм-аут — між байтами, а не на всю відповідь { #read-timeout }

Це найнеочевидніша пастка в розділі. Адреса `/drip` починає відповідь одразу, але тіло надсилає по байту раз на 0,5 с: 6 байтів за 3 с.

??? question "Подумай: `requests.get(url, timeout=1)`. Відповідь іде 3 секунди. Буде `ReadTimeout` через 1 с чи ні?"
    ```text
    --- тіло капає по байту раз на 0.5 с, 6 байтів (≈ 3 с)
    requests timeout=1                           відповідь 6                  за 3.0 с
    httpx timeout=1                              відповідь 6                  за 3.0 с
    aiohttp sock_read=1                          відповідь 6                  за 3.0 с
    aiohttp total=1                              TimeoutError                 за 1.0 с
    httpx timeout=1 + asyncio.timeout(1)         TimeoutError                 за 1.0 с
    ```

    Не буде. Запит тривав 3 с, і винятку немає. `timeout=1` у `requests` і `httpx` означає «не більше 1 с **тиші** між двома шматками», а не «вся відповідь за 1 с». Кожен новий байт скидає таймер:

    ```mermaid
    sequenceDiagram
        participant C as клієнт, read timeout = 1 с
        participant S as /drip
        C->>S: GET /drip
        S-->>C: 200 OK, заголовки
        Note over C: таймер 1 с запущено
        S-->>C: "." через 0.5 с
        Note over C: таймер скинуто
        S-->>C: "." через 0.5 с
        Note over C: таймер скинуто
        S-->>C: ... ще 4 байти
        Note over C,S: 3 с замість 1 с, винятку немає
    ```

Уяви адресата, який диктує кур'єрові відповідь по слову раз на хвилину. Кур'єр має правило «піти, якщо адресат мовчить довше двох хвилин». Правило не порушено ні разу, а кур'єр стоїть там цілий день. Сервер, що повільно цідить байти (зламаний або навмисно), тримає клієнта скільки завгодно.

Стелю на **весь** запит дають так:

- `aiohttp.ClientTimeout(total=...)` — є з коробки;
- `httpx.AsyncClient` — `async with asyncio.timeout(15):` навколо запиту (Python 3.11+; у 3.10 — `asyncio.wait_for`);
- синхронні `requests` і `httpx.Client` загальної стелі не мають. Її дає лише стеля розміру тіла (див. [Великі відповіді](#streaming)) або окремий потік чи процес із власним тайм-аутом.

## Крок 3. Не будувати дорогу щоразу: пул з'єднань { #pooling }

Перша біда Дмитра — повільність. Почнемо з того, що відбувається між двома запитами до того самого сайту.

```mermaid
sequenceDiagram
    participant C as клієнт
    participant S as сервер :443
    Note over C,S: перший запит — нове з'єднання
    C->>S: TCP: SYN
    S-->>C: SYN-ACK
    C->>S: ACK
    C->>S: TLS: які шифри підтримую
    S-->>C: сертифікат, ключ
    Note over C: перевіряє сертифікат
    C->>S: GET /news
    S-->>C: 200 OK + JSON
    Note over C,S: другий запит через той самий клієнт
    C->>S: GET /news/1
    S-->>C: 200 OK + JSON
```

Другий запит одразу йде з `GET`: з'єднання з пулу вже пройшло TCP і TLS. Кур'єр не повертається в гараж після кожного листа, а лишається на вже прокладеній дорозі.

Як побачити, чи з'єднання нове? [`pooling.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/pooling.py) друкує порт, з якого прийшов клієнт (`request.client.port` на сервері). Кожне нове TCP-з'єднання отримує новий порт.

??? question "Подумай: три виклики `requests.get(...)` підряд і три виклики через одну `requests.Session`. Скільки різних портів побачить сервер у кожному випадку?"
    ```text
    --- порт клієнта, який бачить сервер (новий порт = нове з'єднання)
    requests.get × 3:    [48446, 48458, 48468]
    Session × 3:         [48480, 48480, 48480]
    httpx.Client × 3:    [48486, 48486, 48486]
    aiohttp session × 3: [48498, 48498, 48498]
    ```

    `requests.get(...)` — це тимчасова `Session` на один запит: з'єднання відкривається й закривається щоразу. Три запити — три порти. Один клієнт (`Session`, `httpx.Client`, `aiohttp`-сесія) перевикористовує те саме з'єднання: порт не змінюється.

??? question "Подумай: 200 запитів. Що буде найповільнішим: `requests.get` щоразу, одна `Session`, новий `httpx.Client` на кожен запит чи один `httpx.Client`?"
    ```text
    --- 200 запитів
    requests.get щоразу:           0.36 с
    одна requests.Session:         0.16 с
    httpx.Client на кожен запит:   3.05 с
    один httpx.Client:             0.16 с
    ```

    (Час залежить від машини; у трьох запусках `httpx.Client` на кожен запит займав 2,5–5 с.)

    - **Один клієнт** удвічі швидший навіть на `127.0.0.1`. Через інтернет з HTTPS різниця більша: там кожне нове з'єднання — ще й рукостискання TLS.
    - **`httpx.Client` на кожен запит — найповільніше.** Конструктор щоразу створює SSL-контекст і завантажує сертифікати (≈15 мс у цьому середовищі), навіть для `http://`. Двісті разів по 15 мс — це вже 3 секунди.

Клієнт тримає не лише з'єднання, а й **спільні налаштування**: `base_url`, заголовки (токен вказуєш один раз), тайм-аут, ліміти.

Тому клієнт створюють **один на застосунок** (або на велику операцію) і закривають у кінці. У FastAPI для цього є `lifespan` — код, який виконується при старті й при зупинці застосунку:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    async with httpx.AsyncClient(timeout=10, headers={"User-Agent": "news_hub/1.0"}) as client:
        app.state.http = client               # ендпоінти й залежності беруть його з request.app.state
        yield                                 # при зупинці застосунку клієнт закриється
```

Lifespan-залежності докладно — у [кроці 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md) і [розділі про час життя залежностей](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps). Незакритий `aiohttp.ClientSession` виводить попередження `Unclosed client session`, а незакриті з'єднання тримають сокети, доки їх не прибере збирач сміття.

## Крок 4. Багато сторінок одночасно { #concurrency }

Пул прискорив кожен запит. Але Дмитро все одно чекає кожну сторінку по черзі. Ось тут і з'являється порада першого знайомого про `gather`.

??? question "Подумай: 20 сторінок, кожна відповідає 0,5 с. Що програма робить ці 10 секунд, коли запитує їх по черзі: рахує чи чекає?"
    Чекає. Процесор майже нічого не робить: запит пішов, і програма стоїть, поки відповідь повертається мережею. А чекати можна на всі відповіді **одразу**.

    Це і є ідея асинхронності: замість одного кур'єра, який ходить по черзі, відправити кількох.

[`concurrency.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/concurrency.py) запитує 20 сторінок по 0,5 с кожна. Сервер рахує, скільки запитів обробляє одночасно.

```python title="concurrency.py (фрагмент)"
async def fetch(client: httpx.AsyncClient, n: int) -> dict:
    response = await client.get(f"/page/{n}")
    response.raise_for_status()
    return response.json()

async def limited(limit: int) -> list[dict]:
    semaphore = asyncio.Semaphore(limit)         # не більше `limit` запитів одночасно

    async def fetch_limited(client: httpx.AsyncClient, n: int) -> dict:
        async with semaphore:
            return await fetch(client, n)

    async with httpx.AsyncClient(base_url=BASE) as client:
        return await asyncio.gather(*(fetch_limited(client, n) for n in range(PAGES)))
```

Порядково:

- `fetch` — один запит: отримати сторінку, перевірити статус, розібрати JSON.
- `asyncio.gather(...)` — запустити всі корутини разом і дочекатися всіх.
- `asyncio.Semaphore(limit)` — «турнікет» на `limit` місць. `async with semaphore:` пропускає всередину не більше `limit` задач, решта стоять у черзі.
- Усі задачі ділять **один** `httpx.AsyncClient`, тобто один пул з'єднань.

??? question "Подумай: скільки займуть 20 сторінок через `gather` без обмежень? А з `Semaphore(5)`? Скільки запитів одночасно побачить сервер?"
    ```text
    по черзі, httpx.Client                    10.1 с   сервер бачив одночасно: 1
    ThreadPoolExecutor(5), httpx.Client        2.1 с   сервер бачив одночасно: 5
    gather, httpx.AsyncClient                  0.6 с   сервер бачив одночасно: 20
      порядок результатів = порядок задач: [0, 1, 2, 3, 4, 5] …
    gather + Semaphore(5)                      2.1 с   сервер бачив одночасно: 5
    gather + httpx.Limits(max_connections=5)   2.0 с   сервер бачив одночасно: 5
    gather + aiohttp limit_per_host=5          2.0 с   сервер бачив одночасно: 5
      сторінки по 1 с, 2 з'єднання, pool=0.5: ['Response', 'Response', 'PoolTimeout', 'PoolTimeout', 'PoolTimeout', 'PoolTimeout']
    ```

    (Час з одного запуску, у тебе може трохи відрізнятися.)

    ```mermaid
    flowchart TD
        classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
        classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
        classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
        classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
        classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

        subgraph SEQ["по черзі: 20 × 0.5 = 10 с"]
            direction LR
            S1["0.0–0.5<br>сторінка 0"] --> S2["0.5–1.0<br>сторінка 1"] --> S3["…<br>9.5–10.0 сторінка 19"]
        end
        subgraph ALL["gather: 0.5 с, 20 одночасно"]
            direction LR
            G1["20 запитів<br>у 0.0"] --> G2["20 відповідей<br>у 0.5"]
        end
        subgraph LIM["gather + Semaphore(5): 4 хвилі × 0.5 = 2 с"]
            direction LR
            L1["0–4<br>0.0–0.5"] --> L2["5–9<br>0.5–1.0"] --> L3["10–14<br>1.0–1.5"] --> L4["15–19<br>1.5–2.0"]
        end
        SEQ --> ALL --> LIM

        class S1,S2,S3 warning
        class G1 step
        class G2 error
        class L1,L2,L3,L4 success
    ```

    `gather` — 0,5 с, але сервер отримав **20 запитів одночасно**. `Semaphore(5)` пропускає не більше п'яти: 4 хвилі по 0,5 с = 2 с.

??? question "Подумай: `gather` найшвидший. Чому б не відправити одразу 1000 запитів на чужий сайт?"
    Для чужого сайту 1000 одночасних запитів від однієї адреси схожі на атаку. Наслідки — блокування й відповіді `429 Too Many Requests`. А в тебе самого закінчиться ліміт відкритих файлів (`Too many open files`): кожне з'єднання — це відкритий файл у системі.

    Тож знайомий з `gather` правий лише наполовину. Одночасність потрібна, але **з обмеженням**.

Той самий результат, що й `Semaphore`, дають ліміти пулу: `httpx.Limits(max_connections=5)` і `aiohttp.TCPConnector(limit_per_host=5)`. Різниця така: семафор обмежує і роботу навколо запиту (розбір, запис у базу), а ліміт пулу — лише з'єднання. За замовчуванням ліміти є, але великі: `httpx` — 100 з'єднань, `aiohttp` — 100 усього і без ліміту на хост.

??? question "Подумай: останній рядок виводу — 6 сторінок по 1 с, пул на 2 з'єднання, `pool=0.5`. Сервер працював справно. Звідки чотири `PoolTimeout`?"
    `pool` — це тайм-аут **черги на вільне з'єднання**, крок 1 нашої схеми. Два запити зайняли обидва з'єднання на 1 с. Решта чотири чекали «машину в гаражі» довше 0,5 с і здалися.

    Сервер тут ні до чого: клієнт чекав сам на себе. **Правило:** з лімітом пулу тайм-аут `pool` ставлять не менший за час, який задачі реально стоять у черзі.

Ще дві речі з виводу:

- **Потоки** (`ThreadPoolExecutor`) теж працюють для синхронного клієнта: поки потік чекає мережу, він відпускає GIL, і інші потоки працюють. Для десятків запитів цього досить, для сотень і тисяч — async.
- **`gather` повертає результати в порядку задач**, а не в порядку відповідей (`[0, 1, 2, 3, 4, 5] …`).

??? question "Подумай: одна сторінка з двадцяти повернула `503`, і `raise_for_status()` кинув виняток. Що поверне `gather` для решти 19 сторінок?"
    Нічого. Без `return_exceptions=True` перший виняток вилітає з `gather`, і результатів решти задач ти не отримаєш. Одна погана сторінка — і весь збір втрачено.

    Тому News Hub ловить помилки всередині `fetch_one` і повертає їх як дані: у результаті кожної сторінки є поле `error`, і решта сторінок живе.

## Крок 5. Повтори з паузою { #retries }

Чужий сервер інколи коротко недоступний: перезапуск, перевантаження, ліміт запитів. Тоді має сенс повторити запит. Це порада другого знайомого. Але повторювати треба за правилами.

??? question "Подумай: сервер відповів `503`. Клієнт одразу повторює, і ще раз, і ще. А тепер уяви, що так роблять тисяча клієнтів одночасно. Що відчуває сервер, який намагається піднятися?"
    Він отримує хвилю запитів саме тоді, коли найслабший. Повтори без паузи добивають сервер.

    Тому пауза між спробами росте: 0,2 с, 0,4 с, 0,8 с. Це **exponential backoff** — експоненційна пауза. Вона обмежена зверху (`cap`), щоб не чекати хвилинами.

    Але й цього мало. Якщо тисяча клієнтів упала одночасно, то з однаковими паузами вони й повторять одночасно, хвилею. Тому до паузи додають випадкову частку — **jitter**. Клієнти розсіюються в часі.

Ось як це виглядає в коді, [`retries.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/retries.py):

```python title="retries.py (фрагмент)"
RETRY_STATUSES = {429, 502, 503, 504}           # «спробуй пізніше»; 4xx інші — помилка запиту, повтор не допоможе
SAFE_TO_RETRY = {"GET", "HEAD", "OPTIONS", "PUT", "DELETE"}   # ідемпотентні методи


def request_with_retry(client: httpx.Client, method: str, url: str, *,
                       attempts: int = 4, base: float = 0.2, cap: float = 2.0, **kwargs) -> httpx.Response:
    if method not in SAFE_TO_RETRY:
        attempts = 1                             # POST/PATCH: повтор може створити дубль
    for attempt in range(1, attempts + 1):
        try:
            response = client.request(method, url, **kwargs)
            if response.status_code not in RETRY_STATUSES or attempt == attempts:
                return response
            reason = str(response.status_code)
            retry_after = response.headers.get("Retry-After")
        except httpx.TransportError as error:   # ConnectError, ReadTimeout, …
            if attempt == attempts:
                raise
            reason, retry_after = type(error).__name__, None
        pause = min(cap, base * 2 ** (attempt - 1)) * random.uniform(0.5, 1)    # backoff + jitter
        if retry_after and retry_after.isdigit():
            pause = max(pause, float(retry_after))                              # сервер сказав, скільки чекати
        print(f"  спроба {attempt}: {reason}, чекаю {pause:.2f} с")
        time.sleep(pause)
```

Що тут важливо:

- `RETRY_STATUSES` — лише статуси «спробуй пізніше». Повторюють також помилки з'єднання й тайм-аути (`httpx.TransportError`).
- `SAFE_TO_RETRY` — лише методи, які можна безпечно повторити. Про це — нижче.
- `base * 2 ** (attempt - 1)` — межа паузи подвоюється, `min(cap, ...)` обмежує її зверху, `random.uniform(0.5, 1)` додає jitter.
- `Retry-After` — заголовок, у якому сервер сам каже, скільки чекати (з `429` чи `503`; див. [Коди відповідей HTTP: список, значення і коли який](status_codes.md)). Якщо він є, пауза не коротша за нього: повторити раніше означає отримати ту саму відмову.

??? question "Подумай: `/flaky` тричі відповідає `503`, а вчетверте `200`. Скільки триватиме запит? А якщо сервер надсилає `Retry-After: 1`? А що буде з `404`?"
    ```text
    --- GET /flaky: три 503, потім 200
      спроба 1: 503, чекаю 0.13 с
      спроба 2: 503, чекаю 0.27 с
      спроба 3: 503, чекаю 0.62 с
    200 {'ok': True, 'attempt': 4} за 1.0 с
    --- те саме, але сервер надсилає Retry-After: 1
      спроба 1: 503, чекаю 1.00 с
      спроба 2: 503, чекаю 1.00 с
    200 {'ok': True, 'attempt': 3} за 2.0 с
    --- GET /news/42: 404 не повторюємо
    404
    ```

    (Паузи випадкові через jitter: у кожному запуску інші.)

    ```mermaid
    flowchart TD
        classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
        classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
        classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
        classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
        classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

        subgraph A1["спроба 1: межа 0.2 с"]
            direction LR
            A1R["GET /flaky"] --> A1S["503"] --> A1W["0.2 × random(0.5, 1)<br>чекаю 0.13 с"]
        end
        subgraph A2["спроба 2: межа 0.4 с"]
            direction LR
            A2R["GET /flaky"] --> A2S["503"] --> A2W["0.4 × random(0.5, 1)<br>чекаю 0.27 с"]
        end
        subgraph A3["спроба 3: межа 0.8 с"]
            direction LR
            A3R["GET /flaky"] --> A3S["503"] --> A3W["0.8 × random(0.5, 1)<br>чекаю 0.62 с"]
        end
        subgraph A4["спроба 4"]
            direction LR
            A4R["GET /flaky"] --> A4S["200<br>attempt: 4"] --> A4W["return response"]
        end
        A1 --> A2 --> A3 --> A4

        class A1R,A2R,A3R,A4R step
        class A1S,A2S,A3S error
        class A1W,A2W,A3W warning
        class A4S,A4W success
    ```

    **`404` не повторюється:** за секунду «такої новини немає» не стане `200`. Повторюють лише те, що може минути: `429`, `502`, `503`, `504`, помилки з'єднання й тайм-аути.

### Чому POST не повторюють { #retry-post }

`POST /orders` на сервері створює замовлення, але відповідає за 1,5 с. Тайм-аут клієнта — 1 с. Клієнт наївно повторює «бо тайм-аут».

??? question "Подумай: три спроби, усі закінчились `ReadTimeout`. Скільки замовлень на сервері?"
    ```text
    --- POST /orders: сервер відповідає за 1.5 с, тайм-аут 1 с
      ReadTimeout — повторюю
      ReadTimeout — повторюю
      ReadTimeout — повторюю
    замовлень на сервері: 3
    ```

    Три. Тайм-аут означає «відповіді не дочекались», а не «сервер нічого не зробив». Кур'єр не дочекався квитанції, але лист адресат отримав і гроші переказав. Кожна спроба створила замовлення: три тайм-аути — три дублікати.

**Правило:** автоматично повторюють лише **ідемпотентні** методи (`GET`, `HEAD`, `PUT`, `DELETE`) — ті, повтор яких не змінює результату. Для `POST` потрібен захист на сервері: унікальний ключ або `Idempotency-Key` ([Методи HTTP](http_methods.md#mental-model)).

### Вбудовані повтори { #builtin-retries }

У `httpx` є готовий параметр повторів. Чи заміняє він функцію вище?

??? question "Подумай: `httpx.HTTPTransport(retries=2)` і `/flaky`, що відповідає `503`. Що поверне клієнт?"
    ```text
    --- вбудовані повтори httpx: лише помилки з'єднання
    GET /flaky з retries=2: 503
    закритий порт: ConnectError після повторів, 0.50 с
    ```

    `503` повернувся як є. Вбудовані повтори `httpx` повторюють **лише невдале з'єднання** (`ConnectError`, `ConnectTimeout`). Це безпечно навіть для `POST`, бо запит ще не пішов: кур'єр не доїхав, лист ще в нього.

Повтори за статусом пишуть самі, як вище, або беруть бібліотеку: `tenacity`; у `requests` — `urllib3.Retry` через `HTTPAdapter(max_retries=...)`. SDK провайдерів часто мають свої: `anthropic.AsyncAnthropic(max_retries=2)`.

## Крок 6. Великі відповіді: потоком і зі стелею { #streaming }

Без особливих налаштувань бібліотека читає **все тіло в пам'ять** і лише потім віддає його тобі. Для сторінки новин це байдуже. Для файлу на 200 МБ — ні.

Вихід — читати потоком: шматок за шматком, обробляючи кожен і викидаючи. [`streaming.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/streaming.py):

```python title="streaming.py (фрагмент)"
with requests.get(f"{BASE}/big", params={"mb": 50}, stream=True, timeout=5) as response:
    for chunk in response.iter_content(chunk_size=64 * 1024):
        total += len(chunk)                     # тут — запис у файл або парсинг частинами

with httpx.Client() as client, client.stream("GET", f"{BASE}/big", params={"mb": 50}) as response:
    for chunk in response.iter_bytes():
        total += len(chunk)

async for chunk in resp.content.iter_chunked(64 * 1024):      # aiohttp
    body += chunk
    if len(body) > max_bytes:
        raise ValueError(f"відповідь більша за {max_bytes} байт — далі не читаємо")
```

??? question "Подумай: процес стартував з 64 МБ пам'яті. Скільки займе пам'ять, якщо прочитати 50 МБ потоком? А 200 МБ без `stream=True`?"
    ```text
    пам'ять процесу на старті: 64 МБ
    requests stream=True: 50 МБ частинами за 0.0 с, пік пам'яті 65 МБ
    httpx client.stream: 50 МБ, пік пам'яті 67 МБ
    aiohttp: Content-Length = None
    aiohttp: відповідь більша за 5242880 байт — далі не читаємо
    requests без stream, 200 МБ: len(content) = 200 МБ, пік пам'яті 474 МБ
    ```

    (Пам'ять — `ru_maxrss` процесу на Linux; сервер працює в тому самому процесі.)

    - **Потоком** 50 МБ пройшли через процес, а пам'ять майже не зросла: у кожен момент у ній лише один шматок.
    - **Без `stream=True`** 200 МБ тіла коштували понад 400 МБ піку: самі байти і їх склеювання.

??? question "Подумай: чому б не перевірити розмір один раз за заголовком `Content-Length` і не читати потоком взагалі?"
    Бо заголовка може не бути. У виводі `aiohttp: Content-Length = None`: сервер надсилає тіло частинами й заздалегідь не каже, скільки їх буде.

    Тому стелю розміру перевіряють **під час читання**, а не лише за заголовком. Так робить `_read_limited` у `safe_fetch`: чужий URL може віддати гігабайт і покласти сервер.

Відповідь, яку читають потоком, треба закрити (`with` / `async with`). Інакше з'єднання не повернеться в пул.

## Крок 7. Свій клієнт до чужого API { #api-client }

Тепер Дмитро вміє все: тайм-аути, пул, обмеження одночасності, повтори. Але якщо запити до одного API розкидані по коду, у кожному місці повторюються адреса, токен, тайм-аут, перевірка статусу й повтори.

??? question "Подумай: як зробити, щоб решта програми взагалі не знала, що за даними ходять по HTTP?"
    Зібрати все HTTP в **один клас-клієнт**. Решта програми викликає його методи (`news()`, `one(42)`) і отримує дані або **свої** винятки (`NotFound`). Як особистий секретар: ти кажеш «принеси новину 42», а як він туди їде, скільки чекає і що робить, коли дорогу перекрито, — його турбота.

[`api_client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/api_client.py):

```python title="api_client.py (фрагмент)"
class NewsAPIError(Exception):
    """Будь-яка помилка чужого API новин."""


class NotFound(NewsAPIError):
    pass


class NewsAPIClient:
    def __init__(self, base_url: str, *, token: str | None = None, timeout: float = 5,
                 retries: int = 3, pause: float = 0.2, transport: httpx.BaseTransport | None = None) -> None:
        headers = {"User-Agent": "news_hub/1.0 (+https://github.com/NikoriakViktor/news_hub)"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._http = httpx.Client(base_url=base_url, timeout=timeout, headers=headers, transport=transport)
        self._retries = retries
        self._pause = pause

    def _request(self, method: str, path: str, **kwargs) -> dict | list:
        attempts = self._retries if method == "GET" else 1       # POST не повторюємо: можна створити дубль
        for attempt in range(1, attempts + 1):
            try:
                response = self._http.request(method, path, **kwargs)
            except httpx.TransportError as error:
                if attempt == attempts:
                    raise NewsAPIError(f"{method} {path}: {type(error).__name__}") from error
            else:
                if response.status_code < 500 or attempt == attempts:
                    break
            time.sleep(self._pause * 2 ** (attempt - 1))

        if response.status_code == 404:
            raise NotFound(response.json()["detail"])
        if response.is_error:
            raise NewsAPIError(f"{method} {path}: HTTP {response.status_code}")
        return response.json()

    def news(self) -> list[dict]:
        return self._request("GET", "/news")

    def one(self, news_id: int) -> dict:
        return self._request("GET", f"/news/{news_id}")
```

Порядково:

- `NewsAPIError` і `NotFound` — винятки **предметної області**. Їх ловить код застосунку замість `httpx.HTTPStatusError`.
- Конструктор один раз збирає все спільне: `User-Agent`, токен у заголовку `Authorization`, тайм-аут, один `httpx.Client`.
- `transport` — «гачок» для тестів: туди можна підставити фальшивий транспорт.
- `_request` повторює лише `GET`, лише на `5xx` і помилки з'єднання, з паузою, що подвоюється.
- `raise NewsAPIError(...) from error` зберігає справжню причину в `__cause__`.
- Наприкінці коди перетворюються на винятки: `404` → `NotFound`, інші помилки → `NewsAPIError`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    APP["логіка застосунку<br>api.one(42)"] --> CL["NewsAPIClient<br>адреса, токен, тайм-аут"]
    CL --> RT["повтори лише для GET<br>пауза × 2"]
    RT --> HX["httpx.Client<br>пул з'єднань"]
    HX -- "TCP / TLS" --> SRV{"чужий API"}
    SRV -- "статус + JSON" --> MAP["коди → винятки<br>404 → NotFound"]
    MAP --> APP

    class APP success
    class CL,HX step
    class RT,MAP warning
    class SRV decision
```

??? question "Подумай: що побачить код застосунку в чотирьох випадках — звичайний список, новина 42, `/flaky`, закритий порт?"
    ```text
    ['Ціни на пальне', 'Погода в Києві']
    NotFound: новину 42 не знайдено
    flaky після повторів: {'ok': True, 'attempt': 3}
    NewsAPIError: GET /news: ConnectError | причина: ConnectError
    ```

    Жодного слова `httpx` у винятках, які бачить застосунок. Але справжня причина не загубилась: `| причина: ConnectError` — це `__cause__`, і в журналі її видно.

Що дає такий шар:

- **Одне місце для налаштувань.** Тайм-аут, токен зі змінної середовища, кількість повторів — у конструкторі, а не в кожному виклику.
- **Свої винятки.** Код застосунку ловить `NotFound` і нічого не знає про `httpx`. Замінити `httpx` на `aiohttp` — правка в одному класі.
- **Повтори вирішено один раз і правильно:** `GET` — так, `POST` — ні.
- **Легко тестувати:** параметр `transport` дозволяє підставити `httpx.MockTransport` (див. [нижче](#testing)).

Так влаштовані офіційні SDK (Telegram, Gemini, Anthropic): усередині HTTP, назовні методи й винятки. Шар LLM у News Hub — те саме на рівень вище: `LLMClient` з `LLMUnavailable` і `CircuitOpen` замість винятків двох різних SDK ([крок 7](../tutorials/07_llm_api/llm_client.md)).

## Крок 8. Тестування клієнтів { #testing }

Тести не повинні ходити в інтернет: він повільний, ненадійний, а чужий сайт може змінитися будь-коли. Отже, «той бік» треба підмінити.

??? question "Подумай: що саме можна підмінити? Згадай п'ять кроків кур'єра. Де можна «перерізати» шлях, щоб код клієнта не помітив підміни?"
    Є три місця, від найдешевшого:

    1. **Замість мережі — функція.** `httpx.MockTransport(handler)`: запит не йде нікуди, `handler` повертає готову відповідь. Перевіряється весь код клієнта, але не мережа.
    2. **Замість мережі — твій FastAPI-застосунок у тому самому процесі.** `httpx.ASGITransport(app=...)`: запит потрапляє прямо в застосунок, минаючи сокети.
    3. **Замість чужого сайту — свій сайт на `127.0.0.1`.** Справжній сервер, справжні з'єднання, справжні байти. Так влаштовані всі приклади цього розділу.

[`test_clients.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/test_clients.py):

```python title="test_clients.py (фрагмент)"
def test_mock_transport_returns_canned_json() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=[{"id": 1, "title": "Тест"}])

    with httpx.Client(transport=httpx.MockTransport(handler), base_url="http://news.test") as client:
        assert titles(client) == ["Тест"]
    assert seen[0].url == "http://news.test/news"                 # перевіряємо й сам запит


def test_asgi_transport_calls_fastapi_app_in_process() -> None:
    async def run() -> list[str]:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/news")
            return [item["title"] for item in response.json()]

    assert asyncio.run(run()) == ["Ціни на пальне", "Погода в Києві"]
```

```text
....                                                                     [100%]
4 passed in 0.68s
```

У першому тесті `handler` не лише відповідає, а й запам'ятовує запит. Тож тест перевіряє і відповідь, і **що саме** клієнт надіслав.

??? question "Подумай: мок повертає `httpx.Response(200, json=...)`. Чи зловить такий тест проблему з кодуванням Windows-1251 або read-тайм-аут на тілі, що капає?"
    Ні. Мок відповідає тим, що йому сказали, готовим об'єктом. Байтів у мережі немає, тож усе між байтами й рядком (декодування, тайм-аути, заголовки на дроті) він не перевіряє.

    Для цього потрібен справжній сервер на `127.0.0.1`. Саме так у News Hub знайшли `UnicodeDecodeError` у скрапері ([крок 5](../tutorials/05_api_testing/fake_server.md)).

Три способи поруч:

| Спосіб | Що виконується по-справжньому | Що ні | Коли |
|---|---|---|---|
| `httpx.MockTransport(handler)` | увесь код клієнта; запит можна перевірити | мережа, декодування байтів, тайм-аути | логіка навколо відповіді: статуси, повтори, винятки (`handler` може кинути `httpx.ConnectTimeout`) |
| `httpx.ASGITransport(app=...)` | FastAPI-застосунок повністю, у тому самому процесі | мережа; `lifespan` треба запустити самому | тести власного API ([крок 5](../tutorials/05_api_testing/index.md)) |
| локальний сервер (`aiohttp.test_utils.TestServer`, uvicorn у потоці) | усе: з'єднання, заголовки, байти, тайм-аути | лише чужий сайт замінено своїм | парсинг, кодування, тайм-аути; так у News Hub знайшли `UnicodeDecodeError` ([крок 5](../tutorials/05_api_testing/fake_server.md)) |

Бібліотеки `respx` (для `httpx`) і `aioresponses` (для `aiohttp`) роблять те саме, що `MockTransport`: реєструєш «на `GET /news` відповісти так», і вони перехоплюють запити без зміни коду. Мок відповідає тим, що йому сказали, тож усе між байтами й рядком він не перевіряє: для цього потрібен справжній сервер на `127.0.0.1`.

## Розгадка історії { #solution }

Повернімося до збирача Дмитра і трьох порад його знайомих.

??? question "Подумай: чому збір був повільним, чому зависав і чому падав з `KeyError`? Що з порад знайомих правильно?"
    - **Повільно**, бо сторінки запитувались по черзі, і кожен `requests.get` відкривав нове з'єднання. Ліки — один клієнт з пулом ([крок 3](#pooling)) і одночасні запити ([крок 4](#concurrency)).
    - **Вічно**, бо `requests.get(url)` без `timeout` чекає скільки завгодно ([крок 2](#timeouts)). Ліки — тайм-аут завжди, а для повільного «крапельного» сервера — стеля на весь запит.
    - **`KeyError`**, бо `404` — не виняток, і `{'detail': ...}` пішов далі як новина ([крок 1](#basics)). Ліки — `raise_for_status()` або явна перевірка статусу.

    Поради знайомих:

    - «Візьми `gather`» — так, але **з обмеженням** (`Semaphore` або ліміт пулу) і з помилками як даними, щоб одна сторінка не валила збір.
    - «Додай повтори» — так, але лише для `GET`, лише на `429` / `5xx` / помилки мережі, з backoff, jitter і `Retry-After`.
    - «Бери `httpx` чи `aiohttp`» — так, якщо збирач працює всередині `async def` FastAPI. Тоді синхронний `requests` заблокує цикл подій ([виміри](../tutorials/01_fastapi_basics/async_measurements.md)).

Ось як Дмитро обирає бібліотеку:

| Ситуація | Що брати |
|---|---|
| скрипт, CLI, синхронний воркер | `requests` або `httpx.Client` |
| усередині `async def` FastAPI | `httpx.AsyncClient` або `aiohttp` |
| потрібні і синхронний, і асинхронний код з одним інтерфейсом | `httpx` |
| тести власного FastAPI-застосунку | `httpx` з `ASGITransport` |

А в самому News Hub скрапер rbc.ua зроблено на `aiohttp`. Одна `ClientSession` на збір, `gather`, `ClientTimeout(total=15)` на сторінку, `raise_for_status()`, помилка сторінки — у `PageResult.error`, свій `User-Agent`. Тобто все, до чого ти щойно дійшов сам. Подробиці — у [Довідці](#news-hub).

## Пастки: маленькі детективні справи { #practice }

### Справа 1. Дві помилки в трьох рядках { #find-the-bug }

Ось функція, схожа на першу версію Дмитра:

```python
def news_title(news_id: int) -> str:
    response = requests.get(f"{BASE}/news/{news_id}")
    return response.json()["title"]


print(news_title(2))
print(news_title(42))
```

```text
Погода в Києві
KeyError: 'title'
```

??? question "Подумай: для новини 2 працює, для 42 — `KeyError`. Тут дві проблеми: одну видно у виводі, друга проявиться в день, коли сервер зависне. Які?"
    1. **Статус не перевірено.** На `404` сервер повернув `{"detail": ...}`, і програма впала з `KeyError: 'title'`, яке нічого не каже про справжню причину. Потрібен `response.raise_for_status()` до `.json()`.
    2. **Немає `timeout`.** Якщо сервер зависне, `requests` чекатиме вічно, і разом з ним зависне той, хто викликав функцію.

    ```python
    def news_title(news_id: int) -> str:
        response = requests.get(f"{BASE}/news/{news_id}", timeout=5)
        response.raise_for_status()
        return response.json()["title"]
    ```

    Тепер для 42 буде `HTTPError: 404 Client Error: Not Found for url: …`.

**Правило:** спочатку статус, потім `.json()`. І `timeout=` у кожному запиті.

Схожа пастка: `json()` не дивиться на статус. Для `502` від проксі з HTML-сторінкою він кине `JSONDecodeError`. Спочатку статус і `Content-Type`, потім `json()`.

### Справа 2. Код переїхав з requests на httpx і отримує порожнечу { #redirects }

Дмитро замінив `requests` на `httpx`. Адреса `/old-news` віддавна відповідає `301` («переїхало назавжди») на `/news`. Раніше все працювало, а тепер замість новин — порожнє тіло. [`redirects_encodings.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_clients/redirects_encodings.py):

??? question "Подумай: що повертає кожна бібліотека на `301`: саму переадресацію чи сторінку, на яку вона вказує? А що буде, якщо переадресації ходять по колу?"
    ```text
    --- 301 /old-news → /news
    requests: 200 http://127.0.0.1:8741/news history: [301]
    httpx:    301 location: /news | next: http://127.0.0.1:8741/news
    httpx follow_redirects=True: 200 http://127.0.0.1:8741/news [301]
    aiohttp:  200 http://127.0.0.1:8741/news history: [301]
    aiohttp /loop: TooManyRedirects 5 перенаправлень
    requests /loop: TooManyRedirects — Exceeded 30 redirects.
    ```

    `requests` і `aiohttp` ідуть за переадресацією самі. **`httpx` — ні:** він повертає саму відповідь `301` з порожнім тілом і заголовком `location`. Наступний запит уже підготовлено в `response.next_request`, а `follow_redirects=True` вмикає звичну поведінку.

    Цикл перенаправлень обривається винятком `TooManyRedirects`, а не зависанням.

| | `requests` | `httpx` | `aiohttp` |
|---|---|---|---|
| за замовчуванням | іде за перенаправленням | **не йде**: повертає `301`/`302` | іде |
| увімкнути / вимкнути | `allow_redirects=False` | `follow_redirects=True` | `allow_redirects=False` |
| межа | 30 (`Session.max_redirects`) | 20 (`max_redirects`) | 10 (`max_redirects=`) |
| ланцюжок | `response.history` | `response.history` | `resp.history` |

Що з цього випливає:

- **`httpx` без `follow_redirects=True` повертає саму відповідь `301`.** Код, перенесений з `requests`, раптом бачить порожнє тіло й `location` замість даних. Наступний запит уже підготовлено в `response.next_request`.
- **`response.url`** — остання адреса, а не та, яку просили. Відносні посилання на сторінці рахують від неї.
- **Коли сервер сам вирішує, куди піти**, перенаправлення вимикають і перевіряють кожну нову адресу. `safe_fetch` робить `allow_redirects=False` і пропускає кожен `Location` через ті самі перевірки SSRF ([крок 8](../tutorials/08_security/ssrf.md#redirects)).

**Правило:** переносиш код з `requests` на `httpx` — додай `follow_redirects=True` там, де переадресації очікувані.

### Справа 3. Кракозябри замість новин { #body }

Мережею йдуть **байти**. Бібліотека перетворює їх на текст за кодуванням (`charset`), яке сервер вказує в `Content-Type`. Три рівні доступу:

- `response.content` (`await resp.read()` в `aiohttp`) — байти як є;
- `response.text` (`await resp.text()`) — байти, декодовані за `charset`;
- `response.json()` — текст, розібраний як JSON.

Старий український сайт віддає текст у Windows-1251. Іноді з `charset` у заголовку, іноді без.

??? question "Подумай: `charset` у заголовку немає. Яке кодування візьме `requests`? А `httpx`?"
    ```text
    --- тіло: bytes і str
    content[:12]: b'\xcd\xee\xe2\xe8\xed\xe8: \xf6\xb3\xed\xe8'
    charset з заголовка: windows-1251 → Новини: ціни на пальне, погода
    без charset: requests.encoding = ISO-8859-1 → Íîâèíè: ö³íè íà ïàëüíå, ïîãîäà
      apparent_encoding = windows-1251
      encoding = 'cp1251' → Новини: ціни на пальне, погода
    без charset: httpx.encoding = utf-8 → ������: ���� �� ������, ������
    ```

    - **`charset` є** — усі три бібліотеки декодують правильно, навіть Windows-1251.
    - **`charset` немає** — кожна вгадує по-своєму. `requests` для `text/*` бере ISO-8859-1 (так казав старий стандарт HTTP/1.1) і дає «Íîâèíè». `httpx` бере UTF-8 і замінює все на «�».

    Вгадування за вмістом (`apparent_encoding`, бібліотека charset-normalizer) цього разу влучило в `windows-1251`. Але на короткому тексті воно ненадійне: charset-normalizer 3.5.2 для того самого тіла назвав корейське `johab`, 3.5.3 — `windows-1251`.

**Правило:** якщо кодування сайту відоме, задай його явно: `response.encoding = "cp1251"`.

### Справа 4. Один байт, що валив увесь збір { #broken-byte }

Сервер обіцяє UTF-8, а в тілі трапився байт `0xff`, якого в UTF-8 бути не може.

??? question "Подумай: що зроблять з таким байтом `requests`, `httpx` і `aiohttp`? І чи зловить це `except aiohttp.ClientError`?"
    ```text
    --- битий байт: сервер обіцяє UTF-8, а в тілі 0xff
    requests: 'года �'
    httpx:    'года �'
    aiohttp cp1251: windows-1251 → Новини: ціни на пальне, погода
    aiohttp broken: text() → UnicodeDecodeError invalid start byte
    aiohttp broken: text(errors='replace') → 'года �'
    ```

    `requests` і `httpx` замінюють битий байт на «�». А `aiohttp` `text()` **кидає `UnicodeDecodeError`**. Це не `ClientError`, тож `except aiohttp.ClientError` його не ловить.

    Саме так у News Hub одна сторінка з одним байтом валила весь збір ([крок 5](../tutorials/05_api_testing/fake_server.md#finding)). Виправлення — `resp.text(errors="replace")`.

**Правило:** на байтах чужого сайту в `aiohttp` пиши `text(errors="replace")` або лови й `UnicodeDecodeError`.

## Типові помилки { #mistakes }

Усі пастки цього розділу в одній таблиці: що робиться неправильно, чим це закінчується і як правильно.

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `requests.get(url)` без `timeout` | запит, воркер і потік чекають вічно | завжди `timeout=`; окремо connect і read |
| read-тайм-аут вважають стелею на всю відповідь | повільний сервер тримає клієнта скільки завгодно | `aiohttp` `total=`; `asyncio.timeout` навколо `httpx`; стеля розміру |
| `.json()` без перевірки статусу | `KeyError` чи `JSONDecodeError` далеко від причини | `raise_for_status()` або явна перевірка `status_code` перед `.json()` |
| новий клієнт на кожен запит | нове з'єднання щоразу; `httpx.Client` — ще й новий SSL-контекст | один клієнт на застосунок (`lifespan`) |
| `requests` в `async def` | цикл подій стоїть, усі запити до сервера чекають | `httpx.AsyncClient` / `aiohttp`, або `def`-ендпоінт |
| повтор `POST` після тайм-ауту | дублікати | повторювати лише ідемпотентні; для `POST` — `Idempotency-Key` |
| повтори без паузи й jitter | хвиля запитів добиває сервер | backoff з межею, jitter, `Retry-After` |
| повтор `4xx` | марні запити, той самий результат | повторювати `429`, `502`–`504`, помилки з'єднання |
| код з `requests` перенесли на `httpx` | `301`/`302` замість даних | `follow_redirects=True` |
| `response.text` без `charset` у заголовку | «Íîâèíè» або «������» | `response.encoding = "cp1251"` або `content.decode(...)` |
| `aiohttp` `text()` на байтах чужого сайту | `UnicodeDecodeError` валить `gather` | `text(errors="replace")`; ловити й `UnicodeDecodeError` |
| велике тіло без `stream` | уся відповідь у пам'яті | `stream=True` / `client.stream` / `iter_chunked` зі стелею |
| `gather` на тисячі URL без ліміту | блокування сайтом, `Too many open files` | `Semaphore`, `Limits`, `limit_per_host` |
| незакрита сесія чи відповідь потоком | `Unclosed client session`, з'єднання не повертаються в пул | `with` / `async with` |

## Налагодження { #debugging }

Коли клієнт поводиться дивно, не гадай у коді. Подивись, що насправді пішло мережею і на якому кроці схеми кур'єр застряг.

- **Що пішло насправді** — `response.request.headers` (`requests`, `httpx`) і `resp.request_info` (`aiohttp`). Або тимчасовий ендпоінт, що повертає `request.headers`, як `/echo` у прикладі чи `/inspect` у [HTTP-запиті зсередини](http_anatomy.md#wire).
- **Де саме зависає** — тип винятку: `ConnectTimeout` (не з'єдналися), `ReadTimeout` (з'єдналися, сервер мовчить), `PoolTimeout` (чекали своє ж з'єднання; сервер ні до чого).
- **Журнал бібліотеки**: `logging.basicConfig(level=logging.DEBUG)` показує рядки `httpx` / `httpcore` і `urllib3` (`requests`) — нові з'єднання, перевикористання, перенаправлення.
- **Порівняй з `curl -v URL`**: якщо `curl` отримує дані, а Python ні, різниця в заголовках (`User-Agent`, `Accept`) або в проксі зі змінних середовища (`HTTP_PROXY`, `HTTPS_PROXY`), які всі три бібліотеки читають самі (`aiohttp` — з `trust_env=True`).
- **Кракозябри** — подивись `response.headers["content-type"]` і `response.encoding`, потім перші байти `response.content`.

## Безпека { #security }

Клієнт, що ходить до чужих серверів, — це ще й поверхня атаки. Ось правила, які захищають і тебе, і тих, до кого ти ходиш.

- **`verify=False` — не рішення.** На `SSLError: certificate verify failed` часто радять вимкнути перевірку. З'єднання лишається шифрованим, але невідомо з ким: будь-хто посередині підставить свій сертифікат і прочитає токен. Причину виправляють: оновити сертифікати, для корпоративного проксі вказати його CA (`verify="ca.pem"`).
- **Токени — не в коді й не в URL.** Ключ API бери зі змінної середовища, передавай у заголовку `Authorization`. Рядок запиту (`?token=...`) потрапляє в журнали серверів і проксі ([Журнал сервера](http_anatomy.md#access-log)).
- **Помилки клієнта не в журнал як є.** `str(error)` для `HTTPStatusError` містить повний URL, разом із `?key=...`, якщо ключ передано так.
- **Чужий URL від користувача — це SSRF.** Сервер піде туди, куди скажуть: `localhost`, Redis, метадані хмари `169.254.169.254`. Перевіряти треба IP після DNS і кожне перенаправлення — `safe_fetch` у [кроці 8](../tutorials/08_security/ssrf.md). `requests` і `httpx` при перенаправленні на інший хост прибирають `Authorization`, але не перевіряють, куди саме ведуть перенаправлення.
- **Стеля розміру й тайм-аут** — теж захист: без них один повільний або величезний відповідач тримає воркер і пам'ять.
- **Чесний `User-Agent` і помірна одночасність** — правила ввічливого клієнта. Сайти блокують тих, хто приходить сотнями запитів за секунду.

## У News Hub { #news-hub }

Сервер на FastAPI теж буває клієнтом. News Hub завантажує сторінки rbc.ua ([крок 1](../tutorials/01_fastapi_basics/scrape_endpoint.md)), RSS адмінських джерел через `safe_fetch` ([крок 8](../tutorials/08_security/ssrf.md)), звертається до Gemini й Anthropic ([крок 7](../tutorials/07_llm_api/index.md)), а тести ходять в API через `httpx` ([крок 5](../tutorials/05_api_testing/fake_server.md)).

| Де | Бібліотека | Що з цієї сторінки | Крок |
|---|---|---|---|
| `scraper.py`: 7 сторінок rbc.ua | `aiohttp` | одна `ClientSession` на збір; `gather`; `ClientTimeout(total=15)` на сторінку; `raise_for_status()`; помилка сторінки — у `PageResult.error`, решта сторінок живе; свій `User-Agent` і `Accept-Language` | [1](../tutorials/01_fastapi_basics/scrape_endpoint.md) |
| `scraper.py`: битий байт | `aiohttp` | `resp.text(errors="replace")` замість `UnicodeDecodeError` | [5](../tutorials/05_api_testing/fake_server.md#finding) |
| тести API | `httpx.AsyncClient` + `ASGITransport` | клієнт без мережі; `lifespan` запускається вручну | [5](../tutorials/05_api_testing/index.md) |
| тести скрапера | `aiohttp` проти `TestServer` | справжній HTTP, сайт — свій | [5](../tutorials/05_api_testing/fake_server.md) |
| `safe_fetch`: RSS за адресою адміна | `aiohttp` | `ClientTimeout(total=10)`; `allow_redirects=False` і ручні перенаправлення (≤ 3); стеля 2 МБ частинами; лише XML-типи; `trust_env=False` | [8](../tutorials/08_security/ssrf.md) |
| `llm.py`: Gemini, Anthropic | SDK поверх `aiohttp` / `httpx` | `LLM_TIMEOUT=30`; `max_retries=2` в Anthropic; мережеві помилки обох бібліотек — `NETWORK_ERRORS` | [7](../tutorials/07_llm_api/index.md) |
| Telegram-бот | `aiogram` поверх `aiohttp` (`AiohttpSession`) | | [9](../tutorials/09_telegram_bot/index.md) |

Заголовки скрапера з [`steps/02_typing_pydantic/news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/scraper.py):

```python
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; EduScraper/1.0; +educational)",
    "Accept-Language": "uk,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml",
}
```

`ClientSession` у скрапері створюється на кожен виклик `scrape_all_async` і закривається після нього: один збір — сім запитів через один пул. Сторінок сім, тож `Semaphore` не потрібен: ліміт `aiohttp` за замовчуванням (100) не досягається. Якщо джерел стане сотні, обмеження одночасності (`limit_per_host`) додається в `TCPConnector`, а сесія переїжджає в `lifespan`.

## Підсумок { #summary }

1. **`requests.get(url)` — це п'ять кроків:** взяти з'єднання, з'єднатися, надіслати, чекати відповідь, розібрати. На кожному свій тайм-аут і свій виняток.
2. **Тайм-аут потрібен завжди.** `requests` за замовчуванням не має його взагалі. Read-тайм-аут рахує тишу між байтами, а не всю відповідь, тож стелю на весь запит ставлять окремо.
3. **Один клієнт на застосунок.** Він тримає пул з'єднань і спільні налаштування. Новий клієнт на кожен запит — повільно.
4. **Одночасно, але з обмеженням.** `gather` + `Semaphore` або ліміт пулу; помилки окремих сторінок — як дані.
5. **`404` — не виняток, тайм-аут — не «нічого не сталося».** Перевіряй статус; повторюй лише ідемпотентні запити й лише те, що може минути.

## Перевір себе { #questions }

1. Чому `requests.get(url)` без `timeout` — помилка? Які тайм-аути за замовчуванням у `httpx` і `aiohttp`?
2. Сервер почав відповідь одразу, але тіло надсилає по байту раз на пів секунди. Чи спрацює `timeout=1` у `requests`? Як обмежити час усієї відповіді?
3. Колега створює `httpx.Client()` усередині функції, яку викликають 200 разів на хвилину. Чому один клієнт на застосунок швидший за новий клієнт (чи `requests.get`) на кожен запит? Що додатково сповільнює саме `httpx.Client`?
4. Що повертає `requests.get` для `404`: виняток чи відповідь? А `httpx.get` для `301`?
5. Які відповіді й помилки має сенс повторювати? Чому не можна автоматично повторювати `POST /orders` після `ReadTimeout`?
6. Навіщо до експоненційної паузи додають jitter?
7. Сервер віддав текст у Windows-1251 без `charset` у заголовку. Що покажуть `requests` і `httpx`, і як це виправити?
8. 20 сторінок по 0,5 с: скільки часу займуть по черзі, з `gather` і з `Semaphore(5)`? Чому `gather` без ліміту небезпечний, наприклад на 1000 сторінок одного сайту?
9. Чим `httpx.MockTransport` відрізняється від локального тестового сервера? Що мок не перевірить?

??? success "Відповіді"

    1. Якщо сервер зависне, запит (і воркер разом із ним) чекатиме вічно. `httpx` — 5 с на кожну фазу; `aiohttp` — `total=300`, `sock_connect=30`.
    2. Ні: read-тайм-аут рахує тишу між шматками, і кожен байт його скидає. Загальна стеля — `aiohttp.ClientTimeout(total=...)` або `asyncio.timeout` навколо запиту `httpx.AsyncClient`; для синхронних клієнтів — стеля розміру або окремий потік з тайм-аутом.
    3. Клієнт перевикористовує відкрите з'єднання: немає нових TCP і TLS рукостискань. `httpx.Client` при створенні ще й будує SSL-контекст і завантажує сертифікати — у прикладі 200 запитів так тривали 3,05 с замість 0,16 с. Клієнт створюють один раз, у `lifespan`.
    4. Відповідь зі `status_code == 404`; виняток — лише після `raise_for_status()`. `httpx` за замовчуванням не йде за перенаправленням і повертає саму відповідь `301`.
    5. `429`, `502`, `503`, `504`, помилки з'єднання й тайм-аути — і лише для ідемпотентних методів. Тайм-аут не означає, що сервер нічого не зробив: замовлення могло створитися, і повтор створить дубль (у прикладі три тайм-аути — три замовлення). Для `POST` — захист на сервері (`Idempotency-Key`, унікальний ключ).
    6. Щоб клієнти, які впали одночасно, не повторювали теж одночасно — хвилею, яка знову покладе сервер.
    7. `requests` декодує як ISO-8859-1 («Íîâèíè»), `httpx` — як UTF-8 («������»). Задати кодування явно: `response.encoding = "cp1251"` або `response.content.decode("cp1251")`.
    8. Близько 10 с, 0,5 с і 2 с. `gather` без ліміту відкриває стільки з'єднань, скільки задач: для чужого сайту це схоже на атаку (блокування, `429`), а в себе впираєшся в ліміт файлів. Замість цього — `Semaphore`, `httpx.Limits(max_connections=...)` або `limit_per_host`, і помилки сторінок як дані.
    9. Мок відповідає готовим об'єктом без мережі: код клієнта виконується, але з'єднання, заголовки на дроті, декодування байтів і тайм-аути — ні. Локальний сервер перевіряє все це по-справжньому.

### Спробуй сам: `Retry-After` у клієнті { #practice-retry-after }

Навчи `NewsAPIClient._request` повторювати `GET` на `429` і `503` з урахуванням `Retry-After`.

**Критерії перевірки:**

- на `/flaky?fail=2&retry_after=1` клієнт повертає `{'ok': True, 'attempt': 3}` і витрачає не менше 2 с;
- без `Retry-After` пауза, як і раніше, подвоюється;
- `404` і `POST` — одна спроба;
- `Retry-After` більший за розумну межу (наприклад, 30 с) не чекається: клієнт кидає `NewsAPIError`.

### Спробуй сам: заголовки кількох новин одночасно { #practice-many }

Напиши асинхронну функцію `titles(ids)`, яка **одночасно** запитує `/news/{id}` для кожного id і повертає словник `{id: заголовок}`. Для неіснуючої новини значення — `None`.

**Критерії перевірки:**

- `titles([1, 2, 42])` повертає `{1: 'Ціни на пальне', 2: 'Погода в Києві', 42: None}`;
- запити йдуть одночасно (`httpx.AsyncClient` + `gather`), через **один** клієнт, з тайм-аутом;
- одночасно не більше 5 запитів;
- `404` обробляється, а інші помилки (`5xx`, немає з'єднання) вилітають винятком.

??? tip "Підказка"
    Корутина для одного id повертає пару `(id, title)`; `dict(await asyncio.gather(...))` складе з пар словник. Перевір `response.status_code == 404` **до** `raise_for_status()`. Сервер — `from server import start_server` з прикладу.

## Довідка { #reference }

Копії таблиць для швидкого пошуку, коли ідею вже зрозуміло. Пояснення до кожної — в основному тексті вище. Типові помилки — у [таблиці](#mistakes).

### Три бібліотеки поруч { #comparison }

| | `requests` | `httpx` | `aiohttp` |
|---|---|---|---|
| модель | синхронна: потік чекає відповідь | синхронна (`Client`) і асинхронна (`AsyncClient`), той самий інтерфейс | лише асинхронна (`ClientSession`) |
| клієнт з пулом | `requests.Session` | `httpx.Client` / `httpx.AsyncClient` | `aiohttp.ClientSession` |
| у `async def` FastAPI | блокує цикл подій ([виміри](../tutorials/01_fastapi_basics/async_measurements.md)) | `AsyncClient` — так | так |
| тайм-аут за замовчуванням | **немає**: чекає, доки ОС не закриє з'єднання, а це можуть бути години | 5 с на кожну фазу: з'єднання, читання, запис, пул | `total=300` (5 хвилин на весь запит), `sock_connect=30` |
| окремі тайм-аути | `timeout=(3, 10)` | `httpx.Timeout(10, connect=3)` | `aiohttp.ClientTimeout(total=15, sock_connect=3)` |

### Винятки { #exceptions }

| Що сталося | `requests` | `httpx` | `aiohttp` |
|---|---|---|---|
| спільний предок | `RequestException` | `HTTPError` (мережа — `TransportError`) | `ClientError` |
| нікого немає за адресою | `ConnectionError` | `ConnectError` | `ClientConnectorError` |
| не встигли з'єднатися | `ConnectTimeout` | `ConnectTimeout` | `ConnectionTimeoutError` |
| не встигли прочитати | `ReadTimeout` | `ReadTimeout` | `SocketTimeoutError`; `total` — `TimeoutError` |
| збій TLS: сертифікат, протокол | `SSLError` | `ConnectError` | `ClientConnectorCertificateError`, `ClientConnectorSSLError` |
| 4xx/5xx після `raise_for_status()` | `HTTPError` | `HTTPStatusError` | `ClientResponseError` |
| тіло — не JSON | `JSONDecodeError` | `json.JSONDecodeError` | `ContentTypeError` (не той `Content-Type`) |

`aiohttp` за тайм-аут `total` кидає `asyncio.TimeoutError`. З Python 3.11 це той самий клас, що `TimeoutError`; у 3.10 — окремий, тому News Hub ловить обидва (`except (aiohttp.ClientError, asyncio.TimeoutError)`).

### Перенаправлення { #redirects-table }

| | `requests` | `httpx` | `aiohttp` |
|---|---|---|---|
| за замовчуванням | іде за перенаправленням | **не йде**: повертає `301`/`302` | іде |
| увімкнути / вимкнути | `allow_redirects=False` | `follow_redirects=True` | `allow_redirects=False` |
| межа | 30 (`Session.max_redirects`) | 20 (`max_redirects`) | 10 (`max_redirects=`) |
| ланцюжок | `response.history` | `response.history` | `resp.history` |

### Способи тестування { #testing-table }

| Спосіб | Що виконується по-справжньому | Що ні | Коли |
|---|---|---|---|
| `httpx.MockTransport(handler)` | увесь код клієнта; запит можна перевірити | мережа, декодування байтів, тайм-аути | логіка навколо відповіді: статуси, повтори, винятки (`handler` може кинути `httpx.ConnectTimeout`) |
| `httpx.ASGITransport(app=...)` | FastAPI-застосунок повністю, у тому самому процесі | мережа; `lifespan` треба запустити самому | тести власного API ([крок 5](../tutorials/05_api_testing/index.md)) |
| локальний сервер (`aiohttp.test_utils.TestServer`, uvicorn у потоці) | усе: з'єднання, заголовки, байти, тайм-аути | лише чужий сайт замінено своїм | парсинг, кодування, тайм-аути; так у News Hub знайшли `UnicodeDecodeError` ([крок 5](../tutorials/05_api_testing/fake_server.md)) |

## Що далі { #next }

Сторінку завантажено — тепер з неї треба дістати дані. Спершу подивись на неї так, як бачить браузер: [Chrome DevTools: вкладки Network і Elements для парсингу](browser_devtools.md) — інспектор, код сторінки, консоль і Network. Потім [Парсинг сайту на Python: BeautifulSoup з прикладами](html_parsing.md) — дерево, селектори, текст і адреси на справжньому парсері News Hub, а потім [Веб скрапінг: чи це законно, robots.txt і правила](scraping_responsibly.md).

Ти вмієш ходити до чужих API. Наступне питання — як виглядає API, до якого ходять **тебе**, коли його першу версію вже використовують клієнти, а вона має вади: [Як виправити старе REST API: приклад переходу v1 на v2](legacy_case.md) — що було не так у першій версії Meteo API, що змінила друга і як перевести клієнтів, нікого не зламавши.

**Джерела:** requests — [Quickstart](https://requests.readthedocs.io/en/latest/user/quickstart/), [Advanced Usage](https://requests.readthedocs.io/en/latest/user/advanced/) (Session Objects, Timeouts, Body Content Workflow); httpx — [QuickStart](https://www.python-httpx.org/quickstart/), [Clients](https://www.python-httpx.org/advanced/clients/), [Timeouts](https://www.python-httpx.org/advanced/timeouts/), [Resource Limits](https://www.python-httpx.org/advanced/resource-limits/), [Transports](https://www.python-httpx.org/advanced/transports/), [Async Support](https://www.python-httpx.org/async/), [Requests Compatibility](https://www.python-httpx.org/compatibility/); aiohttp — [Client Quickstart](https://docs.aiohttp.org/en/stable/client_quickstart.html), [Advanced Client Usage](https://docs.aiohttp.org/en/stable/client_advanced.html), [Testing](https://docs.aiohttp.org/en/stable/testing.html); [RFC 9110 — HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110) (§9.2 безпечні й ідемпотентні методи, §15.4 перенаправлення, §10.2.3 `Retry-After`); [MDN — Retry-After](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Retry-After); Python — [`asyncio.timeout`](https://docs.python.org/3/library/asyncio-task.html#asyncio.timeout), [`asyncio.Semaphore`](https://docs.python.org/3/library/asyncio-sync.html#asyncio.Semaphore).

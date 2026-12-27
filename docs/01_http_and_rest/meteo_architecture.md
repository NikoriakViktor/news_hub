---
title: "Архітектура API-сервісу: шари, клієнт, карта і Docker"
description: "Приклад архітектури невеликого сервісу на FastAPI: сховище, API, HTTP-клієнт і карта окремо, два контейнери в Docker Compose і тести для кожної частини."
---

# Архітектура API-сервісу: шари, клієнт, карта і Docker

**Коротко.** Розклади сервіс на частини, у кожної з яких одне завдання: сховище знає дані, API перекладає їх на HTTP, клієнт знає адреси й тайм-аути, а карта лише малює. Кожна частина звертається тільки до сусідньої, тож новий споживач, наприклад бот, не змушує переписувати решту.

> **Що ти винесеш з цього розділу.** Ти побачиш, як розкласти невеликий сервіс на частини, у кожної з яких одне завдання: звідки беруться дані, як вони зберігаються, який у них HTTP-контракт, хто цей контракт викликає і що показує екран. Ти пройдеш шлях одного запиту від карти до сховища, з'єднаєш два контейнери через Docker Compose і дізнаєшся, що тести перевіряють, а що ні. А головне — навчишся питати про кожну частину: «що вона знає і чого не знає?»

## Історія: одна зміна, що зачіпає все { #problem }

Дмитро підтримує Meteo API — сервіс погоди з метеостанцій України. Тарас хоче додати до нього Telegram-бота: «Покажи температуру в Дніпрі». Здається, справа на вечір.

Але в першій версії все переплетено:

- **Дашборд робить усе сам.** Сторінки Streamlit самі будують URL, самі викликають `requests` і самі розбирають відповіді.
- **Сервер теж робить усе сам.** Він сам ходить на ogimet.com по телеграми і сам пише їх у MongoDB.

Будь-яка зміна зачіпає все одразу. Перейменувати адресу — правити сторінки Streamlit. Змінити базу — правити маршрути. А коли ogimet лежав, лежав і дашборд. Щоб додати бота, Тарасу довелося б скопіювати з дашборда побудову URL, розбір відповідей і обробку помилок — і далі підтримувати дві копії.

Друга версія розділена на частини з одним завданням у кожної. У цьому розділі ми розберемо ці частини, шлях одного запиту від карти до сховища, з'єднання через Docker Compose і те, що перевіряють тести. Чому сам HTTP-контракт саме такий, пояснено в [кейсі v1 → v2](legacy_case.md).

Питання, яке ти розв'яжеш сам: **скільки файлів треба змінити, щоб додати бота поруч з картою?** Розгадка — [наприкінці](#solution).

## Ідея на високому рівні: ресторан { #mental-model }

Уяви ресторан.

- **Постачальник** привозить продукти раз на день. Кухня не біжить на ринок щоразу, коли хтось замовив салат.
- **Комора** зберігає продукти й знає, що де лежить. Вона не знає, хто їх замовив і як подаватимуть.
- **Кухар** знає рецепти: як із сирого продукту зробити страву.
- **Офіціант із меню** приймає замовлення за чіткими правилами: що можна замовити, як це назвати, що відповісти, коли страви немає.
- **Гість** читає меню й замовляє. На кухню він не заходить і не знає, де стоїть комора.

??? question "Подумай: ресторан вирішив замінити комору на більший склад. Кого це зачепить? А якщо замість гостя в залі прийде кур'єр служби доставки?"
    Заміна комори зачепить лише тих, хто з нею працює напряму, — кухню. Меню, офіціант і гості нічого не помітять.

    Кур'єр доставки замовляє за тим самим меню, що й гість у залі. Ні кухня, ні комора про нього не знають. Новий «клієнт» ресторану — не зміна ресторану.

    Секрет у тому, що кожен знає лише свого сусіда і лише те, що потрібно для його роботи. Саме так влаштована друга версія Meteo API.

Ось ті самі ролі в Meteo API v2:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    OG[("ogimet.com<br>getsynop, CSV")] -- "fetch_snapshot.py<br>раз на кілька годин" --> SNAP[("data/*.csv<br>знімок")]
    SNAP --> REPO["MeteoRepository<br>storage.py"]
    DEC["decode_synop<br>decoder.py"] --> REPO
    REPO --> API["Meteo API v2<br>app.py, create_app"]
    API -- "JSON по HTTP" --> CL["MeteoClient<br>weather_map/client.py"]
    CL --> MAP["карта погоди<br>weather_map/app.py"]
    CL --> SCR["скрипти, pandas"]
    TEST["tests/test_api.py<br>TestClient"] -.-> API

    class OG,SNAP decision
    class REPO,DEC step
    class API success
    class CL warning
    class MAP,SCR,TEST step
```

- **Постачальник** — `fetch_snapshot.py`: раз на кілька годин забирає телеграми з ogimet.com і пише знімок у CSV.
- **Кухар** — `decoder.py`: перетворює закодовану телеграму SYNOP на температуру, тиск, вітер. SYNOP — міжнародний формат, у якому метеостанції передають спостереження групами цифр.
- **Комора** — `storage.py`, клас `MeteoRepository`: станції, спостереження, пошук.
- **Офіціант із меню** — `app.py`: HTTP-контракт, тобто адреси, методи, коди, формат JSON.
- **Кур'єр, що знає меню** — `weather_map/client.py`, клас `MeteoClient`: єдине місце на боці клієнтів, яке знає HTTP.
- **Гості** — карта погоди (`weather_map/app.py`) і будь-які скрипти з pandas.

Головна таблиця розділу. Для кожної частини — що вона **знає** і чого **не знає**. Друга колонка важливіша за першу: саме незнання дозволяє міняти частини окремо.

| Частина | Файл | Знає | Не знає |
|---|---|---|---|
| завантажувач | [`fetch_snapshot.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/fetch_snapshot.py) | адресу ogimet, формат `getsynop`, паузи між запитами | хто й коли читатиме знімок |
| декодер | [`decoder.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/decoder.py) | групи телеграми SYNOP, формулу вологості | звідки телеграма |
| сховище | [`storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/storage.py) | станції, спостереження, пошук, `NotFoundError` / `ConflictError` | HTTP, коди відповідей, JSON |
| API | [`app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/app.py) | адреси, методи, коди, моделі тіла, пагінацію | що дані зі CSV, а не з бази; хто клієнт |
| клієнт | [`weather_map/client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/weather_map/client.py) | базову адресу, тайм-аут, сторінки, коди помилок | Streamlit, графіки |
| карта | [`weather_map/app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/weather_map/app.py) | вкладки, кольори, графіки | жодного URL, жодного коду статусу |

??? question "Подумай: чи може `storage.py` імпортувати щось з `app.py`? А `app.py` — з `storage.py`?"
    `app.py` імпортує `storage.py`: API потрібне сховище, щоб відповідати. А навпаки — ні: сховище не знає про HTTP.

    Це правило для всього застосунку. **Залежності йдуть в один бік:** карта → клієнт → HTTP → API → сховище → декодер. Жодна частина не імпортує ту, що вище за неї.

    Тому кожну можна замінити окремо: сховище — на PostgreSQL, карту — на Telegram-бота, `requests` у клієнті — на `httpx`. Заміна зачіпає лише ту частину, що міняється, і, можливо, її найближчого сусіда.

Тепер пройдемо частини по черзі, знизу вгору: від сховища до карти.

## Крок 1. Шари всередині API { #layers }

Усередині самого API є два шари: сховище (що зберігаємо) і застосунок FastAPI (як це віддаємо по HTTP).

### Сховище і винятки { #repository }

Що має зробити сховище, коли просять станцію, якої немає? Найпростіше — кинути `HTTPException(404)`: FastAPI сам перетворить його на відповідь. Але тоді сховище знатиме про HTTP. І скрипт, який читає сховище без жодного сервера, отримає дивний «HTTP-виняток».

??? question "Подумай: як сховищу повідомити «такої станції немає», не знаючи нічого про HTTP-коди?"
    Кинути **свій** виняток, названий мовою предметної області: `NotFoundError`. А вже API вирішить, що для HTTP-клієнта це означає `404`.

    Так кухар каже офіціантові «риби немає», а не «поверніть гостю код 404». Як це сказати гостю — справа офіціанта.

```python title="meteo_api/storage.py (фрагмент)"
class MeteoRepository:
    def __init__(self, stations=(), observations=()):
        self._lock = threading.Lock()
        self._stations = {s["wmo"]: dict(s) for s in stations}
        self._observations = {}                 # (wmo, datetime) → dict

    def get_station(self, wmo):
        try:
            return self._stations[wmo]
        except KeyError:
            raise NotFoundError(f"станцію {wmo} не знайдено") from None

    def add_observation(self, obs):
        self.get_station(obs["station"])
        key = (obs["station"], obs["time"])
        with self._lock:
            if key in self._observations:
                raise ConflictError(f"спостереження {obs['station']} на {format_time(obs['time'])} вже є")
            self._observations[key] = dict(obs)
        return self._observations[key]
```

Порядково:

- `self._stations` — словник «номер WMO → станція». WMO — міжнародний номер метеостанції (наприклад, `34504` — Дніпро).
- `self._observations` — словник «(номер станції, момент часу) → спостереження».
- `get_station` перетворює `KeyError` на `NotFoundError` з людським повідомленням. `from None` прибирає зі сліду помилки службовий `KeyError`.
- `add_observation` спершу перевіряє, що станція існує, потім — що такого спостереження ще немає. Інакше — `ConflictError`.

Що тут важливо:

- **Сховище говорить мовою предметної області.** Воно кидає `NotFoundError` і `ConflictError`, а не `HTTPException`. Що це `404` і `409`, вирішує API: два обробники в `create_app`.
- **Ключ спостереження — `(wmo, datetime)` в UTC.** Той самий природний ключ стоїть в адресі `/stations/{wmo}/observations/{moment}`, тому id-лічильник не потрібен. Природний ключ — ключ, який вже є в самих даних: одна станція не робить двох спостережень в один момент.

??? question "Подумай: навіщо `threading.Lock` у сховищі, яке живе в пам'яті одного процесу?"
    Бо синхронні маршрути FastAPI (`def`, а не `async def`) виконуються в пулі потоків. Два `POST` можуть писати одночасно, у двох потоках.

    Без блокування обидва можуть побачити «такого ключа ще немає» і обидва записати. Тоді один запис мовчки затре інший, і жоден не отримає `409`. `with self._lock:` робить перевірку і запис однією неподільною дією ([три типи ендпоінтів](../04_async/endpoint_types.md)).

### Фабрика застосунку { #factory }

Тепер другий шар: застосунок FastAPI. Як він отримує сховище?

??? question "Подумай: якщо маршрути імпортують глобальне сховище `repo = MeteoRepository.default()`, що станеться з тестами, які додають і видаляють спостереження?"
    Усі тести ділитимуть **одне** сховище. Тест, що видаляє спостереження, зламає тест, що його читає, — але лише якщо запустити їх у певному порядку. Такі тести то проходять, то падають.

    Щоб кожен тест мав свіже сховище, його треба **передавати** в застосунок, а не імпортувати. Для цього є функція-фабрика: вона отримує сховище і будує навколо нього новий застосунок.

```python title="meteo_api/app.py (фрагмент)"
def create_app(repo=None, with_api_types=True):
    repo = repo or MeteoRepository.default()
    imports = {}                                    # id → стан фонового імпорту
    app = FastAPI(title="Meteo API", version="2.0.0", ...)
    app.state.repo = repo

    @app.exception_handler(NotFoundError)
    def not_found(request, error):
        return JSONResponse(status_code=404, content={"detail": str(error)})
    ...
    if with_api_types:                               # RPC, GraphQL, SOAP, WebSocket, SSE, webhook
        from . import api_types
        api_types.install(app, repo)
    return app


app = create_app()                                   # для uvicorn meteo_api.app:app
```

Порядково:

- `create_app(repo=None, ...)` — фабрика. Не передали сховище — візьме сховище за замовчуванням.
- `app.state.repo = repo` — сховище «прикріплене» до застосунку.
- `@app.exception_handler(NotFoundError)` — обробник: коли будь-який маршрут кидає `NotFoundError`, клієнт отримує `404` з `{"detail": ...}`. Другий обробник так само робить з `ConflictError` відповідь `409`. Ось де «риби немає» стає кодом HTTP.
- `with_api_types` — чи додавати інші стилі API.
- `app = create_app()` — модульний застосунок для запуску через uvicorn.

Що тут важливо:

- **Сховище передається в застосунок, а не імпортується маршрутами.** Тест створює `create_app(repo)` зі своїм маленьким сховищем, і кожен тест отримує свіжий застосунок. Підміняти глобальні змінні не треба.
- **Модульний `app`** — для `uvicorn meteo_api.app:app`. Він створюється на сховищі за замовчуванням.
- **Інші стилі API** (`/rpc`, `/graphql`, `/soap`, `/ws/…`, `/events/…`, `/webhooks`) — окремий модуль [`api_types.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/api_types.py) над тим самим сховищем ([Які бувають API](api_styles.md)). REST-маршрути про них не знають.

У News Hub той самий принцип зроблено інакше: застосунок один, модульний, а залежності (сесія бази, Redis, LLM, скрейпери) підміняються через `dependency_overrides` ([Тестування FastAPI](../07_testing/testing_fastapi.md#overrides)).

## Крок 2. Шлях одного запиту { #request-flow }

Тепер з'єднаємо частини. Карта на вкладці «Карта» викликає `client.latest()` — «дай останнє спостереження кожної станції».

??? question "Подумай: через які частини пройде цей виклик і в якому порядку? Хто з них знає про HTTP?"
    Карта → `MeteoClient` → (HTTP) → FastAPI → `MeteoRepository`, і назад тим самим шляхом.

    Про HTTP знають лише двоє: клієнт і FastAPI. Карта отримує список словників. Сховище отримує виклик методу.

```mermaid
sequenceDiagram
    participant M as карта (Streamlit)
    participant C as MeteoClient
    participant A as FastAPI (app.py)
    participant R as MeteoRepository

    M->>C: latest()
    C->>A: GET /api/v1/observations/latest<br>timeout=5
    A->>R: repo.latest()
    R-->>A: останнє спостереження кожної станції
    A->>R: get_station(wmo) — назва, lat, lon
    A-->>C: 200 {"items": [...]}
    C->>C: last_exchange = метод, URL, статус, заголовки
    C-->>M: list of dict
    M->>M: DataFrame → px.scatter_map
```

Перевіримо це на живому сервері. `start_server()` запускає uvicorn у фоновому потоці, а запити йдуть через справжній `MeteoClient`:

```python
from client import MeteoClient, MeteoError, StationNotFound
from meteo_api.app import start_server

client = MeteoClient(start_server(port=8042))
client.latest()
client.observations("34504")
client.observations("99999")                         # → StationNotFound
MeteoClient("http://127.0.0.1:8099", timeout=1).latest()   # нікого немає → MeteoError
```

??? question "Подумай: що побачить код, який просить спостереження неіснуючої станції 99999, і `latest()` на порту, де нікого немає: код HTTP чи щось інше?"
    ```text
    --- 2. MeteoClient.latest()
       {'station': '34504', 'station_name': 'Дніпро', 'time': '2024-09-02T18:00Z', 'temperature': 25.1, 'lat': 48.6, 'lon': 34.967}
       last_exchange: {'request': 'GET http://127.0.0.1:8042/api/v1/observations/latest', 'status': 200} content-length: 381
    --- 3. MeteoClient.observations('34504')
       [{'time': '2024-09-02T18:00Z', 'temperature': 25.1, 'wind_speed': 6, 'pressure': 998.9}]
       last_exchange: GET http://127.0.0.1:8042/api/v1/stations/34504/observations?fields=time%2Ctemperature%2Cpressure%2Cwind_speed&limit=200&offset=0
    --- 4. помилки — винятки клієнта, а не коди HTTP
       StationNotFound: станцію 99999 не знайдено | status 404
       MeteoError: API недоступний: ConnectionError
    ```

    Код, що викликає клієнт, бачить **винятки клієнта**: `StationNotFound` і `MeteoError`. Код `404` лишився всередині (`| status 404` — це вже діагностика). А помилка мережі `ConnectionError` загорнута в `MeteoError`.

Ще дві речі з виводу:

- **Координати є.** `lat` / `lon` беруться зі станції (`stations_sample.csv` = рядок Дніпра зі `stations_ua.csv`), тож карта може поставити точку навіть на фікстурі ([дані](#snapshot)).

??? question "Подумай: клієнт просив поля в порядку `time,temperature,pressure,wind_speed`, а отримав `wind_speed` перед `pressure`. Чому? І чи це проблема?"
    **Порядок ключів задає модель відповіді, а не `fields=`.** Маршрут має `response_model=ObservationPage`, і FastAPI серіалізує поля в порядку оголошення в `Observation`. `response_model_exclude_unset=True` прибирає ті, яких не просили.

    Для JSON-об'єкта порядок ключів значення не має. Звертайся до поля за назвою, а не за позицією.

Крок за кроком для `observations("34504")`, з тими самими даними:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. MeteoClient._get"]
        direction LR
        Q1["GET …/stations/34504/observations<br>fields=time,temperature,…"] ~~~ Q2["limit=200<br>offset=0"]
    end
    subgraph S2 ["2. FastAPI: параметри"]
        direction LR
        V1{"hour, limit, offset,<br>fields коректні?"}
        V1 -- "ні" --> E1["422<br>detail[0].loc"]
    end
    subgraph S3 ["3. сховище"]
        direction LR
        R1["list_observations<br>34504 → 1 запис"] ~~~ R2["to_json(obs, names)<br>лише 4 поля"]
    end
    subgraph S4 ["4. сторінка"]
        direction LR
        P1["items: 1, total: 1<br>next: None"]
    end
    subgraph S5 ["5. клієнт"]
        direction LR
        L1{"next є?"}
        L1 -- "ні" --> D1["повернути items"]
    end
    S1 --> S2
    V1 -- "так" --> S3
    S3 --> S4 --> S5

    class Q1,Q2 step
    class V1,L1 decision
    class E1 error
    class R1,R2 step
    class P1 warning
    class D1 success
```

1. Клієнт будує запит: шлях, `fields`, `limit=200`, `offset=0`.
2. FastAPI перевіряє параметри. Якщо щось не так — `422`, і функція маршруту навіть не викликається.
3. Сховище знаходить один запис для станції `34504` і залишає лише чотири потрібні поля.
4. API загортає записи в сторінку: `items`, `total`, `next`.
5. Клієнт дивиться на `next`. Його немає — отже, сторінок більше немає, і клієнт віддає список.

## Крок 3. Клієнт: єдине місце, що знає HTTP { #client }

Ми бачили, що карта отримує список словників і винятки, а не відповіді HTTP. Хто робить це перетворення? `MeteoClient`. Це «кур'єр, що знає меню» з нашого ресторану.

??? question "Подумай: що має знати клієнт, щоб карта не знала про HTTP нічого? Перелічи, перш ніж дивитися код."
    - базову адресу API і повні шляхи;
    - скільки чекати (тайм-аут);
    - як гортати сторінки (`limit`, `offset`, `next`);
    - що означають коди відповідей і які винятки з них робити;
    - що робити, коли API недоступний.

    Ось усе це в одному класі:

```python title="weather_map/client.py (фрагмент)"
class MeteoClient:
    def __init__(self, base_url, timeout=5):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.last_exchange = None              # для «HTTP-інспектора»: що саме пішло й прийшло

    def _get(self, path, **params):
        try:
            response = self.session.get(f"{self.base_url}{path}", params=params, timeout=self.timeout)
        except requests.RequestException as error:
            raise MeteoError(f"API недоступний: {type(error).__name__}") from error
        self.last_exchange = {...}
        if response.status_code == 404:
            raise StationNotFound(response.json()["detail"])
        if not response.ok:
            raise MeteoError(f"GET {path}: {response.status_code}")
        return response.json()

    def observations(self, wmo, fields="time,temperature,pressure,wind_speed"):
        items, offset = [], 0
        while True:
            page = self._get(f"/api/v1/stations/{wmo}/observations", fields=fields, limit=200, offset=offset)
            items += page["items"]
            if page["next"] is None:
                return items
            offset += page["limit"]
```

Порядково:

- `requests.Session()` — один клієнт з пулом з'єднань на весь час життя `MeteoClient`.
- `_get` — єдине місце, де відбувається HTTP. Помилка мережі (`requests.RequestException`) стає `MeteoError`. Відповідь записується в `last_exchange` для «HTTP-інспектора». `404` стає `StationNotFound`, будь-який інший не-2xx — `MeteoError`.
- `observations` гортає сторінки: просить по 200 записів, додає їх до списку і зсуває `offset`, доки `next` не стане `None`.

Що дає такий клієнт:

- **Одна `Session` на клієнт** — з'єднання з API перевикористовується між запитами ([пул з'єднань](http_clients.md#pooling)).
- **Тайм-аут завжди.** Без нього карта зависне разом з API ([тайм-аути](http_clients.md#timeouts)).
- **Сторінки гортає клієнт.** Карта викликає `observations(wmo)` і отримує весь список; про `limit`, `offset` і `next` знає лише цей метод.
- **HTTP перетворюється на винятки предметної області.** `404` → `StationNotFound`, мережа → `MeteoError`. Карта ловить `MeteoError` і показує повідомлення, а не трасування.
- **`fields=`** — сервер віддає лише чотири поля, які потрібні графікам, а не всю телеграму.

Загальний патерн «свій клієнт до чужого API» з повторами й тестами без мережі — на сторінці [HTTP-клієнти](http_clients.md#api-client).

## Крок 4. Карта: лише відображення { #map }

[`weather_map/app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/weather_map/app.py) — Streamlit-сторінка з трьома вкладками:

- «Карта» — температура на станціях: синій — мороз, червоний — тепло;
- «Станція» — графіки температури й тиску;
- «HTTP-інспектор» — останній `client.last_exchange`.

Адресу API вона бере зі змінної середовища `METEO_API_URL`:

```python title="weather_map/app.py (фрагмент)"
API_URL = os.environ.get("METEO_API_URL", "http://127.0.0.1:8032")
client = MeteoClient(API_URL)
try:
    latest = pd.DataFrame(client.latest())
except MeteoError as error:
    st.error(f"Не вдалося отримати дані: {error}. Запусти API: `uvicorn meteo_api.app:app --port 8032`")
    st.stop()
```

Порядково:

- адреса API — зі змінної середовища, з запасним значенням для локального запуску;
- `client.latest()` повертає список словників, з якого одразу робиться таблиця pandas;
- `MeteoError` — єдиний виняток, який сторінка знає. Вона показує червоне повідомлення з підказкою і зупиняє скрипт (`st.stop()`).

Сторінку можна запустити без браузера через `streamlit.testing.v1.AppTest`.

??? question "Подумай: що покаже сторінка з живим API і що — коли на тій адресі нікого немає? Чи впаде вона з трасуванням?"
    ```text
    METEO_API_URL = http://127.0.0.1:8032
       title: 🌦️ Погода на метеостанціях України
       tabs: ['🗺️ Карта', '📈 Станція', '🔍 HTTP-інспектор']
       error: []
       info: []
       dataframe: [{'station': '34504', 'station_name': 'Дніпро', 'time': '2024-09-02T18:00Z', 'temperature': 25.1, 'pressure': 998.9, 'wind_speed': 6}]
       plotly_chart: 3
       HTTP-інспектор: {'request': 'GET http://127.0.0.1:8032/api/v1/stations/34504/observations?fields=time%2Ctemperature%2Cpressure%2Cwind_speed&limit=200&offset=0', 'status': 200} content-type: application/json
    METEO_API_URL = http://127.0.0.1:8099
       title: 🌦️ Погода на метеостанціях України
       tabs: []
       error: ['Не вдалося отримати дані: API недоступний: ConnectionError. Запусти API: `uvicorn meteo_api.app:app --port 8032`']
       info: []
       plotly_chart: 0
    ```

    **Без API сторінка не падає.** `MeteoError` → червоне повідомлення з підказкою, `st.stop()` — і вкладки навіть не будуються (`tabs: []`).

Ще дві речі з виводу:

- **На фікстурі карта вже з точкою.** Було: у `stations_sample.csv` координати були порожні, і карта показувала `st.info("У станцій немає координат — завантаж знімок…")` замість мапи. Стало: у фікстурі Дніпро з `lat` 48.6, `lon` 34.967, тож `info` порожній, а `plotly_chart: 3` — мапа на вкладці «Карта» і два графіки (температура, тиск) на вкладці «Станція». Підказка в коді лишилась: її побачиш, якщо в жодної станції немає `lat` / `lon` (`latest.dropna(subset=["lat", "lon", "temperature"])` порожній). Таблиця під мапою є в обох випадках.

??? question "Подумай: користувач відкрив вкладку «Карта», а HTTP-інспектор показує запит до `/stations/34504/observations` — запит вкладки «Станція». Чому не `latest`?"
    Бо Streamlit виконує **весь скрипт згори донизу**, усі вкладки одразу, а не лише ту, яку видно. Вкладка «Станція» будується після «Карти», тож її запит — останній. HTTP-інспектор показує саме останній запит.

## Крок 5. Дані: знімок, а не запит на кожен клік { #snapshot }

Тепер найнижчий шар — звідки взагалі беруться дані.

??? question "Подумай: що станеться з картою, якщо API на кожен запит клієнта ходитиме на ogimet.com, а ogimet ляже? А якщо карту відкриють сто людей одночасно?"
    У першому випадку ляже й карта: так і було в v1. У другому — сто запитів до ogimet, і чужий сайт нас заблокує.

    Тому API не ходить в ogimet.com на кожен запит клієнта. Як у ресторані: постачальник привозить продукти за розкладом, а кухня готує з того, що вже в коморі.

Окремий скрипт `python -m meteo_api.fetch_snapshot --days 3` раз на кілька годин завантажує телеграми 12 обласних центрів (з паузою між запитами й чесним `User-Agent`) і пише CSV. API читає готовий файл при старті. Якщо ogimet недоступний, API і карта працюють на останньому знімку.

Станції — окремо від телеграм. [`data/stations_ua.csv`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/data/stations_ua.csv) — 12 станцій WMO з координатами й висотою зі списку станцій NOAA ISD (`isd-history.csv`, колонки `LAT`, `LON`, `ELEV(M)`). Він лежить у репозиторії, бо координати станцій не змінюються щодня. Фікстура `stations_sample.csv` — рядок Дніпра з нього: `34504,Дніпро,48.600,34.967,143.0`.

Отже, файлів чотири:

| Файл | Що в ньому | Звідки |
|---|---|---|
| `stations_ua.csv` | 12 станцій з координатами | у репозиторії |
| `synop_ua.csv` | телеграми за останні дні | пише `fetch_snapshot.py` |
| `stations_sample.csv` | одна станція (Дніпро) | фікстура в репозиторії |
| `synop_sample.csv` | одна телеграма | фікстура в репозиторії |

Яку пару взяти, вирішує `MeteoRepository.default()`:

```python title="meteo_api/storage.py (фрагмент)"
@classmethod
def default(cls):
    """Знімок даних прикладу, а якщо його ще немає — маленька фікстура для тестів.

    Станції (`stations_ua.csv`, координати — зі списку станцій NOAA ISD) лежать у репозиторії; телеграми
    (`synop_ua.csv`) робить `fetch_snapshot.py`. Раніше перевірявся файл станцій, якого ніхто не створював,
    тож свіжий знімок не підхоплювався ніколи.
    """
    if (DATA_DIR / "synop_ua.csv").exists():
        return cls.from_files(DATA_DIR / "stations_ua.csv", DATA_DIR / "synop_ua.csv")
    return cls.from_files(DATA_DIR / "stations_sample.csv", DATA_DIR / "synop_sample.csv")
```

Є знімок телеграм (`synop_ua.csv`) — беремо повні дані. Немає — фікстуру. Докстрінг натякає, що колись тут була помилка. Її розслідування — у [справі 1](#pitfalls) нижче.

## Крок 6. Docker Compose: два сервіси з одного образу { #compose }

Залишилось запустити API й карту разом. Docker Compose описує кілька контейнерів і мережу між ними в одному файлі.

Спершу образ. Він один на обидва сервіси:

```dockerfile title="Dockerfile"
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY meteo_api ./meteo_api
COPY weather_map ./weather_map
ENV PYTHONUNBUFFERED=1
```

Тепер два сервіси:

```yaml title="docker-compose.yml"
services:
  api:
    build: .
    command: uvicorn meteo_api.app:app --host 0.0.0.0 --port 8032
    ports:
      - "8032:8032"
    healthcheck:
      # «контейнер запущено» ≠ «API відповідає»: без перевірки карта стартує раніше й перші запити падають
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8032/api/v1/stations?limit=1', timeout=3)"]
      interval: 5s
      timeout: 5s
      retries: 10
      start_period: 5s

  weather_map:
    build: .
    command: streamlit run weather_map/app.py --server.address 0.0.0.0 --server.port 8501 --server.headless true
    environment:
      - METEO_API_URL=http://api:8032
    ports:
      - "8501:8501"
    depends_on:
      api:
        condition: service_healthy
```

Порядково:

- обидва сервіси збираються з того самого `Dockerfile` (`build: .`); відрізняється лише `command`;
- `ports:` публікує порт контейнера на хості: `8032` для API, `8501` для карти;
- `healthcheck` — команда, яку Docker кожні 5 с виконує всередині контейнера API, щоб дізнатися, чи він справді відповідає;
- `METEO_API_URL=http://api:8032` — адреса API для карти;
- `depends_on` з `condition: service_healthy` — не запускати карту, доки API не стане «здоровим».

Запускаємо `docker compose up --build --wait` (чекати, доки всі сервіси стануть готовими) і перевіряємо ззовні та зсередини:

```text
$ docker compose up --build --wait                        # без рядків збирання образу
 Network meteo_api_default  Creating
 Network meteo_api_default  Created
 Container meteo_api-api-1  Creating
 Container meteo_api-api-1  Created
 Container meteo_api-weather_map-1  Creating
 Container meteo_api-weather_map-1  Created
 Container meteo_api-api-1  Starting
 Container meteo_api-api-1  Started
 Container meteo_api-api-1  Waiting
 Container meteo_api-api-1  Healthy
 Container meteo_api-weather_map-1  Starting
 Container meteo_api-weather_map-1  Started
 Container meteo_api-weather_map-1  Waiting
 Container meteo_api-api-1  Waiting
 Container meteo_api-api-1  Healthy
 Container meteo_api-weather_map-1  Healthy
$ docker compose ps --format 'table {{.Service}}\t{{.State}}\t{{.Status}}\t{{.Ports}}'
SERVICE       STATE     STATUS                   PORTS
api           running   Up 6 seconds (healthy)   0.0.0.0:8032->8032/tcp, [::]:8032->8032/tcp
weather_map   running   Up Less than a second    0.0.0.0:8501->8501/tcp, [::]:8501->8501/tcp
$ curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8032/docs
200
$ curl -s http://localhost:8501/_stcore/health
ok
$ docker compose exec -T weather_map python -c "..."      # зсередини контейнера карти
1                                                         # http://api:8032/api/v1/stations → total
URLError <urlopen error [Errno 111] Connection refused>   # http://localhost:8032/... 
$ curl -s http://localhost:8032/api/v1/stations/34504
{"wmo":"34504","name":"Дніпро","lat":48.6,"lon":34.967,"elevation":143.0}
$ docker compose logs api
api-1  | INFO:     192.168.16.1:32992 - "GET /docs HTTP/1.1" 200 OK
api-1  | INFO:     127.0.0.1:59640 - "GET /api/v1/stations?limit=1 HTTP/1.1" 200 OK
api-1  | INFO:     192.168.16.1:43070 - "GET /api/v1/stations/34504 HTTP/1.1" 200 OK
api-1  | INFO:     192.168.16.3:35164 - "GET /api/v1/stations HTTP/1.1" 200 OK
```

**Один образ — два процеси.** Код API і карти в одному образі, різні лише `command`. Для прикладу це простіше, ніж два `Dockerfile`. Ціна — карта тягне `fastapi`, а API — `streamlit` і `plotly`.

??? question "Подумай: у журналі API три різні адреси клієнтів — `192.168.16.1`, `192.168.16.3` і `127.0.0.1`. Хто є хто?"
    - `192.168.16.1` — запит з хоста через опублікований порт (наші `curl`).
    - `192.168.16.3` — запит з контейнера карти мережею Compose.
    - `127.0.0.1` — сам `healthcheck` усередині контейнера API (`/api/v1/stations?limit=1` кожні 5 секунд).

    Журнал API показує, хто його клієнт.

??? question "Подумай: `docker compose ps` показує `(healthy)` в API, але не в `weather_map`. А `up --wait` надрукував `weather_map-1 Healthy`. Як так?"
    **`(healthy)` лише в API.** У `weather_map` `healthcheck` немає, тому в `STATUS` просто `Up`. `--wait` вважає такий контейнер готовим, щойно його запущено, — звідси `weather_map-1 Healthy` у виводі `up`, хоча перевірки в нього немає.

Ще дві тонкі речі цього виводу — `Connection refused` зсередини карти і порядок старту — розібрані як [справи 2 і 3](#pitfalls).

## Крок 7. Тести { #tests }

Що з усього цього перевірено автоматично? Запустимо тести:

```text
$ pytest -v
tests/test_api.py::test_station_and_404 PASSED                           [  7%]
tests/test_api.py::test_decoded_observation PASSED                       [ 14%]
tests/test_api.py::test_fields_and_bad_fields PASSED                     [ 21%]
tests/test_api.py::test_create_conflict_validation PASSED                [ 28%]
tests/test_api.py::test_pagination PASSED                                [ 35%]
tests/test_api.py::test_patch_and_delete PASSED                          [ 42%]
tests/test_api.py::test_import_accepted PASSED                           [ 50%]
tests/test_api.py::test_bad_time_in_path_is_422 PASSED                   [ 57%]
tests/test_api.py::test_time_in_path_any_offset PASSED                   [ 64%]
tests/test_api.py::test_patch_null_temperature_rejected PASSED           [ 71%]
tests/test_api.py::test_unknown_body_fields_rejected PASSED              [ 78%]
tests/test_api.py::test_broken_import_csv_is_422_with_line PASSED        [ 85%]
tests/test_api.py::test_import_failure_is_reported PASSED                [ 92%]
tests/test_api.py::test_openapi_has_schemas PASSED                       [100%]
======================== 14 passed, 1 warning in 1.04s =========================
```

Час залежить від машини; `1 warning` — попередження Starlette про `httpx` у `TestClient`, не про код прикладу.

Тут фабрика з [кроку 1](#factory) окупається. Тести створюють застосунок на фікстурі з однією справжньою телеграмою (Дніпро, 02.09.2024 18:00 UTC), тож вони не залежать ні від мережі, ні від знімка:

```python title="tests/test_api.py (фрагмент)"
@pytest.fixture
def client():
    repo = MeteoRepository.from_files(DATA_DIR / "stations_sample.csv", DATA_DIR / "synop_sample.csv")
    return TestClient(create_app(repo))
```

Кожен тест отримує свіже сховище і свіжий застосунок. `TestClient` надсилає запити прямо в застосунок, без мережі.

Що закріплює кожен тест:

| Тест | Що закріплює |
|---|---|
| `test_station_and_404` | станція за WMO; невідома станція → `404` з номером у `detail` |
| `test_decoded_observation` | декодер: `25.1` °C, `998.9` / `1015.1` гПа, вологість `47` % |
| `test_fields_and_bad_fields` | `fields=time,temperature` → лише ці ключі; невідоме поле → `422` з `detail[0].loc == ["query", "fields"]` |
| `test_create_conflict_validation` | `201` + `Location`; повтор → `409`; `99` °C → `422` |
| `test_pagination` | `total`, `limit`, `next` з правильним `offset`; на останній сторінці `next is None` |
| `test_patch_and_delete` | `PATCH` змінює одне поле, решта лишається; `204`, повтор → `404` |
| `test_import_accepted` | `202` + `Location`; за ним — `done`, `added: 1` |
| `test_bad_time_in_path_is_422` | `GET …/вчора`, `PATCH …/2024-13-40T99:00Z`, `DELETE …/not-a-time` → `422`, а не `500` |
| `test_time_in_path_any_offset` | `…/2024-09-02T21:00+03:00` — той самий запис, що `18:00Z` (`25.1` °C) |
| `test_patch_null_temperature_rejected` | `{"temperature": null}` → `422`, температура лишилась `25.1`; `{"wind_speed": null}` → `200` |
| `test_unknown_body_fields_rejected` | `dew_point` у `POST`, одруківка `temprature` у `PATCH` → `422` |
| `test_broken_import_csv_is_422_with_line` | `{"csv": "34504,2024,09\n"}` → `422`, у `msg` — `рядок 1` |
| `test_import_failure_is_reported` | сховище кидає `RuntimeError("диск повний")` → `202`, далі `status: "failed"` і причина в `error` |
| `test_openapi_has_schemas` | схема `200` у `GET …/{moment}` — `Observation`, є `404`; у `components.schemas` — `Station`, `ObservationPage`, `ImportJob`, `ErrorOut` |

Сім останніх тестів у таблиці з'явились разом з виправленнями з [кейсу v1 → v2](legacy_case.md#v2-gaps): `500` на неправильний момент, `PATCH null`, мовчки відкинуті поля, імпорт, що завис у `running`, порожні схеми в OpenAPI, `400` для `fields=`. Порядок для кожної вади той самий: спершу тест, що падає, потім виправлення.

??? question "Подумай: подивись на схему частин на початку розділу. Які з них ці 14 тестів не торкаються взагалі?"
    Тести ходять лише в API через `TestClient`. Отже, **не** перевірено:

    - **`MeteoClient`** — пагінацію клієнта й перетворення `404` на `StationNotFound`. Його можна тестувати проти `TestClient` або з підміненим транспортом ([тестування клієнтів](http_clients.md#testing)).
    - **Карту.** `AppTest`, як у [кроці 4](#map), дає тест сторінки без браузера.
    - **Інші стилі API** (`api_types.py`, `grpc_meteo.py`) — їх показує [`api_styles_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/api_styles_demo.py), але він друкує результати і нічого не перевіряє.
    - **`fetch_snapshot.py` і `MeteoRepository.default()`.** Тому й не помітили, що `default()` перевіряв `stations_ua.csv`, якого скрипт не писав, і свіжий знімок не підхоплювався ([справа 1](#pitfalls)). Тест «після знімка `default()` бачить усі 12 станцій» зловив би це одразу.

## Розгадка історії { #solution }

Повернімось до Тараса і його Telegram-бота.

??? question "Подумай: скільки файлів Meteo API v2 треба змінити, щоб додати бота поруч з картою?"
    **Жодного.** Бот — ще один «гість» ресторану. Він створює `MeteoClient` і викликає ті самі методи, що й карта: `latest()`, `observations(wmo)`. Ловить той самий `MeteoError`. Про URL, сторінки, коди й тайм-аути він не знає нічого — так само, як карта.

    Нового коду — лише сам бот: як відповісти користувачу в Telegram. Тобто шар відображення, і нічого більше.

    А якби Дмитро захотів замінити CSV на PostgreSQL? Змінилося б лише сховище, бо API знає тільки його методи й винятки. Замінити `requests` на `httpx`? Лише `client.py`.

Це і є відповідь на питання розділу. Архітектура — не набір папок, а рішення про те, **хто що знає**. Якщо кожна частина знає лише свого сусіда, зміна зачіпає одне місце.

## Пастки: три маленькі розслідування { #pitfalls }

### Справа 1. Свіжий знімок, якого ніхто не бачить

Раніше `default()` виглядав інакше: він перемикався на знімок, лише коли існував `stations_ua.csv`. А `fetch_snapshot.py` писав тільки `synop_ua.csv`.

??? question "Подумай: поруч з фікстурою поклали `synop_ua.csv`. Що візьме старий `default()` — знімок чи фікстуру?"
    ```text
    ['stations_sample.csv', 'synop_sample.csv', 'synop_ua.csv']
    default(): [{'wmo': '34504', 'name': 'Дніпро', 'lat': None, 'lon': None, 'elevation': None}]
    ```

    Фікстуру з однією станцією без координат. Щоб карта показала 12 станцій, потрібен був `stations_ua.csv` (`wmo,name,lat,lon,elevation`), а жоден скрипт прикладу його не робив. Свіжий знімок не підхоплювався ніколи.

**Стало.** `stations_ua.csv` — у репозиторії, а `default()` перевіряє файл, який справді з'являється після `fetch_snapshot.py`, — `synop_ua.csv` (код — у [кроці 5](#snapshot)). Без знімка:

```text
['stations_sample.csv', 'stations_ua.csv', 'synop_sample.csv']
[{'wmo': '34504', 'name': 'Дніпро', 'lat': 48.6, 'lon': 34.967, 'elevation': 143.0}]
```

Той самий дослід, що й «було»: поруч кладемо `synop_ua.csv` (тут — копія фікстури з однією телеграмою):

```text
['stations_sample.csv', 'stations_ua.csv', 'synop_sample.csv', 'synop_ua.csv']
default(): 12 станцій; {'wmo': '33135', 'name': 'Чернігів', 'lat': 51.467, 'lon': 31.25, 'elevation': 141.0} …
['Чернігів', 'Суми', 'Рівне', 'Житомир', 'Київ', 'Львів', 'Тернопіль', 'Хмельницький', 'Полтава', 'Одеса', 'Харків', 'Дніпро']
```

**Правило.** Умова «є знімок» має перевіряти саме той файл, який пише завантажувач. Довідкові дані, що майже не змінюються (координати станцій), — у репозиторії поруч з кодом, а не в знімку.

### Справа 2. `localhost`, де нікого немає

Подивись ще раз на рядки з виводу Compose, виконані зсередини контейнера карти:

```text
$ docker compose exec -T weather_map python -c "..."      # зсередини контейнера карти
1                                                         # http://api:8032/api/v1/stations → total
URLError <urlopen error [Errno 111] Connection refused>   # http://localhost:8032/... 
```

??? question "Подумай: з хоста `curl http://localhost:8032/...` працює. Чому зсередини контейнера карти та сама адреса дає `Connection refused`?"
    **`localhost` у контейнері — сам контейнер.** Кожен контейнер має свій `localhost`. Усередині `weather_map` на порту 8032 ніхто не слухає: API живе в іншому контейнері.

    А `api:8032` працює: `api` — ім'я сервісу, яке DNS мережі Compose перетворює на адресу контейнера API ([мережі Compose](../10_docker_and_ci/compose.md#networks)). Тому `METEO_API_URL=http://api:8032`.

**Правило:** до іншого контейнера звертаються за іменем сервісу Compose, а не через `localhost`.

### Справа 3. Карта, що відкривається раніше за API

Колись у `docker-compose.yml` стояло просто `depends_on: [api]`.

??? question "Подумай: `depends_on: [api]` гарантує, що API вже відповідає, коли стартує карта?"
    Ні. Він чекав лише, поки контейнер API **запуститься**. Якщо карта відкривалась раніше, ніж uvicorn почав слухати порт, вона показувала повідомлення `MeteoError`, і лише наступне оновлення сторінки отримувало дані.

    «Контейнер запущено» і «API відповідає» — різні речі. Між ними — імпорт модулів, читання CSV, старт uvicorn.

**Стало:** `healthcheck` робить справжній HTTP-запит до API (`python -c "import urllib.request; …"` — у `python:3.12-slim` немає `curl`), а `condition: service_healthy` тримає `weather_map`, доки API не стане `healthy`. У виводі `up --wait` це видно за порядком: `api-1 Healthy` → `weather_map-1 Starting` ([depends_on](../10_docker_and_ci/compose.md#depends-on)).

**Правило:** «чекати готовності» — це `healthcheck` + `condition: service_healthy`, а не просто `depends_on`.

## Типові помилки { #mistakes }

Усі пастки розділу в одній таблиці: що роблять неправильно, чим це закінчується і як правильно.

| Помилка | Наслідок | Як правильно |
|---|---|---|
| URL і `requests.get` прямо в коді сторінок | перейменування адреси — правки по всьому фронтенду | один клас-клієнт; сторінки викликають методи |
| `HTTPException` у сховищі | сховище прив'язане до HTTP, його не використати зі скрипта | винятки предметної області; коди — в обробниках API |
| глобальне сховище, яке імпортують маршрути | тести ділять стан і залежать від порядку | `create_app(repo)` або залежність FastAPI |
| запит до зовнішнього сайту на кожен запит клієнта | повільно; зовнішній сайт лежить — лежить і твій API | знімок за розкладом, API читає знімок |
| `localhost` як адреса іншого контейнера | `Connection refused` | ім'я сервісу Compose: `http://api:8032` |
| `depends_on` як «чекати готовності» | карта стартує раніше за API | `healthcheck` + `condition: service_healthy` |
| тести лише сервера | клієнт і карта ламаються непомітно | тести клієнта проти `TestClient`, `AppTest` для сторінки |

## Налагодження { #debugging }

Коли щось не працює, іди по ланцюжку частин від карти до сховища і перевіряй кожну ланку окремо.

- **Карта пише «API недоступний»** — перевір адресу: `echo $METEO_API_URL`, `curl $METEO_API_URL/api/v1/stations`. У Compose — `docker compose exec weather_map python -c "import urllib.request; print(urllib.request.urlopen('http://api:8032/api/v1/stations').status)"`.
- **Що саме пішло в API** — вкладка «HTTP-інспектор» або `client.last_exchange` у скрипті: метод, повний URL з параметрами, статус, заголовки.
- **Карта без точок** — у станцій немає `lat` / `lon`: подивись `GET /api/v1/stations`. Координати беруться з `stations_ua.csv` (знімок) чи `stations_sample.csv` (фікстура); порожня клітинка в CSV стає `null`. Яке сховище взято, видно з кількості станцій: `total: 1` — фікстура, бо `synop_ua.csv` немає ([дані](#snapshot)).
- **Чи бачить API запити карти** — `docker compose logs -f api`: адреса з мережі Compose (`192.168.x.y`, не `.1`) — це контейнер карти.
- **Тест проходить, а живий сервер ні** — `TestClient` виконує фонові задачі до відповіді, а uvicorn — після. Перевір на живому сервері: `start_server()` у фоновому потоці.

## Безпека { #security }

Приклад навчальний і працює на твоєму комп'ютері. Ось що треба змінити, перш ніж виставляти щось подібне в мережу.

- **Ні API, ні карта не мають автентифікації**, а `POST`, `PATCH`, `DELETE` і `/imports` змінюють дані. Для прикладу на `localhost` це прийнятно. Для сервера в мережі запис має бути закритий ([автентифікація](../08_security/authentication.md)), а порт API — не опублікований назовні, якщо його клієнт лише карта: тоді досить мережі Compose без `ports:`.
- **`0.0.0.0:8032` в `ports:`** відкриває API на всіх інтерфейсах хоста, не лише на `localhost`. Для локальної розробки — `"127.0.0.1:8032:8032"`.
- **HTTP-інспектор показує заголовки відповіді.** Додаси в клієнт токен — заголовки **запиту** туди не мають потрапити.
- **`fetch_snapshot.py` ходить на чужий сайт**: пауза між запитами, тайм-аут, чесний `User-Agent` — це не ввічливість, а умова, щоб тебе не заблокували.
- **Дані зі знімка — теж ззовні.** Пошкоджену телеграму `decode_synop` пропускає (`None` → `skipped`), а не валить імпорт. Межа довіри — на сторінці [Де перевіряти дані в застосунку: Pydantic на вході](../02_typing_and_pydantic/trust_boundary.md).

## У News Hub { #news-hub }

News Hub побудований за тими самими принципами, але деякі рішення там інші:

| Meteo API | News Hub | Різниця |
|---|---|---|
| `MeteoRepository` (CSV у пам'яті) | `NewsRepository` (SQLAlchemy, [крок 3](../tutorials/03_sqlalchemy_alembic/index.md)) | той самий принцип: SQL і зберігання — в одному класі |
| `create_app(repo)` | модульний `app` + `dependency_overrides` | інший спосіб підмінити залежності в тестах |
| `fetch_snapshot.py` → CSV | скрейпер rbc.ua + `data/rbc_news_snapshot.json` як `source="snapshot"` | у News Hub збір запускає API (`POST /api/scrape`), а знімок — запасний варіант і тестові дані |
| карта ходить в API по HTTP через `MeteoClient` | бот читає ту саму базу через репозиторій, без HTTP ([крок 9](../tutorials/09_telegram_bot/index.md)) | бот живе в тому ж коді, тому окремий HTTP-клієнт йому не потрібен |
| один образ, два сервіси в Compose | один образ `news_hub:11` для API, міграцій і бота ([крок 11](../tutorials/11_compose_deploy/index.md)) | той самий прийом: різні лише `command` |

## Підсумок { #summary }

1. **Кожна частина має одне завдання** і знає лише свого сусіда. Залежності йдуть в один бік: карта → клієнт → HTTP → API → сховище → декодер.
2. **Сховище говорить мовою предметної області** (`NotFoundError`, `ConflictError`), а API перекладає це на коди HTTP в обробниках винятків.
3. **Клієнт — єдине місце, що знає HTTP** на боці споживачів: адреса, тайм-аут, сторінки, коди → винятки. Новий споживач (бот) не змінює ні API, ні клієнта.
4. **Дані з чужого сайту — знімком за розкладом**, а не запитом на кожен клік.
5. **У Compose** контейнери звертаються один до одного за іменем сервісу, а «готовність» — це `healthcheck`, а не `depends_on`.

## Перевір себе { #questions }

1. Чому `MeteoRepository` кидає `NotFoundError`, а не `HTTPException(404)`?
2. Навіщо `create_app(repo)`, якщо є модульний `app`?
3. Що станеться з картою, якщо API не запущений? Де це обробляється?
4. Чому в Compose `METEO_API_URL=http://api:8032`, а не `http://localhost:8032`?
5. Чи гарантує `depends_on: [api]`, що API вже відповідає, коли стартує карта?
6. Що з архітектури не покрито тестами і як це перевірити?
7. Чому API читає знімок, а не ходить в ogimet на кожен запит?

??? success "Відповіді"

    1. Сховище не знає про HTTP: його можна викликати зі скрипта чи тесту. Що `NotFoundError` — це `404`, вирішує обробник в `create_app`.
    2. Тест передає своє сховище, і кожен тест отримує свіжий застосунок без спільного стану. Модульний `app` потрібен лише для `uvicorn meteo_api.app:app`.
    3. `MeteoClient` перетворює `requests.RequestException` на `MeteoError`, сторінка ловить її, показує `st.error` і зупиняється (`st.stop()`).
    4. Кожен контейнер має свій `localhost`. `api` — ім'я сервісу, яке DNS мережі Compose перетворює на адресу контейнера API.
    5. Ні. Лише що контейнер API запущено. Готовність — `healthcheck` і `condition: service_healthy`, як тепер у `docker-compose.yml` прикладу.
    6. `MeteoClient`, карта, `api_types.py`, `fetch_snapshot.py`. Клієнт — тести проти `TestClient`; карта — `AppTest`; знімок — тест, що після скрипта `default()` бачить усі станції.
    7. Швидкість і незалежність: відповідь з пам'яті, а недоступний ogimet не ламає API й карту. До того ж ogimet не перевантажується запитами кожного користувача.

## Довідка { #reference }

Копія головної таблиці розділу для швидкого пошуку. Пояснення — у [ідеї](#mental-model) і кроках вище.

| Частина | Файл | Знає | Не знає |
|---|---|---|---|
| завантажувач | `meteo_api/fetch_snapshot.py` | адресу ogimet, формат `getsynop`, паузи між запитами | хто й коли читатиме знімок |
| декодер | `meteo_api/decoder.py` | групи телеграми SYNOP, формулу вологості | звідки телеграма |
| сховище | `meteo_api/storage.py` | станції, спостереження, пошук, `NotFoundError` / `ConflictError` | HTTP, коди відповідей, JSON |
| API | `meteo_api/app.py` | адреси, методи, коди, моделі тіла, пагінацію | що дані зі CSV, а не з бази; хто клієнт |
| клієнт | `weather_map/client.py` | базову адресу, тайм-аут, сторінки, коди помилок | Streamlit, графіки |
| карта | `weather_map/app.py` | вкладки, кольори, графіки | жодного URL, жодного коду статусу |

Запуск: API — `uvicorn meteo_api.app:app --port 8032`; карта — `streamlit run weather_map/app.py`; разом — `docker compose up --build --wait`; тести — `pytest -v`; знімок — `python -m meteo_api.fetch_snapshot --days 3`.

## Що далі { #next }

Ти бачив, як розкласти невеликий сервіс на частини і з'єднати їх по HTTP. Далі природне питання — як написати такий сервіс самому, щоб він сам перевіряв запити й описував себе: [Основи FastAPI: ендпоінти, параметри, Pydantic і Depends](../03_fastapi_core/README.md) — звичайна функція з анотаціями типів стає HTTP-ендпоінтом. А докладно про перевірку даних — у [Частині III. Типи і Pydantic](../02_typing_and_pydantic/README.md), анотації типів, моделі Pydantic і межа довіри між даними ззовні й кодом, який їм вірить.

**Джерела:** FastAPI — [Bigger Applications — Multiple Files](https://fastapi.tiangolo.com/tutorial/bigger-applications/), [Handling Errors — Install custom exception handlers](https://fastapi.tiangolo.com/tutorial/handling-errors/#install-custom-exception-handlers), [Testing](https://fastapi.tiangolo.com/tutorial/testing/), [Background Tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/); requests — [Session Objects](https://requests.readthedocs.io/en/latest/user/advanced/#session-objects), [Timeouts](https://requests.readthedocs.io/en/latest/user/advanced/#timeouts); Streamlit — [App testing](https://docs.streamlit.io/develop/concepts/app-testing), [`st.stop`](https://docs.streamlit.io/develop/api-reference/execution-flow/st.stop); Docker — [Networking in Compose](https://docs.docker.com/compose/how-tos/networking/), [Control startup order](https://docs.docker.com/compose/how-tos/startup-order/); [WMO — Manual on Codes, FM 12 SYNOP](https://library.wmo.int/idurl/4/35713); [pymetdecoder](https://pypi.org/project/pymetdecoder/).

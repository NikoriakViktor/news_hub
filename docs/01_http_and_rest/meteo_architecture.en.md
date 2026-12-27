---
title: "API Architecture Example: Layers, Client, Map and Docker"
description: "An architecture example for a small FastAPI service: storage, API, HTTP client and map kept apart, two Docker Compose containers and tests for each part."
---

# API Architecture Example: Layers, Client, Map and Docker

**In short.** Split the service into parts with one job each: the storage knows the data, the API translates it into HTTP, the client knows addresses and timeouts, and the map only draws. Each part talks only to its neighbour, so a new consumer such as a bot does not force you to rewrite the rest.

> **What you will take away from this chapter.** You will see how to split a small service into parts, each with one job: where the data comes from, how it is stored, what HTTP contract it has, who calls that contract and what the screen shows. You will walk the path of one request from the map to the storage, connect two containers with Docker Compose and find out what the tests check and what they do not. And most important, you will learn to ask about every part: "what does it know and what does it not know?"

## Story: one change that touches everything { #problem }

Dmytro maintains Meteo API, a weather service built on data from the weather stations of Ukraine. Taras wants to add a Telegram bot to it: "Show the temperature in Dnipro." It looks like an evening's work.

But in the first version everything is tangled:

- **The dashboard does everything itself.** The Streamlit pages build URLs themselves, call `requests` themselves and parse responses themselves.
- **The server does everything itself too.** It goes to ogimet.com for the telegrams itself and writes them into MongoDB itself.

Any change touches everything at once. Rename an address: edit the Streamlit pages. Change the database: edit the routes. And when ogimet was down, the dashboard was down too. To add a bot, Taras would have to copy the URL building, response parsing and error handling from the dashboard, and then maintain two copies.

The second version is split into parts with one job each. In this chapter we will look at these parts, the path of one request from the map to the storage, the connection through Docker Compose and what the tests check. Why the HTTP contract itself is exactly like this is explained in the [v1 → v2 case study](legacy_case.md).

A question you will solve yourself: **how many files do you have to change to add a bot next to the map?** The answer is [at the end](#solution).

## The high-level idea: a restaurant { #mental-model }

Imagine a restaurant.

- A **supplier** delivers food once a day. The kitchen does not run to the market every time somebody orders a salad.
- The **pantry** stores the food and knows where everything is. It does not know who ordered it or how it will be served.
- The **cook** knows the recipes: how to turn a raw product into a dish.
- The **waiter with a menu** takes orders by clear rules: what you can order, what to call it, what to answer when a dish is not available.
- The **guest** reads the menu and orders. The guest does not go into the kitchen and does not know where the pantry is.

??? question "Think: the restaurant decided to replace the pantry with a bigger warehouse. Whom will this touch? And if a delivery courier comes into the hall instead of a guest?"
    Replacing the pantry touches only those who work with it directly, that is, the kitchen. The menu, the waiter and the guests will notice nothing.

    A delivery courier orders from the same menu as a guest in the hall. Neither the kitchen nor the pantry knows about the courier. A new "client" of the restaurant is not a change to the restaurant.

    The secret is that everyone knows only their neighbour and only what their own job needs. That is exactly how the second version of Meteo API is built.

Here are the same roles in Meteo API v2:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    OG[("ogimet.com<br>getsynop, CSV")] -- "fetch_snapshot.py<br>every few hours" --> SNAP[("data/*.csv<br>snapshot")]
    SNAP --> REPO["MeteoRepository<br>storage.py"]
    DEC["decode_synop<br>decoder.py"] --> REPO
    REPO --> API["Meteo API v2<br>app.py, create_app"]
    API -- "JSON over HTTP" --> CL["MeteoClient<br>weather_map/client.py"]
    CL --> MAP["weather map<br>weather_map/app.py"]
    CL --> SCR["scripts, pandas"]
    TEST["tests/test_api.py<br>TestClient"] -.-> API

    class OG,SNAP decision
    class REPO,DEC step
    class API success
    class CL warning
    class MAP,SCR,TEST step
```

- **Supplier**: `fetch_snapshot.py`, which every few hours takes telegrams from ogimet.com and writes a snapshot to CSV.
- **Cook**: `decoder.py`, which turns an encoded SYNOP telegram into temperature, pressure and wind. SYNOP is an international format in which weather stations send observations as groups of digits.
- **Pantry**: `storage.py`, the `MeteoRepository` class: stations, observations, search.
- **Waiter with a menu**: `app.py`, the HTTP contract, that is, addresses, methods, codes, JSON format.
- **The courier who knows the menu**: `weather_map/client.py`, the `MeteoClient` class, the only place on the client side that knows HTTP.
- **Guests**: the weather map (`weather_map/app.py`) and any scripts with pandas.

The main table of the chapter. For each part, what it **knows** and what it **does not know**. The second column is more important than the first: it is the not knowing that lets you change parts separately.

| Part | File | Knows | Does not know |
|---|---|---|---|
| loader | [`fetch_snapshot.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/fetch_snapshot.py) | the ogimet address, the `getsynop` format, pauses between requests | who will read the snapshot and when |
| decoder | [`decoder.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/decoder.py) | the groups of a SYNOP telegram, the humidity formula | where the telegram came from |
| storage | [`storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/storage.py) | stations, observations, search, `NotFoundError` / `ConflictError` | HTTP, status codes, JSON |
| API | [`app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/app.py) | addresses, methods, codes, body models, pagination | that the data comes from CSV and not a database; who the client is |
| client | [`weather_map/client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/weather_map/client.py) | the base address, the timeout, pages, error codes | Streamlit, charts |
| map | [`weather_map/app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/weather_map/app.py) | tabs, colours, charts | not a single URL, not a single status code |

??? question "Think: can `storage.py` import something from `app.py`? And `app.py` from `storage.py`?"
    `app.py` imports `storage.py`: the API needs the storage to answer. But not the other way round: the storage does not know about HTTP.

    This is a rule for the whole application. **Dependencies go one way:** map → client → HTTP → API → storage → decoder. No part imports the one above it.

    So each one can be replaced separately: the storage with PostgreSQL, the map with a Telegram bot, `requests` in the client with `httpx`. The replacement touches only the part that changes and perhaps its nearest neighbour.

Now let's go through the parts one by one, bottom up: from the storage to the map.

## Step 1. Layers inside the API { #layers }

Inside the API itself there are two layers: the storage (what we keep) and the FastAPI application (how we serve it over HTTP).

### Storage and exceptions { #repository }

What should the storage do when asked for a station that does not exist? The easiest thing is to raise `HTTPException(404)`: FastAPI will turn it into a response by itself. But then the storage would know about HTTP. And a script that reads the storage without any server would get a strange "HTTP exception".

??? question "Think: how can the storage say "there is no such station" while knowing nothing about HTTP codes?"
    Raise **your own** exception, named in the language of the domain: `NotFoundError`. And the API decides that for an HTTP client this means `404`.

    Just as the cook tells the waiter "there is no fish", not "give the guest code 404". How to tell the guest is the waiter's business.

```python title="meteo_api/storage.py (fragment)"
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

The messages in this code mean "station … not found" and "the observation … already exists".

Line by line:

- `self._stations` is a dictionary "WMO number → station". WMO is the international number of a weather station (for example, `34504` is Dnipro).
- `self._observations` is a dictionary "(station number, moment of time) → observation".
- `get_station` turns a `KeyError` into a `NotFoundError` with a human message. `from None` removes the internal `KeyError` from the traceback.
- `add_observation` first checks that the station exists, then that there is no such observation yet. Otherwise it raises `ConflictError`.

What matters here:

- **The storage speaks the language of the domain.** It raises `NotFoundError` and `ConflictError`, not `HTTPException`. That these are `404` and `409` is decided by the API: two handlers in `create_app`.
- **The observation key is `(wmo, datetime)` in UTC.** The same natural key is in the address `/stations/{wmo}/observations/{moment}`, so no id counter is needed. A natural key is a key that is already in the data itself: one station does not make two observations at one moment.

??? question "Think: why is there a `threading.Lock` in a storage that lives in the memory of one process?"
    Because synchronous FastAPI routes (`def`, not `async def`) run in a thread pool. Two `POST` requests can write at the same time, in two threads.

    Without a lock both can see "there is no such key yet" and both write. Then one record silently overwrites the other, and neither gets `409`. `with self._lock:` makes the check and the write one indivisible action ([three kinds of endpoints](../04_async/endpoint_types.md)).

### The application factory { #factory }

Now the second layer: the FastAPI application. How does it get the storage?

??? question "Think: if the routes import a global storage `repo = MeteoRepository.default()`, what happens to tests that add and delete observations?"
    All tests would share **one** storage. A test that deletes an observation would break a test that reads it, but only if you run them in a certain order. Such tests sometimes pass and sometimes fail.

    For every test to have a fresh storage, it has to be **passed** into the application rather than imported. That is what a factory function is for: it receives a storage and builds a new application around it.

```python title="meteo_api/app.py (fragment)"
def create_app(repo=None, with_api_types=True):
    repo = repo or MeteoRepository.default()
    imports = {}                                    # id → state of a background import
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


app = create_app()                                   # for uvicorn meteo_api.app:app
```

Line by line:

- `create_app(repo=None, ...)` is the factory. If no storage is passed, it takes the default one.
- `app.state.repo = repo`: the storage is "attached" to the application.
- `@app.exception_handler(NotFoundError)` is a handler: when any route raises `NotFoundError`, the client gets `404` with `{"detail": ...}`. A second handler does the same with `ConflictError`, giving `409`. This is where "there is no fish" becomes an HTTP code.
- `with_api_types` controls whether to add the other styles of API.
- `app = create_app()` is the module-level application for running with uvicorn.

What matters here:

- **The storage is passed into the application, not imported by the routes.** A test creates `create_app(repo)` with its own small storage, and each test gets a fresh application. No global variables need to be replaced.
- **The module-level `app`** is for `uvicorn meteo_api.app:app`. It is created on the default storage.
- **The other API styles** (`/rpc`, `/graphql`, `/soap`, `/ws/…`, `/events/…`, `/webhooks`) are a separate module, [`api_types.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/api_types.py), over the same storage ([What Kinds of API There Are](api_styles.md)). The REST routes know nothing about them.

In News Hub the same principle is done differently: there is one module-level application, and the dependencies (database session, Redis, LLM, scrapers) are replaced through `dependency_overrides` ([Testing FastAPI](../07_testing/testing_fastapi.md#overrides)).

## Step 2. The path of one request { #request-flow }

Now let's connect the parts. The map on the "Map" tab calls `client.latest()`, meaning "give me the latest observation of each station".

??? question "Think: which parts will this call pass through, and in what order? Which of them knows about HTTP?"
    Map → `MeteoClient` → (HTTP) → FastAPI → `MeteoRepository`, and back the same way.

    Only two know about HTTP: the client and FastAPI. The map gets a list of dictionaries. The storage gets a method call.

```mermaid
sequenceDiagram
    participant M as map (Streamlit)
    participant C as MeteoClient
    participant A as FastAPI (app.py)
    participant R as MeteoRepository

    M->>C: latest()
    C->>A: GET /api/v1/observations/latest<br>timeout=5
    A->>R: repo.latest()
    R-->>A: latest observation of each station
    A->>R: get_station(wmo): name, lat, lon
    A-->>C: 200 {"items": [...]}
    C->>C: last_exchange = method, URL, status, headers
    C-->>M: list of dict
    M->>M: DataFrame → px.scatter_map
```

Let's check this on a live server. `start_server()` starts uvicorn in a background thread, and the requests go through the real `MeteoClient`:

```python
from client import MeteoClient, MeteoError, StationNotFound
from meteo_api.app import start_server

client = MeteoClient(start_server(port=8042))
client.latest()
client.observations("34504")
client.observations("99999")                         # → StationNotFound
MeteoClient("http://127.0.0.1:8099", timeout=1).latest()   # nobody there → MeteoError
```

??? question "Think: what will the code see that asks for observations of the non-existent station 99999, and `latest()` on a port where nobody is there: an HTTP code or something else?"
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

    The section titles in the output mean "errors are client exceptions, not HTTP codes"; the messages mean "station 99999 not found" and "the API is unavailable". `Дніпро` is the city of Dnipro.

    The code that calls the client sees **client exceptions**: `StationNotFound` and `MeteoError`. The code `404` stayed inside (`| status 404` is already diagnostics). And the network error `ConnectionError` is wrapped in `MeteoError`.

Two more things from the output:

- **There are coordinates.** `lat` / `lon` are taken from the station (`stations_sample.csv` is the Dnipro row from `stations_ua.csv`), so the map can put a point even on the fixture ([data](#snapshot)).

??? question "Think: the client asked for the fields in the order `time,temperature,pressure,wind_speed`, but got `wind_speed` before `pressure`. Why? And is it a problem?"
    **The order of keys is set by the response model, not by `fields=`.** The route has `response_model=ObservationPage`, and FastAPI serialises the fields in the order they are declared in `Observation`. `response_model_exclude_unset=True` removes those that were not asked for.

    For a JSON object the order of keys does not matter. Refer to a field by its name, not by its position.

Step by step for `observations("34504")`, with the same data:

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
    subgraph S2 ["2. FastAPI: parameters"]
        direction LR
        V1{"are hour, limit, offset,<br>fields valid?"}
        V1 -- "no" --> E1["422<br>detail[0].loc"]
    end
    subgraph S3 ["3. storage"]
        direction LR
        R1["list_observations<br>34504 → 1 record"] ~~~ R2["to_json(obs, names)<br>only 4 fields"]
    end
    subgraph S4 ["4. page"]
        direction LR
        P1["items: 1, total: 1<br>next: None"]
    end
    subgraph S5 ["5. client"]
        direction LR
        L1{"is there a next?"}
        L1 -- "no" --> D1["return items"]
    end
    S1 --> S2
    V1 -- "yes" --> S3
    S3 --> S4 --> S5

    class Q1,Q2 step
    class V1,L1 decision
    class E1 error
    class R1,R2 step
    class P1 warning
    class D1 success
```

1. The client builds the request: the path, `fields`, `limit=200`, `offset=0`.
2. FastAPI checks the parameters. If something is wrong, it is `422`, and the route function is not even called.
3. The storage finds one record for station `34504` and keeps only the four needed fields.
4. The API wraps the records into a page: `items`, `total`, `next`.
5. The client looks at `next`. It is not there, so there are no more pages, and the client returns the list.

## Step 3. The client: the only place that knows HTTP { #client }

We saw that the map gets a list of dictionaries and exceptions, not HTTP responses. Who makes this conversion? `MeteoClient`. It is the "courier who knows the menu" from our restaurant.

??? question "Think: what must the client know so that the map knows nothing about HTTP? List it before looking at the code."
    - the base address of the API and the full paths;
    - how long to wait (the timeout);
    - how to page through results (`limit`, `offset`, `next`);
    - what the status codes mean and which exceptions to make of them;
    - what to do when the API is unavailable.

    Here is all of it in one class:

```python title="weather_map/client.py (fragment)"
class MeteoClient:
    def __init__(self, base_url, timeout=5):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.last_exchange = None              # for the "HTTP inspector": exactly what was sent and received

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

The error message in the code means "the API is unavailable".

Line by line:

- `requests.Session()` is one client with a connection pool for the whole life of the `MeteoClient`.
- `_get` is the only place where HTTP happens. A network error (`requests.RequestException`) becomes `MeteoError`. The response is written into `last_exchange` for the "HTTP inspector". `404` becomes `StationNotFound`, any other non-2xx becomes `MeteoError`.
- `observations` pages through the results: it asks for 200 records at a time, adds them to the list and shifts `offset` until `next` becomes `None`.

What such a client gives:

- **One `Session` per client**: the connection to the API is reused between requests ([connection pool](http_clients.md#pooling)).
- **A timeout, always.** Without it the map would hang together with the API ([timeouts](http_clients.md#timeouts)).
- **The client pages through results.** The map calls `observations(wmo)` and gets the whole list; only this method knows about `limit`, `offset` and `next`.
- **HTTP is turned into domain exceptions.** `404` → `StationNotFound`, network → `MeteoError`. The map catches `MeteoError` and shows a message, not a traceback.
- **`fields=`**: the server returns only the four fields the charts need, not the whole telegram.

The general pattern "your own client for someone else's API", with retries and tests without a network, is on the page [HTTP Clients](http_clients.md#api-client).

## Step 4. The map: display only { #map }

[`weather_map/app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/weather_map/app.py) is a Streamlit page with three tabs:

- "Map": the temperature at the stations, blue for frost, red for warmth;
- "Station": charts of temperature and pressure;
- "HTTP inspector": the last `client.last_exchange`.

It takes the API address from the `METEO_API_URL` environment variable:

```python title="weather_map/app.py (fragment)"
API_URL = os.environ.get("METEO_API_URL", "http://127.0.0.1:8032")
client = MeteoClient(API_URL)
try:
    latest = pd.DataFrame(client.latest())
except MeteoError as error:
    st.error(f"Не вдалося отримати дані: {error}. Запусти API: `uvicorn meteo_api.app:app --port 8032`")
    st.stop()
```

The error message in the code means "Could not get the data: …. Start the API: …".

Line by line:

- the API address comes from an environment variable, with a fallback value for local runs;
- `client.latest()` returns a list of dictionaries, from which a pandas table is made right away;
- `MeteoError` is the only exception the page knows. It shows a red message with a hint and stops the script (`st.stop()`).

The page can be run without a browser through `streamlit.testing.v1.AppTest`.

??? question "Think: what will the page show with a live API, and what when nobody is at that address? Will it crash with a traceback?"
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

    In the output the title means "Weather at the weather stations", the tabs are "Map", "Station" and "HTTP inspector", and the error says "Could not get the data: the API is unavailable … Start the API".

    **Without the API the page does not crash.** `MeteoError` → a red message with a hint, `st.stop()`, and the tabs are not even built (`tabs: []`).

Two more things from the output:

- **On the fixture the map already has a point.** Before: in `stations_sample.csv` the coordinates were empty, and the map showed `st.info("У станцій немає координат — завантаж знімок…")` ("The stations have no coordinates, download a snapshot…") instead of the map. Now: in the fixture Dnipro has `lat` 48.6, `lon` 34.967, so `info` is empty and `plotly_chart: 3`: the map on the "Map" tab and two charts (temperature, pressure) on the "Station" tab. The hint stayed in the code: you will see it if no station has `lat` / `lon` (`latest.dropna(subset=["lat", "lon", "temperature"])` is empty). The table under the map is there in both cases.

??? question "Think: the user opened the "Map" tab, but the HTTP inspector shows a request to `/stations/34504/observations`, the request of the "Station" tab. Why not `latest`?"
    Because Streamlit runs **the whole script from top to bottom**, all tabs at once, not only the visible one. The "Station" tab is built after the "Map", so its request is the last. The HTTP inspector shows exactly the last request.

## Step 5. Data: a snapshot, not a request on every click { #snapshot }

Now the lowest layer: where does the data come from at all?

??? question "Think: what happens to the map if the API goes to ogimet.com on every client request and ogimet goes down? And if a hundred people open the map at once?"
    In the first case the map goes down too: that is how it was in v1. In the second, a hundred requests hit ogimet, and someone else's site blocks us.

    So the API does not go to ogimet.com on every client request. As in the restaurant: the supplier delivers food on a schedule, and the kitchen cooks from what is already in the pantry.

A separate script, `python -m meteo_api.fetch_snapshot --days 3`, every few hours downloads the telegrams of 12 regional centres (with a pause between requests and an honest `User-Agent`) and writes a CSV. The API reads the ready file at startup. If ogimet is unavailable, the API and the map work on the last snapshot.

The stations are separate from the telegrams. [`data/stations_ua.csv`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/data/stations_ua.csv) holds 12 WMO stations with coordinates and elevation from the NOAA ISD station list (`isd-history.csv`, columns `LAT`, `LON`, `ELEV(M)`). It lies in the repository because station coordinates do not change every day. The fixture `stations_sample.csv` is the Dnipro row from it: `34504,Дніпро,48.600,34.967,143.0`.

So there are four files:

| File | What is in it | Where from |
|---|---|---|
| `stations_ua.csv` | 12 stations with coordinates | in the repository |
| `synop_ua.csv` | telegrams of the last days | written by `fetch_snapshot.py` |
| `stations_sample.csv` | one station (Dnipro) | a fixture in the repository |
| `synop_sample.csv` | one telegram | a fixture in the repository |

Which pair to take is decided by `MeteoRepository.default()`:

```python title="meteo_api/storage.py (fragment)"
@classmethod
def default(cls):
    """The example's data snapshot, or, if there is none yet, a small fixture for tests.

    The stations (`stations_ua.csv`, coordinates from the NOAA ISD station list) are in the repository; the telegrams
    (`synop_ua.csv`) are made by `fetch_snapshot.py`. Before, the code checked a stations file that nobody created,
    so a fresh snapshot was never picked up.
    """
    if (DATA_DIR / "synop_ua.csv").exists():
        return cls.from_files(DATA_DIR / "stations_ua.csv", DATA_DIR / "synop_ua.csv")
    return cls.from_files(DATA_DIR / "stations_sample.csv", DATA_DIR / "synop_sample.csv")
```

If there is a snapshot of telegrams (`synop_ua.csv`), we take the full data. If not, the fixture. The docstring hints that there was once a mistake here. Its investigation is in [case 1](#pitfalls) below.

## Step 6. Docker Compose: two services from one image { #compose }

What is left is to run the API and the map together. Docker Compose describes several containers and the network between them in one file.

First the image. There is one for both services:

```dockerfile title="Dockerfile"
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY meteo_api ./meteo_api
COPY weather_map ./weather_map
ENV PYTHONUNBUFFERED=1
```

Now two services:

```yaml title="docker-compose.yml"
services:
  api:
    build: .
    command: uvicorn meteo_api.app:app --host 0.0.0.0 --port 8032
    ports:
      - "8032:8032"
    healthcheck:
      # "the container is running" ≠ "the API answers": without a check the map starts earlier and the first requests fail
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

Line by line:

- both services are built from the same `Dockerfile` (`build: .`); only `command` differs;
- `ports:` publishes a container port on the host: `8032` for the API, `8501` for the map;
- `healthcheck` is a command that Docker runs inside the API container every 5 s to find out whether it really answers;
- `METEO_API_URL=http://api:8032` is the API address for the map;
- `depends_on` with `condition: service_healthy` means: do not start the map until the API becomes "healthy".

We run `docker compose up --build --wait` (wait until all services are ready) and check from outside and from inside:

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

In the comments of this output: "without the image build lines" and "from inside the map container". `Дніпро` is Dnipro.

**One image, two processes.** The code of the API and of the map is in one image, only `command` differs. For an example this is simpler than two `Dockerfile`s. The price: the map pulls in `fastapi`, and the API pulls in `streamlit` and `plotly`.

??? question "Think: the API log shows three different client addresses: `192.168.16.1`, `192.168.16.3` and `127.0.0.1`. Who is who?"
    - `192.168.16.1` is a request from the host through the published port (our `curl`).
    - `192.168.16.3` is a request from the map container over the Compose network.
    - `127.0.0.1` is the `healthcheck` itself inside the API container (`/api/v1/stations?limit=1` every 5 seconds).

    The API log shows who its client is.

??? question "Think: `docker compose ps` shows `(healthy)` for the API but not for `weather_map`. Yet `up --wait` printed `weather_map-1 Healthy`. How come?"
    **`(healthy)` is only on the API.** `weather_map` has no `healthcheck`, so its `STATUS` is just `Up`. `--wait` considers such a container ready as soon as it has been started, hence `weather_map-1 Healthy` in the output of `up`, although it has no check.

Two more subtle things from this output, `Connection refused` from inside the map and the start order, are examined as [cases 2 and 3](#pitfalls).

## Step 7. Tests { #tests }

What of all this is checked automatically? Let's run the tests:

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

The time depends on the machine; `1 warning` is a Starlette warning about `httpx` in `TestClient`, not about the example's code.

Here the factory from [step 1](#factory) pays off. The tests create the application on a fixture with one real telegram (Dnipro, 02.09.2024 18:00 UTC), so they depend neither on the network nor on a snapshot:

```python title="tests/test_api.py (fragment)"
@pytest.fixture
def client():
    repo = MeteoRepository.from_files(DATA_DIR / "stations_sample.csv", DATA_DIR / "synop_sample.csv")
    return TestClient(create_app(repo))
```

Each test gets a fresh storage and a fresh application. `TestClient` sends requests straight into the application, without a network.

What each test pins down:

| Test | What it pins down |
|---|---|
| `test_station_and_404` | a station by WMO; an unknown station → `404` with its number in `detail` |
| `test_decoded_observation` | the decoder: `25.1` °C, `998.9` / `1015.1` hPa, humidity `47` % |
| `test_fields_and_bad_fields` | `fields=time,temperature` → only these keys; an unknown field → `422` with `detail[0].loc == ["query", "fields"]` |
| `test_create_conflict_validation` | `201` + `Location`; a repeat → `409`; `99` °C → `422` |
| `test_pagination` | `total`, `limit`, `next` with the right `offset`; on the last page `next is None` |
| `test_patch_and_delete` | `PATCH` changes one field, the rest stays; `204`, a repeat → `404` |
| `test_import_accepted` | `202` + `Location`; following it: `done`, `added: 1` |
| `test_bad_time_in_path_is_422` | `GET …/вчора`, `PATCH …/2024-13-40T99:00Z`, `DELETE …/not-a-time` → `422`, not `500` |
| `test_time_in_path_any_offset` | `…/2024-09-02T21:00+03:00` is the same record as `18:00Z` (`25.1` °C) |
| `test_patch_null_temperature_rejected` | `{"temperature": null}` → `422`, the temperature stayed `25.1`; `{"wind_speed": null}` → `200` |
| `test_unknown_body_fields_rejected` | `dew_point` in `POST`, the typo `temprature` in `PATCH` → `422` |
| `test_broken_import_csv_is_422_with_line` | `{"csv": "34504,2024,09\n"}` → `422`, `msg` contains `рядок 1` ("line 1") |
| `test_import_failure_is_reported` | the storage raises `RuntimeError("диск повний")` ("disk full") → `202`, then `status: "failed"` and the reason in `error` |
| `test_openapi_has_schemas` | the `200` schema of `GET …/{moment}` is `Observation`, there is a `404`; `components.schemas` holds `Station`, `ObservationPage`, `ImportJob`, `ErrorOut` |

The last seven tests in the table appeared together with the fixes from the [v1 → v2 case study](legacy_case.md#v2-gaps): `500` on a wrong moment, `PATCH null`, silently dropped fields, an import stuck in `running`, empty schemas in OpenAPI, `400` for `fields=`. The order was the same for every flaw: first a test that fails, then the fix.

??? question "Think: look at the diagram of the parts at the start of the chapter. Which of them do these 14 tests not touch at all?"
    The tests go only into the API, through `TestClient`. So the following is **not** checked:

    - **`MeteoClient`**: the client's pagination and the turning of `404` into `StationNotFound`. It can be tested against `TestClient` or with a replaced transport ([testing clients](http_clients.md#testing)).
    - **The map.** `AppTest`, as in [step 4](#map), gives a page test without a browser.
    - **The other API styles** (`api_types.py`, `grpc_meteo.py`): they are shown by [`api_styles_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/api_styles_demo.py), but it prints results and checks nothing.
    - **`fetch_snapshot.py` and `MeteoRepository.default()`.** That is why nobody noticed that `default()` checked `stations_ua.csv`, which the script did not write, and a fresh snapshot was never picked up ([case 1](#pitfalls)). A test "after a snapshot `default()` sees all 12 stations" would have caught this at once.

## The story solved { #solution }

Let's return to Taras and the Telegram bot.

??? question "Think: how many files of Meteo API v2 have to be changed to add a bot next to the map?"
    **None.** The bot is one more "guest" of the restaurant. It creates a `MeteoClient` and calls the same methods as the map: `latest()`, `observations(wmo)`. It catches the same `MeteoError`. About URLs, pages, codes and timeouts it knows nothing, just like the map.

    The only new code is the bot itself: how to answer the user in Telegram. That is, the display layer and nothing more.

    And if Dmytro wanted to replace CSV with PostgreSQL? Only the storage would change, because the API knows only its methods and exceptions. Replace `requests` with `httpx`? Only `client.py`.

That is the answer to the question of the chapter. Architecture is not a set of folders but a decision about **who knows what**. If each part knows only its neighbour, a change touches one place.

## Traps: three small investigations { #pitfalls }

### Case 1. A fresh snapshot that nobody sees

Before, `default()` looked different: it switched to the snapshot only when `stations_ua.csv` existed. And `fetch_snapshot.py` wrote only `synop_ua.csv`.

??? question "Think: `synop_ua.csv` was put next to the fixture. What will the old `default()` take, the snapshot or the fixture?"
    ```text
    ['stations_sample.csv', 'synop_sample.csv', 'synop_ua.csv']
    default(): [{'wmo': '34504', 'name': 'Дніпро', 'lat': None, 'lon': None, 'elevation': None}]
    ```

    The fixture with one station without coordinates. For the map to show 12 stations, `stations_ua.csv` (`wmo,name,lat,lon,elevation`) was needed, and no script of the example produced it. A fresh snapshot was never picked up.

**Now.** `stations_ua.csv` is in the repository, and `default()` checks the file that really appears after `fetch_snapshot.py`, `synop_ua.csv` (the code is in [step 5](#snapshot)). Without a snapshot:

```text
['stations_sample.csv', 'stations_ua.csv', 'synop_sample.csv']
[{'wmo': '34504', 'name': 'Дніпро', 'lat': 48.6, 'lon': 34.967, 'elevation': 143.0}]
```

The same experiment as "before": we put `synop_ua.csv` next to it (here a copy of the fixture with one telegram):

```text
['stations_sample.csv', 'stations_ua.csv', 'synop_sample.csv', 'synop_ua.csv']
default(): 12 станцій; {'wmo': '33135', 'name': 'Чернігів', 'lat': 51.467, 'lon': 31.25, 'elevation': 141.0} …
['Чернігів', 'Суми', 'Рівне', 'Житомир', 'Київ', 'Львів', 'Тернопіль', 'Хмельницький', 'Полтава', 'Одеса', 'Харків', 'Дніпро']
```

In this output `12 станцій` means "12 stations", and the names are the Ukrainian names of the cities (Chernihiv, Sumy, Rivne, Zhytomyr, Kyiv, Lviv, Ternopil, Khmelnytskyi, Poltava, Odesa, Kharkiv, Dnipro).

**Rule.** The condition "there is a snapshot" must check exactly the file that the loader writes. Reference data that hardly changes (station coordinates) goes in the repository next to the code, not into the snapshot.

### Case 2. A `localhost` where nobody is

Look once more at the lines of the Compose output run from inside the map container:

```text
$ docker compose exec -T weather_map python -c "..."      # зсередини контейнера карти
1                                                         # http://api:8032/api/v1/stations → total
URLError <urlopen error [Errno 111] Connection refused>   # http://localhost:8032/... 
```

??? question "Think: from the host `curl http://localhost:8032/...` works. Why does the same address give `Connection refused` from inside the map container?"
    **`localhost` in a container is the container itself.** Every container has its own `localhost`. Inside `weather_map` nobody listens on port 8032: the API lives in another container.

    And `api:8032` works: `api` is the service name, which the DNS of the Compose network turns into the address of the API container ([Compose networks](../10_docker_and_ci/compose.md#networks)). Hence `METEO_API_URL=http://api:8032`.

**Rule:** reach another container by its Compose service name, not through `localhost`.

### Case 3. A map that opens before the API

Once `docker-compose.yml` had just `depends_on: [api]`.

??? question "Think: does `depends_on: [api]` guarantee that the API already answers when the map starts?"
    No. It only waited for the API container to **start**. If the map opened before uvicorn began listening on the port, it showed the `MeteoError` message, and only the next page refresh got the data.

    "The container is running" and "the API answers" are different things. Between them are the importing of modules, the reading of the CSV, the start of uvicorn.

**Now:** `healthcheck` makes a real HTTP request to the API (`python -c "import urllib.request; …"`, because `python:3.12-slim` has no `curl`), and `condition: service_healthy` holds `weather_map` until the API becomes `healthy`. In the output of `up --wait` you can see it from the order: `api-1 Healthy` → `weather_map-1 Starting` ([depends_on](../10_docker_and_ci/compose.md#depends-on)).

**Rule:** "waiting for readiness" is `healthcheck` + `condition: service_healthy`, not just `depends_on`.

## Common mistakes { #mistakes }

All the traps of the chapter in one table: what people do wrong, how it ends and how to do it right.

| Mistake | Consequence | The right way |
|---|---|---|
| URLs and `requests.get` right in page code | renaming an address means edits all over the frontend | one client class; pages call methods |
| `HTTPException` in the storage | the storage is tied to HTTP and cannot be used from a script | domain exceptions; codes in the API handlers |
| a global storage imported by the routes | tests share state and depend on order | `create_app(repo)` or a FastAPI dependency |
| a request to an external site on every client request | slow; the external site is down, so your API is down too | a snapshot on a schedule, the API reads the snapshot |
| `localhost` as the address of another container | `Connection refused` | the Compose service name: `http://api:8032` |
| `depends_on` as "waiting for readiness" | the map starts before the API | `healthcheck` + `condition: service_healthy` |
| tests for the server only | the client and the map break unnoticed | client tests against `TestClient`, `AppTest` for the page |

## Debugging { #debugging }

When something does not work, walk the chain of parts from the map to the storage and check each link separately.

- **The map says "the API is unavailable"**: check the address: `echo $METEO_API_URL`, `curl $METEO_API_URL/api/v1/stations`. In Compose: `docker compose exec weather_map python -c "import urllib.request; print(urllib.request.urlopen('http://api:8032/api/v1/stations').status)"`.
- **What exactly went to the API**: the "HTTP inspector" tab or `client.last_exchange` in a script: method, full URL with parameters, status, headers.
- **A map without points**: the stations have no `lat` / `lon`: look at `GET /api/v1/stations`. The coordinates come from `stations_ua.csv` (snapshot) or `stations_sample.csv` (fixture); an empty cell in the CSV becomes `null`. Which storage was taken you can see from the number of stations: `total: 1` is the fixture, because there is no `synop_ua.csv` ([data](#snapshot)).
- **Does the API see the map's requests**: `docker compose logs -f api`: an address from the Compose network (`192.168.x.y`, not `.1`) is the map container.
- **A test passes but the live server does not**: `TestClient` runs background tasks before the response, while uvicorn runs them after. Check on a live server: `start_server()` in a background thread.

## Security { #security }

The example is for learning and runs on your computer. Here is what has to be changed before you put anything like it on a network.

- **Neither the API nor the map has authentication**, while `POST`, `PATCH`, `DELETE` and `/imports` change data. For an example on `localhost` this is acceptable. For a server on a network, writes must be closed ([authentication](../08_security/authentication.md)), and the API port should not be published outside if its only client is the map: then the Compose network without `ports:` is enough.
- **`0.0.0.0:8032` in `ports:`** opens the API on all interfaces of the host, not only on `localhost`. For local development use `"127.0.0.1:8032:8032"`.
- **The HTTP inspector shows response headers.** If you add a token to the client, the **request** headers must not end up there.
- **`fetch_snapshot.py` goes to someone else's site**: a pause between requests, a timeout, an honest `User-Agent` are not politeness but a condition for not being blocked.
- **Data from the snapshot is also from outside.** `decode_synop` skips a damaged telegram (`None` → `skipped`) instead of crashing the import. About the trust boundary see the page [Input Validation in Python: Where to Check External Data](../02_typing_and_pydantic/trust_boundary.md).

## In News Hub { #news-hub }

News Hub is built on the same principles, but some decisions there are different:

| Meteo API | News Hub | Difference |
|---|---|---|
| `MeteoRepository` (CSV in memory) | `NewsRepository` (SQLAlchemy, [step 3](../tutorials/03_sqlalchemy_alembic/index.md)) | the same principle: SQL and storage are in one class |
| `create_app(repo)` | module-level `app` + `dependency_overrides` | a different way to replace dependencies in tests |
| `fetch_snapshot.py` → CSV | rbc.ua scraper + `data/rbc_news_snapshot.json` as `source="snapshot"` | in News Hub the API starts the collection (`POST /api/scrape`), and the snapshot is a fallback and test data |
| the map goes to the API over HTTP through `MeteoClient` | the bot reads the same database through the repository, without HTTP ([step 9](../tutorials/09_telegram_bot/index.md)) | the bot lives in the same code, so it needs no separate HTTP client |
| one image, two services in Compose | one image `news_hub:11` for the API, migrations and the bot ([step 11](../tutorials/11_compose_deploy/index.md)) | the same technique: only `command` differs |

## Summary { #summary }

1. **Every part has one job** and knows only its neighbour. Dependencies go one way: map → client → HTTP → API → storage → decoder.
2. **The storage speaks the language of the domain** (`NotFoundError`, `ConflictError`), and the API translates it into HTTP codes in exception handlers.
3. **The client is the only place that knows HTTP** on the consumer side: address, timeout, pages, codes → exceptions. A new consumer (a bot) changes neither the API nor the client.
4. **Data from someone else's site is taken as a snapshot on a schedule**, not with a request on every click.
5. **In Compose** containers reach each other by service name, and "readiness" is `healthcheck`, not `depends_on`.

## Check yourself { #questions }

1. Why does `MeteoRepository` raise `NotFoundError` and not `HTTPException(404)`?
2. Why `create_app(repo)` if there is a module-level `app`?
3. What happens to the map if the API is not running? Where is it handled?
4. Why in Compose is it `METEO_API_URL=http://api:8032` and not `http://localhost:8032`?
5. Does `depends_on: [api]` guarantee that the API already answers when the map starts?
6. What part of the architecture is not covered by tests, and how would you check it?
7. Why does the API read a snapshot instead of going to ogimet on every request?

??? success "Answers"

    1. The storage does not know about HTTP: you can call it from a script or a test. That `NotFoundError` is `404` is decided by the handler in `create_app`.
    2. A test passes its own storage, and each test gets a fresh application with no shared state. The module-level `app` is needed only for `uvicorn meteo_api.app:app`.
    3. `MeteoClient` turns `requests.RequestException` into `MeteoError`, the page catches it, shows `st.error` and stops (`st.stop()`).
    4. Every container has its own `localhost`. `api` is the service name, which the DNS of the Compose network turns into the address of the API container.
    5. No. Only that the API container is running. Readiness is `healthcheck` and `condition: service_healthy`, as the example's `docker-compose.yml` has now.
    6. `MeteoClient`, the map, `api_types.py`, `fetch_snapshot.py`. The client: tests against `TestClient`; the map: `AppTest`; the snapshot: a test that after the script `default()` sees all stations.
    7. Speed and independence: the answer comes from memory, and an unavailable ogimet does not break the API and the map. Besides, ogimet is not loaded with every user's requests.

## Reference { #reference }

A copy of the main table of the chapter for quick lookup. The explanations are in the [idea](#mental-model) and the steps above.

| Part | File | Knows | Does not know |
|---|---|---|---|
| loader | `meteo_api/fetch_snapshot.py` | the ogimet address, the `getsynop` format, pauses between requests | who will read the snapshot and when |
| decoder | `meteo_api/decoder.py` | the groups of a SYNOP telegram, the humidity formula | where the telegram came from |
| storage | `meteo_api/storage.py` | stations, observations, search, `NotFoundError` / `ConflictError` | HTTP, status codes, JSON |
| API | `meteo_api/app.py` | addresses, methods, codes, body models, pagination | that the data comes from CSV and not a database; who the client is |
| client | `weather_map/client.py` | the base address, the timeout, pages, error codes | Streamlit, charts |
| map | `weather_map/app.py` | tabs, colours, charts | not a single URL, not a single status code |

How to run: the API with `uvicorn meteo_api.app:app --port 8032`; the map with `streamlit run weather_map/app.py`; together with `docker compose up --build --wait`; the tests with `pytest -v`; a snapshot with `python -m meteo_api.fetch_snapshot --days 3`.

## What's next { #next }

You have seen how to split a small service into parts and connect them over HTTP. The natural next question is how to write such a service yourself, so that it checks requests and describes itself: [FastAPI Basics: Endpoints, Parameters, Pydantic, Depends](../03_fastapi_core/README.md), where an ordinary function with type annotations becomes an HTTP endpoint. Data checking is covered in detail in [Part III. Types and Pydantic](../02_typing_and_pydantic/README.md): type annotations, Pydantic models and the trust boundary between data from outside and the code that trusts it.

**Sources:** FastAPI: [Bigger Applications — Multiple Files](https://fastapi.tiangolo.com/tutorial/bigger-applications/), [Handling Errors — Install custom exception handlers](https://fastapi.tiangolo.com/tutorial/handling-errors/#install-custom-exception-handlers), [Testing](https://fastapi.tiangolo.com/tutorial/testing/), [Background Tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/); requests: [Session Objects](https://requests.readthedocs.io/en/latest/user/advanced/#session-objects), [Timeouts](https://requests.readthedocs.io/en/latest/user/advanced/#timeouts); Streamlit: [App testing](https://docs.streamlit.io/develop/concepts/app-testing), [`st.stop`](https://docs.streamlit.io/develop/api-reference/execution-flow/st.stop); Docker: [Networking in Compose](https://docs.docker.com/compose/how-tos/networking/), [Control startup order](https://docs.docker.com/compose/how-tos/startup-order/); [WMO — Manual on Codes, FM 12 SYNOP](https://library.wmo.int/idurl/4/35713); [pymetdecoder](https://pypi.org/project/pymetdecoder/).

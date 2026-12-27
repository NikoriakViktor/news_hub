---
title: "REST API Refactoring Example: Migrating from v1 to v2"
description: "A REST API refactoring example: the mistakes of the first version, correct methods, codes and pagination in the second, and moving clients without breakage."
---

# REST API Refactoring Example: Migrating from v1 to v2

**In short.** Do not break the old API; put a new one next to it. In the new version fix the methods, status codes and addresses, and keep the old addresses as a thin layer over the new code. Warn clients with the `Deprecation` and `Sunset` headers, watch who still uses the old way, and only then answer `410 Gone`.

> **What you will take away from this chapter.** You will walk the whole path of a real API: from the first version, which "works", to the second, which behaves honestly. You will see on live output how each rule from the previous chapters of this part (methods, status codes, resources, pagination, versioning) saves the client from a specific accident. And you will learn to move clients from the old contract to the new one without breaking anybody.

## Story: an API that "works" { #problem }

The first version of Meteo API worked. Telegrams from weather stations were loaded, a Streamlit dashboard showed them, Swagger opened. Nobody complained, until new clients appeared.

Each new client ran into the same traps:

- "Not found" came with the code `200`.
- A server error also came with the code `200`.
- Reading was done with `POST`.
- The id of a record was ambiguous: two different observations had the same id.

This cannot be fixed within the same version. The dashboard and other people's scripts already rely on exactly this behaviour: they check `"message" in body` and send `POST` to the old addresses. Any "fix" will break them.

Here we will take apart the real first version (`legacy/main.py`) next to the second (`meteo_api/app.py`):

- what was wrong in v1;
- what v2 changed;
- which flaws were found in v2 itself and how they were fixed;
- how to move clients from the old contract to the new one without breaking anybody.

The versioning rules themselves (compatible and incompatible changes, `Deprecation`, `Sunset`, `410 Gone`) are on the page [API Versioning Best Practices with FastAPI Examples](versioning.md). Here they are applied to live code. The main question of the chapter: **how do you replace an API that is already in use and not leave a single client with a broken application?** [The solution](#solution) comes after you have seen both versions at work.

## Idea: renovating a house where people live { #idea }

Imagine an old house with a bad layout. The doors are labeled wrongly, flat numbers repeat. The residents and the postmen have long got used to it and know all the quirks by heart.

??? question "Think: how do you rebuild such a house if you cannot move the residents out and the postmen come every day?"
    A new wing is built **next to** it, with correct numbers. The old entrance is not bricked up at once. A sign is hung on it: "The entrance has moved, the new address is there. This entrance will be closed on 1 July." A postman who came out of habit will still deliver the letter, because behind the old door stands a concierge who passes letters on to the new wing. When nobody uses the old entrance any more, it is closed, but the sign with the new address stays.

    APIs are migrated the same way:

    | In the house | In the API |
    |---|---|
    | a new wing with correct numbers | v2: resources, correct methods and codes |
    | the old entrance works | the old v1 addresses answer as before |
    | the concierge passes letters to the new wing | **adapter**: the old route reads the new storage |
    | the sign "the entrance has moved, closing on 1 July" | the `Deprecation`, `Sunset`, `Link` headers |
    | the entrance is closed, the sign stays | `410 Gone` with `Link`, not `404` |
    | the concierge does not "correct" letters | the adapter repeats the old behaviour, even the bad one |

The last row is important. The concierge does not translate letters into a new language and does not refuse to take them because the address is "wrong". The concierge does exactly what the residents are used to. The fix lives in the new wing.

## Step 1. What was wrong and what it became { #mental-model }

First, the full map of changes. Each row is a separate flaw of v1, its consequence for the client and the solution in v2. Below you will see each of them on real output.

| Was (v1) | Problem | Became (v2) |
|---|---|---|
| `POST /filter_telegrams/` with a filter body | a verb in the address; `POST` for reading is not cached and not idempotent; nobody reads half of the filter fields | `GET /api/v1/stations/{wmo}/observations?hour=18&fields=…` |
| `POST /download_telegrams` waits for minutes | the client hangs until a timeout | `POST /api/v1/imports` → `202` + `Location` with the status |
| `GET /telegram/ua/3450420249218` | an id glued together without zeros: `9`+`2`+`18` and `9`+`21`+`8` give the same string; the MongoDB collection name is in the address | `GET /api/v1/stations/34504/observations/2024-09-02T18:00Z` |
| `{"message": "Дані за цим ID не знайдено"}` ("No data for this ID") with the code `200` | `raise_for_status()` stays silent, the client fails later with `KeyError` | `404` + `{"detail": …}` |
| `{"error": str(e)}` with the code `200` | a server error looks like success | `404`, `409`, `422`; the unforeseen is `500` |
| `PUT` with an arbitrary `dict` | `PUT` should replace the resource as a whole; fields and types are not checked | `PATCH` with a Pydantic model: only known fields, with limits; an unknown field is `422` |
| `DELETE` → `200 {"message": …}` in both cases | success and "not found" cannot be told apart | `204` / `404` |
| the whole result as one list | thousands of records in one response | `limit` / `offset` / `total` / `next` |

A few words about the terms in the table:

- An **idempotent** method is one where repeating the request does not change the result. `GET` can be safely repeated, `POST` cannot. That is why clients and proxies do not repeat `POST` by themselves and do not cache it.
- **`202 Accepted`** means "accepted for work, but not done yet". Together with it the server gives a `Location` header with the address where you can find out the state.
- **`raise_for_status()`** is a method of `requests`/`httpx` that raises an exception on `4xx`/`5xx` codes. On `200` it stays silent, even if the body says "error".

v2 is **not more complex** than v1, it is more consistent. Every row of the table is one rule from the previous pages of this part: [methods](http_methods.md), [HTTP Status Codes for REST APIs: List and When to Use](status_codes.md), [resources](rest_principles.md#resources), [collections and pagination](collections.md), [a long operation](status_codes.md).

!!! note "Why "v2" lives at `/api/v1`"
    "v2" is the second generation of the service. The first had no version in the address at all (`/telegram/...`). The second is the first **versioned** contract, hence its prefix `/api/v1`. The old and new addresses do not overlap, and both generations can live in one application ([below](#migration)).

## Step 2. How it was: v1 in practice { #v1 }

The v1 code is [`legacy/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/legacy/main.py). It does not run by itself: it needs MongoDB and the loader modules from the first project. So to run it, MongoDB is replaced by an in-memory dictionary with the same methods (`find_one`, `find`, `update_one`, `delete_one`), and the loader by a function that fails, as it would if ogimet.com were unavailable. The routes are without any change.

```python title="legacy/main.py (fragment)"
@app.get("/telegram/{collection_name}/{id_teleg}")
def get_data_from_collection(collection_name: str, id_teleg: str):
    collection = db[collection_name]                 # MongoDB collection name straight from the URL
    data = collection.find_one({"id_telegram": id_teleg}, {"_id": False})
    if data is None:
        return {"message": "Дані за цим ID не знайдено"}     # 200
    return JSONResponse(content=clean_data(data))


@app.post("/download_telegrams")
def download_telegrams(country_code: str):
    try:
        download_and_process_telegrams(country_code)          # minutes, the client waits
        return {"message": f"Successfully downloaded telegrams for '{country_code}'"}
    except Exception as e:
        return {"error": str(e)}                              # 200
```

The strings in this code mean "No data for this ID" and "Successfully downloaded telegrams for '…'".

Let's read this code the way the client sees it:

- The first route takes the name of a database collection **straight from the address**: `db[collection_name]`. If there is no record, a dictionary `{"message": ...}` is returned. FastAPI sets the status code itself, and it is `200`.
- The second route starts a download that takes minutes, and the client waits all this time. Any exception turns into `{"error": ...}`, again with the code `200`.

??? question "Think: the client asks for a non-existent id and checks the response with `raise_for_status()`, and then takes `response.json()["data"]`. Where exactly will it fail?"
    ```text
    --- 1. читання і «не знайдено»
    GET /telegram/ua/3450420249218               200 {'id_telegram': '3450420249218', 'data': {'station_id': '34504', 'year': 2024, 'month': 9, 'day': 2, 'hour': 18, 'temperature': 25.1, 'pressure': 998.9}}
    GET /telegram/ua/0000000000000               200 {'message': 'Дані за цим ID не знайдено'}
       raise_for_status() мовчить, далі: KeyError 'data'
    --- 2. помилка сервера з кодом 200
    POST /download_telegrams?country_code=ua     200 {'error': 'ogimet.com: connection refused'}
    ```

    The section titles in the output mean "reading and 'not found'" and "a server error with code 200"; `мовчить, далі` means "stays silent, then".

    Not at the check, but one line below: `raise_for_status()` sees `200` and stays silent, and the dictionary without `data` gives a `KeyError`. The client fails far from the real cause. The server error (`connection refused`) also comes with `200` and looks like success.

??? question "Think: the `PUT` route takes `dynamic_updates: dict` and writes every key into the database. What happens if you send `{"temperature": "спекотно", "colour": 1}`? And what will a repeated `DELETE` of the same record answer?"
    ```text
    --- 3. DELETE і PUT
    PUT {'temperature': 'спекотно', 'colour': 1} 200 {'message': 'Запис успішно оновлено'}
       у базі: {'station_id': '34504', 'year': 2024, 'month': 9, 'day': 2, 'hour': 18, 'temperature': 'спекотно', 'pressure': 998.9, 'colour': 1}
    DELETE (є)                                   200 {'message': 'Запис успішно видалено'}
    DELETE (уже немає)                           200 {'message': 'Запис з таким ID не знайдено'}
    ```

    Here `спекотно` means "hot" (a word instead of a number). The messages mean "Record updated successfully", "Record deleted successfully" and "No record with this ID"; `є` / `уже немає` mean "exists" / "already gone", and `у базі` means "in the database".

    Both fields got into the database, and deleting a non-existent record is `200` again.

What follows from this:

- **The code `200` means nothing.** Found, not found, the server crashed: everything is `200`. A client with `raise_for_status()` thinks that all is well and fails one line below on `response.json()["data"]`.
- **`PUT` with `dynamic_updates: dict`** writes anything into the database: a string instead of a number, an invented field `colour`. The next client that computes the average temperature will get a `TypeError` on someone else's data.
- **A repeated `DELETE`** should answer `404`. Here both cases are `200` with a different text, and the client is left to compare strings in Ukrainian.

### Filter and id: subtler flaws

The filter is even subtler. The `TelegramFilter` model declares 25 optional fields, but the route code reads only `country_code`, `station_id`, `date`, `hour` and `fields_to_return`. The id of a record in v1 is built like this: `f"{station}{year}{month}{day}{hour}"`, the numbers are simply glued together, without padding with zeros.

??? question "Think: the client passes `date_start` or `temperature: 99` in the filter. Both fields are in Swagger. How many records will the client get? And what comes out if you glue together the id for 2 September 18:00 and for 21 September 08:00 at station 34504?"
    ```text
    --- 4. фільтр: оголошені поля, які ніхто не читає
       {'country_code': 'ua'}                               → 2 шт.
       {'country_code': 'ua', 'date_start': '20240904'}     → 2 шт.
       {'country_code': 'ua', 'temperature': 99}            → 2 шт.
       {'country_code': 'ua', 'date': '2024-9-4'}           → 0 шт.
    --- 5. склеєний id
       34504 2024-09-02 18h → 3450420249218
       34504 2024-09-21 08h → 3450420249218
    ```

    The section titles in the output mean "filter: declared fields that nobody reads" and "glued id"; `шт.` means "items".

    - `date_start` and `temperature` are in Swagger, the client sends them, and the server silently ignores them. The client thinks it got filtered data.
    - A date in the wrong format (`2024-9-4`) is not a `422` but an empty list: `date[4:6]` gives `-9`, and the query looks for month `-9`.
    - The id `f"{station}{year}{month}{day}{hour}"` without zero padding is ambiguous: 2 September 18:00 and 21 September 08:00 give the same string.

### What the documentation sees

??? question "Think: the v1 routes have no `response_model` and do not raise `HTTPException`. What will FastAPI write in OpenAPI about their responses?"
    ```text
    --- 6. OpenAPI: які відповіді задокументовано
       POST   /download_telegrams                      ['200', '422'] schema={}
       GET    /telegram/{collection_name}/{id_teleg}   ['200', '422'] schema={}
       DELETE /telegram/{collection_name}/{id_teleg}   ['200', '422'] schema={}
       PUT    /telegram/{collection_name}/{id_teleg}   ['200', '422'] schema={}
       POST   /filter_telegrams/                       ['200', '422'] schema={}
    ```

    The title of the output means "OpenAPI: which responses are documented".

    No response schema (`{}` means "anything"), not a single `404`. A client generator working from such OpenAPI will make functions that return `Any`.

## Step 3. What v2 changed { #v2 }

Now the same situations in v2 ([`meteo_api/app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/app.py)). First the idea of each change, then the code.

- **An address is a resource, not an action.** Instead of `/telegram/ua/<glued id>` there is an observation nested in a station: `/api/v1/stations/34504/observations/2024-09-02T18:00Z`. The moment is written in ISO 8601, the international format of date and time, where `Z` means UTC.
- **Errors are exceptions, not dictionaries.** The storage raises `NotFoundError`, and one handler turns it into `404`.
- **The `PATCH` body is described by a model.** Only known fields, with limits on the values. An unknown field is `422`.
- **A long operation does not keep the client waiting.** `202` at once, and the state is at a separate address.

```python title="meteo_api/app.py (fragment)"
class ObservationPatch(BaseModel):
    """PATCH body: only the fields we change (correcting an operator's mistake)."""
    model_config = ConfigDict(extra="forbid")

    temperature: Optional[float] = Field(None, ge=-80, le=60)
    pressure: Optional[float] = Field(None, ge=850, le=1100)
    wind_speed: Optional[float] = Field(None, ge=0, le=75)

    @field_validator("temperature")
    @classmethod
    def temperature_not_null(cls, value: Optional[float]) -> float:
        """Field not sent: it is not changed; null sent: an error, not an erased temperature."""
        if value is None:
            raise ValueError("температура не може бути null; не хочеш міняти — не передавай її")
        return value


@app.exception_handler(NotFoundError)          # storage exception → 404 in one place
def not_found(request, error):
    return JSONResponse(status_code=404, content={"detail": str(error)})


@app.patch("/api/v1/stations/{wmo}/observations/{moment}", response_model=Observation, responses=NOT_FOUND)
def patch_observation(wmo: str, moment: datetime, body: ObservationPatch):
    changes = body.model_dump(exclude_unset=True)
    return to_json(repo.update_observation(wmo, utc(moment), changes))


@app.post("/api/v1/imports", status_code=202, response_model=ImportJob, response_model_exclude_none=True,
          responses={422: {"description": "тіло не JSON за схемою або CSV зламаний (номер рядка в detail)"}})
def create_import(body: ImportIn, response: Response, background: BackgroundTasks):
    try:                                         # check the format before 202: the client learns at once
        records = parse_ogimet_csv(body.csv.splitlines())
    except ValueError as error:
        raise HTTPException(422, [{"type": "value_error", "loc": ["body", "csv"], "msg": str(error)}]) from None
    job_id = uuid.uuid4().hex[:8]
    imports[job_id] = {"id": job_id, "status": "queued"}
    background.add_task(run_import, job_id, records)
    response.headers["Location"] = f"/api/v1/imports/{job_id}"
    return imports[job_id]
```

The strings in the code mean: "temperature cannot be null; if you do not want to change it, do not send it", and in `responses`: "the body is not JSON matching the schema, or the CSV is broken (line number in detail)".

Part by part:

- **`ObservationPatch`** is the model of the `PATCH` body. `extra="forbid"` forbids unknown fields. `Field(None, ge=-80, le=60)` sets the limits: temperature from −80 to 60. The `temperature_not_null` validator does not let you erase the temperature with an explicit `null`.
- **`not_found`** is the handler for the storage exception. The routes simply raise `NotFoundError`, and `404` appears in one place.
- **`patch_observation`**: `moment: datetime` means FastAPI parses the time from the address itself. `exclude_unset=True` takes only the fields that the client really sent.
- **`create_import`** parses the CSV **before** the response, so a broken format gives `422` at once. Then a background task (`BackgroundTasks`), `202` and the `Location` header.

`utc(moment)` is a small helper function in `create_app`: `parse_time(moment.isoformat())`, that is, any time zone → UTC. What changed in this code compared with the first variant of v2 (`moment: str`, no validator, no `extra="forbid"`, CSV parsed in the background) is explained [below](#v2-gaps).

??? question "Think: are `2024-09-02T21:00+03:00` and `2024-09-02T18:00Z` one moment or two? And what will v2 answer to a `PATCH` with `"temperature": "спекотно"` and with an unknown `colour`, the same bodies as in v1?"
    ```text
    --- 1. читання і «не знайдено»
    GET .../observations/2024-09-02T18:00Z         200 {'station': '34504', 'time': '2024-09-02T18:00Z', 'temperature': 25.1, 'dew_point': 12.9, 'relative_humidity': 47, 'wind_dir': 110, 'wind_speed': 6, 'pressure': 998.9, 'sea_level_pressure': 1015.1, 'max_temperature': 33.0, 'min_temperature': None, 'telegram': 'AAXX 02181 34504 32975 51106 10251 20129 39989 40151 52027 80001 333 10330='}
    GET .../observations/2024-09-02T21:00+03:00    200 {'station': '34504', 'time': '2024-09-02T18:00Z', 'temperature': 25.1, 'dew_point': 12.9, 'relative_humidity': 47, 'wind_dir': 110, 'wind_speed': 6, 'pressure': 998.9, 'sea_level_pressure': 1015.1, 'max_temperature': 33.0, 'min_temperature': None, 'telegram': 'AAXX 02181 34504 32975 51106 10251 20129 39989 40151 52027 80001 333 10330='}
    GET .../observations/2024-09-02T21:00Z         404 {'detail': 'спостереження 34504 на 2024-09-02T21:00Z немає'}
    GET /api/v1/stations/99999                     404 {'detail': 'станцію 99999 не знайдено'}
    --- 2. довга операція
    POST /api/v1/imports                           202 {'id': 'abbedae3', 'status': 'queued'} Location=/api/v1/imports/abbedae3
    GET Location                                   200 {'id': 'abbedae3', 'status': 'done', 'added': 1, 'skipped': 0}
    --- 3. PATCH і DELETE
    PATCH {'temperature': 'спекотно'}              422 {'detail': [{'type': 'float_parsing', 'loc': ['body', 'temperature'], 'msg': 'Input should be a valid number, unable to parse string as a number', 'input': 'спекотно'}]}
    PATCH {'temperature': 25.3, 'colour': 1}       422 {'detail': [{'type': 'extra_forbidden', 'loc': ['body', 'colour'], 'msg': 'Extra inputs are not permitted', 'input': 1}]}
    PATCH {'temperature': 25.3}                    200 {'station': '34504', 'time': '2024-09-02T18:00Z', 'temperature': 25.3, 'dew_point': 12.9, 'relative_humidity': 47, 'wind_dir': 110, 'wind_speed': 6, 'pressure': 998.9, 'sea_level_pressure': 1015.1, 'max_temperature': 33.0, 'min_temperature': None, 'telegram': 'AAXX 02181 34504 32975 51106 10251 20129 39989 40151 52027 80001 333 10330='}
    DELETE (є)                                     204 
    DELETE (уже немає)                             404 {'detail': 'спостереження 34504 на 2024-09-02T18:00Z немає'}
    ```

    The section titles in the output mean "reading and 'not found'", "a long operation" and "PATCH and DELETE". The messages mean "there is no observation 34504 at …" and "station 99999 not found".

    One moment: `21:00+03:00` and `18:00Z` returned the same record, and the response is always in UTC. Both "bad" `PATCH` requests are now `422`, and a repeated `DELETE` is `404`.

What you can see here:

- **An address is a resource, not an action.** The observation is nested in a station, the moment is ISO 8601. The id is unambiguous and you can read it with your eyes. Any offset can be sent: `2024-09-02T21:00+03:00` is the same moment as `18:00Z`, and the response is always in UTC.
- **Storage errors are exceptions, not dictionaries.** `MeteoRepository` raises `NotFoundError` / `ConflictError`, two handlers turn them into `404` / `409`. The routes do not think about error codes.
- **`PATCH` lets through only the described fields.** A string instead of a number is `422`. An unknown `colour` is also `422`, with `loc: ["body", "colour"]`: `extra="forbid"` lets it neither reach the storage nor vanish silently ([`ConfigDict`: `extra`](../02_typing_and_pydantic/config_dict.md#extra)).
- **A long operation returns `202` at once**, and the state lives at the address from `Location`. In the test client the background task runs before the response, so the very first `GET` already sees `done`. In a live server it will be `queued` / `running` first.

### Filters became `GET` parameters

The filter is now the query parameters of `GET`, and each one is declared with a type and limits. `hour` is an integer from 0 to 23, `date_from` is a `datetime`, `fields` is a comma-separated list of known fields. The response is a page with `items`, `total` and `next`.

??? question "Think: the same "bad" date `2024-9-4`, which in v1 silently gave an empty list. What now? And what happens with `hour=25` and with an unknown field in `fields`?"
    ```text
    --- 4. фільтр і поля — параметри GET
       {}                                                           200 {'items': 3, 'total': 3, 'next': None}
       {'hour': 3}                                                  200 {'items': 1, 'total': 1, 'next': None}
       {'date_from': '2024-09-03T03:00Z', 'fields': 'time,temperature'} 200 {'items': [{'time': '2024-09-03T03:00Z', 'temperature': 18.0}, {'time': '2024-09-03T06:00Z', 'temperature': 21.0}], 'total': 2, 'next': None}
       {'hour': 25}                                                 422 [('less_than_equal', ['query', 'hour'])]
       {'date_from': '2024-9-4'}                                    422 [('datetime_from_date_parsing', ['query', 'date_from'])]
       {'fields': 'colour'}                                         422 {'detail': [{'type': 'value_error', 'loc': ['query', 'fields'], 'msg': 'невідомі поля: colour; є: station, time, temperature, dew_point, relative_humidity, wind_dir, wind_speed, pressure, sea_level_pressure, max_temperature, min_temperature, telegram', 'input': 'colour'}]}
       {'limit': 2}                                                 200 {'items': 2, 'total': 3, 'next': 'http://testserver/api/v1/stations/34504/observations?offset=2&limit=2'}
    ```

    The title of the output means "filter and fields are GET parameters", and the `fields` message means "unknown fields: colour; available: …".

    A date in the wrong format is now `422` with an exact `loc`, not an empty list. An unknown field in `fields` is also `422`, in the same format as `hour=25`: a `detail` list with `loc: ["query", "fields"]`, and `msg` says which fields exist. Every parameter in the documentation does something. And `limit=2` gave a page with a `next` link to the following one.

## Step 4. The first v2 and what was fixed in it { #v2-gaps }

**The task.** The first version of v2 was already better than v1, but not flawless. A review on a live server (`uvicorn` in a background thread, requests through `requests`) found six flaws. This is a useful lesson: even careful new code is worth checking with the same "bad" requests you used to break the old one.

??? question "Think: in the first v2 the path parameter was `moment: str`, and the route code parsed it. What will `GET .../observations/вчора` return? And a `PATCH` with `"temperature": null`, if the field is declared as `Optional[float] = None`?"
    This is how the first v2 answered **before** the fixes (`вчора` means "yesterday"):

    ```text
    GET .../observations/вчора 500 Internal Server Error
    PATCH temperature=null 200 None
    POST naive time + dew_point 201 2024-09-03T00:00Z None
    import broken csv 202 → {'id': '72140b2c', 'status': 'running'}
    schema 200 GET observations: {}
    ```

    - `вчора` gave `500`: nobody caught the `ValueError` from parsing the time.
    - `null` went through, and the temperature was erased.
    - `dew_point` in the `POST` body vanished silently (`None`).
    - A broken CSV gave `202` and `running` forever.
    - The response schema in OpenAPI was `{}`.

**The change.** Each flaw is a separate small fix in `app.py` / `storage.py` and a test in `tests/test_api.py` that pins it down:

| Was | Why | What was changed | Test |
|---|---|---|---|
| `GET …/observations/вчора` → `500` | `moment: str` was parsed by `parse_time()` inside the route, nobody caught the `ValueError` | `moment: datetime` in the signature of `GET` / `PATCH` / `DELETE`: FastAPI itself gives `422` with `loc: ["path", "moment"]`; `utc(moment)` brings any offset to UTC | `test_bad_time_in_path_is_422`, `test_time_in_path_any_offset` |
| `PATCH {"temperature": null}` → `200`, temperature erased | <code>Optional[float] = None</code> lets an explicit `null` through, and `exclude_unset=True` keeps it | `field_validator("temperature")`: `null` is a `ValueError`, as in `NewsPatch` of News Hub ([`ConfigDict`](../02_typing_and_pydantic/config_dict.md#news-hub)); `pressure` and `wind_speed` may be erased with `null`, because in `POST` they may be missing too | `test_patch_null_temperature_rejected` |
| `dew_point` in the `POST` body silently dropped | `ObservationIn` has no such field, and `extra` is `"ignore"` | `ConfigDict(extra="forbid")` in `ObservationIn`, `ObservationPatch`, `ImportIn` → `422` with the field name | `test_unknown_body_fields_rejected` |
| an import of a corrupted CSV is `running` forever | the CSV was parsed in a background task; `ValueError` crashed it before `status="done"`, and only the uvicorn log saw the exception | `parse_ogimet_csv` parses the CSV **before** `202` and raises `ValueError` with the line number → `422`; an unexpected exception in `run_import` is caught with `try` / `except` → `status: "failed"` and `error` | `test_broken_import_csv_is_422_with_line`, `test_import_failure_is_reported` |
| OpenAPI: response schema `{}`, no `404` / `409` | routes without `response_model` and without `responses=` | the response models `Station`, `Observation`, `LatestObservation`, `StationPage`, `ObservationPage`, `LatestList`, `ImportJob`, `ErrorOut` and `responses=NOT_FOUND` / `CONFLICT` ([OpenAPI](../03_fastapi_core/openapi.md)) | `test_openapi_has_schemas` |
| `fields=colour` → `400`, while `hour=25` → `422` | parameter errors were checked by the code, not the model, and in another format | `parse_fields` raises `HTTPException(422, [...])` in the FastAPI format: `loc: ["query", "fields"]` ([400 or 422](status_codes.md#400-vs-422)) | `test_fields_and_bad_fields` |

**The result.** The same requests after the fixes (`TestClient` on a fixture, after the `PATCH {'temperature': 25.3}` from the block above, hence `25.3`; for the "unexpected error" `repo.import_records` is replaced by a function that raises `RuntimeError("диск повний")` ("disk full"), as in `test_import_failure_is_reported`):

??? question "Think: before you expand this: predict the status code for each of the five cases above after the fixes."
    ```text
    GET .../observations/вчора                     422 {'detail': [{'type': 'datetime_from_date_parsing', 'loc': ['path', 'moment'], 'msg': 'Input should be a valid datetime or date, invalid character in year', 'input': 'вчора', 'ctx': {'error': 'invalid character in year'}}]}
    DELETE .../observations/not-a-time             422 {'detail': [{'type': 'datetime_from_date_parsing', 'loc': ['path', 'moment'], 'msg': 'Input should be a valid datetime or date, invalid character in year', 'input': 'not-a-time', 'ctx': {'error': 'invalid character in year'}}]}
    PATCH {'temperature': None}                    422 {'detail': [{'type': 'value_error', 'loc': ['body', 'temperature'], 'msg': 'Value error, температура не може бути null; не хочеш міняти — не передавай її', 'input': None, 'ctx': {'error': {}}}]}
    PATCH {'wind_speed': None}                     200 {'station': '34504', 'time': '2024-09-02T18:00Z', 'temperature': 25.3, 'dew_point': 12.9, 'relative_humidity': 47, 'wind_dir': 110, 'wind_speed': None, 'pressure': 998.9, 'sea_level_pressure': 1015.1, 'max_temperature': 33.0, 'min_temperature': None, 'telegram': 'AAXX 02181 34504 32975 51106 10251 20129 39989 40151 52027 80001 333 10330='}
    POST naive time + dew_point                    422 {'detail': [{'type': 'extra_forbidden', 'loc': ['body', 'dew_point'], 'msg': 'Extra inputs are not permitted', 'input': 12}]}
    POST naive time                                201 {'station': '34504', 'time': '2024-09-03T00:00Z', 'temperature': 21.4, 'dew_point': None, 'relative_humidity': None, 'wind_dir': None, 'wind_speed': None, 'pressure': None, 'sea_level_pressure': None, 'max_temperature': None, 'min_temperature': None, 'telegram': None}
    POST /api/v1/imports  csv='34504,2024,09'      422 {'detail': [{'type': 'value_error', 'loc': ['body', 'csv'], 'msg': 'рядок 1: очікується «станція,рік,місяць,день,година,хвилина,телеграма» (not enough values to unpack (expected 7, got 3))'}]}
    POST /api/v1/imports  (сховище падає)          202 {'id': '19bccf32', 'status': 'queued'}
    GET Location                                   200 {'id': '19bccf32', 'status': 'failed', 'error': 'RuntimeError: диск повний'}
    --- OpenAPI: які відповіді задокументовано
       GET    /api/v1/stations                                 ['200', '422'] schema={'$ref': '#/components/schemas/StationPage'}
       GET    /api/v1/stations/{wmo}                           ['200', '404', '422'] schema={'$ref': '#/components/schemas/Station'}
       GET    /api/v1/stations/{wmo}/observations              ['200', '404', '422'] schema={'$ref': '#/components/schemas/ObservationPage'}
       POST   /api/v1/stations/{wmo}/observations              ['201', '404', '409', '422'] schema={'$ref': '#/components/schemas/Observation'}
       GET    /api/v1/stations/{wmo}/observations/{moment}     ['200', '404', '422'] schema={'$ref': '#/components/schemas/Observation'}
       PATCH  /api/v1/stations/{wmo}/observations/{moment}     ['200', '404', '422'] schema={'$ref': '#/components/schemas/Observation'}
       DELETE /api/v1/stations/{wmo}/observations/{moment}     ['204', '404', '422'] schema={}
       GET    /api/v1/observations/latest                      ['200', '422'] schema={'$ref': '#/components/schemas/LatestList'}
       POST   /api/v1/imports                                  ['202', '422'] schema={'$ref': '#/components/schemas/ImportJob'}
       GET    /api/v1/imports/{job_id}                         ['200', '404', '422'] schema={'$ref': '#/components/schemas/ImportJob'}
    ```

    The messages mean: "temperature cannot be null; if you do not want to change it, do not send it", "line 1: expected «station,year,month,day,hour,minute,telegram»", and `сховище падає` means "the storage fails".

What changed:

- **A wrong time in the path is the client's error, not the server's.** `вчора` and `not-a-time` are now `422` with `loc: ["path", "moment"]`, like `date_from=2024-9-4` in the query. The type of the parameter in the signature is both the check and the documentation.
- **`null` and "not sent" are different things.** Without `temperature` in the `PATCH` body the temperature is not touched; `"temperature": null` is `422`, because `POST` would not accept an observation without a temperature either. `wind_speed: null` is `200`: this field is optional anyway.
- **A time without an offset (`2024-09-03T00:00`) is still accepted as UTC**: this is a deliberate decision of `parse_time`, not a flaw. What changed is something else: `dew_point`, which `ObservationIn` does not know, now gives `422` instead of vanishing silently.
- **The import reports an error where the client will see it.** A broken format is `422` at once, with the line number. A failure that cannot be checked in advance is `status: "failed"` and `error` at the address from `Location`, not `running` forever.
- **Schemas in OpenAPI.** A client generator now sees the response types and `404` / `409`. Only `DELETE` was left with `schema={}`: a `204` has no body.

**Rule.** A client error should be caught by a model or a type in the signature, not by route code; it should be reported in the same format as the other errors; and a background task must write its error where the client looks.

??? question "Think: these fixes changed status codes. Do they need a new API version?"
    For clients that already work correctly, no, the changes are compatible ([which change is compatible](versioning.md#mental-model)). The code changed only for requests that were errors before too: `500` → `422`, "silently accepted" → `422`, `400` → `422`. A risk remains for a client that checks exactly `status_code == 400` for `fields=`: it now has to expect `422` (or any `4xx`).

## Step 5. Migrating clients without breakage { #migration }

Now the most important part. Renaming addresses and changing the format is an incompatible change. The old dashboard, someone's script with `requests.get(f"{BASE}/telegram/ua/{id}")` and browser bookmarks will stop working the same day. So the new generation is switched on **next to** the old one, and the old addresses are kept for a transition period as an **adapter**. The adapter is the very "concierge" from the analogy: a thin route with the old address and the old format that reads the same new storage.

The adapter has three jobs:

1. Turn the old glued id into candidates (station, moment). Since there are no zeros, one id can correspond to several moments.
2. Find the candidates in the new storage.
3. Answer **in the old format**, adding the `Deprecation`, `Sunset` and `Link` headers.

A sketch of such an adapter (the example does not have it; this is code to run next to `create_app`):

```python title="v1 adapter on top of v2 (sketch)"
V1_NAMES = {"dew_point": "dew_point_temperature", "max_temperature": "maximum_temperature",
            "min_temperature": "minimum_temperature"}


def candidates(id_teleg):
    """'3450420249218' → all (station, time) pairs that could give this id: month, day and hour have no leading zeros."""
    wmo, year, rest = id_teleg[:5], id_teleg[5:9], id_teleg[9:]
    for i in (1, 2):
        for j in (i + 1, i + 2):
            try:
                yield wmo, datetime(int(year), int(rest[:i]), int(rest[i:j]), int(rest[j:]), tzinfo=timezone.utc)
            except ValueError:
                continue


legacy = APIRouter(tags=["v1 (застаріло)"], deprecated=True)


@legacy.get("/telegram/{collection_name}/{id_teleg}")
def get_telegram(collection_name: str, id_teleg: str, response: Response):
    response.headers["Deprecation"] = "@1793491200"                 # since 2026-11-01
    response.headers["Sunset"] = "Thu, 01 Jul 2027 00:00:00 GMT"
    found = []
    for wmo, moment in candidates(id_teleg) if collection_name == "ua" else ():
        try:
            found.append(repo.get_observation(wmo, moment))
        except NotFoundError:
            pass
    if not found:
        return {"message": "Дані за цим ID не знайдено"}          # old contract: 200 and message
    if len(found) > 1:
        urls = [f"/api/v1/stations/{o['station']}/observations/{to_json(o)['time']}" for o in found]
        raise HTTPException(409, {"message": "id неоднозначний", "candidates": urls})
    new_url = f"/api/v1/stations/{found[0]['station']}/observations/{to_json(found[0])['time']}"
    response.headers["Link"] = f'<{new_url}>; rel="successor-version"'
    return to_v1(id_teleg, found[0])          # {"id_telegram": …, "data": {old field names}}


app = create_app(repo)
app.include_router(legacy)
```

In this code the tag means "v1 (deprecated)", and the messages mean "No data for this ID" and "the id is ambiguous".

How to read this code:

- **`V1_NAMES`** is a dictionary of renames: in v2 the field is called `dew_point`, while old clients expect `dew_point_temperature`.
- **`candidates`** tries every place where the month and the day can end in the "tail" of the id: the month is 1 or 2 digits, and so is the day. Impossible dates (`ValueError`) are skipped.
- **`legacy`** is a separate router with `deprecated=True` and the tag "v1 (застаріло)".
- **The route** sets `Deprecation` and `Sunset`, looks for candidates and then branches: zero found: the old `200 {"message": ...}`; more than one: `409` with all the new addresses; exactly one: the old format plus a `Link` to the new address.

??? question "Think: an old client asks for `/telegram/ua/3450420249218`. What will it get, and what will a new client see if it follows the `Link` header? And what if an observation for 21.09 08:00 also appears in the storage?"
    ```text
    --- 1. старий клієнт не помічає переїзду
       200 {'id_telegram': '3450420249218', 'data': {'station_id': '34504', 'year': 2024, 'month': 9, 'day': 2, 'hour': 18, 'temperature': 25.1, 'dew_point_temperature': 12.9, 'relative_humidity': 47, 'wind_dir': 110, 'wind_speed': 6, 'pressure': 998.9, 'sea_level_pressure': 1015.1, 'maximum_temperature': 33.0, 'minimum_temperature': None}}
       {'deprecation': '@1793491200', 'sunset': 'Thu, 01 Jul 2027 00:00:00 GMT', 'link': '</api/v1/stations/34504/observations/2024-09-02T18:00Z>; rel="successor-version"'}
       200 {'message': 'Дані за цим ID не знайдено'}
    --- 2. новий клієнт іде за Link
       GET /api/v1/stations/34504/observations/2024-09-02T18:00Z
       200 {'station': '34504', 'time': '2024-09-02T18:00Z', 'temperature': 25.1, 'dew_point': 12.9}
    --- 3. неоднозначний id
       409 {'detail': {'message': 'id неоднозначний', 'candidates': ['/api/v1/stations/34504/observations/2024-09-02T18:00Z', '/api/v1/stations/34504/observations/2024-09-21T08:00Z']}}
    --- 4. OpenAPI
       deprecated: True | tags: ['v1 (застаріло)']
    ```

    The section titles in the output mean "the old client does not notice the move", "the new client follows Link" and "an ambiguous id".

??? question "Think: "not found" in the adapter is still `200 {"message": ...}`. That is the bad practice we have been fighting the whole chapter. Why not fix it here too?"
    Because old clients check exactly `"message" in body`, not the code. If the adapter suddenly returns `404`, they will break just as they would without the adapter. The fixed contract is v2.

What matters here:

- **The adapter keeps the old contract together with its flaws.** "Not found" stayed `200 {"message": …}`, because old clients check exactly `"message" in body`. The contract has to be fixed in the new version, not in the old one: otherwise old clients break just as without an adapter.
- **There is one logic.** The adapter has no data of its own, it only translates the address and field names (`dew_point` → `dew_point_temperature`). A new record added through v2 is immediately visible through v1.
- **An old client gets a hint where to go.** `Deprecation` and `Sunset` say that the address is deprecated and when it will be switched off, `Link` with `rel="successor-version"` says where the same resource is in the new contract. `requests` parses this header itself: `response.links["successor-version"]["url"]`.
- **Where the old contract cannot answer honestly, the adapter says so directly.** After an observation for 21.09 08:00 is added, the id `3450420249218` points to two records. The adapter does not guess but returns `409` with both new addresses.

The path of an old client's request through the adapter:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. the old client's request"]
        direction LR
        R1["GET /telegram/ua/<br>3450420249218"]
    end
    subgraph S2 ["2. adapter: candidates from the id"]
        direction LR
        C1["34504<br>2024-09-02 18:00"] ~~~ C2["34504<br>2024-09-21 08:00"]
    end
    subgraph S3 ["3. search in MeteoRepository"]
        direction LR
        D1{"how many<br>found?"}
    end
    subgraph S4 ["4. response"]
        direction LR
        A0["0 → 200<br>message, as in v1"] ~~~ A1["1 → 200 v1 format<br>+ Deprecation, Sunset, Link"] ~~~ A2["2 → 409<br>both new addresses"]
    end
    S1 --> S2 --> S3 --> S4

    class R1 step
    class C1,C2 step
    class D1 decision
    class A0 warning
    class A1 success
    class A2 error
```

### The order of the transition

The order of the transition is the same [version lifecycle](versioning.md#lifecycle), applied to Meteo API:

1. **v2 next to v1.** The adapter for old addresses and the new routes are in one application, over one storage.
2. **The clients you control move first.** The dashboard is rewritten on `MeteoClient` ([Architecture](meteo_architecture.md#client)): the v2 addresses and format live only in this class.
3. **The other clients are found through the log.** Every request to `/telegram/...` or `/filter_telegrams/` is a client you need to write to. For that the adapter has to log the `User-Agent` or the client's key.
4. **After `Sunset`** the old addresses answer `410 Gone` with the same `Link`, instead of disappearing with `404`.

For `POST /filter_telegrams/` the adapter is made the same way: the `TelegramFilter` body → `repo.list_observations(wmo, …, hour)` → the old format `{"results": [...]}`. Fields that v1 ignored, the adapter has to ignore too. Otherwise an old client that has been sending `temperature: 99` for years suddenly gets an empty result.

## The story solved { #solution }

??? question "Think: how do you replace an API that is already in use and not leave a single client with a broken application?"
    In the four steps you have just seen:

    1. **A new version next to the old, not instead of it.** v2 lives under `/api/v1`, the old `/telegram/...` addresses do not overlap with the new ones.
    2. **The old addresses are an adapter over the new storage.** It repeats the old contract literally, including `200 {"message": ...}`, and only where an honest answer is impossible (an ambiguous id) does it say `409` with the new addresses.
    3. **Every old response shows the way.** `Deprecation`, `Sunset` and `Link` with `rel="successor-version"`.
    4. **Switch off by the log and the date.** Your own clients move first, the others are found in the log, after `Sunset` comes `410 Gone` with `Link`.

    And all the flaws of v1 (`200` for errors, `POST` for reading, a glued id, `PUT` with an arbitrary `dict`) are fixed in the new contract, not in the old one.

## In meteo_api { #meteo-api }

Where everything is in the example:

| File | What is in it |
|---|---|
| [`legacy/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/legacy/main.py) | v1: FastAPI + MongoDB, verbs in addresses, `200` for everything |
| [`legacy/streamlit_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/legacy/streamlit_app.py) | the v1 dashboard: URLs and `requests` right in the page code |
| [`meteo_api/app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/app.py) | v2: resources, methods, codes, pagination, `202` for imports |
| [`meteo_api/storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/meteo_api/storage.py) | the v2 storage and the `NotFoundError` / `ConflictError` exceptions |
| [`weather_map/client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/weather_map/client.py) | the v2 client: the only place that knows the addresses of the new contract |
| [`tests/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/meteo_api/tests/test_api.py) | the v2 contract: `404`, `409`, `422`, `201` + `Location`, `204`, `202`, pagination; the fixes from the [section above](#v2-gaps): time in the path, `PATCH null`, extra fields, a broken CSV, `failed`, OpenAPI schemas |

The example has no v1 adapter: it has no old clients left that would need support. News Hub has no versions at all, and why is explained on the page [Versioning](versioning.md#news-hub).

## Traps { #mistakes }

### Case 1: `except Exception` around everything

In v1 the `download_telegrams` route is wrapped in `try` / `except Exception`, which returns `{"error": str(e)}`. Suppose an ordinary bug appeared in the loader code: a typo in a variable name.

??? question "Think: what will the client see, and what will be in the server log?"
    The client will see `200 {"error": "..."}`, a "successful" response with the text of the error, like `{'error': 'ogimet.com: connection refused'}` above. And the log will be empty: the exception was caught, and nobody wrote the traceback. **Rule:** catch only the expected exceptions; the rest is `500` and a traceback in the log.

### Case 2: "fixing" the old contract in the adapter

The developer of the adapter decides that `200 {"message": "не знайдено"}` ("not found") is a disgrace, and returns `404`.

??? question "Think: what happens to the old dashboard that checks `"message" in body`?"
    It will get `404`, `raise_for_status()` will raise an exception, and the dashboard will crash, just as without an adapter. **Rule:** the adapter repeats the old behaviour; the fix goes into the new version.

Other typical mistakes:

| Mistake | Consequence | The right way |
|---|---|---|
| an error as `200 {"error": …}` | the client takes a failure for success and fails later with `KeyError` | `4xx` / `5xx` and `{"detail": …}` |
| `except Exception` around the whole route | a bug in the code becomes a "successful" response, the log is empty | catch only the expected exceptions; the rest is `500` and a traceback in the log |
| `POST` for reading with a filter in the body | not cached, not idempotent, you cannot give a link | `GET` with query parameters |
| a field in the filter model that the code does not read | the documentation promises a filter that does not exist | every declared field is used, or it is not there |
| a glued id without separators and zeros | two records with the same id | a natural key in the path: `/stations/{wmo}/observations/{ISO time}` |
| a collection or table name from the URL | the client chooses which collection to read and delete from | resources in the path are business concepts, not names in the database |
| "fixing" the old contract in the adapter | old clients break just as without an adapter | the adapter repeats the old behaviour; the fix goes into the new version |
| switching v1 off without warning | clients get `404` with no explanation | `Deprecation` → `Sunset` → `410 Gone` + `Link` |

## Debugging { #debugging }

- **Is the client still on the old contract?** Look in the access log for addresses without `/api/v1`: `grep -E '"(GET|POST|PUT|DELETE) /(telegram|filter_telegrams|download_telegrams)' access.log`.
- **The client gets `200` but no data**: check whether the body holds `message` / `error`. For v1 that is exactly "not found" or "failure".
- **Compare the contracts automatically.** Save the `openapi.json` of both versions and compare `paths` and `components.schemas` (`jq '.paths | keys'`). A vanished address or field is an incompatible change.
- **`Link` is not visible in the browser?** The headers are in DevTools → Network → Headers. In code it is `response.links`.
- **A background import is `failed`**: the reason is in the `error` field of the import state (`GET` at the address from `Location`), the traceback is in the uvicorn log. Before the fix an import in such a case stayed `running` forever, and the exception of the background task was only in the log (`Exception in ASGI application`): if the status of a background task is "stuck", look there.

## Security { #security }

The flaws of v1 are not only an inconvenience for clients but also holes.

??? question "Think: in v1 `db[collection_name]` takes the collection name from the address. What can a client do who puts another name there?"
    Read and delete records in any collection of the `telegram` database, not only in `ua`. This is the classic flaw OWASP API1, Broken Object Level Authorization: the client decides what to get access to.

- **The collection name from the URL.** In v1 `db[collection_name]` takes any name: a client can read and delete records in any collection of the `telegram` database, not only in `ua`. The address should contain only the resources that the API opens on purpose (OWASP API1, Broken Object Level Authorization).
- **`PUT` with an arbitrary `dict`** is mass assignment: every key of the body becomes `data.<key>` in `$set`, so a client can overwrite `station_id`, `year` or any internal field. A body model with `extra="forbid"` is the boundary of what a client can change ([mass assignment](../02_typing_and_pydantic/config_dict.md#mass-assignment)).
- **`{"error": str(e)}`** gives the client the text of the exception: addresses of internal services, file paths, fragments of database queries. The client should get a short `detail`, the details go to the log.
- **`POST /download_telegrams` without authentication**: anyone can start a minutes-long download from ogimet. Several parallel requests will occupy all the server's threads. In v2 the import is open too, although it returns `202` at once. Write operations must be closed ([authentication](../08_security/authentication.md)).
- **`allow_origins=["*"]` together with `allow_credentials=True`** in v1: Starlette then returns in `Access-Control-Allow-Origin` exactly the `Origin` the request came from (`https://evil.example` → `https://evil.example`), together with `Access-Control-Allow-Credentials: true`. Any site can make requests with the user's cookies and read the responses. The list of allowed domains must be explicit.
- **The old version is the same attack surface.** The v1 adapter must have the same access checks as v2 ([Versioning: security](versioning.md#security)).

## Summary { #summary }

1. An API that "works" can lie to clients: `200` for "not found" and for a server failure breaks the client far from the cause.
2. v2 is not more complex than v1, it is more consistent: resources in the address, correct methods, honest codes, models for bodies, `202` for long operations, pagination.
3. Even a new version is checked with "bad" requests. A client error should be caught by a type or a model in the signature, and a background task must write its error where the client looks.
4. For a transition period the old addresses live on as an adapter over the new storage and repeat the old contract literally, flaws included.
5. Clients are moved by a plan: `Deprecation`, `Sunset`, `Link`, a log of old requests, then `410 Gone`.

## Check yourself { #questions }

1. Why is `{"message": "не знайдено"}` ("not found") with the code `200` worse than `404`, even if the text is the same?
2. What is wrong with the id `3450420249218`, and how did v2 solve it in the address?
3. Why is `POST /filter_telegrams/` a poor fit for reading?
4. What happened to the `colour` field in the `PATCH` body of the first v2, and what happens to it now? What was changed for that?
5. Why did `GET …/observations/вчора` give `500` in the first v2, while `?date_from=2024-9-4` gave `422`? What was done so that both give `422`?
6. Why does the v1 adapter return "not found" with the code `200`, although it is bad practice?
7. What should old clients get after the `Sunset` date?

??? success "Answers"

    1. `raise_for_status()` and any HTTP client treat `200` as success; caches and monitors too. The client fails later, with a `KeyError`, far from the real cause.
    2. The month, day and hour are glued together without zeros, so `9`+`2`+`18` and `9`+`21`+`8` give the same string. In v2 the moment is ISO 8601 in the path: `/stations/34504/observations/2024-09-02T18:00Z`.
    3. `POST` is not safe and not idempotent: it is not cached, not repeated automatically, and you cannot give a link to the result. Reading is `GET` with query parameters.
    4. Before: Pydantic ignored it (`extra="ignore"` by default), the response was `200`, and the client did not know the field was lost. Now: `ConfigDict(extra="forbid")` in `ObservationPatch` gives `422` with `loc: ["body", "colour"]` and `type: "extra_forbidden"`.
    5. `moment` was declared as `str`, the route code parsed it, and nobody caught the `ValueError`. `date_from` is declared as `datetime`, and FastAPI checks it. The fix is `moment: datetime` in the signature: now `вчора` is `422` with `loc: ["path", "moment"]`.
    6. The adapter keeps the old contract: old clients check `"message" in body`, not the code. The fixed contract is v2.
    7. `410 Gone` with a `Link` to the new address, not `404`.

## Reference { #reference }

| Was (v1) | Became (v2) |
|---|---|
| `POST /filter_telegrams/` | `GET /api/v1/stations/{wmo}/observations?hour=…&date_from=…&fields=…&limit=…&offset=…` |
| `POST /download_telegrams` | `POST /api/v1/imports` → `202` + `Location`; `GET /api/v1/imports/{job_id}` |
| `GET /telegram/{collection}/{id}` | `GET /api/v1/stations/{wmo}/observations/{ISO time}` |
| `PUT /telegram/{collection}/{id}` with a `dict` | `PATCH /api/v1/stations/{wmo}/observations/{ISO time}` with `ObservationPatch` |
| `DELETE` → `200` always | `DELETE` → `204` / `404` |
| `200 {"message"}` / `200 {"error"}` | `404`, `409`, `422`, `500` + `{"detail": …}` |

| Transition header | Meaning |
|---|---|
| `Deprecation: @1793491200` | deprecated since 2026-11-01 (RFC 9745) |
| `Sunset: Thu, 01 Jul 2027 00:00:00 GMT` | when it will be switched off (RFC 8594) |
| `Link: <...>; rel="successor-version"` | the new address of the same resource (RFC 8288, RFC 5829) |
| after `Sunset` | `410 Gone` with the same `Link` |

## What's next { #next }

You have seen how v2 behaves on the outside. But what is it made of inside, and how does the client (a weather map) get data without knowing a single address by heart? [API Architecture Example: Layers, Client, Map and Docker](meteo_architecture.md): which layers Meteo API v2 is made of, how the weather map gets data through `MeteoClient` and what the tests check.

**Sources:** [RFC 9110 — HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110) (§9.2 safe and idempotent methods, §15.3.3 `202 Accepted`, §15.5.11 `410 Gone`); [RFC 9745 — The Deprecation HTTP Response Header Field](https://www.rfc-editor.org/rfc/rfc9745); [RFC 8594 — The Sunset HTTP Header Field](https://www.rfc-editor.org/rfc/rfc8594); [RFC 8288 — Web Linking](https://www.rfc-editor.org/rfc/rfc8288); [RFC 5829 — Link Relation Types for Simple Version Navigation](https://www.rfc-editor.org/rfc/rfc5829) (`successor-version`); FastAPI: [Path Operation Configuration — deprecated](https://fastapi.tiangolo.com/tutorial/path-operation-configuration/#deprecate-a-path-operation), [Background Tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/), [CORS](https://fastapi.tiangolo.com/tutorial/cors/); requests: [Link Headers](https://requests.readthedocs.io/en/latest/user/advanced/#link-headers); [OWASP API Security Top 10 — API1:2023 Broken Object Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/).

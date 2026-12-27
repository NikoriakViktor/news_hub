---
title: "Обробка помилок у REST API: єдиний формат RFC 9457"
description: "Обробка помилок у FastAPI: exception_handler для HTTPException, валідації та інших винятків, один формат Problem Details RFC 9457 і що не можна показувати."
---

# Обробка помилок у REST API: єдиний формат RFC 9457

**Коротко.** Клієнтові зручно, коли всі помилки API мають однаковий вигляд. Стандарт RFC 9457 описує такий формат: `type`, `title`, `status`, `detail`, `instance`. У FastAPI для цього потрібні три обробники: для `HTTPException`, для помилок валідації і для всіх інших винятків.

> **Що ти винесеш з цього розділу.** Ти побачиш, якими шляхами помилки потрапляють у відповідь FastAPI і чому саморобний обробник легко пропускає половину з них. Ти навчишся віддавати всі помилки в одному стандартному форматі — RFC 9457 «Problem Details». І ти знатимеш, які дані в повідомленні про помилку стають витоком.

## Історія: три формати однієї помилки { #problem }

Тарас робить у мобільному застосунку показ помилок: якщо сервер відповів не `2xx`, треба показати людині зрозуміле повідомлення. Код відповіді каже, **що** пішло не так. А тіло має пояснити **чому** і що з цим робити.

Тарас дивиться, що повертає API нотаток Дмитра: `GET /notes/7`, якої немає, адреса з друкарською помилкою і реєстрація `POST /users` з коротким паролем. Стандартний FastAPI відповідає так:

```text
raise HTTPException(404) → 404 application/json {"detail":"Нотатку 7 не знайдено"}
невідомий маршрут → 404 application/json {"detail":"Not Found"}
короткий пароль → 422 application/json {"detail":[{"type":"string_too_short","loc":["body","password"],"msg":"String should have at least 8 characters","input":"hunter2","ctx":{"min_length":8}}]}
```

У `404` поле `detail` — рядок, а у `422` — список словників. Тарасові доводиться розбирати обидва випадки окремо.

Дмитро вирішує допомогти: пише власні обробники помилок, щоб формат став «зручнішим». Після цього Тарас бачить уже **три** різні формати, а одна помилка користувача раптом перетворюється на `500 Internal Server Error`. Ще й сам Тарас помічає, що пароль, який людина ввела у формі реєстрації, повертається назад у тілі відповіді.

Що пішло не так у Дмитра? І як зробити один формат на весь API, нічого не зламавши? Ти розберешся сам; [розгадка](#solution) — далі.

## Ідея: європротокол { #idea }

Уяви дрібну аварію на дорозі. Два водії не чекають поліцію, а заповнюють **європротокол** — однаковий бланк для всіх страхових компаній. У ньому є фіксовані графи: що сталося, де, коли, хто учасники, і місце для подробиць.

??? question "Подумай: чому страховикам зручніше, щоб усі водії заповнювали один бланк, а не писали довільний лист?"
    Бо тоді будь-яка страхова компанія читає будь-який протокол **без підготовки**. Вона знає, в якій графі шукати місце, а в якій — опис. Довільний лист кожен напише по-своєму, і кожен лист доведеться розбирати окремо.

    Повідомлення про помилку в API — такий самий протокол. Якщо кожен ендпоінт пише помилку по-своєму (тут `{"detail": "..."}`, там `{"error": "..."}`, деінде просто текст), клієнт мусить розбирати кожен варіант окремо. Для помилок HTTP такий «європротокол» існує: стандарт **RFC 9457 Problem Details**. Його розуміють шлюзи API, бібліотеки клієнтів та інші сервіси.

Графи цього бланка:

| Поле | Що це | Приклад |
|---|---|---|
| `type` | URI типу проблеми; `about:blank` — «нічого більше, ніж код HTTP» | `/problems/validation-error` |
| `title` | короткий заголовок типу, однаковий для всіх випадків цього типу | `Not Found` |
| `status` | код HTTP — дублюється в тілі, щоб не загубився за проксі | `404` |
| `detail` | пояснення саме цього випадку | `Нотатку 7 не знайдено` |
| `instance` | який запит спричинив проблему | `/notes/7` |
| розширення | будь-які додаткові поля | `invalid_params` |

Ще одна відмінність — у заголовку `Content-Type`. Стандарт має власний тип вмісту `application/problem+json`. Клієнт ще до розбору тіла бачить: «це бланк про проблему».

| | FastAPI за замовчуванням | RFC 9457 Problem Details |
|---|---|---|
| `Content-Type` | `application/json` | `application/problem+json` |
| помилка `HTTPException` | `{"detail": "Нотатку 7 не знайдено"}` | `{"type", "title", "status", "detail", "instance"}` |
| помилка перевірки | `{"detail": [{"type", "loc", "msg", "input", "ctx"}]}` | ті самі поля + розширення, наприклад `invalid_params` |
| хто визначає формат | FastAPI | стандарт: його розуміють шлюзи API, бібліотеки клієнтів, інші сервіси |

## Крок 1. Звідки беруться помилки { #mental-model }

Щоб замінити формат **усіх** помилок, треба знати, звідки вони приходять. У FastAPI **обробник винятків** (exception handler) — це функція, яку FastAPI викликає замість твого ендпоінта, коли виникає виняток певного класу. Вона й вирішує, як виглядатиме відповідь.

??? question "Подумай: хто кидає помилку `404`, коли клієнт питає адресу, якої взагалі немає? Твоя функція?"
    Ні. Функції для неіснуючої адреси немає, тож і викликати нічого. `404` для невідомого маршруту і `405` для не того методу кидає **маршрутизатор Starlette** — ще до будь-якої твоєї функції. А `422` кидає FastAPI, коли тіло чи параметри не пройшли перевірку.

Отже, помилки потрапляють у відповідь трьома шляхами, і кожен має свій клас винятку:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:2px,color:#1a1a1a;

    A["raise HTTPException(...)<br>у коді"] --> H1["StarletteHTTPException"]
    B["маршруту немає / не той метод<br>(маршрутизатор)"] --> H1
    C["тіло чи параметри<br>не пройшли перевірку"] --> H2["RequestValidationError"]
    D["будь-який інший виняток"] --> H3["Exception → 500"]

    class A,B,C,D step
    class H1,H2 warning
    class H3 error
```

Зверни увагу на верхню гілку. І твій `raise HTTPException`, і маршрутизатор приходять до класу `StarletteHTTPException`. Це базовий клас. А `fastapi.HTTPException`, який ти імпортуєш у своєму коді, — його **підклас**. Запам'ятай це: зараз воно вистрелить.

## Крок 2. Як підмінити обробники неправильно { #naive }

Ось що написав Дмитро — так зазвичай роблять уперше. Повний код — [`examples/errors/naive_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/errors/naive_app.py):

```python title="naive_app.py (фрагмент)"
@app.exception_handler(HTTPException)                      # fastapi.HTTPException — підклас starlette
async def http_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse({"problem": exc.detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse({"errors": exc.errors()}, status_code=422)   # без jsonable_encoder
```

- `@app.exception_handler(Клас)` реєструє функцію як обробник винятків цього класу.
- Перший обробник загортає `exc.detail` у поле `problem`.
- Другий віддає список помилок Pydantic `exc.errors()` як є, у полі `errors`.

У застосунку є модель реєстрації `UserCreate` з полем `password` (щонайменше 8 символів) і валідатором, який кидає `ValueError("ім'я admin зарезервоване")`, якщо хтось хоче назватися `admin`.

??? question "Подумай: обробник зареєстровано на `fastapi.HTTPException`. Що отримає клієнт на невідомий маршрут і на не той метод?"
    Запуск `python naive_demo.py`:

    ```text
    raise HTTPException(404)  → 404 application/json          {"problem":"Нотатку 7 не знайдено"}
    невідомий маршрут         → 404 application/json          {"detail":"Not Found"}
    не той метод              → 405 application/json          {"detail":"Method Not Allowed"}
    ```

    Обробник спрацював лише на перший рядок. `404` і `405` маршрутизатора кидаються базовим класом `starlette.exceptions.HTTPException`, а обробник підкласу базовий клас не ловить. Тепер API відповідає у двох різних форматах.

??? question "Подумай: що повернеться, якщо надіслати пароль `hunter2`? Подивись, що є в кожному елементі `exc.errors()` на початку розділу."
    ```text
    короткий пароль           → 422 application/json          {"errors":[{"type":"string_too_short","loc":["body","password"],"msg":"String should have at least 8 characters","input":"hunter2","ctx":{"min_length":8}}]}
    ```

    Помилка Pydantic містить поле `input` — значення, яке надіслав клієнт. Пароль `hunter2` повернувся у відповіді. Тепер він потрапить у журнали проксі та клієнта.

??? question "Подумай: а якщо ім'я — `admin`? Валідатор кидає звичайний `ValueError`, тож клієнт мав би отримати `422`. Чи отримає?"
    ```text
    ім'я admin (ValueError)   → 500 text/plain; charset=utf-8 Internal Server Error
    ```

    Отримав `500`. У журналі сервера — причина:

    ```text
    TypeError: Object of type ValueError is not JSON serializable
    ```

    Pydantic поклав **сам об'єкт винятку** `ValueError` у `ctx.error`. `JSONResponse` не вміє перетворити такий об'єкт на JSON і падає. Помилка клієнта стала помилкою сервера. Стандартний обробник FastAPI проганяє помилки через `jsonable_encoder`, а саморобний — ні.

Три помилки Дмитра:

1. **Обробник на `fastapi.HTTPException`** ловить лише те, що кидає твій код. `404`/`405` маршрутизатора пройшли повз.
2. **`exc.errors()` як є** містить `input`, тобто паролі й токени.
3. **`ctx` може містити об'єкт винятку**, і без `jsonable_encoder` це `500`.

## Крок 3. Як правильно: Problem Details { #problem-details }

Тепер виправимо всі три помилки. Код — [`examples/errors/problem_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/errors/problem_app.py). У ньому є модель Pydantic `Problem` з полями RFC 9457 і `InvalidParam` для помилок перевірки (`name`, `reason`, `code`).

```python title="problem_app.py (фрагмент)"
def problem(status: int, request: Request, *, detail: str | None = None, type_: str = "about:blank",
            title: str | None = None, headers: dict[str, str] | None = None, **ext: Any) -> JSONResponse:
    body = Problem(type=type_, title=title or HTTPStatus(status).phrase, status=status,
                   detail=detail, instance=request.url.path, **ext)
    return JSONResponse(body.model_dump(exclude_none=True), status_code=status,
                        media_type=PROBLEM, headers=headers)


@app.exception_handler(StarletteHTTPException)          # базовий клас: ловить і наші 404, і 404/405 маршрутизатора
async def http_problem(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, str) and exc.detail != HTTPStatus(exc.status_code).phrase else None
    return problem(exc.status_code, request, detail=detail, headers=exc.headers)   # headers: WWW-Authenticate тощо


@app.exception_handler(RequestValidationError)
async def validation_problem(request: Request, exc: RequestValidationError) -> JSONResponse:
    params = [InvalidParam(name=".".join(str(part) for part in error["loc"]), reason=error["msg"], code=error["type"])
              for error in exc.errors()]                 # лише loc, msg, type: без input (паролі) і ctx (об'єкти)
    return problem(422, request, type_="/problems/validation-error", title="Запит не пройшов перевірку",
                   detail=f"Помилок: {len(params)}", invalid_params=[p.model_dump() for p in params])


@app.exception_handler(Exception)
async def server_problem(request: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled error on %s", request.url.path)                   # подробиці — у журнал
    return problem(500, request)                                               # клієнту — без подробиць
```

Розберемо по частинах:

- **`problem()`** — одна функція, яка заповнює «бланк». `title` за замовчуванням — стандартна назва коду (`HTTPStatus(404).phrase` — це `Not Found`). `instance` — шлях запиту. `exclude_none=True` прибирає порожні поля. `media_type=PROBLEM` ставить `application/problem+json`.
- **`http_problem`** зареєстровано на **базовий** `StarletteHTTPException`. Він ловить і твої `raise`, і помилки маршрутизатора. Якщо `detail` просто повторює назву коду, його не дублюють. І головне: `headers=exc.headers` передає далі заголовки винятку.
- **`validation_problem`** бере з кожної помилки Pydantic лише три речі: `loc` (де), `msg` (що), `type` (код). Поля `input` і `ctx` не беруться взагалі.
- **`server_problem`** ловить будь-який інший виняток. Подробиці пише в журнал через `log.exception`, а клієнтові віддає порожній бланк `500`.

??? question "Подумай: перед тим як дивитися вивід, передбач — що прийде на невідомий маршрут, на короткий пароль разом з іменем `admin`, і на виняток з текстом `password=secret host=db.internal`?"
    Запуск `python problem_demo.py`:

    ```text
    --- raise HTTPException(404): 404 application/problem+json
    {"type": "about:blank", "title": "Not Found", "status": 404, "detail": "Нотатку 7 не знайдено", "instance": "/notes/7"}
    --- невідомий маршрут: 404 application/problem+json
    {"type": "about:blank", "title": "Not Found", "status": 404, "instance": "/nope"}
    --- не той метод: 405 application/problem+json
    {"type": "about:blank", "title": "Method Not Allowed", "status": 405, "instance": "/notes/7"}
    --- короткий пароль, ім'я admin: 422 application/problem+json
    {"type": "/problems/validation-error", "title": "Запит не пройшов перевірку", "status": 422, "detail": "Помилок: 2", "instance": "/users", "invalid_params": [{"name": "body.username", "reason": "Value error, ім'я admin зарезервоване", "code": "value_error"}, {"name": "body.password", "reason": "String should have at least 8 characters", "code": "string_too_short"}]}
    --- 401: 401 application/problem+json www-authenticate=Bearer
    {"type": "about:blank", "title": "Unauthorized", "status": 401, "detail": "Not authenticated", "instance": "/private"}
    --- необроблений виняток: 500 application/problem+json
    {"type": "about:blank", "title": "Internal Server Error", "status": 500, "instance": "/boom"}
    ```

    - **Один формат на всі шість випадків**, включно з `404`/`405` маршрутизатора.
    - **Пароля у відповіді немає.** Обидві помилки (ім'я і пароль) прийшли разом, бо FastAPI перевіряє все тіло, перш ніж відповісти.
    - **`500` без подробиць.** Клієнт бачить лише `Internal Server Error`, а трасування пішло в журнал сервера:

    ```text
    unhandled error on /boom
    Traceback (most recent call last):
    ...
    RuntimeError: password=secret host=db.internal
    ```

??? question "Подумай: навіщо обробнику передавати `exc.headers`? Що загубиться без цього у відповіді `401` і `405`?"
    Деякі помилки несуть важливі заголовки. `401` прийшов з `www-authenticate: Bearer`: він каже клієнтові, як автентифікуватися. `405` прийшов з заголовком `allow`:

    ```text
    405 allow: GET
    ```

    Без `headers=exc.headers` ці заголовки загубляться. Клієнт не дізнається схему автентифікації, а `429` втратить `Retry-After` — «через скільки спробувати знову».

??? question "Подумай: чому в `404` поле `type` — `about:blank`, а в `422` — `/problems/validation-error`?"
    `about:blank` означає: «тут нічого не додати до коду HTTP». Тоді `title` — стандартна назва коду. Так позначають звичайні HTTP-помилки.

    Власний `type` (`/problems/validation-error`) потрібен, коли в помилки є своя структура — тут розширення `invalid_params`. Клієнт за `type` впізнає, що в тілі є це поле.

## Крок 4. Документація теж має знати { #openapi }

??? question "Подумай: обробник змінює відповіді. А що показує `/docs` для відповіді `422`?"
    `/docs` будується з OpenAPI, а OpenAPI нічого не знає про обробники. Він і далі обіцяв би для `422` стару схему `HTTPValidationError`. Згенеровані клієнти чекали б формат, якого вже немає.

Тому опис підміняють і там:

```python
app = FastAPI(
    # model реєструє схему Problem у components; FastAPI кладе її під application/json, тож явно додаємо й problem+json
    responses={422: {"model": Problem, "description": "Помилка перевірки",
                     "content": {PROBLEM: {"schema": {"$ref": "#/components/schemas/Problem"}}}}},
)
```

```text
--- OpenAPI 422: Помилка перевірки ['application/problem+json', 'application/json'] Problem
```

`model=` потрібен, щоб схема `Problem` (і вкладена `InvalidParam`) з'явилась у `components` — розділі OpenAPI зі спільними схемами. FastAPI при цьому сам додає `application/json`, тож у документації два типи вмісту з тією самою схемою. Це не помилка, але точний опис — лише `application/problem+json`.

## Розгадка історії { #solution }

??? question "Подумай: назви всі причини, чому в Тараса було три формати, `500` і пароль у відповіді."
    1. **Два формати замість одного.** Обробник Дмитра стояв на `fastapi.HTTPException`, тож `404`/`405` маршрутизатора лишилися у форматі `{"detail": ...}`. Третій формат — `{"errors": ...}` для `422`.
    2. **Пароль у відповіді.** `exc.errors()` віддано як є, разом з полем `input`.
    3. **`500` замість `422`.** У `ctx` лежав об'єкт `ValueError`, і `JSONResponse` не зміг його серіалізувати.

    Виправлення — три обробники з кроку 3: на базовий `StarletteHTTPException`, на `RequestValidationError` (лише `loc`, `msg`, `type`) і на `Exception` (без подробиць). Плюс опис `422` в OpenAPI. Ендпоінти при цьому не змінюються.

## Пастки { #mistakes }

### Випадок 1: «зручне» повідомлення для `500`

Дмитро хоче, щоб на `500` клієнт бачив, що сталося, і пише обробник `Exception`, який повертає `str(exc)`.

??? question "Подумай: що побачить клієнт на ендпоінті `/boom`?"
    `str(exc)` — це текст винятку. Для `/boom` це `password=secret host=db.internal`, як у журналі вище. Повідомлення винятків часто містять рядки підключення, SQL і шляхи до файлів. **Правило:** клієнтові — загальне повідомлення, подробиці — у журнал.

### Випадок 2: правильне тіло, неправильний тип

Дмитро будує тіло за RFC 9457, але віддає його через звичайний `JSONResponse` без `media_type`.

??? question "Подумай: що побачить шлюз API, який уміє обробляти Problem Details?"
    Він перевіряє `Content-Type`. Там `application/json`, а не `application/problem+json`, тож шлюз не впізнає формат. **Правило:** `media_type="application/problem+json"`.

Решта типових помилок:

| Помилка | Наслідок | Як правильно |
|---|---|---|
| обробник на `fastapi.HTTPException` | `404`/`405` маршрутизатора — у старому форматі | `starlette.exceptions.HTTPException` |
| `exc.errors()` у відповідь як є | паролі й токени з `input` у відповіді; `ctx` з об'єктом винятку → `500` | лише `loc`, `msg`, `type`, або `jsonable_encoder` і прибрати `input` |
| `JSONResponse(...)` без `headers=exc.headers` | губляться `WWW-Authenticate`, `Retry-After`, `Allow` | передавати `exc.headers` |
| обробник `Exception` повертає `str(exc)` | клієнт бачить SQL, шляхи, паролі з рядків підключення | загальне повідомлення; подробиці — у журнал |
| `application/json` для Problem Details | клієнти й шлюзи не впізнають формат | `media_type="application/problem+json"` |
| змінили обробник, але не OpenAPI | документація обіцяє формат, якого вже немає | `responses={422: ...}` на застосунку |
| `HTTP_422_UNPROCESSABLE_ENTITY` | попередження про застарілість | `HTTP_422_UNPROCESSABLE_CONTENT` або просто `422` |

## Налагодження { #debugging }

- Перевір **усі** шляхи помилок, а не лише свій `raise`: невідомий маршрут, не той метод, битий JSON, необроблений виняток. Якщо хоча б в одному інший формат, обробник зареєстровано не на той клас.
- `500` замість `422` після підміни обробника — шукай у журналі `TypeError: Object of type ... is not JSON serializable`. Це означає, що у відповідь потрапив `ctx` з об'єктом.
- У `TestClient` став `raise_server_exceptions=False`. Тоді тест побачить відповідь `500`, а не виняток. Так зроблено в обох демо-скриптах.

## Безпека { #security }

- **`input` у помилках перевірки — витік.** Pydantic повертає те, що надіслав клієнт: паролі, токени, номери карток. Стандартний обробник FastAPI теж його повертає (дивись `"input":"hunter2"` в [історії](#problem)). Для форм входу й платежів його треба прибирати.
- **Відповідь `500` — без подробиць.** Повідомлення винятку часто містить рядок підключення, SQL, шлях до файлу.
- **`detail` у `HTTPException` — для клієнта.** Не клади туди внутрішні id, назви таблиць чи відповідь іншого сервісу як є.
- **Однаковий формат усіх помилок ускладнює розвідку.** Якщо `404` маршрутизатора і `404` твого коду виглядають по-різному, атакувальник відрізняє «маршруту немає» від «об'єкта немає».

## Підсумок { #summary }

1. Помилки приходять трьома шляхами: `StarletteHTTPException` (твій `raise` і маршрутизатор), `RequestValidationError` і будь-який інший виняток. Щоб змінити формат усіх, потрібні три обробники.
2. Обробник реєструють на **базовий** `starlette.exceptions.HTTPException`, інакше `404`/`405` маршрутизатора лишаться у старому форматі.
3. RFC 9457 — стандартний «бланк» помилки: `type`, `title`, `status`, `detail`, `instance` і тип вмісту `application/problem+json`.
4. З помилок Pydantic у відповідь беруть лише `loc`, `msg`, `type`: `input` — це витік, а `ctx` може зламати серіалізацію.
5. Обробник передає `exc.headers` далі, а опис `422` в OpenAPI змінюють разом з обробником.

## Перевір себе { #questions }

1. Чим `title` відрізняється від `detail` у RFC 9457?
2. Чому обробник, зареєстрований на `fastapi.HTTPException`, не змінює відповідь на невідомий маршрут?
3. Чому саморобний обробник `RequestValidationError` може повернути `500`?
4. Що в стандартній помилці перевірки FastAPI може бути небезпечним для форми входу?
5. Що станеться з `WWW-Authenticate`, якщо обробник не передасть `exc.headers`?
6. Чому після підміни обробника треба змінити й опис `422` в OpenAPI?

??? success "Відповіді"

    1. `title` — заголовок типу проблеми, однаковий для всіх її випадків; `detail` — пояснення саме цього випадку.
    2. `404`/`405` маршрутизатора — це `starlette.exceptions.HTTPException`, базовий клас; обробник підкласу його не ловить.
    3. У `ctx` може лежати об'єкт винятку (`ValueError` з валідатора), а `JSONResponse` не серіалізує його без `jsonable_encoder`.
    4. Поле `input`: воно повертає надісланий пароль.
    5. Заголовок загубиться, і клієнт не дізнається схему автентифікації.
    6. Інакше `/docs` і згенеровані клієнти чекатимуть формат `HTTPValidationError`, якого вже немає.

## Довідка { #reference }

| Що | Як у FastAPI |
|---|---|
| обробник HTTP-помилок (свої й маршрутизатора) | `@app.exception_handler(starlette.exceptions.HTTPException)` |
| обробник помилок перевірки | `@app.exception_handler(RequestValidationError)`; `exc.errors()` |
| обробник усього іншого | `@app.exception_handler(Exception)` + `log.exception(...)` |
| тип вмісту Problem Details | `JSONResponse(..., media_type="application/problem+json")` |
| зберегти заголовки винятку | `JSONResponse(..., headers=exc.headers)` |
| назва коду для `title` | `HTTPStatus(status).phrase` |
| опис помилки в OpenAPI | `FastAPI(responses={422: {"model": Problem, ...}})` |
| побачити `500` у тесті | `TestClient(app, raise_server_exceptions=False)` |

### У нотатках і далі, у новинах { #news-hub }

У маршруті нотаток Дмитро лишає стандартний формат FastAPI: клієнт один, Тарасів застосунок, і `{"detail": ...}` йому вистачає. Власні обробники звідси знадобляться, коли клієнтів стане більше.

Складніший проєкт, News Hub, теж лишає стандартний формат. Усі його клієнти (Swagger, Postman, бот, тести) живуть в одному репозиторії й розуміють `{"detail": ...}`. Власний обробник у ньому один — для помилок LLM ([крок 7](../tutorials/07_llm_api/index.md)):

```python
@app.exception_handler(LLMError)
```

Він перетворює збій провайдера на `502`, а відкритий circuit breaker — на `503` з `Retry-After`. Так жоден ендпоінт аналізу не повертає `500` через чужу недоступність.

Problem Details варто вводити, коли з'являються зовнішні клієнти або кілька сервісів, які мають однаково читати помилки один одного. Тоді це робиться трьома обробниками з цієї сторінки, без змін в ендпоінтах.

Вивід у розділі отримано 2026-12-24 на FastAPI 0.168.4, Pydantic 2.14.4 (`python naive_demo.py`, `python problem_demo.py`; формат FastAPI за замовчуванням — перша частина виводу `naive_demo.py`, на тих самих ендпоінтах без власних обробників).

## Що далі { #next }

Тепер у твого API є контракт і для успішних відповідей, і для помилок. Досі наш сервер лише відповідав. Але Дмитро не забув про свою [другу думку](../notes_tutorial/index.md#story) — бота, який збирає новини. Такий сервер має й сам ходити до чужих сайтів, тобто ставати клієнтом. Як робити такі запити правильно — тайм-аути, пул з'єднань, повтори, кодування: [HTTP-клієнти: requests, httpx, aiohttp](http_clients.md).

А інші стилі API, крім запиту й відповіді в REST (оновлення без запиту, webhook), — у поглибленні наприкінці частини: [Види API: REST, GraphQL, gRPC, WebSocket і webhook](api_styles.md).

**Джерела:** [RFC 9457 — Problem Details for HTTP APIs](https://www.rfc-editor.org/rfc/rfc9457); FastAPI — [Handling Errors](https://fastapi.tiangolo.com/tutorial/handling-errors/) (розділи «Install custom exception handlers», «Override the default exception handlers», «FastAPI's HTTPException vs Starlette's HTTPException»), [Additional Responses in OpenAPI](https://fastapi.tiangolo.com/advanced/additional-responses/); [Pydantic — Validation Errors](https://docs.pydantic.dev/latest/errors/validation_errors/).

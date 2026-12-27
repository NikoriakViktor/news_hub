---
title: "Що таке middleware у FastAPI: приклад, порядок і CORS"
description: "Що таке middleware простими словами: код до й після кожного запиту. Свій middleware у FastAPI, порядок шарів, CORS і GZip та порівняння з Django."
---

# Що таке middleware у FastAPI: приклад, порядок і CORS { #middleware }

**Коротко.** Middleware – це код, який виконується до й після кожного запиту: заміряє час, пише журнал, додає заголовки. У FastAPI це функція з декоратором `@app.middleware("http")`, яка викликає `call_next(request)`. Доданий останнім middleware бачить запит першим.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 12 з 24 · [← 11+. Django ORM і SQLAlchemy](11b_whole_project.md) · [13. Redis: кеш →](13_cache.md)
> Код: [`mw_01_middleware/notes_app/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_01_middleware/notes_app/middleware.py), [`mw_01_middleware/notes_app/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_01_middleware/notes_app/main.py), [`mw_02_builtin/notes_app/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_02_builtin/notes_app/main.py), Django для порівняння — [`django_mw`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/django_mw).
> Теорія: [Middleware](../06_middleware_cache_jobs/middleware.md), [порядок middleware](../06_middleware_cache_jobs/middleware.md#order), [Помилка CORS у FastAPI: що це і як виправити](../06_middleware_cache_jobs/cors.md).

> **Що ти винесеш з цього розділу.** Ти напишеш свій перший **middleware** — функцію, яку FastAPI викликає для кожного запиту до ендпоінта і після нього. Ти побачиш «цибулю»: у якому порядку шари middleware бачать запит і відповідь, і чому middleware працює навіть тоді, коли FastAPI відповідає `404` сам. Ти дізнаєшся, що консольний журнал, який супроводжує тебе з першого розділу, — теж middleware. Ті самі три middleware ти побачиш у Django і порівняєш дві моделі. Потім підключиш готові middleware — CORS для вебфронтенду і GZip для стиснення — і зловиш пастку з їх порядком, яку видно лише в заголовках відповіді.

## Де ми зараз { #where }

Після [розділу 11](11_migrations.md) нотатки живуть у базі SQLite, схему бази ведуть міграції Alembic, у нотатки з'явилось поле `content`. Ендпоінти в `routers/notes.py` не змінювались з [розділу 7](07_project.md): змінювалось лише сховище під ними. (Якщо ти прочитав [розділ 11+](11b_whole_project.md), там був увесь Django-проєкт на SQLAlchemy; маршрут далі продовжує той самий API нотаток з `db_04_alembic`.)

Тепер зміниться не сховище і не ендпоінти, а те, що **навколо** них.

## Історія: «Скільки це триває і який це був запит?» { #story }

Тарас пише Дмитрові:

— Іноді список нотаток відкривається довго. Я не розумію — це мережа чи твій сервер? І коли щось ламається, я не знаю, як тобі пояснити, *який саме* запит зламався. «Десь о пів на третю я натиснув зберегти» — так собі опис.

Дмитро думає: треба, щоб **кожна** відповідь мала два заголовки:

- `X-Process-Time` — скільки мілісекунд сервер обробляв запит (без мережі);
- `X-Request-ID` — короткий номер запиту. Тарас пише в баг-репорті «запит `b5aad63c`», а Дмитро знаходить цей номер у консолі сервера.

Ендпоінтів п'ять, плюс `/health`. Плюс ті, що з'являться пізніше.

??? question "Подумай: а що, як дописати секундомір і номер запиту в кожен ендпоінт? Що з цього вийде?"
    Шість копій того самого коду. Сьомий ендпоінт хтось обов'язково додасть без них. А ще в ендпоінт не потрапляють запити, які FastAPI відхиляє сам: адреси немає (`404`), не той тип параметра (`422`). Саме такі запити Тарасу найважче пояснити — а заголовків у них не буде.

    Потрібне **одне** місце, через яке проходить кожен запит — і до того, як FastAPI вирішить, яку функцію викликати, і після того, як відповідь готова.

## Ідея: рамка на вході в бізнес-центр { #idea }

Уяви бізнес-центр з десятком офісів. На вході — пункт пропуску: охоронець записує час, коли ти зайшов, і видає картку відвідувача з номером. Ти йдеш в офіс (ендпоінт), робиш свої справи, повертаєшся. На виході охоронець записує час виходу і забирає картку.

Охоронцю байдуже, в який офіс ти ходив. Він працює однаково для всіх — навіть для того, хто прийшов в офіс, якого не існує, і одразу пішов назад.

Пунктів може бути кілька — рамка металошукача, потім рецепція. Тоді заходиш крізь рамку, потім рецепцію, а виходиш навпаки: рецепція, потім рамка. Це **цибуля**: шари, які запит проходить ззовні всередину, а відповідь — зсередини назовні.

??? question "Подумай: чому на виході порядок пунктів обернений?"
    Бо кожен пункт **обгортає** все, що всередині нього. Рамка не випустить тебе, поки ти не вийшов з рецепції: рецепція — всередині рамки. Хто ближче до дверей, той бачить тебе першим на вході і останнім на виході.

## Теорія: middleware — функція навколо ендпоінта { #theory }

**Middleware** — функція, яку FastAPI викликає для **кожного** HTTP-запиту. Вона отримує запит і `call_next` — «передати запит далі»:

```python
async def назва(request, call_next):
    ...                                   # ДО: запит ще не дійшов до ендпоінта
    response = await call_next(request)   # далі: наступний middleware → … → ендпоінт
    ...                                   # ПІСЛЯ: відповідь уже є, можна дописати заголовки
    return response
```

| Частина | Що там можна | Що там видно |
|---|---|---|
| ДО `call_next` | прочитати заголовки, адресу, метод; покласти щось у `request.state`; одразу повернути відповідь (і тоді ендпоінт не викличеться) | лише запит; **маршрут ще невідомий** |
| `await call_next(request)` | — | тут FastAPI шукає маршрут, рахує залежності, перевіряє дані, викликає ендпоінт |
| ПІСЛЯ `call_next` | дописати заголовки, записати в журнал, виміряти час | готова відповідь: статус, заголовки |

Middleware — `async def`, бо `call_next` треба чекати (`await`). Ендпоінти лишаються звичайними `def`.

`request.state` — «кишеня» запиту: middleware кладе туди значення, а ендпоінт і залежності того самого запиту можуть його прочитати (`request.state.request_id`).

### Цибуля: порядок шарів { #order }

У FastAPI правило таке: **middleware, підключений останнім, — найзовнішній**. Він бачить запит першим, а відповідь — останнім.

```mermaid
flowchart LR
    client(["клієнт"]) -->|запит| log["request_log<br>підключений 3-м"]
    log --> rid["add_request_id<br>підключений 2-м"]
    rid --> pt["add_process_time<br>підключений 1-м"]
    pt --> ep["ендпоінт"]
    ep -.->|відповідь| pt
    pt -.-> rid
    rid -.-> log
    log -.-> client
    class log,rid,pt step;
    class ep success;
    class client decision;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Чому так: кожне нове `app.middleware(...)` **обгортає** весь застосунок, зібраний до нього. Останнє обгортання — найзовнішнє.

### Middleware бачить і те, що FastAPI відхилив сам { #sees-everything }

Пошук маршруту відбувається **всередині** `call_next`. Тому middleware отримує кожен запит: і `GET /notes/1`, і `GET /nope`, на який FastAPI відповідає `404 {"detail": "Not Found"}` без жодного нашого рядка коду.

Перевір сам: у middleware до `call_next` у `request.scope` ще немає маршруту, а після — є:

```text
route ДО call_next: None | ПІСЛЯ: /notes
```

??? question "Подумай: що це означає для залежностей? Чи можна зробити секундомір залежністю?"
    Залежність викликається лише тоді, коли маршрут уже знайдено, а вхідні дані перевірено. Для `GET /nope` і для `GET /notes?limit=0` (`422`) жодна залежність не викличеться — і заголовка не буде. Крім того, залежність закінчує роботу до того, як FastAPI збере відповідь, тож вона не знає ні статусу, ні повного часу. Для «кожен запит, завжди» потрібен middleware.

### Відкриття: middleware був з тобою з першого розділу { #reveal }

Згадай рядки, які консоль сервера друкує з [розділу 1](01_first_api.md):

```text
──► GET /notes/2
    ендпоінт get_note(note_id=2)
◄── 200 GET /notes/2 · 1.2 мс
```

Їх друкує функція `log_requests` з файлу `request_log.py`. Ти досі сприймав її як «допоміжний файл, який не треба розуміти». Тепер можна відкрити: всередині — той самий `@app.middleware("http")`, з `call_next`, ДО і ПІСЛЯ. Рядок `──►` — це ДО, рядок `◄──` — ПІСЛЯ, а примітка «FastAPI відповів сам» з'являється, коли між ними не викликалась жодна наша функція. Ти користувався middleware одинадцять розділів поспіль.

## Зміна в коді: `middleware.py` { #change }

Новий файл кроку [`mw_01_middleware`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/mw_01_middleware) — два middleware:

```python
async def add_process_time(request: Request, call_next) -> Response:
    """Заголовок X-Process-Time: скільки мілісекунд сервер обробляв запит (без мережі)."""
    log_layer("middleware add_process_time: ДО — запускаємо секундомір")
    start = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - start) * 1000
    response.headers["X-Process-Time"] = f"{ms:.1f}ms"
    log_layer(f"middleware add_process_time: ПІСЛЯ — {ms:.1f} мс, дописали X-Process-Time")
    return response


async def add_request_id(request: Request, call_next) -> Response:
    """Заголовок X-Request-ID: номер запиту, щоб знайти його в логах. Якщо клієнт надіслав свій — беремо його."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:8]
    request.state.request_id = request_id         # ендпоінт і залежності можуть прочитати request.state.request_id
    log_layer(f"middleware add_request_id: ДО — номер запиту {request_id}")
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    log_layer("middleware add_request_id: ПІСЛЯ — дописали X-Request-ID")
    return response
```

| Рядок | Навіщо |
|---|---|
| `time.perf_counter()` | годинник для вимірювання проміжків: не стрибає, коли система переводить час |
| `request.headers.get("X-Request-ID") or uuid4().hex[:8]` | якщо клієнт уже має свій номер (наприклад, Тарас генерує його в застосунку) — беремо його; ні — створюємо 8 символів |
| `response.headers[...] = ...` | дописати заголовок до вже готової відповіді — так можна лише ПІСЛЯ `call_next` |
| `log_layer(...)` | новий помічник у `request_log.py`: друкує рядок middleware, але не рахує його як «ендпоінт викликався» — тому примітка «FastAPI відповів сам» лишається чесною |

## Зміна в коді: `main.py` { #change-main }

```python
# Те саме, що декоратор @app.middleware("http") над функцією. Останній підключений — найзовнішній.
app.middleware("http")(add_process_time)     # 1-й: найближчий до ендпоінта
app.middleware("http")(add_request_id)       # 2-й: обгортає add_process_time
log_requests(app)                            # 3-й: найзовнішній — друкує ──► і ◄── (див. request_log.py)
```

`app.middleware("http")(функція)` — це той самий декоратор `@app.middleware("http")`, лише записаний як виклик: так функції можна тримати в окремому файлі, а порядок видно в одному місці.

Зверни увагу: `log_requests(app)` переїхав **нижче** — у попередніх кроках він стояв одразу після `FastAPI()`. Тепер він підключається останнім, щоб бути найзовнішнім і друкувати `──►` до всіх інших шарів.

## Результат { #result }

```bash
fastapi dev --port 8441
```

```text
$ curl -i http://127.0.0.1:8441/notes/1
HTTP/1.1 200 OK
content-length: 70
content-type: application/json
x-process-time: 21.4ms
x-request-id: b5aad63c

{"id":1,"title":"Купити молоко","done":false,"content":""}

$ curl -i -H "X-Request-ID: taras-42" http://127.0.0.1:8441/notes/99
HTTP/1.1 404 Not Found
content-length: 52
content-type: application/json
x-process-time: 1.7ms
x-request-id: taras-42

{"detail":"Нотатку 99 не знайдено"}

$ curl -i http://127.0.0.1:8441/nope
HTTP/1.1 404 Not Found
content-length: 22
content-type: application/json
x-process-time: 0.2ms
x-request-id: b93bc931

{"detail":"Not Found"}
```

(Рядки `date` і `server` прибрано.) Заголовки є в усіх трьох відповідях — і в `200`, і в нашому `404`, і в `404`, який FastAPI дав сам. Номер `taras-42`, надісланий клієнтом, повернувся без змін.

Консоль сервера:

```text
──► GET /notes/1
  middleware add_request_id: ДО — номер запиту b5aad63c
  middleware add_process_time: ДО — запускаємо секундомір
    залежність get_session: відкрили сесію
    залежність get_note_or_404(note_id=1)
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (1,)
    ендпоінт get_note(note=Note(id=1, title='Купити молоко', done=False, content=''))
  middleware add_process_time: ПІСЛЯ — 21.4 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 200 GET /notes/1 · 22.0 мс
    залежність get_session: закриваємо сесію

──► GET /nope
  middleware add_request_id: ДО — номер запиту b93bc931
  middleware add_process_time: ДО — запускаємо секундомір
  middleware add_process_time: ПІСЛЯ — 0.2 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 404 GET /nope · 0.4 мс   ← FastAPI відповів сам, наш код не викликався
```

Цибуля видна по відступах: `request_log` (──►) → `add_request_id` ДО → `add_process_time` ДО → залежності й ендпоінт → `add_process_time` ПІСЛЯ → `add_request_id` ПІСЛЯ → `request_log` (◄──).

??? question "Подумай: `X-Process-Time` каже 21.4 мс, а рядок `◄──` — 22.0 мс. Звідки різниця?"
    `add_process_time` — найвнутрішній шар: він міряє лише те, що всередині нього (залежності, SQL, ендпоінт). `request_log` — найзовнішній: його секундомір охоплює ще й `add_request_id` і сам `add_process_time`. Різниця — час роботи самих middleware. Хочеш, щоб `X-Process-Time` охоплював усе, — підключи його останнім.

??? question "Подумай: «залежність get_session: закриваємо сесію» надрукована вже ПІСЛЯ рядка `◄──`. Чому?"
    Це звичайна залежність з `yield` ([розділ 6](06_dependencies.md)): частина після `yield` виконується, коли відповідь уже пішла клієнту. Middleware на той момент уже повернув відповідь — тому рядок нижче.

## Те саме в Django { #django-same }

Дмитро знає Django, тож відкриває [`django_mw`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/django_mw) — ті самі нотатки в пам'яті і ті самі три middleware, написані «по-джангівськи». Middleware у Django — **клас**:

```python
class ProcessTimeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        log("  middleware ProcessTimeMiddleware: ДО — запускаємо секундомір")
        start = time.perf_counter()
        response = self.get_response(request)
        ms = (time.perf_counter() - start) * 1000
        response["X-Process-Time"] = f"{ms:.1f}ms"
        log(f"  middleware ProcessTimeMiddleware: ПІСЛЯ — {ms:.1f} мс, дописали X-Process-Time")
        return response
```

| FastAPI | Django |
|---|---|
| `async def mw(request, call_next)` | клас: `__init__(self, get_response)` один раз під час старту, `__call__(self, request)` на кожен запит |
| `await call_next(request)` | `self.get_response(request)` |
| `request.state.request_id = ...` | `request.request_id = ...` (атрибут прямо на запиті) |
| `response.headers["X-Request-ID"] = ...` | `response["X-Request-ID"] = ...` |
| підключення: `app.middleware("http")(f)` / `app.add_middleware(Клас)` | список `MIDDLEWARE` у `settings.py` |
| **останній** підключений — найзовнішній | **перший** у списку — найзовнішній |

Порядок у Django записаний списком — і читається згори вниз, ззовні всередину:

```python
MIDDLEWARE = [
    "notes.middleware.RequestLogMiddleware",       # 1-й: найзовнішній — друкує ──► і ◄──
    "notes.middleware.RequestIdMiddleware",        # 2-й
    "notes.middleware.ProcessTimeMiddleware",      # 3-й: найближчий до view
    "django.middleware.common.CommonMiddleware",   # вбудований: /notes → /notes/ (APPEND_SLASH) тощо
]
```

Консоль `python manage.py runserver 8442` на ті самі запити:

```text
  middleware RequestLogMiddleware: __init__ — один раз під час старту
...
──► GET /notes/1
  middleware RequestIdMiddleware: ДО — номер запиту 18ff0678
  middleware ProcessTimeMiddleware: ДО — запускаємо секундомір
  middleware RequestLogMiddleware.process_view: далі буде view note_detail{'note_id': 1}
    view note_detail(note_id=1)
  middleware ProcessTimeMiddleware: ПІСЛЯ — 0.6 мс, дописали X-Process-Time
  middleware RequestIdMiddleware: ПІСЛЯ — дописали X-Request-ID
◄── 200 GET /notes/1 · 0.8 мс
[18/Dec/2026 04:06:16] "GET /notes/1 HTTP/1.1" 200 62

──► GET /nope
  middleware RequestIdMiddleware: ДО — номер запиту 424ccac9
  middleware ProcessTimeMiddleware: ДО — запускаємо секундомір
  middleware ProcessTimeMiddleware: ПІСЛЯ — 3.0 мс, дописали X-Process-Time
  middleware RequestIdMiddleware: ПІСЛЯ — дописали X-Request-ID
◄── 404 GET /nope · 3.1 мс
Not Found: /nope
```

Та сама цибуля. Дві відмінності, які варто запам'ятати:

1. **`process_view`.** Django має додатковий «гачок»: після всіх ДО, але перед самою view, він викликає `process_view(request, view_func, view_args, view_kwargs)` — і middleware **вже знає**, яка view обробить запит (`note_detail`, `note_id=1`). У FastAPI-middleware маршрут до `call_next` ще невідомий. Для `GET /nope` view немає — і `process_view` не викликався.
2. **Відповідь на `/nope`.** Django в режимі `DEBUG` віддає HTML-сторінку помилки:

    ```text
    $ curl -s -o /dev/null -w "%{http_code} %{size_download} байтів %{content_type}\n" http://127.0.0.1:8442/nope
    404 2560 байтів text/html; charset=utf-8
    ```

    FastAPI на той самий запит відповів JSON `{"detail":"Not Found"}` на 22 байти. Django — фреймворк для сайтів; API для нього — додаткова роль.

??? question "Подумай: у FastAPI `log_requests` підключено останнім, а в Django `RequestLogMiddleware` стоїть першим у списку. Вони роблять одне й те саме?"
    Так: обидва найзовнішні. Правило різне, суть однакова — найзовнішній шар бачить запит першим і відповідь останнім. У Django порядок читається як список «ззовні всередину», у FastAPI — як послідовність обгортань «зсередини назовні».

## Готові middleware: CORS і GZip { #builtin }

Писати все самому не треба: FastAPI (через Starlette) має готові middleware-класи. Підключаються вони `app.add_middleware(Клас, налаштування=...)`, правило порядку те саме.

### CORS: вебфронтенд Тараса { #cors }

Тарас робить ще й вебверсію застосунку. Під час розробки вона живе на `http://localhost:5173`, а API — на `http://127.0.0.1:8000`. Для браузера це **різні сайти** (інший порт — уже інше «походження», origin). І браузер не дозволить JavaScript-коду з одного сайту читати відповіді іншого, поки той явно не скаже «цьому сайту можна». Це правило — **CORS** (Cross-Origin Resource Sharing).

Для «складних» запитів — `PATCH`, `DELETE`, `POST` з JSON — браузер спершу надсилає **попередній запит** (preflight): `OPTIONS` з питанням «можна з `localhost:5173` зробити `PATCH`?». І лише після «так» — справжній запит.

У кроці [`mw_02_builtin`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/mw_02_builtin):

```python
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,                       # з яких сайтів можна
    allow_methods=["GET", "POST", "PATCH", "DELETE"],  # якими методами
    allow_headers=["Content-Type", "X-Request-ID"],    # які заголовки браузер може надіслати
    expose_headers=["X-Request-ID", "X-Process-Time"], # які заголовки відповіді JavaScript може прочитати
)
```

Браузер ми не запускаємо, але його запити можна повторити `curl`:

```text
$ curl -i -X OPTIONS http://127.0.0.1:8443/notes/1 -H "Origin: http://localhost:5173" -H "Access-Control-Request-Method: PATCH"
HTTP/1.1 200 OK
vary: Origin, Access-Control-Request-Method, Access-Control-Request-Headers, Access-Control-Request-Private-Network
access-control-allow-methods: GET, POST, PATCH, DELETE
access-control-max-age: 600
access-control-allow-headers: Accept, Accept-Language, Content-Language, Content-Type, X-Request-ID
access-control-allow-origin: http://localhost:5173
content-length: 2
content-type: text/plain; charset=utf-8

OK

$ curl -i -X OPTIONS http://127.0.0.1:8443/notes/1 -H "Origin: https://evil.example" -H "Access-Control-Request-Method: PATCH"
HTTP/1.1 400 Bad Request
...
Disallowed CORS origin

$ curl -i http://127.0.0.1:8443/notes/1 -H "Origin: http://localhost:5173"
HTTP/1.1 200 OK
x-process-time: 16.6ms
x-request-id: e7bd3908
access-control-expose-headers: X-Request-ID, X-Process-Time
access-control-allow-origin: http://localhost:5173
vary: Origin

{"id":1,"title":"Купити молоко","done":false,"content":""}
```

У консолі сервера на обидва `OPTIONS`:

```text
──► OPTIONS /notes/1
◄── 200 OPTIONS /notes/1 · 1.2 мс   ← FastAPI відповів сам, наш код не викликався

──► OPTIONS /notes/1
◄── 400 OPTIONS /notes/1 · 0.1 мс   ← FastAPI відповів сам, наш код не викликався
```

Немає навіть рядків `add_request_id`: `CORSMiddleware` стоїть **зовні** від наших middleware і на `OPTIONS` відповідає сам — далі запит не йде. Це і є «middleware може відповісти, не викликаючи `call_next`».

??? question "Подумай: `curl` з `Origin: https://evil.example` для звичайного `GET` усе одно отримає нотатку. Навіщо тоді CORS?"
    CORS захищає не сервер, а **користувача в браузері**: чужий сайт, відкритий у сусідній вкладці, не зможе прочитати відповідь нашого API від імені користувача. `curl`, Postman, мобільний застосунок Тараса правила CORS не перевіряють — для них це просто заголовки. Від небажаних клієнтів захищають автентифікація і rate limit ([розділ 14](14_rate_limit.md)), а не CORS. Детально — [CORS: попередній запит](../06_middleware_cache_jobs/cors.md#preflight).

### GZip: стиснення великих відповідей { #gzip }

`GZipMiddleware` стискає відповідь, якщо клієнт надіслав `Accept-Encoding: gzip` і відповідь більша за `minimum_size`. Дмитро створює нотатку з довгим `content` (900 символів) і порівнює:

```text
$ curl -s -o /dev/null -D - http://127.0.0.1:8443/notes -H "Accept-Encoding: gzip" -w "%{size_download} байтів передано\n"
HTTP/1.1 200 OK
content-length: 187
content-type: application/json
vary: Accept-Encoding, Origin
content-encoding: gzip
x-process-time: 6.5ms
x-request-id: d3c42a80

187 байтів передано
$ curl -s -o /dev/null -w "%{size_download} байтів без стиснення\n" http://127.0.0.1:8443/notes
1920 байтів без стиснення
$ curl -s -o /dev/null -D - http://127.0.0.1:8443/health -H "Accept-Encoding: gzip"
HTTP/1.1 200 OK
content-length: 15
content-type: application/json
x-process-time: 10.8ms
x-request-id: e107b9d8
vary: Origin
```

1920 байтів → 187: повторюваний текст стискається вдесятеро. А `{"status":"ok"}` (15 байтів) не стиснутий: стискати дрібниці — марно витрачати процесор.

### Пастка: GZip і порядок { #gzip-order }

Спершу Дмитро поставив GZip так само, як CORS, — зовні від своїх middleware. І тест упав: `/health` теж приходив стиснутим. Ось пастка в мінімальному вигляді: застосунок з одним ендпоінтом `/health` і одним «прозорим» middleware `@app.middleware("http")`, а GZip — то зовні, то всередині (офіційний приклад GZip — [GZipMiddleware](https://fastapi.tiangolo.com/uk/advanced/middleware/#gzipmiddleware)):

```python
async def passthrough(request, call_next):
    return await call_next(request)

if gzip_outside:                       # GZip підключено ОСТАННІМ — він зовні
    app.middleware("http")(passthrough)
    app.add_middleware(GZipMiddleware, minimum_size=500)
else:                                  # GZip підключено ПЕРШИМ — він найближче до ендпоінта
    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.middleware("http")(passthrough)
```

```text
GZip зовні     → content-encoding: gzip, content-length: None
GZip всередині → content-encoding: None, content-length: 15
```

Middleware з `@app.middleware("http")` передає тіло відповіді далі **потоком**, без заголовка `Content-Length`. GZip, що стоїть зовні, не знає розміру — і на всяк випадок стискає все. GZip, що стоїть всередині, бачить готову відповідь ендпоінта з `Content-Length: 15` і чесно її пропускає.

Тому в `mw_02_builtin` GZip підключено **першим**:

```python
app.add_middleware(GZipMiddleware, minimum_size=500)   # найближчий до ендпоінта: бачить готову відповідь і її розмір
app.middleware("http")(add_process_time)
app.middleware("http")(add_request_id)
app.add_middleware(CORSMiddleware, ...)                # зовні: на OPTIONS відповідає сам
log_requests(app)                                      # найзовнішній
```

```text
запит ──► request_log ──► CORS ──► add_request_id ──► add_process_time ──► GZip ──► ендпоінт
```

Помилку видно лише в заголовках відповіді — тіло клієнт розпаковує сам, і JSON виглядає правильно. Тест `test_gzip_only_big_responses` перевіряє саме заголовок.

## Що в Django «з коробки» { #django-default }

Новий Django-проєкт (`startproject`) уже має сім middleware у `settings.MIDDLEWARE`. Новий FastAPI-застосунок — жодного: підключаєш лише те, що потрібно.

| Django (`settings.MIDDLEWARE` нового проєкту) | Що робить | У FastAPI |
|---|---|---|
| `SecurityMiddleware` | безпечні заголовки, перенаправлення на HTTPS | частково: `HTTPSRedirectMiddleware`, `TrustedHostMiddleware`; заголовки — свій middleware |
| `SessionMiddleware` | сесія в cookie | `starlette.middleware.sessions.SessionMiddleware` (потрібен пакет `itsdangerous`); для API частіше токени |
| `CommonMiddleware` | `APPEND_SLASH`: `/notes` → `/notes/` | роутер сам: `GET /notes/` → `307` на `/notes` |
| `CsrfViewMiddleware` | захист форм від CSRF | немає: API з токеном у заголовку CSRF не потребує |
| `AuthenticationMiddleware` | `request.user` для кожного запиту | залежність `get_current_user` на потрібних ендпоінтах ([Частина VIII](../08_security/README.md)) |
| `MessageMiddleware` | «flash»-повідомлення для шаблонів | немає: шаблонів немає |
| `XFrameOptionsMiddleware` | заголовок `X-Frame-Options` | свій middleware на 3 рядки |
| — (окремий пакет [`django-cors-headers`](https://pypi.org/project/django-cors-headers/)) | CORS | `CORSMiddleware` — вбудований |
| `django.middleware.gzip.GZipMiddleware` (не в списку за замовчуванням) | стиснення | `GZipMiddleware` — вбудований |

Повний перелік і рекомендований порядок у Django — [Middleware ordering](https://docs.djangoproject.com/en/5.2/ref/middleware/#middleware-ordering).

## Middleware чи залежність? { #middleware-vs-dependency }

Обидва — «код, що виконується біля ендпоінта». Ось як обирати:

| Питання | Middleware | Залежність (`Depends`) |
|---|---|---|
| для яких запитів? | **для всіх**, навіть `404` і `422` від FastAPI, навіть `/docs` | лише для ендпоінтів, де її підключили |
| знає маршрут і параметри? | ні (до `call_next`) | так: `note_id`, тіло, модель |
| бачить готову відповідь? | так: статус, заголовки, час | ні (лише через `Response`-параметр — дописати заголовок) |
| може використати інші залежності (сесія, Redis)? | ні | так |
| видно в `/docs`? | ні | так: параметри, відповіді |
| типові задачі | журнал, номер запиту, час, CORS, стиснення | знайти нотатку, сесія бази, користувач, права, rate limit на запис |

Правило з однієї фрази: **якщо це про HTTP взагалі — middleware; якщо про конкретні ендпоінти і їхні дані — залежність.** Детальніше — [Middleware чи `Depends`](../06_middleware_cache_jobs/middleware.md#middleware-vs-depends).

## Правило { #rule }

- Middleware — `async def mw(request, call_next)`: ДО → `await call_next(request)` → ПІСЛЯ → `return response`.
- Останній підключений у FastAPI (перший у списку Django) — найзовнішній.
- Middleware бачить кожен запит, навіть ті, на які FastAPI відповів сам; маршрут до `call_next` ще невідомий.
- Готові middleware підключаються `app.add_middleware(Клас, ...)`; CORS — зовні, GZip — найближче до ендпоінта.
- Усе, що стосується конкретних ендпоінтів і їхніх даних, — залежність, а не middleware.

## Як це в Django { #django }

| Що | Django | FastAPI |
|---|---|---|
| форма middleware | клас: `__init__(get_response)`, `__call__(request)` | функція `async def mw(request, call_next)` або клас ASGI |
| де підключити | `settings.MIDDLEWARE` | `app.middleware("http")`, `app.add_middleware(...)` |
| порядок | перший у списку — зовні | останній підключений — зовні |
| «яка view буде» | `process_view` | у middleware — ні; є в залежностях і після `call_next` (`request.scope["route"]`) |
| обробка винятків | `process_exception` | `app.exception_handler(...)` |
| готові middleware за замовчуванням | 7 у новому проєкті | 0 |
| CORS | пакет `django-cors-headers` | `CORSMiddleware` вбудований |

Як влаштований життєвий цикл запиту в Django — у Django-книзі: [Життєвий цикл запиту](https://nikoriak.dev/notes_chat_app/02_django_core/request_lifecycle/). Офіційно: [Django middleware](https://docs.djangoproject.com/en/5.2/topics/http/middleware/), [свій middleware](https://docs.djangoproject.com/en/5.2/topics/http/middleware/#writing-your-own-middleware), [`process_view`](https://docs.djangoproject.com/en/5.2/topics/http/middleware/#process-view).

## Порівняння з попереднім кроком { #diff }

```bash
git diff --no-index --stat examples/notes_api/db_04_alembic/notes_app examples/notes_api/mw_01_middleware/notes_app
```

```text
 .../notes_app/db.py                                |  2 +-
 .../notes_app/main.py                              | 38 ++++++++++------
 .../mw_01_middleware/notes_app/middleware.py       | 53 ++++++++++++++++++++++
 .../notes_app/request_log.py                       | 12 ++++-
 4 files changed, 88 insertions(+), 17 deletions(-)
```

```bash
git diff --no-index --stat examples/notes_api/mw_01_middleware/notes_app examples/notes_api/mw_02_builtin/notes_app
```

```text
 .../notes_app/main.py                              | 51 +++++++++++++++-------
 1 file changed, 35 insertions(+), 16 deletions(-)
```

| Файл | Зміна |
|---|---|
| `middleware.py` | **новий** (`mw_01`): `add_process_time`, `add_request_id` |
| `main.py` | підключення middleware; `log_requests` — останнім; у `mw_02` — `CORSMiddleware`, `GZipMiddleware` |
| `request_log.py` | + `log_layer` |
| `db.py` | лише текст підказки про `alembic upgrade head` |
| `routers/notes.py`, `storage.py`, `schemas.py` | **без змін** |

## Що спробувати { #try }

1. Поміняй місцями два рядки `app.middleware("http")(...)` у `mw_01` і подивись, як змінився порядок у консолі.
2. Підключи `add_process_time` **останнім** — і порівняй `X-Process-Time` з часом у рядку `◄──`.
3. У `add_request_id` прибери `return response`. Що відповість сервер? (Підказка: middleware мусить повернути відповідь.)
4. У `mw_02` задай `CORS_ORIGINS=http://localhost:3000` і повтори `OPTIONS` з `Origin: http://localhost:5173`.
5. Переставь `GZipMiddleware` нижче `add_request_id` і запусти `pytest -q`. Який тест упаде і чому?
6. Запусти `django_mw` (`python manage.py runserver 8001`) і порівняй консолі на однакових запитах.

## Перевір себе { #questions }

??? question "Що таке `call_next` і що станеться, якщо його не викликати?"
    `call_next(request)` передає запит наступному шару цибулі — аж до ендпоінта — і повертає відповідь. Не викликати його можна навмисно: тоді middleware сам повертає відповідь, а ендпоінт не викличеться (так `CORSMiddleware` відповідає на `OPTIONS`).

??? question "Три middleware підключено в порядку A, B, C. Хто бачить запит першим у FastAPI? А в Django, якщо `MIDDLEWARE = [A, B, C]`?"
    У FastAPI — C (останній підключений — найзовнішній). У Django — A (перший у списку — найзовнішній).

??? question "Чому `X-Request-ID` є навіть у відповіді `404 Not Found` на `/nope`?"
    Middleware обгортає весь застосунок, зокрема пошук маршруту. FastAPI шукає маршрут усередині `call_next`, не знаходить і повертає `404` — а middleware ПІСЛЯ все одно дописує заголовок.

??? question "Що є в Django-middleware і чого немає в FastAPI-middleware?"
    `process_view` — виклик після всіх ДО, коли вже відомо, яка view і з якими аргументами обробить запит. У FastAPI маршрут знаходять усередині `call_next`; знання про ендпоінт і його параметри — у залежностях.

??? question "Чому `GZipMiddleware` у цьому проєкті підключено першим, а `CORSMiddleware` — пізніше?"
    GZip має бачити готову відповідь ендпоінта з `Content-Length`, щоб не стискати дрібні відповіді; middleware з `@app.middleware("http")` передають тіло потоком без цього заголовка. CORS — навпаки, зовні: на попередній запит `OPTIONS` він відповідає сам, і йому не треба проходити крізь наші шари.

## Що далі { #next }

**Точка росту.** Тепер Тарас бачить у кожній відповіді `X-Process-Time`. І бачить, що перший `GET /notes` триває 20 мс, а наступні — по 2–6 мс, хоча нотатки ніхто не змінював. Кожен раз сервер ходить у базу по той самий список. У [розділі 13](13_cache.md) список ляже в Redis — і повторний запит обійдеться без SQL.

Документація: [Middleware](https://fastapi.tiangolo.com/uk/tutorial/middleware/), [порядок кількох middleware](https://fastapi.tiangolo.com/uk/tutorial/middleware/#multiple-middleware-execution-order), [CORS](https://fastapi.tiangolo.com/uk/tutorial/cors/), [вбудовані middleware](https://fastapi.tiangolo.com/uk/advanced/middleware/), [CORS у MDN](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS).

---
title: "FastAPI lifespan і Depends з yield: коли що закривається"
description: "Коли виконується код після yield у Depends, як тримати ресурси в lifespan на весь час роботи сервера і як обмежити одночасні запити через max_concurrency."
---

# FastAPI lifespan і Depends з yield: коли що закривається

**Коротко.** Код після `yield` у залежності за замовчуванням виконується вже **після** відповіді клієнту, тож `commit()` там може не вдатися, коли клієнт уже побачив успіх. Ресурси на весь час роботи сервера створюй у `lifespan`, а кількість одночасних викликів залежності обмежуй через `max_concurrency`.

> **Що ти винесеш з цього розділу.** У [попередньому розділі](dependencies.md) залежність жила один запит: відкрили з'єднання — віддали — закрили. Тут три складніші питання, які виникають, щойно застосунок іде в роботу. **Коли саме** виконується прибирання після `yield` — до відповіді чи після? Як тримати ресурс **на весь час роботи сервера** (пул з'єднань, HTTP-клієнт)? І як не дати п'ятдесятьом запитам одночасно розібрати п'ять з'єднань з базою? Код: [`examples/fastapi_limits/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/fastapi_limits).

## Історія: `201`, а нотатки в базі немає { #story }

У нотатках кожен метод сховища сам робить `commit()`: створив — зберіг, змінив — зберіг ([розділ 10](../notes_tutorial/10_orm.md)). Дмитрові набридає повтор, і він пробує перенести `commit()` в одне місце: у залежність `get_session`, після `yield`. Спрацював ендпоінт — залежність зберегла все разом.

Олена записує на телефоні нову нотатку. Сервер відповідає `201 Created`, екран радісно показує «Збережено». А через хвилину нотатки в списку немає.

У журналі сервера — помилка `COMMIT`, яка сталася вже **після** відповіді. Код після `yield` написано як у [попередньому розділі](dependencies.md#yield). Код правильний, а результат — ні.

??? question "Подумай: що, якщо код після `yield` виконується вже після того, як клієнт отримав відповідь?"
    Тоді клієнт дізнається про успіх раніше, ніж він стався. Якщо `COMMIT` впаде, відповідь `201` уже пішла, і виправити її неможливо. Саме так і є за замовчуванням — дивись нижче, з вимірами. Усе в цьому розділі — про те, **коли** живе залежність і **скільки** її копій працює одночасно.

## Коли саме виконується код після `yield` { #yield-timing }

Код після `yield` виконується після ендпоінта. Але **до чи після того, як клієнт отримав відповідь?** З FastAPI 0.118 — **після**, якщо не сказати інакше. Перевірка на справжньому сервері (uvicorn), де прибирання триває 1,5 с:

```python
def slow_cleanup():
    yield "res"
    time.sleep(1.5)


@app.get("/slow")
def slow(r: Annotated[str, Depends(slow_cleanup)]) -> dict: ...


@app.get("/slow-fn")
def slow_fn(r: Annotated[str, Depends(slow_cleanup, scope="function")]) -> dict: ...
```

```text
$ curl -w "перший байт %{time_starttransfer}s" localhost:8000/slow
slow:    перший байт 0.009s
slow-fn: перший байт 1.639s
```

| `scope` | Прибирання | Для чого |
|---|---|---|
| `"request"` (за замовчуванням) | після відправлення відповіді | закрити файл, повернути з'єднання в пул: клієнт не чекає |
| `"function"` (FastAPI ≥ 0.121) | після ендпоінта, **до** відповіді | `COMMIT`: клієнт має дізнатися, якщо він не вдався |
| `"lifespan"` (FastAPI ≥ 0.166) | при зупинці застосунку; до `yield` — один раз при старті | пул, HTTP-клієнт, модель ML — [нижче](#lifespan-deps) |

Для бази це принципово. У спробі Дмитра `get_session` робить `commit()` після `yield`. Зі `scope="request"` Олена отримала `201 Created`, а `COMMIT` упав уже потім, і нотатки в базі немає. Ліки — одне слово в підключенні:

```python
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
```

Тепер `COMMIT` виконується до відповіді, і якщо він упаде, Олена побачить помилку, а не «Збережено». Інший спосіб — той, що був спочатку і лишився в маршруті нотаток: `commit()` у сховищі, тобто ще під час роботи ендпоінта; тоді після `yield` лишається тільки закрити сесію, і `scope` за замовчуванням безпечний.

## `lifespan`: ресурси на весь час роботи сервера { #lifespan }

Залежність живе один запит. Те, що має жити довше (пул з'єднань, HTTP-клієнт, сховище), створюють у `lifespan`, а залежність лише віддає це з `app.state`:

```python
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.storage = NoteStorage()    # один раз при старті
    yield                                # сервер працює
    app.state.storage.clear()            # один раз при зупинці


app = FastAPI(lifespan=lifespan)


def get_storage(request: Request) -> NoteStorage:
    return request.app.state.storage
```

`NoteStorage` тут — сховище нотаток у пам'яті, як у [розділі 7 нотаток](../notes_tutorial/07_project.md) (метод `clear` — «забути все»). Якби воно створювалося в звичайній залежності, кожен запит отримував би нове, порожнє сховище, і щойно створена нотатка зникала б.

| | `lifespan` | залежність з `yield` |
|---|---|---|
| скільки разів | один на весь час роботи сервера | на кожен запит |
| що там створюють | пул з'єднань, клієнт Redis, HTTP-сесію, модель ML | сесію бази з пулу, транзакцію |
| прибирання | при зупинці сервера | після ендпоінта: після відповіді (`scope="request"`) або до неї (`scope="function"`) |

`@app.on_event("startup")` / `"shutdown"` — старий спосіб, у FastAPI він застарів. `lifespan` тримає старт і зупинку в одній функції, тож ресурс і його закриття видно поруч.

У тестах `lifespan` запускається лише з `with TestClient(app) as c:`.

### Lifespan-залежності: `Depends(scope="lifespan")` { #lifespan-deps }

З FastAPI 0.166 той самий ресурс можна оголосити як **залежність, що живе весь час роботи застосунку**. Документація FastAPI тепер радить саме її, а функцію `lifespan` — для готових обробників зі сторонніх бібліотек ([Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/lifespan/)):

- `Depends(f, scope="lifespan")` — FastAPI викликає `f` **один раз при старті**, а значення отримують усі запити;
- якщо `f` має `yield`, код після нього виконується **при зупинці**;
- lifespan-залежність може залежати від інших lifespan-залежностей (налаштування → пул), але не від запиту;
- `FastAPI(dependencies=[Depends(f, scope="lifespan")])` — виконати `f` при старті, навіть якщо значення не потрібне жодному ендпоінту (створити таблиці, прогріти кеш).

**Задача.** Пул з'єднань один на застосунок, а кожен запит бере з нього свою сесію. Код — [`examples/fastapi_limits/lifespan_deps_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_limits/lifespan_deps_demo.py):

```python
def database_url() -> str:
    return "postgresql://db/notes"


def get_pool(url: Annotated[str, Depends(database_url, scope="lifespan")]) -> Iterator[Pool]:
    pool = Pool(url)            # до yield — при старті застосунку
    yield pool
    pool.close()                # після yield — при зупинці


PoolDep = Annotated[Pool, Depends(get_pool, scope="lifespan")]


def get_session(pool: PoolDep) -> Iterator[str]:      # звичайна залежність: на кожен запит
    yield pool.session()


SessionDep = Annotated[str, Depends(get_session)]


def create_tables(pool: PoolDep) -> None: ...


app = FastAPI(dependencies=[Depends(create_tables, scope="lifespan")])


@app.get("/notes")
def list_notes(session: SessionDep, pool: PoolDep) -> dict[str, str | int]: ...
```

```text
1) Старт застосунку: with TestClient(app) запускає lifespan
  [lifespan] database_url()
  [pool] відкрито пул до postgresql://db/notes
  [lifespan] create_tables() через пул postgresql://db/notes
   — старт завершено, далі три запити
  [request] видано сесія №1
  [request] видано сесія №2
  [request] видано сесія №3
   {'session': 'сесія №1', 'pool_id': 7872}
   {'session': 'сесія №2', 'pool_id': 7872}
   {'session': 'сесія №3', 'pool_id': 7872}
   той самий пул у всіх запитах: True
  [pool] пул закрито, видано сесій: 3
   — вийшли з with: зупинка
```

Порядок старту — від залежності до залежного: спершу `database_url`, потім пул, потім `create_tables`. Порівняно з `app.state`:

| | `lifespan` + `app.state` | `Depends(scope="lifespan")` |
|---|---|---|
| де створюється ресурс | у функції `lifespan` | у самій залежності, поруч з тим, хто її використовує |
| як отримати в ендпоінті | `request.app.state.pool` — без типу для mypy | `pool: PoolDep` — з типом |
| підміна в тестах | `app.state.pool = fake` або monkeypatch | `app.dependency_overrides[get_pool]` |
| з якої версії FastAPI | будь-якої | 0.166 |

**Тести.** Lifespan-залежності FastAPI шукає **при старті**, тому підміну ставлять **до** `with TestClient(app)` ([Testing Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/testing-lifespan/)):

```python
app.dependency_overrides[get_pool] = lambda: FakePool("memory://")
try:
    with TestClient(app) as client:
        print(client.get("/notes").json()["session"])
finally:
    app.dependency_overrides.clear()
```

```text
  [pool] відкрито пул до memory://
  [lifespan] create_tables() через пул memory://
  [request] видано фейкова сесія
   фейкова сесія
```

**Помилка, яку FastAPI ловить одразу.** Lifespan-залежність створюється до першого запиту, тож запиту в неї немає. Спроба отримати `Request` падає ще при оголошенні маршруту, а не на першому запиті:

```text
DependencyScopeError: Lifespan dependency "request_path" requires "request" to be a dependency with scope="lifespan".
```

Ще дві межі з документації:

- маршрути з `include_router()` належать головному застосунку: lifespan-залежність ініціалізується при його старті, навіть якщо її використовує лише один маршрут роутера. **Змонтований** підзастосунок (`app.mount`) має власний lifespan, і старт головного його не запускає;
- кожен робочий процес (`uvicorn --workers 4`) має свій екземпляр ресурсу.

У нотатках Дмитро користується саме цим способом: сховище в пам'яті, а потім `engine` бази — lifespan-залежності `Depends(get_storage, scope="lifespan")` ([розділ 7](../notes_tutorial/07_project.md)) і `Depends(get_engine, scope="lifespan")` ([розділ 10](../notes_tutorial/10_orm.md)). Функція `lifespan` потрібна тоді, коли ресурс беруть не лише ендпоінти, а й middleware чи фонові задачі: до них `Depends` не дістає.

## Ліміт одночасності: `max_concurrency` { #max-concurrency }

**Задача.** У пулі бази 5 з'єднань, а одночасних запитів — 50. Без обмеження 50 сесій одночасно чекатимуть з'єднання з пулу, і частина впаде з тайм-аутом пулу. З FastAPI 0.163 залежність можна обмежити: `Depends(get_session, max_concurrency=5)` — не більше п'яти одночасних викликів, решта **чекає**, не займаючи потік ([Limit dependency concurrency](https://fastapi.tiangolo.com/advanced/advanced-dependencies/#limit-dependency-concurrency)).

Код — [`examples/fastapi_limits/concurrency_limit_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_limits/concurrency_limit_demo.py). «Сесія» триває 0,2 с, приходить 6 одночасних запитів:

```python
LimitedSession = Annotated[str, Depends(get_session, max_concurrency=2)]   # ОДИН об'єкт Depends — один ліміт


@app.get("/a")
async def route_a(session: LimitedSession) -> str: ...


@app.get("/b")
async def route_b(session: LimitedSession) -> str: ...


@app.get("/c")
async def route_c(session: Annotated[str, Depends(get_session, max_concurrency=2)]) -> str: ...   # власний ліміт
```

```text
Без ліміту:
  6 запитів ['/no-limit']: коди {200}, одночасно сесій ≤ 6, 0.2 с
max_concurrency=2, один SessionDep на /a і /b — ліміт спільний:
  6 запитів ['/a', '/b']: коди {200}, одночасно сесій ≤ 2, 0.6 с
/a через SessionDep і /c з власним Depends(..., max_concurrency=2) — ліміти окремі:
  6 запитів ['/a', '/c']: коди {200}, одночасно сесій ≤ 4, 0.4 с
```

Що видно:

- **Запити не відхиляються**, вони чекають: усі шість — `200`, але з лімітом 2 вони йдуть трьома хвилями (0,6 с замість 0,2). Це не rate limit і не `429`.
- **Ліміт належить об'єкту `Depends`, а не функції.** `/a` і `/b` через один `LimitedSession` ділять два місця. `/c` пише новий `Depends(get_session, max_concurrency=2)` — і має власні два місця, хоч функція та сама: разом 4.
- **Залежність з `yield` займає місце, доки не виконано код після `yield`.** А коли це відбувається, визначає `scope`: `"request"` — після відправлення відповіді, `"function"` — до неї. Для `scope="lifespan"` ліміт не має сенсу: значення створюється один раз. Обмежувати треба залежність, що видає сесію на запит, а не пул.

Межі, про які попереджає документація:

- ліміт **окремий для кожного процесу й циклу подій**: `--workers 2` з `max_concurrency=5` — до 10 сесій разом. Розміру пулу бази FastAPI не знає: ліміт підбирай під кількість з'єднань і залиш запас для інших частин застосунку;
- **взаємне блокування:** `Depends(get_session, max_concurrency=1, use_cache=False)` двічі в одному запиті — другий виклик чекає, поки закриється перший, а перший закриється лише наприкінці запиту. Якщо запиту потрібні кілька обмежених ресурсів, бери їх завжди в одному порядку.

## Далі, у новинах { #news-hub }

У новинному агрегаторі `commit()` від початку стоїть у залежності, саме так, як хотів зробити Дмитро в нотатках: `get_db` робить його після `yield`. Тому з [кроку 3](../tutorials/03_sqlalchemy_alembic/index.md) сесію підключено як `Depends(get_db, scope="function")`, а тест `test_failed_commit_is_500_not_200` перевіряє, що впалий `COMMIT` дає клієнту `500`.

News Hub уживає обидва способи, і в кожного своя причина. Сховище в кроці 1 потрібне лише ендпоінтам, тому воно — lifespan-залежність `Depends(get_store, scope="lifespan")`. Клієнт Redis з кроку 4 і клієнт LLM з кроку 7 потрібні ще й middleware та фоновим задачам, до яких `Depends` не дістає. Тому їх створює функція `lifespan` і кладе в `app.state`, а ендпоінти отримують їх через звичайні залежності (`get_redis`, `get_llm_client`). Функція `lifespan` + `app.state` лишається підтримуваним способом, і він працює в будь-якій версії FastAPI.

| Що | Де |
|---|---|
| `SessionDep` → `get_db` з `yield`, `scope="function"`: `COMMIT` до відповіді | [крок 3](../tutorials/03_sqlalchemy_alembic/session_per_request.md) |
| `StoreDep = Annotated[NewsStore, Depends(get_store, scope="lifespan")]`: сховище на весь час роботи | [крок 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md) |
| `lifespan` + `app.state`: клієнт Redis (потрібен і middleware), клієнт LLM (потрібен і фоновому збирачу) | [крок 4](../tutorials/04_middleware_redis/cache.md), [крок 7](../tutorials/07_llm_api/index.md) |
| тест `test_failed_commit_is_500_not_200` | [крок 3](../tutorials/03_sqlalchemy_alembic/session_per_request.md) |

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `commit()` після `yield` без `scope="function"` | клієнт отримує `201`, а `COMMIT` падає вже після відповіді | `Depends(get_session, scope="function")` |
| ресурс на весь сервер у залежності на запит | новий пул з'єднань на кожен запит | пул — у `lifespan` або `Depends(..., scope="lifespan")`, з'єднання з пулу — у залежності на запит |
| `dependency_overrides` для lifespan-залежності після входу в `with TestClient(app)` | підміна не діє: lifespan-залежності вже створено при старті | ставити підміну до `with` |
| новий `Depends(get_session, max_concurrency=5)` у кожному маршруті | у кожного маршруту свої 5 місць, разом — більше, ніж з'єднань у пулі | один alias `SessionDep = Annotated[..., Depends(..., max_concurrency=5)]` на всі маршрути |
| `@app.on_event("startup")` | застарілий спосіб, `DeprecationWarning` | `lifespan` або `Depends(..., scope="lifespan")` |
| `TestClient(app)` без `with` | застосунок не стартує: для lifespan-залежності — `DependencyScopeError: Lifespan dependency ... was not initialized`, для `app.state` — `AttributeError: 'State' object has no attribute ...` | `with TestClient(app) as client:` |

## Перевір себе { #questions }

1. Коли виконується код після `yield` у залежності за замовчуванням? А зі `scope="function"`? А після `yield` у `lifespan`?
2. Дмитро переніс `commit()` у `get_session`, після `yield`. Чому тепер потрібен `scope="function"`?
3. Чим `lifespan` + `app.state` відрізняється від `Depends(..., scope="lifespan")`?
4. Чому `max_concurrency` не відхиляє зайві запити, а змушує їх чекати? Чим це відрізняється від rate limit?
5. Два маршрути мають ділити один ліміт на 5 сесій. Як це записати?

??? success "Відповіді"

    1. За замовчуванням (`scope="request"`) — після відправлення відповіді; зі `scope="function"` — після ендпоінта, але до відповіді. У `lifespan` — при зупинці сервера.
    2. `COMMIT` після `yield` має статися до відповіді: якщо він впаде, клієнт мусить отримати `500`, а не `201`.
    3. Перший — ресурс створюється у функції `lifespan` і береться з `request.app.state` без типу. Другий — ресурс оголошено залежністю поруч з тими, хто її використовує, з типом для mypy і з підміною через `dependency_overrides`.
    4. `max_concurrency` захищає ресурс (з'єднання з пулу): запит отримає його трохи пізніше. Rate limit захищає сервер від клієнта і відповідає `429` — [Rate limit](../06_middleware_cache_jobs/rate_limiting.md).
    5. Один alias, наприклад `SessionDep = Annotated[str, Depends(get_session, max_concurrency=5)]`, у параметрах обох маршрутів.

## Що далі { #next }

[Структура проєкту FastAPI: APIRouter, папки і модулі](routers.md) — коли ендпоінтів стає забагато для одного файлу.

**Джерела:** FastAPI — [Dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/), [Lifespan Events](https://fastapi.tiangolo.com/advanced/events/), [Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/lifespan/), [Testing Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/testing-lifespan/), [Advanced Dependencies: max_concurrency](https://fastapi.tiangolo.com/advanced/advanced-dependencies/#limit-dependency-concurrency).

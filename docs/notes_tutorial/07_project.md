---
title: "Як розбити main.py на файли у FastAPI: приклад проєкту"
description: "Як перетворити один main.py на проєкт FastAPI: окремі файли для роутера, моделей, сховища й залежностей, APIRouter з prefix та один об'єкт на весь сервер."
---

# Як розбити main.py на файли у FastAPI: приклад проєкту { #project }

**Коротко.** Розклади `main.py` за ролями: `main.py` створює застосунок, роутер тримає ендпоінти, `schemas.py` – моделі, сховище працює з даними, а залежності все з'єднують. Ендпоінти збирає `APIRouter(prefix="/notes")`, який підключають через `include_router`.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 7 з 24 · [← 6. Depends: спільна перевірка](06_dependencies.md) · [7+. uv і pyproject.toml →](07b_uv_project.md)
> Код: [`examples/notes_api/api_12_project`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_12_project) — [`notes_app/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_12_project/notes_app), [тести](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_12_project/tests/test_main.py).
> Теорія: [Роутери](../03_fastapi_core/routers.md), [Lifespan-залежності](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps), [Модель відповіді](../03_fastapi_core/responses_and_errors.md#response-model).

> **Що ти винесеш з цього розділу.** Ти розкладеш один великий `main.py` на пакет `notes_app`, де кожен файл відповідає за одне: застосунок, ендпоінти, моделі, сховище, залежності. Ти навчишся групувати ендпоінти в `APIRouter(prefix="/notes", tags=["notes"])`, створювати сховище **один раз на весь час роботи сервера** через `Depends(get_storage, scope="lifespan")` і писати тип відповіді просто в анотації функції: `def get_note(...) -> Note`. А наприкінці побачиш, чому цього ще мало.

## Де ми зараз { #where }

Після [розділу 6](06_dependencies.md) у Дмитра:

- правила для даних (`Field`, `Query`) і документація `/docs`;
- залежність `get_note_or_404` і модель параметрів `Pagination`;
- ланцюжок «ендпоінт ← нотатка ← сховище» з `yield`;
- підміна сховища в тестах через `dependency_overrides`.

І все це — в одному файлі `main.py`.

## Історія: файл, у якому всього потроху { #story }

Тарас просить: «Можна мені доступ до репозиторію? Хочу подивитись, які поля в нотатки, щоб не питати тебе щоразу». Дмитро відкриває `main.py` і бачить його очима Тараса: імпорти, журнал запитів, словник `NOTES`, чотири моделі, сховище, дві залежності, сім ендпоінтів. Щоб знайти модель `Note`, треба прогорнути половину файлу.

А ще Дмитро згадує журнал кроку 11: «get_storage: відкрили» і «закрили» — на **кожен** запит. Для словника це дрібниця. Але сховище одне на весь сервер — навіщо його «відкривати» щоразу?

??? question "Подумай: як у Django-проєкті Дмитра розкладено код нотаток? Які файли там є і чому?"
    У Django-застосунку `notes/` кожен файл має свою роль: `models.py` — дані, `forms.py` — правила вводу, `views.py` — обробка запитів, `urls.py` — адреси, `admin.py` — адмінка. Це **домовленість**: будь-який Django-розробник відкриває чужий проєкт і знає, де шукати.

    FastAPI такої домовленості не нав'язує — можна все тримати в одному файлі. Але це не означає, що так і треба. Структуру Дмитро вибирає сам, і найкраща структура — та, де «одна відповідальність — один файл».

## Ідея: кухня ресторану { #idea }

У маленькій кав'ярні одна людина приймає замовлення, варить каву і миє посуд. Поки людей мало — працює. У ресторані — окремі ролі: офіціант приймає замовлення, кухар готує, комірник видає продукти зі складу. А склад відкривають **один раз уранці**, а не перед кожною стравою.

??? question "Подумай: хто в цій аналогії `main.py`, хто роутер, хто сховище? І що означає «відкрити склад уранці»?"
    **`main.py`** — адміністратор зали: відкриває заклад (`app`), розставляє ролі (`include_router`). **Роутер `routers/notes.py`** — офіціант для однієї теми: приймає замовлення на `/notes`. **`storage.py`** — склад з продуктами. **`dependencies.py`** — комірник: видає зі складу те, що замовив офіціант. «**Відкрити склад уранці**» — `scope="lifespan"`: сховище створюється на старті сервера, а не на кожен запит.

## Теорія { #theory }

### Пакет `notes_app`: один файл — одна відповідальність { #layout }

```text
api_12_project/
├── pyproject.toml            ← [tool.fastapi] entrypoint = "notes_app.main:app"
├── notes_app/
│   ├── __init__.py
│   ├── main.py               ← застосунок: app, /health, include_router
│   ├── routers/
│   │   ├── __init__.py
│   │   └── notes.py          ← ендпоінти /notes: APIRouter(prefix="/notes", tags=["notes"])
│   ├── schemas.py            ← моделі: NoteCreate, NoteUpdate, Note, Pagination
│   ├── storage.py            ← зберігання: клас NoteStorage + get_storage
│   ├── dependencies.py       ← StorageDep (scope="lifespan"), get_note_or_404, NoteDep
│   └── request_log.py        ← журнал запитів у консоль
└── tests/
    └── test_main.py
```

| Файл | Відповідає на питання | Що знає |
|---|---|---|
| `main.py` | «що за застосунок і з чого складається?» | роутери |
| `routers/notes.py` | «які адреси і що вони роблять?» | залежності, моделі |
| `schemas.py` | «яким має бути вхід і вихід?» | нічого з проєкту |
| `storage.py` | «де і як лежать нотатки?» | моделі |
| `dependencies.py` | «що зробити перед ендпоінтом?» | сховище, моделі |

Хто кого імпортує — стрілки йдуть в один бік, без кіл:

```text
main.py ──► routers/notes.py ──► dependencies.py ──► storage.py
                   │                    │               │
                   └──────────────► schemas.py ◄────────┘
```

`schemas.py` нікого не імпортує з проєкту — це «словник» даних, на який спираються всі. Зверни увагу на імпорти з крапкою: `from .schemas import Note` — «з файлу `schemas.py` у цьому ж пакеті», `from ..dependencies import NoteDep` — «на рівень вище».

### `APIRouter`: міні-застосунок для однієї теми { #router }

`APIRouter` — те саме, що `FastAPI()`, але без запуску: набір ендпоінтів, який потім підключають до застосунку.

```python
router = APIRouter(prefix="/notes", tags=["notes"])

@router.get("", summary="Список нотаток")             # → GET /notes
@router.get("/{note_id}", summary="Одна нотатка")     # → GET /notes/{note_id}
```

| Параметр | Що робить | Замість чого |
|---|---|---|
| `prefix="/notes"` | додає `/notes` на початок кожного шляху | писати `/notes` у кожному декораторі |
| `tags=["notes"]` | група в `/docs` для всіх ендпоінтів роутера | `tags=["notes"]` у кожному декораторі |

У `main.py` роутер підключають одним рядком:

```python
app.include_router(notes.router)     # усі ендпоінти /notes з routers/notes.py
```

Захоче Дмитро категорії — створить `routers/categories.py` зі своїм `APIRouter(prefix="/categories")` і додасть ще один `include_router`. `notes.py` не зміниться.

### Сховище — клас, а не словник { #storage-class }

У кроках 9–11 ендпоінти самі працювали зі словником: `NOTES[note_id]`, `del NOTES[...]`, `max(NOTES) + 1`. Тепер уся робота з даними — в одному класі:

```python
class NoteStorage:
    def list(self, search="", done=None, skip=0, limit=10) -> list[Note]: ...
    def get(self, note_id: int) -> Note | None: ...
    def create(self, data: NoteCreate) -> Note: ...
    def update(self, note_id: int, changes: dict) -> Note: ...
    def delete(self, note_id: int) -> None: ...
```

Ендпоінти кличуть `storage.create(note)` і не знають, що всередині словник. Наступного разу «всередині» буде база даних, а роутер навіть не помітить.

### `scope="lifespan"`: одне сховище на весь час роботи сервера { #lifespan }

У кроці 11 `get_storage` викликалась на кожен запит: `scope="request"` — поведінка за замовчуванням. Для з'єднання з базою це правильно. Але сховище в пам'яті одне — його треба створити **один раз**:

```python
StorageDep = Annotated[NoteStorage, Depends(get_storage, scope="lifespan")]
```

| `scope` | Коли код до `yield` | Коли код після `yield` | Приклад |
|---|---|---|---|
| `"request"` (за замовчуванням) | перед кожним запитом | після відповіді на запит | з'єднання з базою, сесія |
| `"lifespan"` | один раз при старті сервера | при зупинці сервера | сховище в пам'яті, пул з'єднань, завантажена модель ML |

Сама функція `get_storage` — та сама залежність з `yield`, що й у кроці 11. Різниця — лише в `scope` там, де її підключають.

??? question "Подумай: lifespan-залежність створюється при старті сервера. А якщо сервера немає — тест з `TestClient`?"
    Тоді застосунок треба «запустити» вручну: `with TestClient(app) as c:`. Вхід у `with` — старт (виконується код до `yield`), вихід — зупинка (код після `yield`). Без `with` FastAPI не встигне створити сховище. Результат такого виклику (FastAPI 0.168):

    ```text
    DependencyScopeError Lifespan dependency <function get_storage at 0x…> was not initialized.
    Register it before startup and run the application's lifespan.
    In tests, use TestClient as a context manager.
    ```

### Тип відповіді в анотації: `-> Note` { #return-type }

У кроках 9–11 модель відповіді стояла в декораторі: `@app.get(..., response_model=Note)`. Тепер — в анотації функції:

```python
@router.get("/{note_id}", summary="Одна нотатка")
def get_note(note: NoteDep) -> Note:
    return note
```

FastAPI читає `-> Note` так само, як `response_model=Note`: перевіряє відповідь, відкидає зайві поля, показує схему в `/docs`. А редактор і `mypy` тепер теж знають, що повертає функція.

| Запис | Коли |
|---|---|
| `def f() -> Note:` | функція повертає саме те, що бачить клієнт — звичайний випадок |
| `@app.get(..., response_model=Note)` | функція повертає щось інше (наприклад, словник з внутрішнім полем `secret`, яке треба відфільтрувати) — як у [розділі 3](03_writing.md) |

## Зміна в коді { #change }

[`routers/notes.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_12_project/notes_app/routers/notes.py) — усі ендпоінти `/notes`:

```python
router = APIRouter(prefix="/notes", tags=["notes"])


@router.get("", summary="Список нотаток")
def list_notes(storage: StorageDep, page: PageParams, search: str = "", done: bool | None = None) -> list[Note]:
    """Нотатки з пошуком, фільтром і сторінкою. Залежить від: get_storage. skip/limit — модель Pagination."""
    return storage.list(search=search, done=done, skip=page.skip, limit=page.limit)


@router.get("/{note_id}", summary="Одна нотатка")
def get_note(note: NoteDep) -> Note:
    return note


@router.post("", status_code=201, summary="Створити нотатку")
def create_note(note: NoteCreate, storage: StorageDep) -> Note:
    return storage.create(note)


@router.patch("/{note_id}", summary="Змінити нотатку")
def update_note(changes: NoteUpdate, note: NoteDep, storage: StorageDep) -> Note:
    return storage.update(note.id, changes.model_dump(exclude_unset=True))


@router.delete("/{note_id}", status_code=204, summary="Видалити нотатку")
def delete_note(note: NoteDep, storage: StorageDep) -> None:
    storage.delete(note.id)
```

(у файлі ще є виклики `log_step(...)` для консолі — тут прибрані.)

[`dependencies.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_12_project/notes_app/dependencies.py):

```python
# Сховище: одне на весь час роботи сервера (scope="lifespan"), а не нове на кожен запит
StorageDep = Annotated[NoteStorage, Depends(get_storage, scope="lifespan")]


def get_note_or_404(note_id: int, storage: StorageDep) -> Note:
    """Нотатка за `note_id` зі шляху або 404. Залежить від get_storage."""
    note = storage.get(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return note


NoteDep = Annotated[Note, Depends(get_note_or_404)]
```

[`storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_12_project/notes_app/storage.py) — `get_storage` поруч зі сховищем:

```python
def get_storage() -> Iterator[NoteStorage]:
    log_step("залежність get_storage: створили сховище (старт сервера)")
    storage = NoteStorage()
    try:
        yield storage
    finally:
        log_step("залежність get_storage: закрили сховище (зупинка сервера)")
```

[`main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_12_project/notes_app/main.py) — зовсім короткий:

```python
app = FastAPI(title="Нотатки", description="...", version="1.0.0")
log_requests(app)

app.include_router(notes.router)     # усі ендпоінти /notes з routers/notes.py


@app.get("/health", tags=["system"], summary="Сервер працює")
def health() -> dict[str, str]:
    return {"status": "ok"}
```

Тепер `fastapi dev` має знати, де лежить застосунок: `notes_app/main.py`, змінна `app`. Це записано в `pyproject.toml`:

```toml
[tool.fastapi]
# `fastapi dev` / `fastapi run` беруть застосунок звідси
entrypoint = "notes_app.main:app"
```

## Результат { #result }

Запуск з папки `api_12_project`: `fastapi dev`. Справжня консоль сервера від старту до зупинки (2026-12-18):

```text
INFO:     Waiting for application startup.
    залежність get_storage: створили сховище (старт сервера)
INFO:     Application startup complete.

──► POST /notes   тіло: {"title": "Купити хліб"}
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False))
◄── 201 POST /notes · 21.7 мс

──► GET /notes?skip=1&limit=2
    ендпоінт list_notes(page=Pagination(skip=1, limit=2), search='', done=None)
◄── 200 GET /notes?skip=1&limit=2 · 6.1 мс

──► PATCH /notes/4   тіло: {"done": true}
    залежність get_note_or_404(note_id=4)
    ендпоінт update_note(changes=NoteUpdate(title=None, done=True), note=Note(id=4, title='Купити хліб', done=False))
◄── 200 PATCH /notes/4 · 6.4 мс

──► DELETE /notes/99
    залежність get_note_or_404(note_id=99)
◄── 404 DELETE /notes/99 · 5.6 мс
INFO:     Shutting down
INFO:     Waiting for application shutdown.
    залежність get_storage: закрили сховище (зупинка сервера)
INFO:     Application shutdown complete.
```

Відповіді клієнту:

```text
POST  /notes {"title":"Купити хліб"}  -> {"id":4,"title":"Купити хліб","done":false}
GET   /notes?skip=1&limit=2          -> [{"id":2,"title":"Вивчити FastAPI","done":false},{"id":3,"title":"Подзвонити мамі","done":true}]
PATCH /notes/4 {"done":true}          -> {"id":4,"title":"Купити хліб","done":true}
DELETE /notes/99                      -> 404
```

Порівняй з кроком 11:

| | Крок 11 | Крок 12 |
|---|---|---|
| «створили / відкрили» сховище | у кожному запиті | **один раз**, між `startup` і `startup complete` |
| «закрили» | після кожного запиту | **один раз**, при `Shutting down` |
| рядків `get_storage` між `──►` і `◄──` | є | немає |

`/openapi.json` (скорочено) — `prefix` і `tags` з роутера, схеми відповідей з `-> Note`:

```text
GET    /notes            ['notes']  Список нотаток     {'type': 'array', 'items': {'$ref': '#/components/schemas/Note'}, …}
POST   /notes            ['notes']  Створити нотатку
GET    /notes/{note_id}  ['notes']  Одна нотатка       {'$ref': '#/components/schemas/Note'}
PATCH  /notes/{note_id}  ['notes']  Змінити нотатку    {'$ref': '#/components/schemas/Note'}
DELETE /notes/{note_id}  ['notes']  Видалити нотатку
GET    /health           ['system'] Сервер працює      {'additionalProperties': {'type': 'string'}, 'type': 'object', …}
```

Для Тараса нічого не змінилось: ті самі адреси, ті самі відповіді. Перебудова — всередині.

Тести (`pytest -q` у папці кроку → `3 passed`) перевіряють три обіцянки кроку: повний CRUD через `with TestClient(app)`, **одне** сховище на кілька запитів (лічильник у підміненій `get_storage`) і що `prefix`, `tags` та `-> Note` потрапили в `/openapi.json`.

## Правило { #rule }

> **Один файл — одна відповідальність.** Ендпоінти теми — в `APIRouter(prefix=..., tags=...)`, моделі — в `schemas.py`, дані — в класі сховища, підключення — в `dependencies.py`, а `main.py` лише збирає застосунок. Ресурс, один на весь сервер, — `Depends(..., scope="lifespan")`; ресурс на запит — звичайна залежність з `yield`. Тип відповіді пиши в анотації `-> Note`, `response_model=` — коли функція повертає щось інше.

## Як це в Django { #django }

| Що | Django | FastAPI (`notes_app`) |
|---|---|---|
| структура | `startproject` + `startapp` створюють файли за домовленістю | структуру вибираєш сам; тут — `main`, `routers`, `schemas`, `storage`, `dependencies` |
| адреси теми | `notes/urls.py` + `include("notes.urls")` з префіксом у `path("notes/", ...)` | `APIRouter(prefix="/notes")` + `app.include_router(...)` |
| група в документації | у DRF — `ViewSet` і `router.register("notes", ...)` | `tags=["notes"]` у роутері |
| моделі даних | `models.py` — і база, і правила | `schemas.py` — лише форма вхідних/вихідних даних; база — окремо ([розділ 10](10_orm.md)) |
| доступ до даних | `Note.objects.filter(...)` — ORM вбудований | клас `NoteStorage` — пишеш сам |
| «щось один раз на старті» | `AppConfig.ready()` | `Depends(..., scope="lifespan")` |
| точка входу | `manage.py`, `settings.py`, `wsgi.py`/`asgi.py` | `pyproject.toml` → `entrypoint = "notes_app.main:app"` |

Django дає готовий каркас і домовленості, FastAPI — свободу і відповідальність за структуру. `APIRouter` — найближчий родич `urls.py` з `include()`. Як влаштований Django-проєкт — [структура проєкту](https://nikoriak.dev/notes_chat_app/02_django_core/project_structure_full/) і [маршрутизація URL](https://nikoriak.dev/notes_chat_app/02_django_core/url_routing_full/) в Django-книзі.

## Порівняння з попереднім кроком { #diff }

```bash
git diff --no-index examples/notes_api/api_11_depends_chain/main.py examples/notes_api/api_12_project/notes_app/dependencies.py
git diff --no-index examples/notes_api/api_09_validation_docs/main.py examples/notes_api/api_12_project/notes_app/routers/notes.py
```

- один `main.py` → пакет `notes_app/` з шести модулів + `pyproject.toml` з `entrypoint`;
- `@app.get("/notes/{note_id}", tags=["notes"])` → `@router.get("/{note_id}")` у `APIRouter(prefix="/notes", tags=["notes"])`;
- словник `NOTES` → клас `NoteStorage`; залежності повертають модель `Note`, а не `dict`;
- `Depends(get_storage)` → `Depends(get_storage, scope="lifespan")`;
- `response_model=Note` → `-> Note`;
- навчальний журнал `EVENTS` і `GET /events` з кроку 11 прибрано.

## Перевір себе { #check }

??? question "1. Дмитро додає роутер категорій. Які файли він змінить, а які — ні?"
    Створить `routers/categories.py` з `APIRouter(prefix="/categories", tags=["categories"])`, додасть моделі в `schemas.py` і рядок `app.include_router(categories.router)` у `main.py`. `routers/notes.py` не зміниться.

??? question "2. Що буде, якщо в `dependencies.py` прибрати `scope="lifespan"`?"
    `get_storage` стане залежністю на запит: на **кожен** запит створюватиметься новий `NoteStorage()` з трьома початковими нотатками. `POST` створить нотатку, а наступний `GET` її вже не побачить — інший запит, інше сховище.

??? question "3. У `@router.get("")` порожній шлях. Яка повна адреса?"
    `/notes`: `prefix="/notes"` + `""`. А `@router.get("/{note_id}")` → `/notes/{note_id}`.

??? question "4. `get_note` має `-> Note`, а `delete_note` — `-> None`. Що буде в `/docs` для `DELETE`?"
    Відповідь `204` без схеми тіла: `None` означає «тіла немає». Вивід `/openapi.json` вище: у `DELETE` схеми відповіді немає.

## Що далі: перезапусти сервер { #next }

**Точка росту.** Тарас пише о десятій вечора: «Я сьогодні додав у застосунку п'ять нотаток, а тепер їх немає. Нічого не робив, чесно». Дмитро дивиться в консоль: о 21:58 він зберіг файл, `fastapi dev` перезапустив сервер.

Перевіримо самі. Щойно ми створили нотатку 4 «Купити хліб» і позначили її виконаною. **А тепер перезапусти сервер** — і запитай знову:

```text
GET /notes/4 -> {"detail":"Нотатку 4 не знайдено"}
GET /notes   -> [{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false},{"id":3,"title":"Подзвонити мамі","done":true}]
```

Нотатки зникли. Лишились лише три початкові з `NoteStorage.__init__`. `scope="lifespan"` означає «одне сховище на час роботи сервера», а не «назавжди». Сервер зупинився — `NoteStorage` разом з усіма нотатками зник з пам'яті.

??? question "Подумай: що треба змінити, щоб нотатки пережили перезапуск? І чому роутер при цьому не зміниться?"
    Зберігати їх не в пам'яті процесу, а в **файлі бази даних** на диску. Змінюється лише `storage.py` (і `get_storage`): там, де був словник, буде SQL. Роутер працює з `StorageDep` і не знає, що всередині, — саме для цього Дмитро й відокремив сховище.

У Django-сайті Дмитра такого не було: там з першого дня `models.py` і база. У FastAPI базу підключають самі. У [розділі 8](08_raw_sql.md) Дмитро почне з найпростішого — SQLite і сирого SQL.

Але перед цим на нього чекає коротша історія: Тарас клонував проєкт, і в нього він не запускається. Як зробити, щоб на обох комп'ютерах було однаково, — у [розділі 7+ про `uv` і `pyproject.toml`](07b_uv_project.md).

**Офіційна документація FastAPI:**

- [Більші застосунки — кілька файлів](https://fastapi.tiangolo.com/uk/tutorial/bigger-applications/) — `APIRouter`, `prefix`, `tags`, `include_router`.
- [Модель відповіді — тип повернення](https://fastapi.tiangolo.com/uk/tutorial/response-model/) — `-> Note` і коли потрібен `response_model=`.
- [Залежності з `yield`](https://fastapi.tiangolo.com/uk/tutorial/dependencies/dependencies-with-yield/) — `scope`.
- [Події життєвого циклу](https://fastapi.tiangolo.com/uk/advanced/events/) — що відбувається при старті й зупинці.
- [FastAPI CLI](https://fastapi.tiangolo.com/uk/fastapi-cli/) — `fastapi dev` і `entrypoint` у `pyproject.toml`.

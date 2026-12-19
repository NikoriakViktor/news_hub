# dto_api — об'єкт ORM → DTO → JSON у браузері

Маленький FastAPI-проєкт: записники й нотатки в SQLite, ендпоінти віддають Pydantic DTO, а сторінка `/` показує їхній JSON деревом. Біля кожної відповіді видно, **скільки SQL-запитів** пішло в базу.

## Запуск

З папки `examples/dto_api`.

**Linux / macOS** (bash, zsh):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
fastapi dev   # entrypoint — у pyproject.toml
```

**Windows** (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
fastapi dev   # entrypoint — у pyproject.toml
```

Python 3.11+, WSL, типові помилки («running scripts is disabled», зайнятий порт, Windows блокує бібліотеку): [Запуск прикладів](../RUNNING.md).

Відкрий http://127.0.0.1:8000/. Swagger з усіма ендпоінтами й схемами DTO — http://127.0.0.1:8000/docs. Порт зайнятий? `fastapi dev --port 8031`.

Тести: `pytest -q` → `7 passed`.

## Файли

```text
dto_api/
├── pyproject.toml          [tool.fastapi] entrypoint = "dto_app.main:app"
├── requirements.txt
├── dto_app/
│   ├── database.py         engine, сесія на запит, лічильник SQL
│   ├── models.py           Notebook 1 ── N Note
│   ├── schemas.py          NoteAddDTO → NoteDTO → NoteRelDTO, NotebookDTO → NotebookRelDTO, NotebookStatsDTO
│   ├── queries.py          запити, що повертають DTO
│   ├── seed.py             таблиці й демо-дані, якщо база порожня
│   ├── main.py             ендпоінти, middleware з лічильником SQL, CORS
│   └── static/index.html   сторінка: кнопки запитів, JSON деревом або сирим, форма POST
└── tests/test_main.py      форма JSON і кількість SQL на кожен ендпоінт
```

## Запити

| Запит | DTO | Як завантажено | SQL |
|---|---|---|---|
| `GET /api/notebooks` | `list[NotebookRelDTO]` | `selectinload(Notebook.notes)` | 2 |
| `GET /api/notebooks/lazy` | те саме | нічого → N+1 | 4 (1 + 3 записники) |
| `GET /api/notes` | `list[NoteRelDTO]` | `joinedload(Note.notebook)` | 1 |
| `GET /api/notebooks/last-notes?limit=2` | `list[NotebookRelDTO]` | корельований підзапит + `contains_eager` | 1 |
| `GET /api/stats` | `list[NotebookStatsDTO]` | `count` / `sum` / `avg` з `label` | 1 |
| `POST /api/notes` | тіло `NoteAddDTO` → `NoteDTO` | `INSERT … RETURNING` | 1 |

Консоль сервера (справжній запуск):

```text
──► GET /api/notebooks  200  SQL: 2  3 мс
      SELECT notebooks.id, notebooks.title FROM notebooks ORDER BY notebooks.id
      SELECT notes.notebook_id, notes.id, notes.title, notes.done, notes.priority, notes.created_at FROM notes WHERE notes.notebook_id IN (?, ?, ?) ORDER BY…
──► GET /api/notebooks/lazy  200  SQL: 4  3 мс
      SELECT notebooks.id, notebooks.title FROM notebooks ORDER BY notebooks.id
      SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id FROM notes WHERE ? = notes.notebook_id ORDER BY notes.id
      SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id FROM notes WHERE ? = notes.notebook_id ORDER BY notes.id
      SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id FROM notes WHERE ? = notes.notebook_id ORDER BY notes.id
──► GET /api/notes  200  SQL: 1  2 мс
──► GET /api/notebooks/last-notes?limit=2  200  SQL: 1  2 мс
──► GET /api/stats  200  SQL: 1  1 мс
──► POST /api/notes  201  SQL: 1  12 мс
      INSERT INTO notes (title, done, priority, notebook_id) VALUES (?, ?, ?, ?) RETURNING id, created_at
──► POST /api/notes  422  SQL: 0  1 мс
```

Відповідь `GET /api/notebooks` (початок):

```json
[
    {
        "id": 1,
        "title": "Робота",
        "notes": [
            {"title": "Звіт", "done": false, "priority": 3, "notebook_id": 1, "id": 1, "created_at": "2026-12-19T06:50:36"},
            {"title": "Дзвінок", "done": true, "priority": 2, "notebook_id": 1, "id": 2, "created_at": "2026-12-19T06:50:36"},
            ...
```

`POST /api/notes` без `title` → `422`: `{"detail":[{"type":"missing","loc":["body","title"],"msg":"Field required","input":{"notebook_id":3}}]}`. До бази запит не дійшов (`SQL: 0`).

## Що тут зроблено інакше, ніж у типовому прикладі «сторінка `index.html` + ендпоінт без DTO»

| Типовий приклад | Тут | Чому |
|---|---|---|
| `async def` викликає синхронний ORM-код | `def` | синхронний код у `async def` блокує цикл подій, і сервер не відповідає нікому, поки йде запит до бази. `def` FastAPI запускає в пулі потоків |
| ендпоінт без типу відповіді | `-> list[NotebookRelDTO]` | FastAPI перевіряє й фільтрує відповідь, а Swagger показує схему DTO |
| сесія створюється всередині класу-обгортки над ORM | `SessionDep = Annotated[Session, Depends(get_session)]` | сесія на запит, закривається сама; в тестах базу легко підмінити |
| `index.html` відкривається як файл → потрібен `CORSMiddleware` з `allow_origins=["*"]` | сторінку віддає той самий сервер (`GET /`) | один origin — CORS не потрібен. `CORSMiddleware` лишився для випадку, коли сторінка з іншого порту чи файлу; на продакшні — конкретні домени, не `"*"` |
| JSONEditor з CDN | своя сторінка без бібліотек | працює без інтернету; дерево, сирий JSON, лічильник SQL, форма `POST` |
| `asyncio.run(main())` перед `uvicorn.run(...)` | `lifespan` + `fastapi dev` | таблиці й дані готуються при старті застосунку, а не окремим скриптом |
| після `commit()` DTO перечитує об'єкт | `sessionmaker(engine, expire_on_commit=False)` | `POST` — 1 SQL замість 2 (перевірено) |

## Готові інструменти

| Що | Для чого | Коли брати |
|---|---|---|
| **`/docs` і `/redoc`** (вже у FastAPI) | кнопка «Try it out», JSON-відповідь, схеми всіх DTO | завжди: власна сторінка потрібна лише для навчання |
| JSON-переглядач браузера | Firefox показує JSON деревом сам, у Chrome — розширення | щоб просто глянути `GET` |
| [JSONEditor](https://github.com/josdejong/jsoneditor) | дерево з пошуком і редагуванням | якщо потрібна саме сторінка-редактор |
| [SQLModel](https://sqlmodel.tiangolo.com/) | один клас = таблиця + DTO (автор FastAPI) | невеликі CRUD-проєкти, де DTO майже збігаються з таблицями |
| [SQLAdmin](https://aminalaee.github.io/sqladmin/) | адмінка для моделей SQLAlchemy, як Django admin | переглядати й правити дані без власних сторінок |
| [fastapi-pagination](https://github.com/uriyyo/fastapi-pagination) | `Page[NoteDTO]` і `paginate(session, select(...))` | коли списки довгі |
| HTTPie / Bruno / Postman | клієнт для запитів з історією | ручне тестування API |

У Django + DRF усе це «з коробки»: Browsable API показує JSON у браузері, `ModelSerializer` — це DTO, `prefetch_related` — це `selectinload`, Django admin — це SQLAdmin.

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

Тести: `pytest -q` → `11 passed`.

## Файли

```text
dto_api/
├── pyproject.toml          [tool.fastapi] entrypoint = "dto_app.main:app"
├── requirements.txt
├── dto_app/
│   ├── database.py         engine, сесія на запит, лічильник SQL, перевірка зовнішніх ключів
│   ├── models.py           Notebook 1 ── N Note
│   ├── schemas.py          NoteAddDTO → NoteDTO → NoteRelDTO, NotebookDTO → NotebookRelDTO, NotebookStatsDTO
│   ├── queries.py          запити, що повертають DTO
│   ├── seed.py             таблиці й демо-дані, якщо база порожня
│   ├── main.py             ендпоінти, middleware з лічильником SQL, CORS
│   └── static/index.html   сторінка: кнопки запитів, JSON деревом або сирим, форма POST
├── tests/test_main.py      форма JSON і кількість SQL на кожен ендпоінт
├── simple_page.html        найпростіша сторінка до цього API: відкрий з диска, зміни, додай своє
└── .fastapicloudignore     що не їде в хмару (база, тести)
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

Консоль сервера:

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

`POST /api/notes` з `notebook_id`, якого немає, → `404`: `{"detail":"Записника 99 немає"}`. Тут запит до бази дійшов (`SQL: 1`), і відмовила вже вона: зовнішній ключ. SQLite перевіряє його, лише якщо попросити, — це робить `PRAGMA foreign_keys=ON` у `database.py`. Без перевірки нотатка «без записника» збереглася б, а `GET /api/notes` після цього відповідав би `500` усім: `NoteRelDTO` вимагає записник.

## Своя проста сторінка

`/docs` — це сторінка, яку FastAPI зробив за тебе. [`simple_page.html`](simple_page.html) — найпростіша сторінка, яку можна зробити самому: 60 рядків, без бібліотек.

1. Запусти сервер: `fastapi dev`.
2. Відкрий `simple_page.html` у браузері просто з диска (подвійний клік або «Open in Browser» у PyCharm).
3. Натисни «Показати записники», додай нотатку.

Що в ній є:

| Рядок у файлі | Що робить |
|---|---|
| `const API = "http://127.0.0.1:8000"` | адреса сервера; для сервера в хмарі — його адреса |
| `fetch(API + "/api/notebooks")` | `GET`: те саме, що кнопка «Execute» у `/docs` |
| `await response.json()` | JSON з відповіді → масив об'єктів JavaScript |
| `fetch(..., { method: "POST", body: JSON.stringify(...) })` | `POST`: дані йдуть у тілі запиту |
| `item.textContent = ...` | текст на сторінку. Не `innerHTML`: назви нотаток пишуть інші люди, і HTML у них має лишатися текстом |

Сторінка відкрита з диска, а сервер — на `127.0.0.1:8000`: для браузера це різні адреси (origin). Запит проходить лише тому, що в `main.py` увімкнено `CORSMiddleware`. Закоментуй його, перезапусти сервер — і в консолі браузера (F12) побачиш помилку CORS.

Що спробувати: показати статистику з `GET /api/stats`; додати поле «пріоритет» у форму; надіслати `notebook_id: 99` і показати людині зрозуміле повідомлення замість JSON.

Велика сторінка `/` теж уміє працювати з диска чи з PyCharm: у полі «Адреса API» впиши адресу сервера.

## Розгортання в FastAPI Cloud

[FastAPI Cloud](https://fastapicloud.com/) — хостинг від команди FastAPI. Після розгортання в застосунку є адреса в інтернеті, і за нею працюють і сторінка `/`, і `/docs`, і API. План Hobby безкоштовний, без банківської картки: 3 застосунки на обліковий запис ([умови](https://fastapicloud.com/pricing)).

> Ці кроки складено за [документацією](https://fastapi.tiangolo.com/deployment/fastapicloud/) і довідкою команд. Саме розгортання для цього README не запускалось. Перевірено інше: з файлів, які забирає команда, зібрано образ Docker, і застосунок у ньому стартує й відповідає.

З папки `dto_api`, у ввімкненому середовищі:

```bash
fastapi login
```

Відкриється браузер: увійди або зареєструйся.

```bash
fastapi deploy
```

Першого разу команда спитає, у якій команді (team) створити застосунок і як його назвати, потім вивантажить файли й надрукує адресу. Відкрий її в браузері. У папці з'явиться `.fastapicloud/` — зв'язок цієї папки з твоїм застосунком; у git вона не йде.

Що поїде в хмару — 9 файлів: папка `dto_app` і `pyproject.toml`. Бази `dto.db`, тестів і цього README там не буде: так записано в `.fastapicloudignore`. Бібліотеки хмара ставить сама зі списку `dependencies` у `pyproject.toml`.

Потім:

- у `simple_page.html` заміни `const API = ...` на адресу з хмари — і твоя сторінка з диска говорить із сервером в інтернеті;
- у панелі FastAPI Cloud: застосунок → **Compute** → максимум копій (replicas) постав **1**. База тут — файл SQLite у самій копії; у двох копій було б дві різні бази.

Чого чекати:

| Що побачиш | Чому |
|---|---|
| перший запит після перерви довгий | без відвідувачів застосунок засинає, перший запит його будить. У Docker з таким самим обмеженням процесора (0,1) старт займав 26 с (один запуск); у хмарі поміряй сам |
| додані нотатки зникли | після сну стартує нова копія з порожньою базою, і `seed.py` кладе демо-дані. Це пісочниця; для даних, які треба зберегти, потрібна окрема база (PostgreSQL) |
| хтось додав дивну нотатку | адреса відкрита всім, хто її знає. Справжніх даних тут не тримай |

Оновити застосунок після змін у коді — знову `fastapi deploy`.

Розбір — у книзі: [Адреса, яка не залежить від ноутбука](https://nikoriak.dev/news_hub/notes_tutorial/22_cloud/).

## Що тут зроблено інакше, ніж у типовому прикладі «сторінка `index.html` + ендпоінт без DTO»

| Типовий приклад | Тут | Чому |
|---|---|---|
| `async def` викликає синхронний ORM-код | `def` | синхронний код у `async def` блокує цикл подій, і сервер не відповідає нікому, поки йде запит до бази. `def` FastAPI запускає в пулі потоків |
| ендпоінт без типу відповіді | `-> list[NotebookRelDTO]` | FastAPI перевіряє й фільтрує відповідь, а Swagger показує схему DTO |
| сесія створюється всередині класу-обгортки над ORM | `SessionDep = Annotated[Session, Depends(get_session)]` | сесія на запит, закривається сама; в тестах базу легко підмінити |
| `index.html` відкривається як файл → потрібен `CORSMiddleware` з `allow_origins=["*"]` | сторінку віддає той самий сервер (`GET /`) | один origin — CORS не потрібен. `CORSMiddleware` лишився для випадку, коли сторінка з іншого порту чи файлу; на продакшні — конкретні домени, не `"*"` |
| JSONEditor з CDN | своя сторінка без бібліотек | працює без інтернету; дерево, сирий JSON, лічильник SQL, форма `POST` |
| `asyncio.run(main())` перед `uvicorn.run(...)` | `lifespan` + `fastapi dev` | таблиці й дані готуються при старті застосунку, а не окремим скриптом |
| після `commit()` DTO перечитує об'єкт | `sessionmaker(engine, expire_on_commit=False)` | `POST` — 1 SQL замість 2 |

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

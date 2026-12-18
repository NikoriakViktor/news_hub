# 9. SQLAlchemy: перекладач між кодом і базою

> Нотатки · частина 2, крок бази 2 з 4. Код: [`examples/notes_api/db_02_engine_text`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_02_engine_text) — [`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/db.py), [`notes_app/storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/storage.py), [`notes_app/request_log.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/request_log.py).
> Теорія: [Пул з'єднань](../05_databases/connection_pool.md) — там те саме для новинного агрегатора, в асинхронному варіанті.

> **Що ти винесеш з цього розділу.** Ти підключишся до тієї самої бази через SQLAlchemy і зрозумієш три речі, які він дає: адресу бази одним рядком (`DATABASE_URL`), пул з'єднань, який створюється один раз на весь сервер, та іменовані параметри `:title`, які SQLAlchemy сам перекладає у формат конкретної бази. SQL при цьому лишиться тим самим — змінюється лише «перекладач».

## Де ми зараз { #where-we-are }

Після [розділу 8](08_raw_sql.md) нотатки лежать у файлі `notes.db`, а сховище говорить з базою SQL-командами через модуль `sqlite3`. Під час старту `init_db` готує таблицю, на кожен запит `get_connection` відкриває нове з'єднання і закриває його після відповіді. Значення в SQL ідуть параметрами `?`.

## Історія: «А на сервері в нас PostgreSQL» { #story }

Марта показує код колезі, який відповідає за сервери. Той гортає `storage.py` і хмуриться:

— Гарно. Але на продакшн-сервері в нас PostgreSQL, не SQLite. Скільки тут треба переписати?

??? question "Подумай: що з коду розділу 8 прив'язано саме до SQLite і зламається на PostgreSQL?"
    Майже все, що торкається бази:

    - `sqlite3.connect("notes.db")` — у PostgreSQL інший драйвер (`psycopg`) і зовсім інша адреса: сервер, порт, користувач, пароль, назва бази;
    - знаки параметрів `?` — драйвер `psycopg` чекає `%s` або `%(title)s`;
    - `cursor.lastrowid` — у PostgreSQL новий id дізнаються інакше (`RETURNING id`);
    - `INTEGER PRIMARY KEY AUTOINCREMENT` — у PostgreSQL це `SERIAL` чи `GENERATED ... AS IDENTITY`.

    А ще з'єднання з сервером PostgreSQL — це мережа, рукостискання і перевірка пароля. Відкривати й закривати його на **кожен** запит — помітно повільно.

## Ідея: перекладач і телефонні лінії { #idea }

Уяви, що Марта веде переговори з партнерами з різних країн. Вона може вивчити п'ять мов. А може найняти **перекладача**: говорить завжди українською, а перекладач сам знає, як сказати те саме німецькою чи японською.

**SQLAlchemy** — такий перекладач між твоїм Python-кодом і драйвером конкретної бази. Ти пишеш `:title`, а він для SQLite передасть `?`, для PostgreSQL — `%(title)s`. Ти кажеш «ось адреса бази», а він сам вибере драйвер.

Друга половина ідеї — **телефонні лінії**. Провести нову лінію до архіву дорого. Тому в редакції є кілька вже проведених ліній: журналіст бере вільну, говорить і **повертає** — не обриває. Це **пул з'єднань**.

??? question "Подумай: що з цього має бути одне на весь сервер, а що — своє в кожного запиту?"
    Перекладач і набір ліній — **одні на весь сервер**: їх дорого створювати, і вони потрібні всім. А **лінія, яку зараз тримає запит**, — своя в кожного запиту: два запити не можуть говорити по одній лінії одночасно.

    Це той самий розподіл, що вже був у розділах 7–8: дороге — `scope="lifespan"`, дешеве — на запит з `yield`.

## Теорія: адреса бази, engine і пул { #theory }

### Адреса бази — один рядок { #theory-url }

SQLAlchemy описує підключення одним рядком — **URL бази**:

```text
sqlite:///notes.db                                         файл notes.db поруч
postgresql+psycopg://user:password@localhost:5432/notes    PostgreSQL на сервері
└───┬────┘ └──┬──┘   └─────┬─────┘ └───┬───┘ └┬─┘ └─┬─┘
  база    драйвер       вхід         хост   порт  назва бази
```

Три скісні риски в `sqlite:///notes.db` — не помилка: дві від схеми `://`, а третя відокремлює порожній «хост» (у файлової бази його немає) від шляху. Формат детально — у документації SQLAlchemy: [Database URLs](https://docs.sqlalchemy.org/en/20/core/engines.html#database-urls).

У коді адреса береться зі змінної середовища `DATABASE_URL`, а без неї — `sqlite:///notes.db`. Так той самий код без змін працює з файлом на ноутбуці, з тимчасовою базою в тестах і з PostgreSQL на сервері.

### Engine — фабрика з'єднань з пулом { #theory-engine }

`create_engine(url)` створює **engine**. Engine — це **не** з'єднання. Це об'єкт, який:

- знає адресу і діалект бази (як «говорити» з SQLite чи PostgreSQL);
- тримає **пул** з'єднань: перше відкриває за потреби, а після використання не закриває, а кладе назад;
- видає з'єднання з пулу на `engine.connect()` і забирає назад, коли блок `with` закінчився.

| | Розділ 8 (`sqlite3`) | Розділ 9 (SQLAlchemy) |
|---|---|---|
| один раз під час старту | `init_db`: таблиця | `get_engine`: engine, таблиця |
| на кожен запит | `sqlite3.connect(...)` — **нове** з'єднання | `engine.connect()` — з'єднання **з пулу** |
| після відповіді | `conn.close()` — закрити | повернути в пул |
| під час зупинки сервера | — | `engine.dispose()` — закрити всі з'єднання пулу |

Як пул влаштований і чому він ще й **обмежує** кількість з'єднань до бази — у [Пулі з'єднань](../05_databases/connection_pool.md) і в документації SQLAlchemy: [Connection Pooling](https://docs.sqlalchemy.org/en/20/core/pooling.html).

### `text()` і іменовані параметри { #theory-text }

Сирий SQL у SQLAlchemy загортають у `text(...)`, а значення передають **словником** з іменами:

```python
# розділ 8
conn.execute("SELECT id, title, done FROM notes WHERE id = ?", (note_id,))
# розділ 9
conn.execute(text("SELECT id, title, done FROM notes WHERE id = :id"), {"id": note_id})
```

| `sqlite3` | SQLAlchemy | Що дає |
|---|---|---|
| `"... WHERE id = ?"` | `text("... WHERE id = :id")` | у параметра є **ім'я** — не треба рахувати знаки `?` |
| `(note_id,)` — кортеж | `{"id": note_id}` — словник | можна передати `model.model_dump()` одразу |
| `row["title"]` через `row_factory` | `.mappings()` → `row["title"]` | рядок як словник |
| `.fetchone()` | `.first()`, `.one()`, `.scalar_one()` | `.one()` кидає помилку, якщо рядків не рівно один |
| `cursor.lastrowid` | `INSERT ... RETURNING id, title, done` | база віддає новий рядок одразу; так працює і PostgreSQL |
| `conn.commit()` | `conn.commit()` | так само — «commit as you go» |

Правило з [розділу 8](08_raw_sql.md#injection) не змінилось: значення — тільки параметрами. Просто тепер вони пишуться `:name`. Як SQLAlchemy надсилає параметри — [Sending Parameters](https://docs.sqlalchemy.org/en/20/tutorial/dbapi_transactions.html#sending-parameters).

## Зміна в коді: `db.py` { #change-db }

[`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/db.py):

```python
def get_engine() -> Iterator[Engine]:                      # ОДИН раз під час старту
    url = os.environ.get("DATABASE_URL", "sqlite:///notes.db")
    engine = create_engine(url)
    log_sql(engine)                                        # друкувати кожен SQL у консоль сервера
    with engine.begin() as conn:                           # begin(): одна транзакція, COMMIT наприкінці блоку
        conn.execute(CREATE_TABLE)
        if conn.execute(text("SELECT COUNT(*) FROM notes")).scalar_one() == 0:
            conn.execute(text("INSERT INTO notes (title, done) VALUES (:title, :done)"), FIRST_NOTES)
    try:
        yield engine
    finally:
        engine.dispose()                                   # закрити всі з'єднання пулу


EngineDep = Annotated[Engine, Depends(get_engine, scope="lifespan")]


def get_connection(engine: EngineDep) -> Iterator[Connection]:     # НА КОЖЕН запит
    with engine.connect() as conn:
        try:
            yield conn
        finally:
            ...                                            # лог: «повертаємо з'єднання в пул»


ConnectionDep = Annotated[Connection, Depends(get_connection)]
```

| Код | Що робить |
|---|---|
| `create_engine(url)` | engine для бази з адреси; з'єднання ще не відкрите |
| `engine.begin()` | з'єднання + транзакція; наприкінці блоку `COMMIT` (або `ROLLBACK`, якщо всередині виняток) |
| `conn.execute(text(...), FIRST_NOTES)` | `FIRST_NOTES` — **список** словників: SQLAlchemy виконає `INSERT` для кожного (як `executemany`) |
| `yield engine` у `scope="lifespan"` | engine живе весь час роботи сервера; код після `yield` — під час зупинки |
| `engine.dispose()` | закрити всі з'єднання пулу — сервер іде чисто |
| `engine.connect()` у `with` | взяти з'єднання з пулу; кінець блоку — повернути |

`check_same_thread=False` тут не потрібен: для файлової SQLite SQLAlchemy сам налаштовує пул так, щоб з'єднання можна було передавати між потоками.

## Зміна в коді: `storage.py` — той самий SQL { #change-storage }

[`storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/storage.py). SQL той самий, змінилось лише оформлення:

```python
def get(self, note_id: int) -> Note | None:
    row = self.conn.execute(text("SELECT id, title, done FROM notes WHERE id = :id"),
                            {"id": note_id}).mappings().first()
    return row_to_note(row) if row else None

def create(self, data: NoteCreate) -> Note:
    row = self.conn.execute(text("INSERT INTO notes (title, done) VALUES (:title, :done) "
                                 "RETURNING id, title, done"),
                            data.model_dump()).mappings().one()
    self.conn.commit()
    return row_to_note(row)

def update(self, note_id: int, changes: dict) -> Note:
    note = self.get(note_id).model_copy(update=changes)
    self.conn.execute(text("UPDATE notes SET title = :title, done = :done WHERE id = :id"),
                      note.model_dump())
    self.conn.commit()
    return note
```

??? question "Подумай: у `update` ми передаємо `note.model_dump()` — словник `{\"id\": 4, \"title\": ..., \"done\": ...}`. Чому SQLAlchemy знає, яке значення куди підставити?"
    За **іменами**. У SQL стоять `:title`, `:done`, `:id` — і саме такі ключі є в словнику моделі `Note`. З `?` довелося б стежити за порядком: `(note.title, note.done, note_id)`, і переплутати місцями два значення — тиха помилка. Іменовані параметри цю помилку прибирають.

`INSERT ... RETURNING` — база вставляє рядок і **одразу повертає** його, разом з виданим id. Не треба окремо питати «який id ти дала?». SQLite вміє `RETURNING` з версії 3.35, PostgreSQL — давно.

`dependencies.py` змінився лише в коментарях, `routers/notes.py` і `schemas.py` — ні символу.

## Результат: параметри окремо від команди { #result }

З папки `examples/notes_api/db_02_engine_text`:

```bash
pip install -r requirements.txt          # + sqlalchemy
fastapi dev
```

У [`request_log.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/request_log.py) `log_sql(engine)` підписується на подію SQLAlchemy [`before_cursor_execute`](https://docs.sqlalchemy.org/en/20/core/events.html#sqlalchemy.events.ConnectionEvents.before_cursor_execute) — «зараз виконаю SQL». Тепер лог показує SQL **так, як його отримує база**: зі знаками параметрів і окремо — самі параметри. Справжній лог тих самих запитів, що в розділі 8 (запити після `DELETE` пропущено, далі — зупинка сервера `Ctrl+C`):

```text
INFO:     Waiting for application startup.
    залежність get_engine: створюємо engine під час старту сервера
    адреса бази(url='sqlite:///notes.db')
    SQL  CREATE TABLE IF NOT EXISTS notes ( id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0 )
    SQL  SELECT COUNT(*) FROM notes
    SQL  INSERT INTO notes (title, done) VALUES (?, ?)   параметри: [('Купити молоко', False), ('Вивчити FastAPI', False), ('Подзвонити мамі', True)]
    SQL  COMMIT
INFO:     Application startup complete.

──► GET /notes?search=мол
    залежність get_connection: взяли з'єднання з пулу
    ендпоінт list_notes(page=Pagination(skip=0, limit=10), search='мол', done=None)
    SQL  SELECT id, title, done FROM notes WHERE title LIKE ? ORDER BY id LIMIT ? OFFSET ?   параметри: ('%мол%', 10, 0)
◄── 200 GET /notes?search=мол · 28.5 мс
    залежність get_connection: повертаємо з'єднання в пул

──► POST /notes   тіло: {"title": "Купити хліб"}
    залежність get_connection: взяли з'єднання з пулу
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False))
    SQL  INSERT INTO notes (title, done) VALUES (?, ?) RETURNING id, title, done   параметри: ('Купити хліб', False)
    SQL  COMMIT
◄── 201 POST /notes · 67.4 мс
    залежність get_connection: повертаємо з'єднання в пул

──► PATCH /notes/4   тіло: {"done": true}
    залежність get_connection: взяли з'єднання з пулу
    залежність get_note_or_404(note_id=4)
    SQL  SELECT id, title, done FROM notes WHERE id = ?   параметри: (4,)
    ендпоінт update_note(changes=NoteUpdate(title=None, done=True), note=Note(id=4, title='Купити хліб', done=False))
    SQL  SELECT id, title, done FROM notes WHERE id = ?   параметри: (4,)
    SQL  UPDATE notes SET title = ?, done = ? WHERE id = ?   параметри: ('Купити хліб', True, 4)
    SQL  COMMIT
◄── 200 PATCH /notes/4 · 51.2 мс
    залежність get_connection: повертаємо з'єднання в пул

──► DELETE /notes/4
    залежність get_connection: взяли з'єднання з пулу
    залежність get_note_or_404(note_id=4)
    SQL  SELECT id, title, done FROM notes WHERE id = ?   параметри: (4,)
    ендпоінт delete_note(note=Note(id=4, title='Купити хліб', done=True))
    SQL  DELETE FROM notes WHERE id = ?   параметри: (4,)
    SQL  COMMIT
◄── 204 DELETE /notes/4 · 33.4 мс
    залежність get_connection: повертаємо з'єднання в пул
INFO:     Shutting down
INFO:     Waiting for application shutdown.
    залежність get_engine: закрили з'єднання пулу (зупинка сервера)
INFO:     Application shutdown complete.
```

??? question "Подумай: у коді ми писали `:title`, а в лозі стоїть `?`. Хто їх замінив і навіщо?"
    SQLAlchemy. Він знає, який формат параметрів чекає драйвер бази з `DATABASE_URL`: для `sqlite3` — `?`. Для `psycopg` і PostgreSQL він переклав би в `%(title)s`. Ти пишеш `:title` один раз, а перекладач підлаштовує текст під кожну базу.

Що ще видно:

1. **Параметри окремо від команди** — у лозі розділу 8 `sqlite3` друкував значення всередині SQL, і це могло збити з пантелику. Тут чесно видно: команда `... WHERE id = ?` і окремо `параметри: (4,)`.
2. **«Взяли з'єднання з пулу» / «повертаємо в пул»** замість «відкрили / закрили». З'єднання не закривається після запиту — його отримає наступний.
3. **Під час зупинки** `get_engine` виконав код після `yield`: `engine.dispose()` закрив з'єднання пулу.
4. **`RETURNING id, title, done`** — `POST` не робить окремого `SELECT`, нова нотатка прийшла разом з `INSERT`.

Послідовність одного `POST` у часі:

```mermaid
sequenceDiagram
    participant C as Клієнт
    participant F as FastAPI
    participant D as get_connection
    participant P as Пул engine
    participant DB as notes.db
    C->>F: POST /notes {"title": "Купити хліб"}
    F->>D: залежність на запит
    D->>P: engine.connect()
    P-->>D: з'єднання з пулу
    F->>DB: INSERT ... VALUES (?, ?) RETURNING ...<br>параметри: ('Купити хліб', False)
    DB-->>F: рядок (4, 'Купити хліб', 0)
    F->>DB: COMMIT
    F-->>C: 201 {"id": 4, ...}
    D->>P: кінець with: з'єднання назад у пул
```

## Підсумок і правило { #rule }

- Адреса бази — один рядок `DATABASE_URL`; код не знає, SQLite це чи PostgreSQL.
- `engine` — один на весь сервер (`scope="lifespan"`), тримає пул з'єднань; під час зупинки — `engine.dispose()`.
- З'єднання — на запит, з пулу, і повертається в пул.
- Сирий SQL — у `text(...)`, значення — іменованими параметрами `:name`, словником.
- SQL не змінився: SQLAlchemy тут лише перекладач і диспетчер з'єднань.

## Як це в Django { #django }

| Що | Django | Тут |
|---|---|---|
| адреса бази | [`DATABASES = {"default": {"ENGINE": ..., "NAME": ...}}`](https://docs.djangoproject.com/en/5.2/ref/settings/#databases) | `DATABASE_URL = "sqlite:///notes.db"` |
| перейти на PostgreSQL | змінити `DATABASES` | змінити `DATABASE_URL` (+ драйвер `psycopg`) |
| з'єднання на запит | Django відкриває сам; `CONN_MAX_AGE` — тримати відкритим між запитами | `get_connection` бере з пулу `engine` |
| сирий SQL | [`with connection.cursor() as c: c.execute("... %s", [x])`](https://docs.djangoproject.com/en/5.2/topics/db/sql/#executing-custom-sql-directly) | `conn.execute(text("... :x"), {"x": x})` |

У Django Марта ніколи не створювала «engine»: його роль виконує сам Django за налаштуваннями `DATABASES`. FastAPI цього не робить — і тому `get_engine` пишеш ти. Зате добре видно, що саме відбувається і коли.

## Порівняння з попереднім кроком { #diff }

```bash
git diff --no-index --stat examples/notes_api/db_01_sqlite_raw/notes_app examples/notes_api/db_02_engine_text/notes_app
```

```text
 .../notes_app/db.py                                | 86 +++++++++++-----------
 .../notes_app/dependencies.py                      |  6 +-
 .../notes_app/main.py                              | 18 ++---
 .../notes_app/request_log.py                       | 18 ++++-
 .../notes_app/storage.py                           | 53 +++++++------
 5 files changed, 100 insertions(+), 81 deletions(-)
```

| Файл | Зміна |
|---|---|
| `db.py` | `init_db` → `get_engine` (engine + пул); `get_connection` бере з пулу |
| `storage.py` | `?` → `:name`, `text(...)`, `.mappings()`, `RETURNING` |
| `request_log.py` | `log_sql` через події SQLAlchemy: параметри окремо |
| `dependencies.py`, `main.py` | коментарі й опис |
| `requirements.txt` | + `sqlalchemy` |
| `routers/notes.py`, `schemas.py` | **без змін** |

Порівняй `storage.py` двох кроків: `git diff --no-index examples/notes_api/db_01_sqlite_raw/notes_app/storage.py examples/notes_api/db_02_engine_text/notes_app/storage.py` — кожен SQL упізнаваний, змінились лише знаки й виклики.

## Що спробувати { #try }

1. Запусти з іншою базою: `DATABASE_URL=sqlite:///other.db fastapi dev` (PowerShell: `$env:DATABASE_URL="sqlite:///other.db"`, потім `fastapi dev`). З'явиться новий файл з трьома нотатками.
2. Створи кілька нотаток підряд і подивись у консоль: «взяли з'єднання з пулу», нових підключень до файлу немає.
3. Зупини сервер — останній рядок: «закрили з'єднання пулу».
4. У `create_engine(url)` додай `echo=True` — так SQL показує сам SQLAlchemy, без нашого `log_sql`. Порівняй, скільки рядків він друкує.

## Перевір себе { #questions }

??? question "Чим `engine` відрізняється від з'єднання?"
    З'єднання — одна «розмова» з базою. `engine` — фабрика з'єднань з пулом: він знає адресу й діалект, видає з'єднання і забирає їх назад. З'єднань багато й вони короткі, engine — один на весь сервер.

??? question "Чому `get_engine` — `scope=\"lifespan\"`, а `get_connection` — на запит?"
    Engine і пул дорого створювати, і вони спільні для всіх запитів. З'єднання ж несе транзакцію конкретного запиту, тому в кожного запиту воно своє.

??? question "Чим `:title` кращий за `?`?"
    Параметр має ім'я: значення передаються словником, порядок не важливий, і можна віддати `model_dump()` моделі. А SQLAlchemy сам перекладе `:title` у формат драйвера конкретної бази.

??? question "Що робить `INSERT ... RETURNING`?"
    Вставляє рядок і одразу повертає його колонки — разом з id, який видала база. Окремий `SELECT` чи `lastrowid` не потрібні, і так само це працює в PostgreSQL.

## Що далі { #next }

SQL усе ще пише людина: кожен `SELECT`, кожен `INSERT`, і рядки результату ми руками перекладаємо в `Note`. Додай нове поле — переписуй усі команди. У [розділі 10](10_orm.md) таблиця стане класом Python, а SQL складатиме SQLAlchemy — як `models.py` і `Note.objects` у Django.

Документація: [SQLAlchemy: створення engine](https://docs.sqlalchemy.org/en/20/tutorial/engine.html), [з'єднання, `text()`, `commit()`](https://docs.sqlalchemy.org/en/20/tutorial/dbapi_transactions.html), [lifespan-залежності FastAPI](https://fastapi.tiangolo.com/uk/advanced/lifespan/).

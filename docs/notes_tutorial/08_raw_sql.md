---
title: "FastAPI і SQLite: як зберегти дані в базі, приклад"
description: "FastAPI з базою SQLite без ORM: таблиця, INSERT, SELECT, UPDATE і DELETE, з'єднання на кожен запит, commit і захист від SQL-ін'єкції на прикладі."
---

# FastAPI і SQLite: як зберегти дані в базі, приклад

**Коротко.** Дані у змінній Python зникають після перезапуску сервера, тому їх зберігають у базі. Для початку досить SQLite: модуль `sqlite3` уже є в Python, а база – це один файл. З'єднання відкривай на кожен запит, а значення передавай через `?`, щоб уникнути SQL-ін'єкції.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 8 з 24 (частина 2, крок бази 1 з 4) · [← 7+. uv і pyproject.toml](07b_uv_project.md) · [9. SQLAlchemy: engine і пул →](09_engine.md)
> Код: [`examples/notes_api/db_01_sqlite_raw`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_01_sqlite_raw) — [`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/db.py), [`notes_app/storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/storage.py), [`sql_injection_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/sql_injection_demo.py).
> Теорія: [Частина V. Бази даних](../05_databases/README.md) — там те саме для новинного агрегатора, в асинхронному варіанті.

> **Що ти винесеш з цього розділу.** Ти зрозумієш, чому словник у пам'яті не годиться для справжнього API, і переселиш нотатки у файл бази SQLite. Ти напишеш таблицю і чотири команди SQL руками, відкриватимеш з'єднання з базою на кожен запит і побачиш у консолі сервера кожну команду, яку отримує база, разом з `BEGIN` і `COMMIT`. А ще — побачиш, як один неправильно складений рядок SQL видаляє всі нотатки, і запам'ятаєш правило, яке від цього захищає.

## Де ми зараз { #where-we-are }

Після [розділу 7](07_project.md) у Дмитра справжній маленький проєкт: пакет `notes_app/` з роутером, моделями, сховищем `NoteStorage` і залежностями. Сховище одне на весь час роботи сервера (`scope="lifespan"`), а всередині нього — звичайний словник:

```python
self._notes: dict[int, Note] = {1: Note(...), 2: Note(...), 3: Note(...)}
```

Роутер не знає, що всередині словник. Він знає лише методи `list`, `get`, `create`, `update`, `delete`. Саме це зараз нас і врятує.

## Історія: «Де мої нотатки?» { #story }

У понеділок Тарас пише Дмитрові:

— У п'ятницю я створив у застосунку десять нотаток для тестів. Сьогодні відкриваю — є тільки «Купити молоко», «Вивчити FastAPI» і «Подзвонити мамі». Решта зникли. Хтось видалив?

Дмитро перевіряє логи. Ніхто нічого не видаляв. Зате у вихідні він оновив код і перезапустив сервер. А ще `fastapi dev` сам перезапускає сервер щоразу, коли він зберігає файл.

??? question "Подумай: чому перезапуск сервера стер нотатки? Куди вони поділись?"
    Нотатки жили в словнику `self._notes`, а словник — у **пам'яті процесу** сервера. Поки процес працює, пам'ять його. Процес зупинився — операційна система забрала пам'ять назад, і словник зник разом з усім, що в ньому було.

    Новий процес створює `NoteStorage()` заново — з трьома стартовими нотатками з `__init__`. Ніхто нічого не видаляв: нотатки просто ніде не були записані.

Перевір сам на кроці [`api_12_project`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_12_project): створи нотатку в `/docs`, зупини сервер `Ctrl+C`, запусти знову і відкрий `GET /notes`. Нотатки немає.

Дмитро дописує ще рядок до своєї ідеї з новинним ботом: боту теж треба пам'ятати, які новини він уже бачив, інакше після кожного перезапуску він показуватиме ту саму новину вдруге. Словника в пам'яті для цього не вистачить.

## Ідея: записник у кишені і шафа з картотекою { #idea }

Словник у пам'яті — це **записник у кишені піджака**. Він завжди під рукою, писати в нього швидко. Але піджак здали в хімчистку — і записника немає.

Дмитрові потрібна **шафа з картотекою** в кабінеті: картки лежать там, навіть коли в кабінеті нікого немає. Щоб знайти картку, не треба перебирати всю шафу — шухляди підписані. А якщо двоє одночасно беруть різні картки, вони не заважають одне одному.

??? question "Подумай: а чому б просто не записувати словник у JSON-файл після кожної зміни і не читати його під час старту?"
    Для однієї людини і десятка нотаток це спрацює. Але:

    - щоб змінити **одну** нотатку, доведеться прочитати й переписати **весь** файл;
    - два запити одночасно прочитають старий файл, кожен додасть свою нотатку і запише — і зміни першого зникнуть під змінами другого;
    - щоб знайти «невиконані, з 10-ї по 20-ту», знову читай усе;
    - сервер упав посеред запису — файл наполовину записаний і більше не читається.

    База даних — це саме та шафа, яка розв'язує ці проблеми: змінює один рядок, а не весь файл, тримає **транзакції** («усе або нічого»), шукає за умовою без читання всього.

**SQLite** — база даних, яка вся лежить в одному файлі. Окремий сервер бази запускати не треба: модуль [`sqlite3`](https://docs.python.org/3/library/sqlite3.html) уже є в стандартній бібліотеці Python. Якщо Дмитро працював з Django, то він уже бачив SQLite: файл `db.sqlite3` у Django-проєкті — це вона.

## Теорія: таблиця, рядок, колонка { #theory-table }

База зберігає дані в **таблицях**. Таблиця — як аркуш у табличному редакторі: **колонки** кажуть, *що* ми зберігаємо, **рядки** — це самі записи. Нотатка `Note(id=1, title="Купити молоко", done=False)` стає рядком таблиці `notes`:

| id | title | done |
|---|---|---|
| 1 | Купити молоко | 0 |
| 2 | Вивчити FastAPI | 0 |
| 3 | Подзвонити мамі | 1 |

```mermaid
erDiagram
    notes {
        INTEGER id PK "номер; дає база, AUTOINCREMENT"
        TEXT title "NOT NULL"
        INTEGER done "0 або 1; DEFAULT 0"
    }
```

Таблицю описує команда `CREATE TABLE`. Ось вона з [`db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/db.py):

```sql
CREATE TABLE IF NOT EXISTS notes (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,   -- номер; дає база, не повторюється
    title TEXT    NOT NULL,                    -- текст, обов'язковий
    done  INTEGER NOT NULL DEFAULT 0           -- 0 або 1: окремого типу bool у SQLite немає
)
```

| Що в SQL | Що означає | Як було у словнику |
|---|---|---|
| `PRIMARY KEY` | **первинний ключ**: за ним база шукає рядок, двох однакових не буває | ключ словника `self._notes[id]` |
| `AUTOINCREMENT` | база сама дає наступний номер і ніколи не повторює вже виданий | `max(self._notes) + 1` |
| `NOT NULL` | колонка не може бути порожньою (`NULL`) | поле моделі без `None` |
| `DEFAULT 0` | не передали значення — буде `0` | `done: bool = False` |
| `IF NOT EXISTS` | таблиця вже є — нічого не робити | — |

`done` — число, а не `True`/`False`: у SQLite немає окремого логічного типу. Коли ми читаємо рядок, Pydantic сам перетворить `0` на `False`, а `1` на `True` — це те саме нестроге перетворення, що й `"7"` → `7` у параметрах шляху.

## Теорія: чотири команди SQL { #theory-crud }

**SQL** (Structured Query Language) — мова, якою з базою розмовляють. Для CRUD вистачає чотирьох команд:

| Дія | SQL | Метод `NoteStorage` | Як було у словнику |
|---|---|---|---|
| прочитати | `SELECT id, title, done FROM notes WHERE id = ?` | `get` | `self._notes.get(note_id)` |
| створити | `INSERT INTO notes (title, done) VALUES (?, ?)` | `create` | `self._notes[new_id] = Note(...)` |
| змінити | `UPDATE notes SET title = ?, done = ? WHERE id = ?` | `update` | `self._notes[id] = ....model_copy(...)` |
| видалити | `DELETE FROM notes WHERE id = ?` | `delete` | `del self._notes[note_id]` |

Знак `?` — **місце для значення**. Саму команду і значення ми передаємо базі **окремо**: `conn.execute("... WHERE id = ?", (note_id,))`. Чому саме так, а не одним рядком, — у розділі [про ін'єкцію](#injection). Поки що просто запам'ятай форму.

### Транзакція і `COMMIT` { #theory-commit }

Коли ти змінюєш дані, база не записує зміни «назавжди» одразу. Вона відкриває **транзакцію** — групу змін, яка або збережеться вся, або не збережеться зовсім. Зберігає її команда `COMMIT`, а `ROLLBACK` — скасовує.

Модуль `sqlite3` сам відкриває транзакцію (`BEGIN`) перед першою командою, що змінює дані (`INSERT`, `UPDATE`, `DELETE`). Закрити її маєш **ти**: `conn.commit()`.

??? question "Подумай: що буде, якщо після `INSERT` не викликати `commit()` і закрити з'єднання?"
    Транзакція відкотиться: закриття з'єднання без `commit()` — це `ROLLBACK`. Нотатки в базі не буде.

    Перевірено (окремий файл бази, таблиця вже створена):

    ```text
    у тому ж з'єднанні: 1
    у новому з'єднанні: 0
    ```

    Поки транзакція не закрита, зміну бачить лише її власне з'єднання. Для API це підступна помилка: `POST` відповів `201` з новим id, а нотатки в базі немає.

Докладно про транзакції, ізоляцію і чому «усе або нічого» важливе для API — у [Транзакції SQLAlchemy: commit, rollback і Unit of Work](../05_databases/transactions_and_uow.md) (там async-приклади новинного агрегатора).

## Теорія: з'єднання на кожен запит { #theory-connection }

Щоб говорити з базою, потрібне **з'єднання** — як телефонна розмова: відкрив, поговорив, поклав слухавку. `sqlite3.connect("notes.db")` відкриває його, `conn.close()` закриває.

У [розділі 7](07_project.md) Дмитро вже бачив два «часи життя» залежностей. Тепер вони обидва знадобляться:

| Що | Скільки разів | Залежність |
|---|---|---|
| підготувати базу: створити таблицю, покласти перші нотатки | **один раз** під час старту сервера | `init_db`, `scope="lifespan"` |
| відкрити з'єднання, виконати SQL, закрити | **на кожен запит** | `get_connection` з `yield` |
| сховище над з'єднанням цього запиту | на кожен запит | `get_storage` |

??? question "Подумай: чому б не відкрити одне з'єднання під час старту і не використовувати його для всіх запитів?"
    Запити приходять одночасно. FastAPI виконує звичайні `def`-ендпоінти в кількох потоках паралельно. Одне з'єднання — одна транзакція: зміни одного запиту змішалися б зі змінами іншого, а `commit()` одного зберіг би й недороблене іншого. Тому кожен запит отримує **своє** з'єднання. У [розділі 9](09_engine.md) з'єднання стануть дешевшими завдяки пулу, але правило «своє на запит» лишиться.

## Зміна в коді: `db.py` { #change-db }

Новий файл [`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/db.py) — дві залежності:

```python
def init_db() -> Iterator[str]:                       # ОДИН раз під час старту сервера
    path = os.environ.get("NOTES_DB", "notes.db")
    with sqlite3.connect(path) as conn:                 # with: COMMIT наприкінці блоку
        conn.execute(CREATE_TABLE)
        if conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 0:
            conn.executemany("INSERT INTO notes (title, done) VALUES (?, ?)", FIRST_NOTES)
    conn.close()                                        # with у sqlite3 НЕ закриває з'єднання — лише COMMIT
    yield path


DbPathDep = Annotated[str, Depends(init_db, scope="lifespan")]


def get_connection(path: DbPathDep) -> Iterator[sqlite3.Connection]:   # НА КОЖЕН запит
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row                      # рядок результату — як словник: row["title"]
    try:
        yield conn
    finally:
        conn.close()


ConnectionDep = Annotated[sqlite3.Connection, Depends(get_connection)]
```

Рядок за рядком:

| Код | Що робить |
|---|---|
| `os.environ.get("NOTES_DB", "notes.db")` | шлях до файлу бази; тести підставляють свій тимчасовий файл через змінну середовища |
| `with sqlite3.connect(path) as conn:` | у `sqlite3` блок `with` **комітить** наприкінці, але **не закриває** з'єднання — тому окремий `conn.close()` |
| `executemany(..., FIRST_NOTES)` | одна команда для кількох рядків значень |
| `scope="lifespan"` | `init_db` виконується один раз, під час старту: таблиця готова до першого запиту |
| `get_connection(path: DbPathDep)` | залежність на запит **залежить** від lifespan-залежності: отримує шлях до вже підготовленої бази |
| `check_same_thread=False` | FastAPI може відкрити з'єднання в одному потоці, а виконати ендпоінт в іншому. За замовчуванням `sqlite3` таке забороняє і кидає `ProgrammingError`. Те саме налаштування — в [офіційному туторіалі FastAPI](https://fastapi.tiangolo.com/tutorial/sql-databases/#create-an-engine) |
| `conn.row_factory = sqlite3.Row` | без цього рядок — кортеж `(1, 'Купити молоко', 0)`; з ним — `row["title"]` ([`row_factory`](https://docs.python.org/3/library/sqlite3.html#sqlite3-howto-row-factory)) |
| `try: yield conn finally: conn.close()` | з'єднання закриється після відповіді, навіть якщо ендпоінт кинув `404` |

Ланцюжок залежностей одного запиту:

```mermaid
flowchart TD
    subgraph start["Старт сервера (один раз)"]
        direction LR
        init["init_db<br>scope=lifespan"] --> table["CREATE TABLE IF NOT EXISTS<br>+ перші нотатки"]
    end
    subgraph request["Кожен запит"]
        direction LR
        conn["get_connection<br>sqlite3.connect"] --> storage["get_storage<br>NoteStorage(conn)"] --> ep["ендпоінт<br>routers/notes.py"]
    end
    subgraph after["Після відповіді"]
        direction LR
        close["conn.close()"]
    end
    start --> request --> after
    class init,conn,storage step;
    class table,ep success;
    class close decision;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

## Зміна в коді: `storage.py` — той самий клас, всередині SQL { #change-storage }

[`storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/storage.py) — той самий `NoteStorage` з тими самими методами. Змінилось лише «нутро»:

```python
class NoteStorage:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def get(self, note_id: int) -> Note | None:
        row = self.conn.execute("SELECT id, title, done FROM notes WHERE id = ?", (note_id,)).fetchone()
        return row_to_note(row) if row else None

    def create(self, data: NoteCreate) -> Note:
        cursor = self.conn.execute("INSERT INTO notes (title, done) VALUES (?, ?)", (data.title, data.done))
        self.conn.commit()
        return Note(id=cursor.lastrowid, **data.model_dump())

    def update(self, note_id: int, changes: dict) -> Note:
        note = self.get(note_id).model_copy(update=changes)
        self.conn.execute("UPDATE notes SET title = ?, done = ? WHERE id = ?", (note.title, note.done, note_id))
        self.conn.commit()
        return note

    def delete(self, note_id: int) -> None:
        self.conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        self.conn.commit()


def get_storage(conn: ConnectionDep) -> NoteStorage:
    return NoteStorage(conn)
```

| Що | Що робить |
|---|---|
| `conn.execute(sql, (значення,))` | надсилає команду і **окремо** значення для знаків `?`; `(note_id,)` — кортеж з одного елемента, кома обов'язкова |
| `.fetchone()` | перший рядок результату або `None` — тоді `get` поверне `None`, а залежність `get_note_or_404` — `404` |
| `row_to_note(row)` | рядок таблиці → модель `Note`; назовні сховище, як і раніше, віддає моделі |
| `cursor.lastrowid` | id, який база щойно видала для `INSERT` |
| `update`: `model_copy(update=changes)` | той самий прийом, що в розділі 7: беремо нотатку, накладаємо лише передані поля, записуємо обидві колонки |
| `conn.commit()` | після кожної зміни — зберегти |

У [`dependencies.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/dependencies.py) змінився один рядок — сховище тепер нове на кожен запит, над з'єднанням цього запиту:

```python
StorageDep = Annotated[NoteStorage, Depends(get_storage)]       # було: Depends(get_storage, scope="lifespan")
```

??? question "Подумай: `routers/notes.py` у цьому кроці не змінився жодним символом. Як так вийшло, якщо дані тепер зовсім в іншому місці?"
    Роутер працює лише з `StorageDep`, `NoteDep`, моделями і методами `storage.list/get/create/update/delete`. Він не знає, що всередині сховища — словник чи файл бази. А імена `StorageDep` і `NoteDep` лишились ті самі.

    Саме для цього в розділі 7 зберігання винесли в окремий клас: заміна сховища не чіпає HTTP-шар. Це перевіряє `git diff` нижче — `routers/notes.py` у ньому немає.

## Результат: SQL у консолі сервера { #result }

З папки `examples/notes_api/db_01_sqlite_raw`:

```bash
pip install -r requirements.txt
fastapi dev
```

Поруч з `notes_app/` з'явиться файл `notes.db` — це і є база. А `log_sql(conn)` у [`request_log.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/notes_app/request_log.py) підписує кожне з'єднання на вбудований у `sqlite3` зворотний виклик [`set_trace_callback`](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.set_trace_callback) — і в консолі видно **кожну** команду, яку отримала база.

Справжній лог: свіжа база, потім `GET /notes?search=мол`, `POST`, `PATCH`, `DELETE`, `GET` неіснуючої нотатки:

```text
INFO:     Waiting for application startup.
    залежність init_db: готуємо базу під час старту сервера
    файл бази(path='notes.db')
    SQL  CREATE TABLE IF NOT EXISTS notes ( id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0 )
    SQL  SELECT COUNT(*) FROM notes
    SQL  BEGIN
    SQL  INSERT INTO notes (title, done) VALUES ('Купити молоко', 0)
    SQL  INSERT INTO notes (title, done) VALUES ('Вивчити FastAPI', 0)
    SQL  INSERT INTO notes (title, done) VALUES ('Подзвонити мамі', 1)
    SQL  COMMIT
INFO:     Application startup complete.

──► GET /notes?search=мол
    залежність get_connection: відкрили з'єднання
    ендпоінт list_notes(page=Pagination(skip=0, limit=10), search='мол', done=None)
    SQL  SELECT id, title, done FROM notes WHERE title LIKE '%мол%' ORDER BY id LIMIT 10 OFFSET 0
◄── 200 GET /notes?search=мол · 39.4 мс
    залежність get_connection: закрили з'єднання

──► POST /notes   тіло: {"title": "Купити хліб"}
    залежність get_connection: відкрили з'єднання
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False))
    SQL  BEGIN
    SQL  INSERT INTO notes (title, done) VALUES ('Купити хліб', 0)
    SQL  COMMIT
◄── 201 POST /notes · 71.2 мс
    залежність get_connection: закрили з'єднання

──► PATCH /notes/4   тіло: {"done": true}
    залежність get_connection: відкрили з'єднання
    залежність get_note_or_404(note_id=4)
    SQL  SELECT id, title, done FROM notes WHERE id = 4
    ендпоінт update_note(changes=NoteUpdate(title=None, done=True), note=Note(id=4, title='Купити хліб', done=False))
    SQL  SELECT id, title, done FROM notes WHERE id = 4
    SQL  BEGIN
    SQL  UPDATE notes SET title = 'Купити хліб', done = 1 WHERE id = 4
    SQL  COMMIT
◄── 200 PATCH /notes/4 · 45.3 мс
    залежність get_connection: закрили з'єднання

──► DELETE /notes/4
    залежність get_connection: відкрили з'єднання
    залежність get_note_or_404(note_id=4)
    SQL  SELECT id, title, done FROM notes WHERE id = 4
    ендпоінт delete_note(note=Note(id=4, title='Купити хліб', done=True))
    SQL  BEGIN
    SQL  DELETE FROM notes WHERE id = 4
    SQL  COMMIT
◄── 204 DELETE /notes/4 · 44.8 мс
    залежність get_connection: закрили з'єднання

──► GET /notes/7
    залежність get_connection: відкрили з'єднання
    залежність get_note_or_404(note_id=7)
    SQL  SELECT id, title, done FROM notes WHERE id = 7
    залежність get_connection: закрили з'єднання
◄── 404 GET /notes/7 · 14.6 мс
```

Час у мілісекундах у тебе буде інший. Що тут видно:

1. **`BEGIN … COMMIT`** навколо кожної зміни — це транзакція. `BEGIN` відкрив `sqlite3`, `COMMIT` — наш `conn.commit()`.
2. **Читання без транзакції в лозі**: для `SELECT` `sqlite3` не друкує `BEGIN` — він не відкриває транзакцію для читання.
3. **З'єднання закривається після відповіді**: рядок «закрили з'єднання» стоїть **нижче** `◄──`. Це звичайна залежність з `yield` — код після `yield` виконується, коли відповідь уже пішла. А при `404` — **вище**: виняток пройшов крізь `yield` раніше, ніж FastAPI сформував відповідь.
4. **`PATCH` читає нотатку двічі**: раз у `get_note_or_404`, раз у `storage.update`. Для навчального кроку це нормально. Зате `UPDATE` пише **обидві** колонки, хоч клієнт змінив лише `done`; ORM у [розділі 10](10_orm.md) запише тільки змінену.
5. **Значення підставлені в SQL** (`'Купити хліб'`). Так `sqlite3` друкує для зручності читання. Насправді команда і значення пішли в базу **окремо** — наступний розділ пояснює, чому це питання життя і смерті даних.

Тепер те, заради чого все починалось. Створюємо нотатку, зупиняємо сервер, запускаємо знову:

```text
{"id":4,"title":"Не забути паспорт","done":false}
--- перезапуск
[{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false},{"id":3,"title":"Подзвонити мамі","done":true},{"id":4,"title":"Не забути паспорт","done":false}]
```

Нотатка на місці. А в консолі під час другого старту — лише `CREATE TABLE IF NOT EXISTS` і `SELECT COUNT(*)`, без `INSERT`: таблиця вже є і не порожня, тому перші три нотатки вдруге не додались.

```text
    залежність init_db: готуємо базу під час старту сервера
    SQL  CREATE TABLE IF NOT EXISTS notes ( id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0 )
    SQL  SELECT COUNT(*) FROM notes
```

Тарас більше не втратить свої тестові нотатки.

## SQL-ін'єкція: чому `?`, а не f-рядок { #injection }

Дмитро дивиться на `conn.execute("... WHERE id = ?", (note_id,))` і думає: «Навіщо ці знаки питання? f-рядок коротший: `f"... WHERE id = {note_id}"`».

??? question "Подумай: функція видаляє нотатку за назвою: `f"DELETE FROM notes WHERE title = '{title}'"`. Що станеться, якщо користувач надішле назву `x' OR '1'='1`?"
    Підстав рядок у шаблон руками:

    ```sql
    DELETE FROM notes WHERE title = 'x' OR '1'='1'
    ```

    Лапка з тексту користувача **закрила** рядок у SQL, і решта тексту стала частиною **команди**. Умова `'1'='1'` правдива для кожного рядка — видаляться всі нотатки.

Перевіримо: [`sql_injection_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_01_sqlite_raw/sql_injection_demo.py) двічі видаляє нотатку за назвою — f-рядком (`delete_by_title_bad`) і з параметром `?` (`delete_by_title_good`), щоразу на свіжій базі в пам'яті з трьома нотатками.

```bash
python sql_injection_demo.py
```

```text
1. Звичайний текст: 'Купити молоко'
   SQL: DELETE FROM notes WHERE title = 'Купити молоко'
   delete_by_title_bad: залишилось нотаток 2 з 3
   SQL: DELETE FROM notes WHERE title = ?  значення: ('Купити молоко',)
   delete_by_title_good: залишилось нотаток 2 з 3

2. Хитрий текст: "x' OR '1'='1"
   SQL: DELETE FROM notes WHERE title = 'x' OR '1'='1'
   delete_by_title_bad: залишилось нотаток 0 з 3
   SQL: DELETE FROM notes WHERE title = ?  значення: ("x' OR '1'='1",)
   delete_by_title_good: залишилось нотаток 3 з 3
```

На звичайному тексті обидві функції поводяться однаково — тому таку помилку так легко не помітити. На хитрому f-рядок видалив **усе**, а параметр — нічого: такої назви просто немає.

Це **SQL-ін'єкція**: дані користувача стали кодом. З параметром `?` база отримує команду й значення **окремо** і ніколи не читає значення як частину команди. Лапки, `OR`, `DROP TABLE` у значенні — лише символи тексту, які порівнюють з `title`. Тест `test_quote_in_title_is_just_text` у кроці створює нотатку з назвою `x'); DROP TABLE notes; --` і перевіряє, що вона просто збереглася як текст.

!!! danger "Правило"
    Значення в SQL — **лише** через параметри: `?` у `sqlite3`, `:name` у SQLAlchemy ([розділ 9](09_engine.md)). Ніколи через f-рядок, `+` чи `.format()`. Документація `sqlite3` каже те саме: [How to use placeholders to bind values in SQL queries](https://docs.python.org/3/library/sqlite3.html#sqlite3-placeholders).

## Пошук: SQL складаємо по шматку { #search }

Метод `list` має пошук, фільтр і сторінку, і умови додаються лише ті, що задані:

```python
def list(self, search: str = "", done: bool | None = None, skip: int = 0, limit: int = 10) -> list[Note]:
    sql = "SELECT id, title, done FROM notes WHERE title LIKE ?"
    params: list[object] = [f"%{search}%"]          # % у LIKE — «будь-які символи»
    if done is not None:
        sql += " AND done = ?"
        params.append(done)
    sql += " ORDER BY id LIMIT ? OFFSET ?"
    params += [limit, skip]
    return [row_to_note(row) for row in self.conn.execute(sql, params)]
```

??? question "Подумай: тут теж є f-рядок — `f"%{search}%"`. Це не та сама ін'єкція?"
    Ні. Цей f-рядок складає **значення параметра**, а не текст команди. У команді стоїть `?`, а рядок `'%мол%'` іде окремо, як і будь-яке інше значення. Текст команди складається лише з наших власних шматків (`" AND done = ?"`), у яких немає нічого від користувача.

| Python у словнику | SQL тут |
|---|---|
| `search.lower() in n.title.lower()` | `title LIKE '%мол%'` |
| `n.done == done` | `done = 1` |
| `result[skip:skip + limit]` | `LIMIT 10 OFFSET 0` |
| порядок вставки словника | `ORDER BY id` — без нього база **не обіцяє** порядку рядків |

### Пастка: регістр кирилиці { #case-trap }

Тарас шукає `Мол` з великої літери. Відповіді того самого сервера:

```text
GET /notes?search=мол  →  [{"id":1,"title":"Купити молоко","done":false}]
GET /notes?search=Мол  →  []
```

`LIKE` у SQLite не розрізняє великі й малі літери **лише для латиниці** (ASCII). `fast` знайде `FastAPI`, а `Мол` не знайде `молоко`. Словник у розділі 7 знаходив обидва варіанти, бо порівнював через Python `.lower()`, який знає Unicode.

??? question "Подумай: що це каже про перехід зі словника на базу?"
    Що це не «те саме, але на диску». У бази свої правила: типи (немає `bool`), порівняння рядків, порядок без `ORDER BY`. PostgreSQL має `ILIKE`, який працює з кирилицею; у SQLite є лише обхідні шляхи (шукати в нижньому регістрі, окреме нормалізоване поле). Знати обмеження своєї бази — частина роботи з нею.

## Підсумок і правило { #rule }

- Дані, які мають пережити перезапуск, живуть **у базі**, а не в пам'яті процесу.
- Таблиця описується `CREATE TABLE`; CRUD — це `SELECT`, `INSERT`, `UPDATE`, `DELETE`.
- Кожна зміна — у транзакції; без `commit()` вона зникне.
- Ресурс «база готова» — один на сервер (`scope="lifespan"`); з'єднання — своє на кожен запит (`yield`).
- Значення в SQL — тільки параметрами.
- Сховище за тим самим інтерфейсом дало змогу замінити словник на базу, не торкнувшись роутера.

## Як це в Django { #django }

| Що | Django-проєкт нотаток | Тут |
|---|---|---|
| файл бази | `db.sqlite3` | `notes.db` |
| де вказано базу | `DATABASES` у `settings.py` | `NOTES_DB` або `notes.db` у `db.py` |
| хто створює таблицю | `python manage.py migrate` з `models.py` | `init_db`: `CREATE TABLE` руками |
| хто пише SQL | ORM: `Note.objects.filter(...)` | ми: `conn.execute("SELECT ...", (...))` |
| хто відкриває й закриває з'єднання | Django сам, на кожен запит | залежність `get_connection` з `yield` |
| хто робить `COMMIT` | Django сам (autocommit) | ми: `conn.commit()` |
| сирий SQL, якщо дуже треба | [`connection.cursor()`, `Note.objects.raw()`](https://docs.djangoproject.com/en/5.2/topics/db/sql/) — теж з параметрами ([Passing parameters into raw()](https://docs.djangoproject.com/en/5.2/topics/db/sql/#passing-parameters-into-raw)) | так виглядає весь цей крок |

Django дає все це «з коробки»: Дмитро ніколи не писав `CREATE TABLE` і `commit()`. FastAPI власної бази не має — ти **вибираєш** сам: `sqlite3`, SQLAlchemy, SQLModel, будь-що. Ціна свободи — більше коду. Наступні розділи показують, як бібліотеки забирають цю рутину. Як те саме влаштовано в Django — у Django-книзі: [Бази даних і ORM](https://nikoriak.dev/notes_chat_app/03_database_and_orm/).

## Порівняння з попереднім кроком { #diff }

```bash
git diff --no-index --stat examples/notes_api/api_12_project/notes_app examples/notes_api/db_01_sqlite_raw/notes_app
```

```text
 .../notes_api/db_01_sqlite_raw/notes_app/db.py     | 65 ++++++++++++++++
 .../notes_app/dependencies.py                      | 12 ++-
 .../notes_app/main.py                              | 33 +++-----
 .../notes_app/request_log.py                       |  8 ++
 .../notes_app/storage.py                           | 91 +++++++++++-----------
 5 files changed, 138 insertions(+), 71 deletions(-)
```

| Файл | Зміна |
|---|---|
| `db.py` | **новий**: `init_db` (`scope="lifespan"`) і `get_connection` (на запит) |
| `storage.py` | словник → SQL; ті самі методи |
| `dependencies.py` | `StorageDep` — на кожен запит |
| `request_log.py` | + `log_sql` |
| `main.py` | лише опис застосунку |
| `routers/notes.py`, `schemas.py` | **без змін** — їх немає у `diff` |

## Що спробувати { #try }

1. Створи нотатку в `/docs`, зупини сервер, запусти знову — нотатка на місці.
2. Закоментуй `self.conn.commit()` у `create`, створи нотатку (відповідь буде `201`!), потім `GET /notes`. Куди вона поділась? Поверни рядок.
3. Відкрий `notes.db` у [DB Browser for SQLite](https://sqlitebrowser.org/) або в базі даних свого редактора і зміни рядок там. Прочитай його через `GET /notes/{id}`.
4. Запусти `python sql_injection_demo.py` і придумай свій «хитрий» текст.
5. Порівняй `?search=Мол` і `?search=мол`.
6. Видали `notes.db` і перезапусти сервер — `init_db` створить таблицю заново.

## Перевір себе { #questions }

??? question "Чому нотатки зникали після перезапуску, а тепер — ні?"
    Раніше вони жили в словнику в пам'яті процесу, який зникає разом з процесом. Тепер — у файлі `notes.db`, який нікуди не дівається.

??? question "Що побачить клієнт, якщо в `create` забути `commit()`?"
    Відповідь `201` з новим id — бо код дійшов до `return`. Але з'єднання закриється без `COMMIT`, транзакція відкотиться, і наступний `GET` нотатки не знайде.

??? question "Чому з'єднання відкривається на кожен запит, а таблиця створюється один раз?"
    Таблицю досить створити до першого запиту — це спільна підготовка (`scope="lifespan"`). А з'єднання — це транзакція: у кожного запиту вона має бути своя, щоб зміни одночасних запитів не змішувались.

??? question "Чому `f"%{search}%"` безпечний, а `f"... WHERE title = '{title}'"` — ні?"
    Перший складає **значення**, яке йде параметром окремо від команди. Другий вставляє текст користувача **в саму команду** — і лапка з тексту може змінити її зміст.

## Що далі { #next }

**Точка росту.** SQL, написаний руками, прив'язаний до SQLite: `sqlite3.connect`, знаки `?`, `cursor.lastrowid`. А на сервері зазвичай PostgreSQL. У [розділі 9](09_engine.md) той самий SQL поїде через SQLAlchemy — адреса бази одним рядком, пул з'єднань і іменовані параметри.

Документація: [`sqlite3` — туторіал](https://docs.python.org/3/library/sqlite3.html#sqlite3-tutorial), [транзакції в `sqlite3`](https://docs.python.org/3/library/sqlite3.html#sqlite3-controlling-transactions), [залежності з `yield`](https://fastapi.tiangolo.com/uk/tutorial/dependencies/dependencies-with-yield/), [lifespan-залежності](https://fastapi.tiangolo.com/uk/advanced/lifespan/). SQL для API — запити, індекси, обмеження — у [SQL запити з прикладами: SELECT, JOIN, GROUP BY, індекси](../05_databases/sql_for_api.md).

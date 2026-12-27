---
title: "SQLAlchemy ORM: модель, сесія і select на прикладі"
description: "SQLAlchemy ORM на прикладі FastAPI: таблиця як клас з Mapped і mapped_column, сесія, select, where і order_by, оновлення однієї колонки, порівняння з Django."
---

# SQLAlchemy ORM: модель, сесія і select на прикладі

**Коротко.** ORM дає змогу працювати з базою через класи: клас – це таблиця, об'єкт – рядок, атрибут – колонка. У SQLAlchemy таблицю описують через `Mapped` і `mapped_column()`, запит складають як `select(NoteRow).where(...)`, а сесія стежить за змінами й сама пише `INSERT` та `UPDATE`.

У попередньому кроці ти писав SQL через Engine. [Простеж вставку об’єкта в іншому проєкті](../05_databases/session_lab.md) й повернися до нотаток. Що замінить виклик `INSERT` і хто тепер визначатиме момент запису?

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 10 з 24 (частина 2, крок бази 3 з 4) · [← 9. SQLAlchemy: engine і пул](09_engine.md) · [11. Alembic: міграції бази →](11_migrations.md)
> Код: [`examples/notes_api/db_03_orm`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_03_orm) — [`notes_app/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/tables.py), [`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/db.py), [`notes_app/storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/storage.py), [`notes_app/schemas.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/schemas.py).
> Теорія: [Частина V. Бази даних](../05_databases/README.md#ladder) — «сходи абстракцій» від `sqlite3` до ORM; [SQLAlchemy 2.0 async](../05_databases/sqlalchemy_async.md) — асинхронний варіант для новинного агрегатора.

> **Що ти винесеш з цього розділу.** Ти перестанеш писати SQL руками. Таблиця `notes` стане класом `NoteRow`, рядки — об'єктами з атрибутами, а запити — ланцюжками `select(...).where(...).order_by(...)`. Ти зрозумієш, чому в проєкті тепер два класи нотатки, що таке сесія і чому SQLAlchemy при `PATCH` оновлює лише змінену колонку. Усе це — з прямими паралелями з Django ORM, який Дмитро вже знає.

## Де ми зараз { #where-we-are }

Після [розділу 9](09_engine.md) нотатки в базі, а SQLAlchemy — «перекладач»: engine з пулом під час старту, з'єднання з пулу на кожен запит, SQL у `text(...)` з параметрами `:name`. Але кожну команду SQL Дмитро все ще пише сам, а кожен рядок результату руками перетворює на `Note` функцією `row_to_note`.

## Історія: «Додай поле — перепиши все» { #story }

Тарас просить: «Можна, щоб у нотатки був ще й текст, не лише заголовок?» Дмитро відкриває `storage.py` і рахує, що доведеться змінити: `CREATE TABLE`, `SELECT` у `list`, `SELECT` у `get`, `INSERT ... RETURNING`, `UPDATE`, `row_to_note`. Шість місць на одне поле. І в кожному можна помилитись так, що дізнаєшся лише під час запиту.

??? question "Подумай: у Django Дмитро додав би поле одним рядком у `models.py`. Як Django обходиться без усіх цих SQL-команд?"
    Таблиця в Django — це **клас** `class Note(models.Model)`, колонки — його атрибути. Django сам складає з класу і `CREATE TABLE`, і кожен `SELECT`, `INSERT`, `UPDATE`. А результати повертає не рядками, а **об'єктами** `Note` з атрибутами `note.title`, `note.done`.

    Такий підхід зветься **ORM** — Object-Relational Mapping, «відображення між об'єктами і таблицями». SQLAlchemy має свій ORM — і він працює в будь-якому Python-проєкті, не лише в Django.

Саме цей крок — додати поле — чекає нас у [розділі 11](11_migrations.md). А тут спершу переведемо сховище на ORM, щоб поле справді додавалось одним рядком.

## Ідея: картотека з бланками { #idea }

У шафі з картотекою з [розділу 8](08_raw_sql.md#idea) кожна картка заповнюється від руки. ORM — це **бланк**: надрукована форма з полями «Номер», «Заголовок», «Виконано». Описав бланк один раз — і кожна нова картка має ті самі поля, у тому самому порядку. А архіваріус (SQLAlchemy) сам знає, як перенести бланк у шафу і як дістати його назад.

Бланк — це клас. Заповнений бланк — об'єкт. Шухляда — таблиця.

## Теорія: клас = таблиця { #theory-model }

[`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/tables.py):

```python
class Base(DeclarativeBase):
    """Спільний предок усіх таблиць: Base.metadata знає про кожну."""


class NoteRow(Base):
    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(primary_key=True)          # INTEGER PRIMARY KEY — номер дає база
    title: Mapped[str] = mapped_column(String(100))             # VARCHAR(100) NOT NULL: не Optional → NOT NULL
    done: Mapped[bool] = mapped_column(default=False)           # BOOLEAN NOT NULL
```

Поруч — те саме в Django:

```python
class Note(models.Model):
    title = models.CharField(max_length=100)
    done = models.BooleanField(default=False)
```

| Що | Django | SQLAlchemy |
|---|---|---|
| предок | `models.Model` | свій `Base(DeclarativeBase)` |
| назва таблиці | автоматично: `<app>_note` | явно: `__tablename__ = "notes"` |
| `id` | додається сам | пишемо явно: `primary_key=True` |
| рядок до 100 символів | `CharField(max_length=100)` | `Mapped[str]` + `String(100)` |
| bool з замовчуванням | `BooleanField(default=False)` | `Mapped[bool]` + `default=False` |
| може бути порожнім | `null=True` | <code>Mapped[str &#124; None]</code> — сам тип вирішує `NULL` / `NOT NULL` |

`Mapped[...]` — анотація типу, як у Pydantic. SQLAlchemy бере з неї тип колонки і чи може вона бути `NULL`, а редактор знає, що `row.title` — це `str`. Детально: [Declaring Mapped Classes](https://docs.sqlalchemy.org/en/20/tutorial/metadata.html#declaring-mapped-classes). Як те саме описано в Django — [Моделі Django](https://nikoriak.dev/notes_chat_app/03_database_and_orm/django_models/) у Django-книзі.

```mermaid
erDiagram
    notes {
        INTEGER id PK "primary_key=True"
        VARCHAR title "String(100), NOT NULL"
        BOOLEAN done "default=False, NOT NULL"
    }
```

### `NoteRow` ≠ `Note` { #two-classes }

??? question "Подумай: у `schemas.py` вже є `Note(BaseModel)` з тими самими полями `id`, `title`, `done`. Навіщо ще один клас?"
    Бо в них різна робота. `NoteRow` описує, як дані **лежать у базі**. `Note` — що клієнт **отримує в JSON**. Сьогодні поля збігаються. Завтра в таблиці з'явиться `user_id` або `password_hash`, якого клієнт бачити не повинен, — і саме межа між двома класами не дасть йому витекти у відповідь.

| | `NoteRow` (`tables.py`) | `Note` (`schemas.py`) |
|---|---|---|
| бібліотека | SQLAlchemy | Pydantic |
| описує | як дані **лежать у базі** | що клієнт **бачить у JSON** |
| хто створює | сесія, коли читає рядок з бази | сховище з `NoteRow` |
| аналог у Django | модель `models.Model` | серіалізатор DRF |

У новинному агрегаторі те саме: `NewsRow` і `NewsItem` — розділ [SQLAlchemy: створити таблицю й підключити PostgreSQL](../tutorials/03_sqlalchemy_alembic/engine_and_table.md).

## Теорія: таблиця з класу — `create_all` { #theory-create-all }

```python
Base.metadata.create_all(engine)       # CREATE TABLE для кожного класу, якого ще немає в базі
```

`Base.metadata` — каталог усіх класів-нащадків `Base`. `create_all` проходить по ньому і для кожної **відсутньої** таблиці виконує `CREATE TABLE`.

??? question "Подумай: таблиця вже є, а ти додав у `NoteRow` нове поле. Що зробить `create_all`?"
    **Нічого.** `create_all` створює лише таблиці, яких немає. Змінювати існуючі він не вміє: нової колонки в базі не буде, і перший же `SELECT` з новою колонкою впаде з помилкою `no such column`. Для змін схеми потрібні **міграції** — [розділ 11](11_migrations.md).

## Теорія: сесія — робоче місце з об'єктами { #theory-session }

[`db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/db.py):

```python
def get_engine() -> Iterator[Engine]:                          # ОДИН раз під час старту
    engine = create_engine(os.environ.get("DATABASE_URL", "sqlite:///notes.db"))
    Base.metadata.create_all(engine)
    with Session(engine) as session:                           # перші нотатки, якщо таблиця порожня
        if session.scalar(select(func.count()).select_from(NoteRow)) == 0:
            session.add_all([NoteRow(title=title, done=done) for title, done in FIRST_NOTES])
            session.commit()
    try:
        yield engine
    finally:
        engine.dispose()


def get_session(engine: EngineDep) -> Iterator[Session]:      # НА КОЖЕН запит
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
```

**Сесія** (`Session`) — «робочий стіл» одного запиту. Ти:

- кладеш на нього нові об'єкти — `session.add(row)`;
- дістаєш з бази існуючі — `session.get(...)`, `session.scalars(select(...))`;
- змінюєш атрибути завантажених об'єктів — `row.done = True`;
- позначаєш на видалення — `session.delete(row)`;
- а `session.commit()` перетворює все це на `INSERT`, `UPDATE`, `DELETE` і зберігає **однією транзакцією**.

Закрив сесію без `commit()` — усе, що було на столі, згрібається в кошик (відкат).

Так само будову показує [офіційний туторіал FastAPI](https://fastapi.tiangolo.com/tutorial/sql-databases/#create-a-session-dependency): engine один, сесія — залежність з `yield` на кожен запит. Туторіал використовує SQLModel — це SQLAlchemy і Pydantic в одному класі; `Session`, `select`, `commit` там ті самі.

## Теорія: запити — методи замість тексту { #theory-select }

| Дія | Розділ 9: SQL | Розділ 10: ORM | Django ORM |
|---|---|---|---|
| список з пошуком | `SELECT ... WHERE title LIKE :pattern` | `select(NoteRow).where(NoteRow.title.contains(search))` | `Note.objects.filter(title__contains=search)` |
| фільтр | `AND done = :done` | `.where(NoteRow.done == done)` | `.filter(done=done)` |
| порядок, сторінка | `ORDER BY id LIMIT :limit OFFSET :skip` | `.order_by(NoteRow.id).offset(skip).limit(limit)` | `.order_by("id")[skip:skip + limit]` |
| одна за id | `SELECT ... WHERE id = :id` | `session.get(NoteRow, note_id)` | `Note.objects.get(pk=note_id)` |
| створити | `INSERT ... RETURNING` | `session.add(NoteRow(...))` + `commit()` | `Note.objects.create(...)` |
| змінити | `UPDATE notes SET ...` | `row.done = True` + `commit()` | `note.done = True; note.save()` |
| видалити | `DELETE FROM notes WHERE id = :id` | `session.delete(row)` + `commit()` | `note.delete()` |

??? question "Подумай: `NoteRow.title.contains(search)` — це перевірка в Python, яка поверне `True` чи `False`?"
    Ні. `NoteRow.title` — не рядок, а **опис колонки**. Оператори над ним (`==`, `.contains()`, `.desc()`) не обчислюють результат, а будують **шматок SQL**. Тому `NoteRow.done == done` не дає `True`/`False`, а дає `notes.done = :done_1`. Запит виконається лише тоді, коли його передадуть сесії: `session.scalars(query)`.

    У Django схоже: `Note.objects.filter(...)` теж не йде в базу одразу — `QuerySet` ледачий.

Поки досить двох способів отримати результат: `session.scalars(запит)` — список об'єктів, `session.get(Клас, id)` — один об'єкт або `None`. Решту Дмитро розбирає нижче, у [«Глибше»](#deeper), коли основний шлях уже працює.

## Зміна в коді: `storage.py` { #change-storage }

[`storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/storage.py) — той самий клас з тими самими методами, але без жодного рядка SQL:

```python
class NoteStorage:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list(self, search: str = "", done: bool | None = None, skip: int = 0, limit: int = 10) -> list[Note]:
        query = select(NoteRow).where(NoteRow.title.contains(search))
        if done is not None:
            query = query.where(NoteRow.done == done)
        query = query.order_by(NoteRow.id).offset(skip).limit(limit)
        return [Note.model_validate(row) for row in self.session.scalars(query)]

    def get(self, note_id: int) -> Note | None:
        row = self.session.get(NoteRow, note_id)
        return Note.model_validate(row) if row else None

    def create(self, data: NoteCreate) -> Note:
        row = NoteRow(**data.model_dump())
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return Note.model_validate(row)

    def update(self, note_id: int, changes: dict) -> Note:
        row = self.session.get(NoteRow, note_id)
        for field, value in changes.items():          # changes = {"done": True} — лише те, що надіслав клієнт
            setattr(row, field, value)                # row.done = True
        self.session.commit()
        self.session.refresh(row)
        return Note.model_validate(row)

    def delete(self, note_id: int) -> None:
        self.session.delete(self.session.get(NoteRow, note_id))
        self.session.commit()
```

| Що | Що робить |
|---|---|
| `query = query.where(...)` | запит складається по шматку, як рядок SQL у розділах 8–9, але з методів |
| `session.scalars(query)` | виконати запит і віддати об'єкти `NoteRow` |
| `session.get(NoteRow, id)` | знайти за первинним ключем; немає — `None` |
| `NoteRow(**data.model_dump())` | модель Pydantic → об'єкт таблиці; нове поле в обох класах пройде само |
| `session.refresh(row)` | після `commit()` перечитати рядок з бази (id уже видано) |
| `setattr(row, field, value)` | змінити атрибут — SQLAlchemy запам'ятає, що саме змінилось |

### `from_attributes`: об'єкт ORM → модель Pydantic { #from-attributes }

Pydantic за замовчуванням читає поля зі **словника** (`data["title"]`). А `NoteRow` — об'єкт з атрибутами (`row.title`). Щоб `Note.model_validate(row)` спрацював, у моделі вмикаємо `from_attributes` — у [`schemas.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/schemas.py) додався один рядок:

```python
class Note(BaseModel):
    model_config = ConfigDict(from_attributes=True)     # читати поля з атрибутів об'єкта: row.id, row.title
    id: int
    title: str
    done: bool
```

Без нього Pydantic відмовить:

```text
Input should be a valid dictionary or instance of N [type=model_type, input_value=NoteRow(id=1, title='a', done=False), input_type=NoteRow]
```

Документація: [Arbitrary class instances](https://docs.pydantic.dev/latest/concepts/models/#arbitrary-class-instances). У DRF ту саму роботу робить `ModelSerializer`: читає поля з об'єкта моделі Django.

## Результат: SQL пише SQLAlchemy { #result }

З папки `examples/notes_api/db_03_orm` (бібліотеки ті самі, що в розділі 9):

```bash
fastapi dev
```

Справжній лог тих самих запитів:

```text
INFO:     Waiting for application startup.
    залежність get_engine: створюємо engine під час старту сервера
    адреса бази(url='sqlite:///notes.db')
    SQL  PRAGMA main.table_info("notes")
    SQL  PRAGMA temp.table_info("notes")
    SQL  CREATE TABLE notes ( id INTEGER NOT NULL, title VARCHAR(100) NOT NULL, done BOOLEAN NOT NULL, PRIMARY KEY (id) )
    SQL  COMMIT
    SQL  SELECT count(*) AS count_1 FROM notes
    SQL  INSERT INTO notes (title, done) VALUES (?, ?) RETURNING id   параметри: ('Купити молоко', 0)
    SQL  INSERT INTO notes (title, done) VALUES (?, ?) RETURNING id   параметри: ('Вивчити FastAPI', 0)
    SQL  INSERT INTO notes (title, done) VALUES (?, ?) RETURNING id   параметри: ('Подзвонити мамі', 1)
    SQL  COMMIT
INFO:     Application startup complete.

──► GET /notes?search=мол
    залежність get_session: відкрили сесію
    ендпоінт list_notes(page=Pagination(skip=0, limit=10), search='мол', done=None)
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE (notes.title LIKE '%' || ? || '%') ORDER BY notes.id LIMIT ? OFFSET ?   параметри: ('мол', 10, 0)
◄── 200 GET /notes?search=мол · 25.0 мс
    залежність get_session: закриваємо сесію

──► POST /notes   тіло: {"title": "Купити хліб"}
    залежність get_session: відкрили сесію
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False))
    SQL  INSERT INTO notes (title, done) VALUES (?, ?)   параметри: ('Купити хліб', 0)
    SQL  COMMIT
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
◄── 201 POST /notes · 53.2 мс
    залежність get_session: закриваємо сесію

──► PATCH /notes/4   тіло: {"done": true}
    залежність get_session: відкрили сесію
    залежність get_note_or_404(note_id=4)
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
    ендпоінт update_note(changes=NoteUpdate(title=None, done=True), note=Note(id=4, title='Купити хліб', done=False))
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
    SQL  UPDATE notes SET done=? WHERE notes.id = ?   параметри: (1, 4)
    SQL  COMMIT
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
◄── 200 PATCH /notes/4 · 32.1 мс
    залежність get_session: закриваємо сесію

──► DELETE /notes/4
    залежність get_session: відкрили сесію
    залежність get_note_or_404(note_id=4)
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
    ендпоінт delete_note(note=Note(id=4, title='Купити хліб', done=True))
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
    SQL  DELETE FROM notes WHERE notes.id = ?   параметри: (4,)
    SQL  COMMIT
◄── 204 DELETE /notes/4 · 28.1 мс
    залежність get_session: закриваємо сесію
```

Що тут видно:

1. **`create_all` спершу питає**, чи таблиця вже є (`PRAGMA table_info`), і лише тоді виконує `CREATE TABLE` — складений з класу `NoteRow`: `VARCHAR(100)` з `String(100)`, `BOOLEAN` з `Mapped[bool]`, `NOT NULL`, бо типи без `None`.
2. **`'мол'` пішло параметром**: `LIKE '%' || ? || '%'` — SQLAlchemy склеює `%` з параметром у самому SQL. ORM захищає від ін'єкції сам, як і Django ORM.
3. **`POST`: `INSERT`, `COMMIT`, а потім `SELECT`** — це `session.refresh(row)` перечитав щойно збережений рядок.

??? question "Подумай: у розділах 8–9 `PATCH` з тілом `{"done": true}` давав `UPDATE notes SET title = ?, done = ?`. Що в лозі тепер і чому?"
    `UPDATE notes SET done=? WHERE notes.id = ?` — лише одна колонка. Сесія стежить за кожним завантаженим об'єктом і пам'ятає, які атрибути змінились після завантаження. Ми змінили тільки `row.done` — і в `UPDATE` потрапила тільки `done`. Ми не писали для цього жодного рядка: ORM сам знає, що змінилось.

Той самий `PATCH /notes/4` з лога, крок за кроком — що в цю мить лежить на «робочому столі» сесії:

```mermaid
flowchart TD
    subgraph S1["session.get(NoteRow, 4)"]
        direction LR
        a1["SELECT ... WHERE<br>notes.id = 4"] --> a2["row: id=4, 'Купити хліб'<br>done=False"]
    end
    subgraph S2["setattr(row, 'done', True)"]
        direction LR
        b1["row.done = True"] --> b2["сесія запам'ятала:<br>змінено done"]
    end
    subgraph S3["session.commit()"]
        direction LR
        c1["UPDATE notes SET done=?<br>параметри: (1, 4)"] --> c2["COMMIT"]
    end
    subgraph S4["session.refresh(row)"]
        direction LR
        d1["SELECT ... WHERE<br>notes.id = 4"] --> d2["Note(id=4, done=True)<br>→ JSON 200"]
    end
    S1 --> S2 --> S3 --> S4
    class a1,a2,b1,d1 step;
    class b2 warning;
    class c1,c2 step;
    class d2 success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

### Пастка: id без `AUTOINCREMENT` повторюються { #id-reuse }

Таблиця з розділу 8 мала `INTEGER PRIMARY KEY AUTOINCREMENT`. Таблиця, яку створив `create_all`, — просто `INTEGER NOT NULL ... PRIMARY KEY (id)`. Різниця видна, якщо створити нотатку, видалити її і створити ще одну (вивід на свіжій базі):

```text
розділ 8, db_01_sqlite_raw (AUTOINCREMENT):     розділ 10, db_03_orm (без AUTOINCREMENT):
POST   → {"id":4,"title":"Не забути паспорт"}    POST   → {"id":4,"title":"А"}
DELETE /notes/4 → 204                           DELETE /notes/4 → 204
POST   → {"id":5,"title":"Знову"}               POST   → {"id":4,"title":"Б"}
```

Без `AUTOINCREMENT` SQLite видає «найбільший наявний id + 1», тож номер щойно видаленої останньої нотатки повертається. З `AUTOINCREMENT` SQLite пам'ятає всі видані номери ([SQLite Autoincrement](https://www.sqlite.org/autoinc.html)). PostgreSQL номери не повторює ніколи.

??? question "Подумай: чим це небезпечно для API?"
    Клієнт Тараса закешував «нотатку 4 — Купити хліб». Її видалили, створили іншу — і за адресою `/notes/4` тепер зовсім інша нотатка. Тому id не можна вважати «лічильником створених нотаток» чи гарантією, що це «та сама» нотатка, якщо вона могла бути видалена.

## Подивитись очима: сторінка `/` { #debug-page }

Тарас дивиться на лог вище і чесно каже: «Я гублюсь. Де тут мій запит, а де SQL? І чому одна нотатка — три команди?» Лог правильний, але це суцільний текст: щоб зрозуміти один запит, треба прочитати двадцять рядків.

Це як чек із супермаркету проти схеми торгового залу. Чек каже все, але рядками. А на схемі одразу видно, через які відділи ти пройшов і де зупинився.

Таку схему для кожного запиту малює сторінка `/` кроку. У папці [`db_03_orm`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_03_orm) запусти `fastapi dev` і відкрий http://127.0.0.1:8000/. Якщо на Windows сервер падає з `DLL load failed while importing _cache_key_cy`, — розв'язок і запуск через WSL у [розділі 9](09_engine.md#result).

Ліворуч — звичайний застосунок нотаток: додати, знайти, відфільтрувати, позначити виконаною (галочка), перейменувати (подвійний клік), видалити. Кожна дія — запит до того самого API, що в `/docs`. Праворуч — **шлях цього запиту**:

```text
1 HTTP-запит → 2 FastAPI: маршрут → 3 Pydantic: вхід → 4 Залежності → 5 Ендпоінт → 6 Сховище → SQLAlchemy → 7 База → 8 Pydantic: вихід → JSON
```

Шари, які запит пройшов, зелені. Шар, де він зупинився, червоний. Під смужкою три панелі: ① запит (метод, адреса, тіло), ② що виконав сервер (залежності, ендпоінт, кожен SQL з параметрами), ③ відповідь (статус, час, JSON). Блок «А що буде, якщо…» сам надсилає хибні запити, щоб ти побачив, де вони зупиняються.

??? question "Подумай: `POST` з порожнім заголовком `{"title": ""}`. До якого шару він дійде і скільки SQL виконає?"
    До Pydantic: `title` має `min_length=1`, тож ендпоінт не викликається і SQL нуль. Але сесію вже відкрили: залежність `get_session` FastAPI готує ще до того, як перевірить тіло. Справжні кроки — нижче.

Справжні кроки чотирьох запитів з консолі (сторінка показує те саме):

```text
201 POST /notes  тіло: {"title": "Купити хліб"}
    залежність get_session: відкрили сесію
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False))
    SQL  INSERT INTO notes (title, done) VALUES (?, ?)   параметри: ('Купити хліб', 0)
    SQL  COMMIT
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (4,)
    залежність get_session: закриваємо сесію

422 POST /notes  тіло: {"title": ""}
    залежність get_session: відкрили сесію
    залежність get_session: закриваємо сесію

404 GET /notes/999
    залежність get_session: відкрили сесію
    залежність get_note_or_404(note_id=999)
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (999,)
    залежність get_session: закриваємо сесію

404 GET /nothing
    (жодного кроку: FastAPI відповів сам)
```

Що з цього видно:

| Запит | Де зупинився | SQL |
|---|---|---|
| `POST {"title": "Купити хліб"}` | дійшов до кінця | 3: `INSERT`, `COMMIT`, `SELECT` (це `session.refresh(row)`) |
| `POST {"title": ""}` | Pydantic: `min_length=1` | 0: сесію вже відкрили, але ендпоінт не викликався |
| `GET /notes/999` | залежність `get_note_or_404` | 1: шукала в базі, не знайшла → 404 |
| `GET /nothing` | маршрут | 0: наш код не викликався взагалі |

Ті самі чотири запити так, як їх фарбує сторінка: зелений — шар пройдено, червоний — тут запит зупинився.

```mermaid
flowchart TD
    subgraph R1["201 POST /notes · 'Купити хліб'"]
        direction LR
        p1["маршрут"] --> p2["get_session<br>Pydantic: вхід"] --> p3["create_note"] --> p4["INSERT, COMMIT,<br>SELECT → id=4"]
    end
    subgraph R2["422 POST /notes · ''"]
        direction LR
        q1["маршрут"] --> q2["get_session"] --> q3["Pydantic: вхід<br>min_length=1"]
    end
    subgraph R3["404 GET /notes/999"]
        direction LR
        r1["маршрут"] --> r2["get_session"] --> r3["get_note_or_404<br>SELECT id=999"]
    end
    subgraph R4["404 GET /nothing"]
        direction LR
        s1["маршрут<br>не знайдено"]
    end
    R1 --> R2 --> R3 --> R4
    class p1,p2,p3,p4,q1,q2,r1,r2 success;
    class q3,r3,s1 error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

??? question "Подумай: обидва запити повернули 404. Як клієнт відрізнить «немає адреси» від «немає нотатки»?"
    За статусом — ніяк. Різниця в тілі: `{"detail": "Not Found"}` дає сам FastAPI, а `{"detail": "Нотатку 999 не знайдено"}` — наша залежність `get_note_or_404`. На сторінці це видно ще й за кроками: у першому випадку їх немає зовсім, у другому є `SELECT`.

Як це зроблено. `routers/notes.py` не змінився ані рядком. `request_log.py` і так збирав кроки запиту для консолі; тепер він ще й пам'ятає останні 50 запитів і ставить у відповідь заголовок `X-Trace-Id` — номер запиту. `debug_page.py` віддає сторінку `/` і кроки запиту за цим номером (`/debug/traces/{id}`). У `/docs` цих адрес не видно: це інструмент для тебе, а не частина API нотаток.

## Глибше: сесії й результати запитів { #deeper }

Нотатки вже працюють через ORM. Якщо читаєш уперше, можеш перейти до [меж ORM](#limits) і повернутися сюди, коли натрапиш на `sessionmaker` чи `execute` в чужому коді.

### Чому `PATCH` читає ту саму нотатку двічі { #identity-map }

Тарас знову дивиться в [лог проєкту](#result) і знаходить у `PATCH /notes/4` два однакові `SELECT`, ще до `UPDATE`:

— Ти щойно прочитав нотатку 4. Навіщо питати базу вдруге?

Дмитро теж здивований: він читав, що сесія пам'ятає завантажені об'єкти. Це правда. У сесії є **identity map** — «один рядок таблиці = один об'єкт». Повторний `session.get` з тим самим id повертає той самий об'єкт без SQL. Але є умова, і Дмитро перевіряє її на SQLAlchemy 2.1.10:

```text
тримаємо рядок у змінній: той самий об'єкт: True | SELECT: 1
об'єктів у сесії після функції: 0
рядок ніхто не тримає | SELECT: 2
```

??? question "Подумай: `NoteStorage.get` повертає `Note.model_validate(row)`. Що стається з самим `row`, коли метод закінчився?"
    На нього більше ніхто не посилається. Сесія тримає незмінені об'єкти **слабким** посиланням: пам'ятає, поки об'єкт потрібен комусь іще. Метод повернув Pydantic-модель, `row` зник з пам'яті, і наступний `session.get` чесно йде в базу.

Тобто залежність `get_note_or_404` прочитала рядок, віддала копію-`Note` і відпустила його, а `storage.update` читає наново. Для API нотаток це дешевий `SELECT` за первинним ключем, і чиста межа «назовні йдуть лише моделі Pydantic» варта його. А змінений, ще не збережений об'єкт сесія не відпустить: його вона тримає міцно до `commit()`.

### `sessionmaker`: фабрика сесій { #sessionmaker }

У нашому кроці сесію відкривають у двох місцях: `get_engine` (перші нотатки) і `get_session` (кожен запит). В обох — просто `Session(engine)`. Поки сесія не має жодних налаштувань, цього досить.

А тепер Дмитро хоче, щоб після `commit()` об'єкти не «забували» свої атрибути: `Session(engine, expire_on_commit=False)`. Це треба дописати в кожне місце, де відкривається сесія. Забув в одному — і одна частина застосунку поводиться інакше, ніж решта.

Згадай кав'ярню: бариста не налаштовує кавомашину перед кожною чашкою. Помел і температуру задали **один раз**, а далі машина робить скільки завгодно однакових чашок. Така «машина для сесій» у SQLAlchemy — **фабрика** `sessionmaker`.

Перш ніж міняти проєкт, Дмитро перевіряє фабрику в лабораторії ([`05_sessionmaker.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/05_sessionmaker.py)). Фабрика створюється один раз, поруч з engine, а залежність бере з неї нову сесію на кожен запит:

=== "Синхронно"

    ```python
    from sqlalchemy.orm import sessionmaker

    SessionLocal = sessionmaker(sync_engine, expire_on_commit=False)          # фабрика: створюється один раз


    def get_session() -> Iterator[Session]:
        """Нова сесія на кожен запит; після відповіді with закриває її (незбережене відкотиться)."""
        with SessionLocal() as session:
            yield session


    @app.post("/notes", status_code=201)
    def create_note(data: NoteIn, session: SessionDep) -> NoteOut:
        """Django: Note.objects.create(title=...). Після commit() поля читаються з пам'яті."""
        note = Note(title=data.title)
        session.add(note)
        session.commit()
        return NoteOut.model_validate(note)
    ```

=== "Асинхронно"

    ```python
    from sqlalchemy.ext.asyncio import async_sessionmaker

    AsyncSessionLocal = async_sessionmaker(async_engine, expire_on_commit=False)


    async def get_async_session() -> AsyncIterator[AsyncSession]:
        async with AsyncSessionLocal() as session:
            yield session


    @app.get("/notes/async")
    async def list_notes_async(session: AsyncSessionDep) -> list[NoteOut]:
        notes = (await session.scalars(select(Note).order_by(Note.id))).all()
        return [NoteOut.model_validate(n) for n in notes]
    ```

Для порівняння в тому самому застосунку є ще залежність без фабрики, `get_plain_session` з `Session(sync_engine)`, і службовий ендпоінт `GET /factory`, який показує обидві сесії ([`sessionmaker_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/sessionmaker_sqlite.txt)):

```text
──► GET /factory
◄── 200 · SQL-запитів: 0
    {
      "Session(engine)": "Session",
      "SessionLocal()": "Session",
      "expire_on_commit": {"Session(engine)": true, "SessionLocal()": false}
    }
```

`SessionLocal()` дає **звичайну** `Session`, той самий клас, що й `Session(engine)`. Різниця лише в налаштуваннях: `expire_on_commit` у фабричної сесії вже `False`.

А що це налаштування змінює для API? Дмитро створює дві нотатки: першу через фабричну сесію (`POST /notes`), другу через `Session(engine)` (`POST /notes/plain`, код той самий):

```text
──► POST /notes   тіло: {"title": "Купити молоко"}
    SQL  BEGIN (implicit)
    SQL  INSERT INTO notes (title) VALUES (?)
    SQL  [generated in 0.00011s] ('Купити молоко',)
    SQL  COMMIT
◄── 201 · SQL-запитів: 1
    {"title": "Купити молоко", "id": 1}

──► POST /notes/plain   тіло: {"title": "Вивчити FastAPI"}
    SQL  BEGIN (implicit)
    SQL  INSERT INTO notes (title) VALUES (?)
    SQL  [cached since 0.01511s ago] ('Вивчити FastAPI',)
    SQL  COMMIT
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title 
         FROM notes 
         WHERE notes.id = ?
    SQL  [generated in 0.00014s] (2,)
    SQL  ROLLBACK
◄── 201 · SQL-запитів: 2
    {"title": "Вивчити FastAPI", "id": 2}
```

Відповідь однакова, а ціна різна: 1 SQL проти 2. Після `commit()` сесія з `expire_on_commit=True` (так за замовчуванням у `Session(engine)`) позначає атрибути об'єкта застарілими. `NoteOut.model_validate(note)` читає `note.title`, і сесія йде в базу по свіжий рядок: нова транзакція, `SELECT … WHERE notes.id = ?`, а наприкінці запиту `ROLLBACK`, бо після нього вже ніхто не комітив. Сесія, яка закрилась без `commit()`, закінчується `ROLLBACK` — так само, як з'єднання з [розділу 9](09_engine.md#theory-echo).

Асинхронний варіант (`async_sessionmaker`, `async with`, `await`) поводиться так само:

=== "SQLite"

    ```text
    ──► GET /notes/async
        SQL  BEGIN (implicit)
        SQL  SELECT notes.id, notes.title 
             FROM notes ORDER BY notes.id
        SQL  [generated in 0.00034s] ()
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [{"title": "Купити молоко", "id": 1}, {"title": "Вивчити FastAPI", "id": 2}]
    ```

=== "PostgreSQL"

    ```text
    ──► GET /notes/async
        SQL  select pg_catalog.version()
        SQL  [raw sql] ()
        SQL  select current_schema()
        SQL  [raw sql] ()
        SQL  show standard_conforming_strings
        SQL  [raw sql] ()
        SQL  BEGIN (implicit)
        SQL  SELECT notes.id, notes.title 
             FROM notes ORDER BY notes.id
        SQL  [generated in 0.00009s] ()
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [{"title": "Купити молоко", "id": 1}, {"title": "Вивчити FastAPI", "id": 2}]
    ```

Async-ендпоінт бачить обидві нотатки, записані синхронними сесіями: обидва engine дивляться в одну базу. На PostgreSQL перед `BEGIN` — три службові запити: це перше з'єднання async-engine, як у [розділі 9](09_engine.md#theory-echo). Асинхронні сесії знадобляться новинному агрегатору в [SQLAlchemy 2.0 async](../05_databases/sqlalchemy_async.md).

```mermaid
graph LR
    F["SessionLocal = sessionmaker(engine,<br>expire_on_commit=False)"]
    F -->|"SessionLocal()"| S1["сесія запиту 1<br>expire_on_commit=False"]
    F -->|"SessionLocal()"| S2["сесія запиту 2<br>expire_on_commit=False"]
    F -->|"SessionLocal()"| S3["сесія перших нотаток<br>expire_on_commit=False"]
    class F warning;
    class S1,S2,S3 success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

#### Пастка: одне ім'я для фабрики і сесії { #sessionmaker-name }

Дмитро хоче перевіряти з'єднання з базою ще під час старту і пише на рівні модуля «швидку перевірку», а потім — залежність. Обидва рядки здаються охайними, бо ім'я одне й те саме:

??? question "Подумай: що відповість ендпоінт, який бере сесію з цієї залежності?"
    ```python
    session = sessionmaker(sync_engine)
    with quiet(), session() as session:     # «перевірити з'єднання під час старту»; після цього рядка session — вже сесія
        pass


    def get_session_module_name() -> Iterator[Session]:
        with session() as s:                # session тут — сесія з рядка вище, а не фабрика
            yield s
    ```

    `quiet()` лише вимикає друк SQL. Ендпоінт `GET /a` бере сесію з `get_session_module_name`, і на **кожен** запит відповідає так:

    ```text
    ──► GET /a
        помилка в ендпоінті: TypeError: 'Session' object is not callable
    ◄── 500 · SQL-запитів: 0
        Internal Server Error
    ```

    `with session() as session` взяв фабрику, зробив з неї сесію і **поклав сесію в те саме ім'я**. Фабрики більше немає, а сесію викликати як функцію не можна. Застосунок при цьому стартує без помилок: падає лише залежність, коли приходить перший запит.

А якщо перейменувати змінну всередині залежності на те саме `session` — `with session() as session: yield session`, — помилка інша, але теж на кожен запит (`GET /b`):

```text
──► GET /b
    помилка в ендпоінті: UnboundLocalError: cannot access local variable 'session' where it is not associated with a value
◄── 500 · SQL-запитів: 0
    Internal Server Error
```

Python бачить у функції присвоєння `as session` і вважає `session` **локальною** змінною на всю функцію. Тож `session()` праворуч звертається до локальної змінної, якій ще нічого не присвоєно.

```mermaid
flowchart TD
    subgraph A["session = sessionmaker(engine)"]
        direction LR
        a1["session"] --> a2["фабрика"]
    end
    subgraph B["with session() as session"]
        direction LR
        b1["session()"] --> b2["нова Session"] --> b3["session —<br>тепер сесія"]
    end
    subgraph C["GET /a: session() у залежності"]
        direction LR
        c1["Session<br>викликати не можна"] --> c2["TypeError<br>→ 500"]
    end
    A --> B --> C
    class a1,a2,b1,b2 step;
    class b3 warning;
    class c1,c2 error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Тому фабрику називають інакше, ніж сесію: `SessionLocal`, `session_factory`.

### `execute` чи `scalars`: що повертає запит { #scalars }

У [розділі 9](09_engine.md) Дмитро виконував усе через `execute`. Тепер у `storage.py` список нотаток — `session.scalars(query)`. Чому не звичне `execute`? Дмитро перевіряє це там, де помилка болить найбільше: в ендпоінті з `response_model`. У лабораторії ([`08_results.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/08_results.py)) три нотатки, а ендпоінт обіцяє віддати `list[NoteOut]`:

```python
@app.get("/notes/rows")
def notes_rows(session: SessionDep) -> list[NoteOut]:
    rows = session.execute(select(NoteRow)).all()
    show("execute().all()", rows)
    print("    rows[0]:", rows[0], "| тип:", type(rows[0]).__name__, "| rows[0][0]:", rows[0][0])
    return rows                                           # Row не має id і title → відповідь не пройде перевірку
```

`show(...)` друкує, що отримав Python в ендпоінті, ще до того, як FastAPI перетворить це на JSON ([`results_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/results_sqlite.txt)):

```text
──► GET /notes/rows
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done 
         FROM notes
    SQL  [generated in 0.00009s] ()
    у Python (execute().all()): [(NoteRow(id=1, title='Купити молоко'),), (NoteRow(id=2, title='Вивчити FastAPI'),), (NoteRow(id=3, title='Подзвонити мамі'),)]
    rows[0]: (NoteRow(id=1, title='Купити молоко'),) | тип: Row | rows[0][0]: NoteRow(id=1, title='Купити молоко')
    SQL  ROLLBACK
    помилка в ендпоінті: ResponseValidationError: 6 validation errors:
        перша: missing ('response', 0, 'id') — Field required
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

Бачиш кому в `(NoteRow(...),)`? Це кортеж з одного елемента. `execute` завжди повертає **рядки** (`Row`), як таблиця з колонками, навіть коли колонка одна. Нотатка лежить усередині рядка, як лист у конверті. SQL відпрацював правильно, а клієнт отримав `500`: Pydantic шукав у кожному елементі `id` і `title` і не знайшов їх на конверті — по дві помилки на кожну з трьох нотаток, разом шість.

`scalars()` розпечатує конверти: бере з кожного рядка **перший** елемент. Ендпоінт `GET /notes` робить це обома способами:

```python
show("execute(...).scalars().all()", session.execute(select(NoteRow).order_by(NoteRow.id)).scalars().all())
notes = session.scalars(select(NoteRow).order_by(NoteRow.id)).all()   # те саме коротше
```

```text
──► GET /notes
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done 
         FROM notes ORDER BY notes.id
    SQL  [generated in 0.00006s] ()
    у Python (execute(...).scalars().all()): [NoteRow(id=1, title='Купити молоко'), NoteRow(id=2, title='Вивчити FastAPI'), NoteRow(id=3, title='Подзвонити мамі')]
    SQL  SELECT notes.id, notes.title, notes.done 
         FROM notes ORDER BY notes.id
    SQL  [cached since 0.0004487s ago] ()
    у Python (session.scalars(...).all()): [NoteRow(id=1, title='Купити молоко'), NoteRow(id=2, title='Вивчити FastAPI'), NoteRow(id=3, title='Подзвонити мамі')]
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    [
      {"id": 1, "title": "Купити молоко"},
      {"id": 2, "title": "Вивчити FastAPI"},
      {"id": 3, "title": "Подзвонити мамі"}
    ]
```

Тепер у списку самі нотатки, і `NoteOut` (з `from_attributes`, про нього [вище](#from-attributes)) читає з кожної `id` і `title`. `SQL-запитів: 2` — лише тому, що ендпоінт для порівняння виконав запит двічі.

??? question "Подумай: що поверне `session.scalars(select(NoteRow.id, NoteRow.title))`?"
    Лише першу колонку, а назви мовчки загубляться. `scalars` — для запитів з **одним** стовпцем або одним класом. Для кількох колонок — `execute`, або `.mappings()`, щоб отримати рядок як словник. Ендпоінти `GET /notes/columns` і `GET /notes-mappings` показують усі три варіанти:

    ```text
        у Python (execute(select(id, title))): [(1, 'Купити молоко'), (2, 'Вивчити FastAPI'), (3, 'Подзвонити мамі')]
    ```

    ```text
        у Python (scalars(select(id, title))): [1, 2, 3]
    ```

    ```text
        у Python (mappings().first()): {'id': 1, 'title': 'Купити молоко'}
    ```

    Цікаво, що `GET /notes/columns` повертає саме кортежі з `execute` і все одно відповідає `200`: рядок з двох колонок — це `Row` з атрибутами `id` і `title`, і `from_attributes` їх прочитає. Конверт заважав лише тоді, коли в ньому лежав цілий об'єкт.

Ось що відбувається з першим рядком у кожному з трьох запитів:

```mermaid
flowchart TD
    subgraph A["execute(select(NoteRow))"]
        direction LR
        a1["Row<br>(NoteRow(id=1),)"] --> a2[".all()"] --> a3["кортежі<br>з нотаткою всередині"]
    end
    subgraph B["scalars(select(NoteRow))"]
        direction LR
        b1["Row<br>(NoteRow(id=1),)"] --> b2["перший<br>елемент"] --> b3["NoteRow(id=1,<br>title='Купити молоко')"]
    end
    subgraph C["scalars(select(NoteRow.id, NoteRow.title))"]
        direction LR
        c1["Row<br>(1, 'Купити молоко')"] --> c2["перший<br>елемент"] --> c3["1<br>title загубився"]
    end
    A --> B --> C
    class a1,a2,b1,b2,c1,c2 step;
    class a3 warning;
    class b3 success;
    class c3 error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

З сирим SQL так само. У `GET /notes/raw-ids` `execute(text("SELECT id FROM notes ORDER BY id")).all()` дає `[(1,), (2,), (3,)]`, а з `.scalars().all()` ендпоінт віддає `[1, 2, 3]`.

#### Одна нотатка: `first`, `one`, `get` { #one-result }

Список — це просто. А коли потрібна **одна** нотатка, важливо інше: що буде, якщо рядків нуль або кілька? Тут методи поводяться по-різному, і в API різниця — це різниця між `404` і `500`. Кожен метод у `08_results.py` стоїть у своєму ендпоінті, на тих самих трьох нотатках («Подзвонити мамі» — єдина виконана):

| Метод | Запит | Відповідь | Аналог у Django |
|---|---|---|---|
| `session.scalar(select(func.count()).select_from(NoteRow))` | `GET /notes/count` | `200 {"count": 3}` | `Note.objects.count()` |
| `session.scalars(...).first()` | `GET /notes/first-done` | `200 {"id": 3, "title": "Подзвонити мамі"}` | `.first()` |
| `session.scalars(...).one_or_none()` | `GET /notes/2` | `200 {"id": 2, "title": "Вивчити FastAPI"}` | `.filter(...).first()`: немає рядка — `None`; але на кількох рядках `.one_or_none()` кидає помилку, а `.first()` бере перший |
| `.one_or_none()`, рядків немає | `GET /notes/99` | `None` → ендпоінт сам кидає `404 {"detail": "Нотатку не знайдено"}` | `get_object_or_404` |
| `session.get(NoteRow, 99)` — за первинним ключем | `GET /notes/99/get` | `None` → `404`, так само | `.filter(pk=99).first()`; разом із `404` — `get_object_or_404(Note, pk=99)` |
| `.one()`, рядків немає | `GET /notes/99/one` | `NoResultFound: No row was found when one was required` → `500` | `.get(...)` → `Note.DoesNotExist` |
| `.one()`, рядків кілька | `GET /notes-one` | `MultipleResultsFound: Multiple rows were found when exactly one was required` → `500` | `.get(...)` → `MultipleObjectsReturned` |

SQLAlchemy нічого не знає про HTTP: `404` вирішує ендпоінт, коли отримав `None`. А виняток з `.one()`, який ніхто не перехопив, стає для клієнта безликим `500`:

```text
──► GET /notes/99/one
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done 
         FROM notes 
         WHERE notes.id = ?
    SQL  [cached since 0.0118s ago] (99,)
    SQL  ROLLBACK
    помилка в ендпоінті: NoResultFound: No row was found when one was required
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

Як обрати:

```mermaid
flowchart TD
    Q1{"шукаєш за<br>первинним ключем?"} -->|так| G["session.get(NoteRow, 99)<br>немає → None"]
    Q1 -->|ні| Q2{"одне число,<br>як count?"}
    Q2 -->|так| SC["session.scalar(...)<br>→ 3"]
    Q2 -->|ні| Q3{"кілька рядків —<br>це помилка в даних?"}
    Q3 -->|так| Q4{"нуль рядків —<br>теж помилка?"}
    Q4 -->|так| ONE[".one()<br>NoResultFound / MultipleResultsFound"]
    Q4 -->|ні| OON[".one_or_none()<br>→ None"]
    Q3 -->|ні| FIRST[".first()<br>перший або None"]
    class Q1,Q2,Q3,Q4 decision;
    class G,SC,OON,FIRST success;
    class ONE warning;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

У `storage.py` Дмитро бере `session.get`: нотатку шукають лише за id, а `None` для неіснуючої перетворює на `404` залежність `get_note_or_404`.

## Чого ORM не вирішує { #limits }

| Біль | Чому ORM не допоможе | Де розв'язок |
|---|---|---|
| нове поле в класі, а в базі його немає | `create_all` не змінює наявних таблиць | міграції, [розділ 11](11_migrations.md) |
| забутий `commit()` | сесія мовчки відкотить зміни | правило «хто змінює, той робить `commit()`» і тест |
| зайві запити | ORM пише SQL слухняно, але не питає, чи їх не забагато | дивитися в журнал; для зв'язків — [розділ 11+](11b_whole_project.md#loading) |
| погані дані від клієнта | база відмовить пізно і своєю мовою | Pydantic на вході, [розділ 5](05_rules_docs.md) |

## Підсумок і правило { #rule }

- Таблиця описується класом (`NoteRow(Base)`), колонки — `Mapped[...]` + `mapped_column(...)`.
- Клас таблиці (`NoteRow`) і модель API (`Note`) — різні класи з різною роботою; міст між ними — `from_attributes=True`.
- `create_all` створює лише відсутні таблиці.
- Сесія — одна на запит; зміни зберігає `commit()`, однією транзакцією. Однакові налаштування всіх сесій — один раз у `sessionmaker` ([«Глибше»](#sessionmaker)).
- Об'єкти — `session.scalars(...)`, рядки з кількох колонок — `session.execute(...)`; одна нотатка за id — `session.get(...)`.
- Запити — `select(...)` з `.where`, `.order_by`, `.offset`, `.limit`; значення завжди йдуть параметрами.
- Роутер і цього разу не змінився.

## Як це в Django { #django }

| Що | Django | Тут |
|---|---|---|
| опис таблиці | `models.py`, `class Note(models.Model)` | `tables.py`, `class NoteRow(Base)` |
| хто керує доступом до бази | Django керує з’єднаннями | `get_session` з `yield` передає сесію |
| вибірка | `Note.objects.filter(...)` формує лінивий `QuerySet` | `select(NoteRow).where(...)` формує запит, `session.scalars(...)` виконує його |
| зберегти нову нотатку | `note.save()` виконує вставку | `session.add(row)` планує вставку, `flush()` її виконує |
| оновити завантажену нотатку | `note.save(update_fields=["done"])` оновлює вибране поле | сесія відстежує зміни й формує `UPDATE` під час `flush` |
| модель → JSON | `ModelSerializer` (DRF) | `Note.model_validate(row)` (`from_attributes`) |
| побачити SQL | `print(queryset.query)` | `print(select(...))` |
| створити таблиці | `migrate` | `create_all` (лише нові таблиці) → міграції в розділі 11 |

### Active Record і Data Mapper { #patterns }

Дмитро викликав `note.save()` і отримав ключ. У SQLAlchemy ключ з'являється після `session.flush()`: він надсилає `INSERT`, але ще не робить `commit`. Чи можна скасувати кожну із цих вставок? Для відповіді з’ясуй, чи завершилася транзакція.

| Питання | Django ORM | SQLAlchemy |
|---|---|---|
| Хто має метод запису? | У стилі **Active Record** його має сама модель — `note.save()` | **Data Mapper** пов’язує клас і таблицю, а `Session` координує зміни як **Unit of Work** |
| Коли база отримує зміни? | Під час `save()`. За звичайного autocommit поза транзакційним блоком успішна вставка також фіксується | Під час `flush()`. Він може статися автоматично перед ORM-запитом. `commit()` спершу відправляє ще не записані зміни |
| Як об’єднати зміни? | `with transaction.atomic():` | `with session.begin():` на новій сесії або явні `commit()` і `rollback()` на межі операції |
| Що станеться із залежними рядками? | Залежить від `on_delete` на зв’язку | Залежить від каскадів ORM, `passive_deletes` та обмежень бази |

[Порівняй ті самі дві вставки в Django й SQLAlchemy](../05_databases/orm_architecture.md). Спробуй змінити результат, пересунувши межу транзакції без заміни ORM.

??? question "Подумай: Дмитро створює замовлення й оплату, а на доставці падає помилка. Що лишиться в базі в Django без `atomic()` і в SQLAlchemy без `commit()`?"
    У Django — замовлення й оплата: кожен `create()` фіксується сам (autocommit). У прикладі SQLAlchemy сесія закривається без фіксації. Незбережені зміни відкидаються, а відкриту транзакцію бази буде відкочено. Обидва результати видно в [інфографіці](orm_compare.html#tcl).

```mermaid
graph LR
    subgraph DJ["Django, без atomic()"]
        direction TB
        d1["create(title=<br>'Замовлення')"] --> d2["автокоміт"] --> d3["create(title=<br>'Оплата')"] --> d4["автокоміт"] --> d5["RuntimeError:<br>доставка не вдалася"] --> d6["у базі: Замовлення,<br>Оплата"]
    end
    subgraph SA["SQLAlchemy, без commit()"]
        direction TB
        s1["add(Note(title=<br>'Замовлення'))"] --> s2["add(Note(title=<br>'Оплата'))"] --> s3["RuntimeError:<br>доставка не вдалася"] --> s4["закриття сесії без фіксації"] --> s5["у базі:<br>нічого"]
    end
    DJ ~~~ SA
    class d1,d3,s1,s2 step;
    class d2,d4 warning;
    class d5,s3 error;
    class d6 error;
    class s4 step;
    class s5 success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Жоден з результатів не «правильний» сам по собі: замовлення без доставки може бути саме тим, що треба. Але в SQLAlchemy «все або нічого» ти отримуєш без жодного рядка коду, а в Django — лише якщо згадаєш про `atomic()`.

Тут у Дмитра одна таблиця. Хочеш побачити ці два характери на справжньому проєкті — бери [розділ 11+](11b_whole_project.md) і **інфографіку [Django ORM і SQLAlchemy](orm_compare.html)**. Там на SQLAlchemy переїжджають **усі** таблиці Django-проєкту нотаток — записники, теги, M:N, нагадування, списки справ і покупок — і проходять п'ять підмов SQL (DDL, DML, DQL, TCL, DCL) на PostgreSQL. Там же — `Mapped`, `mapped_column()` і `relationship()`, типи колонок обох ORM і що з них виходить у базі. Кожен клас, SQL і відповідь бази — з запуску. Код — [`examples/orm_compare`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare). Повний огляд Django ORM — у Django-книзі: [Django ORM](https://nikoriak.dev/notes_chat_app/03_database_and_orm/django_orm_full/).

## Порівняння з попереднім кроком { #diff }

```bash
git diff --no-index --stat examples/notes_api/db_02_engine_text/notes_app examples/notes_api/db_03_orm/notes_app
```

```text
 .../notes_app/db.py                                |  66 ++++++--------
 .../notes_app/dependencies.py                      |   8 +-
 .../notes_app/main.py                              |  19 ++--
 .../notes_app/schemas.py                           |  10 ++-
 .../notes_app/storage.py                           | 100 ++++++++++-----------
 .../notes_api/db_03_orm/notes_app/tables.py        |  32 +++++++
 6 files changed, 131 insertions(+), 104 deletions(-)
```

| Файл | Зміна |
|---|---|
| `tables.py` | **новий**: `Base`, `NoteRow` |
| `db.py` | `create_all`; `get_session` замість `get_connection` |
| `storage.py` | `select()`, `session.get/add/delete/commit` замість SQL |
| `schemas.py` | `Note`: `from_attributes=True` |
| `routers/notes.py` | **без змін** |

## Що спробувати { #try }

1. Порівняй `storage.py` розділів 9 і 10: куди зник SQL? Що стало замість `row_to_note`?
2. `PATCH` лише `title` — у консолі `UPDATE notes SET title=?`.
3. Додай у `NoteRow` поле `content: Mapped[str] = mapped_column(default="")`, перезапусти сервер з **тим самим** `notes.db` і відкрий `GET /notes`. Прочитай помилку і поверни як було. Це проблема розділу 11.
4. У Python-консолі з папки кроку:

    ```python
    from sqlalchemy import select
    from notes_app.tables import NoteRow
    print(select(NoteRow).where(NoteRow.done == False).order_by(NoteRow.id))
    ```

    `print` запиту показує SQL, який він дасть, — як `print(queryset.query)` у Django.

## Перевір себе { #questions }

??? question "Чим `session.execute(select(NoteRow))` відрізняється від `session.scalars(select(NoteRow))`?"
    `execute` повертає рядки `Row` — кортежі `(NoteRow,)`. `scalars` бере з кожного рядка перший елемент і дає самі об'єкти `NoteRow`. Для кількох колонок `scalars` лишить лише першу.

??? question "Навіщо `sessionmaker`, якщо `Session(engine)` і так працює?"
    Щоб налаштування сесії (наприклад `expire_on_commit=False`) задати один раз, а не в кожному місці, де відкривається сесія. `SessionLocal()` дає звичайну `Session` з цими налаштуваннями. Фабрику не називають `session`: перший же `with session() as session` її затре.

??? question "Навіщо два класи — `NoteRow` і `Note`?"
    `NoteRow` описує таблицю в базі (SQLAlchemy), `Note` — що бачить клієнт (Pydantic). Поки поля однакові, це здається зайвим, але саме ця межа не дасть службовим колонкам потрапити у відповідь.

??? question "Що робить `from_attributes=True`?"
    Дозволяє Pydantic читати поля з атрибутів об'єкта (`row.title`), а не лише зі словника. Без нього `Note.model_validate(row)` кидає `model_type`.

??? question "Чому `PATCH` тепер оновлює лише одну колонку?"
    Сесія відстежує зміни атрибутів завантажених об'єктів і в `UPDATE` пише лише змінені. Ми змінили тільки `done`.

??? question "Чому `create_all` не підходить, коли схема змінюється?"
    Він створює лише відсутні таблиці й не чіпає наявні. Додану в клас колонку він до існуючої таблиці не додасть.

## Що далі { #next }

**Точка росту.** Тарас усе ще чекає на поле з текстом нотатки. У [розділі 11](11_migrations.md) Дмитро додасть його — не видаляючи бази і не втрачаючи жодної нотатки — за допомогою міграцій Alembic.

Документація: [SQLAlchemy ORM Quick Start](https://docs.sqlalchemy.org/en/20/orm/quickstart.html), [`select`, `where`, `order_by`](https://docs.sqlalchemy.org/en/20/tutorial/data_select.html), [зміна і видалення через ORM](https://docs.sqlalchemy.org/en/20/tutorial/orm_data_manipulation.html), [FastAPI: SQL (реляційні) бази даних](https://fastapi.tiangolo.com/tutorial/sql-databases/).

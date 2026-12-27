---
title: "Alembic у FastAPI: як додати поле в базу без втрати даних"
description: "Міграції Alembic у проєкті FastAPI: alembic init, налаштування env.py, autogenerate, upgrade і downgrade, нова колонка без втрати записів, порівняння з Django."
---

# Alembic у FastAPI: як додати поле в базу без втрати даних

**Коротко.** Міграція – це файл із кроками зміни схеми бази. Після зміни моделі виконай `alembic revision --autogenerate`, прочитай створений файл і застосуй його командою `alembic upgrade head`. Дані в таблиці залишаться, а номер останньої міграції база зберігає сама.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 11 з 24 (частина 2, крок бази 4 з 4) · [← 10. SQLAlchemy ORM: моделі й сесія](10_orm.md) · [11+. Django ORM і SQLAlchemy →](11b_whole_project.md)
> Код: [`examples/notes_api/db_04_alembic`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_04_alembic) — [`migrations/env.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/migrations/env.py), [`migrations/versions/0001_create_notes_table.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/migrations/versions/0001_create_notes_table.py), [`migrations/versions/0002_add_note_content.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/migrations/versions/0002_add_note_content.py), [`notes_app/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/notes_app/tables.py), [`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/notes_app/db.py).
> Теорія: [Міграції](../05_databases/migrations.md) — там те саме для новинного агрегатора, з PostgreSQL і асинхронним `env.py`.

> **Що ти винесеш з цього розділу.** Ти нарешті додаси нотатці текст (`content`), не видаляючи бази і не втрачаючи жодної нотатки. Ти налаштуєш Alembic, згенеруєш дві міграції з класів таблиць, прочитаєш їх, накотиш і відкотиш, і зрозумієш, як база «пам'ятає», яку версію схеми вже має. Усе це — з точною відповідністю до `makemigrations` і `migrate` у Django.

## Де ми зараз { #where-we-are }

Після [розділу 10](10_orm.md) таблиця — це клас `NoteRow`, сховище працює через ORM-сесію, а таблицю під час старту створює `Base.metadata.create_all(engine)`. Тарас досі чекає на текст нотатки.

## Історія: «Додай одне поле — і все впало» { #story }

Дмитро додає в `NoteRow` один рядок:

```python
content: Mapped[str] = mapped_column(Text, default="")
```

Перезапускає сервер — він стартує без помилок. Відкриває `GET /notes`:

```text
sqlalchemy.exc.OperationalError: (sqlite3.OperationalError) no such column: notes.content
```

??? question "Подумай: чому сервер стартував, а перший запит упав?"
    Під час старту `create_all` перевірив: таблиця `notes` є? Є — значить, робити нічого. Він **не порівнює** колонки класу з колонками таблиці і не вміє додати колонку до наявної таблиці.

    А `select(NoteRow)` тепер просить у бази `notes.content`, якої немає у файлі `notes.db`. Клас і база **розійшлися**.

Найпростіший вихід — видалити `notes.db`, і `create_all` створить таблицю наново, вже з `content`. На ноутбуці Дмитра це секунда. А на сервері, де Тарас і його тестувальники вже мають сотні нотаток?

??? question "Подумай: а чому б не зайти в базу і не виконати руками `ALTER TABLE notes ADD COLUMN content TEXT`?"
    Можна. Але тоді:

    - на ноутбуці Дмитра, у колеги, у тестах і на сервері цю команду треба не забути виконати **кожному**, і рівно один раз;
    - ніхто не знає, які зміни вже виконані на конкретній базі, а які — ще ні;
    - через місяць ніхто не пам'ятає, звідки взялась ця колонка;
    - відкотити зміну, якщо щось пішло не так, — знову руками.

    Потрібен **журнал змін схеми** у коді, з порядком, і щоб кожна база знала, на якій сторінці журналу вона зупинилась.

## Ідея: журнал змін { #idea }

Уяви бортовий журнал корабля. Кожна зміна в обладнанні — окремий запис з номером: «№1: встановити шафу з картотекою», «№2: додати в кожну картку поле "Текст"». Кожен запис має дві частини: **що зробити** і **як скасувати**. А на кожному кораблі флотилії висить табличка «останній виконаний запис: №1».

Прийшов новий запис — кожен корабель виконує все, що після його таблички, і переставляє табличку. Новий корабель починає з нуля і проходить усі записи по черзі.

| Журнал | Alembic |
|---|---|
| журнал змін | папка `migrations/versions/` |
| запис з номером | **міграція** — файл `0002_add_note_content.py` |
| «що зробити» / «як скасувати» | функції `upgrade()` і `downgrade()` |
| посилання «після запису №1» | `down_revision = '0001'` |
| табличка на кораблі | таблиця `alembic_version` у самій базі |
| «виконати все нове» | `alembic upgrade head` |

## Теорія: як працює Alembic { #theory }

**Alembic** — інструмент міграцій для SQLAlchemy, від того самого автора. Сам SQLAlchemy міграцій не має, а `create_all` лише створює відсутні таблиці.

Що потрібно знати:

1. **Міграція** — Python-файл з `revision` (власний номер), `down_revision` (номер попередньої) і функціями `upgrade()` / `downgrade()`. Номери утворюють **ланцюжок**: `<base> → 0001 → 0002`. Останній у ланцюжку — `head`.
2. **`alembic_version`** — таблиця з одним рядком у твоїй базі: номер останньої виконаної міграції. Її створює й оновлює сам Alembic.
3. **`alembic upgrade head`** читає `alembic_version`, знаходить у ланцюжку всі міграції після неї і виконує їхні `upgrade()` по черзі. Порожня база проходить увесь ланцюжок.
4. **`--autogenerate`** порівнює класи таблиць (`Base.metadata`) з реальною базою і пише **чернетку** міграції з різниці. Чернетку завжди треба прочитати: autogenerate не бачить, наприклад, перейменування колонки (він побачить «видалити стару, додати нову») і не пише даних. Повний список — [What does Autogenerate Detect](https://alembic.sqlalchemy.org/en/latest/autogenerate.html#what-does-autogenerate-detect-and-what-does-it-not-detect).
5. **Хто створює таблиці.** З міграціями — **тільки** Alembic. `create_all` зі старту сервера прибираємо: два джерела правди про схему розійдуться.

```mermaid
flowchart TD
    subgraph dev["Розробник змінює схему"]
        direction LR
        cls["змінити клас<br>tables.py"] --> gen["alembic revision<br>--autogenerate"] --> read["прочитати<br>і виправити чернетку"]
    end
    subgraph apply["Кожна база: твій комп'ютер, тести, сервер"]
        direction LR
        ver{"alembic_version<br>= ?"} --> up["upgrade() кожної<br>новішої міграції"] --> set["alembic_version<br>= head"]
    end
    subgraph run["Сервер"]
        direction LR
        check{"таблиця notes<br>є?"} -->|так| ok["старт"]
        check -->|ні| fail["RuntimeError:<br>alembic upgrade head"]
    end
    dev --> apply --> run
    class cls,gen,up,set step;
    class read warning;
    class ver,check decision;
    class ok success;
    class fail error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

## Зміна 1: `alembic init` і `env.py` { #env }

```bash
pip install alembic
alembic init migrations
```

Команда створює `alembic.ini` (налаштування) і папку `migrations/` з `env.py` (як підключатись до бази), `script.py.mako` (шаблон нових міграцій) і порожньою `versions/`.

У згенерованому `env.py` Дмитро міняє три речі — у [коді кроку](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/migrations/env.py) вони позначені ★:

```python
import os
from alembic import context
from sqlalchemy import create_engine

from notes_app.tables import Base

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///notes.db")     # ★ 1
target_metadata = Base.metadata                                         # ★ 2


def run_migrations_online() -> None:
    engine = create_engine(DATABASE_URL)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          render_as_batch=True)                         # ★ 3
        with context.begin_transaction():
            context.run_migrations()
```

| ★ | Навіщо |
|---|---|
| 1. `DATABASE_URL` зі змінної середовища | та сама адреса, що в `notes_app/db.py`. Інакше Alembic мігрує одну базу (з `alembic.ini`), а сервер читає іншу |
| 2. `target_metadata = Base.metadata` | без цього `--autogenerate` не бачить класів і генерує порожню міграцію |
| 3. `render_as_batch=True` | SQLite вміє лише кілька видів `ALTER TABLE`. Batch-режим для решти перебудовує таблицю: створює нову, копіює дані, міняє місцями ([Running "Batch" Migrations for SQLite](https://alembic.sqlalchemy.org/en/latest/batch.html)) |

??? question "Подумай: `env.py` імпортує `notes_app.tables`. Звідки треба запускати команди `alembic`, щоб цей імпорт спрацював?"
    З папки `db_04_alembic`, де лежать `alembic.ini` і пакет `notes_app/`. Alembic додає цю папку до шляхів імпорту (налаштування `prepend_sys_path = .` в `alembic.ini`). З іншої папки буде `No config file 'alembic.ini' found` або `ModuleNotFoundError: notes_app`.

## Зміна 2: перша міграція — таблиця, яка вже була { #migration-0001 }

Таблиця з розділу 10 тепер теж має з'явитися через міграцію — щоб у журналі була історія з самого початку. На порожній базі, з класом `NoteRow` **без** `content`:

```bash
alembic revision --autogenerate -m "create notes table" --rev-id 0001
```

```text
INFO  [alembic.autogenerate.compare] Detected added table 'notes'
```

`--rev-id 0001` — номер замість випадкового (на кшталт `3f2a9c1b7d04`), щоб у книзі його було легко читати. Згенерований файл — з одним дописаним руками блоком:

```python
revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None       # перша в ланцюжку


def upgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table('notes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=100), nullable=False),
    sa.Column('done', sa.Boolean(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    # ### end Alembic commands ###

    # Дописано руками: перші нотатки (autogenerate бачить лише схему, дані він не пише)
    notes = sa.table('notes', sa.column('title', sa.String), sa.column('done', sa.Boolean))
    op.bulk_insert(notes, [
        {"title": "Купити молоко", "done": False},
        {"title": "Вивчити FastAPI", "done": False},
        {"title": "Подзвонити мамі", "done": True},
    ])


def downgrade() -> None:
    op.drop_table('notes')
```

Колонки в `create_table` — ті самі, що `create_all` створював з `NoteRow`. Перші нотатки, які в розділах 8–10 додавав старт сервера, тепер — частина міграції 0001: так будь-яка нова база отримує їх рівно один раз.

??? question "Подумай: чому в `bulk_insert` описано окрему `sa.table('notes', ...)`, а не імпортовано `NoteRow`?"
    Міграція — запис у журналі, який має працювати **завжди так само**. `NoteRow` змінюватиметься (вже в наступній міграції з'явиться `content`), а міграція 0001 описує таблицю такою, якою вона була **в момент 0001**. Якби вона імпортувала `NoteRow`, то через рік вставляла б колонки, яких на кроці 0001 ще немає.

## Зміна 3: друга міграція — поле `content` { #migration-0002 }

Тепер — та сама зміна, що зламала сервер в історії. У [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/notes_app/tables.py):

```python
class NoteRow(Base):
    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(100))
    done: Mapped[bool] = mapped_column(default=False)
    content: Mapped[str] = mapped_column(Text, default="", server_default="")    # нове поле
```

і в [`schemas.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/notes_app/schemas.py) — `content` у `NoteCreate` (`Field("", max_length=1000)`), `NoteUpdate` (<code>str &#124; None = None</code>) і `Note`. На базі з міграцією 0001:

```bash
alembic revision --autogenerate -m "add note content" --rev-id 0002
```

```text
INFO  [alembic.autogenerate.compare] Detected added column 'notes.content'
```

```python
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'     # після 0001


def upgrade() -> None:
    with op.batch_alter_table('notes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('content', sa.Text(), server_default='', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('notes', schema=None) as batch_op:
        batch_op.drop_column('content')
```

`batch_alter_table` з'явився завдяки ★ 3. Для простого додавання колонки SQLite обійдеться звичайним `ALTER TABLE`, а для видалення в `downgrade` batch-режим перебудує таблицю.

### `default` і `server_default` { #server-default }

??? question "Подумай: у таблиці вже три нотатки. Колонка `content` — `NOT NULL`. Що база запише в цю колонку для трьох старих рядків?"
    Без `server_default` — нічого: SQLite відмовить ще на `ALTER TABLE`:

    ```text
    Cannot add a NOT NULL column with default value NULL
    ```

    `server_default=""` додає в саму схему `DEFAULT ''` — і база заповнить старі рядки порожнім рядком.

| | `default=""` | `server_default=""` |
|---|---|---|
| де живе | у Python, в SQLAlchemy | у схемі бази: `DEFAULT ''` |
| коли спрацьовує | `INSERT` через ORM без значення | будь-який `INSERT` без значення, і для **наявних** рядків під час `ADD COLUMN` |
| бачить autogenerate | ні | так — потрапляє в міграцію |

Детально: [Server-invoked DDL-Explicit Default Expressions](https://docs.sqlalchemy.org/en/20/core/defaults.html#server-invoked-ddl-explicit-default-expressions). У Django те саме питання `makemigrations` ставить інтерактивно: «It is impossible to add a non-nullable field 'content' to note without specifying a default».

## Зміна 4: сервер більше не створює таблиць { #change-db }

У [`db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/notes_app/db.py) немає ні `create_all`, ні перших нотаток. Замість них — перевірка з підказкою:

```python
def get_engine() -> Iterator[Engine]:
    engine = create_engine(os.environ.get("DATABASE_URL", "sqlite:///notes.db"))
    if not inspect(engine).has_table("notes"):
        raise RuntimeError("У базі немає таблиці notes. Спершу виконай з папки db_04_alembic: alembic upgrade head")
    try:
        yield engine
    finally:
        engine.dispose()
```

`storage.py` і `routers/notes.py` — без змін з розділу 10: `NoteRow(**data.model_dump())` і `setattr` уже вміють нове поле, бо воно є і в `NoteCreate`, і в `NoteRow`.

## Результат: справжні команди { #result }

З папки `examples/notes_api/db_04_alembic`, без файлу `notes.db`. Спершу — сервер без міграцій:

```bash
fastapi dev
```

```text
RuntimeError: У базі немає таблиці notes. Спершу виконай з папки db_04_alembic: alembic upgrade head
ERROR:    Application startup failed. Exiting.
```

Сервер відмовився стартувати — і сказав, що робити. Краще так, ніж «стартував, а перший запит упав» з історії.

Тепер — журнал крок за кроком (вивід; службові рядки `INFO  [alembic.runtime.migration] Context impl SQLiteImpl.` і `Will assume non-transactional DDL.` прибрано):

```text
$ alembic current

$ alembic upgrade 0001
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, create notes table
$ alembic current
0001
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, add note content
$ alembic history
0001 -> 0002 (head), add note content
<base> -> 0001, create notes table
$ alembic current
0002 (head)
$ alembic downgrade -1
INFO  [alembic.runtime.migration] Running downgrade 0002 -> 0001, add note content
$ alembic current
0001
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, add note content
```

| Команда | Що зробила |
|---|---|
| `current` (порожньо) | бази ще немає або в ній немає `alembic_version` |
| `upgrade 0001` | лише перша міграція: таблиця + 3 нотатки |
| `upgrade head` | усе, що після поточної: `0001 → 0002` |
| `history` | ланцюжок від найновішої до `<base>` |
| `downgrade -1` | на одну назад: `downgrade()` міграції 0002 прибрав `content` |

Що лежить у базі після `upgrade head` (прочитано з `notes.db` через `sqlite3`):

```text
alembic_version: [('0002',)]

CREATE TABLE "notes" (
	id INTEGER NOT NULL, 
	title VARCHAR(100) NOT NULL, 
	done BOOLEAN NOT NULL, content TEXT DEFAULT '' NOT NULL, 
	PRIMARY KEY (id)
)

notes: [(1, 'Купити молоко', 0, ''), (2, 'Вивчити FastAPI', 0, ''), (3, 'Подзвонити мамі', 1, '')]
```

Табличка `alembic_version` = `0002`. Колонка `content` дописана в кінець з `DEFAULT ''`, і три старі нотатки отримали `''` — жодна не загубилась.

### Подивитися SQL, не виконуючи { #offline }

Перед тим як мігрувати базу на сервері, корисно побачити, що саме буде виконано:

```bash
alembic upgrade 0001:0002 --sql
```

```text
-- Running upgrade 0001 -> 0002

ALTER TABLE notes ADD COLUMN content TEXT DEFAULT '' NOT NULL;

UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';
```

Це **офлайн-режим**: Alembic друкує SQL, а не виконує його ([Generating SQL Scripts](https://alembic.sqlalchemy.org/en/latest/offline.html)). Видно і саму зміну, і як переставляється «табличка». Аналог у Django — `python manage.py sqlmigrate notes 0002`.

### Сервер з новим полем { #result-server }

```bash
fastapi dev
```

Справжній лог: `GET /notes/1`, `POST` з текстом, `PATCH` лише тексту:

```text
──► GET /notes/1
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (1,)
    ендпоінт get_note(note=Note(id=1, title='Купити молоко', done=False, content=''))
◄── 200 GET /notes/1 · 36.6 мс
──► POST /notes   тіло: {"title": "Купити хліб", "content": "Житній, половинку"}
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False, content='Житній, половинку'))
    SQL  INSERT INTO notes (title, done, content) VALUES (?, ?, ?)   параметри: ('Купити хліб', 0, 'Житній, половинку')
    SQL  COMMIT
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (4,)
◄── 201 POST /notes · 70.7 мс
──► PATCH /notes/4   тіло: {"content": "Житній, цілий"}
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (4,)
    ендпоінт update_note(changes=NoteUpdate(title=None, done=None, content='Житній, цілий'), note=Note(id=4, title='Купити хліб', done=False, content='Житній, половинку'))
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (4,)
    SQL  UPDATE notes SET content=? WHERE notes.id = ?   параметри: ('Житній, цілий', 4)
    SQL  COMMIT
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (4,)
◄── 200 PATCH /notes/4 · 48.0 мс
```

(рядки про сесію прибрано). Відповіді:

```text
{"id":1,"title":"Купити молоко","done":false,"content":""}
{"id":4,"title":"Купити хліб","done":false,"content":"Житній, половинку"}
{"id":4,"title":"Купити хліб","done":false,"content":"Житній, цілий"}
```

Нове поле пройшло через увесь шлях — Pydantic, ORM, SQL, — а в `storage.py` і роутері не змінилося жодного рядка. Тарас отримав свій текст нотатки.

### Тести і міграції { #tests }

Тести кроку ([`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/tests/conftest.py)) готують тимчасову базу **тими самими міграціями**: виставляють `DATABASE_URL` на тимчасовий файл і викликають `alembic upgrade head` з Python (`command.upgrade(config, "head")`). Так тести перевіряють і код, і журнал змін: зламана міграція — червоні тести.

## Коли проєкт більший: три пастки `env.py` { #env-pitfalls }

У нашому кроці все просто: `Base` і `NoteRow` лежать в одному файлі `tables.py`, драйвер синхронний, а адресу `env.py` передає прямо в `create_engine`.

Минуло пів року. Проєкт Дмитра виріс: `Base` переїхав у `database.py`, моделі — у `models.py`, а застосунок перейшов на async-драйвер `asyncpg`. Дмитро переписав `env.py` під нову будову:

```python
from database import Base
from models import Note  # noqa: F401

config.set_main_option("sqlalchemy.url", settings.DATABASE_URL_asyncpg)
target_metadata = Base.metadata
```

Виглядає охайно. Але тут три рядки — і в кожному своя пастка. Жодна з них не з'являється, поки проєкт маленький, тому про них дізнаються вже на великому проєкті, і зазвичай не в найкращий момент.

Дмитро не чекає, поки пастки впіймають його на сервері: він відтворює їх у лабораторії. Усі виводи нижче — з запусків `alembic` скриптом [`examples/engine_basics/19_alembic_env.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/19_alembic_env.py) (SQLAlchemy 2.1.10, Alembic 1.20.1; файли [`alembic_env_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/alembic_env_sqlite.txt) і [`alembic_env_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/alembic_env_pg.txt)). Скрипт сам створює маленькі проєкти з тією самою будовою: `database.py` з `Base` і engine, `models.py` з `Note` і `main.py` з FastAPI-застосунком. У кожному він виконує `alembic init`, вписує в `env.py` ті самі три рядки (лише замість `settings.DATABASE_URL_asyncpg` — сама адреса рядком), запускає команди, а потім — сам застосунок: `GET /notes` через `TestClient`. Так видно не лише, що сказав Alembic, а й що після цього отримав клієнт API. Номери ревізій (`07eb1a04a274` тощо) змінюються від запуску до запуску.

### Пастка 1: `env.py` не імпортує моделі → міграція видаляє таблицю { #pitfall-import }

Колега Дмитра чистить код. Рядок `from models import Note` у `env.py` ніде не використовується: `Note` далі в файлі ні разу не згадано. Редактор підсвічує його сірим і пропонує прибрати. `# noqa: F401` якраз і просить лінтер про це мовчати. Колега вирішує, що це сміття, і видаляє рядок разом з `# noqa`.

??? question "Подумай: рядок нічого не робить. Що може змінитися, якщо його прибрати?"
    Він робить одну річ: **виконує** файл `models.py`. `Base.metadata` — каталог таблиць, і таблиця потрапляє в нього в ту мить, коли Python виконує рядок `class Note(Base)`. Не імпортували `models.py` — клас не виконався, і каталог **порожній**. А `--autogenerate` порівнює саме цей каталог з базою.

Спершу все гаразд: перша міграція створила таблицю `notes`, і застосунок відповідає:

```text
$ alembic upgrade head   → код виходу 0
    INFO  [alembic.runtime.migration] Running upgrade  -> 07eb1a04a274, create notes
$ застосунок (main.py, TestClient)
    Base.metadata до import models: []
    Base.metadata у застосунку:     ['notes']
    GET /notes → 200 []
```

Таблиця `notes` уже в базі. Рядок з імпортом прибрали. Дмитро просить нову чернетку:

```text
$ alembic revision --autogenerate -m oops   → код виходу 0
    Generating no_models_import/migrations/versions/34da8169f6df_oops.py ...  done
    INFO  [alembic.autogenerate.compare.tables] Detected removed table 'notes'
    upgrade() у новій міграції:
        # ### commands auto generated by Alembic - please adjust! ###
        op.drop_table('notes')
        # ### end Alembic commands ###
```

Код виходу 0, жодної помилки. Alembic порівняв каталог (порожній) з базою (є `notes`) і чесно написав: таблицю треба видалити. Ось навіщо правило «**прочитай** чернетку». Бо якщо її не прочитати і виконати:

```text
$ alembic upgrade head   → код виходу 0
    INFO  [alembic.runtime.migration] Running upgrade 07eb1a04a274 -> 34da8169f6df, oops
$ застосунок (main.py, TestClient)
    Base.metadata до import models: []
    Base.metadata у застосунку:     ['notes']
    GET /notes → 500  OperationalError: (sqlite3.OperationalError) no such table: notes
```

`upgrade head` теж пройшов з кодом 0, а таблиці з усіма нотатками вже немає. Найпідступніше — рядок `Base.metadata у застосунку: ['notes']`. Сам застосунок про таблицю знає: `main.py` імпортує `models`. Не знав про неї лише `env.py`. Помилку побачить не той, хто запускав міграцію, а перший клієнт, який відкриє нотатки, — і отримає `500`.

```mermaid
flowchart TD
    subgraph E["env.py виконується"]
        direction LR
        e1["from database import Base"] --> e2["models.py<br>не імпортовано"]
    end
    subgraph M["Base.metadata"]
        direction LR
        m1["class Note(Base)<br>не виконувався"] --> m2["таблиць: 0"]
    end
    subgraph C["--autogenerate: класи проти бази"]
        direction LR
        c1["у класах:<br>нічого"] --> c2["у базі:<br>notes"] --> c3["Detected removed<br>table 'notes'"]
    end
    subgraph D["чернетка …_oops.py і upgrade head"]
        direction LR
        d1["upgrade():<br>op.drop_table('notes')"] --> d2["upgrade head —<br>нотаток немає"] --> d3["GET /notes<br>→ 500"]
    end
    E --> M --> C --> D
    class e1,c1,c2 step;
    class e2,m1,m2 warning;
    class c3,d1,d2,d3 error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

На PostgreSQL — те саме: `Detected removed table 'notes'` і `op.drop_table('notes')` у чернетці, а після `upgrade head` застосунок падає з помилкою PostgreSQL:

```text
    GET /notes → 500  ProgrammingError: (psycopg.errors.UndefinedTable) relation "notes" does not exist
```

??? question "Подумай: у кроці `db_04_alembic` немає рядка `from ... import NoteRow  # noqa`. Чому там цієї пастки немає?"
    `env.py` імпортує `Base` з `notes_app.tables`, а клас `NoteRow` лежить у тому самому файлі. Імпорт `Base` виконує весь `tables.py`, тож `NoteRow` реєструється сам. Пастка з'являється, щойно `Base` і моделі живуть у різних файлах. Тоді кожен модуль з моделями треба імпортувати в `env.py`, або зібрати їх в одному `models/__init__.py` і імпортувати його.

### Пастка 2: async-адреса у звичайному `env.py` → `MissingGreenlet` { #pitfall-async }

Застосунок тепер на `asyncpg`, і Дмитро логічно дає Alembic ту саму адресу: `settings.DATABASE_URL_asyncpg`. А `env.py` у нього — той, що створила команда `alembic init migrations`. Він написаний під **синхронний** engine: `engine_from_config(...)` і `with connectable.connect()`, без жодного `await`.

Уяви водія, якому дали машину з автоматичною коробкою, а він шукає ногою зчеплення. Машина справна, водій теж уміє їздити, просто вони з різних світів. Синхронний `env.py` з async-драйвером — саме такий випадок. На SQLite (`sqlite+aiosqlite://…`) і на PostgreSQL (`postgresql+asyncpg://…`) результат однаковий:

```text
$ alembic revision --autogenerate -m create notes   → код виходу 1
        raise exc.MissingGreenlet(
    sqlalchemy.exc.MissingGreenlet: greenlet_spawn has not been called; can't call await_() here. Was IO attempted in an unexpected place?
$ застосунок (main.py, TestClient)
    Base.metadata до import models: []
    Base.metadata у застосунку:     ['notes']
    GET /notes → 500  OperationalError: (sqlite3.OperationalError) no such table: notes
```

Async-драйвер уміє працювати лише всередині `await`, а синхронний код Alembic його туди не кличе. Міграцію не створено, таблиці немає, і застосунок знову відповідає `500` (на PostgreSQL — `relation "notes" does not exist`). На SQLAlchemy 2.0 текст помилки трохи інший: `can't call await_only() here`. Ця помилка тобі ще зустрінеться: у [розділі 11+](11b_whole_project.md#lazy-contains-eager) вона з'являється, коли до лінивого зв'язку звертаються без `await`.

??? question "Подумай: застосунку async потрібен, бо він обслуговує сотні запитів одночасно. А міграціям?"
    Ні. Міграції запускають з термінала, по одній, і поки вони йдуть, більше нічого не відбувається. Чекати «паралельно» нема на що, тож async їм нічого не дає. Тому найпростіший вихід — не змушувати Alembic говорити async.

Три способи вийти з пастки, всі перевірені запуском:

| Спосіб | Що зробити | Результат |
|---|---|---|
| **синхронна адреса тієї ж бази** | `postgresql+psycopg://…` замість `+asyncpg`, `sqlite:///…` замість `+aiosqlite` | ✅ `Detected added table 'notes'`, `upgrade head` пройшов, застосунок: `GET /notes → 200 []` |
| **шаблон для async** | `alembic init -t async migrations`: `env.py` з `async_engine_from_config`, `await connection.run_sync(do_run_migrations)` і `asyncio.run(...)` | ✅ з тією самою async-адресою, застосунок: `GET /notes → 200 []` |
| `?async_fallback=True` в адресі | у SQLAlchemy 2.0 — працює (код виходу 0), але з увімкненими попередженнями видно `SADeprecationWarning: The async_fallback dialect argument is deprecated and will be removed in SQLAlchemy 2.1.` | ❌ у 2.1: PostgreSQL — `TypeError: connect() got an unexpected keyword argument 'async_fallback'`; SQLite — параметр ігнорується (`SAWarning: Query string argument(s) 'async_fallback' are not accepted by the pysqlite driver`), знову `MissingGreenlet` |

Рядок про SQLAlchemy 2.0 — з того самого скрипта, запущеного на SQLAlchemy 2.0.59 ([`alembic_env_pg_sqlalchemy20.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/alembic_env_pg_sqlalchemy20.txt)). Python за замовчуванням ховає `DeprecationWarning` з бібліотек, тому для цього випадку скрипт запускає `alembic` з `PYTHONWARNINGS=default::DeprecationWarning`:

```text
=== 3. Те саме + ?async_fallback=True (з увімкненими DeprecationWarning)
$ alembic revision --autogenerate -m create notes   → код виходу 0
    Generating sync_env_fallback/migrations/versions/8683c28e2359_create_notes.py ...  done
    sync_env_fallback/migrations/env.py:63: SADeprecationWarning: The async_fallback dialect argument is deprecated and will be removed in SQLAlchemy 2.1.
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'notes'
```

Без цього прапорця попередження ніхто не побачив би, а після оновлення до 2.1 міграції просто перестали б працювати.

Найпростіше — синхронний драйвер для Alembic і async для застосунку, обидва з однієї адреси: `settings.DATABASE_URL_psycopg` поруч із `DATABASE_URL_asyncpg`. Якщо в проєкті встановлено лише async-драйвер, бери `alembic init -t async`. `async_fallback` у нових проєктах не використовуй: у SQLAlchemy 2.1 його вже немає.

Як обрати:

```mermaid
flowchart TD
    Q0{"адреса в env.py<br>async: +asyncpg?"} -->|ні| OK["звичайний env.py<br>працює"]
    Q0 -->|так| Q1{"синхронний драйвер<br>psycopg встановлено?"}
    Q1 -->|так| SYNC["DATABASE_URL_psycopg<br>для Alembic"]
    Q1 -->|ні| ASYNC["alembic init -t async<br>run_sync(...)"]
    Q0 -->|"так, і нічого<br>не міняти"| FB["async_fallback=True<br>в адресі"]
    FB --> ERR["SQLAlchemy 2.1:<br>TypeError / MissingGreenlet"]
    class Q0,Q1 decision;
    class OK,SYNC,ASYNC success;
    class FB warning;
    class ERR error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

??? question "Подумай: застосунок на `asyncpg`, Alembic на `psycopg`. Чи не вийде так, що вони дивляться в різні бази?"
    Ні, якщо обидві адреси складено з тих самих частин: хост, порт, ім'я бази, користувач. Різниться лише назва драйвера після `+`. Тому в налаштуваннях їх роблять двома властивостями одного класу (`DATABASE_URL_asyncpg`, `DATABASE_URL_psycopg`), а не двома окремими рядками в `.env`.

### Пастка 3: `set_main_option` і `%` у паролі → `ValueError` { #pitfall-percent }

Міграції на ноутбуці Дмитра йдуть без проблем. На сервері адміністратор ставить базі пароль з символом `@`: `p@ss`. Символ `@` в адресі бази вже зайнятий: він відділяє пароль від хоста. Тому пароль кодують, і `@` стає `%40`: `user:p%40ss@127.0.0.1`. `create_engine` таку адресу розуміє, а Alembic падає, ще не дійшовши до бази:

```text
$ alembic current   → код виходу 1
        value = self._interpolation.before_set(self, section, option,
        raise ValueError("invalid interpolation syntax in %r at "
    ValueError: invalid interpolation syntax in 'postgresql+psycopg://user:p%40ss@127.0.0.1:1/notes' at position 27
```

??? question "Подумай: адреса та сама, що в застосунку. Чому падає лише Alembic?"
    Через `config.set_main_option("sqlalchemy.url", ...)`. Він записує адресу в налаштування з `alembic.ini`, а їх читає модуль `configparser`. Для `configparser` знак `%` — початок підстановки, як `%(here)s` в `alembic.ini`. Він бачить `%40`, не знаходить після `%` ні `(`, ні другого `%` і зупиняється на позиції 27 — саме там, де стоїть `%`.

Ліки: подвоїти `%` перед `set_main_option`. `configparser` прочитає `%%` як один `%` і віддасть адресу без змін:

```python
config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
```

Тепер Alembic іде вже до бази. У скрипті на порту 1 бази немає, тож помилка інша — і це добрий знак: адресу прочитано правильно.

```text
$ alembic current   → код виходу 1
    psycopg.OperationalError: connection failed: connection to server at "127.0.0.1", port 1 failed: Connection refused
    sqlalchemy.exc.OperationalError: (psycopg.OperationalError) connection failed: connection to server at "127.0.0.1", port 1 failed: Connection refused
```

```mermaid
flowchart TD
    subgraph A["set_main_option(url)"]
        direction LR
        a1["user:p%40ss@..."] --> a2["configparser:<br>%4 — не підстановка"] --> a3["ValueError<br>position 27"]
    end
    subgraph B["set_main_option(url.replace('%', '%%'))"]
        direction LR
        b1["user:p%%40ss@..."] --> b2["configparser:<br>%% → %"] --> b3["create_engine<br>user:p%40ss@..."]
    end
    subgraph C["з'єднання з базою"]
        direction LR
        c1["пароль<br>p@ss"] --> c2["127.0.0.1:1<br>Connection refused"]
    end
    A --> B --> C
    class a1,b1 step;
    class a2 warning;
    class a3 error;
    class b2,b3,c1 success;
    class c2 step;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Наш `db_04_alembic` обходить цю пастку інакше: адреса взагалі не йде в `config`, `env.py` передає її прямо в `create_engine(DATABASE_URL)`.

Три пастки поруч — щоб упізнати їх за симптомом:

| Пастка | Як помітити | Ліки |
|---|---|---|
| моделі не імпортовано | помилки немає; у чернетці `op.drop_table` / порожній `upgrade()` | імпортувати всі модулі з моделями в `env.py` |
| async-адреса | `MissingGreenlet` | синхронний драйвер для міграцій або `alembic init -t async` |
| `%` в адресі | `ValueError: invalid interpolation syntax` | `.replace("%", "%%")` або адреса прямо в `create_engine` |

А в Django Дмитро жодної з трьох не зустрічав. `migrate` завжди синхронний, моделі Django знаходить сам за `INSTALLED_APPS`, а адресу бере з `settings.DATABASES`, без `configparser`. Усе, що в Alembic лежить в `env.py` і що там можна зламати, Django робить за тебе.

## Підсумок і правило { #rule }

- Схему бази змінюють **лише міграції**; `create_all` у застосунку з міграціями не використовують.
- Змінив клас таблиці → `alembic revision --autogenerate -m "..."` → **прочитай** чернетку → `alembic upgrade head`.
- Нова `NOT NULL` колонка в таблиці з даними — тільки з `server_default`.
- База пам'ятає свою версію в `alembic_version`; `upgrade head` виконує лише те, чого там ще немає.
- `env.py` бере адресу бази з того самого `DATABASE_URL`, що й застосунок.
- `env.py` імпортує **всі** модулі з моделями; міграціям — синхронний драйвер (або `alembic init -t async`).
- Перед міграцією сервера — `--sql`, щоб побачити, що буде виконано.

## Як це в Django { #django }

| Що | Django | Alembic |
|---|---|---|
| підготувати інструмент | вбудовано | `alembic init migrations` + три ★ в `env.py` |
| де міграції | `notes/migrations/0001_initial.py` | `migrations/versions/0001_create_notes_table.py` |
| створити міграцію з моделей | `python manage.py makemigrations` | `alembic revision --autogenerate -m "..."` |
| застосувати | `python manage.py migrate` | `alembic upgrade head` |
| відкотити | `python manage.py migrate notes 0001` | `alembic downgrade 0001` або `downgrade -1` |
| що застосовано | `python manage.py showmigrations` | `alembic current`, `alembic history` |
| показати SQL | `python manage.py sqlmigrate notes 0002` | `alembic upgrade 0001:0002 --sql` |
| де база пам'ятає версію | таблиця `django_migrations` (усі застосовані) | таблиця `alembic_version` (лише остання) |
| посилання на попередню | `dependencies = [("notes", "0001_initial")]` | `down_revision = '0001'` |
| дані в міграції | `migrations.RunPython(...)` | `op.bulk_insert(...)`, `op.execute(...)` |
| нова колонка без default | `makemigrations` питає інтерактивно | чернетка без `server_default` впаде на `upgrade` |

Ідея однакова: моделі → чернетка міграції → застосувати. Різниця в тому, що Django сам знає, де моделі й база, а Alembic про це треба сказати в `env.py`.

### З чим порівнюють: файли чи жива база { #compare-source }

Пастка 1 показала: autogenerate дивиться в **живу базу**. Порожній каталог класів проти бази з таблицею `notes` — і чернетка пропонує `drop_table`.

`makemigrations` у Django дивиться в інше місце. Він бере файли міграцій (`0001_initial.py`, …), «програє» їх у пам'яті і отримує, якою схема **має бути** після них. З цим і порівнює моделі. База потрібна йому лише для перевірки історії міграцій: без неї він покаже попередження, але файл створить.

```mermaid
graph LR
    subgraph DJ["makemigrations"]
        direction TB
        dm["моделі<br>models.py"] --> dc{"порівняти"}
        df["стан з файлів<br>0001, 0002, ..."] --> dc
        dc --> dr["нова міграція;<br>база не потрібна"]
    end
    subgraph AL["alembic revision --autogenerate"]
        direction TB
        am["класи<br>Base.metadata"] --> ac{"порівняти"}
        ab["жива база<br>notes, alembic_version"] --> ac
        ac --> ar["чернетка;<br>база потрібна"]
    end
    DJ ~~~ AL
    class dm,df,am,ab step;
    class dc,ac decision;
    class dr success;
    class ar warning;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

??? question "Подумай: ти перейменував колонку `title` → `name`. Хто з двох швидше помітить, що це перейменування, а не нова колонка?"
    Django. Він бачить у своєму стані з файлів колонку `title`, у моделі — `name`, з тим самим типом, і питає: «Was … renamed …?». Alembic бачить у базі `title`, у класах `name` і генерує «видалити + додати» — разом з даними колонки. Тому чернетку Alembic після перейменування правлять руками: `op.alter_column('notes', 'title', new_column_name='name')`.

Обидва досліди — зі справжніми виводами і на всіх таблицях Django-проєкту нотаток — у [розділі 11+](11b_whole_project.md#compare-source).

## Порівняння з попереднім кроком { #diff }

```bash
git diff --no-index --stat examples/notes_api/db_03_orm/notes_app examples/notes_api/db_04_alembic/notes_app
```

```text
 .../{db_03_orm => db_04_alembic}/notes_app/db.py   | 29 ++++++++--------------
 .../{db_03_orm => db_04_alembic}/notes_app/main.py | 19 +++++++-------
 .../notes_app/schemas.py                           |  6 ++++-
 .../notes_app/tables.py                            |  9 +++++--
 4 files changed, 33 insertions(+), 30 deletions(-)
```

| Файл | Зміна |
|---|---|
| `alembic.ini`, `migrations/` | **нові**: налаштування, `env.py` (★×3), міграції 0001 і 0002 |
| `tables.py` | + `content` з `server_default=""` |
| `schemas.py` | + `content` у трьох моделях |
| `db.py` | без `create_all` і перших нотаток; перевірка таблиці з підказкою |
| `tests/conftest.py` | тимчасова база через `alembic upgrade head` |
| `storage.py`, `routers/notes.py` | **без змін** |

## Що спробувати { #try }

1. `alembic downgrade base` — і `alembic current` стане порожнім, а таблиці `notes` не буде. Знову `upgrade head`.
2. Додай у `NoteRow` поле `pinned: Mapped[bool] = mapped_column(default=False, server_default=sa.false())` і згенеруй `0003`. Прочитай чернетку перед `upgrade`.
3. Прибери `server_default` у чернетці `0003` і виконай `upgrade` — прочитай помилку SQLite.
4. Перейменуй колонку в класі (`title` → `name`) і подивись, що запропонує autogenerate. Чому цю чернетку не можна застосовувати як є?
5. `alembic upgrade head --sql` на порожній базі — увесь SQL журналу одним скриптом.

## Перевір себе { #questions }

??? question "Чому після додавання поля в клас сервер стартував, але запити падали?"
    `create_all` створює лише відсутні таблиці й не змінює наявних. У класі `content` уже є, у файлі бази — ні, і кожен `SELECT` просить колонку, якої немає.

??? question "Звідки `alembic upgrade head` знає, що виконувати?"
    З таблиці `alembic_version` у базі: там номер останньої виконаної міграції. Alembic проходить ланцюжок `down_revision` і виконує все після нього.

??? question "Навіщо `server_default`, якщо вже є `default`?"
    `default` живе в Python і спрацьовує лише для нових `INSERT` через ORM. `server_default` стає частиною схеми, і саме ним база заповнює наявні рядки, коли додається `NOT NULL` колонка.

??? question "Які три речі треба змінити в `env.py` після `alembic init`?"
    Адресу бази — з того самого `DATABASE_URL`, що в застосунку; `target_metadata = Base.metadata`, щоб autogenerate бачив класи; `render_as_batch=True` для SQLite.

??? question "У `env.py` є рядок `from models import Note  # noqa: F401`, який ніде не використовується. Навіщо він?"
    Імпорт виконує `models.py`, і клас `Note` реєструє свою таблицю в `Base.metadata`. Без нього каталог порожній, і autogenerate на базі з таблицею `notes` пише чернетку з `op.drop_table('notes')`.

??? question "Застосунок на `asyncpg`. Яку адресу дати Alembic зі звичайним `env.py`?"
    Синхронну адресу тієї ж бази: `postgresql+psycopg://…`. З async-адресою звичайний `env.py` падає з `MissingGreenlet`. Інший вихід — `alembic init -t async`.

??? question "Чому міграцію з autogenerate треба читати?"
    Це чернетка з різниці між класами і базою. Вона не бачить перейменувань (запропонує видалити колонку разом з даними), не пише даних і не знає, чим заповнити наявні рядки.

## Що далі { #next }

**Точка росту.** Нотатки пройшли весь шлях: словник у пам'яті → SQL руками → SQLAlchemy Core → ORM → міграції. Кожен крок Дмитро порівнював з Django. Але це була одна таблиця, а в його Django-проєкті нотаток їх дванадцять: записники, теги, нагадування, списки. Перенести на SQLAlchemy **весь** проєкт і пройти його за п'ятьма підмовами SQL — [розділ 11+](11b_whole_project.md). Він довгий і для тих, хто прийшов з Django; якщо хочеш далі за маршрутом, можна повернутися до нього пізніше й одразу йти до [розділу 12](12_middleware.md).

Після бази маршрут іде від того, що лежить під ендпоінтами, до того, що навколо них: що обгортає кожен запит — middleware, кеш, rate limit ([розділи 12–14](12_middleware.md)); хто робить запит — паролі, токени, свої нотатки ([розділи 15–16](15_auth.md)); як довести, що все працює, — тести ([розділ 17](17_testing.md)); як доручити частину роботи AI-агентові ([розділ 18](18_ai_agent.md)) і як вбудувати мовну модель у сам застосунок ([розділ 19](19_llm.md)). Наприкінці можна буде чесно відповісти на питання, з якого Дмитро почав: [розділ 23 — Django чи FastAPI](django_or_fastapi.md).

Документація: [Alembic Tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html), [Autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html), [Batch-міграції для SQLite](https://alembic.sqlalchemy.org/en/latest/batch.html). Міграції для PostgreSQL, з асинхронним `env.py` і пасткою «міграція пройшла, а сервер не бачить таблиці» — у [Міграціях](../05_databases/migrations.md) і розділі новинного агрегатора [Alembic](../tutorials/03_sqlalchemy_alembic/alembic.md).

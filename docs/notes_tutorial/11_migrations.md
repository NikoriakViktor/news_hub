# 11. Міграції Alembic: журнал змін схеми

> Нотатки · частина 2, крок бази 4 з 4. Код: [`examples/notes_api/db_04_alembic`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_04_alembic) — [`migrations/env.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/migrations/env.py), [`migrations/versions/0001_create_notes_table.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/migrations/versions/0001_create_notes_table.py), [`migrations/versions/0002_add_note_content.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/migrations/versions/0002_add_note_content.py), [`notes_app/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/notes_app/tables.py), [`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/notes_app/db.py).
> Теорія: [Міграції](../05_databases/migrations.md) — там те саме для новинного агрегатора, з PostgreSQL і асинхронним `env.py`.

> **Що ти винесеш з цього розділу.** Ти нарешті додаси нотатці текст (`content`), не видаляючи бази і не втрачаючи жодної нотатки. Ти налаштуєш Alembic, згенеруєш дві міграції з класів таблиць, прочитаєш їх, накотиш і відкотиш, і зрозумієш, як база «пам'ятає», яку версію схеми вже має. Усе це — з точною відповідністю до `makemigrations` і `migrate` у Django.

## Де ми зараз { #where-we-are }

Після [розділу 10](10_orm.md) таблиця — це клас `NoteRow`, сховище працює через ORM-сесію, а таблицю під час старту створює `Base.metadata.create_all(engine)`. Тарас досі чекає на текст нотатки.

## Історія: «Додай одне поле — і все впало» { #story }

Марта додає в `NoteRow` один рядок:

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

Найпростіший вихід — видалити `notes.db`, і `create_all` створить таблицю наново, вже з `content`. На ноутбуці Марти це секунда. А на сервері, де Тарас і його тестувальники вже мають сотні нотаток?

??? question "Подумай: а чому б не зайти в базу і не виконати руками `ALTER TABLE notes ADD COLUMN content TEXT`?"
    Можна. Але тоді:

    - на ноутбуці Марти, у колеги, у тестах і на сервері цю команду треба не забути виконати **кожному**, і рівно один раз;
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
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px;
```

## Зміна 1: `alembic init` і `env.py` { #env }

```bash
pip install alembic
alembic init migrations
```

Команда створює `alembic.ini` (налаштування) і папку `migrations/` з `env.py` (як підключатись до бази), `script.py.mako` (шаблон нових міграцій) і порожньою `versions/`.

У згенерованому `env.py` Марта міняє три речі — у [коді кроку](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_04_alembic/migrations/env.py) вони позначені ★:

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
    Без `server_default` — нічого: SQLite відмовить ще на `ALTER TABLE`. Перевірено:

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

Тепер — журнал крок за кроком (справжній вивід; службові рядки `INFO  [alembic.runtime.migration] Context impl SQLiteImpl.` і `Will assume non-transactional DDL.` прибрано):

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

## Підсумок і правило { #rule }

- Схему бази змінюють **лише міграції**; `create_all` у застосунку з міграціями не використовують.
- Змінив клас таблиці → `alembic revision --autogenerate -m "..."` → **прочитай** чернетку → `alembic upgrade head`.
- Нова `NOT NULL` колонка в таблиці з даними — тільки з `server_default`.
- База пам'ятає свою версію в `alembic_version`; `upgrade head` виконує лише те, чого там ще немає.
- `env.py` бере адресу бази з того самого `DATABASE_URL`, що й застосунок.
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

Ще одна різниця — з чим інструмент порівнює твої класи, коли пише чернетку.

- `makemigrations` порівнює класи зі станом, **відтвореним із файлів міграцій**. База йому не потрібна: вимкнена база дає лише попередження `RuntimeWarning: Got an error checking a consistent migration history…`, а файл `0002_note_due_date.py` створюється.
- `alembic revision --autogenerate` порівнює класи з **живою базою**. Вимкнена база — і файлу немає: `psycopg.OperationalError: connection failed`.

Звідси пастка з перейменуванням. Поле `Notebook.description` перейменували на `about`:

| | Що згенерувалось |
|---|---|
| Django | питає `Was notebook.description renamed to notebook.about (a TextField)? [y/N]` → `RenameField` (а з `--noinput` — видалити + додати) |
| Alembic | не питає: `op.add_column('notebooks', …'about'…)` + `op.drop_column('notebooks', 'description')` — тексти записників зникли б |

Правильна міграція Alembic для перейменування пишеться руками: `op.alter_column('notebooks', 'description', new_column_name='about')`. Тому згенерований файл — завжди чернетка, яку читають перед `upgrade`.

Обидві перевірки, обидві міграції і повний набір таблиць Django-проєкту нотаток на Django і на SQLAlchemy — в інфографіці [Django ORM і SQLAlchemy → Міграції](orm_compare.html#migrations); код — [`examples/orm_compare`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare). Як міграції влаштовані в Django — у Django-книзі: [Міграції Django](https://nikoriakviktor.github.io/notes_chat_app/03_database_and_orm/django_migrations_full/); офіційно — [Migrations](https://docs.djangoproject.com/en/5.2/topics/migrations/).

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

??? question "Чому міграцію з autogenerate треба читати?"
    Це чернетка з різниці між класами і базою. Вона не бачить перейменувань (запропонує видалити колонку разом з даними), не пише даних і не знає, чим заповнити наявні рядки.

## Що далі { #next }

Нотатки пройшли весь шлях: словник у пам'яті → SQL руками → SQLAlchemy Core → ORM → міграції. Кожен крок Марта порівнювала з Django. Тепер можна чесно відповісти на питання, з якого вона почала: [розділ 20 — Django чи FastAPI](django_or_fastapi.md); а перед тим — що обгортає кожен запит (middleware, кеш, rate limit, з [розділу 12](12_middleware.md)) хто його робить (паролі, токени, свої нотатки, з [розділу 15](15_auth.md)) як це довести тестами ([розділ 17](17_testing.md)) як доручити частину роботи AI-агентові ([розділ 18](18_ai_agent.md)) і як вбудувати мовну модель у сам застосунок ([розділ 19](19_llm.md)).

Документація: [Alembic Tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html), [Autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html), [Batch-міграції для SQLite](https://alembic.sqlalchemy.org/en/latest/batch.html). Міграції для PostgreSQL, з асинхронним `env.py` і пасткою «міграція пройшла, а сервер не бачить таблиці» — у [Міграціях](../05_databases/migrations.md) і розділі новинного агрегатора [Alembic](../tutorials/03_sqlalchemy_alembic/alembic.md).

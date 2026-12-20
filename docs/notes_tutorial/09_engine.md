# 9. SQLAlchemy: перекладач між кодом і базою

> Нотатки · частина 2, крок бази 2 з 4. Код: [`examples/notes_api/db_02_engine_text`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_02_engine_text) — [`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/db.py), [`notes_app/storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/storage.py), [`notes_app/request_log.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/request_log.py).
> Теорія: [Пул з'єднань](../05_databases/connection_pool.md) — там те саме для новинного агрегатора, в асинхронному варіанті.

> **Що ти винесеш з цього розділу.** Ти підключишся до тієї самої бази через SQLAlchemy і зрозумієш три речі, які він дає: адресу бази одним рядком (`DATABASE_URL`), пул з'єднань, який створюється один раз на весь сервер, та іменовані параметри `:title`, які SQLAlchemy сам перекладає у формат конкретної бази. SQL при цьому лишиться тим самим — змінюється лише «перекладач». А ще ти зазирнеш усередину перекладача: з яких шарів складається SQLAlchemy, як `echo=True` показує кожну команду, як описати таблицю об'єктом `Table` і чим асинхронний engine відрізняється від звичайного.

## Де ми зараз { #where-we-are }

Після [розділу 8](08_raw_sql.md) нотатки лежать у файлі `notes.db`, а сховище говорить з базою SQL-командами через модуль `sqlite3`. Під час старту `init_db` готує таблицю, на кожен запит `get_connection` відкриває нове з'єднання і закриває його після відповіді. Значення в SQL ідуть параметрами `?`.

## Історія: «А на сервері в нас PostgreSQL» { #story }

Дмитро показує код колезі, який відповідає за сервери. Той гортає `storage.py` і хмуриться:

— Гарно. Але на продакшн-сервері в нас PostgreSQL, не SQLite. Скільки тут треба переписати?

??? question "Подумай: що з коду розділу 8 прив'язано саме до SQLite і зламається на PostgreSQL?"
    Майже все, що торкається бази:

    - `sqlite3.connect("notes.db")` — у PostgreSQL інший драйвер (`psycopg`) і зовсім інша адреса: сервер, порт, користувач, пароль, назва бази;
    - знаки параметрів `?` — драйвер `psycopg` чекає `%s` або `%(title)s`;
    - `cursor.lastrowid` — у PostgreSQL новий id дізнаються інакше (`RETURNING id`);
    - `INTEGER PRIMARY KEY AUTOINCREMENT` — у PostgreSQL це `SERIAL` чи `GENERATED ... AS IDENTITY`.

    А ще з'єднання з сервером PostgreSQL — це мережа, рукостискання і перевірка пароля. Відкривати й закривати його на **кожен** запит — помітно повільно.

## Ідея: перекладач і телефонні лінії { #idea }

Уяви, що Дмитро веде переговори з партнерами з різних країн. Він може вивчити п'ять мов. А може найняти **перекладача**: говорить завжди українською, а перекладач сам знає, як сказати те саме німецькою чи японською.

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

### Що всередині engine: шари SQLAlchemy { #theory-layers }

Колега відкриває `requirements.txt`, бачить там `sqlalchemy` і дивується:

— SQLAlchemy — це ж ORM? А де моделі?

Моделей немає, і це не помилка. SQLAlchemy — не одна річ, а кілька шарів, поставлених один на одного. ORM — лише верхній з них. Дмитро в цьому розділі працює з шарами **під** ним.

Згадай перекладача. Насправді за ним стоїть ціле бюро, і кожен у ньому робить свою частину:

- **редактор** складає фразу з твоїх слів — це SQL Expression: `select()`, `text()`;
- **перекладач** знає мову конкретної країни — це діалект: `sqlite`, `postgresql`;
- **диспетчер** видає вільну телефонну лінію — це пул: `QueuePool`;
- **сама лінія**, по якій іде розмова, — це драйвер (DBAPI). Лінія належить уже не бюро, а телефонній компанії.

На схемі шарів це виглядає так:

```text
SQLAlchemy ORM        Session, класи-моделі                 ← розділ 10
─────────────────────────────────────────────────────────────────────
SQLAlchemy Core       Schema/Types       Table, Column, String
                      SQL Expression     select(), text()
                      Engine             create_engine(url)
                        ├─ Pool          QueuePool: тримає з'єднання
                        └─ Dialect       sqlite / postgresql: як писати SQL
─────────────────────────────────────────────────────────────────────
DBAPI (драйвер)       sqlite3 · psycopg · aiosqlite · asyncpg
```

У цьому розділі ми працюємо з **Core**: engine, пул, діалект і `text()`. ORM з'явиться в наступному.

??? question "Подумай: модуль `sqlite3` з розділу 8 — у якому він шарі? Його SQLAlchemy замінив?"
    Ні, не замінив. `sqlite3` — це нижній шар, **DBAPI**: драйвер конкретної бази за стандартом [PEP 249](https://peps.python.org/pep-0249/). Це вже не SQLAlchemy. Він і далі розмовляє з файлом `notes.db`, а SQLAlchemy лише дає йому команди.

    Тому в адресі `postgresql+psycopg://…` стоять два слова: база і драйвер. Перекладач мусить знати не лише мову, а й лінію, якою говорити.

Ці шари можна побачити в живому engine. Скрипт [`03_layers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/03_layers.py) створює engine і питає в нього, з чого той складається:

=== "SQLite"

    ```text
    Engine            Engine(sqlite:///notes.db)
    Dialect           sqlite
    DBAPI (драйвер)   pysqlite → модуль sqlite3.dbapi2
    Connection Pool   QueuePool
    ```

=== "PostgreSQL"

    ```text
    Engine            Engine(postgresql+psycopg://postgres:***@127.0.0.1:55440/notes)
    Dialect           postgresql
    DBAPI (драйвер)   psycopg → модуль psycopg
    Connection Pool   QueuePool
    ```

Зверни увагу: пароль у своєму описі engine ховає за `***`.

Навіщо потрібен **діалект**, видно на пошуку з [розділу 8](08_raw_sql.md#case-trap). Тарас шукав «Мол» і хотів знайти «молоко». Опишемо такий пошук один раз, через `select()`:

```python
stmt = select(notes.c.title).where(notes.c.title.ilike("%молоко%")).limit(5)
```

І попросимо кожен діалект перекласти його для своєї бази:

=== "SQLite"

    ```text
    SELECT notes.title 
    FROM notes 
    WHERE lower(notes.title) LIKE lower(?)
     LIMIT ? OFFSET ?
    ```

=== "PostgreSQL"

    ```text
    SELECT notes.title 
    FROM notes 
    WHERE notes.title ILIKE %(title_1)s::VARCHAR 
     LIMIT %(param_1)s::INTEGER
    ```

??? question "Подумай: чому для SQLite вийшло `lower(...) LIKE lower(?)`, а не `ILIKE`?"
    У SQLite немає оператора `ILIKE`. Діалект це знає і перекладає «порівняти без урахування регістру» тим, що ця база вміє. Ти пишеш `.ilike(...)` один раз, а діалект перекладає його для кожної бази.

    Але перекладач не додає базі вмінь. `lower()` у SQLite, як і `LIKE`, знає великі й малі літери лише латиниці: `SELECT lower('МОЛ')` повертає `'МОЛ'`. Тож пастка з кирилицею з розділу 8 на SQLite лишається. На PostgreSQL `ILIKE` її не має.

Шлях цього запиту крізь шари:

```mermaid
flowchart TD
    subgraph L1["SQL Expression: твій код"]
        direction LR
        code["select(notes.c.title)<br>.where(title.ilike('%молоко%'))"]
    end
    subgraph L2["Dialect: перекладає для бази з адреси"]
        direction LR
        which{"яка база<br>в engine?"} -- sqlite --> sq["lower(notes.title)<br>LIKE lower(?)"]
        which -- postgresql --> pg["notes.title<br>ILIKE %(title_1)s"]
    end
    subgraph L3["Pool: видає з'єднання"]
        direction LR
        pool["QueuePool<br>з'єднання"]
    end
    subgraph L4["DBAPI: драйвер, уже не SQLAlchemy"]
        direction LR
        d1["sqlite3<br>notes.db"] ~~~ d2["psycopg<br>PostgreSQL"]
    end
    L1 --> L2 --> L3 --> L4
    class code,pool,d1,d2 step;
    class which decision;
    class sq,pg success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

### `echo=True`: SQL очима SQLAlchemy { #theory-echo }

У розділі 8 SQL у консолі показував `set_trace_callback` модуля `sqlite3`, а в проєкті цього розділу — наш `log_sql`. Обидва треба підключити кодом. А Дмитро хоче просто глянути, що engine надсилає в базу, у маленькому скрипті, без сервера.

Для цього досить попросити сам engine. `echo=True` — як гучний зв'язок на телефоні: усе, що перекладач каже в лінію, чути в кімнаті.

```python
engine = create_engine(
    url,
    echo=True,           # друкувати SQL; у продакшні — False
    # pool_size=5,       # скільки з'єднань пул тримає відкритими
    # max_overflow=10,   # скільки ще можна відкрити понад pool_size у пік
)

with engine.connect() as conn:
    res = conn.execute(text("SELECT 1, 2, 3 UNION SELECT 4, 5, 6"))
    print(f"{res.all()=}")
```

Справжній вивід [`01_sync_echo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/01_sync_echo.py):

=== "SQLite"

    ```text
    INFO sqlalchemy.engine.Engine BEGIN (implicit)
    INFO sqlalchemy.engine.Engine SELECT 1, 2, 3 UNION SELECT 4, 5, 6
    INFO sqlalchemy.engine.Engine [generated in 0.00017s] ()
    res.all()=[(1, 2, 3), (4, 5, 6)]
    INFO sqlalchemy.engine.Engine ROLLBACK
    ```

=== "PostgreSQL"

    ```text
    INFO sqlalchemy.engine.Engine select pg_catalog.version()
    INFO sqlalchemy.engine.Engine [raw sql] {}
    INFO sqlalchemy.engine.Engine select current_schema()
    INFO sqlalchemy.engine.Engine [raw sql] {}
    INFO sqlalchemy.engine.Engine show standard_conforming_strings
    INFO sqlalchemy.engine.Engine [raw sql] {}
    INFO sqlalchemy.engine.Engine BEGIN (implicit)
    INFO sqlalchemy.engine.Engine SELECT 1, 2, 3 UNION SELECT 4, 5, 6
    INFO sqlalchemy.engine.Engine [generated in 0.00010s] {}
    res.all()=[(1, 2, 3), (4, 5, 6)]
    INFO sqlalchemy.engine.Engine ROLLBACK
    ```

(Дату й час на початку кожного рядка тут прибрано.)

??? question "Подумай: ми лише читали. Звідки `BEGIN` і `ROLLBACK`?"
    З'єднання SQLAlchemy завжди працює всередині транзакції: перший запит неявно її відкриває (`BEGIN (implicit)`). Блок `with engine.connect()` закінчився без `conn.commit()`, тож engine транзакцію **відкотив**. Для читання це не шкодить, а от записане без `commit()` пропало б.

    Три перші рядки PostgreSQL — службові: на першому з'єднанні діалект питає версію сервера й налаштування. На наступних з'єднаннях з пулу їх уже немає.

Той самий шлях крок за кроком:

```mermaid
flowchart TD
    subgraph S1["with engine.connect() as conn"]
        direction LR
        take["з'єднання<br>з пулу"]
    end
    subgraph S2["conn.execute(text(...))"]
        direction LR
        begin["BEGIN (implicit)"] --> sel["SELECT 1, 2, 3<br>UNION SELECT …"]
    end
    subgraph S3["res.all()"]
        direction LR
        rows["[(1, 2, 3),<br>(4, 5, 6)]"]
    end
    subgraph S4["кінець блоку with"]
        direction LR
        q{"був<br>conn.commit()?"} -- так --> commit["COMMIT"]
        q -- ні --> rb["ROLLBACK<br>наш випадок"]
    end
    S1 --> S2 --> S3 --> S4
    class take,begin,sel,commit step;
    class rows success;
    class q decision;
    class rb warning;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Тепер запис з параметром. Той самий скрипт додає нотатку в таблицю `demo_notes`, а в коді для обох баз стоїть одне й те саме `VALUES (:title)`:

=== "SQLite"

    ```text
    INFO sqlalchemy.engine.Engine INSERT INTO demo_notes (title) VALUES (?)
    INFO sqlalchemy.engine.Engine [generated in 0.00006s] ('Купити молоко',)
    ```

=== "PostgreSQL"

    ```text
    INFO sqlalchemy.engine.Engine INSERT INTO demo_notes (title) VALUES (%(title)s)
    INFO sqlalchemy.engine.Engine [generated in 0.00007s] {'title': 'Купити молоко'}
    ```

Тут добре видно дві речі. Значення йде **окремим рядком**, а не всередині команди. А `:title` діалект переклав по-різному: у `?` для `sqlite3` і в `%(title)s` для `psycopg`.

У проєкті нотаток `echo` не ввімкнено. Замість нього `log_sql` з `request_log.py` друкує той самий SQL **одним рядком**, поруч з рядками про запит до API ([результат нижче](#result)). Принцип однаковий: SQLAlchemy повідомляє про кожну команду перед тим, як віддати її драйверу. `echo=True` — найшвидший спосіб подивитися, наш журнал — зручніший для читання.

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

### `MetaData` і `Table`: таблиця як об'єкт { #theory-metadata }

У нашому `db.py` таблиця — це рядок `CREATE TABLE …` у `text()`. Для Python це просто текст. Помилишся в назві колонки в `SELECT` — дізнаєшся лише тоді, коли запит дійде до бази. Додаси колонку — шукай її в кожному рядку SQL.

Згадай шафу з картотекою з розділу 8. На її дверцятах може висіти **опис**: які шухляди є і що лежить у кожній. За таким описом майстер сам збере шафу, якої ще немає. А журналіст знайде потрібну шухляду, не відчиняючи всі підряд.

У Core такий опис — це `MetaData`, каталог таблиць. Кожна `Table` — рядок у ньому про одну таблицю. А SQL SQLAlchemy генерує з цього опису сам. Це середній шар між сирим SQL і ORM ([`04_metadata.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/04_metadata.py)):

```python
from sqlalchemy import Boolean, Column, Integer, MetaData, String, Table, insert, select

metadata_obj = MetaData()                 # каталог таблиць

notes_table = Table(
    "notes",
    metadata_obj,                         # таблиця реєструється в каталозі
    Column("id", Integer, primary_key=True),
    Column("title", String(200), nullable=False),
    Column("done", Boolean, nullable=False, default=False),
)

metadata_obj.create_all(engine)           # CREATE TABLE для кожної таблиці каталогу, якої ще немає
```

Каталог знає про таблицю ще до того, як вона з'явилась у базі. Скрипт друкує це першим рядком:

```text
--- каталог: ['notes'] | колонки: ['id', 'title', 'done']
```

А ось що `create_all` надіслав у базу (журнал `echo=True` на SQLite):

```text
INFO sqlalchemy.engine.Engine PRAGMA main.table_info("notes")
INFO sqlalchemy.engine.Engine PRAGMA temp.table_info("notes")
INFO sqlalchemy.engine.Engine 
CREATE TABLE notes (
	id INTEGER NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	done BOOLEAN NOT NULL, 
	PRIMARY KEY (id)
)
INFO sqlalchemy.engine.Engine COMMIT
```

??? question "Подумай: навіщо `create_all` спершу виконує `PRAGMA table_info`?"
    Щоб **перевірити**, чи таблиця вже є. `create_all` створює лише ті таблиці каталогу, яких у базі ще немає. Тому його можна запускати під час кожного старту: удруге він нічого не зламає. Це те саме `IF NOT EXISTS`, яке Дмитро в розділі 8 писав руками.

Тепер запис і читання — теж через об'єкти, без рядків SQL:

```python
conn.execute(insert(notes_table), [{"title": "Купити молоко", "done": False},
                                   {"title": "Вивчити FastAPI", "done": True}])
conn.execute(select(notes_table.c.id, notes_table.c.title).where(notes_table.c.done.is_(False))).all()
```

```text
INFO sqlalchemy.engine.Engine INSERT INTO notes (title, done) VALUES (?, ?)
INFO sqlalchemy.engine.Engine [generated in 0.00244s] [('Купити молоко', 0), ('Вивчити FastAPI', 1)]
INFO sqlalchemy.engine.Engine SELECT notes.id, notes.title 
FROM notes 
WHERE notes.done IS 0
rows=[(1, 'Купити молоко')]
```

`False` у Python діалект SQLite записав як `0`: окремого логічного типу там немає, ти пам'ятаєш це з розділу 8.

Увесь скрипт крок за кроком:

```mermaid
flowchart TD
    subgraph M1["MetaData() і Table(...)"]
        direction LR
        cat["каталог<br>['notes']"] --> cols["колонки<br>id, title, done"]
    end
    subgraph M2["create_all(engine)"]
        direction LR
        pragma["PRAGMA<br>table_info notes"] --> q{"таблиця<br>вже є?"}
        q -- ні --> create["CREATE TABLE notes"]
        q -- так --> skip["нічого<br>не робити"]
    end
    subgraph M3["insert() і select()"]
        direction LR
        ins["INSERT<br>2 рядки"] --> where["WHERE<br>notes.done IS 0"] --> rows["[(1, 'Купити<br>молоко')]"]
    end
    M1 --> M2 --> M3
    class cat,cols,pragma,skip,ins,where step;
    class q decision;
    class create,rows success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

!!! warning "Пастка: ключі в списку словників"
    Коли в `insert()` передаєш список, набір колонок береться з **першого** словника. Перевірка: `[{"a": "x"}, {"a": "y", "b": True}]` записує `[(1, 'x', False), (2, 'y', False)]` — `"b": True` у другому словнику мовчки пропав. Тому в кожному словнику — однакові ключі.

Три способи описати ту саму таблицю поруч:

| | `text()` | `MetaData` + `Table` (Core) | ORM (розділ 10) |
|---|---|---|---|
| таблиця | рядок `CREATE TABLE` | `Table("notes", metadata_obj, Column(...))` | `class NoteRow(Base)` |
| каталог таблиць | — | `metadata_obj` | `Base.metadata` — той самий `MetaData` |
| створити таблиці | `conn.execute(text("CREATE …"))` | `metadata_obj.create_all(engine)` | `Base.metadata.create_all(engine)` |
| результат | рядки | рядки | об'єкти `NoteRow` |

??? question "Подумай: навіщо Alembic у розділі 11 рядок `target_metadata = Base.metadata`?"
    `MetaData` — це каталог усіх таблиць, які описав код. Щоб `--autogenerate` знайшов різницю між кодом і базою, йому потрібен саме цей каталог. В ORM його веде `Base.metadata`: кожен клас-нащадок `Base` реєструє там свою `Table`, як `notes_table` вище.

Проєкт нотаток з `text()` одразу переходить до ORM у [розділі 10](10_orm.md). Шар `Table` все одно варто знати: на ньому стоїть ORM, і саме так описують таблиці-зв'язки «багато до багатьох» ([розділ 11+](11b_whole_project.md#anatomy)).

### Синхронний і асинхронний engine { #theory-async }

Колега гортає код новинного агрегатора з [частини V](../05_databases/sqlalchemy_async.md) і питає:

— Там усі ендпоінти `async def` і `await` на кожному кроці. А в нотатках — звичайні `def`. Чому?

Уяви офіціанта. Один відніс замовлення на кухню і стоїть біля віконця, поки страва не буде готова. Інший віддав замовлення і пішов до наступного столу, а по страву повернеться, коли кухня подзвонить. Другий за той самий час обслужить більше столів. Але лише тоді, коли кухня справді довго готує, і лише якщо він сам ніде не застрягне.

`await` — це і є «піду до іншого столу, поки готують». В engine є асинхронний «близнюк» саме для такої роботи. SQL у нього той самий, а відрізняються драйвер і `await`:

=== "Синхронний"

    ```python
    from sqlalchemy import create_engine, text

    engine = create_engine("postgresql+psycopg://…", echo=True)

    with engine.connect() as conn:
        res = conn.execute(text("SELECT 1, 2, 3 UNION SELECT 4, 5, 6"))
        print(f"{res.all()=}")
    ```

=== "Асинхронний"

    ```python
    import asyncio
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    async_engine = create_async_engine("postgresql+asyncpg://…", echo=True)


    async def get_123():
        async with async_engine.connect() as conn:
            res = await conn.execute(text("SELECT 1, 2, 3 UNION SELECT 4, 5, 6"))
            print(f"{res.all()=}")


    asyncio.run(get_123())
    ```

Вивід [`02_async_engine.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/02_async_engine.py) на PostgreSQL з `asyncpg` збігається з синхронним рядок у рядок — від `select pg_catalog.version()` до `ROLLBACK`. База не бачить різниці: змінилось лише те, як чекає Python.

Що саме змінюється в коді:

| | Синхронний | Асинхронний |
|---|---|---|
| створити | `create_engine(url)` | `create_async_engine(url)` |
| драйвер в адресі | `sqlite://`, `postgresql+psycopg://` | `sqlite+aiosqlite://`, `postgresql+asyncpg://` |
| з'єднання | `with engine.connect() as conn` | `async with engine.connect() as conn` |
| виконати SQL | `conn.execute(...)` | `await conn.execute(...)` |
| закрити пул | `engine.dispose()` | `await engine.dispose()` |
| пул | `QueuePool` | `AsyncAdaptedQueuePool` |
| ендпоінт FastAPI | `def` — FastAPI запускає його в окремому потоці | `async def` |

??? question "Подумай: що буде, якщо забути `await` перед `conn.execute(...)`?"
    Перевіримо тим самим скриптом:

    ```python
    res = conn.execute(text("SELECT 1, 2, 3"))      # без await
    print("без await:", res)
    res.first()
    ```

    ```text
    без await: <coroutine object AsyncConnection.execute at 0x…>
    AttributeError: 'coroutine' object has no attribute 'first'
    ```

    Без `await` запит навіть не відправився. `res` — лише **обіцянка** виконати його (корутина), і результату в ній ще немає. Офіціант записав замовлення в блокнот, але на кухню його не відніс.

Два шляхи поруч:

```mermaid
flowchart TD
    subgraph A1["await conn.execute(text(...))"]
        direction LR
        sent["SQL пішов<br>у базу"] --> result["[(1, 2, 3),<br>(4, 5, 6)]"]
    end
    subgraph A2["conn.execute(text(...)) без await"]
        direction LR
        coro["корутина<br>AsyncConnection.execute"] --> nosql["SQL не<br>відправлено"]
    end
    subgraph A3["res.first()"]
        direction LR
        err["AttributeError<br>немає .first()"]
    end
    A1 ~~~ A2
    A2 --> A3
    class sent step;
    class result success;
    class coro,nosql warning;
    class err error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

??? question "Подумай: то чому проєкт нотаток лишається синхронним?"
    Асинхронність допомагає, коли сервер багато **чекає** — на мережу, на віддалену базу — і за цей час може обслуговувати інші запити. Але тоді асинхронним має бути весь ланцюжок: `async def` ендпоінт, асинхронний драйвер, `await` на кожному кроці. Одна блокуюча операція всередині `async def` зупинить увесь сервер.

    Для нотаток на SQLite простіше й безпечніше синхронно: FastAPI сам виконує `def`-ендпоінти в пулі потоків. Асинхронний engine, `AsyncSession` і `asyncpg` — у [новинному агрегаторі](../05_databases/sqlalchemy_async.md), де сервер справді чекає на мережу.

Дмитро подумки ставить позначку навпроти свого новинного бота: сервіс, який сам обходить десяток сайтів, якраз «довго чекає на мережу». Там буде `async`, але пізніше, коли синхронні нотатки стануть звичними.

Як обрати:

```mermaid
flowchart TD
    q1{"довго чекає<br>на мережу?"}
    q1 -- ні --> sync["def-ендпоінти<br>нотатки"]
    q1 -- так --> q2{"ланцюжок<br>увесь async?"}
    q2 -- так --> async["async def<br>агрегатор новин"]
    q2 -- ні --> trap["одна блокуюча<br>зупинить усе"]
    trap --> sync
    class q1,q2 decision;
    class sync,async success;
    class trap warning;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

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

??? warning "Windows: `ImportError: DLL load failed while importing _cache_key_cy: An Application Control policy has blocked this file`"
    Код тут ні до чого. SQLAlchemy має скомпільовані модулі (`.pyd`) для швидкості, а Windows (Smart App Control або інша політика безпеки) не дає Python їх завантажити. Сервер падає вже на `from sqlalchemy import ...`. Поруч лежать ті самі модулі на чистому Python, але Python бере `.pyd` першим. Є два виходи.

    **1. Збірка SQLAlchemy на чистому Python.** На PyPI вона лежить поруч зі звичайною: файл `sqlalchemy-…-py3-none-any.whl`. PowerShell, у своєму `.venv`:

    ```powershell
    pip download sqlalchemy --no-deps --only-binary :all: --platform any -d $env:TEMP\sa_wheel
    pip install --force-reinstall --no-deps (Get-ChildItem $env:TEMP\sa_wheel\sqlalchemy-*-py3-none-any.whl).FullName
    python -c "from sqlalchemy.util import has_compiled_ext; print(has_compiled_ext())"
    ```

    Остання команда має надрукувати `False`: скомпільованих модулів немає. Збирати SQLAlchemy з вихідного коду (`--no-binary sqlalchemy`) не допоможе: якщо на комп'ютері є компілятор, збірка знову створить ті самі `.pyd`. Для навчального проєкту різниці в швидкості не помітиш. Smart App Control заради цього не вимикай: увімкнути його знову можна лише перевстановленням Windows.

    **2. Запуск у WSL** (Linux усередині Windows): там ця політика не діє. Нижче — як.

??? tip "Запуск через WSL"
    Windows-середовище `.venv` у WSL не працює: там `.pyd` і `python.exe`, а WSL потрібні Linux-пакети. Тому в WSL — окреме середовище; створи його один раз:

    ```bash
    python3 -m venv ~/.venvs/notes
    ```

    Далі — три кроки. Диск `C:` у WSL — це `/mnt/c`, тож шлях до папки кроку повний:

    ```bash
    cd /mnt/c/Users/<твоє_ім'я>/<де_лежить>/news_hub/examples/notes_api/db_02_engine_text
    source ~/.venvs/notes/bin/activate
    pip install -r requirements.txt
    fastapi dev --port 8001
    ```

    У браузері на Windows: http://127.0.0.1:8001/docs.

    | Що | Навіщо |
    |---|---|
    | `cd /mnt/c/...` повним шляхом | після відкриття WSL ти в домашній папці `~`; відносний шлях `examples/...` звідти не знайдеться |
    | середовище в `~/.venvs`, а не в папці проєкту | файли на `/mnt/c` з WSL читаються повільно; встановлення туди займає в рази довше |
    | запуск з папки кроку, а не з `notes_app` | там `pyproject.toml`, з якого `fastapi dev` бере застосунок |
    | `--port 8001` | якщо 8000 уже зайнятий (наприклад, сервером з Windows), буде `Address already in use` |

    Наступного разу — лише `cd` до потрібного кроку, `source ~/.venvs/notes/bin/activate` і `fastapi dev --port 8001`. Для кожного нового кроку спершу `pip install -r requirements.txt` у його папці.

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
- Шари: Core (engine, пул, діалект, `text()`, `select()`) над драйвером DBAPI; ORM — над Core.
- `MetaData` — каталог таблиць, `Table` — таблиця як об'єкт; `create_all` пише `CREATE TABLE` сам; ORM стоїть на тому ж `MetaData`.
- `echo=True` — побачити кожен SQL, `BEGIN`/`COMMIT`/`ROLLBACK` і параметри.
- Асинхронний engine — той самий SQL через `create_async_engine`, `async with` і `await`; асинхронним має бути весь ланцюжок.
- SQL не змінився: SQLAlchemy тут лише перекладач і диспетчер з'єднань.

## Як це в Django { #django }

| Що | Django | Тут |
|---|---|---|
| адреса бази | [`DATABASES = {"default": {"ENGINE": ..., "NAME": ...}}`](https://docs.djangoproject.com/en/5.2/ref/settings/#databases) | `DATABASE_URL = "sqlite:///notes.db"` |
| перейти на PostgreSQL | змінити `DATABASES` | змінити `DATABASE_URL` (+ драйвер `psycopg`) |
| з'єднання на запит | Django відкриває сам; `CONN_MAX_AGE` — тримати відкритим між запитами | `get_connection` бере з пулу `engine` |
| сирий SQL | [`with connection.cursor() as c: c.execute("... %s", [x])`](https://docs.djangoproject.com/en/5.2/topics/db/sql/#executing-custom-sql-directly) | `conn.execute(text("... :x"), {"x": x})` |

У Django Дмитро ніколи не створював «engine»: його роль виконує сам Django за налаштуваннями `DATABASES`. FastAPI цього не робить — і тому `get_engine` пишеш ти. Зате добре видно, що саме відбувається і коли.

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
4. У `create_engine(url)` у `db.py` додай `echo=True` і створи нотатку. Порівняй журнал `echo` з рядками `log_sql`: що показує лише `echo`?
5. Запусти скрипти з [`examples/engine_basics`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/engine_basics) на PostgreSQL (команди — у README папки). Прибери `await` перед `conn.execute` і подивись на помилку.

## Перевір себе { #questions }

??? question "Чим `engine` відрізняється від з'єднання?"
    З'єднання — одна «розмова» з базою. `engine` — фабрика з'єднань з пулом: він знає адресу й діалект, видає з'єднання і забирає їх назад. З'єднань багато й вони короткі, engine — один на весь сервер.

??? question "Чому `get_engine` — `scope=\"lifespan\"`, а `get_connection` — на запит?"
    Engine і пул дорого створювати, і вони спільні для всіх запитів. З'єднання ж несе транзакцію конкретного запиту, тому в кожного запиту воно своє.

??? question "Чим `:title` кращий за `?`?"
    Параметр має ім'я: значення передаються словником, порядок не важливий, і можна віддати `model_dump()` моделі. А SQLAlchemy сам перекладе `:title` у формат драйвера конкретної бази.

??? question "Хто перекладає `.ilike(...)` у `lower(...) LIKE lower(?)` для SQLite і в `ILIKE` для PostgreSQL?"
    Діалект. Він знає, що вміє конкретна база з адреси, і пише SQL її мовою. Код запиту при цьому один.

??? question "Чим `metadata_obj.create_all(engine)` відрізняється від `CREATE TABLE` у `text()`?"
    Таблицю описує об'єкт `Table` у каталозі `MetaData`, а `CREATE TABLE` SQLAlchemy пише сам. Спершу він перевіряє, чи таблиця вже є, і створює лише відсутні. На тому самому `MetaData` стоять ORM (`Base.metadata`) і Alembic.

??? question "Що з'явиться в консолі, якщо прочитати дані через `engine.connect()` і не викликати `commit()`?"
    `BEGIN (implicit)`, сам запит і `ROLLBACK`: з'єднання завжди в транзакції, і без `commit()` engine її відкочує.

??? question "Що поверне `conn.execute(...)` асинхронного engine без `await`?"
    Корутину — обіцянку виконати запит. SQL не відправлено, і `.first()` на ній падає з `AttributeError`.

??? question "Що робить `INSERT ... RETURNING`?"
    Вставляє рядок і одразу повертає його колонки — разом з id, який видала база. Окремий `SELECT` чи `lastrowid` не потрібні, і так само це працює в PostgreSQL.

## Що далі { #next }

SQL усе ще пише людина: кожен `SELECT`, кожен `INSERT`, і рядки результату ми руками перекладаємо в `Note`. Додай нове поле — переписуй усі команди. У [розділі 10](10_orm.md) таблиця стане класом Python, а SQL складатиме SQLAlchemy — як `models.py` і `Note.objects` у Django.

Документація: [SQLAlchemy: створення engine](https://docs.sqlalchemy.org/en/20/tutorial/engine.html), [журнал `echo`](https://docs.sqlalchemy.org/en/20/core/engines.html#configuring-logging), [Asynchronous I/O](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html), [з'єднання, `text()`, `commit()`](https://docs.sqlalchemy.org/en/20/tutorial/dbapi_transactions.html), [lifespan-залежності FastAPI](https://fastapi.tiangolo.com/uk/advanced/lifespan/).

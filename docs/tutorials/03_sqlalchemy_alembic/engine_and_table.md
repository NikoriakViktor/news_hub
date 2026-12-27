---
title: "SQLAlchemy: створити таблицю й підключити PostgreSQL"
description: "Як підключити PostgreSQL чи SQLite через create_async_engine і описати таблицю класом з Mapped і mapped_column: який SQL виходить і навіщо друга модель."
---

# SQLAlchemy: створити таблицю й підключити PostgreSQL

**Коротко.** Адресу бази візьми зі змінної середовища й передай у `create_async_engine`. Таблицю опиши класом з `Mapped[...]`: тип без `None` стане `NOT NULL`, а `unique=True` стане `UNIQUE`. Дані ззовні перевіряє окрема модель Pydantic: таблиця зберігає, модель перевіряє.

Якщо вперше бачиш `Mapped`, [порівняй SQL і дві пов’язані моделі](../../05_databases/session_lab.md). Потім знайди у `NewsRow` правило, яке не дасть зберегти ту саму URL-адресу двічі.

> Крок 3 · розділ 1 з 6. Код: [`news_hub/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/db.py), [`news_hub/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/tables.py).
> Теорія: [Частина V. Бази даних](../../05_databases/README.md).

> **Що ти винесеш з цього розділу.** Ти зрозумієш, з яких частин складається підключення до бази: адреса, engine з пулом з'єднань, фабрика сесій. Ти опишеш таблицю `news` класом з анотаціями типів і побачиш, який SQL з нього виходить для PostgreSQL і для SQLite. І дізнаєшся, чому в проєкті тепер дві моделі однієї новини.

## Задача { #task }

Новини мають жити в базі. Але база буває різна. На сервері це PostgreSQL. На твоєму ноутбуці без Docker і в тестах зручніше SQLite: це просто файл, нічого запускати не треба.

Тому підключення має бути таким, щоб:

- той самий код працював і з PostgreSQL, і з SQLite;
- адреса бази не була зашита в код;
- таблиця новин описувалась так само, як ми вже описуємо дані, — анотаціями типів.

## Ідея: архів, телефонні лінії і робочий стіл { #idea }

Повернімося до редакції з [огляду кроку](index.md#idea). Щоб працювати з архівом, потрібні три речі.

1. **Адреса архіву.** Куди дзвонити і якою мовою говорити.
2. **Телефонні лінії до архіву.** Провести лінію дорого, тому редакція тримає кілька готових ліній. Журналіст бере вільну, говорить і повертає.
3. **Робочий стіл журналіста.** На ньому він збирає зміни однієї справи. Наприкінці або здає все разом («зберегти»), або згрібає в кошик («скасувати»).

??? question "Подумай: які з цих трьох речей мають бути одні на всю редакцію, а які — свої в кожного журналіста на кожну справу?"
    Адреса й лінії — **спільні**, одні на всю редакцію. Робочий стіл — **свій** на кожну справу. Адресу не треба знати заново для кожної справи, а лінії дорого прокладати щоразу. А от зміни однієї справи не повинні змішуватися зі змінами іншої, тому стіл у кожної справи свій.

У коді так само. Чотири об'єкти, і кожен має одну роботу:

| В редакції | Об'єкт у коді | Що це | Скільки їх |
|---|---|---|---|
| адреса архіву | `DATABASE_URL` | адреса бази одним рядком | одна на процес; зі змінної середовища |
| телефонні лінії | `engine` | **пул з'єднань** з базою | один на процес, створюється при імпорті |
| видача столів | `SessionFactory` | фабрика сесій | одна |
| робочий стіл | сесія (`AsyncSession`) | **робоче місце одного запиту**: накопичує зміни, `commit()` відправляє їх однією транзакцією | одна на HTTP-запит ([розділ 3](session_per_request.md)) |

**Транзакція** — це група змін, яку база виконує цілком або не виконує зовсім. Саме її закриває `commit()`.

## Зміна 1: `db.py` — підключення { #db }

Ось як ці чотири речі виглядають у коді:

```python title="news_hub/db.py (фрагмент)"
# postgresql+asyncpg://news:news@localhost:5432/news_hub  — PostgreSQL (docker compose up -d db)
# sqlite+aiosqlite:///news_hub.db                          — файл поруч із проєктом
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///news_hub.db")


def make_engine(url: str = DATABASE_URL, echo: bool = False, **options: Any) -> AsyncEngine:
    if url.startswith("postgresql"):
        return create_async_engine(url, pool_size=10, max_overflow=20, pool_pre_ping=True, echo=echo, **options)
    sqlite_engine = create_async_engine(url, echo=echo, **options)
    event.listen(sqlite_engine.sync_engine, "connect", _unicode_lower)
    return sqlite_engine


engine = make_engine()

# expire_on_commit=False — після commit() поля об'єкта доступні без нового SELECT
SessionFactory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


class Base(DeclarativeBase):
    """Базовий клас моделей; Base.metadata — реєстр таблиць для Alembic і тестів."""
```

Рядок за рядком:

1. `DATABASE_URL = os.getenv(...)` — адреса береться зі змінної середовища. Якщо змінної немає, береться файл SQLite `news_hub.db`. Тож крок працює і без PostgreSQL.
2. `make_engine` — створює engine. Для PostgreSQL з налаштуваннями пулу, для SQLite — з підміною функції `lower()` (про неї нижче).
3. `engine = make_engine()` — один engine на весь процес, створюється при імпорті модуля.
4. `SessionFactory` — фабрика, яка видає нову сесію на кожен запит. Про `expire_on_commit` і `autoflush` поговоримо в [розділі 3](session_per_request.md#flush).
5. `Base` — базовий клас для таблиць. `Base.metadata` збирає опис усіх таблиць. Його читають Alembic і тести.

### Адреса бази { #url }

Адреса бази — один рядок, але в ньому кілька частин.

??? question "Подумай: у `postgresql+asyncpg://news:news@localhost:5432/news_hub` знайди, де мова бази, де бібліотека, де пароль, а де назва бази."
    Мова — `postgresql`, бібліотека — `asyncpg` (після `+`), пароль — друге `news` (після двокрапки), назва бази — `news_hub` (після останньої риски). Адреса бази читається як звичайна вебадреса: протокол, хто, де, що.

Повністю адреса читається зліва направо так:

| Частина | Значення |
|---|---|
| `postgresql` | **діалект** — яку мову SQL генерувати |
| `+asyncpg` | **драйвер** — бібліотека, що говорить з базою; `asyncpg` і `aiosqlite` асинхронні, тому їх можна чекати через `await` |
| `news:news` | користувач і пароль |
| `localhost:5432` | хост і порт |
| `/news_hub` | назва бази |

Діалект і драйвер — різні речі. Діалект каже SQLAlchemy, **який SQL писати** (у PostgreSQL і SQLite він трохи різний). Драйвер — це **бібліотека Python**, яка цей SQL доставляє в базу й приносить відповідь.

Для SQLite — `sqlite+aiosqlite:///news_hub.db`: три скісні риски й шлях до файлу. Без шляху (`sqlite+aiosqlite://`) база живе в пам'яті. Так працюють тести.

Адреса береться зі змінної середовища, тож код однаковий на твоєму комп'ютері, у тестах і на сервері.

### Пул з'єднань { #pool }

??? question "Подумай: чому б не відкривати нове з'єднання з базою на кожен HTTP-запит і не закривати його одразу після?"
    Бо це дорого. Відкрити з'єднання з PostgreSQL — це мережеве рукостискання й автентифікація (перевірка користувача й пароля). На кожен запит це додає зайву затримку.

Тому `engine` тримає **пул** — набір уже відкритих з'єднань, як редакція тримає готові телефонні лінії. Запит бере з'єднання з пулу, працює і повертає його назад. Налаштування пулу в `make_engine`:

- `pool_size=10` — до 10 з'єднань лишаються відкритими й чекають наступних запитів;
- `max_overflow=20` — на піку ще до 20 тимчасових;
- `pool_pre_ping=True` — перед видачею з'єднання перевіряє, що воно живе (PostgreSQL могли перезапустити).

У SQLite своя модель з'єднань: це файл, а не сервер. Тому ці налаштування — лише для PostgreSQL.

### SQLite і кирилиця { #unicode-lower }

Друга гілка `make_engine` підміняє в SQLite функцію `lower()`. Навіщо? Подивимось на вбудовану:

```python
import sqlite3

print(sqlite3.connect(":memory:").execute("select lower('ЗЕЛЕНСЬК'), lower('ABC')").fetchone())
```

??? question "Подумай: що надрукує цей код?"
    ```text
    ('ЗЕЛЕНСЬК', 'abc')
    ```

    Латиницю `lower()` переводить у малі літери, а кирилицю лишає як є. Вбудований `lower()` SQLite знає лише латиницю.

    Без підміни пошук без урахування регістру (`/api/news/search?q=ЗЕЛЕНСЬК`, [розділ 5](crud.md#search)) на SQLite не знаходив би нічого.

`_unicode_lower` реєструє на кожне нове з'єднання Python-версію `lower`. А Python кирилицю знає:

```python title="news_hub/db.py (фрагмент)"
def _unicode_lower(dbapi_connection: Any, _record: Any) -> None:
    dbapi_connection.create_function("lower", 1, lambda text: text.lower() if isinstance(text, str) else text,
                                     deterministic=True)
```

- `create_function("lower", 1, ...)` — «функцію `lower` з одним аргументом тепер виконує ось ця Python-функція»;
- `isinstance(text, str)` — `NULL` приходить як `None`, його лишаємо як є;
- `deterministic=True` — та сама відповідь на той самий вхід, тож SQLite може її оптимізувати.

PostgreSQL цього не потребує: там `ILIKE` і `lower()` знають Unicode.

## Зміна 2: `tables.py` — таблиця як клас { #table }

Таблиця — це бланк картки архіву: які поля, якого типу, що обов'язкове. У SQLAlchemy 2.0 бланк описують класом:

```python title="news_hub/tables.py"
class NewsRow(Base):
    __tablename__ = "news"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(500), unique=True)    # унікальність гарантує база, а не код
    title: Mapped[str] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(100), index=True)
    lang: Mapped[str] = mapped_column(String(2), index=True)
    category: Mapped[str] = mapped_column(String(100), index=True)
    published_time: Mapped[time | None] = mapped_column(Time)
    scraped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
```

`Mapped[...]` — це анотація типу, як у Pydantic. `mapped_column(...)` — уточнення для бази: довжина рядка, унікальність, індекс.

??? question "Подумай: `title` має тип `Mapped[str]`, а `published_time` — `Mapped[time | None]`. Чим ці стовпці будуть відрізнятися в базі?"
    Тим, чи можна в них записати `NULL` (порожнє значення). Подивимось, який SQL SQLAlchemy будує з цього класу (з папки кроку):

    ```python
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateIndex, CreateTable

    from news_hub.tables import NewsRow

    print(CreateTable(NewsRow.__table__).compile(dialect=postgresql.dialect()))
    for index in sorted(NewsRow.__table__.indexes, key=lambda i: i.name):
        print(CreateIndex(index).compile(dialect=postgresql.dialect()))
    ```

    ```text
    CREATE TABLE news (
    	id SERIAL NOT NULL,
    	url VARCHAR(500) NOT NULL,
    	title VARCHAR(300) NOT NULL,
    	source VARCHAR(100) NOT NULL,
    	lang VARCHAR(2) NOT NULL,
    	category VARCHAR(100) NOT NULL,
    	published_time TIME WITHOUT TIME ZONE,
    	scraped_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    	PRIMARY KEY (id),
    	UNIQUE (url)
    )


    CREATE INDEX ix_news_category ON news (category)
    CREATE INDEX ix_news_lang ON news (lang)
    CREATE INDEX ix_news_source ON news (source)
    ```

    `title` отримав `NOT NULL`, а `published_time` — ні. Тип без `None` означає «обов'язкове поле».

Кожен запис у класі дає щось конкретне в таблиці:

| Запис | Що дає в таблиці |
|---|---|
| `Mapped[str]` | стовпець `NOT NULL` |
| <code>Mapped[time &#124; None]</code> | `NULL` дозволено |
| `primary_key=True` | `id` — первинний ключ, номер дає база |
| `unique=True` | обмеження `UNIQUE (url)` |
| `index=True` | індекс: фільтри `?lang=`, `?source=`, `?category=` не перебирають усю таблицю |
| `server_default=func.now()` | час збору ставить **база** в момент `INSERT` |

Прочитай SQL вище ще раз і знайди в ньому кожен рядок класу:

- `primary_key=True` → `PRIMARY KEY (id)`. **Первинний ключ** — номер картки. Номер дає база, тому в PostgreSQL тип `SERIAL` (лічильник).
- `unique=True` → `UNIQUE (url)`. Два рядки з однаковим `url` база не прийме.
- `index=True` → `CREATE INDEX`. **Індекс** — як алфавітний покажчик у книзі. Фільтри `?lang=`, `?source=`, `?category=` не перебирають усю таблицю.
- `server_default=func.now()` → `DEFAULT now()`. Час збору ставить **база** в момент `INSERT`.

Ті самі анотації типів, що з кроку 2 описують дані для mypy і Pydantic, тепер описують і таблицю.

??? question "Подумай: у SQLite немає функції `now()`. Що SQLAlchemy зробить зі `server_default=func.now()` для SQLite?"
    Те саме з `dialect=sqlite.dialect()` дає інший SQL з тієї самої моделі:

    ```text
    CREATE TABLE news (
    	id INTEGER NOT NULL,
    	...
    	published_time TIME,
    	scraped_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    	PRIMARY KEY (id),
    	UNIQUE (url)
    )
    ```

    `func.now()` — не текст функції, а «поточний час» узагалі. SQLAlchemy підставляє `now()` для PostgreSQL і `CURRENT_TIMESTAMP` для SQLite. До цього повернемося в [міграціях](alembic.md#autogenerate): там ця різниця одного разу ламає SQLite.

## Результат: дві моделі однієї новини { #two-models }

Тепер у проєкті дві моделі новини: `NewsItem` з кроку 2 і `NewsRow`.

??? question "Подумай: навіщо дві? Чому б не додати в `NewsItem` поля `id` і `scraped_at` і зберігати її в базі?"
    Бо в них різні задачі й різний час роботи. `NewsItem` працює **до** запису: відсіює погані дані з парсера. У цей момент `id` ще немає, його дасть лише база. `NewsRow` працює **під час** запису й читання: знає стовпці, типи й обмеження бази.

Тепер у проєкті дві моделі новини, і це навмисно:

| | `NewsItem` (Pydantic, `models.py`) | `NewsRow` (SQLAlchemy, `tables.py`) |
|---|---|---|
| Навіщо | **перевірити** дані з парсера чи тіла запиту | **зберегти** рядок таблиці |
| Звідки поля | з HTML і URL | з бази: `id`, `scraped_at` дає база |
| Правила | довжина заголовка, домен rbc.ua, `Literal["uk", "ru"]` | типи стовпців, `UNIQUE`, `NOT NULL`, індекси |
| Коли працює | до запису | під час запису й читання |

!!! note "Чому не одна модель на все"
    Змішати їх — значить або тягнути SQL у перевірку даних з парсера, або правила перевірки (домен rbc.ua, довжина заголовка) у таблицю. У них різні задачі й різний час роботи. Пізніше, у [кроці 7](../07_llm_api/index.md), таблиця отримає нові стовпці, а `NewsItem` для парсера лишиться тією самою.

Відповідь API з'єднує обидві моделі:

```python title="news_hub/api.py (фрагмент)"
class NewsOut(NewsItem):
    """NewsItem + те, що дає база. from_attributes — будується з об'єкта NewsRow."""
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="номер новини в базі: для /api/news/{news_id}", examples=[42])
    scraped_at: datetime = Field(description="коли новину збережено в базу")
```

- `NewsOut(NewsItem)` — усі поля й правила `NewsItem` плюс два поля від бази.
- `from_attributes=True` дозволяє Pydantic читати поля з **атрибутів** об'єкта (`row.title`, `row.id`), а не лише зі словника.

Тому ендпоінт повертає `NewsRow`, а `response_model=list[NewsOut]` перетворює його на JSON. Заодно він перевіряє, що в базі лежить правильна новина.

??? question "Подумай: `scraped_at` в обох базах оголошено як `DateTime(timezone=True)`. Чи однаковим буде цей рядок у JSON на PostgreSQL і на SQLite?"
    Ні. Одна новина у відповіді `GET /api/news?limit=1` на PostgreSQL:

    ```text
    {'title': 'Реформа ЗСУ', 'url': 'https://www.rbc.ua/rus/news/reforma-zsu-kih-zmin-armiyi-chekati-vzhe-1777644218.html', 'source': 'rbc.ua', 'lang': 'ru', 'category': 'Новини', 'published_time': None, 'id': 1, 'scraped_at': '2026-11-11T21:08:28.009909Z'}
    ```

    На SQLite той самий запит дає `'scraped_at': '2026-11-11T21:10:57'` — без часового поясу й мікросекунд. SQLite зберігає `CURRENT_TIMESTAMP` як рядок UTC без зони. Ще одна причина ганяти тести й на PostgreSQL.

## Пастка: «у мене SQLite, пошук кирилицею нічого не знаходить» { #pitfall }

Ти пишеш власний скрипт і створюєш engine напряму: `create_async_engine("sqlite+aiosqlite:///news_hub.db")`.

??? question "Подумай: що станеться з `/api/news/search?q=ЗЕЛЕНСЬК` у такому скрипті?"
    Пошук нічого не знайде. Підміну `lower()` реєструє лише `make_engine`. Engine, створений напряму, користується вбудованим `lower()`, а той кирилиці не знає: `lower('ЗЕЛЕНСЬК')` лишається `'ЗЕЛЕНСЬК'`.

    **Правило:** власний engine для SQLite створюй через `make_engine`.

## Підсумок і правило { #rule }

1. Адреса бази — зі змінної середовища. Той самий код працює з PostgreSQL і SQLite.
2. `engine` — пул з'єднань, один на процес. Сесія — робоче місце одного запиту.
3. Таблицю описує клас з `Mapped[...]`. Тип без `None` стає `NOT NULL`, `unique=True` стає `UNIQUE`.
4. `NewsItem` перевіряє дані ззовні, `NewsRow` зберігає рядок. `NewsOut` з'єднує їх у відповіді.

!!! tip "Правило"
    Адреса бази — зі змінної середовища, engine — один на процес, сесія — одна на запит. Таблицю описуй класом з `Mapped[...]`, а дані ззовні перевіряй окремою Pydantic-моделлю: таблиця зберігає, модель перевіряє.

## Перевір себе { #questions }

1. Тобі треба запустити застосунок з базою `news_prod` на хості `db.local`, користувач `app`, пароль `secret`. Яким буде `DATABASE_URL`?
2. Ти додав у `NewsRow` стовпець `author: Mapped[str | None] = mapped_column(String(100))`. Чи буде в SQL `NOT NULL`?
3. Чому `pool_size` не передається для SQLite?
4. Ендпоінт повертає `NewsRow`, а в `NewsOut` прибрали `from_attributes=True`. Звідки Pydantic тепер візьме поля?

??? success "Відповіді"

    1. `postgresql+asyncpg://app:secret@db.local:5432/news_prod` (порт 5432 — стандартний для PostgreSQL).
    2. Ні: `str | None` дозволяє `NULL`.
    3. SQLite — файл, а не сервер з мережевими з'єднаннями; у нього своя модель з'єднань, тому налаштування пулу `make_engine` передає лише для PostgreSQL.
    4. Нізвідки: без `from_attributes` Pydantic читає поля лише зі словника або іншої моделі, а не з атрибутів довільного об'єкта, тож побудувати `NewsOut` з `NewsRow` він не зможе.

## Довідка { #reference }

| Об'єкт | Що це | Скільки їх |
|---|---|---|
| `DATABASE_URL` | адреса бази: `діалект+драйвер://користувач:пароль@хост:порт/база` | одна на процес; зі змінної середовища |
| `engine` | пул з'єднань (`pool_size=10`, `max_overflow=20`, `pool_pre_ping=True` — лише PostgreSQL) | один на процес |
| `SessionFactory` | фабрика сесій (`expire_on_commit=False`, `autoflush=False`) | одна |
| `AsyncSession` | робоче місце одного запиту, одна транзакція | одна на HTTP-запит |

| Запис у `NewsRow` | PostgreSQL | SQLite |
|---|---|---|
| `id: Mapped[int]`, `primary_key=True` | `id SERIAL NOT NULL`, `PRIMARY KEY (id)` | `id INTEGER NOT NULL`, `PRIMARY KEY (id)` |
| `Mapped[str]` + `String(500)` | `VARCHAR(500) NOT NULL` | те саме |
| <code>Mapped[time &#124; None]</code> | `TIME WITHOUT TIME ZONE` (`NULL` дозволено) | `TIME` |
| `server_default=func.now()` | `DEFAULT now()` | `DEFAULT CURRENT_TIMESTAMP` |
| `unique=True` / `index=True` | `UNIQUE (url)` / `CREATE INDEX ix_news_<стовпець>` | те саме |

**Далі:** [FastAPI repository: SQL в одному класі та upsert](repository.md). Підключення є, таблиця є. Наступне питання — хто писатиме SQL, щоб ендпоінти про нього не знали.

**Офіційна документація:** [SQLAlchemy: Engine Configuration](https://docs.sqlalchemy.org/en/21/core/engines.html) — адреса бази й `echo`; [SQLAlchemy: Declarative Tables](https://docs.sqlalchemy.org/en/21/orm/declarative_tables.html) — `Mapped` і `mapped_column`.

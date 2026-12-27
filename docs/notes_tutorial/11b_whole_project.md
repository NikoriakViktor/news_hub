---
title: "Django ORM і SQLAlchemy: порівняння на цілому проєкті"
description: "Порівняння Django ORM і SQLAlchemy на одному проєкті: моделі, зв'язки, міграції, N+1, транзакції і справжній SQL, який обидва надсилають у PostgreSQL."
---

# Django ORM і SQLAlchemy: порівняння на цілому проєкті

**Коротко.** Django ORM і SQLAlchemy описують ті самі таблиці класами й надсилають у базу схожий SQL. Django більше робить сам, а в SQLAlchemy ти явно відкриваєш сесію, викликаєш `commit()` і вибираєш, як завантажити зв'язки. Нижче весь проєкт нотаток показано обома способами.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 11+ (частина 2, після кроків бази) · [← 11. Alembic: міграції бази](11_migrations.md) · [12. Middleware: код навколо запиту →](12_middleware.md)
> Код: [`examples/orm_compare`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare) — [`django_side/hello_app/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/django_side/hello_app/models.py), [`sqlalchemy_side/notes_app/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/notes_app/tables.py), [`five_django.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/django_side/five_django.py), [`five_sqlalchemy.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/five_sqlalchemy.py), [`expected_output/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare/expected_output).
> Інфографіка з усіма таблицями і журналами SQL, які можна гортати: [Django ORM і SQLAlchemy](orm_compare.html).

> **Що ти винесеш з цього розділу.** Ти перенесеш на SQLAlchemy не одну таблицю, а **весь** Django-проєкт нотаток: записники, теги, зв'язок «багато до багатьох», нагадування, списки справ і покупок. Ти пройдеш його за п'ятьма підмовами SQL — DDL, DML, DQL, TCL, DCL — і для кожної побачиш, який SQL реально пішов у PostgreSQL від Django і від SQLAlchemy. Ти розберешся, що таке `Mapped`, `mapped_column()` і `relationship()`, як описати `choices` через `Enum` чи `CHECK` і час створення з поясом, чим Alembic відрізняється від міграцій Django, і де SQLAlchemy не допоможе зовсім. А ще порахуєш, скільки `SELECT` іде в базу, коли код звертається до `notebook.notes`, і проведеш об'єкт ORM через Pydantic-DTO до JSON-відповіді.

## Де ми зараз { #where-we-are }

За розділи [8](08_raw_sql.md)–[11](11_migrations.md) таблиця `notes` пройшла шлях від SQL руками до ORM-класу і міграцій Alembic. Але це **одна** таблиця з трьома-чотирма колонками. У Django-проєкті нотаток, з якого Дмитро прийшов, їх дванадцять.

## Історія: «У мене в Django не одна таблиця» { #story }

Дмитро відкриває `models.py` свого Django-проєкту:

```text
User ──1:1──► UserProfile
User ──1:N──► Notebook, Note, Tag, TodoList, ShoppingList
Notebook ──1:N──► Note         (SET_NULL)
Note ──M:N──► Tag              (таблиця-зв'язка створюється сама)
Note ──1:N──► Reminder         (CASCADE)
TodoList ──1:N──► TodoItem     (CASCADE)
ShoppingList ──1:N──► ShopItem (CASCADE)
```

Тарас пише: «Нам потрібен API до всього цього, не лише до нотаток. І щоб аналітик бачив нотатки, але нічого не міг видалити».

Дмитро перелічує, що йому невідомо:

1. **Зв'язки.** У Django `ForeignKey` і `ManyToManyField` — один рядок. Як це в SQLAlchemy, і хто створить таблицю-зв'язку для тегів?
2. **Користувачі.** У Django є готовий `User`. А тут?
3. **Каскади.** Видалив нотатку — зникли нагадування. Хто це робить: Django чи база?
4. **Міграції** на тринадцять таблиць з індексами й обмеженнями.
5. **Права аналітика.** Як це зробити через ORM?

??? question "Подумай: що з цього списку робить сам SQL, а не ORM?"
    Усе. Таблиці, ключі, каскади — це DDL. Запис і читання — DML і DQL. «Все або нічого» — TCL. Права — DCL. ORM лише **пише SQL за тебе**. Тому найчесніший спосіб порівняти два ORM — подивитися, який SQL кожен з них відправив у базу на тих самих таблицях.

## Ідея: п'ять підмов SQL — хто їх пише { #idea }

SQL ділиться на п'ять підмов за роллю — як працівники на складі:

| Підмова | Роль | SQL | Django | SQLAlchemy + Alembic |
|---|---|---|---|---|
| **DDL** | архітектор: будує приміщення | `CREATE` `ALTER` `DROP` | класи → `makemigrations` → `migrate` | класи → Alembic: `revision --autogenerate` → `upgrade` |
| **DML** | вантажник: кладе й переставляє | `INSERT` `UPDATE` `DELETE` | `save()`, `create()`, `delete()` — одразу | `session.add()`, `session.delete()` → на `commit()` |
| **DQL** | камера: лише дивиться | `SELECT` | `Note.objects.filter(...)` | `session.scalars(select(Note).where(...))` |
| **TCL** | нотаріус: все або нічого | `BEGIN` `COMMIT` `ROLLBACK` `SAVEPOINT` | autocommit; `transaction.atomic()` | сесія завжди в транзакції |
| **DCL** | охоронець: хто що може | `GRANT` `REVOKE` | — | — |

Одним реченням: **SQLAlchemy керує вмістом таблиць, Alembic — історією змін їхньої структури.** У Django обидві ролі в одній коробці.

Усе далі отримано запуском на PostgreSQL 16 (Django 5.2.20, SQLAlchemy 2.1.10, Alembic 1.20.1). Чому не SQLite: у SQLite немає користувачів, отже немає DCL, а деякі `ALTER TABLE` він не вміє.

## Що ми додаємо: архітектура до і після { #architecture }

Дмитро не вигадує нову схему. Він бере ті самі моделі (дев'ять своїх і `User`, якого Django дає готовим) і будує їх удруге, поруч, у прикладі [`examples/orm_compare`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare):

```text
orm_compare/
├── django_side/hello_app/models.py        як було: Django-моделі + міграції 0001, 0002
├── sqlalchemy_side/notes_app/tables.py    ті самі таблиці: Mapped, mapped_column, relationship
├── sqlalchemy_side/migrations/versions/   міграції Alembic 0001, 0002
├── django_side/five_django.py             один сценарій за п'ятьма підмовами SQL…
└── sqlalchemy_side/five_sqlalchemy.py     …і той самий на SQLAlchemy
```

Обидві сторони працюють з однією PostgreSQL, кожна зі своєю базою. Що змінюється в дорозі від класу до таблиці:

```mermaid
flowchart TD
    subgraph BEFORE["До: Django-проєкт нотаток"]
        direction LR
        Dm["models.py<br>12 моделей + User"] --> Dmk["makemigrations<br>0001_initial.py"] --> Dmg["migrate"] --> Ddb["PostgreSQL<br>hello_app_* + auth_*"]
        Dorm["note.save()<br>каскад у Python"] --> Ddb
    end
    subgraph AFTER["Після: SQLAlchemy + Alembic"]
        direction LR
        Sm["tables.py<br>Base + Mapped"] --> Sal["alembic revision<br>--autogenerate"] --> Sup["alembic<br>upgrade head"] --> Sdb["PostgreSQL<br>notes, users, note_tags…"]
        Sses["Session: add → commit<br>каскад у базі"] --> Sdb
    end
    BEFORE --> AFTER
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class Dm,Dmk,Dmg,Dorm step;
    class Sm,Sal,Sup step;
    class Sses warning;
    class Ddb,Sdb success;
```

У `orm_compare` ендпоінтів немає: це порівняння шару даних, сценарій за сценарієм. Але Дмитро будує не скрипт, а **API нотаток** для мами й для застосунку Тараса. Тому кожне питання, яке далі ставить Тарас (колонки, зв'язки, кількість запитів, відповідь API), Дмитро перевіряє в маленькому FastAPI-застосунку на своїх таблицях нотаток: [`examples/engine_basics`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/engine_basics), одна тема — один файл. Сервер запускати не треба: скрипт сам надсилає запити своєму застосунку через `TestClient` і друкує для кожного запиту три речі: **запит → SQL, який пішов у базу → відповідь**. Рядок `──► GET /notebooks` — запит, який прийшов у FastAPI. Рядки `SQL  …` — журнал `echo=True`: кожен SQL і його параметри (`[generated in …]` — SQLAlchemy щойно зібрав цей SQL, `[cached since …]` — узяв готовий з кешу). Рядок `◄── 200 · SQL-запитів: 4` — статус відповіді і скільки SQL коштував цей HTTP-запит. Під ним — JSON, який отримав клієнт.

Виводи цих застосунків нижче взято дослівно з файлів [`expected_output/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/engine_basics/expected_output) поруч зі скриптами (біля кожного блоку — назва файлу і рядки). Кожен скрипт працює на SQLite, а з `DATABASE_URL` — на PostgreSQL 16; де бази поводяться по-різному, показано обидві. Помилка всередині ендпоінта виглядає так, як її побачив би клієнт живого сервера: 500, або 409 / 422, якщо застосунок її обробляє. У «консоль сервера» тоді друкується рядок `помилка в ендпоінті: …`. Сторінку, яка віддає записники з нотатками як JSON, Дмитро збирає в [кінці розділу](#dto).

Дані — родина Дмитра: записники мами Олени «Робота» і «Дім», нотатки на кшталт «Купити молоко» і «Звіт», а в Тараса свої записники. Тарас дивиться на API як клієнт: його цікавить, що прийде у відповідь і скільки це коштує базі.

??? question "Подумай: на схемі «після» з'явився новий вузол «каскад у базі». Чим це відрізняється від «каскаду в Python»?"
    У Django залежні рядки видаляє сам Django, окремими `DELETE`. Видали нотатку повз Django, наприклад у `psql`, і база відмовить: каскаду в ній немає. У SQLAlchemy-версії правило `ON DELETE CASCADE` записане в самій таблиці, і база виконає його, хоч би хто видаляв. Справжній SQL обох — у [DDL](#ddl) і [DML](#dml).

## Теорія: анатомія класу { #anatomy }

У Django поле — один об'єкт: `models.CharField(max_length=100, null=True)` — і тип у Python, і колонка, і обмеження. SQLAlchemy 2 розкладає це на три частини:

| Частина | Що каже | Приклад |
|---|---|---|
| `Mapped[...]` | тип атрибута в Python і чи можна `NULL` | `notebook_id: Mapped[int | None]` |
| `mapped_column(...)` | як атрибут виглядає в таблиці: тип SQL, ключ, унікальність, значення за замовчуванням | `mapped_column(ForeignKey("notebooks.id", ondelete="SET NULL"))` |
| `relationship(...)` | зв'язок між **об'єктами** Python; колонки не створює | `notebook: Mapped[Notebook | None] = relationship(back_populates="notes")` |

Ось нотатка в обох ORM. Ліворуч — клас з Django-проєкту без змін (плюс поле `due_date`, яке ми додамо міграцією нижче).

=== "Django"

    ```python
    class Note(models.Model):
        # PRIORITY_LOW … PRIORITY_URGENT і PRIORITY_CHOICES — як у проєкті, тут пропущено

        user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notes')
        notebook = models.ForeignKey(
            Notebook, on_delete=models.SET_NULL, null=True, blank=True, related_name='notes'
        )
        tags = models.ManyToManyField(Tag, blank=True, related_name='notes')

        title = models.CharField(max_length=200)
        content = models.TextField(blank=True)
        priority = models.PositiveSmallIntegerField(
            choices=PRIORITY_CHOICES,
            default=PRIORITY_LOW,
            validators=[MinValueValidator(1), MaxValueValidator(4)]
        )
        is_pinned = models.BooleanField(default=False)
        is_archived = models.BooleanField(default=False)
        due_date = models.DateField(null=True, blank=True)
        created_at = models.DateTimeField(auto_now_add=True)
        updated_at = models.DateTimeField(auto_now=True)

        class Meta:
            ordering = ['-is_pinned', '-priority', '-updated_at']
            indexes = [
                models.Index(fields=['user', '-updated_at'], name='cnote_user_updated_idx'),
                models.Index(fields=['user', 'is_pinned'], name='cnote_user_pinned_idx'),
            ]
            constraints = [
                models.CheckConstraint(
                    check=models.Q(priority__gte=1) & models.Q(priority__lte=4),
                    name='cnote_priority_valid_range'
                ),
            ]
    ```

=== "SQLAlchemy"

    ```python
    note_tags = Table(
        "note_tags", Base.metadata,
        Column("note_id", ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True),
        Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
    )


    class Note(Base):
        __tablename__ = "notes"
        __table_args__ = (
            Index("cnote_user_pinned_idx", "user_id", "is_pinned"),
            CheckConstraint("priority >= 1 AND priority <= 4", name="cnote_priority_valid_range"),
        )

        id: Mapped[int] = mapped_column(primary_key=True)
        user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
        notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id", ondelete="SET NULL"))
        title: Mapped[str] = mapped_column(String(200))
        content: Mapped[str] = mapped_column(Text, default="")
        priority: Mapped[int] = mapped_column(default=1)
        is_pinned: Mapped[bool] = mapped_column(default=False)
        is_archived: Mapped[bool] = mapped_column(default=False)
        due_date: Mapped[date | None]
        created_at: Mapped[datetime] = mapped_column(server_default=func.now())                      # auto_now_add
        updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())  # auto_now

        user: Mapped[User] = relationship(back_populates="notes")
        notebook: Mapped[Notebook | None] = relationship(back_populates="notes")
        tags: Mapped[list[Tag]] = relationship(secondary=note_tags, back_populates="notes", passive_deletes=True)
        reminders: Mapped[list["Reminder"]] = relationship(back_populates="note", cascade="all, delete-orphan",
                                                           passive_deletes=True)


    # Індекс зі спадним порядком — після класу, бо потрібна колонка Note.updated_at
    Index("cnote_user_updated_idx", Note.user_id, Note.updated_at.desc())
    ```

Що Django дає готовим, а в SQLAlchemy пишеш сам:

- **`id`** — у Django додається сам. Без нього SQLAlchemy відмовляється будувати клас: `ArgumentError: Mapper Mapper[TagRow(tags)] could not assemble any primary key columns for mapped table 'tags'`.
- **Таблиця-зв'язка M:N** — у Django її створює `ManyToManyField`, тут описуєш `Table(...)` сам.
- **`User`** — у Django це `django.contrib.auth`; тут своя таблиця `users`, і пароль хешуєш сам.
- **`choices`** — у Django в базу не потрапляють, їх перевіряє форма чи серіалізатор. Тут — що опишеш: у [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/notes_app/tables.py) для `Reminder` і `ShopItem` стоїть `CheckConstraint`, і перевіряє вже база.
- **`Meta.ordering`** — у SQLAlchemy порядку за замовчуванням немає: `.order_by(...)` у кожному запиті.

## Колонки: що насправді лягає в таблицю { #columns }

Клас написано, `create_all` пройшов. Дмитро вже готовий переносити дані зі старої бази, але Тарас зупиняє його трьома питаннями:

— Час у Django-базі записаний з поясом. А в новій? Нагадування не зсунуться на дві години?

— `repeat_pattern` у Django — `choices`. Хто тепер не пустить у базу `'yearly'`?

— І чому в тебе `created_at` з `server_default` переписаний у чотирьох класах?

Відповідь на всі три одна: дивись, який DDL вийшов, а не який клас написано. А потім надішли в API справжній запит і подивись, що дійде до бази. Так Дмитро і робить: на кожне питання Тараса в нього є POST чи GET, SQL, який пішов у базу, і відповідь, яку отримає застосунок Тараса.

### Типи: що реально виходить у PostgreSQL { #types }

Та сама «модель товару» на обох ORM. DDL взято з генерації під PostgreSQL:

| Python | Django → PostgreSQL | SQLAlchemy → PostgreSQL |
|---|---|---|
| `int` | `IntegerField` → `integer` | `Mapped[int]` → `INTEGER` |
| `str` | `CharField(max_length=100)` → `varchar(100)` | `mapped_column(String(100))` → `VARCHAR(100)` |
| `str` без довжини | — (`max_length` обов'язковий) | `Mapped[str]` → `VARCHAR` |
| `str` довгий | `TextField` → `text` | `mapped_column(Text)` → `TEXT` |
| `bool` | `BooleanField` → `boolean` | `Mapped[bool]` → `BOOLEAN` |
| `float` | `FloatField` → `double precision` | `Mapped[float]` → `DOUBLE PRECISION` |
| `Decimal` | `DecimalField(10, 2)` → `numeric(10, 2)` | `mapped_column(Numeric(10, 2))` → `NUMERIC(10, 2)` |
| `date` | `DateField` → `date` | `Mapped[date]` → `DATE` |
| `datetime` | `DateTimeField` → `timestamp with time zone` | `Mapped[datetime]` → **`TIMESTAMP WITHOUT TIME ZONE`** |
| `dict` | `JSONField` → **`jsonb`** | `mapped_column(JSON)` → **`JSON`** |
| `uuid.UUID` | `UUIDField` → `uuid` | `Mapped[uuid.UUID]` → `UUID` |
| `bytes` | `BinaryField` → `bytea` | `mapped_column(LargeBinary)` → `BYTEA` |
| `list[str]` | `ArrayField(CharField(max_length=20))` → `varchar(20)[]` | `mapped_column(ARRAY(String(20)))` → `VARCHAR(20)[]` |
| `str | None` | `null=True` → `varchar(100) NULL` | `Mapped[str | None]` → `VARCHAR(100)` |

??? question "Подумай: Дмитро переносить дані з Django-бази в нову. Які два рядки таблиці можуть тихо зіпсувати йому дані?"
    `datetime` і `dict`. Django зберігає час **з** часовим поясом, а SQLAlchemy за замовчуванням — **без** нього, тож `09:00+02:00` може перетворитись на `09:00` невідомо де. А `JSON` замість `jsonb` не має індексів і операторів пошуку, до яких звикли в Django.

    Тому в нашому `Base` стоїть:

    ```python
    class Base(DeclarativeBase):
        # Час — з часовим поясом, як у Django з USE_TZ = True
        type_annotation_map = {datetime: DateTime(timezone=True)}
    ```

    А для `jsonb` беруть `sqlalchemy.dialects.postgresql.JSONB`.

### Старий і новий синтаксис — не одне й те саме { #old-new }

Дмитро шукає приклади зв'язків в інтернеті і бачить, що половина з них виглядає інакше: `id = Column(Integer, primary_key=True)`, без `Mapped`. Це стиль SQLAlchemy 1.x. Він досі працює, тож здається, що різниця лише в записі. Перевіримо на двох однакових на вигляд класах:

=== "Старий: `Column(...)`"

    ```python
    class UserOld(Base):
        __tablename__ = "users_old"
        id = Column(Integer, primary_key=True)
        name = Column(String(100))
    ```

    ```text
    CREATE TABLE users_old (
    	id SERIAL NOT NULL, 
    	name VARCHAR(100), 
    	PRIMARY KEY (id)
    )
    ```

=== "Новий: `Mapped`"

    ```python
    class UserNew(Base):
        __tablename__ = "users_new"
        id: Mapped[int] = mapped_column(primary_key=True)
        name: Mapped[str] = mapped_column(String(100))
    ```

    ```text
    CREATE TABLE users_new (
    	id SERIAL NOT NULL, 
    	name VARCHAR(100) NOT NULL, 
    	PRIMARY KEY (id)
    )
    ```

`name` у старому класі став `NULL`-колонкою, у новому — `NOT NULL`. `Column(...)` за замовчуванням дозволяє `NULL`, а `Mapped[str]` — ні. Тож коли переписуєш старий код на новий стиль, звір `nullable` для кожної колонки, інакше перша ж міграція змінить таблицю.

### `NULL`: три записи одного й того самого { #nullable }

Звідки ж береться `NULL` у новому стилі? У чужому коді Дмитро бачить три різні записи і не розуміє, чи це три різні колонки:

```python
a: Mapped[Optional[int]]                          # старий запис з typing
b: Mapped[int | None]                             # новий запис, Python 3.10+
c: Mapped[int] = mapped_column(nullable=True)     # явно в mapped_column
d: Mapped[int]                                    # NOT NULL
```

DDL, який `create_all` надсилає під час старту застосунку ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L74-L82), рядки 74–82):

```text
--- N1
CREATE TABLE n1_nullable (
	id SERIAL NOT NULL,
	a INTEGER,
	b INTEGER,
	c INTEGER,
	d INTEGER NOT NULL,
	PRIMARY KEY (id)
)
```

`Optional[int]` і `int | None` однакові. Варіант `c` теж працює, але бреше: тип каже `int`, а з бази прийде `None`. Пиши `Mapped[int | None]`, і тип у Python збігатиметься з таблицею.

### Обмежений набір значень: `choices`, `CHECK` чи `Enum` { #enum }

Друге питання Тараса: у Django-моделі `Reminder` поле `repeat_pattern` має `choices`, тобто «нічого», «щодня» або «щотижня». Хто в новій версії не пустить у базу `'yearly'`?

`choices` у Django — це випадний список у формі. Він підказує людині, що обрати, але двері до бази не замикає: сирий `INSERT` чи інший сервіс запише що завгодно. SQLAlchemy пропонує і список, і замок, і обидва разом. Найчастіше в прикладах трапляється `Mapped[SomeEnum]`, але це лише один з чотирьох варіантів.

??? question "Подумай: що краще зберігати в базі для «щодня» — `'daily'` чи `'DAILY'`? І чи це взагалі важливо?"
    Важливо, якщо в базі вже є дані. У Django-базі Дмитра лежать значення з `choices`, тобто `'daily'`. Новий код має читати саме їх, інакше перенесення даних зламається на першому ж нагадуванні. Нижче видно, що один з варіантів SQLAlchemy за замовчуванням пише `'DAILY'`.

Ось чотири варіанти на `repeat_pattern`. Дмитро робить з кожного таблицю нагадувань і ендпоінт `POST /reminders/r1` … `/r4`, а потім шле в них правильне і неправильне значення. Усе запущено на PostgreSQL 16 і SQLite ([`06_column_variants.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/06_column_variants.py)):

```python
class RepeatPattern(enum.Enum):
    NONE = "none"
    DAILY = "daily"
    WEEKLY = "weekly"
```

=== "1. Рядок + `CHECK`"

    ```python
    __table_args__ = (CheckConstraint("repeat_pattern IN ('none', 'daily', 'weekly')", name="r1_valid"),)
    repeat_pattern: Mapped[str] = mapped_column(String(10), default="none")
    ```

    DDL під PostgreSQL ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L9-L14), рядки 9–14):

    ```text
    CREATE TABLE r1_string_check (
    	id SERIAL NOT NULL,
    	repeat_pattern VARCHAR(10) NOT NULL,
    	PRIMARY KEY (id),
    	CONSTRAINT r1_valid CHECK (repeat_pattern IN ('none', 'daily', 'weekly'))
    )
    ```

    Так зроблено в [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/notes_app/tables.py) проєкту.

=== "2. `Mapped[Enum]`"

    ```python
    repeat_pattern: Mapped[RepeatPattern] = mapped_column(default=RepeatPattern.NONE)
    ```

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L5-L21), рядки 5 і 17–21:

    ```text
    CREATE TYPE repeatpattern AS ENUM ('NONE', 'DAILY', 'WEEKLY')

    CREATE TABLE r2_enum (
    	id SERIAL NOT NULL,
    	repeat_pattern repeatpattern NOT NULL,
    	PRIMARY KEY (id)
    )
    ```

    Найкоротший запис: SQLAlchemy сам бере `Enum` з анотації. У SQLite окремого типу немає: `repeat_pattern VARCHAR(6) NOT NULL` ([`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L13-L17), рядки 13–17), бо найдовше ім'я, `WEEKLY`, має шість літер.

=== "3. `Enum` зі значеннями"

    ```python
    repeat_pattern: Mapped[RepeatPattern] = mapped_column(
        Enum(RepeatPattern, values_callable=lambda e: [m.value for m in e], name="repeat_pattern_v"),
        default=RepeatPattern.NONE,
    )
    ```

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L6-L28), рядки 6 і 24–28:

    ```text
    CREATE TYPE repeat_pattern_v AS ENUM ('none', 'daily', 'weekly')

    CREATE TABLE r3_enum_values (
    	id SERIAL NOT NULL,
    	repeat_pattern repeat_pattern_v NOT NULL,
    	PRIMARY KEY (id)
    )
    ```

=== "4. `Enum` як `VARCHAR` + `CHECK`"

    ```python
    repeat_pattern: Mapped[RepeatPattern] = mapped_column(
        Enum(RepeatPattern, native_enum=False, create_constraint=True, length=10,
             values_callable=lambda e: [m.value for m in e], name="r4_valid"),
        default=RepeatPattern.NONE,
    )
    ```

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L31-L36), рядки 31–36:

    ```text
    CREATE TABLE r4_enum_varchar (
    	id SERIAL NOT NULL,
    	repeat_pattern VARCHAR(10) NOT NULL,
    	PRIMARY KEY (id),
    	CONSTRAINT r4_valid CHECK (repeat_pattern IN ('none', 'daily', 'weekly'))
    )
    ```

=== "Django"

    ```python
    repeat_pattern = models.CharField(max_length=20, choices=REPEAT_CHOICES, default='none')
    ```

    ```text
    "repeat_pattern" varchar(20) NOT NULL
    ```

    `choices` у базу не потрапляють: значення перевіряє форма чи серіалізатор.

**Що лежить у базі.** Дмитро надсилає в усі чотири ендпоінти те саме тіло `{"repeat_pattern": "daily"}`. Кожен ендпоінт після `commit()` читає з таблиці сирий рядок (`SELECT repeat_pattern …`) і повертає його поруч з тим, що бачить Python. Ось повний шлях запиту до варіанта 2 на PostgreSQL ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L100-L112), рядки 100–112):

```text
──► POST /reminders/r2   тіло: {"repeat_pattern": "daily"}
    SQL  BEGIN (implicit)
    SQL  SET TIME ZONE 'Europe/Kyiv'
    SQL  [cached since 0.01271s ago] {}
    SQL  INSERT INTO r2_enum (repeat_pattern) VALUES (%(repeat_pattern)s) RETURNING r2_enum.id
    SQL  [generated in 0.00009s] {'repeat_pattern': 'DAILY'}
    SQL  COMMIT
    SQL  BEGIN (implicit)
    SQL  SELECT repeat_pattern FROM r2_enum WHERE id = %(id)s
    SQL  [generated in 0.00007s] {'id': 1}
    SQL  ROLLBACK
◄── 201 · SQL-запитів: 3
    {"id": 1, "у базі": "DAILY", "у Python": "<RepeatPattern.DAILY: 'daily'>"}
```

Параметр `INSERT` уже показує відповідь: `{'repeat_pattern': 'DAILY'}`. Відповіді всіх чотирьох ендпоінтів ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L84-L140), рядки 84–140; SQLite дає той самий JSON):

```text
──► POST /reminders/r1   тіло: {"repeat_pattern": "daily"}
    …
◄── 201 · SQL-запитів: 3
    {"id": 1, "у базі": "daily", "у Python": "'daily'"}

──► POST /reminders/r2   тіло: {"repeat_pattern": "daily"}
    …
◄── 201 · SQL-запитів: 3
    {"id": 1, "у базі": "DAILY", "у Python": "<RepeatPattern.DAILY: 'daily'>"}

──► POST /reminders/r3   тіло: {"repeat_pattern": "daily"}
    …
◄── 201 · SQL-запитів: 3
    {"id": 1, "у базі": "daily", "у Python": "<RepeatPattern.DAILY: 'daily'>"}

──► POST /reminders/r4   тіло: {"repeat_pattern": "daily"}
    …
◄── 201 · SQL-запитів: 3
    {"id": 1, "у базі": "daily", "у Python": "<RepeatPattern.DAILY: 'daily'>"}
```

??? question "Подумай: чому варіант 2 записав `'DAILY'`, а не `'daily'`?"
    За замовчуванням `Enum` зберігає **ім'я** члена (`DAILY`), а не його значення (`"daily"`). Якщо імена й значення однакові (`parttime = "parttime"`), різниці не видно, тому в прикладах з інтернету цю пастку й не помічають. У Дмитра в Django-базі лежать значення (`'daily'`), тож при перенесенні даних потрібні варіанти 3 або 4 з `values_callable`.

**Хто зупинить неправильне значення.** Тепер Тарас грає роль неуважного клієнта і шле `{"repeat_pattern": "yearly"}`. На шляху від запиту до таблиці є три шари, і Дмитро перевіряє кожен окремо.

**Шар 1 — Pydantic.** Схема тіла `ReminderIn` має поле `repeat_pattern: RepeatPattern`. FastAPI відповідає `422` ще до коду ендпоінта, і `INSERT` у базу не йде:

=== "SQLite"

    [`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L130-L144), рядки 130–144

    ```text
    === 2. Шар 1 — Pydantic: схема з Enum не пускає 'yearly' (422, INSERT не відправлено)

    ──► POST /reminders/r2   тіло: {"repeat_pattern": "yearly"}
    ◄── 422 · SQL-запитів: 0
        {
          "detail": [
            {
              "type": "enum",
              "loc": ["body", "repeat_pattern"],
              "msg": "Input should be 'none', 'daily' or 'weekly'",
              "input": "yearly",
              "ctx": {"expected": "'none', 'daily' or 'weekly'"}
            }
          ]
        }
    ```

=== "PostgreSQL"

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L142-L160), рядки 142–160

    ```text
    === 2. Шар 1 — Pydantic: схема з Enum не пускає 'yearly' (422, INSERT не відправлено)

    ──► POST /reminders/r2   тіло: {"repeat_pattern": "yearly"}
        SQL  BEGIN (implicit)
        SQL  SET TIME ZONE 'Europe/Kyiv'
        SQL  [cached since 0.03948s ago] {}
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 1
        {
          "detail": [
            {
              "type": "enum",
              "loc": ["body", "repeat_pattern"],
              "msg": "Input should be 'none', 'daily' or 'weekly'",
              "input": "yearly",
              "ctx": {"expected": "'none', 'daily' or 'weekly'"}
            }
          ]
        }
    ```

    На PostgreSQL рахунок не нуль, а 1. Залежність `get_session` встигла відкрити сесію і надіслати службовий `SET TIME ZONE` (так у цьому застосунку задано часовий пояс сесії бази). FastAPI спершу виконує залежності, а потім віддає 422 за тілом. До `INSERT` справа не доходить на жодній базі.

**Шар 2 — база.** Схема з `repeat_pattern: str` (`ReminderLooseIn`) пропускає будь-який рядок, і `'yearly'` доходить до `INSERT`. Обробник `IntegrityError` / `DataError` у застосунку перетворює відмову бази на `422` з причиною. Ось повний запит до варіанта 1, а для решти — лише запит і відповідь (`…` — пропущені рядки SQL):

=== "PostgreSQL"

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L162-L214), рядки 162–214

    ```text
    === 3. Шар 2 — база: схема без Enum, рядок 'yearly' доходить до INSERT

    ──► POST /reminders/r1/loose   тіло: {"repeat_pattern": "yearly"}
        SQL  BEGIN (implicit)
        SQL  SET TIME ZONE 'Europe/Kyiv'
        SQL  [cached since 0.0431s ago] {}
        SQL  INSERT INTO r1_string_check (repeat_pattern) VALUES (%(repeat_pattern)s::VARCHAR) RETURNING r1_string_check.id
        SQL  [cached since 0.04093s ago] {'repeat_pattern': 'yearly'}
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "CheckViolation: new row for relation \"r1_string_check\" violates check constraint \"r1_valid\""
        }

    ──► POST /reminders/r2/loose   тіло: {"repeat_pattern": "yearly"}
        …
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "InvalidTextRepresentation: invalid input value for enum repeatpattern: \"yearly\""
        }

    ──► POST /reminders/r3/loose   тіло: {"repeat_pattern": "yearly"}
        …
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "InvalidTextRepresentation: invalid input value for enum repeat_pattern_v: \"yearly\""
        }

    ──► POST /reminders/r4/loose   тіло: {"repeat_pattern": "yearly"}
        …
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "CheckViolation: new row for relation \"r4_enum_varchar\" violates check constraint \"r4_valid\""
        }
    ```

=== "SQLite"

    [`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L146-L178), рядки 146–178

    ```text
    === 3. Шар 2 — база: схема без Enum, рядок 'yearly' доходить до INSERT

    ──► POST /reminders/r1/loose   тіло: {"repeat_pattern": "yearly"}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO r1_string_check (repeat_pattern) VALUES (?)
        SQL  [cached since 0.01844s ago] ('yearly',)
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 1
        {"detail": "база відмовила", "error": "IntegrityError: CHECK constraint failed: r1_valid"}

    ──► POST /reminders/r2/loose   тіло: {"repeat_pattern": "yearly"}
        …
    ◄── 201 · SQL-запитів: 1
        {"записано": "yearly"}

    ──► POST /reminders/r3/loose   тіло: {"repeat_pattern": "yearly"}
        …
    ◄── 201 · SQL-запитів: 1
        {"записано": "yearly"}

    ──► POST /reminders/r4/loose   тіло: {"repeat_pattern": "yearly"}
        …
    ◄── 422 · SQL-запитів: 1
        {"detail": "база відмовила", "error": "IntegrityError: CHECK constraint failed: r4_valid"}
    ```

**Шар 3 — ніхто, крім бази.** Сирий `INSERT … VALUES ('yearly')` в обхід Python, як ручний запит у `psql` чи інша програма. Після нього `GET /reminders/rN` читає всю таблицю:

=== "PostgreSQL"

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L216-L312), рядки 216–312

    ```text
    === 4. Сирий SQL пише 'yearly' в обхід Python, потім GET читає таблицю

    ──► POST /reminders/r1/raw-sql
        SQL  BEGIN (implicit)
        SQL  SET TIME ZONE 'Europe/Kyiv'
        SQL  [cached since 0.05956s ago] {}
        SQL  INSERT INTO r1_string_check (repeat_pattern) VALUES ('yearly')
        SQL  [generated in 0.00007s] {}
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "CheckViolation: new row for relation \"r1_string_check\" violates check constraint \"r1_valid\""
        }

    ──► GET /reminders/r1
        …
    ◄── 200 · SQL-запитів: 2
        ["daily"]

    ──► POST /reminders/r2/raw-sql
        …
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "InvalidTextRepresentation: invalid input value for enum repeatpattern: \"yearly\""
        }

    ──► GET /reminders/r2
        …
    ◄── 200 · SQL-запитів: 2
        ["daily"]

    ──► POST /reminders/r3/raw-sql
        …
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "InvalidTextRepresentation: invalid input value for enum repeat_pattern_v: \"yearly\""
        }

    ──► GET /reminders/r3
        …
    ◄── 200 · SQL-запитів: 2
        ["daily"]

    ──► POST /reminders/r4/raw-sql
        …
    ◄── 422 · SQL-запитів: 2
        {
          "detail": "база відмовила",
          "error": "CheckViolation: new row for relation \"r4_enum_varchar\" violates check constraint \"r4_valid\""
        }

    ──► GET /reminders/r4
        …
    ◄── 200 · SQL-запитів: 2
        ["daily"]
    ```

=== "SQLite"

    [`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L180-L250), рядки 180–250

    ```text
    === 4. Сирий SQL пише 'yearly' в обхід Python, потім GET читає таблицю

    ──► POST /reminders/r1/raw-sql
        SQL  BEGIN (implicit)
        SQL  INSERT INTO r1_string_check (repeat_pattern) VALUES ('yearly')
        SQL  [generated in 0.00007s] ()
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 1
        {"detail": "база відмовила", "error": "IntegrityError: CHECK constraint failed: r1_valid"}

    ──► GET /reminders/r1
        …
    ◄── 200 · SQL-запитів: 1
        ["daily"]

    ──► POST /reminders/r2/raw-sql
        …
    ◄── 201 · SQL-запитів: 1
        {"записано": "yearly"}

    ──► GET /reminders/r2
        SQL  BEGIN (implicit)
        SQL  SELECT r2_enum.id, r2_enum.repeat_pattern
             FROM r2_enum ORDER BY r2_enum.id
        SQL  [generated in 0.00007s] ()
        SQL  ROLLBACK
        помилка в ендпоінті: LookupError: 'yearly' is not among the defined enum values. Enum name: repeatpattern. Possible values: NONE, DAILY, WEEKLY
    ◄── 500 · SQL-запитів: 1
        Internal Server Error

    ──► POST /reminders/r3/raw-sql
        …
    ◄── 201 · SQL-запитів: 1
        {"записано": "yearly"}

    ──► GET /reminders/r3
        …
        помилка в ендпоінті: LookupError: 'yearly' is not among the defined enum values. Enum name: repeat_pattern_v. Possible values: none, daily, weekly
    ◄── 500 · SQL-запитів: 1
        Internal Server Error

    ──► POST /reminders/r4/raw-sql
        …
    ◄── 422 · SQL-запитів: 1
        {"detail": "база відмовила", "error": "IntegrityError: CHECK constraint failed: r4_valid"}

    ──► GET /reminders/r4
        …
    ◄── 200 · SQL-запитів: 1
        ["daily"]
    ```

На PostgreSQL неправильне значення зупиняє сама база у всіх чотирьох варіантах, і таблиця лишається чистою: `GET` повертає `["daily"]`. На SQLite варіанти 2 і 3 — це просто `VARCHAR`. Сміття записується (`201`), а падає вже **читання**: `GET /reminders/r2` відповідає `500` з `LookupError` на всьому списку нагадувань, а не лише на зіпсованому рядку. Мама Олена не побачить жодного свого нагадування через один рядок, який записала чужа програма.

**Нове значення через пів року.** Тарас просить «щомісяця». Дмитро додає в класи `MONTHLY`, а в `CHECK` — `'monthly'`, і питає Alembic, яку міграцію той згенерує. Скрипт викликає `compare_metadata`, ту саму функцію, яку викликає `alembic revision --autogenerate`: нові класи проти живої бази, де ще старі таблиці:

=== "PostgreSQL"

    [`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L398-L399), рядки 398–399

    ```text
    === 6. Через пів року: MONTHLY у класах, 'monthly' у CHECK — що бачить alembic revision --autogenerate
    compare_metadata (класи ↔ база): змін 0 → []
    ```

=== "SQLite"

    [`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L316-L317), рядки 316–317

    ```text
    === 6. Через пів року: MONTHLY у класах, 'monthly' у CHECK — що бачить alembic revision --autogenerate
    compare_metadata (класи ↔ база): змін 2 → [[('modify_type', None, 'r2_enum', 'repeat_pattern', {'existing_nullable': False, 'existing_server_default': False, 'existing_comment': None}, VARCHAR(length=6), Enum('NONE', 'DAILY', 'WEEKLY', 'MONTHLY', name='repeatpattern'))], [('modify_type', None, 'r3_enum_values', 'repeat_pattern', {'existing_nullable': False, 'existing_server_default': False, 'existing_comment': None}, VARCHAR(length=6), Enum('none', 'daily', 'weekly', 'monthly', name='repeat_pattern_v'))]]
    ```

    На SQLite autogenerate щось побачив, але не те. Варіанти 2 і 3 там — `VARCHAR(6)`, а найдовше нове ім'я, `MONTHLY`, має сім літер. Тому Alembic хоче змінити тип колонки. Новий `'monthly'` у `CHECK` (варіанти 1 і 4) він не помітив і тут.

Autogenerate не помічає ні нового значення `Enum`, ні зміненого `CHECK`. Міграцію пишуть руками:

=== "`Enum` у PostgreSQL"

    ```python
    def upgrade() -> None:
        op.execute("ALTER TYPE repeat_pattern_v ADD VALUE 'monthly'")
    ```

    Перевірка після виконання: `SELECT enum_range(NULL::…)` → `{NONE,DAILY,WEEKLY,MONTHLY}`. Видалити значення з типу PostgreSQL так просто вже не вийде: `DROP VALUE` немає.

=== "`CHECK`"

    ```python
    def upgrade() -> None:
        op.drop_constraint("r1_valid", "reminders", type_="check")
        op.create_check_constraint("r1_valid", "reminders", "repeat_pattern IN ('none', 'daily', 'weekly', 'monthly')")
    ```

| | Django `choices` | 1. `String` + `CHECK` | 2. `Mapped[Enum]` | 3. `Enum` + значення | 4. `Enum` як `VARCHAR` + `CHECK` |
|---|---|---|---|---|---|
| у Python | `str` | `str` | член `Enum` | член `Enum` | член `Enum` |
| у базі | значення | значення | **ім'я** | значення | значення |
| перевіряє база (PostgreSQL) | ні | так | так, свій тип | так, свій тип | так |
| перевіряє база (SQLite) | ні | так | ні | ні | так |
| нове значення | без міграції бази | ручна міграція | `ALTER TYPE` руками | `ALTER TYPE` руками | ручна міграція |

**Що обрати.** Для більшості випадків — **варіант 4**: член `Enum` у Python, у базі звичайний `VARCHAR` зі значеннями, як у Django, і перевірка `CHECK` на будь-якій базі. Вхідні дані від клієнта все одно перевіряє Pydantic: `repeat_pattern: RepeatPattern` у схемі відповідає `422` ще до бази.

```mermaid
flowchart TD
    Q1{"неправильне значення<br>має зупинити база?"}
    Q1 -- ні --> V0["String без CHECK<br>як Django choices"]
    Q1 -- так --> Q2{"у Python потрібен<br>член RepeatPattern?"}
    Q2 -- ні --> V1["1. String + CHECK<br>як у tables.py"]
    Q2 -- так --> Q3{"окремий тип ENUM<br>у PostgreSQL?"}
    Q3 -- ні --> V4["4. Enum як VARCHAR + CHECK<br>значення 'daily' на будь-якій базі"]
    Q3 -- так --> Q4{"у базі мають бути<br>значення 'daily'?"}
    Q4 -- так --> V3["3. Enum + values_callable<br>нове значення: ALTER TYPE"]
    Q4 -- ні --> V2["2. Mapped[RepeatPattern]<br>пише імена 'DAILY'"]
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class Q1,Q2,Q3,Q4 decision;
    class V0,V2 warning;
    class V1,V3 step;
    class V4 success;
```

### Час створення: п'ять варіантів { #timestamps }

Тепер перше питання Тараса, про час. У прикладах з інтернету Дмитро найчастіше бачить такий рядок:

```python
created_at: Mapped[datetime.datetime] = mapped_column(server_default=text("TIMEZONE('utc', now())"))
```

Виглядає надійно: «записуй в UTC». Але час без поясу — як фото годинника без підпису міста. Стрілки видно, а котра це година насправді, сказати не можна.

П'ять варіантів — п'ять таблиць і ендпоінти `POST /times/t1` … `/t4`, `POST /t5` і `PATCH /t5/1` у тому самому застосунку. Відповідь кожного POST — JSON зі значенням `created_at` і його `repr` у Python. Запущено на PostgreSQL. Часовий пояс сесії бази — `Europe/Kyiv`, різниця з UTC — дві години ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L314-L370), рядки 314–370):

| | Код | DDL у PostgreSQL | У Python (`repr` з відповіді) |
|---|---|---|---|
| T1 | `server_default=text("TIMEZONE('utc', now())")` | `TIMESTAMP WITHOUT TIME ZONE DEFAULT TIMEZONE('utc', now())` | `datetime.datetime(2026, 12, 20, 21, 32, 30, 188733)` |
| T2 | `server_default=func.now()` | `TIMESTAMP WITHOUT TIME ZONE DEFAULT now()` | `datetime.datetime(2026, 12, 20, 23, 32, 30, 196792)` |
| T3 | `DateTime(timezone=True), server_default=func.now()` | `TIMESTAMP WITH TIME ZONE DEFAULT now()` | `datetime.datetime(2026, 12, 20, 23, 32, 30, 205377, tzinfo=zoneinfo.ZoneInfo(key='Europe/Kyiv'))` |
| T4 | `DateTime(timezone=True), default=lambda: datetime.now(datetime.UTC)` | `TIMESTAMP WITH TIME ZONE` (без `DEFAULT`) | `datetime.datetime(2026, 12, 20, 21, 32, 30, 214573, tzinfo=datetime.timezone.utc)` |
| T5 | `server_default=func.now(), onupdate=func.now()` | `TIMESTAMP WITH TIME ZONE DEFAULT now()` | `updated_at` змінюється на кожен `UPDATE` |

Як це бачить клієнт — запит до T3, колонки з поясом ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L336-L347), рядки 336–347):

```text
──► POST /times/t3
    SQL  BEGIN (implicit)
    SQL  SET TIME ZONE 'Europe/Kyiv'
    SQL  [cached since 0.1103s ago] {}
    SQL  INSERT INTO t3_tz_now DEFAULT VALUES RETURNING t3_tz_now.id, t3_tz_now.created_at
    SQL  [generated in 0.00008s] {}
    SQL  COMMIT
◄── 201 · SQL-запитів: 2
    {
      "created_at": "2026-12-20T23:32:30.205377+02:00",
      "repr": "datetime.datetime(2026, 12, 20, 23, 32, 30, 205377, tzinfo=zoneinfo.ZoneInfo(key='Europe/Kyiv'))"
    }
```

??? question "Подумай: T1 і T2 записані в одну мить. Чому `21:32` і `23:32`, і котра з них правильна?"
    Обидві — і жодна. Колонка без поясу зберігає лише «стрілки годинника». T1 записала час UTC, T2 — київський, і з самого значення цього не видно. У JSON обидва прийдуть без поясу (`"2026-12-20T21:32:30.188733"`), і застосунок Тараса прочитає їх як свій місцевий час. Сервер в іншому поясі прочитає `23:32` як свої `23:32`.

    T3 і T4 зберігають **момент часу** разом з поясом (`tzinfo`), і помилитися неможливо: у JSON це `+02:00` або `Z`. Так працює Django з `USE_TZ = True`. Наші таблиці мають `type_annotation_map = {datetime: DateTime(timezone=True)}`, тож кожен `Mapped[datetime]` — це T3.

Та сама мить у трьох колонках:

```mermaid
flowchart TD
    subgraph M1["Одна мить: запис о 23:32 у Києві"]
        direction LR
        now["now() у сесії<br>Europe/Kyiv"]
    end
    subgraph M2["Що лягло в колонку"]
        direction LR
        t1["T1: 21:32<br>без поясу"] ~~~ t2["T2: 23:32<br>без поясу"] ~~~ t3["T3: 23:32+02:00<br>з поясом"]
    end
    subgraph M3["Що можна сказати, прочитавши"]
        direction LR
        r12["T1, T2: стрілки є,<br>міста немає"] ~~~ r3["T3: 21:32 UTC,<br>на будь-якому сервері"]
    end
    M1 --> M2 --> M3
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class now step;
    class t1,t2 warning;
    class t3,r3 success;
    class r12 error;
```

Ще три речі, які показав запуск:

- **`TIMEZONE('utc', now())` — лише PostgreSQL.** На SQLite той самий клас падає під час запису, і клієнт отримує 500 ([`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L254-L261), рядки 254–261):

    ```text
    ──► POST /times/t1
        SQL  BEGIN (implicit)
        SQL  INSERT INTO t1_utc_naive DEFAULT VALUES RETURNING id, created_at
        SQL  [generated in 0.00009s] ()
        SQL  ROLLBACK
        помилка в ендпоінті: OperationalError: (sqlite3.OperationalError) unknown function: TIMEZONE()
    ◄── 500 · SQL-запитів: 1
        Internal Server Error
    ```

    `func.now()` діалект перекладає для кожної бази (`CURRENT_TIMESTAMP` у SQLite).

- **`now()` у PostgreSQL — час початку транзакції, а не «зараз».** Ендпоінт `PATCH /t5/1` читає рядок (транзакція вже почалась), потім 1,1 секунди «працює» всередині тієї самої транзакції і лише тоді змінює назву. `onupdate=func.now()` додає в `UPDATE` `updated_at=now()`. Для порівняння ендпоінт одразу після `UPDATE` питає в бази `clock_timestamp()`, справжній поточний час ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L372-L396), рядки 372–396):

    ```text
    ──► PATCH /t5/1
        SQL  BEGIN (implicit)
        SQL  SET TIME ZONE 'Europe/Kyiv'
        SQL  [cached since 0.1343s ago] {}
        SQL  SELECT t5_updated_at.id, t5_updated_at.title, t5_updated_at.updated_at
             FROM t5_updated_at
             WHERE t5_updated_at.id = %(pk_1)s::INTEGER
        SQL  [generated in 0.00009s] {'pk_1': 1}
        SQL  UPDATE t5_updated_at SET title=%(title)s::VARCHAR, updated_at=now() WHERE t5_updated_at.id = %(t5_updated_at_id)s::INTEGER
        SQL  [generated in 0.00016s] {'title': 'змінено', 't5_updated_at_id': 1}
        SQL  SELECT clock_timestamp()
        SQL  [generated in 0.00013s] {}
        SQL  COMMIT
        SQL  BEGIN (implicit)
        SQL  SELECT t5_updated_at.id, t5_updated_at.title, t5_updated_at.updated_at
             FROM t5_updated_at
             WHERE t5_updated_at.id = %(pk_1)s::INTEGER
        SQL  [generated in 0.00013s] {'pk_1': 1}
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 5
        {
          "до": "23:32:30.222235",
          "після UPDATE": "23:32:30.229406",
          "clock_timestamp() одразу після UPDATE": "23:32:31.334776"
        }
    ```

    `updated_at` зсунувся лише на 7 мс від часу створення (`23:32:30.222235` → `23:32:30.229406`): це мить, коли почалась транзакція PATCH, тобто перший `SET TIME ZONE`. А `clock_timestamp()` після `UPDATE` показує `23:32:31.334776`, на 1,1 секунди пізніше. Якщо транзакція довга, «час зміни» виявиться часом її початку. SQLite рахує `CURRENT_TIMESTAMP` для кожної команди окремо і з точністю до секунди: там `updated_at` зсунувся на секунду, `21:32:28` → `21:32:29` ([`column_variants_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_sqlite.txt#L298-L314), рядки 298–314).

- **T4 — час ставить Python, як `auto_now_add` у Django.** У параметрах `INSERT` видно значення з Python: `{'created_at': datetime.datetime(2026, 12, 20, 21, 32, 30, 214573, tzinfo=datetime.timezone.utc)}` ([`column_variants_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/column_variants_pg.txt#L349-L360), рядки 349–360). Ендпоінт повертає саме його, не перечитуючи з бази, тому в JSON — UTC з позначкою `Z`. У таблиці немає `DEFAULT`, тож рядок, вставлений сирим SQL, лишиться без часу (а з `NOT NULL` — не вставиться).

### `Annotated`: колонка-шаблон { #annotated }

Третє питання Тараса — про повтори. Він має рацію: у [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/notes_app/tables.py) рядок `mapped_column(primary_key=True)` повторено 10 разів, а `created_at` з `server_default` — у чотирьох класах. Змінити поведінку часу означає пройти їх усі й не пропустити жодного.

Повтор прибирає той самий `Annotated`, що вже знайомий з FastAPI (`Annotated[str, Query(...)]`): **тип + налаштування**, описані один раз ([`07_annotated.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/07_annotated.py)):

```python
from typing import Annotated

intpk = Annotated[int, mapped_column(primary_key=True)]
str200 = Annotated[str, mapped_column(String(200))]
created_at = Annotated[datetime.datetime, mapped_column(server_default=func.now())]
updated_at = Annotated[datetime.datetime, mapped_column(server_default=func.now(), onupdate=func.now())]


class Base(DeclarativeBase):
    type_annotation_map = {datetime.datetime: DateTime(timezone=True)}    # кожен datetime — з поясом


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[intpk]
    title: Mapped[str200]
    content: Mapped[str] = mapped_column(default="")     # шаблон і звичайний mapped_column разом
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]
```

DDL, який застосунок створює під час старту, і перевірка `Notebook.__table__.c.id is not Note.__table__.c.id` ([`annotated_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/annotated_pg.txt#L9-L18), рядки 9–18):

```text
CREATE TABLE notes (
	id SERIAL NOT NULL,
	title VARCHAR(200) NOT NULL,
	content VARCHAR NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
	PRIMARY KEY (id)
)

--- колонки різних таблиць — різні об'єкти: True
```

Таблиця та сама, що й без шаблонів. Кожен клас отримує **свою** колонку: `True` означає, що `id` записника і `id` нотатки — різні об'єкти, хоч описані одним рядком `intpk`.

Шаблон працює і в запитах. Дмитро створює нотатку, а потім змінює її назву: `created_at` і `updated_at` ставить база, `onupdate` з шаблону `updated_at` додає `updated_at=now()` в `UPDATE` ([`annotated_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/annotated_pg.txt#L22-L60), рядки 22–60):

```text
=== 1. POST: created_at і updated_at ставить база (server_default з шаблону)

──► POST /notes   тіло: {"title": "Купити молоко"}
    SQL  BEGIN (implicit)
    SQL  INSERT INTO notes (title, content) VALUES (%(title)s::VARCHAR, %(content)s::VARCHAR) RETURNING notes.id, notes.created_at, notes.updated_at
    SQL  [generated in 0.00012s] {'title': 'Купити молоко', 'content': ''}
    SQL  COMMIT
◄── 201 · SQL-запитів: 1
    {
      "id": 1,
      "title": "Купити молоко",
      "created_at": "2026-12-20T21:21:36.549675Z",
      "updated_at": "2026-12-20T21:21:36.549675Z"
    }

=== 2. PATCH: updated_at оновлює onupdate з шаблону

──► PATCH /notes/1   тіло: {"title": "Купити молоко і хліб"}
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.content, notes.created_at, notes.updated_at
         FROM notes
         WHERE notes.id = %(pk_1)s::INTEGER
    SQL  [generated in 0.00022s] {'pk_1': 1}
    SQL  UPDATE notes SET title=%(title)s::VARCHAR, updated_at=now() WHERE notes.id = %(notes_id)s::INTEGER
    SQL  [generated in 0.00015s] {'title': 'Купити молоко і хліб', 'notes_id': 1}
    SQL  COMMIT
    SQL  BEGIN (implicit)
    SQL  SELECT notes.updated_at
         FROM notes
         WHERE notes.id = %(pk_1)s::INTEGER
    SQL  [generated in 0.00015s] {'pk_1': 1}
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 3
    {
      "id": 1,
      "title": "Купити молоко і хліб",
      "created_at": "2026-12-20T21:21:36.549675Z",
      "updated_at": "2026-12-20T21:21:37.661454Z"
    }
```

??? question "Подумай: у шаблоні `created_at` немає `timezone=True`. Звідки `WITH TIME ZONE`?"
    З `type_annotation_map` у `Base`: він каже, що кожен `datetime` — це `DateTime(timezone=True)`. Шаблон описує **поведінку** колонки (значення за замовчуванням), а `Base` — **тип** для всього проєкту. Так налаштування не дублюються ні між колонками, ні між таблицями.

У чужих шаблонах часто трапляється `datetime.datetime.utcnow` як значення за замовчуванням. Дмитро пробує його на нагадуваннях мами, Python 3.12: `remind_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=datetime.datetime.utcnow)` і `POST /reminders` ([`annotated_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/annotated_pg.txt#L62-L73), рядки 62–73):

```text
=== 3. default=datetime.datetime.utcnow (як у прикладі) на Python 3.12+

──► POST /reminders
    SQL  BEGIN (implicit)
    SQL  INSERT INTO reminders (remind_at) VALUES (%(remind_at)s::TIMESTAMP WITHOUT TIME ZONE) RETURNING reminders.id
    SQL  [generated in 0.00018s] {'remind_at': datetime.datetime(2026, 12, 20, 21, 21, 37, 691440)}
    SQL  COMMIT
◄── 201 · SQL-запитів: 1
    {"remind_at": "2026-12-20T21:21:37.691440", "repr": "datetime.datetime(2026, 12, 20, 21, 21, 37, 691440)"}
    DeprecationWarning: datetime.datetime.utcnow() is deprecated and scheduled for removal in a future version. Use timezone-aware objects to represent datetimes in UTC: datetime.datetime.now(datetime.UTC).
    значення без поясу → у JSON немає «Z» чи «+00:00»; клієнт не знає, що це UTC
    замість нього: default=lambda: datetime.datetime.now(datetime.UTC) і DateTime(timezone=True)
```

`utcnow()` дає UTC **без** позначки поясу — та сама проблема, що й у T1 вище. Якщо час має ставити Python — `lambda: datetime.datetime.now(datetime.UTC)`; якщо база — `func.now()`.

Ще один варіант шаблону — **мітка типу** без `mapped_column` всередині: `Annotated` несе лише число, а тип колонки для мітки задає `type_annotation_map` у `Base` ([`12_repr.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/12_repr.py)):

```python
str_256 = Annotated[str, 256]                     # мітка: «рядок до 256»


class Base(DeclarativeBase):
    type_annotation_map = {str_256: String(256)}  # мітка → тип колонки


class Note(Base):
    title: Mapped[str_256]                        # → title VARCHAR(256) NOT NULL
```

DDL з мітки ([`repr_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/repr_sqlite.txt#L1-L10), рядки 1–10):

```text
--- 1. str_256 → VARCHAR(256)
CREATE TABLE notes (
	id SERIAL NOT NULL,
	title VARCHAR(256) NOT NULL,
	content VARCHAR NOT NULL,
	notebook_id INTEGER,
	done BOOLEAN NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(notebook_id) REFERENCES notebooks (id)
)
```

Різниця з `str200` вище: `str200` несе цілий `mapped_column(...)` (можна додати `default`, `index`), а `str_256` — лише тип. Обидва варіанти робочі.

### `__repr__` в `Base` { #repr }

Дмитро пише в лог сервера, що завантажив ендпоінт, щоб перевірити перенесення. Запит `GET /plain/1` до моделі без власного `__repr__` ([`repr_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/repr_sqlite.txt#L14-L25), рядки 14–25):

```text
=== 2. repr без власного __repr__: у лозі нічого не зрозуміло

──► GET /plain/1
    SQL  BEGIN (implicit)
    SQL  SELECT plain_notes.id, plain_notes.title
         FROM plain_notes
         WHERE plain_notes.id = ?
    SQL  [generated in 0.00016s] (1,)
    лог: завантажили <__main__.NoReprNote object at 0x…>
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    {"id": 1, "title": "Купити молоко"}
```

Відповідь клієнту правильна, а в лозі `<__main__.NoReprNote object at 0x…>`.
Ні id, ні назви — лише адреса в пам'яті. У Django для цього пишуть `__str__` у кожній моделі. У SQLAlchemy зручно написати `__repr__` **один раз** у `Base` — його успадкують усі моделі:

```python
class Base(DeclarativeBase):
    repr_cols_num = 3                    # показати перші N колонок
    repr_cols: tuple[str, ...] = ()      # і ще ці — для конкретної моделі

    def __repr__(self) -> str:
        """Лише колонки: relationship у repr може піти в базу."""
        cols = [f"{col}={getattr(self, col)!r}"
                for idx, col in enumerate(self.__table__.columns.keys())
                if col in self.repr_cols or idx < self.repr_cols_num]
        return f"<{self.__class__.__name__} {', '.join(cols)}>"


class Note(Base):
    repr_cols_num = 2
    repr_cols = ("done",)
    ...
```

Той самий лог у `GET /notebooks/1` з `repr` з `Base` ([`repr_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/repr_sqlite.txt#L27-L43), рядки 27–43):

```text
=== 3. repr з Base: repr_cols_num і repr_cols

──► GET /notebooks/1
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00016s] (1,)
    SQL  SELECT notes.id, notes.title, notes.content, notes.notebook_id, notes.done
         FROM notes
         WHERE notes.notebook_id = ? ORDER BY notes.id
    SQL  [generated in 0.00012s] (1,)
    лог: завантажили <Notebook id=1, title='Робота'>
    лог: нотатки [<Note id=1, title='Звіт', done=False>, <Note id=2, title='Дзвінок', done=True>]
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    {"title": "Робота", "notes": ["Звіт", "Дзвінок"]}
```

`self.__table__.columns.keys()` — це колонки таблиці, а не `relationship`. Це зроблено навмисно, і ось чому. Дмитро на хвилинку додає в рядок логу записник нотатки:

```python
log.info("<Note id=%s notebook=%r>", note.id, note.notebook)
```

Ендпоінт `GET /notes/1/log-relationship` віддає лише `id` і назву, а SQL стало два: другий `SELECT notebooks` пішов у базу тільки заради рядка в лозі ([`repr_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/repr_sqlite.txt#L45-L60), рядки 45–60):

```text
=== 4. А якщо в repr показати relationship (note.notebook)?

──► GET /notes/1/log-relationship
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.content, notes.notebook_id, notes.done
         FROM notes
         WHERE notes.id = ?
    SQL  [generated in 0.00010s] (1,)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00006s] (1,)
    лог: <Note id=1 notebook=<Notebook id=1, title='Робота'>>
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    {"id": 1, "title": "Звіт"}
```

Якщо нотатку завантажила допоміжна функція з власною сесією, яку вже закрито, той самий рядок логу валить увесь запит ([`repr_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/repr_sqlite.txt#L62-L73), рядки 62–73):

```text
    той самий лог, коли сесію вже закрила допоміжна функція:

──► GET /notes/2/log-detached
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.content, notes.notebook_id, notes.done
         FROM notes
         WHERE notes.id = ?
    SQL  [cached since 0.002987s ago] (2,)
    SQL  ROLLBACK
    помилка в ендпоінті: DetachedInstanceError: Parent instance <Note at 0x…> is not bound to a Session; lazy load operation of attribute 'notebook' cannot proceed
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

А `repr` з `Base`, який показує лише колонки, працює і після закриття ([`repr_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/repr_sqlite.txt#L75-L86), рядки 75–86):

```text
    а repr з Base після закриття сесії:

──► GET /notes/2/log-detached-base
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.content, notes.notebook_id, notes.done
         FROM notes
         WHERE notes.id = ?
    SQL  [cached since 0.005047s ago] (2,)
    SQL  ROLLBACK
    лог: завантажили <Note id=2, title='Дзвінок', done=True>
◄── 200 · SQL-запитів: 1
    {"id": 2, "title": "Дзвінок"}
```

??? question "Подумай: чим небезпечний `repr`, який ходить у базу?"
    `repr` викликають неявно: `print`, лог, налагоджувач, повідомлення про помилку. Якщо він звертається до `relationship`, кожен такий виклик — прихований `SELECT` (у списку зі ста нотаток — сто запитів), а поза сесією — нова помилка замість зрозумілого повідомлення про стару. А в `AsyncSession` такий `repr` падає завжди (`MissingGreenlet`).

### `__table_args__`: індекси й обмеження { #table-args }

Дані перенесено. Через тиждень Тарас знаходить у записнику «Робота» дві нотатки «Звіт» і нотатку з пріоритетом `-1`. Форма такого не пропустила б, але один скрипт імпорту писав у базу напряму.

Правило, яке живе лише у формі, — як табличка «не заходити» без замка. Замок — це обмеження в самій таблиці. У Django індекси й обмеження живуть у `class Meta: indexes / constraints`. У SQLAlchemy це кортеж `__table_args__` у класі моделі ([`17_table_args.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/17_table_args.py)):

```python
class Note(Base):
    __tablename__ = "notes"
    __table_args__ = (
        Index("ix_notes_title", "title"),
        CheckConstraint("priority > 0", name="ck_notes_priority_positive"),
        UniqueConstraint("notebook_id", "title", name="uq_notes_notebook_title"),
        {"comment": "нотатки користувача"},          # словник — лише ОСТАННІМ
    )
    priority: Mapped[int | None]


class Notebook(Base):
    title: Mapped[str] = mapped_column(String(50), index=True)   # скорочення для одного стовпця
```

DDL, який з цього будує SQLAlchemy під час старту застосунку (однаковий для SQLite і PostgreSQL, лише `id INTEGER` / `SERIAL`; [`table_args_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/table_args_pg.txt#L3-L15), рядки 3–15):

```text
--- 1. DDL з __table_args__
CREATE TABLE notes (
	id SERIAL NOT NULL,
	title VARCHAR(200) NOT NULL,
	priority INTEGER,
	notebook_id INTEGER NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT ck_notes_priority_positive CHECK (priority > 0),
	CONSTRAINT uq_notes_notebook_title UNIQUE (notebook_id, title),
	FOREIGN KEY(notebook_id) REFERENCES notebooks (id)
)
CREATE INDEX ix_notebooks_title ON notebooks (title)
CREATE INDEX ix_notes_title ON notes (title)
```

`CheckConstraint` і `UniqueConstraint` потрапляють у `CREATE TABLE`. `Index` — окрема команда: індекс не обмежує дані, а лише прискорює пошук. Словник не на останньому місці SQLAlchemy не приймає: `ArgumentError: 'SchemaItem' object, such as a 'Column' or a 'Constraint' expected, got {'comment': 'x'}`.

Що пропускає база. Дмитро повторює імпорт Тараса через API: `POST /notes` з поганими даними, в обхід форми. Pydantic-схема тут свідомо нічого не перевіряє, тож усе вирішує таблиця. Обробник `IntegrityError` перетворює відмову `CHECK` на `422`, а `UNIQUE` — на `409 Conflict`:

=== "PostgreSQL"

    [`table_args_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/table_args_pg.txt#L17-L51), рядки 17–51

    ```text
    --- 2. Що пропускає база

    ──► POST /notes   тіло: {"title": "Звіт", "priority": 2}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (%(title)s::VARCHAR, %(priority)s::INTEGER, %(notebook_id)s::INTEGER) RETURNING notes.id
        SQL  [generated in 0.00012s] {'title': 'Звіт', 'priority': 2, 'notebook_id': 1}
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 1
        {"id": 1, "title": "Звіт", "priority": 2}

    ──► POST /notes   тіло: {"title": "План", "priority": -1}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (%(title)s::VARCHAR, %(priority)s::INTEGER, %(notebook_id)s::INTEGER) RETURNING notes.id
        SQL  [cached since 0.01072s ago] {'title': 'План', 'priority': -1, 'notebook_id': 1}
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 1
        {"detail": "new row for relation \"notes\" violates check constraint \"ck_notes_priority_positive\""}

    ──► POST /notes   тіло: {"title": "Дзвінок", "priority": null}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (%(title)s::VARCHAR, %(priority)s::INTEGER, %(notebook_id)s::INTEGER) RETURNING notes.id
        SQL  [cached since 0.0142s ago] {'title': 'Дзвінок', 'priority': None, 'notebook_id': 1}
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 1
        {"id": 3, "title": "Дзвінок", "priority": null}

        той самий title у тому ж записнику:

    ──► POST /notes   тіло: {"title": "Звіт", "priority": 1}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (%(title)s::VARCHAR, %(priority)s::INTEGER, %(notebook_id)s::INTEGER) RETURNING notes.id
        SQL  [cached since 0.02181s ago] {'title': 'Звіт', 'priority': 1, 'notebook_id': 1}
        SQL  ROLLBACK
    ◄── 409 · SQL-запитів: 1
        {"detail": "duplicate key value violates unique constraint \"uq_notes_notebook_title\""}
    ```

=== "SQLite"

    [`table_args_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/table_args_sqlite.txt#L17-L51), рядки 17–51

    ```text
    --- 2. Що пропускає база

    ──► POST /notes   тіло: {"title": "Звіт", "priority": 2}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (?, ?, ?)
        SQL  [generated in 0.00012s] ('Звіт', 2, 1)
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 1
        {"id": 1, "title": "Звіт", "priority": 2}

    ──► POST /notes   тіло: {"title": "План", "priority": -1}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (?, ?, ?)
        SQL  [cached since 0.003783s ago] ('План', -1, 1)
        SQL  ROLLBACK
    ◄── 422 · SQL-запитів: 1
        {"detail": "CHECK constraint failed: ck_notes_priority_positive"}

    ──► POST /notes   тіло: {"title": "Дзвінок", "priority": null}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (?, ?, ?)
        SQL  [cached since 0.006782s ago] ('Дзвінок', None, 1)
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 1
        {"id": 2, "title": "Дзвінок", "priority": null}

        той самий title у тому ж записнику:

    ──► POST /notes   тіло: {"title": "Звіт", "priority": 1}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, priority, notebook_id) VALUES (?, ?, ?)
        SQL  [cached since 0.009814s ago] ('Звіт', 1, 1)
        SQL  ROLLBACK
    ◄── 409 · SQL-запитів: 1
        {"detail": "UNIQUE constraint failed: notes.notebook_id, notes.title"}
    ```

Коротко:

| Вставка | SQLite | PostgreSQL |
|---|---|---|
| `priority=2` | `201`, записано | `201`, записано |
| `priority=-1` | `422`: `CHECK constraint failed: ck_notes_priority_positive` | `422`: `new row for relation "notes" violates check constraint "ck_notes_priority_positive"` |
| `priority=None` | **`201`, записано** | **`201`, записано** |
| той самий `title` у тому ж записнику | `409`: `UNIQUE constraint failed: notes.notebook_id, notes.title` | `409`: `duplicate key value violates unique constraint "uq_notes_notebook_title"` |

??? question "Подумай: чому `priority=None` пройшов `CHECK (priority > 0)`?"
    `NULL > 0` — це не `False`, а `NULL` («невідомо»). `CHECK` відкидає рядок лише тоді, коли умова **хибна**, а «невідомо» пропускає. Якщо `NULL` не можна — колонка без `| None` (це `NOT NULL`) або умова `priority IS NOT NULL AND priority > 0`.

**Ім'я обмеження — частина повідомлення про помилку.** Саме його бачиш у логах і саме його Alembic пише в `op.drop_constraint(...)`. Тому імена пишуть чітко й за шаблоном: `ck_<таблиця>_<суть>`, `uq_…`, `ix_…` (одрук в імені, як-от `checl_…` замість `ck_…`, житиме в базі, поки не перейменуєш його міграцією).

**Чи працює індекс** — питай у бази. Дмитро додає 500 нотаток (`POST /notes/bulk?n=500`) і службовий ендпоінт `GET /debug/explain`, який повертає план запиту `WHERE title = 'нотатка 7'`:

=== "SQLite"

    [`table_args_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/table_args_sqlite.txt#L53-L65), рядки 53–65

    ```text
    --- 3. Чи використовує база індекс (EXPLAIN)

    ──► POST /notes/bulk?n=500
    ◄── 201 · SQL-запитів: 500
        {"inserted": 500}

    ──► GET /debug/explain?title=нотатка 7
        SQL  BEGIN (implicit)
        SQL  EXPLAIN QUERY PLAN SELECT id FROM notes WHERE title = ?
        SQL  [generated in 0.00008s] ('нотатка 7',)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        ["SEARCH notes USING COVERING INDEX ix_notes_title (title=?)"]
    ```

=== "PostgreSQL"

    [`table_args_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/table_args_pg.txt#L53-L70), рядки 53–70

    ```text
    --- 3. Чи використовує база індекс (EXPLAIN)

    ──► POST /notes/bulk?n=500
    ◄── 201 · SQL-запитів: 1
        {"inserted": 500}

    ──► GET /debug/explain?title=нотатка 7
        SQL  BEGIN (implicit)
        SQL  ANALYZE notes
        SQL  [generated in 0.00008s] {}
        SQL  EXPLAIN SELECT id FROM notes WHERE title = %(t)s
        SQL  [generated in 0.00009s] {'t': 'нотатка 7'}
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        [
          "Index Scan using ix_notes_title on notes  (cost=0.27..8.29 rows=1 width=4)",
          "  Index Cond: ((title)::text = 'нотатка 7'::text)"
        ]
    ```

    На PostgreSQL ендпоінт спершу виконує `ANALYZE notes`: оновлює статистику таблиці, з якою планувальник вибирає спосіб пошуку.

`POST /notes/bulk` лише готує дані, його SQL у вивід не друкується. Лічильник усе одно видно: на SQLite 500 рядків пішли 500 окремими `INSERT`, на PostgreSQL — одним пакетним.

Django ↔ SQLAlchemy:

| Django `Meta` | SQLAlchemy |
|---|---|
| `db_index=True` | `mapped_column(index=True)` |
| `indexes = [models.Index(fields=["title"], name="…")]` | `Index("…", "title")` у `__table_args__` |
| `constraints = [models.CheckConstraint(condition=Q(priority__gt=0), name="…")]` | `CheckConstraint("priority > 0", name="…")` |
| `constraints = [models.UniqueConstraint(fields=["notebook", "title"], name="…")]` | `UniqueConstraint("notebook_id", "title", name="…")` |
| `db_table_comment = "…"` | `{"comment": "…"}` останнім у `__table_args__` |

`CHECK` у Django — це той самий SQL, але ти пишеш його через `Q`. У SQLAlchemy — рядком SQL, тому одрук у назві колонки з'явиться лише на `create_all` чи в міграції, не раніше.

## Зв'язки: `ForeignKey` і `relationship` { #relationships }

Колонки готові. Тепер перший пункт зі списку Дмитра: зв'язки. У Django він писав `notebook = models.ForeignKey(Notebook, ...)` і отримував усе одразу. У SQLAlchemy в класі `Note` два рядки про той самий записник, і спершу це виглядає як повтор.

### `ForeignKey` — для бази, `relationship` — для Python { #fk-vs-relationship }

Уяви картку в картотеці. На ній написано номер шухляди, де лежить записник: це `ForeignKey`, звичайне число в колонці. А `relationship` — рука, яка за цим номером сама відкриває шухляду й дає тобі записник. Номер потрібен базі, рука — тобі в Python.

??? question "Подумай: якщо `relationship` не створює колонки, навіщо він узагалі?"
    Без нього в тебе є лише `note.notebook_id == 1`. Щоб отримати назву записника, довелося б щоразу писати `session.get(Notebook, note.notebook_id)`. `relationship` робить це за тебе: `note.notebook.title`. А ще він знає зворотний бік (`nb.notes`), уміє додавати в колекцію і каже сесії, у якому порядку робити `INSERT`.

У Django `ForeignKey` робить дві роботи одразу: колонку `notebook_id` і атрибут `note.notebook`. У SQLAlchemy це два рядки. Перевірка:

```python
note = Note(user_id=nb.user_id, notebook=nb, title="План на тиждень")
session.add(note); session.flush()
print("note.notebook_id →", note.notebook_id)
print("note.notebook    →", note.notebook)
print("nb.notes         →", [n.title for n in nb.notes])
```

```text
note.notebook_id → 1
note.notebook    → <notes_app.tables.Notebook object at 0x7d319ed75e50>
nb.notes         → ['План на тиждень']
```

А в самій таблиці `notes` колонок `notebook` чи `tags` немає: `[c.name for c in Note.__table__.columns]` повертає `['id', 'user_id', 'notebook_id', 'title', 'content', 'priority', 'is_pinned', 'is_archived', 'due_date', 'created_at', 'updated_at']`, а `relationship` у класі чотири: `['user', 'notebook', 'tags', 'reminders']`.

```mermaid
graph LR
    subgraph PY["Клас Note у Python"]
        fk["notebook_id: Mapped[int | None]<br>mapped_column(ForeignKey)"]
        rel["notebook: Mapped[Notebook | None]<br>relationship()"]
    end
    subgraph DB["Таблиця notes у базі: колонки notebook немає"]
        col["notebook_id INTEGER<br>REFERENCES notebooks(id)"]
    end
    obj["об'єкт Notebook<br>«Робота»"]
    fk -- "колонка" --> col
    rel -- "читає notebook_id,<br>дає об'єкт" --> obj
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class fk,col step;
    class rel warning;
    class obj success;
```

### Чотири види зв'язків { #relationship-kinds }

У Django вид зв'язку видно з назви поля: `OneToOneField`, `ForeignKey`, `ManyToManyField`. У SQLAlchemy його задають два рішення: **де стоїть `ForeignKey`** (і чи він `unique`) і **що стоїть у `Mapped[...]` для `relationship`** — один об'єкт чи `list[...]` ([`10_relationships.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/10_relationships.py)):

| Вид | У проєкті | Django | SQLAlchemy: колонка | SQLAlchemy: `relationship` |
|---|---|---|---|---|
| один до одного | `User` ── `UserProfile` | `OneToOneField(User)` | `ForeignKey("users.id"), unique=True` | <code>profile: Mapped["UserProfile &#124; None"]</code> — один об'єкт з обох боків |
| багато до одного | `Note` → `Notebook` | `ForeignKey(Notebook)` | <code>notebook_id: Mapped[int &#124; None] = mapped_column(ForeignKey("notebooks.id"))</code> | <code>notebook: Mapped[Notebook &#124; None]</code> |
| один до багатьох | `Notebook` → `notes` | `related_name='notes'` | та сама колонка `notebook_id` — нової немає | `notes: Mapped[list["Note"]]` |
| багато до багатьох | `Note` ── `Tag` | `ManyToManyField(Tag)` | окрема `Table("note_tags", …)` з двома FK | `tags: Mapped[list[Tag]] = relationship(secondary=note_tags)` |

Ті самі зв'язки на таблицях проєкту. Кожна лінія — це колонка з `ForeignKey`, а не `relationship`:

```mermaid
erDiagram
    users ||--o| user_profiles : "1:1, user_id UNIQUE"
    users ||--o{ notebooks : "1:N, user_id"
    notebooks |o--o{ notes : "N:1, notebook_id SET NULL"
    notes ||--o{ note_tags : "note_id CASCADE"
    tags ||--o{ note_tags : "tag_id CASCADE"
    notes ||--o{ reminders : "note_id CASCADE"
    note_tags {
        INTEGER note_id PK
        INTEGER tag_id PK
    }
```

«Багато до одного» й «один до багатьох» — **один і той самий зв'язок**, на який дивляться з різних боків: колонка одна (`notes.notebook_id`), а `relationship` два. `back_populates` пов'язує їх між собою.

```python
class Notebook(Base):
    notes: Mapped[list["Note"]] = relationship(back_populates="notebook")          # 1:N — список


class Note(Base):
    notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id", ondelete="SET NULL"))
    notebook: Mapped[Notebook | None] = relationship(back_populates="notes")       # N:1 — один об'єкт
```

Дмитро перевіряє всі чотири види на API. Спершу він заводить маму: `POST /users` з профілем, `POST /users/1/notebooks` — записник «Робота», і дві нотатки з тегами. Ось друга з них: тег «дім» уже є в базі, тож SQLAlchemy лише додає пару в таблицю-зв'язку ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L82-L100), рядки 82–100):

```text
──► POST /notes   тіло: {"title": "Звіт", "notebook_id": 1, "tags": ["дім"]}
    SQL  BEGIN (implicit)
    SQL  SELECT tags.id, tags.name
         FROM tags
         WHERE tags.name = ?
    SQL  [cached since 0.007909s ago] ('дім',)
    SQL  INSERT INTO notes (notebook_id, title) VALUES (?, ?)
    SQL  [cached since 0.007087s ago] (1, 'Звіт')
    SQL  INSERT INTO note_tags (note_id, tag_id) VALUES (?, ?)
    SQL  [generated in 0.00006s] (2, 1)
    SQL  COMMIT
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.user_id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [cached since 0.005147s ago] (1,)
    SQL  ROLLBACK
◄── 201 · SQL-запитів: 4
    {"id": 2, "title": "Звіт", "notebook": {"title": "Робота"}, "tags": [{"name": "дім"}]}
```

Тепер читання. Ендпоінти повертають об'єкти ORM, а вкладені `response_model` проходять по зв'язках. Користувач: `profile` — один об'єкт (1:1), `notebooks` — список (1:N). Нотатка: `notebook` — один об'єкт (N:1), `tags` — список (M:N). І M:N з іншого боку — нотатки тегу «дім» ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L102-L161), рядки 102–161):

```text
=== 2. 1:1 і 1:N: GET користувача — profile один об'єкт, notebooks список

──► GET /users/1
    SQL  BEGIN (implicit)
    SQL  SELECT users.id, users.username
         FROM users
         WHERE users.id = ?
    SQL  [generated in 0.00008s] (1,)
    SQL  SELECT user_profiles.id, user_profiles.user_id, user_profiles.bio
         FROM user_profiles
         WHERE ? = user_profiles.user_id
    SQL  [generated in 0.00014s] (1,)
    SQL  SELECT notebooks.id, notebooks.user_id, notebooks.title
         FROM notebooks
         WHERE ? = notebooks.user_id
    SQL  [generated in 0.00008s] (1,)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 3
    {"username": "olena", "profile": {"bio": "люблю списки"}, "notebooks": [{"title": "Робота"}]}

=== 3. N:1 і M:N: GET нотатки — notebook один об'єкт, tags список

──► GET /notes/1
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE notes.id = ?
    SQL  [generated in 0.00009s] (1,)
    SQL  SELECT notebooks.id, notebooks.user_id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [cached since 0.01625s ago] (1,)
    SQL  SELECT tags.id, tags.name
         FROM tags, note_tags
         WHERE ? = note_tags.note_id AND tags.id = note_tags.tag_id
    SQL  [generated in 0.00008s] (1,)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 3
    {
      "id": 1,
      "title": "Купити молоко",
      "notebook": {"title": "Робота"},
      "tags": [{"name": "дім"}, {"name": "покупки"}]
    }

=== 4. M:N з іншого боку: нотатки тегу «дім»

──► GET /tags/дім/notes
    SQL  BEGIN (implicit)
    SQL  SELECT tags.id, tags.name
         FROM tags
         WHERE tags.name = ?
    SQL  [cached since 0.02504s ago] ('дім',)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes, note_tags
         WHERE ? = note_tags.tag_id AND notes.id = note_tags.note_id
    SQL  [generated in 0.00009s] (1,)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    [{"title": "Купити молоко"}, {"title": "Звіт"}]
```

Кожен зв'язок, до якого звернулась серіалізація, — окремий `SELECT`: три SQL на користувача, три на нотатку. Як прибрати ці запити, Дмитро розбере в розділі [про кількість запитів](#loading).

Останній запит — `back_populates` у дії. Ендпоінт додає чернетку через список `notebook.notes.append(draft)` і ще до `commit()` друкує в консоль сервера `draft.notebook` ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L163-L180), рядки 163–180):

```text
=== 5. back_populates: додали нотатку з одного боку — видно з іншого

──► POST /notebooks/1/draft
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.user_id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00007s] (1,)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [generated in 0.00006s] (1,)
    draft.notebook → Робота (ще до commit)
    SQL  INSERT INTO notes (notebook_id, title) VALUES (?, ?)
    SQL  [cached since 0.0298s ago] (1, 'Чернетка')
    SQL  COMMIT
◄── 201 · SQL-запитів: 3
    {"id": 3, "notebook_id": 1}
```

`append` одразу заповнив `draft.notebook`, ще до `commit()`: `back_populates` синхронізує обидва боки в пам'яті. У базі лише одна колонка, і вона заповниться під час `flush` (`INSERT … (1, 'Чернетка')`).

**Один до одного тримається на `unique=True`.** З ним база сама не пустить другий профіль. DDL ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L1-L9), рядки 1–9) і `POST /users/1/profile` для мами, у якої профіль уже є; обробник `IntegrityError` відповідає `409 Conflict` ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L182-L190), рядки 182–190):

```text
=== DDL (PostgreSQL)
CREATE TABLE user_profiles (
	id SERIAL NOT NULL,
	user_id INTEGER NOT NULL,
	bio VARCHAR(200) NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (user_id),
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
)

=== 6. 1:1: другий профіль для olena — unique=True не пускає → 409

──► POST /users/1/profile   тіло: {"bio": "другий"}
    SQL  BEGIN (implicit)
    SQL  INSERT INTO user_profiles (user_id, bio) VALUES (?, ?)
    SQL  [cached since 0.043s ago] (1, 'другий')
    SQL  ROLLBACK
◄── 409 · SQL-запитів: 1
    {"detail": "UNIQUE constraint failed: user_profiles.user_id"}
```

??? question "Подумай: а якщо `unique=True` забути, а `relationship` залишити з одним об'єктом?"
    Тоді зв'язок «один до одного» лише в Python, а в базі це звичайне «один до багатьох». База прийме два профілі, а SQLAlchemy віддасть один з них і попередить ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L203-L230), рядки 203–230):

    ```text
    === 8. 1:1 БЕЗ unique=True: база приймає два профілі

    ──► POST /u2-demo
        SQL  BEGIN (implicit)
        SQL  INSERT INTO u2 (id) VALUES (?)
        SQL  [generated in 0.00009s] (1,)
        SQL  INSERT INTO p2 (user_id) VALUES (?) RETURNING id
        SQL  [generated in 0.00005s (insertmanyvalues) 1/2 (ordered; batch not supported)] (1,)
        SQL  INSERT INTO p2 (user_id) VALUES (?) RETURNING id
        SQL  [insertmanyvalues 2/2 (ordered; batch not supported)] (1,)
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 3
        {"профілів у базі для u2.id=1": 2}

    ──► GET /u2/1/profile
        SQL  BEGIN (implicit)
        SQL  SELECT u2.id
             FROM u2
             WHERE u2.id = ?
        SQL  [generated in 0.00008s] (1,)
        SQL  SELECT p2.id, p2.user_id
             FROM p2
             WHERE ? = p2.user_id
        SQL  [generated in 0.00010s] (1,)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        {"profile.id": 1}
        SAWarning: Multiple rows returned with uselist=False for lazily-loaded attribute 'U2.profile'
    ```

    Клієнт отримав `200` і перший профіль. Про другий знає лише попередження в консолі сервера.

    Django `OneToOneField` додає `UNIQUE` сам. У SQLAlchemy це твоє рішення, тому `unique=True` у FK — обов'язкова половина зв'язку «один до одного».

**Багато до багатьох** — таблиця-зв'язка з двох FK, і обидва разом утворюють первинний ключ. Після «Купити молоко» з тегами «дім» і «покупки» та «Звіт» з тегом «дім» у ній лежать пари `(note_id, tag_id)` ([`relationships_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationships_sqlite.txt#L192-L201), рядки 192–201):

```text
=== 7. M:N: таблиця-зв'язка у базі

──► GET /note-tags
    SQL  BEGIN (implicit)
    SQL  SELECT note_tags.note_id, note_tags.tag_id
         FROM note_tags ORDER BY note_tags.note_id, note_tags.tag_id
    SQL  [generated in 0.00006s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [[1, 1], [1, 2], [2, 1]]
```

Django створює таку таблицю сам (`hello_app_note_tags`, з окремим `id`), тут описуєш її ти. Коли зв'язку потрібні власні дані (наприклад, «коли тег додано»), таблицю-зв'язку роблять повноцінним класом — у Django це `ManyToManyField(through=...)`.

### `back_populates`: два боки одного зв'язку { #back-populates }

Дмитро додає чернетку в записник «Робота» через список: `work.notes.append(draft)`. І одразу, ще до `commit()`, питає `draft.notebook`.

??? question "Подумай: колонка `notebook_id` заповниться лише під час `flush`. Що поверне `draft.notebook` до нього?"
    Залежить від того, чи знають два `relationship` один про одного. Якщо їх пов'язано через `back_populates`, SQLAlchemy заповнить другий бік у пам'яті одразу: `Робота`. Якщо ні — `None`, аж до `commit()`. Перевіримо всі три варіанти.

`back_populates="notebook"` каже SQLAlchemy: `Notebook.notes` і `Note.notebook` — це **один** зв'язок, побачений з двох боків. Три варіанти на тій самій парі записник ↔ нотатка ([`13_back_populates.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/13_back_populates.py)). Для кожного — окремий застосунок з тим самим ендпоінтом `POST /notebooks/1/notes`: він додає чернетку через `work.notes.append(draft)` і повертає, що бачив у `draft.notebook` до і після `commit()` ([`back_populates_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/back_populates_sqlite.txt#L3-L56), рядки 3–56):

```text
--- 1. back_populates з обох боків

──► POST /notebooks/1/notes
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00011s] (1,)
    SQL  SELECT notes.id, notes.title, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [generated in 0.00008s] (1,)
    SQL  INSERT INTO notes (title, notebook_id) VALUES (?, ?)
    SQL  [generated in 0.00009s] ('Чернетка', 1)
    SQL  COMMIT
◄── 201 · SQL-запитів: 3
    {"до commit: draft.notebook": "Робота", "після commit: draft.notebook_id": 1, "draft.notebook": "Робота"}

--- 2. два relationship БЕЗ back_populates

──► POST /notebooks/1/notes
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00017s] (1,)
    SQL  SELECT notes.id, notes.title, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [generated in 0.00010s] (1,)
    SQL  INSERT INTO notes (title, notebook_id) VALUES (?, ?)
    SQL  [generated in 0.00009s] ('Чернетка', 1)
    SQL  COMMIT
◄── 201 · SQL-запитів: 3
    {"до commit: draft.notebook": null, "після commit: draft.notebook_id": 1, "draft.notebook": "Робота"}
    SAWarning: relationship 'Note.notebook' will copy column notebooks.id to column notes.notebook_id, which conflicts with relationship(s): 'Notebook.notes' (copies notebooks.id to notes.notebook_id).

--- 3. backref — relationship лише в Notebook

──► POST /notebooks/1/notes
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00010s] (1,)
    SQL  SELECT notes.id, notes.title, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [generated in 0.00007s] (1,)
    SQL  INSERT INTO notes (title, notebook_id) VALUES (?, ?)
    SQL  [generated in 0.00007s] ('Чернетка', 1)
    SQL  COMMIT
◄── 201 · SQL-запитів: 3
    {"до commit: draft.notebook": "Робота", "після commit: draft.notebook_id": 1, "draft.notebook": "Робота"}
```

SQL у всіх трьох однаковий, і в базу записується те саме. Різниця лише в тому, що ендпоінт бачив у пам'яті до `commit()`: `"Робота"` чи `null`.

- **Без `back_populates`** два `relationship` нічого не знають один про одного. Після `work.notes.append(draft)` бік `draft.notebook` до `commit()` порожній. У базу все одно записується правильно, але SQLAlchemy попереджає: два зв'язки пишуть в одну колонку.
- **`backref="notebook"`** — старіший запис: `relationship` лише з одного боку, а другий атрибут SQLAlchemy додає сам. Працює так само, але `Note.notebook` не видно в класі `Note`, і редактор не підкаже ні атрибут, ні його тип.

Перший варіант крок за кроком:

```mermaid
flowchart TD
    subgraph B1["work.notes.append(draft)"]
        direction LR
        b1a["work.notes<br>+ Чернетка"] --> b1b["back_populates:<br>draft.notebook = Робота"]
    end
    subgraph B2["до commit()"]
        direction LR
        b2a["draft.notebook → Робота"] ~~~ b2b["notebook_id у базі<br>ще не записано"]
    end
    subgraph B3["commit(): flush"]
        direction LR
        b3a["INSERT INTO notes<br>notebook_id = 1"]
    end
    subgraph B4["після commit()"]
        direction LR
        b4a["draft.notebook_id → 1<br>draft.notebook → Робота"]
    end
    B1 --> B2 --> B3 --> B4
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class b1a,b3a step;
    class b1b warning;
    class b2a,b4a success;
    class b2b decision;
```

Тому в новому коді — `back_populates` з обох боків. Django робить це сам: `ForeignKey(related_name="notes")` одразу дає обидва боки, `note.notebook` і `notebook.notes`.

### Фільтрований зв'язок: `primaryjoin` { #primaryjoin }

Тарас хоче на головній сторінці записника бачити лише закріплені нотатки. Дмитро думає: «Зроблю окремий атрибут `notebook.pinned_notes`, як `notes`, тільки з умовою». `primaryjoin` задає умову зв'язку замість звичайної `Notebook.id == Note.notebook_id` ([`14_primaryjoin.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/14_primaryjoin.py)). Записник «Робота»: Звіт (закріплена), Дзвінок, План (закріплена). Ендпоінти: `GET /notebooks/1/pinned` читає `pinned_notes`, `POST /notebooks/1/pinned` додає в нього закріплену «Чернетку», `GET /notebooks/1/notes` показує, що насправді лежить у записнику.

=== "A. `primaryjoin` + `back_populates`"

    ```python
    pinned_notes: Mapped[list["Note"]] = relationship(
        back_populates="notebook",
        primaryjoin="and_(Notebook.id == Note.notebook_id, Note.is_pinned == True)",
    )
    ```

    [`primaryjoin_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/primaryjoin_sqlite.txt#L3-L61), рядки 3–61

    ```text
    === A. primaryjoin + back_populates (як у поширених прикладах)

    ──► GET /notebooks/1/pinned
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [generated in 0.00012s] (1,)
        SQL  SELECT notebooks_1.id, notes.id, notes.title, notes.is_pinned, notes.notebook_id
             FROM notebooks AS notebooks_1 JOIN notes ON notebooks_1.id = notes.notebook_id AND notes.is_pinned = 1
             WHERE notebooks_1.id IN (?)
        SQL  [generated in 0.00013s] (1,)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        ["Звіт", "План"]

    ──► POST /notebooks/1/pinned
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [generated in 0.00011s] (1,)
        SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
             FROM notes
             WHERE ? = notes.notebook_id AND notes.is_pinned = 1
        SQL  [generated in 0.00008s] (1,)
        SQL  ROLLBACK
        помилка в ендпоінті: ValueError: Bidirectional attribute conflict detected: Passing object <Note at 0x…> to attribute "Notebook.pinned_notes" triggers a modify event on attribute "Notebook.notes" via the backref "Note.notebook".
    ◄── 500 · SQL-запитів: 2
        Internal Server Error
        …
    ──► GET /notebooks/1/notes
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [cached since 0.00784s ago] (1,)
        SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
             FROM notes
             WHERE ? = notes.notebook_id ORDER BY notes.id
        SQL  [generated in 0.00012s] (1,)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        [["Звіт", true], ["Дзвінок", false], ["План", true]]
        SAWarning: relationship 'Notebook.pinned_notes' will copy column notebooks.id to column notes.notebook_id, which conflicts with relationship(s): 'Notebook.notes' (copies notebooks.id to notes.notebook_id).
    ```

    Читання працює. Але `Note.notebook` тепер має **два** зворотні боки, `notes` і `pinned_notes`, і перший же `append` падає: клієнт отримує 500, у записнику нічого не змінилось. А сервер ще й попереджає, що два зв'язки пишуть в одну колонку.

=== "B. `primaryjoin` + `viewonly=True`"

    ```python
    pinned_notes: Mapped[list["Note"]] = relationship(
        primaryjoin="and_(Notebook.id == Note.notebook_id, Note.is_pinned == True)",
        order_by="Note.id.desc()",
        viewonly=True,
    )
    ```

    [`primaryjoin_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/primaryjoin_sqlite.txt#L63-L105), рядки 63–105

    ```text
    === B. primaryjoin + viewonly=True + order_by

    ──► GET /notebooks/1/pinned
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [generated in 0.00008s] (1,)
        SQL  SELECT notebooks_1.id, notes.id, notes.title, notes.is_pinned, notes.notebook_id
             FROM notebooks AS notebooks_1 JOIN notes ON notebooks_1.id = notes.notebook_id AND notes.is_pinned = 1
             WHERE notebooks_1.id IN (?) ORDER BY notes.id DESC
        SQL  [generated in 0.00010s] (1,)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        ["План", "Звіт"]

    ──► POST /notebooks/1/pinned
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [generated in 0.00007s] (1,)
        SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
             FROM notes
             WHERE ? = notes.notebook_id AND notes.is_pinned = 1 ORDER BY notes.id DESC
        SQL  [generated in 0.00006s] (1,)
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 2
        {"append": "без помилки"}

    ──► GET /notebooks/1/notes
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [cached since 0.003419s ago] (1,)
        SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
             FROM notes
             WHERE ? = notes.notebook_id ORDER BY notes.id
        SQL  [generated in 0.00007s] (1,)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        [["Звіт", true], ["Дзвінок", false], ["План", true]]
    ```

    `POST` відповів `201` і `{"append": "без помилки"}`, але `INSERT` у журналі немає, і в записнику ті самі три нотатки. Зв'язок лише для читання: попереджень немає, `order_by` задає порядок, `selectinload` працює. Але `append` у нього мовчки ігнорується. Записують через основний зв'язок `notes`.

=== "C. `.and_()` у запиті"

    ```python
    select(Notebook).where(Notebook.id == nb_id).options(selectinload(Notebook.notes.and_(Note.is_pinned)))
    ```

    [`primaryjoin_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/primaryjoin_sqlite.txt#L107-L121), рядки 107–121

    ```text
    === C. без окремого relationship: .and_() у запиті

    ──► GET /notebooks/1/pinned
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
             WHERE notebooks.id = ?
        SQL  [generated in 0.00013s] (1,)
        SQL  SELECT notes.notebook_id, notes.id, notes.title, notes.is_pinned
             FROM notes
             WHERE notes.notebook_id IN (?) AND notes.is_pinned = 1 ORDER BY notes.id
        SQL  [generated in 0.00011s] (1,)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 2
        ["Звіт", "План"]
    ```

    У цьому запиті `notebook.notes` містить лише закріплені нотатки: `["Звіт", "План"]`.

    Нового атрибута немає: фільтр діє лише в цьому запиті. Django робить те саме через `prefetch_related(Prefetch("notes", queryset=Note.objects.filter(is_pinned=True)))`.

**Що обрати.** Фільтрований зв'язок, потрібний у багатьох місцях, — це варіант B з `viewonly=True`. Фільтр для одного запиту — варіант C. `back_populates` на фільтрованому зв'язку (варіант A) не ставлять.

```mermaid
flowchart TD
    Q1{"«лише закріплені»<br>потрібні в багатьох місцях?"}
    Q1 -- ні --> C["C. selectinload(<br>Notebook.notes.and_(...))"]
    Q1 -- так --> Q2{"додавати нотатки<br>через pinned_notes?"}
    Q2 -- ні --> B["B. primaryjoin<br>+ viewonly=True"]
    Q2 -- так --> A["A. back_populates:<br>ValueError на append"]
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class Q1,Q2 decision;
    class B,C success;
    class A error;
```

## DDL: що опинилось у базі { #ddl }

Таблиці створили міграції: Django — `python manage.py migrate`, SQLAlchemy — `alembic upgrade head`. Список у двох базах (`psql \dt`):

=== "Django"

    ```text
    hello_app_note, hello_app_note_tags, hello_app_notebook, hello_app_reminder,
    hello_app_shopitem, hello_app_shoppinglist, hello_app_shoppinglist_shared_with,
    hello_app_tag, hello_app_todoitem, hello_app_todolist,
    hello_app_todolist_shared_with, hello_app_userprofile,
    auth_group, auth_group_permissions, auth_permission, auth_user,
    auth_user_groups, auth_user_user_permissions,
    django_admin_log, django_content_type, django_migrations, django_session
    (22 rows)
    ```

=== "SQLAlchemy"

    ```text
    alembic_version, note_tags, notebooks, notes, reminders,
    shop_items, shopping_list_shared_with, shopping_lists, tags,
    todo_items, todo_list_shared_with, todo_lists,
    user_profiles, users
    (14 rows)
    ```

Зовнішні ключі таблиці нотаток (`psql \d`):

=== "Django: `hello_app_note`"

    ```text
    Foreign-key constraints:
        "hello_app_note_notebook_id_4ec1b179_fk_hello_app_notebook_id" FOREIGN KEY (notebook_id) REFERENCES hello_app_notebook(id) DEFERRABLE INITIALLY DEFERRED
        "hello_app_note_user_id_800d50af_fk_auth_user_id" FOREIGN KEY (user_id) REFERENCES auth_user(id) DEFERRABLE INITIALLY DEFERRED
    ```

=== "SQLAlchemy: `notes`"

    ```text
    Foreign-key constraints:
        "notes_notebook_id_fkey" FOREIGN KEY (notebook_id) REFERENCES notebooks(id) ON DELETE SET NULL
        "notes_user_id_fkey" FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    ```

??? question "Подумай: у Django написано `on_delete=models.CASCADE`. Чому в базі немає `ON DELETE CASCADE`?"
    Бо Django виконує каскад **у Python**: перед видаленням нотатки сам знаходить і видаляє залежні рядки (це видно нижче, у [DML](#dml)). База про каскад не знає. Видалиш рядок не через Django — наприклад, у `psql` — і отримаєш помилку зовнішнього ключа замість каскаду.

    SQLAlchemy пише `ondelete="CASCADE"` прямо в схему — каскад робить сама база, хто б не видаляв.

Таблиця-зв'язка тегів:

=== "Django: `hello_app_note_tags`"

    ```text
     Column  |  Type  | Collation | Nullable |             Default              
    ---------+--------+-----------+----------+----------------------------------
     id      | bigint |           | not null | generated by default as identity
     note_id | bigint |           | not null | 
     tag_id  | bigint |           | not null | 
    Indexes:
        "hello_app_note_tags_pkey" PRIMARY KEY, btree (id)
    ```

    Плюс `UNIQUE ("note_id", "tag_id")` окремим `ALTER TABLE`.

=== "SQLAlchemy: `note_tags`"

    ```text
     Column  |  Type   | Collation | Nullable | Default 
    ---------+---------+-----------+----------+---------
     note_id | integer |           | not null | 
     tag_id  | integer |           | not null | 
    Indexes:
        "note_tags_pkey" PRIMARY KEY, btree (note_id, tag_id)
    ```

Ще кілька відмінностей, видних з DDL обох баз:

| Що | Django | SQLAlchemy |
|---|---|---|
| імена таблиць | `hello_app_note`: застосунок + модель | `notes`: що написав у `__tablename__` |
| `id` | `bigint … GENERATED BY DEFAULT AS IDENTITY` | `SERIAL` (integer) |
| індекс на кожен зовнішній ключ | створює сам | ні — лише ті, що описав |
| `PositiveSmallIntegerField` | `smallint CHECK ("priority" >= 0)` | `Mapped[int]` → `INTEGER` + свій `CHECK` |
| `auto_now_add` | час ставить Python у `INSERT` | `server_default=func.now()` → `DEFAULT now()` у таблиці |

DDL кожної з тринадцяти таблиць поруч з обома класами — в [інфографіці](orm_compare.html#tables).

## DDL: міграції на весь проєкт { #migrations }

Як підключити Alembic і що таке `upgrade` / `downgrade`, ти бачив у [розділі 11](11_migrations.md). Тут — те саме на тринадцяти таблицях.

Перша міграція створює все:

=== "Django"

    ```text
    $ python manage.py makemigrations hello_app
    Migrations for 'hello_app':
      hello_app/migrations/0001_initial.py
        + Create model Notebook
        + Create model Note
        + Create model Reminder
        + Create model ShoppingList
        + Create model Tag
        + Add field tags to note
        + Create model TodoList
        + Create model TodoItem
        + Create model UserProfile
        + Create model ShopItem
        + Create index cnote_user_updated_idx on field(s) user, -updated_at of model note
        + Create index cnote_user_pinned_idx on field(s) user, is_pinned of model note
        + Create constraint cnote_priority_valid_range on model note
    ```

=== "Alembic"

    ```text
    $ alembic revision --autogenerate -m "create tables" --rev-id 0001
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'users'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'notebooks'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'shopping_lists'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'tags'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'todo_lists'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'user_profiles'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'notes'
    INFO  [alembic.autogenerate.compare.constraints] Detected added index 'cnote_user_pinned_idx' on '('user_id', 'is_pinned')'
    INFO  [alembic.autogenerate.compare.constraints] Detected added index 'cnote_user_updated_idx' on '('user_id', 'updated_at')'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'shop_items'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'shopping_list_shared_with'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'todo_items'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'todo_list_shared_with'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'note_tags'
    INFO  [alembic.autogenerate.compare.tables] Detected added table 'reminders'
    Generating …/migrations/versions/0001_create_tables.py ...  done
    ```

Тарас просить термін виконання нотатки. Дмитро додає `due_date` в обидва класи — `models.DateField(null=True, blank=True)` і `Mapped[date | None]`:

=== "Django"

    ```python
    # hello_app/migrations/0002_note_due_date.py
    dependencies = [
        ('hello_app', '0001_initial'),
    ]

    operations = [
        migrations.AddField(
            model_name='note',
            name='due_date',
            field=models.DateField(blank=True, null=True),
        ),
    ]
    ```

    ```text
    $ python manage.py sqlmigrate hello_app 0002
    BEGIN;
    --
    -- Add field due_date to note
    --
    ALTER TABLE "hello_app_note" ADD COLUMN "due_date" date NULL;
    COMMIT;
    ```

=== "Alembic"

    ```python
    # migrations/versions/0002_add_note_due_date.py
    revision: str = '0002'
    down_revision: Union[str, Sequence[str], None] = '0001'

    def upgrade() -> None:
        op.add_column('notes', sa.Column('due_date', sa.Date(), nullable=True))

    def downgrade() -> None:
        op.drop_column('notes', 'due_date')
    ```

    ```text
    $ alembic upgrade 0001:0002 --sql
    BEGIN;
    -- Running upgrade 0001 -> 0002
    ALTER TABLE notes ADD COLUMN due_date DATE;
    UPDATE alembic_version SET version_num='0002' WHERE alembic_version.version_num = '0001';
    COMMIT;
    ```

Файл Django **описує** зміну (`AddField`), і як її скасувати, Django виводить сам. Файл Alembic — дві **функції**, вперед і назад, обидві явні.

### З чим порівнюють: файли чи жива база { #compare-source }

Дмитро генерує міграцію в потязі, без доступу до бази.

=== "Django: база вимкнена"

    ```text
    RuntimeWarning: Got an error checking a consistent migration history performed for database connection 'default': … Is the server running on that host and accepting TCP/IP connections?
    Migrations for 'hello_app':
      hello_app/migrations/0002_note_due_date.py
        + Add field due_date to note
    ```

=== "Alembic: база вимкнена"

    ```text
    psycopg.OperationalError: connection failed: connection to server at "127.0.0.1", port 1 failed: Connection refused
    ```

??? question "Подумай: чому Django впорався без бази, а Alembic — ні?"
    `makemigrations` порівнює класи зі станом, **відтвореним із файлів міграцій**: прочитав `0001_initial.py`, зрозумів, які таблиці мали б бути, і порівняв з `models.py`. База потрібна лише для перевірки історії — звідси попередження, а не помилка.

    `alembic revision --autogenerate` порівнює `Base.metadata` з **живою базою**: читає з неї, які таблиці й колонки є насправді. Немає бази — нема з чим порівнювати. Тому перед autogenerate база має бути на `head`.

```mermaid
flowchart TD
    subgraph DJ["Django: makemigrations"]
        direction LR
        DJa["models.py"] --> DJc{"порівняти"}
        DJb["стан, відтворений<br>з 0001_initial.py"] --> DJc
        DJc --> DJd["0002_note_due_date.py"]
    end
    subgraph AL["Alembic: revision --autogenerate"]
        direction LR
        ALa["Base.metadata"] --> ALc{"жива база<br>доступна?"}
        ALc -- так --> ALd["порівняти з таблицями<br>бази на head"] --> ALe["нова версія<br>у versions/"]
        ALc -- ні --> ALf["OperationalError:<br>Connection refused"]
    end
    DJ ~~~ AL
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class DJa,ALa,ALd step;
    class DJc,ALc decision;
    class DJb warning;
    class DJd,ALe success;
    class ALf error;
```

### Перейменування: де губляться дані { #rename }

Тарас просить перейменувати `Notebook.description` на `about`. Дмитро змінює ім'я атрибута в обох класах:

=== "Django"

    ```text
    Was notebook.description renamed to notebook.about (a TextField)? [y/N] y
    Migrations for 'hello_app':
      hello_app/migrations/0003_rename_description_notebook_about.py
        ~ Rename field description on notebook to about
    ```

    А з `--noinput` (CI, скрипт) питати нікого:

    ```text
    Migrations for 'hello_app':
      hello_app/migrations/0003_remove_notebook_description_notebook_about.py
        - Remove field description from notebook
        + Add field about to notebook
    ```

=== "Alembic"

    ```text
    INFO  [alembic.autogenerate.compare.tables] Detected added column 'notebooks.about'
    INFO  [alembic.autogenerate.compare.tables] Detected removed column 'notebooks.description'
    ```

    ```python
    op.add_column('notebooks', sa.Column('about', sa.Text(), nullable=False))
    op.drop_column('notebooks', 'description')
    ```

Застосуй чернетку Alembic як є — і описи всіх записників зникнуть (а `NOT NULL`-колонку без значення до таблиці з рядками ще й не додати). Перейменування в Alembic пишеться руками:

```python
op.alter_column('notebooks', 'description', new_column_name='about')
```

Однакові для обох команди перевірки в CI — «класи і міграції збігаються»:

```text
$ python manage.py makemigrations --check --dry-run hello_app
No changes detected in app 'hello_app'
$ alembic check
No new upgrade operations detected.
```

## DML: записати, змінити, видалити { #dml }

Сценарій однаковий для обох: Олена створює записник «Робота», теги «дім» і «покупки», нотатку «Купити молоко» з двома тегами, нотатку «Звіт» з нагадуванням; закріплює «Звіт», міняє пріоритет, потім видаляє «Звіт». Скрипти друкують кожен SQL, що пішов у базу: Django — через `connection.execute_wrapper`, SQLAlchemy — через журнал `sqlalchemy.engine`. Довгі рядки нижче скорочено на `…`; повні — в [`expected_output/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare/expected_output).

**Записник.**

=== "Django"

    ```python
    Notebook.objects.create(user=olena, title="Робота")
    ```

    ```text
    INSERT INTO "hello_app_notebook" ("user_id", "title", "description", "color", "is_default", "created_at") VALUES (1, 'Робота', '', '#4A90E2', false, '2026-12-19 04:41:57.569201+00:00'::timestamptz) RETURNING "hello_app_notebook"."id"
    ```

=== "SQLAlchemy"

    ```python
    session.add(Notebook(user=olena, title="Робота"))
    session.commit()
    ```

    ```text
    BEGIN
    INSERT INTO notebooks (user_id, title, description, color, is_default) VALUES (%(user_id)s::INTEGER, %(title)s::VARCHAR, %(description)s::VARCHAR, %(color)s::VARCHAR, %(is_default)s) RETURNING notebooks.id, notebooks.created_at   {'user_id': 1, 'title': 'Робота', …}
    COMMIT
    ```

Django ставить `created_at` сам, з Python. SQLAlchemy не передає його зовсім — значення ставить база (`DEFAULT now()`) і повертає через `RETURNING`.

**Два теги.** Django — два `INSERT`, по одному на `create()`. SQLAlchemy — один:

```text
INSERT INTO tags (user_id, name, color) SELECT p0::INTEGER, p1::VARCHAR, p2::VARCHAR FROM (VALUES (…, 0), (…, 1)) AS imp_sen(p0, p1, p2, sen_counter) ORDER BY sen_counter RETURNING tags.id, …
```

**Нотатка з тегами (M:N).**

=== "Django"

    ```python
    milk = Note.objects.create(user=olena, title="Купити молоко")
    milk.tags.add(home, buy)
    ```

    ```text
    INSERT INTO "hello_app_note" (…) VALUES (1, NULL, 'Купити молоко', …) RETURNING "hello_app_note"."id"
    INSERT INTO "hello_app_note_tags" ("note_id", "tag_id") SELECT * FROM UNNEST(('{1,1}'::int2[])::bigint[], ('{1,2}'::int2[])::bigint[]) ON CONFLICT DO NOTHING
    ```

=== "SQLAlchemy"

    ```python
    session.add(Note(user=olena, title="Купити молоко", tags=[home, buy]))
    session.commit()
    ```

    ```text
    BEGIN
    INSERT INTO notes (user_id, notebook_id, title, …) VALUES (…) RETURNING notes.id, notes.created_at, notes.updated_at
    INSERT INTO note_tags (note_id, tag_id) VALUES (%(note_id)s::INTEGER, %(tag_id)s::INTEGER)   [{'note_id': 1, 'tag_id': 1}, {'note_id': 1, 'tag_id': 2}]
    COMMIT
    ```

**Закріпити «Звіт».**

=== "Django"

    ```python
    report.is_pinned = True
    report.save(update_fields=["is_pinned"])
    ```

    ```text
    UPDATE "hello_app_note" SET "is_pinned" = true WHERE "hello_app_note"."id" = 2
    ```

=== "SQLAlchemy"

    ```python
    report.is_pinned = True
    session.commit()
    ```

    ```text
    BEGIN
    UPDATE notes SET is_pinned=%(is_pinned)s, updated_at=now() WHERE notes.id = %(notes_id)s::INTEGER   {'is_pinned': True, 'notes_id': 2}
    COMMIT
    ```

??? question "Подумай: у Django-класі `updated_at` має `auto_now=True`. Чому Django його не оновив?"
    `update_fields=["is_pinned"]` наказує записати **лише** `is_pinned`, і `auto_now` не спрацьовує для поля, якого немає в списку. Без `update_fields` Django переписав би всі колонки рядка (і `updated_at` теж).

    SQLAlchemy сам стежить, що змінилось, і пише лише `is_pinned`. А `updated_at=now()` додав `onupdate=func.now()` з класу.

**Видалити «Звіт» разом з нагадуванням.**

=== "Django"

    ```python
    report.delete()
    ```

    ```text
    DELETE FROM "hello_app_note_tags" WHERE "hello_app_note_tags"."note_id" IN (2)
    DELETE FROM "hello_app_reminder" WHERE "hello_app_reminder"."note_id" IN (2)
    DELETE FROM "hello_app_note" WHERE "hello_app_note"."id" IN (2)
    ```

=== "SQLAlchemy"

    ```python
    session.delete(report)
    session.commit()
    ```

    ```text
    BEGIN
    SELECT notes.id, notes.user_id, … FROM notes WHERE notes.id = %(pk_1)s::INTEGER   {'pk_1': 2}
    DELETE FROM notes WHERE notes.id = %(id)s::INTEGER   {'id': 2}
    COMMIT
    ```

Ось де видно каскад з [DDL](#ddl): Django сам шле `DELETE` у кожну залежну таблицю. SQLAlchemy з `passive_deletes=True` шле один `DELETE`, а нагадування й рядки `note_tags` стирає база через `ON DELETE CASCADE`. (`SELECT` перед ним — сесія перечитує об'єкт, бо раніше в сценарії був `rollback()`, після якого всі об'єкти вважаються застарілими.)

Хто стирає залежні рядки, крок за кроком — для того самого «Звіту» (`id = 2`):

```mermaid
flowchart TD
    subgraph D1["Django: report.delete()"]
        direction LR
        D1a["note id = 2"] --> D1b["Collector шукає<br>залежні рядки"]
    end
    subgraph D2["Django шле DELETE у кожну таблицю"]
        direction LR
        D2a["hello_app_note_tags<br>note_id IN (2)"] --> D2b["hello_app_reminder<br>note_id IN (2)"] --> D2c["hello_app_note<br>id IN (2)"]
    end
    subgraph D3["PostgreSQL"]
        direction LR
        D3a["FK без ON DELETE:<br>база нічого не стирає сама"]
    end
    subgraph S1["SQLAlchemy: session.delete() + commit()"]
        direction LR
        S1a["notes id = 2"] --> S1b["passive_deletes=True:<br>залежних не вантажить"]
    end
    subgraph S2["SQLAlchemy шле один DELETE"]
        direction LR
        S2a["DELETE FROM notes<br>WHERE id = 2"]
    end
    subgraph S3["PostgreSQL: ON DELETE CASCADE"]
        direction LR
        S3a["reminders<br>note_id = 2"] ~~~ S3b["note_tags<br>note_id = 2"]
    end
    D1 --> D2 --> D3
    S1 --> S2 --> S3
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class D1a,S1a step;
    class D1b,S1b warning;
    class D2a,D2b,D2c,S2a,S3a,S3b success;
    class D3a decision;
```

Наслідок: рядок, видалений **повз ORM** (сирий `DELETE`, інший сервіс, `psql`), у SQLAlchemy-версії все одно забере свої нагадування. У Django-версії такий `DELETE` упаде на зовнішньому ключі: у базі каскаду немає, а обмеження `DEFERRABLE INITIALLY DEFERRED` перевіряється на `COMMIT`.

## DQL: прочитати { #dql }

**Закріплені нотатки Олени.**

=== "Django"

    ```python
    Note.objects.filter(user=olena, is_pinned=True).values_list("title", flat=True)
    ```

    ```text
    SELECT "hello_app_note"."title" AS "title" FROM "hello_app_note" WHERE ("hello_app_note"."is_pinned" AND "hello_app_note"."user_id" = 1) ORDER BY "hello_app_note"."is_pinned" DESC, "hello_app_note"."priority" DESC, "hello_app_note"."updated_at" DESC
    ```

=== "SQLAlchemy"

    ```python
    session.scalars(select(Note.title).where(Note.user_id == olena.id, Note.is_pinned)).all()
    ```

    ```text
    SELECT notes.title FROM notes WHERE notes.user_id = %(user_id_1)s::INTEGER AND notes.is_pinned   {'user_id_1': 1}
    ```

Обидва повернули `['Звіт']`. Але Django дописав `ORDER BY` з `Meta.ordering` — у кожен запит до нотаток, навіть коли порядок не потрібен. SQLAlchemy робить рівно те, що написано.

**Нотатки з записником і тегами, без N+1.**

=== "Django"

    ```python
    Note.objects.filter(user=olena).select_related("notebook").prefetch_related("tags").order_by("id")
    ```

=== "SQLAlchemy"

    ```python
    session.scalars(
        select(Note).where(Note.user_id == olena.id)
        .options(joinedload(Note.notebook), selectinload(Note.tags)).order_by(Note.id)
    ).all()
    ```

План однаковий — два запити: записник через `LEFT OUTER JOIN`, теги другим запитом з `IN (…)`:

```text
SELECT note_tags.note_id, tags.id, tags.user_id, tags.name, tags.color FROM note_tags JOIN tags ON tags.id = note_tags.tag_id WHERE note_tags.note_id IN (%(primary_keys_1)s::INTEGER, %(primary_keys_2)s::INTEGER)   {'primary_keys_1': 1, 'primary_keys_2': 2}
```

Результат в обох: `[('Купити молоко', None, ['дім', 'покупки']), ('Звіт', 'Робота', [])]`.

**Скільки нотаток на тег.**

=== "Django"

    ```python
    Tag.objects.filter(user=olena).annotate(n=Count("notes")).values_list("name", "n").order_by("name")
    ```

=== "SQLAlchemy"

    ```python
    session.execute(
        select(Tag.name, func.count(note_tags.c.note_id)).outerjoin(note_tags)
        .where(Tag.user_id == olena.id).group_by(Tag.id).order_by(Tag.name)
    ).all()
    ```

```text
SELECT tags.name, count(note_tags.note_id) AS count_1 FROM tags LEFT OUTER JOIN note_tags ON tags.id = note_tags.tag_id WHERE tags.user_id = %(user_id_1)s::INTEGER GROUP BY tags.id ORDER BY tags.name   {'user_id_1': 1}
```

Обидва: `[('дім', 1), ('покупки', 1)]`. Django ховає таблицю-зв'язку за `Count("notes")`, у SQLAlchemy вона на виду: `note_tags.c.note_id`.

### SELECT для кожного виду зв'язку { #relationship-selects }

Тарас надсилає Дмитрові список питань, на які API має відповідати: «Хто з користувачів з Києва?», «У яких записниках є молоко?», «Які записники порожні?», «Які нотатки мають обидва теги, "дім" і "покупки"?». У Django кожне — це `filter()` з подвійним підкресленням. Тут Дмитро пише кожне через зв'язки, які щойно описав.

Дані: в Олени записники «Робота» (Купити молоко, Звіт, Чернетка) і «Дім» (Полити квіти), у Тараса — «Спорт» (Біг) і порожній «Ідеї»; тег «дім» мають Купити молоко, Звіт і Полити квіти, тег «покупки» — лише Купити молоко. Кожне питання Тараса — окремий GET-ендпоінт з query-параметром, наприклад `GET /users/by-city?city=Київ`. Під кодом — справжній запит до нього, SQL і відповідь з [`11_relationship_selects.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/11_relationship_selects.py) (SQLite). Кожне питання коштує один SQL, лише `selectinload` — два.

Пройти по зв'язку можна двома способами. Різницю видно на простому питанні «у яких записниках є молоко?». Можна виписати пару «записник — нотатка» для кожної нотатки з молоком, і записник повториться стільки разів, скільки в ньому таких нотаток. А можна для кожного записника лише спитати «так чи ні?».

- **`.join(Note.tags)`** — `JOIN`, як `tags__name` у Django. Можна фільтрувати й рахувати по колонках обох таблиць.
- **`.any(...)` для колекцій, `.has(...)` для «одного»** — `EXISTS (SELECT 1 …)`. Рядок батька не повторюється, тож `distinct()` не потрібен.

#### Один до одного: `User` ── `UserProfile`

**Користувачі з Києва (фільтр через профіль)**

=== "SQLAlchemy"

    ```python
    select(User).join(User.profile).where(UserProfile.city == "Київ")
    ```

=== "Django"

    ```python
    User.objects.filter(profile__city="Київ")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L8-L16), рядки 8–16:

```text
──► GET /users/by-city?city=Київ
    SQL  BEGIN (implicit)
    SQL  SELECT users.id, users.username
         FROM users JOIN user_profiles ON users.id = user_profiles.user_id
         WHERE user_profiles.city = ?
    SQL  [generated in 0.00016s] ('Київ',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["olena"]
```

**Користувач разом з профілем — один запит**

=== "SQLAlchemy"

    ```python
    select(User).options(joinedload(User.profile))
    ```

=== "Django"

    ```python
    User.objects.select_related("profile")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L21-L28), рядки 21–28:

```text
──► GET /users/with-profile
    SQL  BEGIN (implicit)
    SQL  SELECT users.id, users.username, user_profiles_1.id AS id_1, user_profiles_1.user_id, user_profiles_1.city
         FROM users LEFT OUTER JOIN user_profiles AS user_profiles_1 ON users.id = user_profiles_1.user_id
    SQL  [generated in 0.00014s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [["taras", "Львів"], ["olena", "Київ"]]
```

#### Багато до одного: `Note` → `Notebook`

**Нотатки із записника «Робота»**

=== "SQLAlchemy"

    ```python
    select(Note).join(Note.notebook).where(Notebook.title == "Робота")
    ```

=== "Django"

    ```python
    Note.objects.filter(notebook__title="Робота")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L35-L43), рядки 35–43:

```text
──► GET /notes/by-notebook?notebook=Робота
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes JOIN notebooks ON notebooks.id = notes.notebook_id
         WHERE notebooks.title = ?
    SQL  [generated in 0.00014s] ('Робота',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Купити молоко", "Звіт", "Чернетка"]
```

**Те саме через has() — EXISTS замість JOIN**

=== "SQLAlchemy"

    ```python
    select(Note).where(Note.notebook.has(Notebook.title == "Робота"))
    ```

=== "Django"

    ```python
    Note.objects.filter(notebook__title="Робота")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L48-L58), рядки 48–58:

```text
──► GET /notes/by-notebook-has?notebook=Робота
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE EXISTS (SELECT 1
         FROM notebooks
         WHERE notebooks.id = notes.notebook_id AND notebooks.title = ?)
    SQL  [generated in 0.00012s] ('Робота',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Купити молоко", "Звіт", "Чернетка"]
```

**Нотатки Олени — через два зв'язки: Note → Notebook → User**

=== "SQLAlchemy"

    ```python
    select(Note).join(Note.notebook).join(Notebook.user).where(User.username == "olena").order_by(Note.id)
    ```

=== "Django"

    ```python
    Note.objects.filter(notebook__user__username="olena")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L63-L71), рядки 63–71:

```text
──► GET /notes/by-user?username=olena
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes JOIN notebooks ON notebooks.id = notes.notebook_id JOIN users ON users.id = notebooks.user_id
         WHERE users.username = ? ORDER BY notes.id
    SQL  [generated in 0.00014s] ('olena',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Купити молоко", "Полити квіти", "Звіт", "Чернетка"]
```

#### Один до багатьох: `Notebook` → `notes`

**Записники, де є нотатка зі словом «молоко» — any()**

=== "SQLAlchemy"

    ```python
    select(Notebook).where(Notebook.notes.any(Note.title.contains("молоко")))
    ```

=== "Django"

    ```python
    Notebook.objects.filter(notes__title__contains="молоко").distinct()
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L78-L88), рядки 78–88:

```text
──► GET /notebooks/with-note?contains=молоко
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.user_id, notebooks.title
         FROM notebooks
         WHERE EXISTS (SELECT 1
         FROM notes
         WHERE notebooks.id = notes.notebook_id AND (notes.title LIKE '%' || ? || '%'))
    SQL  [generated in 0.00014s] ('молоко',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Робота"]
```

**Скільки нотаток у кожному записнику — outerjoin + group_by**

=== "SQLAlchemy"

    ```python
    select(Notebook.title, func.count(Note.id)).outerjoin(Notebook.notes).group_by(Notebook.id).order_by(Notebook.id)
    ```

=== "Django"

    ```python
    Notebook.objects.annotate(n=Count("notes"))
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L93-L100), рядки 93–100:

```text
──► GET /notebooks/counts
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.title, count(notes.id) AS count_1
         FROM notebooks LEFT OUTER JOIN notes ON notebooks.id = notes.notebook_id GROUP BY notebooks.id ORDER BY notebooks.id
    SQL  [generated in 0.00008s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [["Ідеї", 0], ["Спорт", 1], ["Робота", 3], ["Дім", 1]]
```

**Записники без жодної нотатки — ~any()**

=== "SQLAlchemy"

    ```python
    select(Notebook).where(~Notebook.notes.any())
    ```

=== "Django"

    ```python
    Notebook.objects.filter(notes__isnull=True)
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L105-L115), рядки 105–115:

```text
──► GET /notebooks/empty
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.user_id, notebooks.title
         FROM notebooks
         WHERE NOT (EXISTS (SELECT 1
         FROM notes
         WHERE notebooks.id = notes.notebook_id))
    SQL  [generated in 0.00012s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Ідеї"]
```

#### Багато до багатьох: `Note` ── `Tag`

**Нотатки з тегом «дім» — JOIN через таблицю-зв'язку**

=== "SQLAlchemy"

    ```python
    select(Note).join(Note.tags).where(Tag.name == "дім").order_by(Note.id)
    ```

=== "Django"

    ```python
    Note.objects.filter(tags__name="дім")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L122-L130), рядки 122–130:

```text
──► GET /notes/by-tag?tag=дім
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes JOIN note_tags AS note_tags_1 ON notes.id = note_tags_1.note_id JOIN tags ON tags.id = note_tags_1.tag_id
         WHERE tags.name = ? ORDER BY notes.id
    SQL  [generated in 0.00013s] ('дім',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Купити молоко", "Полити квіти", "Звіт"]
```

**Нотатки з тегом «покупки» — any()**

=== "SQLAlchemy"

    ```python
    select(Note).where(Note.tags.any(Tag.name == "покупки"))
    ```

=== "Django"

    ```python
    Note.objects.filter(tags__name="покупки")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L135-L145), рядки 135–145:

```text
──► GET /notes/by-tag-any?tag=покупки
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE EXISTS (SELECT 1
         FROM tags, note_tags
         WHERE notes.id = note_tags.note_id AND tags.id = note_tags.tag_id AND tags.name = ?)
    SQL  [generated in 0.00014s] ('покупки',)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Купити молоко"]
```

**Нотатки з ОБОМА тегами «дім» і «покупки» — group_by + having**

=== "SQLAlchemy"

    ```python
    select(Note).join(Note.tags).where(Tag.name.in_(["дім", "покупки"]))
        .group_by(Note.id).having(func.count(Tag.id) == 2)
    ```

=== "Django"

    ```python
    Note.objects.filter(tags__name="дім").filter(tags__name="покупки")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L150-L159), рядки 150–159:

```text
──► GET /notes/by-all-tags?tag=дім&tag=покупки
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes JOIN note_tags AS note_tags_1 ON notes.id = note_tags_1.note_id JOIN tags ON tags.id = note_tags_1.tag_id
         WHERE tags.name IN (?, ?) GROUP BY notes.id
         HAVING count(tags.id) = ?
    SQL  [generated in 0.00020s] ('дім', 'покупки', 2)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Купити молоко"]
```

**Нотатки без тегів**

=== "SQLAlchemy"

    ```python
    select(Note).where(~Note.tags.any()).order_by(Note.id)
    ```

=== "Django"

    ```python
    Note.objects.filter(tags__isnull=True)
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L164-L174), рядки 164–174:

```text
──► GET /notes/untagged
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE NOT (EXISTS (SELECT 1
         FROM tags, note_tags
         WHERE notes.id = note_tags.note_id AND tags.id = note_tags.tag_id)) ORDER BY notes.id
    SQL  [generated in 0.00011s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    ["Біг", "Чернетка"]
```

**Скільки нотаток на тег**

=== "SQLAlchemy"

    ```python
    select(Tag.name, func.count(note_tags.c.note_id)).outerjoin(note_tags).group_by(Tag.id).order_by(Tag.id)
    ```

=== "Django"

    ```python
    Tag.objects.annotate(n=Count("notes"))
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L179-L186), рядки 179–186:

```text
──► GET /tags/counts
    SQL  BEGIN (implicit)
    SQL  SELECT tags.name, count(note_tags.note_id) AS count_1
         FROM tags LEFT OUTER JOIN note_tags ON tags.id = note_tags.tag_id GROUP BY tags.id ORDER BY tags.id
    SQL  [generated in 0.00011s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [["дім", 3], ["покупки", 1]]
```

**Нотатки з тегами — selectinload, без N+1**

=== "SQLAlchemy"

    ```python
    select(Note).options(selectinload(Note.tags)).order_by(Note.id)
    ```

=== "Django"

    ```python
    Note.objects.prefetch_related("tags")
    ```

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L191-L208), рядки 191–208:

```text
──► GET /notes/with-tags
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes ORDER BY notes.id
    SQL  [generated in 0.00010s] ()
    SQL  SELECT note_tags.note_id, tags.id, tags.name
         FROM note_tags JOIN tags ON tags.id = note_tags.tag_id
         WHERE note_tags.note_id IN (?, ?, ?, ?, ?) ORDER BY tags.id
    SQL  [generated in 0.00022s] (1, 2, 3, 4, 5)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    [
      ["Біг", []],
      ["Купити молоко", ["дім", "покупки"]],
      ["Полити квіти", ["дім"]],
      ["Звіт", ["дім"]],
      ["Чернетка", []]
    ]
```

??? question "Подумай: чому для «нотатки з обома тегами» не підходить `.where(Tag.name == "дім", Tag.name == "покупки")`?"
    `WHERE` перевіряє **один рядок** JOIN-у, а в одному рядку тег має одну назву — умова ніколи не справдиться. Тому беруть рядки з будь-яким із двох тегів (`IN`), групують за нотаткою і лишають ті, де тегів два (`HAVING count(...) = 2`). Django робить те саме двома `.filter()` поспіль — кожен додає свій JOIN.

Як `group_by` + `having` знаходить «Купити молоко», рядок за рядком:

```mermaid
flowchart TD
    subgraph H1["JOIN + WHERE tags.name IN (дім, покупки)"]
        direction LR
        h1a["Купити молоко · дім"] ~~~ h1b["Купити молоко · покупки"] ~~~ h1c["Полити квіти · дім"] ~~~ h1d["Звіт · дім"]
    end
    subgraph H2["GROUP BY notes.id: count(tags.id)"]
        direction LR
        h2a["Купити молоко: 2"] ~~~ h2b["Полити квіти: 1"] ~~~ h2c["Звіт: 1"]
    end
    subgraph H3["HAVING count = 2"]
        direction LR
        h3a["Купити молоко"] ~~~ h3b["Полити квіти, Звіт<br>відкинуто"]
    end
    H1 --> H2 --> H3
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class h1a,h1b,h1c,h1d step;
    class h2a warning;
    class h2b,h2c step;
    class h3a success;
    class h3b error;
```

#### Додати й прибрати тег

Тарас передумав: «молоко» більше не покупка, а «Звіт» — так. У Django Дмитро написав би `remove` і `add` на менеджері тегів. Тут теги — звичайний список:

```python
src.tags.remove(t)           # Django: milk.tags.remove(buy)
dst.tags.append(t)           # Django: report.tags.add(buy)
session.commit()
```

Ендпоінт `POST /tags/move` спершу знаходить обидві нотатки і тег за назвами (три `SELECT`), потім міняє списки, а після `commit()` повертає всі пари «нотатка — тег»:

[`relationship_selects_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/relationship_selects_sqlite.txt#L213-L246), рядки 213–246:

```text
──► POST /tags/move?tag=покупки&from_note=Купити молоко&to_note=Звіт
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE notes.title = ?
    SQL  [generated in 0.00011s] ('Купити молоко',)
    SQL  SELECT notes.id, notes.notebook_id, notes.title
         FROM notes
         WHERE notes.title = ?
    SQL  [cached since 0.00059s ago] ('Звіт',)
    SQL  SELECT tags.id, tags.name
         FROM tags
         WHERE tags.name = ?
    SQL  [generated in 0.00007s] ('покупки',)
    SQL  SELECT tags.id, tags.name
         FROM tags, note_tags
         WHERE ? = note_tags.note_id AND tags.id = note_tags.tag_id ORDER BY tags.id
    SQL  [generated in 0.00010s] (2,)
    SQL  DELETE FROM note_tags WHERE note_tags.note_id = ? AND note_tags.tag_id = ?
    SQL  [generated in 0.00010s] (2, 2)
    SQL  SELECT tags.id, tags.name
         FROM tags, note_tags
         WHERE ? = note_tags.note_id AND tags.id = note_tags.tag_id ORDER BY tags.id
    SQL  [cached since 0.001563s ago] (4,)
    SQL  INSERT INTO note_tags (note_id, tag_id) VALUES (?, ?)
    SQL  [generated in 0.00008s] (4, 2)
    SQL  COMMIT
    SQL  BEGIN (implicit)
    SQL  SELECT notes.title, tags.name
         FROM notes JOIN note_tags AS note_tags_1 ON notes.id = note_tags_1.note_id JOIN tags ON tags.id = note_tags_1.tag_id ORDER BY notes.id, tags.id
    SQL  [generated in 0.00011s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 8
    [["Купити молоко", "дім"], ["Полити квіти", "дім"], ["Звіт", "дім"], ["Звіт", "покупки"]]
```

Список `src.tags` поводиться як звичайний список Python, а сесія перекладає `remove` у `DELETE FROM note_tags`, `append` — у `INSERT INTO note_tags`. Перед кожною зміною SQLAlchemy читає поточні теги (`SELECT … FROM tags, note_tags`), бо колекція ще не була завантажена.

| Що | Django | SQLAlchemy |
|---|---|---|
| фільтр через зв'язок | `filter(tags__name="дім")` | `.join(Note.tags).where(Tag.name == "дім")` або `.where(Note.tags.any(Tag.name == "дім"))` |
| «до одного» | `filter(notebook__title=...)` | `.join(Note.notebook)` або `.where(Note.notebook.has(...))` |
| через кілька зв'язків | `notebook__user__username` | `.join(Note.notebook).join(Notebook.user)` |
| немає жодного | `filter(tags__isnull=True)` | `.where(~Note.tags.any())` |
| порахувати | `annotate(n=Count("tags"))` | `func.count(...)` + `outerjoin` + `group_by` |
| завантажити разом | `select_related` / `prefetch_related` | `joinedload` / `selectinload` |
| змінити M:N | `.add()`, `.remove()`, `.set()` | `.append()`, `.remove()`, присвоїти список |

## DQL: скільки запитів іде в базу { #loading }

Дмитро показує Тарасу сторінку зі списком записників і нотаток у кожному. Сторінка працює, але Тарас дивиться в журнал SQL:

— Чому тут стіна однакових `SELECT … FROM notes`? У мене лише три записники.

Уяви офіціанта, який приносить замовлення столу з трьох людей. Можна ходити на кухню за кожною тарілкою окремо. Можна принести все однією тацею, але тоді таця важка й на ній купа зайвого. А можна сходити двічі: спершу по напої, потім по всі страви разом. Це і є три способи завантажити зв'язані об'єкти: `lazy`, `joinedload` і `selectinload`.

??? question "Подумай: код просто звертається до `nb.notes` у циклі. Звідки береться окремий `SELECT` на кожен записник?"
    `nb.notes` — це `relationship`, а не колонка. Поки його не прочитали, нотаток у пам'яті немає. За замовчуванням SQLAlchemy підвантажує їх у момент першого звертання (`lazy="select"`), окремим запитом для цього записника. Цикл по трьох записниках дає три такі звертання і три запити, плюс один перший на самі записники.

Зв'язок «записник — нотатки» (`Notebook 1 ── N Note`), три записники й шість нотаток: «Робота» (Звіт, Дзвінок), «Дім» (Купити молоко), «Навчання» (FastAPI, SQLAlchemy, Alembic). Порахуймо, скільки SQL іде в базу за різних способів завантаження ([`09_loading.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/09_loading.py)). Сторінка, яку показує Дмитро, — це ендпоінт, що повертає `list[NotebookOut]`, де `NotebookOut.notes: list[NoteOut]`. Циклу по `nb.notes` у коді немає: до кожного `nb.notes` звертається FastAPI, коли перетворює об'єкти ORM на JSON.

**1. Нічого не вказали — N+1.**

```python
@app.get("/notebooks/lazy")
def notebooks_lazy(session: SessionDep) -> list[NotebookOut]:
    return session.scalars(select(Notebook)).all()
```

[`loading_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_sqlite.txt#L3-L28), рядки 3–28:

```text
=== 1. lazy (за замовчуванням): N+1 — 1 SELECT записників + по SELECT на кожен

──► GET /notebooks/lazy
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
    SQL  [generated in 0.00009s] ()
    SQL  SELECT notes.id, notes.title, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [generated in 0.00015s] (1,)
    SQL  SELECT notes.id, notes.title, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [cached since 0.0008796s ago] (2,)
    SQL  SELECT notes.id, notes.title, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id
    SQL  [cached since 0.001216s ago] (3,)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 4
    [
      {"title": "Робота", "notes": [{"title": "Звіт"}, {"title": "Дзвінок"}]},
      {"title": "Дім", "notes": [{"title": "Купити молоко"}]},
      {"title": "Навчання", "notes": [{"title": "FastAPI"}, {"title": "SQLAlchemy"}, {"title": "Alembic"}]}
    ]
```

Один запит на записники і ще по одному на **кожен** записник, коли серіалізація відповіді звертається до `nb.notes`. На ста записниках буде 101 запит. У Django те саме, якщо забути `prefetch_related`.

**2. `joinedload` на колекції** — один запит з `JOIN`:

```python
session.execute(select(Notebook).options(joinedload(Notebook.notes))).scalars().all()
```

[`loading_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_sqlite.txt#L30-L40), рядки 30–40:

```text
=== 2. joinedload на колекції БЕЗ .unique()

──► GET /notebooks/joined-no-unique
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title, notes_1.id AS id_1, notes_1.title AS title_1, notes_1.notebook_id
         FROM notebooks LEFT OUTER JOIN notes AS notes_1 ON notebooks.id = notes_1.notebook_id
    SQL  [generated in 0.00012s] ()
    SQL  ROLLBACK
    помилка в ендпоінті: InvalidRequestError: The unique() method must be invoked on this Result, as it contains results that include joined eager loads against collections
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

SQL пішов і повернув рядки, а впало вже в Python, на `.scalars().all()`: клієнт отримав 500.

??? question "Подумай: чому SQLAlchemy вимагає `.unique()`?"
    `joinedload` робить один `LEFT OUTER JOIN`, а JOIN повторює записник у кожному рядку — стільки разів, скільки в ньому нотаток:

    [`loading_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_sqlite.txt#L57-L73), рядки 57–73:

    ```text
    === 4. joinedload: що повернув би JOIN без unique — рядків стільки, скільки нотаток

    ──► GET /notebooks/join-rows
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.title, notes.title AS title_1
             FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id
        SQL  [generated in 0.00010s] ()
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          ["Робота", "Звіт"],
          ["Робота", "Дзвінок"],
          ["Дім", "Купити молоко"],
          ["Навчання", "FastAPI"],
          ["Навчання", "SQLAlchemy"],
          ["Навчання", "Alembic"]
        ]
    ```

    Шість рядків на три записники. `.unique()` прибирає повтори й лишає кожен записник один раз. SQLAlchemy 1.x робив це мовчки; у 2.x — лише за явним `.unique()`, щоб ти бачив, що відбувається.

```python
session.execute(select(Notebook).options(joinedload(Notebook.notes))).unique().scalars().all()
```

=== "SQLite"

    [`loading_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_sqlite.txt#L42-L55), рядки 42–55

    ```text
    === 3. joinedload на колекції з .unique() — один запит

    ──► GET /notebooks/joined
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title, notes_1.id AS id_1, notes_1.title AS title_1, notes_1.notebook_id
             FROM notebooks LEFT OUTER JOIN notes AS notes_1 ON notebooks.id = notes_1.notebook_id
        SQL  [cached since 0.003806s ago] ()
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          {"title": "Робота", "notes": [{"title": "Дзвінок"}, {"title": "Звіт"}]},
          {"title": "Дім", "notes": [{"title": "Купити молоко"}]},
          {"title": "Навчання", "notes": [{"title": "Alembic"}, {"title": "FastAPI"}, {"title": "SQLAlchemy"}]}
        ]
    ```

=== "PostgreSQL"

    [`loading_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_pg.txt#L42-L55), рядки 42–55

    ```text
    === 3. joinedload на колекції з .unique() — один запит

    ──► GET /notebooks/joined
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title, notes_1.id AS id_1, notes_1.title AS title_1, notes_1.notebook_id
             FROM notebooks LEFT OUTER JOIN notes AS notes_1 ON notebooks.id = notes_1.notebook_id
        SQL  [cached since 0.01215s ago] {}
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          {"title": "Робота", "notes": [{"title": "Звіт"}, {"title": "Дзвінок"}]},
          {"title": "Дім", "notes": [{"title": "Купити молоко"}]},
          {"title": "Навчання", "notes": [{"title": "FastAPI"}, {"title": "SQLAlchemy"}, {"title": "Alembic"}]}
        ]
    ```

Один запит. Але на SQLite порядок нотаток усередині записника змінився: «Дзвінок, Звіт» замість «Звіт, Дзвінок», «Alembic» першим у «Навчанні». PostgreSQL на тих самих даних повернув їх у порядку вставки. `ORDER BY` у запиті немає, тож порядок визначає план виконання бази, і дві бази вирішили по-різному. Покладатися не можна на жодну. Потрібен порядок — `relationship(order_by=Note.id)` або `.order_by(...)`.

Що відбувається з шістьма рядками `JOIN`, поки вони стануть трьома записниками:

```mermaid
flowchart TD
    subgraph U1["LEFT OUTER JOIN notes: 6 рядків"]
        direction LR
        u1a["Робота × 2<br>Звіт, Дзвінок"] ~~~ u1b["Дім × 1<br>Купити молоко"] ~~~ u1c["Навчання × 3<br>FastAPI, SQLAlchemy, Alembic"]
    end
    subgraph U2["Результат: .unique()?"]
        direction LR
        u2a{".unique()"} -- ні --> u2b["InvalidRequestError"]
        u2a -- так --> u2c["3 записники,<br>кожен один раз"]
    end
    subgraph U3["Нотатки всередині записника"]
        direction LR
        u3a["SQLite: Дзвінок, Звіт<br>без ORDER BY — як вийде"]
    end
    U1 --> U2 --> U3
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class u1a,u1b,u1c step;
    class u2a decision;
    class u2b error;
    class u2c success;
    class u3a warning;
```

**3. `selectinload` — два запити, без повторів:**

```python
session.scalars(select(Notebook).options(selectinload(Notebook.notes))).all()
```

[`loading_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_sqlite.txt#L75-L92), рядки 75–92:

```text
=== 5. selectinload на колекції — другий запит з IN (…)

──► GET /notebooks
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
    SQL  [generated in 0.00012s] ()
    SQL  SELECT notes.notebook_id, notes.id, notes.title
         FROM notes
         WHERE notes.notebook_id IN (?, ?, ?)
    SQL  [generated in 0.00011s] (1, 2, 3)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    [
      {"title": "Робота", "notes": [{"title": "Звіт"}, {"title": "Дзвінок"}]},
      {"title": "Дім", "notes": [{"title": "Купити молоко"}]},
      {"title": "Навчання", "notes": [{"title": "FastAPI"}, {"title": "SQLAlchemy"}, {"title": "Alembic"}]}
    ]
```

Це той самий список записників, що й у першому запиті, і та сама відповідь. Але SQL два, а не чотири, і на ста записниках їх теж буде два.

**4. `joinedload` на «один»** (`Note.notebook`, багато до одного) — один запит, і `.unique()` не потрібен: кожна нотатка в JOIN трапляється один раз. Ендпоінт `GET /notes` робить `select(Note).options(joinedload(Note.notebook))` ([`loading_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/loading_sqlite.txt#L94-L110), рядки 94–110):

```text
=== 6. joinedload на «один» (Note.notebook) — unique не потрібен

──► GET /notes
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.notebook_id, notebooks_1.id AS id_1, notebooks_1.title AS title_1
         FROM notes LEFT OUTER JOIN notebooks AS notebooks_1 ON notebooks_1.id = notes.notebook_id
    SQL  [generated in 0.00012s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [
      {"title": "Звіт", "notebook": {"title": "Робота"}},
      {"title": "Дзвінок", "notebook": {"title": "Робота"}},
      {"title": "Купити молоко", "notebook": {"title": "Дім"}},
      {"title": "FastAPI", "notebook": {"title": "Навчання"}},
      {"title": "SQLAlchemy", "notebook": {"title": "Навчання"}},
      {"title": "Alembic", "notebook": {"title": "Навчання"}}
    ]
```

Ті самі три записники й шість нотаток, три способи — і скільки разів код ходив у базу:

```mermaid
flowchart TD
    subgraph L["lazy за замовчуванням: 4 запити"]
        direction LR
        l1["SELECT notebooks<br>3 записники"] --> l2["SELECT notes<br>Робота"] --> l3["SELECT notes<br>Дім"] --> l4["SELECT notes<br>Навчання"]
    end
    subgraph J["joinedload: 1 запит"]
        direction LR
        j1["SELECT … LEFT OUTER<br>JOIN notes"] --> j2["6 рядків"] --> j3[".unique()<br>3 записники"]
    end
    subgraph S["selectinload: 2 запити"]
        direction LR
        s1["SELECT notebooks<br>3 записники"] --> s2["SELECT notes WHERE<br>notebook_id IN (?, ?, ?)"]
    end
    L ~~~ J ~~~ S
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class l1,j1,s1 step;
    class l2,l3,l4 error;
    class j2 warning;
    class j3,s2 success;
```

| | Запитів | Коли | Django |
|---|---|---|---|
| lazy (за замовчуванням) | 1 + N | коли зв'язані об'єкти потрібні рідко | без `select_related` / `prefetch_related` |
| `joinedload` на «один» (FK) | 1 | `Note.notebook`, `Reminder.note` | `select_related("notebook")` |
| `joinedload` на колекції | 1, але рядків стільки, скільки дочірніх; потрібен `.unique()` | маленькі колекції | — |
| `selectinload` на колекції | 2 (`IN (…)`) | колекції, M:N (`Note.tags`) | `prefetch_related("notes")` |

**Правило:** `joinedload` — для зв'язків «багато до одного» й «один до одного», `selectinload` — для «один до багатьох» і «багато до багатьох». `.unique()` потрібен лише `joinedload` на колекції: `selectinload` повторів не дає (вище він спрацював без `.unique()`), тож `res.unique()` після нього зайвий, хоч і не шкодить. Саме так зроблено в [DQL вище](#dql): `joinedload(Note.notebook)` + `selectinload(Note.tags)`.

??? question "Подумай: а що буде з lazy-завантаженням в асинхронній сесії?"
    `nb.notes` без `await` мав би піти в базу посеред звичайного звертання до атрибута, а async так не вміє. Перевірка в async-версії того самого застосунку (`AsyncSession`, `async def` ендпоінт, [`lazy_contains_eager_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/lazy_contains_eager_sqlite.txt#L139-L152), рядки 139–152):

    ```text
    === async: AsyncSession, той самий select(Notebook) без явного завантаження

    --- lazy="select"

    ──► GET /notebooks
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.id, notebooks.title
             FROM notebooks
        SQL  [generated in 0.00036s] ()
        SQL  ROLLBACK
        помилка в ендпоінті: ResponseValidationError: 2 validation errors:
            перша: get_attribute_error ('response', 0, 'notes') — Error extracting attribute: StatementError: (sqlalchemy.exc.MissingGreenlet) greenlet_spawn has not been called; can't call await_() here. Was IO attempted in an unexpected place?
    ◄── 500 · SQL-запитів: 1
        Internal Server Error
    ```

    Серіалізація відповіді звернулась до `nb.notes`, а лінивий `SELECT` в async-сесії так не працює. Тому в async-коді зв'язки завантажують явно — `selectinload` / `joinedload` у запиті.

### `lazy=` у моделі і `contains_eager` { #lazy-contains-eager }

Через тиждень Дмитро помічає, що пише `options(selectinload(Notebook.notes))` у кожному запиті до записників. Забуде один раз — і знову N+1.

`selectinload` / `joinedload` у `options()` діють на один запит. Стратегію можна записати й у саму модель: `relationship(lazy="selectin")`. Тоді кожен `select(Notebook)` підвантажує нотатки сам, без `options()` ([`15_lazy_contains_eager.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/15_lazy_contains_eager.py)). Тут два записники: «Робота» (Звіт і План закріплені, Дзвінок — ні) і «Дім» (Купити молоко). Дмитро запускає той самий ендпоінт `GET /notebooks` чотири рази, щоразу з іншим `lazy=` у моделі. Код ендпоінта не змінюється: `return session.scalars(select(Notebook)).all()` з `-> list[NotebookOut]`, а до `nb.notes` звертається серіалізація відповіді ([`lazy_contains_eager_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/lazy_contains_eager_sqlite.txt#L3-L66), рядки 3–66):

| `lazy=` у моделі | SQL-запитів | Відповідь | Що сталося |
|---|---|---|---|
| `"select"` (за замовчуванням) | 3 | 200 | `SELECT … FROM notes WHERE ? = notes.notebook_id` на кожен записник — N+1 |
| `"selectin"` | 2 | 200 | `SELECT … FROM notes WHERE notes.notebook_id IN (?, ?)` |
| `"joined"` | 1 | 500 | `LEFT OUTER JOIN notes … ORDER BY notes_1.id`, але `.scalars().all()` падає: `InvalidRequestError: The unique() method must be invoked on this Result…` |
| `"raise"` | 1 | 500 | `SELECT` записників пройшов, а серіалізація `notes` впала: `InvalidRequestError: 'Notebook.notes' is not available due to lazy='raise'` |

Два останні рядки повністю ([`lazy_contains_eager_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/lazy_contains_eager_sqlite.txt#L43-L66), рядки 43–66):

```text
=== lazy="joined", ендпоінт робить просто select(Notebook)

──► GET /notebooks
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title, notes_1.id AS id_1, notes_1.title AS title_1, notes_1.is_pinned, notes_1.notebook_id
         FROM notebooks LEFT OUTER JOIN notes AS notes_1 ON notebooks.id = notes_1.notebook_id ORDER BY notes_1.id
    SQL  [generated in 0.00011s] ()
    SQL  ROLLBACK
    помилка в ендпоінті: InvalidRequestError: The unique() method must be invoked on this Result, as it contains results that include joined eager loads against collections
◄── 500 · SQL-запитів: 1
    Internal Server Error

=== lazy="raise", ендпоінт робить просто select(Notebook)

──► GET /notebooks
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
    SQL  [generated in 0.00011s] ()
    SQL  ROLLBACK
    помилка в ендпоінті: ResponseValidationError: 2 validation errors:
        перша: get_attribute_error ('response', 0, 'notes') — Error extracting attribute: InvalidRequestError: 'Notebook.notes' is not available due to lazy='raise'
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

`"raise"` коштує один SQL, а не нуль: записники завантажились, і заборонений лише лінивий запит за нотатками. FastAPI загортає помилку в `ResponseValidationError`, бо вона виникла, коли Pydantic читав атрибут `notes`.

`lazy="raise"` корисний в async-коді: замість прихованого запиту (і `MissingGreenlet`) одразу зрозуміла помилка «ти забув `selectinload`». `lazy="joined"` у моделі небезпечний для колекцій: кожен запит, навіть чужий, мусить пам'ятати про `.unique()`.

**`contains_eager`: колекцію заповнює твій `JOIN`.** Тарас просить картку записника, де видно лише закріплені нотатки, і все одним запитом. `joinedload` тут не допоможе: він додає власний `LEFT OUTER JOIN notes AS notes_1` і бере всі нотатки. Якщо ти вже приєднав `notes` і відфільтрував, `contains_eager` каже: «заповни `notebook.notes` з цих рядків»:

```python
pinned_query = (select(Notebook).join(Notebook.notes).where(Note.is_pinned)
                .options(contains_eager(Notebook.notes)))
session.execute(pinned_query).unique().scalars().all()
```

`GET /notebooks/pinned` з `contains_eager` і `GET /notebooks/pinned-no-contains-eager` з тим самим `JOIN` без нього ([`lazy_contains_eager_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/lazy_contains_eager_sqlite.txt#L68-L96), рядки 68–96):

```text
=== contains_eager: колекцію заповнює твій JOIN з фільтром (модель з lazy="select")

--- join + where(Note.is_pinned) + contains_eager

──► GET /notebooks/pinned
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
         FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id
         WHERE notes.is_pinned = 1
    SQL  [generated in 0.00011s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [{"title": "Робота", "notes": [{"title": "Звіт"}, {"title": "План"}]}]

--- той самий join БЕЗ contains_eager

──► GET /notebooks/pinned-no-contains-eager
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id
         WHERE notes.is_pinned = 1
    SQL  [generated in 0.00014s] ()
    SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id ORDER BY notes.id
    SQL  [generated in 0.00011s] (1,)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    [{"title": "Робота", "notes": [{"title": "Звіт"}, {"title": "Дзвінок"}, {"title": "План"}]}]
```

Без `contains_eager` `JOIN` лише відбирає записники. Нотатки потім підвантажуються окремим запитом, і серед них знову з'являється незакріплений «Дзвінок».

```mermaid
flowchart TD
    subgraph C1["JOIN notes WHERE is_pinned"]
        direction LR
        c1a["Робота · Звіт"] ~~~ c1b["Робота · План"] ~~~ c1c["відкинуто: Дзвінок,<br>Купити молоко"]
    end
    subgraph C2["з contains_eager: 1 запит"]
        direction TB
        c2a["notes беруться<br>з рядків JOIN"] --> c2b["Робота:<br>Звіт, План"]
    end
    subgraph C3["без contains_eager: 2 запити"]
        direction TB
        c3a["JOIN лише відібрав<br>записник Робота"] --> c3b["SELECT notes<br>WHERE notebook = Робота"] --> c3c["Робота: Звіт,<br>Дзвінок, План"]
    end
    C1 --> C2
    C1 --> C3
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class c1a,c1b,c2a,c3a step;
    class c1c decision;
    class c2b success;
    class c3b warning;
    class c3c error;
```

**Пастка.** Якщо `notes` цього записника вже завантажені в сесії, `contains_eager` їх не перезапише. Ендпоінт `GET /notebooks/1/pinned-after-full` спершу читає записник з усіма нотатками, а потім у тій самій сесії виконує запит з `contains_eager` і фільтром. Другий виклик — з `?populate_existing=true`, тоді запит виконується з `execution_options(populate_existing=True)` ([`lazy_contains_eager_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/lazy_contains_eager_sqlite.txt#L98-L137), рядки 98–137):

```text
=== Пастка: колекція вже завантажена в цій сесії

──► GET /notebooks/1/pinned-after-full
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [generated in 0.00010s] (1,)
    SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id ORDER BY notes.id
    SQL  [cached since 0.005517s ago] (1,)
    SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
         FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id
         WHERE notes.is_pinned = 1
    SQL  [cached since 0.01302s ago] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 3
    {
      "спершу повні notes": ["Звіт", "Дзвінок", "План"],
      "після contains_eager з фільтром": ["Звіт", "Дзвінок", "План"]
    }

──► GET /notebooks/1/pinned-after-full?populate_existing=true
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks
         WHERE notebooks.id = ?
    SQL  [cached since 0.005307s ago] (1,)
    SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id ORDER BY notes.id
    SQL  [cached since 0.0107s ago] (1,)
    SQL  SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
         FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id
         WHERE notes.is_pinned = 1
    SQL  [generated in 0.00014s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 3
    {"спершу повні notes": ["Звіт", "Дзвінок", "План"], "після contains_eager з фільтром": ["Звіт", "План"]}
```

Третій SQL в обох запитах однаковий і повертає лише закріплені. Але без `populate_existing` колекція лишилась повною: SQLAlchemy не перезаписує вже завантажений атрибут. Звідси й `execution_options(populate_existing=True)`. Після нього в сесії залишається «обрізана» колекція: якщо через неї щось змінити, працюєш не з усіма нотатками. Тому `contains_eager` з фільтром — для читання й відповіді API, а не для змін. Django: `prefetch_related(Prefetch("notes", queryset=…filter(is_pinned=True)))` кладе результат в окремий атрибут через `to_attr="pinned"` і основну колекцію не чіпає.

### `contains_eager` з лімітом: «по 2 останні нотатки в кожному записнику» { #eager-limit }

Наступне прохання Тараса: на картці кожного записника показувати дві останні нотатки. Дмитро дописує `.limit(2)` до запиту із `selectinload` і отримує обидва записники з усіма їхніми нотатками.

`.limit(2)` у головному запиті обрізає **записники**, а не нотатки в кожному. Ліміт «на кожного батька» робить корельований підзапит: для кожного записника він вибирає `id` його двох останніх нотаток, а `contains_eager` кладе саме їх у `notebook.notes` ([`16_eager_limit.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/16_eager_limit.py)). Записники: «Робота» (1 Звіт, 2 Дзвінок, 3 План) і «Дім» (4 Молоко, 5 Хліб, 6 Сир, 7 Ремонт):

```python
def last_notes(order_col, limit: int):
    subq = (
        select(Note.id)
        .where(Note.notebook_id == Notebook.id)   # зв'язок із зовнішнім записником
        .order_by(order_col)                      # Note.id.desc(): сортуємо НОТАТКИ
        .limit(limit)
        .scalar_subquery()
        .correlate(Notebook)                      # Notebook береться із зовнішнього запиту
    )
    return (
        select(Notebook)
        .join(Note, Note.id.in_(subq))
        .options(contains_eager(Notebook.notes))
        .order_by(Notebook.id)
    )


@app.get("/notebooks/last-notes")
def notebooks_last_notes(session: SessionDep, limit: Annotated[int, Query(ge=1, le=10)] = 2) -> list[dict]:
    return show(session.execute(last_notes(Note.id.desc(), limit)).unique().scalars().all())
```

`show()` перетворює записники на JSON і сортує нотатки кожного за `id`: порядок усередині колекції, яку заповнив `contains_eager`, не гарантовано. Нотатка в JSON — пара `[id, назва]`.

=== "PostgreSQL"

    [`eager_limit_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/eager_limit_pg.txt#L3-L18), рядки 3–18

    ```text
    --- 1. По 2 останні нотатки: order_by(Note.id.desc()) у підзапиті — один SQL

    ──► GET /notebooks/last-notes?limit=2
        SQL  BEGIN (implicit)
        SQL  SELECT notes.id, notes.title, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
             FROM notebooks JOIN notes ON notes.id IN (SELECT notes.id
             FROM notes
             WHERE notes.notebook_id = notebooks.id ORDER BY notes.id DESC
              LIMIT %(param_1)s::INTEGER) ORDER BY notebooks.id
        SQL  [generated in 0.00014s] {'param_1': 2}
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          {"title": "Робота", "notes": [[2, "Дзвінок"], [3, "План"]]},
          {"title": "Дім", "notes": [[6, "Сир"], [7, "Ремонт"]]}
        ]
    ```

=== "SQLite"

    [`eager_limit_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/eager_limit_sqlite.txt#L3-L18), рядки 3–18

    ```text
    --- 1. По 2 останні нотатки: order_by(Note.id.desc()) у підзапиті — один SQL

    ──► GET /notebooks/last-notes?limit=2
        SQL  BEGIN (implicit)
        SQL  SELECT notes.id, notes.title, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
             FROM notebooks JOIN notes ON notes.id IN (SELECT notes.id
             FROM notes
             WHERE notes.notebook_id = notebooks.id ORDER BY notes.id DESC
              LIMIT ? OFFSET ?) ORDER BY notebooks.id
        SQL  [generated in 0.00010s] (2, 0)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          {"title": "Робота", "notes": [[2, "Дзвінок"], [3, "План"]]},
          {"title": "Дім", "notes": [[6, "Сир"], [7, "Ремонт"]]}
        ]
    ```

SQL і відповідь однакові на обох базах, різниться лише запис ліміту: `LIMIT %(param_1)s` у PostgreSQL і `LIMIT ? OFFSET ?` з параметрами `(2, 0)` у SQLite. `.correlate(Notebook)` каже: «`notebooks` у підзапиті — це рядок зовнішнього запиту, а не нова таблиця у `FROM`».

Підзапит виконується окремо для кожного записника:

```mermaid
flowchart TD
    subgraph E1["Рядок notebooks: Робота"]
        direction LR
        e1a["нотатки 1, 2, 3"] --> e1b["ORDER BY id DESC<br>LIMIT 2"] --> e1c["id IN (3, 2)"]
    end
    subgraph E2["Рядок notebooks: Дім"]
        direction LR
        e2a["нотатки 4, 5, 6, 7"] --> e2b["ORDER BY id DESC<br>LIMIT 2"] --> e2c["id IN (7, 6)"]
    end
    subgraph E3["contains_eager заповнює notes"]
        direction LR
        e3a["Робота: Дзвінок, План"] ~~~ e3b["Дім: Сир, Ремонт"]
    end
    E1 --> E2 --> E3
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class e1a,e2a step;
    class e1b,e2b warning;
    class e1c,e2c decision;
    class e3a,e3b success;
```

??? question "Подумай: в інтернеті Дмитро бачить той самий підзапит, але з `order_by(Notebook.id.desc())`. Що він сортує?"
    Нічого корисного. Підзапит виконується для **одного** зовнішнього записника, і `Notebook.id` у всіх його рядках однаковий. Перевірка — ендпоінт `GET /notebooks/last-notes-parent-order`, той самий `last_notes(...)`, але з `Notebook.id.desc()`:

    === "PostgreSQL"

        [`eager_limit_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/eager_limit_pg.txt#L20-L36), рядки 20–36

        ```text
        --- 2. Те саме, але order_by(Notebook.id.desc()) у підзапиті
            у межах одного записника Notebook.id однаковий → нотатки не відсортовано, «останні» не гарантовано

        ──► GET /notebooks/last-notes-parent-order?limit=2
            SQL  BEGIN (implicit)
            SQL  SELECT notes.id, notes.title, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
                 FROM notebooks JOIN notes ON notes.id IN (SELECT notes.id
                 FROM notes
                 WHERE notes.notebook_id = notebooks.id ORDER BY notebooks.id DESC
                  LIMIT %(param_1)s::INTEGER) ORDER BY notebooks.id
            SQL  [generated in 0.00011s] {'param_1': 2}
            SQL  ROLLBACK
        ◄── 200 · SQL-запитів: 1
            [
              {"title": "Робота", "notes": [[1, "Звіт"], [2, "Дзвінок"]]},
              {"title": "Дім", "notes": [[4, "Молоко"], [5, "Хліб"]]}
            ]
        ```

    === "SQLite"

        [`eager_limit_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/eager_limit_sqlite.txt#L20-L34), рядки 20–34

        ```text
        --- 2. Те саме, але order_by(Notebook.id.desc()) у підзапиті
            у межах одного записника Notebook.id однаковий → нотатки не відсортовано, «останні» не гарантовано

        ──► GET /notebooks/last-notes-parent-order?limit=2
            SQL  BEGIN (implicit)
            SQL  SELECT notes.id, notes.title, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1
                 FROM notebooks JOIN notes ON notes.id IN (SELECT notes.id
                 FROM notes
                 WHERE notes.notebook_id = notebooks.id ORDER BY notebooks.id DESC
                  LIMIT ? OFFSET ?) ORDER BY notebooks.id
            SQL  [generated in 0.00009s] (2, 0)
            SQL  ROLLBACK
            помилка в ендпоінті: OperationalError: (sqlite3.OperationalError) no such column: notebooks.id
        ◄── 500 · SQL-запитів: 1
            Internal Server Error
        ```

    PostgreSQL повернув **перші** нотатки, а не останні: порядок не визначено, і результат збігся випадково. SQLite такий запит взагалі не прийняв. Сортувати треба те, що обмежуєш: `Note.id.desc()` або `Note.created_at.desc()`.

У Django те саме — `Prefetch("notes", queryset=Note.objects.order_by("-id")[:2])`: з Django 4.2 `Prefetch` приймає зріз і сам будує віконну функцію.

**Ланцюжок завантажень.** Тарас хоче бачити ще й теги кожної нотатки. Щоб підвантажити записник, його нотатки і теги кожної нотатки, опції з'єднують через крапку:

```python
select(Notebook).options(joinedload(Notebook.notes).joinedload(Note.tags)).order_by(Notebook.id)
```

`GET /notebooks/with-tags` на PostgreSQL ([`eager_limit_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/eager_limit_pg.txt#L50-L62), рядки 50–62):

```text
--- 4. Ланцюжок: записник → нотатки → теги, joinedload().joinedload() — один SQL

──► GET /notebooks/with-tags
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title, tags_1.id AS id_1, tags_1.name, notes_1.id AS id_2, notes_1.title AS title_1, notes_1.notebook_id
         FROM notebooks LEFT OUTER JOIN notes AS notes_1 ON notebooks.id = notes_1.notebook_id LEFT OUTER JOIN (note_tags AS note_tags_1 JOIN tags AS tags_1 ON tags_1.id = note_tags_1.tag_id) ON notes_1.id = note_tags_1.note_id ORDER BY notebooks.id
    SQL  [generated in 0.00017s] {}
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [
      {"title": "Робота", "notes": [["Звіт", ["терміново"]], ["Дзвінок", []], ["План", ["терміново", "ідея"]]]},
      {"title": "Дім", "notes": [["Молоко", []], ["Хліб", ["терміново"]], ["Сир", []], ["Ремонт", ["ідея"]]]}
    ]
```

Два `LEFT OUTER JOIN` в одному SQL: записник → нотатки → (таблиця-зв'язка + теги).
Django: `prefetch_related("notes__tags")`.

**Не додавай `select_from(Notebook, Note)` «для певності».** Кілька таблиць без умови з'єднання дають декартів добуток, кожен рядок з кожним. Ендпоінт `GET /pairs` робить `select(Notebook.title, Note.title).select_from(Notebook, Note)` ([`eager_limit_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/eager_limit_pg.txt#L38-L48), рядки 38–48):

```text
--- 3. select_from(кількох таблиць) без умови з'єднання: 2 записники × 7 нотаток — кожен з кожним

──► GET /pairs
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.title, notes.title AS title_1
         FROM notebooks, notes
    SQL  [generated in 0.00012s] {}
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    {"рядків": 14, "перші 3": [["Робота", "Звіт"], ["Робота", "Дзвінок"], ["Робота", "План"]]}
    SAWarning: SELECT statement has a cartesian product between FROM element(s) "notebooks" and FROM element "notes".  Apply join condition(s) between each element to resolve.
```

`FROM notebooks, notes` без `WHERE`: 2 записники × 7 нотаток = 14 рядків. Клієнт отримав `200`, і помилку видно лише з попередження в консолі сервера.

### Як обрати спосіб завантаження { #loading-choose }

```mermaid
flowchart TD
    Q1{"зв'язок «до одного»?<br>Note.notebook"}
    Q1 -- так --> A1["joinedload<br>1 запит, без .unique()"]
    Q1 -- ні --> Q2{"потрібна лише частина<br>колекції?"}
    Q2 -- так, за умовою --> A2["join + where<br>+ contains_eager"]
    Q2 -- так, по N на батька --> A3["корельований підзапит<br>+ contains_eager"]
    Q2 -- ні, уся колекція --> A4["selectinload<br>2 запити"]
    A4 ~~~ W["AsyncSession: lazy='raise'<br>ловить забутий selectinload"]
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class Q1,Q2 decision;
    class A1,A4 success;
    class A2,A3 step;
    class W warning;
```

## Відповідь API: об'єкт ORM → DTO → JSON { #dto }

Запити готові. Тарас пише:

— Мобільному застосунку потрібен JSON: записники, а в кожному — його нотатки. Віддаси?

У [розділі 10](10_orm.md#from-attributes) `Note.model_validate(row)` перетворював один рядок. Тепер Дмитро проходить увесь шлях до відповіді API: записники з нотатками, агрегати і пастки на цьому шляху. Код і повний вивід — у [`18_dto.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/18_dto.py). Дані: «Робота» (Звіт, Дзвінок) і «Дім» (Купити молоко).

**Спершу найпростіше — `json.dumps`.** Дмитро пише ендпоінт, який повертає `json.dumps(note)`, а потім — словник, зібраний руками з колонок ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L3-L26), рядки 3–26):

```text
=== 2. json.dumps(об'єкт ORM)

──► GET /notes/first/json-dumps
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes ORDER BY notes.id
    SQL  [generated in 0.00008s] ()
    у Python: <__main__.Note object at 0x…>
    SQL  ROLLBACK
    помилка в ендпоінті: TypeError: Object of type Note is not JSON serializable
◄── 500 · SQL-запитів: 1
    Internal Server Error

=== 3. Словник руками: datetime

──► GET /notes/first/dict
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes ORDER BY notes.id
    SQL  [cached since 0.003138s ago] ()
    SQL  ROLLBACK
    помилка в ендпоінті: TypeError: Object of type datetime is not JSON serializable
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

??? question "Подумай: чому `json` не вміє перетворити об'єкт `Note`, хоча в нього лише кілька простих полів?"
    Бо «простих полів» у нього не кілька. Об'єкт ORM пов'язаний із сесією, тримає стан змін і `relationship`, які можуть піти в базу. `json` не знає, які атрибути з цього всього — дані для клієнта. А навіть у зібраному руками словнику лишається `datetime`, для якого в JSON немає типу.

Об'єкт ORM — це картка на складі з усіма внутрішніми позначками. Клієнту ж потрібна накладна: лише ті поля, які він має отримати, і в зрозумілому йому вигляді. Така накладна називається **DTO** (Data Transfer Object). У FastAPI це Pydantic-модель, яка описує, що саме йде назовні. Їх роблять сходинками: що надсилає клієнт → що повертає API → те саме разом зі зв'язком:

```python
class NoteAddDTO(BaseModel):          # тіло POST: що надсилає клієнт
    title: str
    done: bool = False

class NoteDTO(NoteAddDTO):            # відповідь: + те, що додала база
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    notebook_id: int

class NotebookAddDTO(BaseModel):      # тіло POST записника
    title: str

class NotebookDTO(NotebookAddDTO):
    model_config = ConfigDict(from_attributes=True)
    id: int

class NotebookRelDTO(NotebookDTO):    # + зв'язок
    notes: list[NoteDTO]
```

Для порівняння в прикладі є ще `NoteNoAttrsDTO` — ті самі поля, що в `NoteDTO`, але без `model_config`. Без `from_attributes` Pydantic читає лише словник ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L28-L39), рядки 28–39):

```text
=== 4. DTO без from_attributes читає лише dict

──► GET /notes/first/no-from-attributes
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes ORDER BY notes.id
    SQL  [cached since 0.005625s ago] ()
    SQL  ROLLBACK
    помилка в ендпоінті: ValidationError: 1 validation error for NoteNoAttrsDTO
        перша: model_type () — Input should be a valid dictionary or instance of NoteNoAttrsDTO
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

З `from_attributes` ендпоінт може повернути об'єкт ORM, а FastAPI сам прожене його через `response_model`. Що на шляху стає з `created_at` ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L68-L82), рядки 68–82, `GET /notes/first/dumps`; і [`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L93-L106), рядки 93–106, `GET /notes/type-adapter`):

| Метод | `created_at` стає |
|---|---|
| `dto.model_dump()` | `datetime.datetime(2026, 12, 20, 21, 21, 53)` |
| `dto.model_dump(mode="json")` | `'2026-12-20T21:21:53'` |
| `dto.model_dump_json()` | `"2026-12-20T21:21:53"` у рядку JSON |
| `TypeAdapter(list[NoteDTO]).dump_json(dtos)` | один JSON-масив зі списку DTO |

Ті самі рядки у виводі ендпоінта ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L70-L82), рядки 70–82):

```text
──► GET /notes/first/dumps
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes ORDER BY notes.id
    SQL  [cached since 0.01361s ago] ()
    model_dump():            {'title': 'Звіт', 'done': False, 'id': 1, 'created_at': datetime.datetime(2026, 12, 20, 21, 21, 53), 'notebook_id': 1}
    model_dump(mode='json'): {'title': 'Звіт', 'done': False, 'id': 1, 'created_at': '2026-12-20T21:21:53', 'notebook_id': 1}
    model_dump_json():       {"title":"Звіт","done":false,"id":1,"created_at":"2026-12-20T21:21:53","notebook_id":1}
    include={'id', 'title'}: {'title': 'Звіт', 'id': 1}
    exclude={...}:           {'title': 'Звіт', 'done': False, 'id': 1}
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    {"title": "Звіт", "done": false, "id": 1, "created_at": "2026-12-20T21:21:53", "notebook_id": 1}
```

Увесь шлях записника «Робота» до JSON, і де на ньому можна впасти:

```mermaid
flowchart TD
    subgraph D1["Запит у сесії"]
        direction LR
        d1a["select(Notebook)<br>.options(selectinload)"] --> d1b["Notebook «Робота»<br>notes: Звіт, Дзвінок"]
    end
    subgraph D2["NotebookRelDTO.model_validate(nb)"]
        direction LR
        d2a["from_attributes:<br>читає nb.id, nb.title, nb.notes"] --> d2b["NotebookRelDTO<br>notes: 2 × NoteDTO"]
    end
    subgraph D3["model_dump_json()"]
        direction LR
        d3a["created_at → рядок<br>'2026-12-20T21:21:53'"] --> d3b["JSON: {title: Робота,<br>notes: [...]}"]
    end
    subgraph D4["Де ламається"]
        direction LR
        f1["json.dumps(nb)<br>TypeError"] ~~~ f2["сесію закрито до DTO<br>DetachedInstanceError"] ~~~ f3["DTO по колу<br>recursion_loop"]
    end
    D1 --> D2 --> D3
    D3 ~~~ D4
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class d1a,d1b,d2b step;
    class d2a,d3a warning;
    class d3b success;
    class f1,f2,f3 error;
```

**Вкладені DTO не можуть іти по колу.** `NotebookRelDTO.notes: list[NoteDTO]` — плоский DTO другого боку. Дмитро пробує зробити «повніше»: `notes: list[NoteLoopDTO]`, а в нотатці `notebook: NotebookLoopDTO`. Pydantic упирається у той самий об'єкт, і `GET /notebooks/loop` відповідає 500 ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L187-L203), рядки 187–203):

```text
=== 11. DTO по колу

──► GET /notebooks/loop
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks ORDER BY notebooks.id
          LIMIT ? OFFSET ?
    SQL  [generated in 0.00008s] (1, 0)
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id ORDER BY notes.id
    SQL  [generated in 0.00006s] (1,)
    SQL  ROLLBACK
    помилка в ендпоінті: ResponseValidationError: 6 validation errors:
        перша: recursion_loop ('response', 0, 'notes', 0, 'notebook', 'notes', 0) — Recursion error - cyclic reference detected
◄── 500 · SQL-запитів: 2
    Internal Server Error
```

Плоский варіант — `GET /notebooks` з `-> list[NotebookRelDTO]` і `selectinload(Notebook.notes)` — віддає записники з нотатками за два SQL ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L108-L143), рядки 108–143):

```text
=== 10. Вкладені DTO: записник з нотатками і нотатка з записником

──► GET /notebooks
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks ORDER BY notebooks.id
    SQL  [generated in 0.00011s] ()
    SQL  SELECT notes.notebook_id, notes.id, notes.title, notes.done, notes.priority, notes.created_at
         FROM notes
         WHERE notes.notebook_id IN (?, ?) ORDER BY notes.id
    SQL  [generated in 0.00010s] (1, 2)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 2
    [
      {
        "title": "Робота",
        "id": 1,
        "notes": [
          {"title": "Звіт", "done": false, "id": 1, "created_at": "2026-12-20T21:21:53", "notebook_id": 1},
          {"title": "Дзвінок", "done": true, "id": 2, "created_at": "2026-12-20T21:21:53", "notebook_id": 1}
        ]
      },
      {
        "title": "Дім",
        "id": 2,
        "notes": [
          {
            "title": "Купити молоко",
            "done": false,
            "id": 3,
            "created_at": "2026-12-20T21:21:53",
            "notebook_id": 2
          }
        ]
      }
    ]
```

**DTO читає `relationship` — отже, ходить у базу.** `model_validate(nb)` звертається до `nb.notes` так само, як `print(nb.notes)`. З `selectinload` вище було два SQL. Той самий `-> list[NotebookRelDTO]` без `selectinload` — три, і ще один на кожен наступний записник. А якщо ендпоінт закрив сесію (`with SessionLocal() as s:`) ще до того, як FastAPI перетворює результат на JSON, серіалізація падає ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L205-L255), рядки 205–255):

```text
=== 12. N+1 при серіалізації і сесія, закрита до серіалізації

──► GET /notebooks/lazy
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks ORDER BY notebooks.id
    SQL  [generated in 0.00005s] ()
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id ORDER BY notes.id
    SQL  [cached since 0.003106s ago] (1,)
    SQL  SELECT notes.id, notes.title, notes.done, notes.priority, notes.created_at, notes.notebook_id
         FROM notes
         WHERE ? = notes.notebook_id ORDER BY notes.id
    SQL  [cached since 0.003369s ago] (2,)
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 3
    …
──► GET /notebooks/detached
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.id, notebooks.title
         FROM notebooks ORDER BY notebooks.id
    SQL  [cached since 0.003684s ago] ()
    SQL  ROLLBACK
    помилка в ендпоінті: ResponseValidationError: 2 validation errors:
        перша: get_attribute_error ('response', 0, 'notes') — Error extracting attribute: DetachedInstanceError: Parent instance <Notebook at 0x…> is not bound to a Session; lazy load operation of attribute 'notes' cannot proceed
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

Це той самий N+1 з [попереднього розділу](#loading), лише схований усередині Pydantic. Правило: зв'язки, що є в DTO, завантажуй у тому самому запиті (`selectinload` / `joinedload`), а перетворюй **до** закриття сесії. У FastAPI достатньо `-> list[NotebookRelDTO]`: ендпоінт повертає об'єкти ORM, а FastAPI сам проганяє їх через DTO.

**DTO для рядка з агрегатом.** Тарас хоче ще й статистику: скільки нотаток у записнику і який середній пріоритет. `select(Notebook.title, func.count(...).label("notes_count"), func.avg(...).label("avg_priority"))` повертає не об'єкти, а `Row`. Поля `Row` беруть імена з `label`. Ендпоінт повертає `rows` з `-> list[NotebookStatsDTO]`, де `avg_priority: int`, і друкує в консоль сервера, що отримав від бази ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L263-L276), рядки 263–276):

```text
=== 15, 16. Row з агрегатом: avg без cast

──► GET /notebooks/stats-no-cast
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.title, count(notes.id) AS notes_count, avg(notes.priority) AS avg_priority
         FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id GROUP BY notebooks.id ORDER BY notebooks.id
    SQL  [generated in 0.00008s] ()
    у Python: rows=[('Робота', 2, 2.5), ('Дім', 1, 1.0)]
    тип рядка: Row | поля: ('title', 'notes_count', 'avg_priority')
    SQL  ROLLBACK
    помилка в ендпоінті: ResponseValidationError: 1 validation error:
        перша: int_from_float ('response', 0, 'avg_priority') — Input should be a valid integer, got a number with a fractional part
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

Середнє `2.5` — не ціле число, і `response_model` не пропускає відповідь. На PostgreSQL `avg` повертає `Decimal`, а не `float`: `rows=[('Робота', 2, Decimal('2.5000000000000000')), …]` ([`dto_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_pg.txt#L289-L300), рядки 289–300), помилка та сама.

`func.avg(...).cast(Integer)` прибирає дріб, але по-різному:

=== "SQLite"

    [`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L278-L291), рядки 278–291

    ```text
    === 17. avg(...).cast(Integer) + label()

    ──► GET /notebooks/stats
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.title, count(notes.id) AS notes_count, CAST(avg(notes.priority) AS INTEGER) AS avg_priority
             FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id GROUP BY notebooks.id ORDER BY notebooks.id
        SQL  [generated in 0.00008s] ()
        у Python: rows=[('Робота', 2, 2), ('Дім', 1, 1)]
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          {"title": "Робота", "notes_count": 2, "avg_priority": 2},
          {"title": "Дім", "notes_count": 1, "avg_priority": 1}
        ]
    ```

=== "PostgreSQL"

    [`dto_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_pg.txt#L302-L315), рядки 302–315

    ```text
    === 17. avg(...).cast(Integer) + label()

    ──► GET /notebooks/stats
        SQL  BEGIN (implicit)
        SQL  SELECT notebooks.title, count(notes.id) AS notes_count, CAST(avg(notes.priority) AS INTEGER) AS avg_priority
             FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id GROUP BY notebooks.id ORDER BY notebooks.id
        SQL  [generated in 0.00015s] {}
        у Python: rows=[('Робота', 2, 3), ('Дім', 1, 1)]
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [
          {"title": "Робота", "notes_count": 2, "avg_priority": 3},
          {"title": "Дім", "notes_count": 1, "avg_priority": 1}
        ]
    ```

`CAST(2.5 AS INTEGER)` дає `2` у SQLite (відкидає дріб) і `3` у PostgreSQL 16 (округлює). Застосунок Тараса показав би різний «середній пріоритет» залежно від бази. Якщо округлення важливе, пиши `func.round(...)` або тримай `float`.

Без `label()` поля `Row` називаються за функціями, і DTO їх не знаходить ([`dto_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/dto_sqlite.txt#L293-L305), рядки 293–305):

```text
=== 18. Ті самі колонки без label()

──► GET /notebooks/stats-no-label
    SQL  BEGIN (implicit)
    SQL  SELECT notebooks.title, count(notes.id) AS count_1, CAST(avg(notes.priority) AS INTEGER) AS avg_1
         FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id GROUP BY notebooks.id ORDER BY notebooks.id
    SQL  [generated in 0.00006s] ()
    поля без label: ('title', 'count', 'avg')
    SQL  ROLLBACK
    помилка в ендпоінті: ResponseValidationError: 4 validation errors:
        перша: missing ('response', 0, 'notes_count') — Field required
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

??? question "Подумай: ендпоінт друкує `print(f"{rows=}")` і бачить `('Робота', 2, 2.5)`. Чи це те, що отримає клієнт?"
    Ні. Це кортежі з бази до `response_model`. Клієнт отримає те, що з них зробить `NotebookStatsDTO`, або 500, як у першому запиті. Вивід `rows=` виглядає правдоподібно, тож розбіжність легко пропустити. Дивись на відповідь (`◄──` і JSON): у ній видно і статус, і імена полів.

**Подивитися в браузері.** [`examples/dto_api`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/dto_api) — ті самі DTO у FastAPI-проєкті зі сторінкою `/`: кнопки запитів, JSON деревом і лічильник SQL на кожну відповідь (`selectinload` — 2, без нього — 4, `joinedload` — 1). Один запит `GET /api/notebooks` у часі:

```mermaid
sequenceDiagram
    participant B as Браузер
    participant F as FastAPI<br>list_notebooks
    participant S as Session
    participant DB as SQLite
    B->>F: GET /api/notebooks
    F->>S: select(Notebook)<br>.options(selectinload(notes))
    S->>DB: SELECT notebooks
    S->>DB: SELECT notes WHERE<br>notebook_id IN (?, ?, ?)
    S-->>F: об'єкти Notebook з notes
    F->>F: -> list[NotebookRelDTO]<br>from_attributes
    F-->>B: 200 JSON, SQL: 2
```

У README прикладу — чому ендпоінти там `def`, а не `async def` (синхронний ORM), чому сесія приходить через `Depends`, коли потрібен CORS, і готові інструменти: `/docs`, SQLModel, SQLAdmin, fastapi-pagination.

Django ↔ SQLAlchemy:

| Крок | Django + DRF | SQLAlchemy + Pydantic |
|---|---|---|
| форма відповіді | `ModelSerializer` | `class NoteDTO(BaseModel)` + `from_attributes=True` |
| об'єкт → дані | `NoteSerializer(note).data` | `NoteDTO.model_validate(note).model_dump()` |
| вкладений зв'язок | `notes = NoteSerializer(many=True)` + `prefetch_related` | `notes: list[NoteDTO]` + `selectinload` |
| агрегат | `.annotate(notes_count=Count("notes")).values(...)` | окремий DTO + `.label("notes_count")` |

## TCL: все або нічого { #tcl }

«Замовлення» й «Оплата» записані, а третя дія падає.

=== "Django"

    ```python
    with transaction.atomic():
        Note.objects.create(user=olena, title="Замовлення")
        Note.objects.create(user=olena, title="Оплата")
        raise RuntimeError("доставка не вдалася")
    ```

    Після цього `Note.objects.filter(title="Замовлення").count()` → `0`.

=== "SQLAlchemy"

    ```python
    session.add_all([Note(user_id=uid, title="Замовлення"), Note(user_id=uid, title="Оплата")])
    session.flush()               # INSERT пішли, транзакція ще відкрита
    raise RuntimeError("доставка не вдалася")   # → session.rollback()
    ```

    ```text
    BEGIN
    INSERT INTO notes (…) SELECT … FROM (VALUES (…), (…)) … RETURNING notes.id, …
    ROLLBACK
    ```

    Кількість «Замовлень» після цього → `0`.

??? question "Подумай: а що було б у Django без `atomic()`?"
    Кожен `create()` у Django фіксується сам (autocommit). «Замовлення» й «Оплата» лишились би в базі назавжди, без доставки. У SQLAlchemy такого стану немає: сесія завжди всередині транзакції (`BEGIN` у журналі), і без `commit()` нічого не зафіксується.

    Зворотний бік — забутий `commit()` мовчки губить усі зміни.

**Вкладена транзакція.** «Головна» має лишитись, «Чернетка» — ні:

=== "Django"

    ```python
    with transaction.atomic():
        Note.objects.create(user=olena, title="Головна")
        with transaction.atomic():        # SAVEPOINT
            Note.objects.create(user=olena, title="Чернетка")
            raise RuntimeError("чернетку скасовано")
    ```

    ```text
    SAVEPOINT "s128353570513024_x1"
    INSERT INTO "hello_app_note" (…) VALUES (1, NULL, 'Чернетка', …)
    ROLLBACK TO SAVEPOINT "s128353570513024_x1"
    RELEASE SAVEPOINT "s128353570513024_x1"
    ```

=== "SQLAlchemy"

    ```python
    session.add(Note(user_id=uid, title="Головна"))
    with session.begin_nested():          # SAVEPOINT
        session.add(Note(user_id=uid, title="Чернетка"))
        session.flush()
        raise RuntimeError("чернетку скасовано")
    session.commit()
    ```

    ```text
    SAVEPOINT sa_savepoint_1
    INSERT INTO notes (…) VALUES (…)
    ROLLBACK TO SAVEPOINT sa_savepoint_1
    COMMIT
    ```

В обох лишилось `['Головна', 'Звіт', 'Купити молоко']`.

Вкладена транзакція SQLAlchemy крок за кроком, за журналом вище:

```mermaid
flowchart TD
    subgraph T1["session.add(Головна) → begin_nested()"]
        direction LR
        T1a["begin_nested()<br>спершу робить flush"] --> T1b["INSERT «Головна»"] --> T1c["у транзакції:<br>Головна"]
    end
    subgraph T2["SAVEPOINT sa_savepoint_1"]
        direction LR
        T2a["INSERT «Чернетка»"] --> T2b["у транзакції:<br>Головна, Чернетка"]
    end
    subgraph T3["RuntimeError всередині with"]
        direction LR
        T3a["ROLLBACK TO SAVEPOINT<br>sa_savepoint_1"] --> T3b["у транзакції:<br>Головна"]
    end
    subgraph T4["session.commit()"]
        direction LR
        T4a["COMMIT"] --> T4b["у базі: Головна,<br>Звіт, Купити молоко"]
    end
    T1 --> T2 --> T3 --> T4
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    class T1a,T1b,T2a step;
    class T1c,T2b,T3b decision;
    class T3a error;
    class T4a,T4b success;
```

## DCL: хто що може { #dcl }

Тарасів аналітик має читати нотатки, але нічого не видаляти. У жодного ORM немає API для прав — лише сирий SQL:

=== "Django"

    ```python
    with connection.cursor() as cur:
        cur.execute("CREATE ROLE analyst_dj LOGIN PASSWORD 'analyst'")
        cur.execute("GRANT SELECT ON hello_app_note TO analyst_dj")
    ```

    Друге підключення від імені цієї ролі (`DATABASES["analyst"]` у `settings.py`):

    ```text
    analyst_dj читає: 2 нотатки
    analyst_dj видаляє: InsufficientPrivilege — permission denied for table hello_app_note_tags
    ```

=== "SQLAlchemy"

    ```python
    session.execute(text("CREATE ROLE analyst_sa LOGIN PASSWORD 'analyst'"))
    session.execute(text("GRANT SELECT ON notes TO analyst_sa"))
    session.commit()
    ```

    Окремий `engine` від імені цієї ролі:

    ```text
    analyst_sa читає: 2 нотатки
    analyst_sa видаляє: InsufficientPrivilege — permission denied for table notes
    ```

??? question "Подумай: чому Django-аналітик спіткнувся об `hello_app_note_tags`, а не об `hello_app_note`?"
    Бо каскад Django — у Python: перед `DELETE` нотаток він спершу видаляє рядки в таблиці-зв'язці. А на неї аналітик прав не має взагалі — ні на читання, ні на видалення. SQLAlchemy одразу шле `DELETE FROM notes`, і база відмовляє на самій таблиці нотаток.

Права забирають так само: `REVOKE SELECT ON notes FROM analyst_sa`. У проєкті права зазвичай живуть у міграції — Django `migrations.RunSQL("GRANT …")`, Alembic `op.execute("GRANT …")` — щоб кожна база отримала їх однаково.

## Чого SQLAlchemy не вирішить { #limits }

| Що | Чому | Хто вирішує |
|---|---|---|
| користувачі, паролі, групи | у SQLAlchemy немає `django.contrib.auth` | своя таблиця + хешування ([розділ 15](15_auth.md)) |
| права в базі (DCL) | ORM не має API для `GRANT` | сирий SQL або міграція (`op.execute`) |
| перевірка даних від клієнта | `CheckConstraint` ловить лише те, що дійшло до бази, і відповідає помилкою бази | Pydantic-схеми на вході ([розділ 5](05_rules_docs.md)) |
| перейменування в міграції | autogenerate бачить «видалити + додати» | читати чернетку, `op.alter_column` руками |
| забутий `commit()` | сесія мовчки відкотить зміни | одна сесія на запит з `commit()` у залежності |
| адмінка | у SQLAlchemy її немає | окремі бібліотеки або свій інтерфейс |

## Підсумок і правило { #rule }

| | Django ORM | SQLAlchemy + Alembic |
|---|---|---|
| DDL: опис | поле = тип + колонка + обмеження | `Mapped` + `mapped_column` + `relationship` |
| набір значень | `choices` — у базі не перевіряється | `CHECK` або `Enum`; новий варіант — ручна міграція |
| DDL: міграції | вбудовані; порівнюють з файлами міграцій | Alembic; порівнює з живою базою |
| DML | Active Record: `note.save()` одразу | Data Mapper + Unit of Work: на `commit()` |
| каскад видалення | Python шле `DELETE` у кожну залежну таблицю | база: `ON DELETE CASCADE` + `passive_deletes=True` |
| DQL | `filter`, `select_related`, `prefetch_related`, `annotate` | `select().where()`, `joinedload`, `selectinload`, `group_by` |
| TCL | autocommit; `atomic()` | сесія завжди в транзакції; `begin_nested()` |
| DCL | сирий SQL | сирий SQL |
| дано готовим | користувачі, адмінка, міграції | нічого зайвого — збираєш сам |

> **Правило.** ORM не скасовує SQL — він пише його за тебе. Не впевнений, що зробить ORM, — подивись, який SQL він відправив.

## Що спробувати { #try }

Код і `docker-compose.yml` з PostgreSQL — у [`examples/orm_compare`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare), порядок запуску — у його README.

1. Прибери `passive_deletes=True` у `Note.reminders` і запусти `five_sqlalchemy.py`. Скільки тепер запитів у кроці видалення і хто видаляє нагадування?
2. Прибери `type_annotation_map` з `Base`, згенеруй міграцію: що Alembic побачить у колонках часу?
3. Додай у Django-модель `Tag` поле `description = models.TextField(blank=True)`, а в SQLAlchemy — `description: Mapped[str]`. Згенеруй обидві міграції для бази, де вже є теги. Що спитає Django, що запише в чернетку Alembic і що станеться на `upgrade`? Підказка — `server_default` з [розділу 11](11_migrations.md).
4. Дай `analyst_dj` ще `GRANT SELECT ON hello_app_note_tags`. Чи зможе він тепер видалити нотатки? Чому?
5. Запусти [`examples/dto_api`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/dto_api) і відкрий по черзі `/api/notebooks` і `/api/notebooks/lazy`. Відповідь однакова, а лічильник SQL — ні. Додай четвертий записник: як зміниться кожне число?
6. Запусти [`examples/engine_basics/09_loading.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/09_loading.py) на SQLite, а потім з `DATABASE_URL` на PostgreSQL (команди — у README прикладу). Порівняй `GET /notebooks/joined` з [`expected_output/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/engine_basics/expected_output): чи збігся порядок нотаток у тебе? Додай `order_by=Note.id` у `relationship` і запусти ще раз.
7. У [`06_column_variants.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/06_column_variants.py) заміни в `T5` `onupdate=func.now()` на `onupdate=func.clock_timestamp()` і запусти на PostgreSQL. Що тепер покаже `PATCH /t5/1`? А що буде на SQLite?

## Перевір себе { #questions }

??? question "Що робить `Mapped`, що — `mapped_column()`, а що — `relationship()`?"
    `Mapped[...]` — тип атрибута в Python і чи можна `NULL`. `mapped_column()` — як він лежить у таблиці: тип SQL, ключі, унікальність, значення за замовчуванням. `relationship()` — зв'язок між об'єктами Python; колонки він не створює.

??? question "Чому в Django-базі немає `ON DELETE CASCADE`, хоча в моделі `on_delete=models.CASCADE`?"
    Django виконує каскад у Python: сам шле `DELETE` у залежні таблиці. База про це не знає.

??? question "Чим відрізняються `alembic revision --autogenerate` і `makemigrations` за джерелом порівняння?"
    `makemigrations` порівнює класи зі станом, відтвореним з файлів міграцій, і працює без бази. Autogenerate порівнює класи з живою базою, і без неї не працює.

??? question "Чому `name = Column(String(100))` і `name: Mapped[str] = mapped_column(String(100))` дають різні таблиці?"
    `Column(...)` за замовчуванням допускає `NULL`, а `Mapped[str]` — ні (`NOT NULL`). Для `NULL` у новому стилі пишуть `Mapped[str | None]`.

??? question "Чим `Mapped[Enum]` відрізняється від Django `choices`?"
    `choices` до бази не доходять: колонка — звичайний `varchar`. `Mapped[Enum]` у PostgreSQL створює окремий тип (`CREATE TYPE … AS ENUM`), і база не прийме чужого значення. За замовчуванням у базі лежить **ім'я** члена, а не значення. Нове значення додають лише ручною міграцією: autogenerate його не бачить.

??? question "Чому `created_at` краще робити `DateTime(timezone=True)`, а не `TIMEZONE('utc', now())`?"
    Колонка без поясу зберігає лише «стрілки годинника»: з `21:32` не видно, UTC це чи Київ. Колонка з поясом зберігає момент часу, як Django з `USE_TZ = True`. До того ж `TIMEZONE()` є лише в PostgreSQL, а `func.now()` працює на будь-якій базі.

??? question "Що дає `intpk = Annotated[int, mapped_column(primary_key=True)]`?"
    Шаблон колонки: тип і налаштування описані один раз, а в класі лишається `id: Mapped[intpk]`. Кожна таблиця все одно отримує свою колонку. Це той самий `Annotated`, що в параметрах FastAPI.

??? question "Як у SQLAlchemy зробити «один до одного» і що без цього зламається?"
    `ForeignKey(..., unique=True)` і `relationship` з одним об'єктом (`Mapped["UserProfile | None"]`, не `list`). Без `unique=True` база прийме два профілі, а SQLAlchemy мовчки візьме один і видасть `SAWarning: Multiple rows returned with uselist=False`.

??? question "Чому `joinedload` на колекції вимагає `.unique()`?"
    JOIN повторює батьківський рядок для кожного дочірнього: три записники з шістьма нотатками дають шість рядків. `.unique()` лишає кожен записник один раз. Для колекцій зазвичай краще `selectinload` — два запити без повторів.

??? question "Чим `.join(Note.tags)` відрізняється від `.where(Note.tags.any(...))`?"
    `join` дає `JOIN`: можна фільтрувати й рахувати по колонках обох таблиць, але нотатка з кількома відповідними тегами повториться. `any()` дає `EXISTS (SELECT 1 …)`: лише перевірка «чи є хоч один», без повторів. Для «одного» — `has()`.

??? question "Чому в `__repr__` з `Base` беруть `__table__.columns`, а не всі атрибути?"
    Бо `relationship` у `repr` іде в базу: зайвий `SELECT` на кожен `print`, а після закриття сесії — `DetachedInstanceError`. Колонки вже завантажені, тож такий `repr` безпечний завжди.

??? question "Чому фільтрованому зв'язку (`primaryjoin` з умовою) ставлять `viewonly=True`, а не `back_populates`?"
    З `back_populates` у `Note.notebook` з'являються два зворотні боки, і перший `append` падає з `ValueError: Bidirectional attribute conflict detected`. `viewonly=True` робить зв'язок лише для читання, а записують через основний `notes`.

??? question "Чим `contains_eager` відрізняється від `joinedload`?"
    `joinedload` додає власний `LEFT OUTER JOIN` і завантажує всю колекцію. `contains_eager` нічого не додає: колекцію заповнюють рядки твого `join`, разом з його `where`. Тому `notebook.notes` після нього містить лише відфільтровані нотатки.

??? question "Чому `CHECK (priority > 0)` пропускає нотатку без пріоритету?"
    Для `NULL` умова дає `NULL`, а не `False`, і `CHECK` такий рядок пропускає. Перевірка: `priority=None` записано і в SQLite, і в PostgreSQL. Щоб заборонити — `NOT NULL` на колонці або `IS NOT NULL AND …` в умові.

??? question "Чим `transaction.atomic()` відрізняється від сесії SQLAlchemy?"
    Django за замовчуванням фіксує кожен запит сам; `atomic()` об'єднує кілька в одну транзакцію. Сесія SQLAlchemy завжди всередині транзакції, і нічого не потрапить у базу без `commit()`.

??? question "Як дати аналітику лише читання, якщо ти працюєш через ORM?"
    ORM цього не вміє: `GRANT SELECT ON … TO …` сирим SQL — найкраще в міграції (`op.execute` / `RunSQL`), щоб кожна база отримала однакові права.

## Що далі { #next }

Схема, дані, транзакції і права тепер мають пару «Django ↔ SQLAlchemy». API нотаток Дмитра відповідає на всі питання Тараса, і для кожного запиту Дмитро знає, який SQL піде в базу і скільки їх буде. Далі — що обгортає кожен запит: [розділ 12 — Middleware](12_middleware.md).

Документація: [Table Configuration with Declarative](https://docs.sqlalchemy.org/en/20/orm/declarative_tables.html), [Basic Relationship Patterns](https://docs.sqlalchemy.org/en/20/orm/basic_relationships.html), [Cascades: `passive_deletes`](https://docs.sqlalchemy.org/en/20/orm/cascades.html#using-foreign-key-on-delete-cascade-with-orm-relationships), [Alembic: Autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html), [Django: Migrations](https://docs.djangoproject.com/en/5.2/topics/migrations/), [Django: Database transactions](https://docs.djangoproject.com/en/5.2/topics/db/transactions/). Як модель, зв'язки й міграції влаштовані в самому Django — у Django-книзі: [Django ORM](https://nikoriak.dev/notes_chat_app/03_database_and_orm/django_orm_full/), [Міграції Django](https://nikoriak.dev/notes_chat_app/03_database_and_orm/django_migrations_full/).

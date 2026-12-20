# 11+. Увесь проєкт: Django ORM і SQLAlchemy

> Нотатки · частина 2, після кроків бази. Код: [`examples/orm_compare`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare) — [`django_side/hello_app/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/django_side/hello_app/models.py), [`sqlalchemy_side/notes_app/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/notes_app/tables.py), [`five_django.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/django_side/five_django.py), [`five_sqlalchemy.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/five_sqlalchemy.py), [`expected_output/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare/expected_output).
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
4. **Міграції** на дванадцять таблиць з індексами й обмеженнями.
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

Дмитро не вигадує нову схему. Він бере ті самі дванадцять моделей і будує їх удруге, поруч, у прикладі [`examples/orm_compare`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare):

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

Ендпоінтів тут немає: це розділ про шар даних. Сторінка, що віддає ці таблиці як JSON, з'явиться в [кінці розділу](#dto).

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

— І чому в тебе `created_at` з `server_default` переписаний у кожному з дванадцяти класів?

Відповідь на всі три одна: дивись, який DDL вийшов, а не який клас написано.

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

```text
a INTEGER, 
b INTEGER, 
c INTEGER, 
d INTEGER NOT NULL, 
```

`Optional[int]` і `int | None` однакові. Варіант `c` теж працює, але бреше: тип каже `int`, а з бази прийде `None`. Пиши `Mapped[int | None]`, і тип у Python збігатиметься з таблицею.

### Обмежений набір значень: `choices`, `CHECK` чи `Enum` { #enum }

Друге питання Тараса: у Django-моделі `Reminder` поле `repeat_pattern` має `choices`, тобто «нічого», «щодня» або «щотижня». Хто в новій версії не пустить у базу `'yearly'`?

`choices` у Django — це випадний список у формі. Він підказує людині, що обрати, але двері до бази не замикає: сирий `INSERT` чи інший сервіс запише що завгодно. SQLAlchemy пропонує і список, і замок, і обидва разом. Найчастіше в прикладах трапляється `Mapped[SomeEnum]`, але це лише один з чотирьох варіантів.

??? question "Подумай: що краще зберігати в базі для «щодня» — `'daily'` чи `'DAILY'`? І чи це взагалі важливо?"
    Важливо, якщо в базі вже є дані. У Django-базі Дмитра лежать значення з `choices`, тобто `'daily'`. Новий код має читати саме їх, інакше перенесення даних зламається на першому ж нагадуванні. Нижче видно, що один з варіантів SQLAlchemy за замовчуванням пише `'DAILY'`.

Ось чотири варіанти на `repeat_pattern`. Усі запущено на PostgreSQL 16 і SQLite ([`06_column_variants.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/06_column_variants.py)):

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

    ```text
    repeat_pattern VARCHAR(10) NOT NULL,
    CONSTRAINT r1_valid CHECK (repeat_pattern IN ('none', 'daily', 'weekly'))
    ```

    Так зроблено в [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/notes_app/tables.py) проєкту.

=== "2. `Mapped[Enum]`"

    ```python
    repeat_pattern: Mapped[RepeatPattern] = mapped_column(default=RepeatPattern.NONE)
    ```

    ```text
    CREATE TYPE repeatpattern AS ENUM ('NONE', 'DAILY', 'WEEKLY')
    repeat_pattern repeatpattern NOT NULL
    ```

    Найкоротший запис: SQLAlchemy сам бере `Enum` з анотації. У SQLite окремого типу немає: `VARCHAR(6)`.

=== "3. `Enum` зі значеннями"

    ```python
    repeat_pattern: Mapped[RepeatPattern] = mapped_column(
        Enum(RepeatPattern, values_callable=lambda e: [m.value for m in e], name="repeat_pattern_v"),
        default=RepeatPattern.NONE,
    )
    ```

    ```text
    CREATE TYPE repeat_pattern_v AS ENUM ('none', 'daily', 'weekly')
    repeat_pattern repeat_pattern_v NOT NULL
    ```

=== "4. `Enum` як `VARCHAR` + `CHECK`"

    ```python
    repeat_pattern: Mapped[RepeatPattern] = mapped_column(
        Enum(RepeatPattern, native_enum=False, create_constraint=True, length=10,
             values_callable=lambda e: [m.value for m in e], name="r4_valid"),
        default=RepeatPattern.NONE,
    )
    ```

    ```text
    repeat_pattern VARCHAR(10) NOT NULL,
    CONSTRAINT r4_valid CHECK (repeat_pattern IN ('none', 'daily', 'weekly'))
    ```

=== "Django"

    ```python
    repeat_pattern = models.CharField(max_length=20, choices=REPEAT_CHOICES, default='none')
    ```

    ```text
    "repeat_pattern" varchar(20) NOT NULL
    ```

    `choices` у базу не потрапляють: значення перевіряє форма чи серіалізатор.

**Що лежить у базі** після запису `DAILY`:

```text
R1String       у базі: 'daily'   у Python: 'daily'
R2Enum         у базі: 'DAILY'   у Python: <RepeatPattern.DAILY: 'daily'>
R3EnumValues   у базі: 'daily'   у Python: <RepeatPattern.DAILY: 'daily'>
R4EnumVarchar  у базі: 'daily'   у Python: <RepeatPattern.DAILY: 'daily'>
```

??? question "Подумай: чому варіант 2 записав `'DAILY'`, а не `'daily'`?"
    За замовчуванням `Enum` зберігає **ім'я** члена (`DAILY`), а не його значення (`"daily"`). Якщо імена й значення однакові (`parttime = "parttime"`), різниці не видно, тому в прикладах з інтернету цю пастку й не помічають. У Дмитра в Django-базі лежать значення (`'daily'`), тож при перенесенні даних потрібні варіанти 3 або 4 з `values_callable`.

**Хто зупинить неправильне значення.** Спершу — сирий SQL `INSERT … VALUES ('yearly')` в обхід Python, потім — рядок `"yearly"` з Python замість члена `RepeatPattern`:

=== "PostgreSQL"

    ```text
    === 2. Сирий SQL пише 'yearly' в обхід Python
    R1String       база відмовила: new row for relation "r1_string_check" violates check constraint "r1_valid"
    R2Enum         база відмовила: invalid input value for enum repeatpattern: "yearly"
    R3EnumValues   база відмовила: invalid input value for enum repeat_pattern_v: "yearly"
    R4EnumVarchar  база відмовила: new row for relation "r4_enum_varchar" violates check constraint "r4_valid"

    === 3. Python пише рядок 'yearly' замість члена Enum
    R2Enum         InvalidTextRepresentation: invalid input value for enum repeatpattern: "yearly"
    R3EnumValues   InvalidTextRepresentation: invalid input value for enum repeat_pattern_v: "yearly"
    R4EnumVarchar  CheckViolation: new row for relation "r4_enum_varchar" violates check constraint "r4_valid"
    ```

=== "SQLite"

    ```text
    === 2. Сирий SQL пише 'yearly' в обхід Python
    R1String       база відмовила: CHECK constraint failed: r1_valid
    R2Enum         база ПРИЙНЯЛА
                   читання: LookupError — 'yearly' is not among the defined enum values. Enum name: repeatpatter…
    R3EnumValues   база ПРИЙНЯЛА
                   читання: LookupError — 'yearly' is not among the defined enum values. Enum name: repeat_patte…
    R4EnumVarchar  база відмовила: CHECK constraint failed: r4_valid

    === 3. Python пише рядок 'yearly' замість члена Enum
    R2Enum         записано без помилки
    R3EnumValues   записано без помилки
    R4EnumVarchar  IntegrityError: CHECK constraint failed: r4_valid
    ```

На PostgreSQL неправильне значення зупиняє сама база у всіх чотирьох варіантах. На SQLite варіанти 2 і 3 — це просто `VARCHAR`. Сміття записується, а падає вже **читання**: `LookupError` на всьому списку нагадувань, а не лише на зіпсованому рядку.

**Нове значення через пів року.** Тарас просить «щомісяця». Перевірка `compare_metadata` з Alembic після того, як у класі з'явився `MONTHLY`, а в `CHECK` — `'monthly'`:

```text
autogenerate бачить змін: 0 []
```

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

П'ять варіантів запущено на PostgreSQL. Часовий пояс сесії бази — `Europe/Kyiv`, різниця з UTC — дві години:

| | Код | DDL у PostgreSQL | У Python |
|---|---|---|---|
| T1 | `server_default=text("TIMEZONE('utc', now())")` | `TIMESTAMP WITHOUT TIME ZONE DEFAULT TIMEZONE('utc', now())` | `datetime(2026, 12, 19, 5, 49, 10, 670830)` |
| T2 | `server_default=func.now()` | `TIMESTAMP WITHOUT TIME ZONE DEFAULT now()` | `datetime(2026, 12, 19, 7, 49, 10, 663433)` |
| T3 | `DateTime(timezone=True), server_default=func.now()` | `TIMESTAMP WITH TIME ZONE DEFAULT now()` | `datetime(2026, 12, 19, 7, 49, 10, 663433, tzinfo=ZoneInfo('Europe/Kyiv'))` |
| T4 | `DateTime(timezone=True), default=lambda: datetime.now(datetime.UTC)` | `TIMESTAMP WITH TIME ZONE` (без `DEFAULT`) | `datetime(2026, 12, 19, 7, 49, 10, 666029, tzinfo=ZoneInfo('Europe/Kyiv'))` |
| T5 | `server_default=func.now(), onupdate=func.now()` | `TIMESTAMP WITH TIME ZONE DEFAULT now()` | `updated_at` змінюється на кожен `UPDATE` |

??? question "Подумай: T1 і T2 записані в одну мить. Чому `05:49` і `07:49`, і котра з них правильна?"
    Обидві — і жодна. Колонка без поясу зберігає лише «стрілки годинника». T1 записала час UTC, T2 — київський, і з самого значення цього не видно. Сервер в іншому поясі прочитає `07:49` як свої `07:49`.

    T3 і T4 зберігають **момент часу** разом з поясом (`tzinfo`), і помилитися неможливо. Так працює Django з `USE_TZ = True`. Наші таблиці мають `type_annotation_map = {datetime: DateTime(timezone=True)}`, тож кожен `Mapped[datetime]` — це T3.

Та сама мить у трьох колонках:

```mermaid
flowchart TD
    subgraph M1["Одна мить: запис о 07:49 у Києві"]
        direction LR
        now["now() у сесії<br>Europe/Kyiv"]
    end
    subgraph M2["Що лягло в колонку"]
        direction LR
        t1["T1: 05:49<br>без поясу"] ~~~ t2["T2: 07:49<br>без поясу"] ~~~ t3["T3: 07:49+02:00<br>з поясом"]
    end
    subgraph M3["Що можна сказати, прочитавши"]
        direction LR
        r12["T1, T2: стрілки є,<br>міста немає"] ~~~ r3["T3: 05:49 UTC,<br>на будь-якому сервері"]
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

- **`TIMEZONE('utc', now())` — лише PostgreSQL.** На SQLite той самий клас падає під час запису: `OperationalError: unknown function: TIMEZONE()`. `func.now()` діалект перекладає для кожної бази (`CURRENT_TIMESTAMP` у SQLite).
- **`now()` у PostgreSQL — час початку транзакції.** Між записом T5 і його `UPDATE` скрипт чекав 1,1 секунди, а `updated_at` змінився лише на 11 мс (`07:49:10.663433` → `07:49:10.674081`), бо транзакція почалась раніше. Справжній «зараз» — `clock_timestamp()`.
- **T4 — час ставить Python, як `auto_now_add` у Django.** У таблиці немає `DEFAULT`, тож рядок, вставлений сирим SQL, лишиться без часу (а з `NOT NULL` — не вставиться).

### `Annotated`: колонка-шаблон { #annotated }

Третє питання Тараса — про повтори. Він має рацію: у [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/notes_app/tables.py) рядок `mapped_column(primary_key=True)` повторено 16 разів, а `created_at` з `server_default` — у кожній таблиці. Змінити поведінку часу означає пройти всі дванадцять класів і не пропустити жодного.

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

```text
CREATE TABLE notes (
	id SERIAL NOT NULL, 
	title VARCHAR(200) NOT NULL, 
	content VARCHAR NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
	PRIMARY KEY (id)
)
```

Таблиця та сама, що й без шаблонів. Кожен клас отримує **свою** колонку: `Notebook.__table__.c.id is not Note.__table__.c.id` → `True`.

??? question "Подумай: у шаблоні `created_at` немає `timezone=True`. Звідки `WITH TIME ZONE`?"
    З `type_annotation_map` у `Base`: він каже, що кожен `datetime` — це `DateTime(timezone=True)`. Шаблон описує **поведінку** колонки (значення за замовчуванням), а `Base` — **тип** для всього проєкту. Так налаштування не дублюються ні між колонками, ні між таблицями.

У чужих шаблонах часто трапляється `onupdate=datetime.datetime.utcnow`. Дмитро пробує його на Python 3.12:

```text
DeprecationWarning: datetime.datetime.utcnow() is deprecated and scheduled for removal in a future version. Use timezone-aware objects to represent datetimes in UTC: datetime.datetime.now(datetime.UTC).
значення: datetime.datetime(2026, 12, 19, 5, 50, 51, 422071) — без поясу
замість нього: datetime.datetime(2026, 12, 19, 5, 50, 51, tzinfo=datetime.timezone.utc)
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

Різниця з `str200` вище: `str200` несе цілий `mapped_column(...)` (можна додати `default`, `index`), а `str_256` — лише тип. Обидва варіанти робочі.

### `__repr__` в `Base` { #repr }

Дмитро друкує список нотаток, щоб перевірити перенесення, і бачить:

```text
<__main__.NoReprNote object at 0x…>
```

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

```text
<Notebook id=1, title='Робота'>
[<Note id=1, title='Звіт', done=False>, <Note id=2, title='Дзвінок', done=True>]
```

`self.__table__.columns.keys()` — це колонки таблиці, а не `relationship`. Це зроблено навмисно, і ось чому:

```python
print(f"<Note id={note.id} notebook={note.notebook!r}>")
```

```text
<Note id=1 notebook=<Notebook id=1, title='Робота'>>
    додаткових SQL лише заради repr: 1
    SELECT notebooks.id, notebooks.title FROM notebooks WHERE notebooks.id = ?
```

Після закриття сесії той самий рядок падає:

```text
DetachedInstanceError: Parent instance <Note at 0x…> is not bound to a Session; lazy load operation of attribute 'notebook' cannot proceed
```

А `repr` з `Base`, який показує лише колонки, працює і після закриття: `<Note id=2, title='Дзвінок', done=True>`.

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

DDL, який з цього будує SQLAlchemy (однаковий для SQLite і PostgreSQL, лише `id INTEGER` / `SERIAL`):

```text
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

Що пропускає база:

| Вставка | SQLite | PostgreSQL |
|---|---|---|
| `priority=2` | записано | записано |
| `priority=-1` | `CHECK constraint failed: ck_notes_priority_positive` | `new row for relation "notes" violates check constraint "ck_notes_priority_positive"` |
| `priority=None` | **записано** | **записано** |
| той самий `title` у тому ж записнику | `UNIQUE constraint failed: notes.notebook_id, notes.title` | `duplicate key value violates unique constraint "uq_notes_notebook_title"` |

??? question "Подумай: чому `priority=None` пройшов `CHECK (priority > 0)`?"
    `NULL > 0` — це не `False`, а `NULL` («невідомо»). `CHECK` відкидає рядок лише тоді, коли умова **хибна**, а «невідомо» пропускає. Якщо `NULL` не можна — колонка без `| None` (це `NOT NULL`) або умова `priority IS NOT NULL AND priority > 0`.

**Ім'я обмеження — частина повідомлення про помилку.** Саме його бачиш у логах і саме його Alembic пише в `op.drop_constraint(...)`. Тому імена пишуть чітко й за шаблоном: `ck_<таблиця>_<суть>`, `uq_…`, `ix_…` (одрук в імені, як-от `checl_…` замість `ck_…`, житиме в базі, поки не перейменуєш його міграцією).

**Чи працює індекс** — питай у бази (500 нотаток, `WHERE title = 'нотатка 7'`):

```text
SQLite:      SEARCH notes USING COVERING INDEX ix_notes_title (title=?)
PostgreSQL:  Index Scan using ix_notes_title on notes  (cost=0.27..8.29 rows=1 width=4)
               Index Cond: ((title)::text = 'нотатка 7'::text)
```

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

Справжній вивід:

```text
=== 1:1  olena.profile → 'люблю списки' | profile.user → olena
=== N:1  milk.notebook → Робота
=== 1:N  work.notes → ['Купити молоко', 'Звіт']
=== M:N  milk.tags → ['дім', 'покупки'] | home.notes → ['Звіт', 'Купити молоко']
=== back_populates: додали нотатку з одного боку — видно з іншого
    draft.notebook → Робота (ще до commit)
```

`work.notes.append(draft)` одразу заповнив `draft.notebook`, ще до `commit()`: `back_populates` синхронізує обидва боки в пам'яті. У базі лише одна колонка, і вона заповниться під час `flush`.

**Один до одного тримається на `unique=True`.** З ним база сама не пустить другий профіль:

```text
CREATE TABLE user_profiles (
	...
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
)
=== 1:1: другий профіль для olena — unique=True не пускає
    IntegrityError: UNIQUE constraint failed: user_profiles.user_id
```

??? question "Подумай: а якщо `unique=True` забути, а `relationship` залишити з одним об'єктом?"
    Тоді зв'язок «один до одного» лише в Python, а в базі це звичайне «один до багатьох». База прийме два профілі, а SQLAlchemy віддасть один з них і попередить:

    ```text
    profile → 1 (з двох)
    SAWarning: Multiple rows returned with uselist=False for lazily-loaded attribute 'U2.profile'
    ```

    Django `OneToOneField` додає `UNIQUE` сам. У SQLAlchemy це твоє рішення, тому `unique=True` у FK — обов'язкова половина зв'язку «один до одного».

**Багато до багатьох** — таблиця-зв'язка з двох FK, і обидва разом утворюють первинний ключ. Після `milk.tags = [home, buy]` і `report.tags = [home]` у ній лежать пари `(note_id, tag_id)`:

```text
[(2, 1), (1, 1), (1, 2)]
```

Django створює таку таблицю сам (`hello_app_note_tags`, з окремим `id`), тут описуєш її ти. Коли зв'язку потрібні власні дані (наприклад, «коли тег додано»), таблицю-зв'язку роблять повноцінним класом — у Django це `ManyToManyField(through=...)`.

### `back_populates`: два боки одного зв'язку { #back-populates }

Дмитро додає чернетку в записник «Робота» через список: `work.notes.append(draft)`. І одразу, ще до `commit()`, питає `draft.notebook`.

??? question "Подумай: колонка `notebook_id` заповниться лише під час `flush`. Що поверне `draft.notebook` до нього?"
    Залежить від того, чи знають два `relationship` один про одного. Якщо їх пов'язано через `back_populates`, SQLAlchemy заповнить другий бік у пам'яті одразу: `Робота`. Якщо ні — `None`, аж до `commit()`. Перевіримо всі три варіанти.

`back_populates="notebook"` каже SQLAlchemy: `Notebook.notes` і `Note.notebook` — це **один** зв'язок, побачений з двох боків. Три варіанти на тій самій парі записник ↔ нотатка ([`13_back_populates.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/13_back_populates.py)):

```text
--- 1. back_populates з обох боків
    до commit:    draft.notebook → Робота
    після commit: draft.notebook_id → 1 | draft.notebook → Робота

--- 2. два relationship БЕЗ back_populates
    до commit:    draft.notebook → None
    після commit: draft.notebook_id → 1 | draft.notebook → Робота
    SAWarning: relationship 'Note.notebook' will copy column notebooks.id to column notes.notebook_id, which conflicts with relationship(s): 'Notebook.notes' (copies notebooks.id to notes.notebook_id).

--- 3. backref — relationship лише в Notebook
    до commit:    draft.notebook → Робота
    після commit: draft.notebook_id → 1 | draft.notebook → Робота
```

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

Тарас хоче на головній сторінці записника бачити лише закріплені нотатки. Дмитро думає: «Зроблю окремий атрибут `notebook.pinned_notes`, як `notes`, тільки з умовою». `primaryjoin` задає умову зв'язку замість звичайної `Notebook.id == Note.notebook_id` ([`14_primaryjoin.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/14_primaryjoin.py)). Записник «Робота»: Звіт (закріплена), Дзвінок, План (закріплена).

=== "A. `primaryjoin` + `back_populates`"

    ```python
    pinned_notes: Mapped[list["Note"]] = relationship(
        back_populates="notebook",
        primaryjoin="and_(Notebook.id == Note.notebook_id, Note.is_pinned == True)",
    )
    ```

    ```text
    pinned_notes → ['Звіт', 'План']
    append у pinned_notes → ValueError: Bidirectional attribute conflict detected: Passing object <Note at 0x…> to attribute "Notebook.pinned_notes" triggers a modify event on attribute "Notebook.notes" via the backref "Note.notebook".
    SAWarning: relationship 'Notebook.pinned_notes' will copy column notebooks.id to column notes.notebook_id, which conflicts with relationship(s): 'Notebook.notes' (copies notebooks.id to notes.notebook_id).
    ```

    Читання працює. Але `Note.notebook` тепер має **два** зворотні боки, `notes` і `pinned_notes`, і перший же `append` падає.

=== "B. `primaryjoin` + `viewonly=True`"

    ```python
    pinned_notes: Mapped[list["Note"]] = relationship(
        primaryjoin="and_(Notebook.id == Note.notebook_id, Note.is_pinned == True)",
        order_by="Note.id.desc()",
        viewonly=True,
    )
    ```

    ```text
    pinned_notes → ['План', 'Звіт']
    SQL: SELECT notebooks_1.id, notes.id, notes.title, notes.is_pinned, notes.notebook_id FROM notebooks AS notebooks_1 JOIN notes ON notebooks_1.id = notes.notebook_id AND notes.is_pinned = 1 WHERE notebooks_1.id IN (?) ORDER BY notes.id DESC
    append «Чернетка» у viewonly: помилки немає, але в базі записника → ['Звіт', 'Дзвінок', 'План']
    ```

    Зв'язок лише для читання: попереджень немає, `order_by` задає порядок, `selectinload` працює. Але `append` у нього мовчки ігнорується. Записують через основний зв'язок `notes`.

=== "C. `.and_()` у запиті"

    ```python
    session.scalars(select(Notebook).options(selectinload(Notebook.notes.and_(Note.is_pinned))))
    ```

    ```text
    notes (лише закріплені в цьому запиті) → ['Звіт', 'План']
    SQL: SELECT notes.notebook_id, notes.id, notes.title, notes.is_pinned FROM notes WHERE notes.notebook_id IN (?) AND notes.is_pinned = 1 ORDER BY notes.id
    ```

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

Як підключити Alembic і що таке `upgrade` / `downgrade`, ти бачив у [розділі 11](11_migrations.md). Тут — те саме на дванадцяти таблицях.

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

Дані: в Олени записники «Робота» (Купити молоко, Звіт, Чернетка) і «Дім» (Полити квіти), у Тараса — «Спорт» (Біг) і порожній «Ідеї»; тег «дім» мають Купити молоко, Звіт і Полити квіти, тег «покупки» — лише Купити молоко. Кожен SQL і результат — справжній вивід [`11_relationship_selects.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/11_relationship_selects.py).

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

```text
SELECT users.id, users.username FROM users JOIN user_profiles ON users.id = user_profiles.user_id WHERE user_profiles.city = ?   ('Київ',)
→ ['olena']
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

```text
SELECT users.id, users.username, user_profiles_1.id AS id_1, user_profiles_1.user_id, user_profiles_1.city FROM users LEFT OUTER JOIN user_profiles AS user_profiles_1 ON users.id = user_profiles_1.user_id
→ [('taras', 'Львів'), ('olena', 'Київ')]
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

```text
SELECT notes.id, notes.notebook_id, notes.title FROM notes JOIN notebooks ON notebooks.id = notes.notebook_id WHERE notebooks.title = ?   ('Робота',)
→ ['Купити молоко', 'Звіт', 'Чернетка']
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

```text
SELECT notes.id, notes.notebook_id, notes.title FROM notes WHERE EXISTS (SELECT 1 FROM notebooks WHERE notebooks.id = notes.notebook_id AND notebooks.title = ?)   ('Робота',)
→ ['Купити молоко', 'Звіт', 'Чернетка']
```

**Нотатки Олени — через два зв'язки: Note → Notebook → User**

=== "SQLAlchemy"

    ```python
    select(Note).join(Note.notebook).join(Notebook.user).where(User.username == "olena")
    ```

=== "Django"

    ```python
    Note.objects.filter(notebook__user__username="olena")
    ```

```text
SELECT notes.id, notes.notebook_id, notes.title FROM notes JOIN notebooks ON notebooks.id = notes.notebook_id JOIN users ON users.id = notebooks.user_id WHERE users.username = ? ORDER BY notes.id   ('olena',)
→ ['Купити молоко', 'Полити квіти', 'Звіт', 'Чернетка']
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

```text
SELECT notebooks.id, notebooks.user_id, notebooks.title FROM notebooks WHERE EXISTS (SELECT 1 FROM notes WHERE notebooks.id = notes.notebook_id AND (notes.title LIKE '%' || ? || '%'))   ('молоко',)
→ ['Робота']
```

**Скільки нотаток у кожному записнику — outerjoin + group_by**

=== "SQLAlchemy"

    ```python
    select(Notebook.title, func.count(Note.id)).outerjoin(Notebook.notes).group_by(Notebook.id)
    ```

=== "Django"

    ```python
    Notebook.objects.annotate(n=Count("notes"))
    ```

```text
SELECT notebooks.title, count(notes.id) AS count_1 FROM notebooks LEFT OUTER JOIN notes ON notebooks.id = notes.notebook_id GROUP BY notebooks.id ORDER BY notebooks.id
→ [('Ідеї', 0), ('Спорт', 1), ('Робота', 3), ('Дім', 1)]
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

```text
SELECT notebooks.id, notebooks.user_id, notebooks.title FROM notebooks WHERE NOT (EXISTS (SELECT 1 FROM notes WHERE notebooks.id = notes.notebook_id))
→ ['Ідеї']
```

#### Багато до багатьох: `Note` ── `Tag`

**Нотатки з тегом «дім» — JOIN через таблицю-зв'язку**

=== "SQLAlchemy"

    ```python
    select(Note).join(Note.tags).where(Tag.name == "дім")
    ```

=== "Django"

    ```python
    Note.objects.filter(tags__name="дім")
    ```

```text
SELECT notes.id, notes.notebook_id, notes.title FROM notes JOIN note_tags AS note_tags_1 ON notes.id = note_tags_1.note_id JOIN tags ON tags.id = note_tags_1.tag_id WHERE tags.name = ? ORDER BY notes.id   ('дім',)
→ ['Купити молоко', 'Полити квіти', 'Звіт']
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

```text
SELECT notes.id, notes.notebook_id, notes.title FROM notes WHERE EXISTS (SELECT 1 FROM tags, note_tags WHERE notes.id = note_tags.note_id AND tags.id = note_tags.tag_id AND tags.name = ?)   ('покупки',)
→ ['Купити молоко']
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

```text
SELECT notes.id, notes.notebook_id, notes.title FROM notes JOIN note_tags AS note_tags_1 ON notes.id = note_tags_1.note_id JOIN tags ON tags.id = note_tags_1.tag_id WHERE tags.name IN (?, ?) GROUP BY notes.id HAVING count(tags.id) = ?   ('дім', 'покупки', 2)
→ ['Купити молоко']
```

**Нотатки без тегів**

=== "SQLAlchemy"

    ```python
    select(Note).where(~Note.tags.any())
    ```

=== "Django"

    ```python
    Note.objects.filter(tags__isnull=True)
    ```

```text
SELECT notes.id, notes.notebook_id, notes.title FROM notes WHERE NOT (EXISTS (SELECT 1 FROM tags, note_tags WHERE notes.id = note_tags.note_id AND tags.id = note_tags.tag_id)) ORDER BY notes.id
→ ['Біг', 'Чернетка']
```

**Скільки нотаток на тег**

=== "SQLAlchemy"

    ```python
    select(Tag.name, func.count(note_tags.c.note_id)).outerjoin(note_tags).group_by(Tag.id)
    ```

=== "Django"

    ```python
    Tag.objects.annotate(n=Count("notes"))
    ```

```text
SELECT tags.name, count(note_tags.note_id) AS count_1 FROM tags LEFT OUTER JOIN note_tags ON tags.id = note_tags.tag_id GROUP BY tags.id ORDER BY tags.id
→ [('дім', 3), ('покупки', 1)]
```

**Нотатки з тегами — selectinload, без N+1**

=== "SQLAlchemy"

    ```python
    select(Note).options(selectinload(Note.tags))
    ```

=== "Django"

    ```python
    Note.objects.prefetch_related("tags")
    ```

```text
SELECT notes.id, notes.notebook_id, notes.title FROM notes ORDER BY notes.id
SELECT note_tags.note_id, tags.id, tags.name FROM note_tags JOIN tags ON tags.id = note_tags.tag_id WHERE note_tags.note_id IN (?, ?, ?, ?, ?) ORDER BY tags.id   (1, 2, 3, 4, 5)
→ [('Біг', []), ('Купити молоко', ['дім', 'покупки']), ('Полити квіти', ['дім']), ('Звіт', ['дім']), ('Чернетка', [])]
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
milk.tags.remove(buy)        # Django: milk.tags.remove(buy)
report.tags.append(buy)      # Django: report.tags.add(buy)
session.commit()
```

```text
SELECT tags.id, tags.name FROM tags, note_tags WHERE ? = note_tags.note_id AND tags.id = note_tags.tag_id ORDER BY tags.id   (2,)
DELETE FROM note_tags WHERE note_tags.note_id = ? AND note_tags.tag_id = ?   (2, 2)
SELECT tags.id, tags.name FROM tags, note_tags WHERE ? = note_tags.note_id AND tags.id = note_tags.tag_id ORDER BY tags.id   (4,)
INSERT INTO note_tags (note_id, tag_id) VALUES (?, ?)   (4, 2)
→ [('Купити молоко', 'дім'), ('Полити квіти', 'дім'), ('Звіт', 'дім'), ('Звіт', 'покупки')]
```

Список `milk.tags` поводиться як звичайний список Python, а сесія перекладає `remove` у `DELETE FROM note_tags`, `append` — у `INSERT INTO note_tags`. Перед кожною зміною SQLAlchemy читає поточні теги (`SELECT … FROM tags, note_tags`), бо колекція ще не була завантажена.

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

Зв'язок «записник — нотатки» (`Notebook 1 ── N Note`), три записники й шість нотаток: «Робота» (Звіт, Дзвінок), «Дім» (Купити молоко), «Навчання» (FastAPI, SQLAlchemy, Alembic). Порахуймо, скільки SQL іде в базу за різних способів завантаження ([`09_loading.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/09_loading.py)).

**1. Нічого не вказали — N+1.**

```python
notebooks = session.scalars(select(Notebook)).all()
[(nb.title, [n.title for n in nb.notes]) for nb in notebooks]
```

```text
--- 1. lazy (за замовчуванням): N+1: запитів 4
    SELECT notebooks.id, notebooks.title FROM notebooks
    SELECT notes.id, notes.title, notes.notebook_id FROM notes WHERE ? = notes.notebook_id
    SELECT notes.id, notes.title, notes.notebook_id FROM notes WHERE ? = notes.notebook_id
    SELECT notes.id, notes.title, notes.notebook_id FROM notes WHERE ? = notes.notebook_id
    → [('Робота', ['Звіт', 'Дзвінок']), ('Дім', ['Купити молоко']), ('Навчання', ['FastAPI', 'SQLAlchemy', 'Alembic'])]
```

Один запит на записники і ще по одному на **кожен** записник, коли код звертається до `nb.notes`. На ста записниках буде 101 запит. У Django те саме, якщо забути `prefetch_related`.

**2. `joinedload` на колекції** — один запит з `JOIN`:

```python
session.execute(select(Notebook).options(joinedload(Notebook.notes))).scalars().all()
```

```text
--- 2. joinedload на колекції БЕЗ .unique(): InvalidRequestError
    The unique() method must be invoked on this Result, as it contains results that include joined eager loads against collections
```

??? question "Подумай: чому SQLAlchemy вимагає `.unique()`?"
    `joinedload` робить один `LEFT OUTER JOIN`, а JOIN повторює записник у кожному рядку — стільки разів, скільки в ньому нотаток:

    ```text
    [('Робота', 'Звіт'), ('Робота', 'Дзвінок'), ('Дім', 'Купити молоко'),
     ('Навчання', 'FastAPI'), ('Навчання', 'SQLAlchemy'), ('Навчання', 'Alembic')]
    ```

    Шість рядків на три записники. `.unique()` прибирає повтори й лишає кожен записник один раз. SQLAlchemy 1.x робив це мовчки; у 2.x — лише за явним `.unique()`, щоб ти бачив, що відбувається.

```python
session.execute(select(Notebook).options(joinedload(Notebook.notes))).unique().scalars().all()
```

```text
--- 3. joinedload на колекції з .unique(): запитів 1
    SELECT notebooks.id, notebooks.title, notes_1.id AS id_1, notes_1.title AS title_1, notes_1.notebook_id FROM notebooks LEFT OUTER JOIN notes AS notes_1 ON notebooks.id = notes_1.notebook_id
    → [('Робота', ['Дзвінок', 'Звіт']), ('Дім', ['Купити молоко']), ('Навчання', ['Alembic', 'FastAPI', 'SQLAlchemy'])]
```

Один запит. Але порядок нотаток усередині записника змінився: `['Дзвінок', 'Звіт']` замість `['Звіт', 'Дзвінок']`. `ORDER BY` у запиті немає, тож порядок визначає план виконання бази. Потрібен порядок — `relationship(order_by=Note.id)` або `.order_by(...)`.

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
        u3a["Робота: Дзвінок, Звіт<br>без ORDER BY — як вийде"]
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

```text
--- 5. selectinload на колекції — другий запит з IN (…): запитів 2
    SELECT notebooks.id, notebooks.title FROM notebooks
    SELECT notes.notebook_id, notes.id, notes.title FROM notes WHERE notes.notebook_id IN (?, ?, ?)
    → [('Робота', ['Звіт', 'Дзвінок']), ('Дім', ['Купити молоко']), ('Навчання', ['FastAPI', 'SQLAlchemy', 'Alembic'])]
```

**4. `joinedload` на «один»** (`Note.notebook`, багато до одного) — один запит, і `.unique()` не потрібен: кожна нотатка в JOIN трапляється один раз.

```text
--- 6. joinedload на «один» (Note.notebook) — unique не потрібен: запитів 1
    → [('Звіт', 'Робота'), ('Дзвінок', 'Робота'), ('Купити молоко', 'Дім'), ('FastAPI', 'Навчання'), ('SQLAlchemy', 'Навчання'), ('Alembic', 'Навчання')]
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
    `nb.notes` без `await` мав би піти в базу посеред звичайного звертання до атрибута, а async так не вміє. Перевірка в `AsyncSession`: `StatementError (sqlalchemy.exc.MissingGreenlet) greenlet_spawn has not been called; can't call await_() here`. Тому в async-коді зв'язки завантажують явно — `selectinload` / `joinedload` у запиті.

### `lazy=` у моделі і `contains_eager` { #lazy-contains-eager }

Через тиждень Дмитро помічає, що пише `options(selectinload(Notebook.notes))` у кожному запиті до записників. Забуде один раз — і знову N+1.

`selectinload` / `joinedload` у `options()` діють на один запит. Стратегію можна записати й у саму модель: `relationship(lazy="selectin")`. Тоді кожен `select(Notebook)` підвантажує нотатки сам, без `options()` ([`15_lazy_contains_eager.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/15_lazy_contains_eager.py)). Тут два записники: «Робота» (Звіт і План закріплені, Дзвінок — ні) і «Дім» (Купити молоко). Той самий `select(Notebook)`, а потім звертання до `nb.notes`:

| `lazy=` у моделі | Запитів | Що сталося |
|---|---|---|
| `"select"` (за замовчуванням) | 3 | `SELECT … FROM notes WHERE ? = notes.notebook_id` на кожен записник — N+1 |
| `"selectin"` | 2 | `SELECT … FROM notes WHERE notes.notebook_id IN (?, ?)` |
| `"joined"` | 1 | `LEFT OUTER JOIN notes`, але `.scalars().all()` падає: `InvalidRequestError: The unique() method must be invoked on this Result…` |
| `"raise"` | 0 | `InvalidRequestError: 'Notebook.notes' is not available due to lazy='raise'` |

`lazy="raise"` корисний в async-коді: замість прихованого запиту (і `MissingGreenlet`) одразу зрозуміла помилка «ти забув `selectinload`». `lazy="joined"` у моделі небезпечний для колекцій: кожен запит, навіть чужий, мусить пам'ятати про `.unique()`.

**`contains_eager`: колекцію заповнює твій `JOIN`.** Тарас просить картку записника, де видно лише закріплені нотатки, і все одним запитом. `joinedload` тут не допоможе: він додає власний `LEFT OUTER JOIN notes AS notes_1` і бере всі нотатки. Якщо ти вже приєднав `notes` і відфільтрував, `contains_eager` каже: «заповни `notebook.notes` з цих рядків»:

```python
query = (select(Notebook).join(Notebook.notes).where(Note.is_pinned)
         .options(contains_eager(Notebook.notes)))
session.execute(query).unique().scalars().all()
```

```text
--- join + where(Note.is_pinned) + contains_eager: запитів 1
    → [('Робота', ['Звіт', 'План'])]

--- той самий join БЕЗ contains_eager: запитів 2
    SQL: SELECT notebooks.id, notebooks.title FROM notebooks JOIN notes ON notebooks.id = notes.notebook_id WHERE notes.is_pinned = 1
    SQL: SELECT notes.id, notes.title, notes.is_pinned, notes.notebook_id FROM notes WHERE ? = notes.notebook_id ORDER BY notes.id
    → [('Робота', ['Звіт', 'Дзвінок', 'План'])]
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

**Пастка.** Якщо `notes` цього записника вже завантажені в сесії, `contains_eager` їх не перезапише:

```text
спершу повні notes: ['Звіт', 'Дзвінок', 'План']
після contains_eager з фільтром: ['Звіт', 'Дзвінок', 'План']
з populate_existing=True: ['Звіт', 'План']
```

Звідси й `execution_options(populate_existing=True)`. Після нього в сесії залишається «обрізана» колекція: якщо через неї щось змінити, працюєш не з усіма нотатками. Тому `contains_eager` з фільтром — для читання й відповіді API, а не для змін. Django: `prefetch_related(Prefetch("notes", queryset=…filter(is_pinned=True)))` кладе результат в окремий атрибут через `to_attr="pinned"` і основну колекцію не чіпає.

### `contains_eager` з лімітом: «по 2 останні нотатки в кожному записнику» { #eager-limit }

Наступне прохання Тараса: на картці кожного записника показувати дві останні нотатки. Дмитро дописує `.limit(2)` і отримує два записники замість усіх.

`.limit(2)` у головному запиті обрізає **записники**, а не нотатки в кожному. Ліміт «на кожного батька» робить корельований підзапит: для кожного записника він вибирає `id` його двох останніх нотаток, а `contains_eager` кладе саме їх у `notebook.notes` ([`16_eager_limit.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/16_eager_limit.py)). Записники: «Робота» (1 Звіт, 2 Дзвінок, 3 План) і «Дім» (4 Молоко, 5 Хліб, 6 Сир, 7 Ремонт):

```python
subq = (
    select(Note.id)
    .where(Note.notebook_id == Notebook.id)   # зв'язок із зовнішнім записником
    .order_by(Note.id.desc())                 # сортуємо НОТАТКИ
    .limit(2)
    .scalar_subquery()
    .correlate(Notebook)                      # Notebook береться із зовнішнього запиту
)
query = (
    select(Notebook)
    .join(Note, Note.id.in_(subq))
    .options(contains_eager(Notebook.notes))
)
session.execute(query).unique().scalars().all()
```

```text
→ [('Робота', [(2, 'Дзвінок'), (3, 'План')]), ('Дім', [(6, 'Сир'), (7, 'Ремонт')])]
запитів: 1
SQL: SELECT notes.id, notes.title, notes.notebook_id, notebooks.id AS id_1, notebooks.title AS title_1 FROM notebooks JOIN notes ON notes.id IN (SELECT notes.id FROM notes WHERE notes.notebook_id = notebooks.id ORDER BY notes.id DESC LIMIT %(param_1)s::INTEGER) ORDER BY notebooks.id
```

Однаково на SQLite і PostgreSQL. `.correlate(Notebook)` каже: «`notebooks` у підзапиті — це рядок зовнішнього запиту, а не нова таблиця у `FROM`».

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
    Нічого корисного. Підзапит виконується для **одного** зовнішнього записника, і `Notebook.id` у всіх його рядках однаковий. Перевірка з `order_by(Notebook.id.desc())`:

    ```text
    PostgreSQL: → [('Робота', [(1, 'Звіт'), (2, 'Дзвінок')]), ('Дім', [(4, 'Молоко'), (5, 'Хліб')])]
    SQLite:     OperationalError: (sqlite3.OperationalError) no such column: notebooks.id
    ```

    PostgreSQL повернув **перші** нотатки, а не останні: порядок не визначено, і результат збігся випадково. SQLite такий запит взагалі не прийняв. Сортувати треба те, що обмежуєш: `Note.id.desc()` або `Note.created_at.desc()`.

У Django те саме — `Prefetch("notes", queryset=Note.objects.order_by("-id")[:2])`: з Django 4.2 `Prefetch` приймає зріз і сам будує віконну функцію.

**Ланцюжок завантажень.** Тарас хоче бачити ще й теги кожної нотатки. Щоб підвантажити записник, його нотатки і теги кожної нотатки, опції з'єднують через крапку:

```python
select(Notebook).options(joinedload(Notebook.notes).joinedload(Note.tags))
```

```text
Робота [('Звіт', ['терміново']), ('Дзвінок', []), ('План', ['терміново', 'ідея'])]
Дім [('Молоко', []), ('Хліб', ['терміново']), ('Сир', []), ('Ремонт', ['ідея'])]
запитів: 1
```

Django: `prefetch_related("notes__tags")`.

**Не додавай `select_from(Notebook, Note)` «для певності».** Кілька таблиць без умови з'єднання дають декартів добуток, кожен рядок з кожним:

```text
рядків: 14 (2 записники × 7 нотаток — кожен з кожним)
SAWarning: SELECT statement has a cartesian product between FROM element(s) "notebooks" and FROM element "notes".  Apply join condition(s) between each element to resolve.
```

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

**Спершу найпростіше — `json.dumps`.**

```text
TypeError: Object of type Note is not JSON serializable
TypeError: Object of type datetime is not JSON serializable      ← навіть якщо зібрати словник руками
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

class NotebookDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str

class NotebookRelDTO(NotebookDTO):    # + зв'язок
    notes: list[NoteDTO]
```

Без `from_attributes` Pydantic читає лише словник: `model_type — Input should be a valid dictionary or instance of NoteDTO`. З ним:

| Метод | `created_at` стає |
|---|---|
| `dto.model_dump()` | `datetime.datetime(2026, 12, 19, 6, 46, 36)` |
| `dto.model_dump(mode="json")` | `'2026-12-19T06:46:36'` |
| `dto.model_dump_json()` | `"2026-12-19T06:46:36"` у рядку JSON |
| `TypeAdapter(list[NoteDTO]).dump_json(dtos)` | один JSON-масив зі списку DTO |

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
        d3a["created_at → рядок<br>'2026-12-19T06:46:36'"] --> d3b["JSON: {title: Робота,<br>notes: [...]}"]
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

**Вкладені DTO не можуть іти по колу.** `NotebookRelDTO.notes: list[NoteDTO]` — плоский DTO другого боку. Дмитро пробує зробити «повніше»: `notes: list[NoteLoopDTO]`, а в нотатці `notebook: NotebookLoopDTO`. Pydantic упирається у той самий об'єкт:

```text
ValidationError: 6 помилок
recursion_loop ('notes', 0, 'notebook', 'notes', 0) — Recursion error - cyclic reference detected
```

**DTO читає `relationship` — отже, ходить у базу.** `model_validate(nb)` звертається до `nb.notes` так само, як `print(nb.notes)`:

```text
без selectinload, запитів: 3
з selectinload, запитів:   2
після закриття сесії: ValidationError → Error extracting attribute: DetachedInstanceError: Parent instance <Notebook at 0x…> is not bound to a Session; lazy load operation of attribute 'notes' cannot proceed
```

Це той самий N+1 з [попереднього розділу](#loading), лише схований усередині Pydantic. Правило: зв'язки, що є в DTO, завантажуй у тому самому запиті (`selectinload` / `joinedload`), а перетворюй **до** закриття сесії. У FastAPI достатньо `-> list[NotebookRelDTO]`: ендпоінт повертає об'єкти ORM, а FastAPI сам проганяє їх через DTO.

**DTO для рядка з агрегатом.** Тарас хоче ще й статистику: скільки нотаток у записнику і який середній пріоритет. `select(Notebook.title, func.count(...).label("notes_count"), func.avg(...).label("avg_priority"))` повертає не об'єкти, а `Row`. Поля `Row` беруть імена з `label`:

```text
result_orm=[('Робота', 2, 2.5), ('Дім', 1, 1.0)]
тип рядка: Row | поля: ('title', 'notes_count', 'avg_priority')
int_from_float ('avg_priority',) — Input should be a valid integer, got a number with a fractional part | значення: 2.5
поля без label: ('title', 'count', 'avg')
missing ('notes_count',) — Field required
```

`func.avg(...).cast(Integer)` прибирає дріб, але по-різному: `CAST(2.5 AS INTEGER)` дає `2` у SQLite і `3` у PostgreSQL 16 (перевірено обидва). Якщо округлення важливе, пиши `func.round(...)` або тримай `float`.

??? question "Подумай: `result_dto = [...]`, а потім `print(f\"{result_orm=}\")`. Що надрукується?"
    Знову кортежі з бази, а не DTO. Вивід виглядає правдоподібно, тож помилку легко пропустити. Друкуй `result_dto` або одразу JSON: у ньому видно імена полів.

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
    Колонка без поясу зберігає лише «стрілки годинника»: з `05:49` не видно, UTC це чи Київ. Колонка з поясом зберігає момент часу, як Django з `USE_TZ = True`. До того ж `TIMEZONE()` є лише в PostgreSQL, а `func.now()` працює на будь-якій базі.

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

Схема, дані, транзакції і права тепер мають пару «Django ↔ SQLAlchemy». Далі — що обгортає кожен запит: [розділ 12 — Middleware](12_middleware.md).

Документація: [Table Configuration with Declarative](https://docs.sqlalchemy.org/en/20/orm/declarative_tables.html), [Basic Relationship Patterns](https://docs.sqlalchemy.org/en/20/orm/basic_relationships.html), [Cascades: `passive_deletes`](https://docs.sqlalchemy.org/en/20/orm/cascades.html#using-foreign-key-on-delete-cascade-with-orm-relationships), [Alembic: Autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html), [Django: Migrations](https://docs.djangoproject.com/en/5.2/topics/migrations/), [Django: Database transactions](https://docs.djangoproject.com/en/5.2/topics/db/transactions/). Як модель, зв'язки й міграції влаштовані в самому Django — у Django-книзі: [Django ORM](https://nikoriak.dev/notes_chat_app/03_database_and_orm/django_orm_full/), [Міграції Django](https://nikoriak.dev/notes_chat_app/03_database_and_orm/django_migrations_full/).

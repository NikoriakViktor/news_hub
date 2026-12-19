# 11+. Увесь проєкт: Django ORM і SQLAlchemy

> Нотатки · частина 2, після кроків бази. Код: [`examples/orm_compare`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare) — [`django_side/hello_app/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/django_side/hello_app/models.py), [`sqlalchemy_side/notes_app/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/notes_app/tables.py), [`five_django.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/django_side/five_django.py), [`five_sqlalchemy.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/orm_compare/sqlalchemy_side/five_sqlalchemy.py), [`expected_output/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/orm_compare/expected_output).
> Інфографіка з усіма таблицями і журналами SQL, які можна гортати: [Django ORM і SQLAlchemy](orm_compare.html).

> **Що ти винесеш з цього розділу.** Ти перенесеш на SQLAlchemy не одну таблицю, а **весь** Django-проєкт нотаток: записники, теги, зв'язок «багато до багатьох», нагадування, списки справ і покупок. Ти пройдеш його за п'ятьма підмовами SQL — DDL, DML, DQL, TCL, DCL — і для кожної побачиш, який SQL реально пішов у PostgreSQL від Django і від SQLAlchemy. Ти розберешся, що таке `Mapped`, `mapped_column()` і `relationship()`, чим Alembic відрізняється від міграцій Django, і де SQLAlchemy не допоможе зовсім.

## Де ми зараз { #where-we-are }

За розділи [8](08_raw_sql.md)–[11](11_migrations.md) таблиця `notes` пройшла шлях від SQL руками до ORM-класу і міграцій Alembic. Але це **одна** таблиця з трьома-чотирма колонками. У Django-проєкті нотаток, з якого Марта прийшла, їх дванадцять.

## Історія: «У мене в Django не одна таблиця» { #story }

Марта відкриває `models.py` свого Django-проєкту:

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

Марта перелічує, що їй невідомо:

1. **Зв'язки.** У Django `ForeignKey` і `ManyToManyField` — один рядок. Як це в SQLAlchemy, і хто створить таблицю-зв'язку для тегів?
2. **Користувачі.** У Django є готовий `User`. А тут?
3. **Каскади.** Видалила нотатку — зникли нагадування. Хто це робить: Django чи база?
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

### `ForeignKey` — для бази, `relationship` — для Python { #fk-vs-relationship }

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

### Типи: що реально виходить у PostgreSQL { #types }

Та сама «модель товару» на обох ORM, DDL — з генерації під PostgreSQL:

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

??? question "Подумай: Марта переносить дані з Django-бази в нову. Які два рядки таблиці можуть тихо зіпсувати їй дані?"
    `datetime` і `dict`. Django зберігає час **з** часовим поясом, а SQLAlchemy за замовчуванням — **без** нього, тож `09:00+02:00` може перетворитись на `09:00` невідомо де. А `JSON` замість `jsonb` не має індексів і операторів пошуку, до яких звикли в Django.

    Тому в нашому `Base` стоїть:

    ```python
    class Base(DeclarativeBase):
        # Час — з часовим поясом, як у Django з USE_TZ = True
        type_annotation_map = {datetime: DateTime(timezone=True)}
    ```

    А для `jsonb` беруть `sqlalchemy.dialects.postgresql.JSONB`.

### Старий і новий синтаксис — не одне й те саме { #old-new }

В інтернеті багато коду в стилі SQLAlchemy 1.x. Він працює, але дає інший DDL:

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

`Column(...)` за замовчуванням дозволяє `NULL`, а `Mapped[str]` — ні. Переписуєш старий код на новий стиль — звір `nullable` для кожної колонки.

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

Тарас просить термін виконання нотатки. Марта додає `due_date` в обидва класи — `models.DateField(null=True, blank=True)` і `Mapped[date | None]`:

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

Марта генерує міграцію в потязі, без доступу до бази.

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
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px;
    class DJa,ALa,ALd step;
    class DJc,ALc decision;
    class DJb warning;
    class DJd,ALe success;
    class ALf error;
```

### Перейменування: де губляться дані { #rename }

Тарас просить перейменувати `Notebook.description` на `about`. Марта змінює ім'я атрибута в обох класах:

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
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px;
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
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px;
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

## Перевір себе { #questions }

??? question "Що робить `Mapped`, що — `mapped_column()`, а що — `relationship()`?"
    `Mapped[...]` — тип атрибута в Python і чи можна `NULL`. `mapped_column()` — як він лежить у таблиці: тип SQL, ключі, унікальність, значення за замовчуванням. `relationship()` — зв'язок між об'єктами Python; колонки він не створює.

??? question "Чому в Django-базі немає `ON DELETE CASCADE`, хоча в моделі `on_delete=models.CASCADE`?"
    Django виконує каскад у Python: сам шле `DELETE` у залежні таблиці. База про це не знає.

??? question "Чим відрізняються `alembic revision --autogenerate` і `makemigrations` за джерелом порівняння?"
    `makemigrations` порівнює класи зі станом, відтвореним з файлів міграцій, і працює без бази. Autogenerate порівнює класи з живою базою, і без неї не працює.

??? question "Чому `name = Column(String(100))` і `name: Mapped[str] = mapped_column(String(100))` дають різні таблиці?"
    `Column(...)` за замовчуванням допускає `NULL`, а `Mapped[str]` — ні (`NOT NULL`). Для `NULL` у новому стилі пишуть `Mapped[str | None]`.

??? question "Чим `transaction.atomic()` відрізняється від сесії SQLAlchemy?"
    Django за замовчуванням фіксує кожен запит сам; `atomic()` об'єднує кілька в одну транзакцію. Сесія SQLAlchemy завжди всередині транзакції, і нічого не потрапить у базу без `commit()`.

??? question "Як дати аналітику лише читання, якщо ти працюєш через ORM?"
    ORM цього не вміє: `GRANT SELECT ON … TO …` сирим SQL — найкраще в міграції (`op.execute` / `RunSQL`), щоб кожна база отримала однакові права.

## Що далі { #next }

Схема, дані, транзакції і права тепер мають пару «Django ↔ SQLAlchemy». Далі — що обгортає кожен запит: [розділ 12 — Middleware](12_middleware.md).

Документація: [Table Configuration with Declarative](https://docs.sqlalchemy.org/en/20/orm/declarative_tables.html), [Basic Relationship Patterns](https://docs.sqlalchemy.org/en/20/orm/basic_relationships.html), [Cascades: `passive_deletes`](https://docs.sqlalchemy.org/en/20/orm/cascades.html#using-foreign-key-on-delete-cascade-with-orm-relationships), [Alembic: Autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html), [Django: Migrations](https://docs.djangoproject.com/en/5.2/topics/migrations/), [Django: Database transactions](https://docs.djangoproject.com/en/5.2/topics/db/transactions/). Як модель, зв'язки й міграції влаштовані в самому Django — у Django-книзі: [Django ORM](https://nikoriakviktor.github.io/notes_chat_app/03_database_and_orm/django_orm_full/), [Міграції Django](https://nikoriakviktor.github.io/notes_chat_app/03_database_and_orm/django_migrations_full/).

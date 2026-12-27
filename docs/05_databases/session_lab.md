---
title: "SQLAlchemy Session: flush, commit і rollback на практиці"
description: "Як працює Session у SQLAlchemy 2: коли об'єкт отримує id, чим flush відрізняється від commit, що робить rollback, Mapped, mapped_column і relationship."
---

# SQLAlchemy Session: flush, commit і rollback на практиці

**Коротко.** `flush()` надсилає `INSERT` у базу, і об'єкт отримує `id`, але запис ще можна скасувати. Остаточним його робить `commit()`, а `rollback()` повертає все назад. Тому наявний `id` ще не означає, що дані збережено: інший запит побачить їх лише після `commit()`.

Дмитро показує Тарасові журнал імпорту. Першій новині база дала номер 1. Друга прийшла з тим самим URL. Після помилки Тарас відкрив стрічку й побачив порожній список.

— Якби перша вставка взагалі не відбулася, звідки взявся номер?

— А якби номер доводив, що запис збережений, чому його не бачить наступний запит?

[Відкрий інтерактивну схему](../interactive/session_lab.html){ target=_blank }. Спочатку обери «Зберегти». Перед кожним кроком виріши, чи мусить Python звернутися до бази. Потім повтори дослід із кнопкою «Повторити URL». На якому кроці розійшлися результати?

## Хто за що відповідає

Редакція має багато новин. Кожну новину публікує одна редакція. Спробуй записати це правило в SQL, перш ніж обирати класи Python.

```sql
CREATE TABLE sources (
    id INTEGER PRIMARY KEY,
    name VARCHAR NOT NULL
);
CREATE TABLE stories (
    id INTEGER PRIMARY KEY,
    url VARCHAR(500) NOT NULL,
    title VARCHAR NOT NULL,
    summary VARCHAR,
    source_id INTEGER NOT NULL REFERENCES sources(id),
    UNIQUE (url)
);
```

Де зберігати список новин редакції? Подивись на стовпці. Кожен рядок `stories` зберігає один ключ `source_id`. Щоб отримати список, достатньо знайти всі рядки з цим ключем. Тепер спроєктуй той самий зв’язок на Python.

```python
from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

class Base(DeclarativeBase):
    pass

class Source(Base):
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    stories: Mapped[list["Story"]] = relationship(back_populates="source", lazy="raise")

class Story(Base):
    __tablename__ = "stories"
    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(500), unique=True)
    title: Mapped[str]
    summary: Mapped[str | None]
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    source: Mapped[Source] = relationship(back_populates="stories", lazy="raise")
```

| Вираз | Яке рішення він задає | Що перевірити |
|---|---|---|
| `DeclarativeBase` | Спільна основа для опису моделей | `Base.metadata.tables.keys()` містить назви двох таблиць |
| `Mapped[str]` | ORM відображає атрибут, тип значення на екземплярі — `str` | Для `title` ORM виведе тип стовпця й `NOT NULL` |
| `Mapped[Optional[str]]` | Запис через Optional еквівалентний об’єднанню з None. У цій моделі значення можна пропустити | `Story.__table__.c.summary.nullable` дає `True`. Явне `nullable=` може змінити правило бази |
| `mapped_column(...)` | Деталі стовпця, зокрема ключ, SQL-тип, унікальність | Перевір `Story.__table__.c.url.unique` |
| `ForeignKey("sources.id")` | Ціль посилання на рівні схеми | Спробуй відсутній `source_id`. У лабораторії для SQLite ввімкнено перевірку зовнішніх ключів |
| `relationship(...)` | Перехід між об’єктами | `source.stories` дає колекцію, `story.source` — один об’єкт. `back_populates` поєднує ці два боки |

**Чому `Story.title` і `story.title` поводяться по-різному?** Уяви звичайний дескриптор Python. На класі ORM дає інструмент для побудови SQL-виразу, на завантаженому об’єкті — значення конкретного рядка. Присвоєння атрибута ORM також може відстежити.

```python
from sqlalchemy import select

story = Story(url="/river", title="Рівень води", source_id=1)
print(story.title == "Рівень води")  # True
condition = Story.title == "Рівень води"
print(select(Story.id).where(condition))  # текст SELECT, без виконання
```

Не плутай типізацію ORM з перевіркою вхідного JSON. У News Hub Pydantic перевіряє запит, `NewsRow` описує зберігання, а база контролює `UNIQUE` навіть тоді, коли двоє клієнтів одночасно надіслали однаковий URL.

## Чому потрібні і Engine, і Session

— Якщо двоє редакторів працюють із тією самою базою, що вони можуть ділити?

— Адресу бази, налаштування драйвера й пул з’єднань. А що станеться, якщо один натисне «скасувати» в спільній транзакції?

| Об’єкт | Відповідальність у цьому прикладі |
|---|---|
| `AsyncEngine` | Знає діалект і драйвер, керує пулом. Створення рушія саме по собі ще не виконує SQL |
| `AsyncConnection` | Дає доступ до конкретного з’єднання. Виконує SQL у межах його транзакції |
| `async_sessionmaker` | Фабрика з однаковими налаштуваннями для нових сесій |
| `AsyncSession` | Стежить за об’єктами й змінами, за потреби бере з’єднання. Одна сесія може послідовно провести кілька транзакцій |
| Транзакція | Визначає, які зміни фіксуємо або скасовуємо разом |

У конкурентних задачах використовуй окрему `AsyncSession` на кожну задачу. Якщо дві вставки мають бути атомарними, виконай їх послідовно в одній транзакції. Дві незалежні сесії автоматично такої гарантії не дають.

## Запусти дослід

У корені репозиторію в активному віртуальному середовищі виконай

```bash
python -m pip install "sqlalchemy[asyncio]>=2.0.13,<2.2" aiosqlite
python examples/databases/session_lab.py
```

[Повний код із перевірками](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/session_lab.py) для кожного сценарію створює окремий тимчасовий файл SQLite. Редакція вже збережена. У журналі відстежуємо першу новину. Подія `before_cursor_execute` показує спробу виконати команду, тому в журналі видно і невдалий `INSERT`.

| Дія | Стан першої новини | Що побачиш |
|---|---|---|
| `Story(...)` | `transient` | Є звичайний екземпляр без сеансової ідентичності |
| `session.add(story)` | `pending` | Вставку заплановано, SQL ще немає |
| `await session.flush()` | `persistent` | Виконано `INSERT`, доступний `story.id` |
| `await session.get(Story, story.id)` | `persistent` | Той самий екземпляр без нового SELECT, бо він є в identity map і не прострочений |
| `await session.commit()` | `persistent` | Транзакцію зафіксовано. Тут `expire_on_commit=False` |
| Вихід із сесії після commit | `detached` | Перша новина поза сесією. Повторне читання в іншій сесії дає інший Python-об’єкт |

**Зміни прогноз.** Заміни `get` на `await session.scalar(select(Story).where(Story.id == story.id))`. Чи повернеться той самий об’єкт? Чи з’явиться SQL? Це два різні запитання.

??? success "Перевір відповідь"
    Звичайний ORM-запит виконає `SELECT`. За отриманим ключем сесія знайде вже наявний екземпляр. Для досліду заміни також перевірку `assert not statements` на `assert statements[-1].startswith("SELECT")`. Identity map зберігає відповідність ключа й об’єкта, а не результати довільних запитів.

### Де зникає перша новина

У сценарії «Скасувати» після `flush` викликаємо `rollback`. У сценарії «Повторити URL» другий `flush` порушує `UNIQUE`. SQLAlchemy відкочує транзакцію бази, а сесію після помилки потрібно явно відновити через `await session.rollback()` або вийти з транзакційного контексту з винятком.

В обох випадках **нова** перша новина повертається в стан `transient`. Число в `story.id` може залишитися. З об’єктом, який уже існував у базі до цієї транзакції, відкат працює інакше. Завантажені дані такого об’єкта зазвичай стають простроченими навіть з `expire_on_commit=False`. В async-коді перечитай їх явно через `await session.refresh(obj)`, поки об’єкт належить сесії.

### Чому останній крок показує два SELECT

```python
stmt = select(Source).options(selectinload(Source.stories))
source = (await reader.scalars(stmt)).one()
print(len(source.stories))
```

Перший запит читає редакцію. Другий вибирає новини для її ключа. Прибери `options(...)`. Що станеться на `len`? У моделі стоїть `lazy="raise"`, тому доступ до незавантаженої колекції дасть помилку. Так можна знайти місце, де коду бракує явного завантаження. Далі розбери [N+1 і стратегії завантаження](sqlalchemy_async.md#n-plus-one).

## Перенеси дослід у FastAPI

У [кроці 3 News Hub](../tutorials/03_sqlalchemy_alembic/session_per_request.md#scope) репозиторій викликає `flush`, щоб отримати ключ. Залежність `get_db` вирішує долю транзакції після `yield`. `Depends(get_db, scope="function")` дає завершити цю залежність до надсилання відповіді. Так помилка фіксації не застане клієнта з уже отриманим `201`.

Що зміниться, якщо репозиторій сам зробить `commit` після першої вставки? Друга операція почне іншу транзакцію. Її відкат уже не скасує першу. Якщо потрібно пропустити один дублікат у пакеті й зберегти решту, розглянь [SAVEPOINT](transactions_and_uow.md#savepoint).

## Наступна зміна — нове поле в наявній базі

Дмитро додав `summary: Mapped[str | None]`. Нова тестова база працює. Чому вчорашня копія падає на `SELECT`?

Відтвори [міграцію з одним наявним рядком](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/story_migration.py) у пам’яті SQLite.

```bash
python -m pip install alembic
python examples/databases/story_migration.py
```

```text
add_column stories summary
(1, 'Рівень води', None)
```

Перший рядок показує різницю між метаданими й таблицею після повторного `create_all`. Другий — дані після `op.add_column`. Скрипт використовує операції Alembic напряму й перевіряє, що різниць більше немає. Він не створює файл ревізії та не змінює базу News Hub.

**Як повторити це з історією ревізій у власному навчальному проєкті**

1. Запусти стару версію моделі без `summary` і створи таблиці. Збережи рядок. Для цього досліду використай окремий постійний тестовий файл, бо практикум щоразу видаляє свій.
2. Поверни поле в модель. `Base.metadata` тепер знає про нього, але `create_all` не допише стовпець у наявну таблицю.
3. У проєкті з налаштованим Alembic перевір, що `target_metadata` вказує на метадані з імпортованою моделлю й підключення веде до цієї копії. Створи ревізію `alembic revision --autogenerate -m "add story summary"`.
4. Переглянь `upgrade()` і `downgrade()`. Очікуєш додавання одного nullable-стовпця. Якщо бачиш видалення інших таблиць, зупинись і перевір метадані та адресу бази.
5. На тестовій копії виконай `alembic upgrade head`. Перевір, що давній рядок зберігся і `summary IS NULL`. Що доведеться зробити перед вимогою `NOT NULL`? [Розбір міграції з даними](migrations.md#data-migration).

Далі — [SQLAlchemy async, Core та ORM](sqlalchemy_async.md).

Першоджерела — [опис стовпців](https://docs.sqlalchemy.org/en/20/orm/declarative_tables.html), [стани об’єктів](https://docs.sqlalchemy.org/en/20/orm/session_state_management.html), [правила AsyncSession](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html) і [можливості autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html).

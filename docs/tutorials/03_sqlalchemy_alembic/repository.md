---
title: "FastAPI repository: SQL в одному класі та upsert"
description: "Репозиторій у проєкті FastAPI: увесь SQL в одному класі, ендпоінти майже без змін, захист від SQL-ін'єкції та INSERT ON CONFLICT DO NOTHING проти дублів."
---

# FastAPI repository: SQL в одному класі та upsert

**Коротко.** Репозиторій – це клас, у якому лежить увесь SQL, а ендпоінти лише викликають його методи. Тому сховище у пам'яті можна замінити базою, майже не чіпаючи API. Дублікати нехай відсіває сама база: `INSERT … ON CONFLICT DO NOTHING` пропускає запис, який уже є.

> Крок 3 · розділ 2 з 6. Код: [`news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/repository.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py).
> Теорія: [Частина V. Бази даних → патерн Repository](../../05_databases/README.md).

> **Що ти винесеш з цього розділу.** Ти заміниш словник `NewsStore` на клас `NewsRepository`, який говорить з базою, і майже не зачепиш ендпоінтів. Ти побачиш, який SQL будує SQLAlchemy з Python-виразів, чому значення з запиту ніколи не стають частиною тексту SQL, і як база сама відсіює дублікати одним оператором. А ще з'ясуєш, чому `id` новин іде з дірками і чому це нормально.

## Задача { #task }

У кроці 2 ендпоінти працювали зі сховищем через методи `add_many`, `find`, `count`, `stats`, `clear`. Вони не знали, що всередині словник. Ось як виглядав, наприклад, список новин:

```python
return store.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
```

Тепер усередині має бути база. Можна було б написати SQL прямо в кожному ендпоінті. Але тоді SQL розповзеться по всьому `api.py`, і заміна бази (або навіть зміна однієї таблиці) зачепить десяток функцій.

Треба інакше: замінити реалізацію, **не переписуючи ендпоінтів**, і тримати весь SQL в одному місці.

## Ідея: архіваріус за віконцем { #idea }

У редакції з [огляду кроку](index.md#idea) журналісти не ходять між полицями архіву самі. Вони підходять до **віконця архіваріуса** і кажуть: «дай п'ять новин українською», «заведи ці картки», «скільки карток у кожній рубриці?». Як архів розкладено всередині, журналіст не знає. І не має знати.

??? question "Подумай: архів переїхав в іншу будівлю і полиці переставили. Що має змінитися в роботі журналістів?"
    Нічого. Змінюється лише робота архіваріуса. Журналісти й далі просять те саме тими самими словами.

    Це і є **патерн Repository (репозиторій)**. Ендпоінти — журналісти. Репозиторій — архіваріус: клас, методи якого — це все, що ендпоінтам треба від даних. Як саме дані дістаються (словник, SQLite, PostgreSQL), знає лише він.

У кроці 2 ми вже мали «віконце»: методи `NewsStore`. Саме тому заміна буде дешевою. Ми лишаємо віконце тим самим і міняємо архіваріуса.

## Зміна 1: той самий контракт, інша реалізація { #contract }

**Контракт** класу — це набір його методів з їхніми параметрами й результатами. `NewsRepository` має **ті самі методи, що `NewsStore`**: `add_many`, `find`, `count`, `stats`, `clear`. Плюс кілька нових для окремої новини.

`repository.py` має два класи:

- `BaseRepository` — загальний CRUD для будь-якої таблиці: знайти за `id`, додати, видалити, порахувати;
- `NewsRepository` — додає методи саме новин.

```python title="news_hub/repository.py (фрагмент)"
ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    model: type[ModelT]

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, obj_id: int) -> ModelT | None:
        return await self._session.get(self.model, obj_id)

    async def add(self, obj: ModelT) -> ModelT:
        self._session.add(obj)
        await self._session.flush()      # INSERT зараз, щоб отримати id і помилки обмежень; COMMIT — у get_db
        return obj

    async def delete(self, obj: ModelT) -> None: ...
    async def count(self) -> int:
        return (await self._session.execute(select(func.count()).select_from(self.model))).scalar_one()


class NewsRepository(BaseRepository[NewsRow]):
    model = NewsRow

    async def find(self, *, skip: int = 0, limit: int = 50, category: str = "", source: str = "",
                   lang: str = "") -> list[NewsRow]:
        stmt = select(NewsRow).order_by(NewsRow.id).offset(skip).limit(limit)
        if category:
            stmt = stmt.where(NewsRow.category == category)
        if source:
            stmt = stmt.where(NewsRow.source == source)
        if lang:
            stmt = stmt.where(NewsRow.lang == lang)
        return list((await self._session.scalars(stmt)).all())

    async def stats(self) -> dict[str, dict[str, int]]:
        result: dict[str, dict[str, int]] = {}
        for field in ("category", "lang", "source"):
            column = getattr(NewsRow, field)
            rows = await self._session.execute(
                select(column, func.count()).group_by(column).order_by(func.count().desc(), column))
            result[field] = {value: count for value, count in rows}
        return result
```

Розберемо головне:

1. `ModelT = TypeVar("ModelT", bound=Base)` і `Generic[ModelT]` — `BaseRepository` написано один раз для **будь-якої** таблиці. `BaseRepository[NewsRow]` означає «той самий код, але для `NewsRow`». mypy тоді знає, що `get` повертає `NewsRow | None`.
2. `__init__(self, session)` — репозиторій отримує **сесію** ззовні й сам її не створює. Звідки вона береться — [розділ 3](session_per_request.md).
3. `get` — `session.get(model, id)`: знайти рядок за первинним ключем.
4. `add` — додати об'єкт і одразу `flush()`, тобто відправити `INSERT` у базу в межах відкритої транзакції. Чому одразу — в [розділі 3](session_per_request.md#flush).
5. `find` — будує запит частинами: спершу `SELECT … ORDER BY id OFFSET … LIMIT …`, потім додає `WHERE` лише для тих фільтрів, які передали. `scalars(stmt)` повертає об'єкти `NewsRow`, а не кортежі.
6. `stats` — для кожного з трьох полів один запит з `GROUP BY` і `count()`.

??? question "Подумай: `NewsStore` створювався один раз у `lifespan` і жив, поки працює сервер. Чи можна так само створити `NewsRepository` один раз на весь сервер?"
    Ні. Репозиторій тримає **сесію**, а сесія — це робоче місце одного запиту, з однією транзакцією. Один репозиторій на весь сервер означав би одну транзакцію на всіх клієнтів одразу. Тому репозиторій створюється **на кожен запит** із сесією цього запиту.

Повне порівняння старого й нового сховища:

| `NewsStore` (крок 2) | `NewsRepository` (крок 3) |
|---|---|
| створюється раз у `lifespan`, живе весь час роботи сервера | створюється **на кожен запит** із сесією цього запиту |
| методи звичайні (`def`) | методи `async def`: чекають базу через `await` |
| `find` — list comprehension по словнику | `find` — `SELECT … WHERE … ORDER BY id LIMIT … OFFSET …` |
| `stats` — `Counter` у Python | `stats` — `GROUP BY` у базі |
| повертає `NewsItem` | повертає `NewsRow`; у JSON перетворює `NewsOut` |

??? question "Подумай: з цієї таблиці, що саме доведеться змінити в ендпоінті `list_news`?"
    Три речі: тип залежності (репозиторій замість сховища), `await` перед викликом (методи тепер `async`) і модель відповіді (`NewsOut` замість `NewsItem`, бо повертаємо `NewsRow`). Сам виклик `find(...)` з тими самими аргументами лишається.

Ендпоінт справді змінився лише в цих трьох місцях:

```diff title="news_hub/api.py: крок 2 → крок 3"
-StoreDep = Annotated[NewsStore, Depends(get_store)]
+SessionDep = Annotated[AsyncSession, Depends(get_db, scope="function")]
+
+def get_repo(session: SessionDep) -> NewsRepository:
+    return NewsRepository(session)
+
+RepoDep = Annotated[NewsRepository, Depends(get_repo)]

-@app.get("/api/news", response_model=list[NewsItem], ...)
-async def list_news(store: StoreDep, ...) -> list[NewsItem]:
-    return store.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
+@app.get("/api/news", response_model=list[NewsOut], ...)
+async def list_news(repo: RepoDep, ...) -> list[NewsRow]:
+    return await repo.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
```

Залежності стали ланцюжком: `RepoDep` → `get_repo` → `SessionDep` → `get_db`. Ендпоінт просить репозиторій. Репозиторій просить сесію. Сесію відкриває `get_db` ([розділ 3](session_per_request.md)). FastAPI сам розплутує цей ланцюжок на кожен запит. Саме заради такої заміни в кроці 2 сховище й отримували через `Depends`, а не глобальною змінною.

## Результат: який SQL будує SQLAlchemy { #sql }

`select(NewsRow).where(...)` — це ще не SQL, а **опис запиту** Python-об'єктами. SQL з нього SQLAlchemy будує в останню мить, під конкретну базу. Ми можемо попросити показати цей SQL без бази:

```python
from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql

from news_hub.tables import NewsRow

pg = postgresql.dialect()

find = select(NewsRow).where(NewsRow.lang == "uk").order_by(NewsRow.id).offset(0).limit(5)
print(find.compile(dialect=pg), "\n")

stats = select(NewsRow.lang, func.count()).group_by(NewsRow.lang).order_by(func.count().desc(), NewsRow.lang)
print(stats.compile(dialect=pg), "\n")

add_many = (postgresql.insert(NewsRow)
            .values(url="https://www.rbc.ua/ukr/news/x.html", title="Заголовок новини", source="rbc.ua",
                    lang="uk", category="Новини", published_time=None)
            .on_conflict_do_nothing(index_elements=["url"]).returning(NewsRow.id))
print(add_many.compile(dialect=pg))
```

??? question "Подумай: ми написали `NewsRow.lang == "uk"`. Чи з'явиться рядок `'uk'` у тексті SQL?"
    Ні:

    ```text
    SELECT news.id, news.url, news.title, news.source, news.lang, news.category, news.published_time, news.scraped_at
    FROM news
    WHERE news.lang = %(lang_1)s::VARCHAR ORDER BY news.id
     LIMIT %(param_1)s::INTEGER OFFSET %(param_2)s::INTEGER

    SELECT news.lang, count(*) AS count_1
    FROM news GROUP BY news.lang ORDER BY count(*) DESC, news.lang

    INSERT INTO news (url, title, source, lang, category, published_time) VALUES (%(url)s::VARCHAR, %(title)s::VARCHAR, %(source)s::VARCHAR, %(lang)s::VARCHAR, %(category)s::VARCHAR, %(published_time)s::TIME WITHOUT TIME ZONE) ON CONFLICT (url) DO NOTHING RETURNING news.id
    ```

    Замість `'uk'` стоїть `%(lang_1)s` — місце для **параметра**. Значення йде до бази окремо від тексту SQL.

Що видно в цьому SQL:

- `%(lang_1)s`, `%(param_1)s` — **параметри**: значення йдуть до бази окремо від тексту SQL. Через фільтр `?lang=` чи `?category=` SQL-ін'єкцію не зробиш — рядок користувача ніколи не стає частиною запиту. (**SQL-ін'єкція** — атака, коли зловмисник підсовує в поле запиту шматок SQL, і база його виконує.)
- `stats` рахує в базі (`GROUP BY`), а не тягне всі рядки в Python. До Python доходить лише кілька рядків з підсумками.
- `ORDER BY news.id` — без нього база може віддавати рядки в будь-якому порядку, і `skip`/`limit` «гуляли б» між запитами: та сама новина могла б потрапити на дві сторінки, а інша — на жодну.

??? question "Подумай: навіщо `ORDER BY` у `find`, якщо новини й так лежать у таблиці в порядку додавання?"
    Бо «лежать у порядку додавання» — це не обіцянка бази. SQL гарантує порядок лише тоді, коли його попросили через `ORDER BY`. Без нього база вільна віддати рядки в тому порядку, у якому їй зручно, а для пагінації (`OFFSET`/`LIMIT`) це означає непередбачувані сторінки.

## Зміна 2: `add_many` — дублікати відсіює база { #add-many }

Збір новин приносить 168 новин. Частина з них може вже бути в базі з минулого збору. У кроці 2 `NewsStore.add_many` перевіряв кожен `url` у словнику. Як це зробити з базою?

??? question "Подумай: найпростіше — для кожної новини зробити `SELECT` «чи є такий url?» і, якщо немає, `INSERT`. Що з цим не так?"
    Дві проблеми.

    1. **Швидкість.** Це 168 `SELECT` і до 168 `INSERT` — сотні поїздок до бази на один збір.
    2. **Правильність.** Між `SELECT` і `INSERT` інший збір може встигнути вставити той самий `url`. Тоді другий упаде на `UNIQUE`. Ця гонка розібрана в [контрольній точці](checkpoint.md#find-bug-race), із запуском.

    Краще віддати рішення базі **одним оператором**.

Ось як це зроблено:

```python title="news_hub/repository.py (фрагмент)"
def news_values(item: NewsItem) -> dict[str, Any]:
    """Перевірений NewsItem → значення стовпців таблиці."""
    return {"url": str(item.url), "title": item.title, "source": item.source, "lang": item.lang,
            "category": item.category, "published_time": item.published_time}


async def add_many(self, items: Iterable[NewsItem]) -> int:
    """INSERT … ON CONFLICT (url) DO NOTHING: дублікати відсіює база; повертає, скільки додано."""
    rows = [news_values(item) for item in items]
    if not rows:
        return 0
    dialect = self._session.get_bind().dialect.name
    stmt = (postgresql.insert(NewsRow) if dialect == "postgresql" else sqlite.insert(NewsRow)) \
        .values(rows).on_conflict_do_nothing(index_elements=["url"]).returning(NewsRow.id)
    return len((await self._session.execute(stmt)).all())
```

Рядок за рядком:

1. `news_values(item)` — перекладає перевірений `NewsItem` у словник стовпців таблиці. `url` з `HttpUrl` стає звичайним рядком.
2. `if not rows: return 0` — порожній `INSERT` база не прийме, тому порожній список обробляємо окремо.
3. `dialect = ...dialect.name` — дізнаємося, з якою базою говорить сесія: `"postgresql"` чи `"sqlite"`.
4. `.values(rows)` — **один `INSERT` на весь збір**, а не 168 окремих.
5. `.on_conflict_do_nothing(index_elements=["url"])` — **`ON CONFLICT (url) DO NOTHING`**: рядок, чий `url` уже є, база мовчки пропускає. Перевіряє `UNIQUE` сама база, атомарно, тобто без проміжку, у який хтось міг би втрутитися.
6. `.returning(NewsRow.id)` — **`RETURNING news.id`** повертає `id` лише вставлених рядків. Тож `len(...)` — «скільки справді нових». Це `news_saved` у звіті `POST /api/scrape`.

??? question "Подумай: навіщо вибирати між `postgresql.insert` і `sqlite.insert`? Хіба не можна взяти звичайний `insert`?"
    `ON CONFLICT` — розширення SQL, а не частина стандарту. Воно є і в PostgreSQL, і в SQLite, але SQLAlchemy будує його через модуль діалекту: метод `on_conflict_do_nothing` є лише в `postgresql.insert` і `sqlite.insert`. Тому `add_many` вибирає потрібний за діалектом сесії.

### Покроково: повторний збір і дірки в `id` { #id-gaps }

Тепер найцікавіше. Той самий знімок збираємо вдруге. Усі 168 `url` уже є. Нових рядків не буде. Але що станеться з лічильником `id`?

Річ у тім, що PostgreSQL для кожного рядка бере наступне значення лічильника `id` (`nextval`) **до** перевірки `UNIQUE`. Якщо рядок потім пропущено, номер уже витрачено:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["перший збір: 168 новин"]
        direction LR
        a0["id 1 … 168<br>вставлено 168"] ~~~ a1["лічильник id = 168"]
    end
    subgraph S1 ["другий збір, рядок 1: url уже є"]
        direction LR
        b0["nextval → 169"] --> b1{"url у news?"} -- так --> b2["DO NOTHING<br>id 169 пропав"]
    end
    subgraph S2 ["рядки 2–168: те саме"]
        direction LR
        c0["nextval → 170 … 336"] --> c1["усі url є<br>вставлено 0"]
    end
    subgraph S3 ["POST /api/news: новий url"]
        direction LR
        d0["nextval → 337"] --> d1{"url у news?"} -- ні --> d2["INSERT<br>id = 337"]
    end
    S0 --> S1 --> S2 --> S3

    class a0,a1 step
    class b0,c0,d0 warning
    class b1,d1 decision
    class b2,c1 error
    class d2 success
```

Перевіримо на справжньому сервері з PostgreSQL 16. Таблиця порожня (`alembic upgrade head` на новій базі). Двічі збираємо знімок і додаємо одну нову новину:

```python
import httpx

api = httpx.Client(base_url="http://127.0.0.1:8000")
for attempt in (1, 2):
    report = api.post("/api/scrape", json={"source": "snapshot"}).json()
    print(f"збір {attempt}:", {key: report[key] for key in ("news_found", "news_saved", "news_total")})

created = api.post("/api/news", json={"title": "Гривня зміцнилася до долара на міжбанку",
                                      "url": "https://www.rbc.ua/ukr/news/hryvnia-777.html"}).json()
print("нова новина: id =", created["id"])
```

??? question "Подумай: у базі 168 новин, і нова — 169-та за рахунком. Який `id` вона отримає на PostgreSQL?"
    ```text
    збір 1: {'news_found': 168, 'news_saved': 168, 'news_total': 168}
    збір 2: {'news_found': 168, 'news_saved': 0, 'news_total': 168}
    нова новина: id = 337
    ```

    337, а не 169. Другий збір нічого не вставив, але «з'їв» 168 номерів: 169 … 336.

??? question "Подумай: а на SQLite, з тим самим кодом?"
    Той самий код на SQLite (без `DATABASE_URL`):

    ```text
    збір 1: {'news_found': 168, 'news_saved': 168, 'news_total': 168}
    збір 2: {'news_found': 168, 'news_saved': 0, 'news_total': 168}
    нова новина: id = 169
    ```

    У SQLite `INTEGER PRIMARY KEY` бере найбільший `id` + 1, і пропущені рядки номерів не забирають. Одна програма — різні `id` на різних базах.

Дірки в `id` — нормальні: **`id` — ідентифікатор, а не лічильник новин**. Він обіцяє лише одне: два рядки не матимуть однакового `id`. Скільки новин — питай `count(*)` (`/api/news/count`), а не найбільший `id`.

## Пастка: «у нас 337 новин» { #pitfall }

Колега будує на фронтенді лічильник «усього новин» як `id` останньої новини у списку.

??? question "Подумай: що він покаже після двох зборів знімка й однієї доданої новини на PostgreSQL?"
    337 замість 169: останній `id` — 337, як у запуску вище. На SQLite той самий фронтенд показав би 169, і помилка ховалася б до переїзду на PostgreSQL.

    **Правило:** кількість — це `count(*)` (`GET /api/news/count`). `id` лише ідентифікує рядок.

## Підсумок і правило { #rule }

1. Репозиторій — єдине місце з SQL. Ендпоінти викликають його методи й не знають, яка база під ними.
2. `NewsRepository` має той самий контракт, що `NewsStore`, тому ендпоінти змінилися на три слова: тип залежності, `await`, модель відповіді.
3. SQLAlchemy передає значення окремо від тексту SQL, тож рядок користувача не стає частиною запиту.
4. Дублікати відсіює база одним `INSERT … ON CONFLICT DO NOTHING`. `id` при цьому можуть «перескакувати», і це нормально.

!!! tip "Правило"
    Увесь SQL — у репозиторії, ендпоінт лише викликає його методи. Коли правило даних може перевірити база (`UNIQUE`, `ON CONFLICT`), віддай його базі одним оператором, а не перевіряй у Python.

## Перевір себе { #questions }

1. Тобі треба додати фільтр «новини за категорією і мовою одночасно». Що зміниться в ендпоінті, а що в репозиторії?
2. Чому `stats` не завантажує всі новини й не рахує їх `Counter`, як у кроці 2?
3. Чому `add_many` повертає `len(...)` від `RETURNING`, а не кількість переданих новин?
4. На PostgreSQL після кількох зборів нова новина отримала `id = 505`, а `count` — 170. Це помилка?

??? success "Відповіді"

    1. Ендпоінт уже передає `category` і `lang` у `find`; у репозиторії `find` уже додає обидві умови `WHERE`. Тобто нічого: фільтри поєднуються самі. Новий фільтр додають у `find` ще однією умовою `.where(...)`.
    2. Бо тоді в Python довелося б тягнути всі рядки таблиці. `GROUP BY` рахує в базі, і до Python доходять лише підсумки.
    3. `ON CONFLICT DO NOTHING` пропускає дублікати мовчки. `RETURNING news.id` повертає `id` лише справді вставлених рядків, тож їхня кількість — «скільки нових».
    4. Ні. Повторні збори витратили номери лічильника на пропущені рядки. `id` — ідентифікатор, кількість — `count(*)`.

## Довідка { #reference }

| Метод `NewsRepository` | SQL | Звідки |
|---|---|---|
| `get(id)` | `SELECT … WHERE id = :id` (через `session.get`) | `BaseRepository` |
| `add(obj)` | `INSERT` одразу через `flush()`; COMMIT — у `get_db` | `BaseRepository` |
| `delete(obj)` | `DELETE` через `flush()` | `BaseRepository` |
| `count()` | `SELECT count(*) FROM news` | `BaseRepository` |
| `add_many(items)` | `INSERT … ON CONFLICT (url) DO NOTHING RETURNING id` | `NewsRepository` |
| `create(item)` | `add(NewsRow(...))`; дублікат `url` → `IntegrityError` | `NewsRepository` |
| `find(...)` | `SELECT … WHERE … ORDER BY id LIMIT … OFFSET …` | `NewsRepository` |
| `search(q, limit)` | `ILIKE` (PostgreSQL) / `lower(...) LIKE lower(...)` (SQLite) | `NewsRepository` |
| `stats()` | `SELECT <поле>, count(*) … GROUP BY <поле>` для `category`, `lang`, `source` | `NewsRepository` |
| `clear()` | `DELETE FROM news RETURNING id` | `NewsRepository` |

| | PostgreSQL | SQLite |
|---|---|---|
| `id` після пропущених `ON CONFLICT` | лічильник уже витрачено (`nextval` до перевірки `UNIQUE`) → дірки | найбільший `id` + 1 → без дірок |
| нова новина після двох зборів знімка | `id = 337` | `id = 169` |

**Далі:** [FastAPI get_db: сесія SQLAlchemy на кожен запит](session_per_request.md). Репозиторій отримує сесію ззовні. Наступне питання — звідки вона береться і коли зміни стають остаточними.

**Офіційна документація:** [SQLAlchemy: SELECT Statements](https://docs.sqlalchemy.org/en/21/orm/queryguide/select.html) — фільтри, сортування, межі; [Dependencies](https://fastapi.tiangolo.com/uk/tutorial/dependencies/) — `Depends` і псевдоніми `Annotated`.

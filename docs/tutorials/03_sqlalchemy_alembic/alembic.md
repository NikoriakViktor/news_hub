---
title: "Alembic міграції: upgrade, downgrade і PostgreSQL"
description: "Міграції бази даних з Alembic: чому не create_all, як прочитати файл міграції, запустити upgrade і downgrade, побачити SQL і перевірити autogenerate."
---

# Alembic міграції: upgrade, downgrade і PostgreSQL

**Коротко.** `create_all()` створює лише таблиці, яких немає, а змінити наявну без втрати даних може тільки міграція. Alembic зберігає кожну зміну у файлі з функціями `upgrade` і `downgrade`. Команда `alembic upgrade head` застосовує всі нові. Файл після `--autogenerate` завжди читай: він може помилитися.

> Крок 3 · розділ 6 з 6. Код: [`migrations/versions/0001_news_table.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/migrations/versions/0001_news_table.py), [`migrations/env.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/migrations/env.py), [`alembic.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/alembic.ini), [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/docker-compose.yml).
> Теорія: [Частина V. Бази даних → міграції Alembic](../../05_databases/README.md).

> **Що ти винесеш з цього розділу.** Ти зрозумієш, чому таблиці в робочій базі створюють і змінюють **міграціями**, а не `create_all()`. Ти прочитаєш першу міграцію кроку, запустиш її вперед і назад на SQLite і PostgreSQL, побачиш її SQL без бази і дізнаєшся, де autogenerate помиляється. І піднімеш PostgreSQL для розробки одним `docker compose up`.

## Задача { #task }

Таблиця `news` має з'явитися в базі. Найпростіше — `Base.metadata.create_all()`: він створює таблиці, яких немає.

??? question "Подумай: база вже містить тисячі новин. Ти додав у `NewsRow` новий стовпець і знову викликав `create_all()`. Що станеться з таблицею?"
    Нічого. `create_all()` створює лише таблиці, **яких немає**. Таблиця `news` уже є, тож він її пропустить. Нового стовпця в базі не з'явиться, а код, що його читає, упаде.

    Видалити таблицю й створити заново? Тоді зникнуть тисячі новин.

Саме це чекає нас у [кроці 7](../07_llm_api/index.md): у таблиці з'являться стовпці для підсумку від LLM, і база з тисячами новин має отримати їх **без втрати даних**. А на кожному комп'ютері й сервері схема має бути однакова.

## Ідея: інструкції з переобладнання архіву { #idea }

Повернімося до архіву з [огляду кроку](index.md#idea). Редакція вирішила додати на картки поле «підсумок». Архів не спалюють і не заводять заново. Архіваріус отримує **інструкцію**: «на кожну картку додай порожнє поле "підсумок"». А на випадок, якщо ідея не сподобається, — **зворотну інструкцію**: «прибери це поле».

Інструкції нумерують і зберігають у теці по порядку. На дверях архіву висить табличка: «виконано інструкції до №3». Новий архів у філії отримує ту саму теку й виконує інструкції з №1 — і стає таким самим.

??? question "Подумай: що потрібно, щоб це працювало з базою? Перелічи складники."
    1. **Інструкції як код** — файли з кроками «вперед» (`upgrade`) і «назад» (`downgrade`).
    2. **Порядок** — кожна інструкція знає попередню.
    3. **Табличка на дверях** — у самій базі записано, до якої інструкції її вже доведено.
    4. **Інструмент**, який читає табличку, знаходить невиконані інструкції й виконує їх по черзі.

    Це і є **міграції**: версії схеми як код, у git поруч із програмою. Кожна міграція знає, як перейти на крок уперед (`upgrade`) і назад (`downgrade`). Інструмент для SQLAlchemy — **Alembic**. Так само працюють `makemigrations`/`migrate` у Django.

Порівняємо обидва способи:

| | `Base.metadata.create_all()` | Alembic |
|---|---|---|
| створити таблицю | так | так |
| додати стовпець до наявної таблиці | ні | так |
| відкотити зміну | ні | `alembic downgrade -1` |
| яка версія схеми в базі | невідомо | таблиця `alembic_version` |
| де використовується в кроці | `tests/conftest.py`: порожня база на кожен тест | сервер і розробка |

`create_all` не зник: у тестах база щоразу порожня й тимчасова, і йому там саме місце.

## Зміна 1: Alembic бере адресу бази з застосунку { #env }

!!! tip "Інтерактивна схема"
    [Сесія бази на запит: SELECT, INSERT, COMMIT / ROLLBACK, міграція](../../interactive/db_session_flow.html){ target=_blank }

Alembic — окрема програма. Вона запускається командою `alembic` і сама нічого не знає про наш застосунок. Їй треба сказати дві речі: **яку базу** змінювати і **якою** схема має бути. Це робить файл `migrations/env.py`:

```python title="migrations/env.py (фрагмент)"
from news_hub import tables  # noqa: F401 — імпорт реєструє таблицю news у Base.metadata
from news_hub.db import DATABASE_URL, Base

target_metadata = Base.metadata


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata,
                      render_as_batch=connection.dialect.name == "sqlite")   # SQLite не вміє ALTER COLUMN
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = create_async_engine(DATABASE_URL, poolclass=pool.NullPool)
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()
```

??? question "Подумай: адресу бази можна записати в `alembic.ini`. Чому тут її беруть з `news_hub.db.DATABASE_URL`?"
    Щоб застосунок і міграції **завжди** дивилися в ту саму базу. Якщо адреса записана у двох місцях, рано чи пізно вони розійдуться: міграції створять таблицю в одній базі, а сервер шукатиме її в іншій. З одним джерелом — змінною середовища `DATABASE_URL` — таке неможливо, доки вона однакова в обох терміналах.

Кожен рядок `env.py` має свою причину:

| Рядок | Навіщо |
|---|---|
| `from news_hub import tables` | без імпорту `Base.metadata` порожній, і autogenerate «не бачить» таблиці `news` |
| `DATABASE_URL` з `news_hub.db` | застосунок і міграції **завжди** дивляться в ту саму базу; в `alembic.ini` адреси немає |
| `create_async_engine` + `run_sync` | драйвери async (`asyncpg`, `aiosqlite`), а Alembic працює синхронно — `run_sync` з'єднує їх |
| `poolclass=pool.NullPool` | міграція — разова дія, пул з'єднань не потрібен |
| `render_as_batch=...` | SQLite не вміє більшість `ALTER TABLE`; batch-режим перебудовує таблицю: створює нову, копіює дані, міняє місцями |

В `alembic.ini` — лише `script_location = migrations`, `prepend_sys_path = .` (щоб `import news_hub` працював з папки кроку), шаблон імен файлів `%%(rev)s_%%(slug)s` і налаштування журналу.

## Зміна 2: перша міграція { #migration-0001 }

Ось перша «інструкція» — створити таблицю `news` і три індекси:

```python title="migrations/versions/0001_news_table.py (фрагмент)"
revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('news',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('url', sa.String(length=500), nullable=False),
    ...
    sa.Column('scraped_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('url')
    )
    op.create_index(op.f('ix_news_category'), 'news', ['category'], unique=False)
    op.create_index(op.f('ix_news_lang'), 'news', ['lang'], unique=False)
    op.create_index(op.f('ix_news_source'), 'news', ['source'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_news_source'), table_name='news')
    op.drop_index(op.f('ix_news_lang'), table_name='news')
    op.drop_index(op.f('ix_news_category'), table_name='news')
    op.drop_table('news')
```

- `revision` / `down_revision` — версія і попередня версія. Міграції утворюють ланцюжок: `None → 0001 → 0002 → …`. `None` у першої міграції означає «до мене нічого не було».
- `upgrade` — крок уперед: `op.create_table` і `op.create_index`. Стовпці ті самі, що в `NewsRow`.
- `downgrade` — дзеркало `upgrade` у зворотному порядку: спершу індекси, потім таблиця.

??? question "Подумай: чому `downgrade` спершу видаляє індекси, а потім таблицю, а не навпаки?"
    Бо він відкочує кроки `upgrade` у зворотному порядку: що створили останнім, те прибирають першим. Індекси створено після таблиці й на таблиці, тож і прибирають їх раніше. Так кожен крок `downgrade` скасовує рівно один крок `upgrade`.

Команди Alembic (з папки кроку):

```bash
alembic revision --autogenerate --rev-id 0001 -m "news table"   # порівняти NewsRow з базою → файл міграції
alembic upgrade head                                            # застосувати всі нові міграції
alembic downgrade -1                                            # відкотити останню
alembic current                                                 # яка версія в базі
alembic history                                                 # усі міграції
alembic check                                                   # чи збігаються моделі з базою
```

`head` — остання міграція в ланцюжку. `-1` — «на одну назад».

Що робить `alembic upgrade head`, покроково:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["1. налаштування"]
        direction LR
        a0["alembic.ini<br>script_location"] --> a1["migrations/env.py"] --> a2["DATABASE_URL<br>з news_hub.db"]
    end
    subgraph S1 ["2. де база зараз"]
        direction LR
        b0["SELECT version_num<br>FROM alembic_version"] --> b1{"таблиця є?"}
        b1 -- ні --> b2["нова база<br>версія: base"]
        b1 -- так --> b3["версія, напр. 0001"]
    end
    subgraph S2 ["3. що застосувати"]
        direction LR
        c0["ланцюжок<br>down_revision"] --> c1["від поточної<br>до head"]
    end
    subgraph S3 ["4. застосувати"]
        direction LR
        d0["upgrade() кожної<br>по черзі"] --> d1["alembic_version<br>= head"]
    end
    S0 --> S1 --> S2 --> S3

    class a0,a1,b0,c0,c1,d0 step
    class a2 warning
    class b1 decision
    class b2,b3 step
    class d1 success
```

1. Alembic читає `alembic.ini`, знаходить `migrations/env.py`, а той бере `DATABASE_URL`.
2. Alembic читає «табличку на дверях» — таблицю `alembic_version`. Немає таблиці — база нова, версія `base`.
3. За ланцюжком `down_revision` знаходить міграції від поточної версії до `head`.
4. Виконує `upgrade()` кожної по черзі й записує в `alembic_version` нову версію.

## Результат: міграція на SQLite і PostgreSQL { #result }

SQLite — файл у тимчасовій папці (`DATABASE_URL=sqlite+aiosqlite:///…/news_hub.db`). Пройдемо коло: вперед, подивитися версію, історію, назад:

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
$ alembic current
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
0001 (head)
$ alembic history
<base> -> 0001 (head), news table — таблиця новин агрегатора (крок 3)
$ alembic downgrade -1
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.migration] Running downgrade 0001 -> , news table — таблиця новин агрегатора (крок 3)
```

??? question "Подумай: що надрукує `alembic current` після `downgrade -1`?"
    Нічого, крім рядків `INFO`: база знову на версії `base`, таблиці `news` немає.

PostgreSQL 16 (`DATABASE_URL=postgresql+asyncpg://news:news@…/news_hub`):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
$ alembic current
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
0001 (head)
$ alembic check
...
No new upgrade operations detected.
```

??? question "Подумай: SQLite пише «non-transactional DDL», а PostgreSQL — «transactional DDL». Що це змінює, якщо міграція впаде посередині?"
    **DDL** — команди, що змінюють схему: `CREATE TABLE`, `ALTER TABLE`, `CREATE INDEX`. «Transactional DDL» у PostgreSQL означає, що навіть `CREATE TABLE` іде в транзакції: міграція, що впала посередині, відкочується повністю. SQLite так не вміє («non-transactional DDL») — на ній половина міграції може лишитися застосованою.

`alembic check` на PostgreSQL каже `No new upgrade operations detected.`: моделі в коді й схема в базі збігаються.

### SQL міграції без бази { #offline }

`--sql` — «офлайн»-режим: Alembic друкує SQL, нічого не виконуючи. Так перевіряють міграцію перед запуском на сервері або віддають SQL адміністратору бази:

```text
$ alembic upgrade head --sql
BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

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
);

CREATE INDEX ix_news_category ON news (category);

CREATE INDEX ix_news_lang ON news (lang);

CREATE INDEX ix_news_source ON news (source);

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

COMMIT;
```

(Рядки `INFO` Alembic пише в stderr, тож у файл `> migration.sql` вони не потраплять.)

Тут видно `alembic_version` — службову таблицю з одним рядком: номером поточної версії. Це та сама «табличка на дверях»; саме її читає крок 2 на схемі вище. А `CREATE TABLE news` — той самий SQL, що ми бачили з `NewsRow` у [розділі 1](engine_and_table.md#table).

## Autogenerate — чернетка, а не готова міграція { #autogenerate }

Писати міграції руками не обов'язково. `alembic revision --autogenerate` порівнює `Base.metadata` з базою і пише файл міграції сам. Перевірили, що він пише для `NewsRow` на порожній базі PostgreSQL (у копії кроку, без файлу `0001`):

```text
INFO  [alembic.autogenerate.compare.tables] Detected added table 'news'
INFO  [alembic.autogenerate.compare.constraints] Detected added index 'ix_news_category' on '('category',)'
INFO  [alembic.autogenerate.compare.constraints] Detected added index 'ix_news_lang' on '('lang',)'
INFO  [alembic.autogenerate.compare.constraints] Detected added index 'ix_news_source' on '('source',)'
Generating …/migrations/versions/0001_news_table.py ...  done
```

Усе знайдено. Але подивимось на один рядок згенерованого файлу:

```python title="згенерований рядок"
sa.Column('scraped_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
```

??? question "Подумай: у `NewsRow` стоїть `server_default=func.now()`, а в згенерованій міграції — `sa.text('now()')`. Що станеться, якщо запустити таку міграцію на SQLite?"
    `sa.text('now()')` — **текст функції PostgreSQL**. Alembic прочитав з бази, як вона описує значення за замовчуванням, і переписав дослівно. На SQLite з такою міграцією `alembic upgrade head` проходить, але перший же `INSERT` падає:

    ```text
    OperationalError unknown function: now()
    ```

    Підступно: міграція «пройшла», а зламалось пізніше, на першій новині.

Тому в міграції кроку рядок виправлено вручну на `server_default=sa.func.now()` — SQLAlchemy підставляє правильний SQL для кожної бази (`now()` у PostgreSQL, `CURRENT_TIMESTAMP` у SQLite, [розділ 1](engine_and_table.md#table)). Про це — docstring самої міграції.

!!! warning "Autogenerate не все бачить"
    Autogenerate знаходить нові таблиці, стовпці, індекси, обмеження. Але, наприклад, **перейменування** стовпця він бачить як «видалити старий + додати новий» — з утратою даних. Правило: **кожну автоміграцію читай перед комітом**, а `alembic check` покаже, чи збігаються моделі з базою.

## PostgreSQL для розробки: `docker-compose.yml` { #compose }

Щоб перевіряти міграції на PostgreSQL, його треба десь запустити. Найпростіше — у Docker:

```yaml title="docker-compose.yml"
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: news_hub
      POSTGRES_USER: news
      POSTGRES_PASSWORD: news          # лише для навчання на своєму комп'ютері
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data   # дані переживають перезапуск контейнера
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U news -d news_hub"]
      interval: 5s
      timeout: 5s
      retries: 10

volumes:
  pgdata:
```

```bash
docker compose up -d db
export DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub
alembic upgrade head && fastapi dev
```

Порівняй `environment` з `DATABASE_URL`: база `news_hub`, користувач `news`, пароль `news`, порт `5432` — ті самі значення.

??? question "Подумай: ти зробив `docker compose down`, а потім `up`. Чи збережуться новини?"
    Так. `volumes: pgdata` — дані живуть у томі Docker, а не в контейнері: `docker compose down` і `up` їх не стирають. Стирає лише `down -v`.

- `volumes: pgdata` — дані живуть у томі Docker, а не в контейнері: `docker compose down` і `up` їх не стирають (`down -v` — стирає).
- `healthcheck` з `pg_isready` — Docker знає, коли база справді готова приймати з'єднання.
- Пароль `news` — лише для свого комп'ютера. Секрети в змінних середовища — [крок 8](../08_security/index.md), сам застосунок у контейнері — [крок 10](../10_docker/index.md).

## Пастка: «міграція пройшла, а сервер не бачить таблиці» { #pitfall }

Ти в одному терміналі задав `DATABASE_URL` на PostgreSQL і запустив `alembic upgrade head`. Сервер запустив в іншому терміналі, де змінної немає.

??? question "Подумай: у яку базу дивиться сервер?"
    У файл SQLite `news_hub.db` у поточній папці — адресу за замовчуванням з `news_hub/db.py`. Міграцію застосовано до PostgreSQL, а сервер працює з SQLite, де таблиці `news` немає (або вона інша). Звідси `500` з `no such table: news` чи «порожні» новини.

    **Правило:** `DATABASE_URL` має бути однаковим для `alembic` і для сервера.

## Підсумок і правило { #rule }

1. `create_all()` лише створює відсутні таблиці. Змінити наявну схему без втрати даних можуть лише міграції.
2. Міграція — файл з `upgrade` і `downgrade`. Міграції утворюють ланцюжок через `down_revision`, а версію бази зберігає таблиця `alembic_version`.
3. `env.py` бере адресу бази з застосунку, тож міграції й сервер дивляться в ту саму базу.
4. Autogenerate — чернетка: він може записати SQL лише однієї бази (`sa.text('now()')`) чи сприйняти перейменування як видалення. Читай кожну автоміграцію.

!!! tip "Правило"
    Схему бази змінюй лише міграціями: `tables.py` каже, якою таблиця має бути, `migrations/` — як до цього дійти. Autogenerate — чернетка: прочитай файл, перевір на обох базах, `alembic check` — і лише тоді комітом у git.

## Перевір себе { #questions }

1. У базі версія `0001`, у теці є `0002` і `0003`. Що зробить `alembic upgrade head`?
2. Чому в `env.py` `NullPool`, а не звичайний пул?
3. Ти перейменував у `NewsRow` стовпець `category` на `rubric` і запустив autogenerate. Що треба перевірити в згенерованому файлі?
4. Навіщо `alembic upgrade head --sql`, якщо можна просто запустити міграцію?

??? success "Відповіді"

    1. Прочитає `alembic_version` (`0001`), за ланцюжком `down_revision` знайде `0002` і `0003`, виконає їхні `upgrade()` по черзі й запише `0003`.
    2. Міграція — разова дія з одним з'єднанням; тримати пул відкритих з'єднань немає сенсу.
    3. Чи не перетворилось перейменування на «видалити `category` + додати `rubric`»: так зникнуть усі категорії. Таке місце виправляють вручну на перейменування стовпця.
    4. Щоб побачити SQL до виконання: перевірити міграцію перед запуском на сервері або віддати SQL адміністратору бази.

## Довідка { #reference }

| Команда | Що робить |
|---|---|
| `alembic revision --autogenerate --rev-id 0001 -m "news table"` | порівняти моделі з базою → файл міграції (чернетка) |
| `alembic upgrade head` | застосувати всі нові міграції |
| `alembic upgrade head --sql` | надрукувати SQL, нічого не виконуючи |
| `alembic downgrade -1` | відкотити останню |
| `alembic current` | яка версія в базі |
| `alembic history` | усі міграції |
| `alembic check` | чи збігаються моделі з базою |

| | SQLite | PostgreSQL |
|---|---|---|
| DDL у транзакції | ні («non-transactional DDL») | так («transactional DDL») |
| `ALTER TABLE` | обмежений → `render_as_batch` | повний |
| `server_default=sa.text('now()')` | `unknown function: now()` на першому `INSERT` | працює |
| `server_default=sa.func.now()` | `CURRENT_TIMESTAMP` | `now()` |

**Далі:** [Контрольна точка](checkpoint.md). Крок зібрано: база, репозиторій, сесія на запит, CRUD, міграції. Лишилось перевірити, що все працює, і закріпити практикою.

**Офіційна документація:** [Alembic: Tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html) — перша міграція; [Alembic: Autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html) — що він помічає, а що ні.

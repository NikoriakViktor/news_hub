---
title: "PostgreSQL LIKE повільний: індекс pg_trgm і EXPLAIN"
description: "Як прискорити пошук підрядка в PostgreSQL: чому B-tree не допомагає LIKE з відсотком на початку, GIN-індекс pg_trgm, міграція CONCURRENTLY і тест плану."
---

# PostgreSQL LIKE повільний: індекс pg_trgm і EXPLAIN { #final }

**Коротко.** Звичайний індекс не допомагає пошуку `LIKE '%слово%'`, бо шаблон починається з `%`. Потрібне розширення `pg_trgm` і GIN-індекс, який шукає за трійками символів: на 200 000 рядків запит прискорився з 15 до 0,09 мс. Спершу подивися через `EXPLAIN`, який саме стовпець шукає код, і став індекс на нього.

| | |
|---|---|
| Основа | [крок 12](../tutorials/12_ci_cd/index.md) — `steps/12_ci_cd` |
| Що тренує | план запиту (`EXPLAIN`), trigram-індекс `pg_trgm`, міграція без блокування таблиці, модель ↔ міграція ↔ `alembic check`, тест, який перевіряє план справжнього запиту |
| Складність | ★★★ |
| Орієнтовний час | 4–6 год |
| Готовий патч | [`news_hub_search_index.patch`](news_hub_search_index.patch) |

## Історія { #story }

News Hub працює вже пів року, у базі двісті тисяч новин. Олена пише синові: «Пошук став
задумуватися. Шукаю „Кременчук“, а сторінка відповідає помітно довше, ніж узимку». Код пошуку за цей час не
змінювався, змінився лише обсяг даних.

Перша думка — «додамо індекс на заголовок, ендпоінт же шукає за заголовком». Додати індекс легко. Складніше
перевірити, що база його справді використовує. У цій лабі ти спершу з'ясуєш, **який SQL** надсилає в базу код,
потім виміряєш, і лише тоді змінюватимеш схему. А тест доведе, що індекс працює саме для того запиту, який
виконує `NewsRepository.search`.

## Мета { #goal }

**Задача.** `GET /api/news/search?q=…` шукає підрядок через
[`NewsRepository.search`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/repository.py).
Шукає він не в `title`, а в стовпці `search_text`: це заголовок, оригінальний заголовок, підсумок і ключові слова,
зведені до одного регістру ще в Python ([крок 9](../tutorials/09_telegram_bot/index.md), міграція 0008). Умова —
`NewsRow.search_text.contains(fold(q), autoescape=True)`. На знімку зі 168 новин це миттєво. На 200 000 новин
PostgreSQL щоразу переглядає всю таблицю, бо `%` на початку шаблону робить звичайний B-tree марним.

**Зміна.** Міграція 0011 додає trigram-індекс на `search_text`. GIN з `gin_trgm_ops` розбиває рядок на трійки
символів і шукає за ними. Заодно міграція прибирає індекс, який нічого не прискорює (`ix_subscriptions_chat_id`).

**Результат.** Той самий запит на 200 000 рядків — з 15 мс до 0.09 мс. Тести перевіряють модель, міграцію в обидва боки
й **план запиту** на PostgreSQL. Фінальна лаба відрізняється від решти саме цим: «працює» тут доводять виміром, а не
тим, що тести зелені.

**Правило.** Індекс будують під той вираз, який **справді** надсилає в базу код, а не під той, що підказує назва
ендпоінта чи `print(stmt)`.

## Звідки починаємо { #start }

Копія кроку 12 у корені репозиторію книжки:

```bash
cp -r steps/12_ci_cd lab_final
cd lab_final
pip install -r requirements-dev.txt
pytest -q                     # 609 passed, 8 deselected
mypy --strict news_hub        # Success: no issues found in 43 source files
```

У кроці 12 уже є міграції 0001–0010 (остання — `0010_analytics_days.py`), тож твоя буде **0011** з
`down_revision = "0010"`. Перевір сам: `alembic heads` показує `0010 (head)`.

Для плану запиту потрібен PostgreSQL. Найпростіше — сервіс `postgres` з Compose кроку
([крок 11](../tutorials/11_compose_deploy/index.md)):

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d postgres
export DATABASE_URL=postgresql+asyncpg://news:<POSTGRES_PASSWORD з .env>@localhost:5432/news_hub
export TEST_DATABASE_URL=postgresql+asyncpg://news:<POSTGRES_PASSWORD з .env>@localhost:5432/news_hub_test
```

База `news_hub_test` — окрема: тести роблять `drop_all` / `create_all`. Створи її один раз:
`docker compose exec postgres createdb -U news news_hub_test`.

## Частина 1. Виміряй, перш ніж лагодити { #measure }

Спершу з'ясуй, який SQL отримує PostgreSQL. Друк `print(stmt)` для цього не годиться: без діалекту SQLAlchemy друкує
варіант «за замовчуванням».

```python
from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite

from news_hub.search import fold
from news_hub.tables import NewsRow

stmt = select(NewsRow.id).where(NewsRow.search_text.contains(fold("Кременчук"), autoescape=True))
print(stmt)                                        # діалект за замовчуванням
print(stmt.compile(dialect=sqlite.dialect()))
print(stmt.compile(dialect=postgresql.dialect()))
```

```text
WHERE (news.search_text LIKE '%' || :search_text_1 || '%' ESCAPE '/')
WHERE (news.search_text LIKE '%' || ? || '%' ESCAPE '/')
WHERE (news.search_text LIKE '%%' || %(search_text_1)s::VARCHAR || '%%' ESCAPE '/')
```

Показано лише рядок `WHERE`, SQLAlchemy 2.1.10. На всіх діалектах це **`search_text LIKE …`**: не `title`, не
`ILIKE` і не `lower(…)`. Регістр прибрав `fold()` ще в Python, і в базі він уже не потрібен.

Тепер план. Візьми таблицю з 200 000 рядків, у якій `search_text` — заголовок малими літерами, і той самий запит, що в
`search()`. Слово візьми таке, якого немає в жодному рядку. Це найгірший випадок: база мусить переконатися, що збігів
немає. PostgreSQL 16.16:

```sql
EXPLAIN (ANALYZE, COSTS OFF)
SELECT id FROM bench WHERE search_text LIKE '%кременчук%' ORDER BY id LIMIT 20;
```

```text
-- 1. без індексу
 ->  Parallel Seq Scan on bench (actual time=11.626..11.627 rows=0 loops=3)
       Filter: (search_text ~~ '%кременчук%'::text)
       Rows Removed by Filter: 66667
 Execution Time: 14.978 ms

-- 2. CREATE INDEX … USING gin (title gin_trgm_ops)
 ->  Parallel Seq Scan on bench (actual time=9.742..9.742 rows=0 loops=3)
       Filter: (search_text ~~ '%кременчук%'::text)
       Rows Removed by Filter: 66667
 Execution Time: 13.023 ms

-- 3. CREATE INDEX … USING gin (search_text gin_trgm_ops)
 ->  Bitmap Heap Scan on bench (actual time=0.035..0.035 rows=0 loops=1)
       Recheck Cond: (search_text ~~ '%кременчук%'::text)
       ->  Bitmap Index Scan on bench_search_trgm (actual time=0.034..0.034 rows=0 loops=1)
             Index Cond: (search_text ~~ '%кременчук%'::text)
 Execution Time: 0.087 ms
```

??? note "Як створено таблицю `bench`"
    ```sql
    CREATE EXTENSION IF NOT EXISTS pg_trgm;
    CREATE TABLE bench (id serial PRIMARY KEY, title varchar(300) NOT NULL, search_text text NOT NULL);
    INSERT INTO bench (title, search_text)
    SELECT t, lower(t) FROM (
        SELECT 'Новина ' || i || ': ' || (ARRAY['Бюджет', 'Гривня', 'Київ', 'Львів', 'НБУ', 'Енергетика', 'Погода',
                                                'Експорт', 'Освіта', 'Медицина'])[1 + i % 10] || ' ' || md5(i::text) AS t
        FROM generate_series(1, 200000) AS i) AS s;
    VACUUM ANALYZE bench;
    ```

    Кожен з трьох замірів — після `CREATE INDEX` і `ANALYZE bench`. Між замірами попередній індекс видалено. Час
    від прогону до прогону трохи змінюється (без індексу бачили й 26 мс), а от вид плану — ні.

Індекс 2 існує, але **не використовується**: запит питає про `search_text`, а індекс побудовано на `title`. Саме такий
індекс найлегше додати «на автоматі», бо ендпоінт ніби шукає за заголовком. Індекс 3 відповідає виразу запиту. Ціна:
на цій таблиці 33 MB даних і ще 48 MB індексу.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1 · код"]
        direction LR
        C1["search_text.contains(fold(q))"] --> C2["діалект postgresql"]
    end
    subgraph S2["2 · SQL у базі"]
        direction LR
        Q1["search_text LIKE '%кременчук%'"]
    end
    subgraph S3["3 · планувальник"]
        direction LR
        D1{"індекс на<br>той самий вираз?"}
    end
    subgraph S4["4 · результат"]
        direction LR
        R1["gin (title …)<br>ні: Seq Scan, 13 мс"]
        R2["gin (search_text …)<br>так: Bitmap Index Scan, 0.09 мс"]
    end
    S1 --> S2 --> S3
    D1 -->|ні| R1
    D1 -->|так| R2

    class C1,C2,Q1 step
    class D1 decision
    class R1 error
    class R2 success
```

!!! warning "Частий випадок — не те саме, що рідкісний"
    Для слова, яке є в кожному десятому рядку (`'%бюджет%'`), той самий запит з індексом 3 вибирає зовсім інший план:

    ```text
    ->  Index Scan using bench_pkey on bench (actual time=0.023..0.056 rows=20 loops=1)
          Filter: (search_text ~~ '%бюджет%'::text)
          Rows Removed by Filter: 180
    Execution Time: 0.071 ms
    ```

    Перші 20 збігів трапляються вже на початку перегляду за `id`, і база зупиняється. Індекс — ще один варіант для
    планувальника, а не наказ. Міряй і на рідкісних, і на частих значеннях.

## Вимоги { #requirements }

1. **Міграція `0011`** (`migrations/versions/0011_search_index.py`, `down_revision = "0010"`):
    - PostgreSQL: `CREATE EXTENSION IF NOT EXISTS pg_trgm`, потім
      `CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_news_search_text_trgm ON news USING gin (search_text gin_trgm_ops)`;
    - SQLite (тести й локальний запуск): звичайний індекс `ix_news_search_text_trgm` на `search_text`. Trigram там
      немає, але схема має збігатися з моделлю;
    - прибрати `ix_subscriptions_chat_id`: його стовпець — початок `UNIQUE (chat_id, keyword)`, тож пошук за `chat_id`
      і так іде по унікальному індексу;
    - `downgrade()` повертає все як було (на PostgreSQL — `DROP INDEX CONCURRENTLY`).
2. **Модель** (`news_hub/tables.py`) знає про обидві зміни: `Index("ix_news_search_text_trgm", …)` у
   `NewsRow.__table_args__`, `SubscriptionRow.chat_id` без `index=True`.
3. **Тести на PostgreSQL** створюють схему через `create_all`, а не міграціями, тож `pg_trgm` має з'явитися і там.
4. `pytest -q` зелений на SQLite і на PostgreSQL. Послідовність `alembic upgrade head` → `alembic check` →
   `alembic downgrade -1` → `alembic upgrade head` → `alembic check` проходить без помилок на обох базах.
   `mypy --strict news_hub` чистий.
5. Заміри в [Частині 1](#measure) — твої: на своїй машині й своїх даних, з номером версії PostgreSQL.

## Критерії приймання { #acceptance }

Поклади файл у `tests/integration/test_search_index.py`. Останній тест виконується лише з `TEST_DATABASE_URL` на
PostgreSQL. Він перевіряє не наявність індексу, а те, що **SQL, який надсилає `search()`**, цей індекс використовує.
Тест не переписує умову пошуку, а перехоплює справжній запит через подію `before_cursor_execute`.

```python title="tests/integration/test_search_index.py"
"""Фінальна лаба: індекс для пошуку (міграція 0011).

Модель, міграція і план запиту — три місця, які мають збігатися. Тест плану запиту — лише на PostgreSQL:
    TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test pytest tests/integration/test_search_index.py
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Index, event, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.schema import CreateIndex

from news_hub.db import Base, make_engine
from news_hub.repository import NewsRepository
from news_hub.tables import NewsRow, SubscriptionRow

PROJECT = Path(__file__).resolve().parents[2]
INDEX = "ix_news_search_text_trgm"
REDUNDANT = "ix_subscriptions_chat_id"
PG_URL = os.getenv("TEST_DATABASE_URL", "")


def indexes(model: type[Base]) -> dict[str, Index]:
    return {str(index.name): index for index in model.__table__.indexes}   # type: ignore[attr-defined]


def test_model_declares_trigram_index_on_search_text() -> None:
    index = indexes(NewsRow).get(INDEX)
    assert index is not None, f"NewsRow не оголошує {INDEX} — alembic check на PostgreSQL впаде"
    ddl = str(CreateIndex(index).compile(dialect=postgresql.dialect()))
    assert "USING gin (search_text gin_trgm_ops)" in ddl              # search() — search_text LIKE '%…%'


def test_subscriptions_have_no_redundant_chat_id_index() -> None:
    assert REDUNDANT not in indexes(SubscriptionRow)


def alembic(db: Path, *args: str) -> None:
    env = os.environ | {"DATABASE_URL": f"sqlite+aiosqlite:///{db}"}
    subprocess.run([sys.executable, "-m", "alembic", *args], cwd=PROJECT, env=env,
                   capture_output=True, text=True, check=True)


def sqlite_indexes(db: Path) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {name for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}


def test_migration_0011_upgrade_and_downgrade(tmp_path: Path) -> None:
    db = tmp_path / "news_hub.db"
    alembic(db, "upgrade", "head")
    after_upgrade = sqlite_indexes(db)
    alembic(db, "downgrade", "-1")
    after_downgrade = sqlite_indexes(db)
    assert INDEX in after_upgrade and REDUNDANT not in after_upgrade
    assert INDEX not in after_downgrade and REDUNDANT in after_downgrade


@pytest.mark.skipif(not PG_URL.startswith("postgresql"), reason="план запиту — лише на PostgreSQL (TEST_DATABASE_URL)")
@pytest.mark.asyncio
async def test_search_uses_trigram_index() -> None:
    """Не умова, переписана в тест, а SQL, який справді надсилає NewsRepository.search."""
    engine = make_engine(PG_URL)
    sent: list[tuple[str, Any]] = []

    def capture(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if statement.lstrip().startswith("SELECT") and "FROM news" in statement:
            sent.append((statement, parameters))

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)                  # before_create → CREATE EXTENSION pg_trgm
    event.listen(engine.sync_engine, "before_cursor_execute", capture)
    async with async_sessionmaker(engine)() as session:
        await NewsRepository(session).search("Кременчук")
    event.remove(engine.sync_engine, "before_cursor_execute", capture)
    [(statement, parameters)] = sent
    async with engine.begin() as conn:
        await conn.execute(text("SET LOCAL enable_seqscan = off"))      # порожня таблиця: інакше Seq Scan дешевший
        plan = "\n".join(row[0] for row in await conn.exec_driver_sql(f"EXPLAIN {statement}", parameters))
    await engine.dispose()
    assert f"Bitmap Index Scan on {INDEX}" in plan, plan
```

`SET LOCAL enable_seqscan = off` — не обман. У порожній таблиці перегляд справді дешевший за будь-який індекс, і без
цього планувальник ніколи не покаже, чи **може** він узяти індекс. Чи **візьме** він його на живих даних, показують
заміри з Частини 1.

**До змін** (крок 12 як є, з `TEST_DATABASE_URL` на PostgreSQL 16; довгі рядки скорочено):

```text
E       AssertionError: NewsRow не оголошує ix_news_search_text_trgm — alembic check на PostgreSQL впаде
E       AssertionError: assert 'ix_subscriptions_chat_id' not in {'ix_subscriptions_chat_id': Index('ix_subscriptions_chat_id', Column('chat_id', BigInteger(), table=<subscriptions>, nullable=False))}
E       AssertionError: assert ('ix_news_search_text_trgm' in {'ix_chat_settings_digest_enabled', 'ix_news_ai_category', 'ix_news_category', 'ix_news_event_id', 'ix_news_lang', 'ix_news_sentiment', ...})
E       AssertionError: Limit  (cost=0.14..44.49 rows=1 width=3658)
E           ->  Index Scan using news_pkey on news  (cost=0.14..44.49 rows=1 width=3658)
E                 Filter: (search_text ~~ '%кременчук%'::text)
FAILED tests/integration/test_search_index.py::test_model_declares_trigram_index_on_search_text
FAILED tests/integration/test_search_index.py::test_subscriptions_have_no_redundant_chat_id_index
FAILED tests/integration/test_search_index.py::test_migration_0011_upgrade_and_downgrade
FAILED tests/integration/test_search_index.py::test_search_uses_trigram_index
4 failed in 4.40s
```

На SQLite тест плану пропускається: `3 failed, 1 skipped in 4.24s`.

**Після змін:**

```text
$ pytest -q                                   # SQLite
612 passed, 1 skipped, 8 deselected
$ TEST_DATABASE_URL=postgresql+asyncpg://… pytest -q
613 passed, 8 deselected
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

Міграції — на обох базах:

```text
$ alembic upgrade head && alembic check
INFO  [alembic.runtime.migration] Running upgrade 0010 -> 0011, Пошук — trigram-індекс на news.search_text; прибрати зайвий індекс subscriptions.chat_id
No new upgrade operations detected.
$ alembic downgrade -1 && alembic upgrade head && alembic check
INFO  [alembic.runtime.migration] Running downgrade 0011 -> 0010, …
INFO  [alembic.runtime.migration] Running upgrade 0010 -> 0011, …
No new upgrade operations detected.
```

```text
$ docker compose exec postgres psql -U news -d news_hub -c '\d news' | grep trgm
    "ix_news_search_text_trgm" gin (search_text gin_trgm_ops)
```

**Лаба готова, коли:**

- [ ] `tests/integration/test_search_index.py` лежить у проєкті без змін і зелений на SQLite (з одним `skipped`) і
      на PostgreSQL (без `skipped`);
- [ ] коло `upgrade` → `check` → `downgrade -1` → `upgrade` → `check` проходить на обох базах;
- [ ] у тебе є **власні** заміри з Частини 1: версія PostgreSQL, обсяг даних, план до й після;
- [ ] ти можеш пояснити, чому індекс на `title` тут не допоміг би.

## Подумай, перш ніж писати код { #think }

??? question "Подумай: ендпоінт називається «пошук новин», і користувач шукає назву міста в заголовку. Чому індекс на `title` не допоможе?"
    Бо база отримує не «шукай у заголовку», а конкретний SQL: `search_text LIKE '%кременчук%'`. Планувальник порівнює
    вираз з умови з виразами, на яких побудовані індекси. `title` — інший стовпець, тож індекс на ньому для цього
    запиту не існує. Заміри вище це показують: з `gin (title …)` план той самий `Parallel Seq Scan`. Підступно те, що
    `alembic check` і всі 609 старих тестів з таким індексом зелені. Помилку бачить лише тест плану.

??? question "Подумай: навіщо тест перехоплює SQL через `before_cursor_execute`, а не будує умову сам?"
    Якщо тест сам напише `NewsRow.search_text.contains(…)`, він перевірятиме свою копію умови. Після того як хтось
    змінить `search()` (скажімо, додасть `func.lower(...)` чи перейде на `matches(Query)`), тест лишиться зеленим, а
    індекс перестане працювати. Перехоплений запит — це саме той SQL, який `search()` надсилає в базу, і тест ламається
    разом з ним.

??? question "Подумай: чому `CREATE INDEX CONCURRENTLY`, а не звичайний `CREATE INDEX`?"
    Звичайний `CREATE INDEX` блокує запис у таблицю, поки індекс будується. На двохстах тисячах рядків GIN будується
    секунди, на мільйонах — хвилини, і весь цей час збір новин чекає. `CONCURRENTLY` будує індекс без такого
    блокування. Але він не може виконуватися в транзакції, а Alembic загортає кожну міграцію в транзакцію. Звідси
    `autocommit_block()` у розв'язку.

??? question "Подумай: індекс прискорює пошук. Що він сповільнює?"
    Кожну вставку і зміну `search_text`: GIN треба оновити разом з таблицею. Ще він займає місце: на `bench` таблиця
    займає 33 MB, а індекс — 48 MB, тобто більше за самі дані. Для News Hub, де читають набагато частіше, ніж
    пишуть, обмін вигідний. Але це рішення, а не безкоштовне прискорення, і його варто виміряти (див.
    [Що перевірити самому](#self-check)).

## Підказки { #hints }

??? tip "Чому `CONCURRENTLY` і що таке `autocommit_block`"
    `CREATE INDEX CONCURRENTLY` не може виконуватися в транзакції. `with op.get_context().autocommit_block():`
    тимчасово виводить міграцію з неї. Якщо `CONCURRENTLY` впав посередині, лишається «невалідний» індекс. Тому в
    розв'язку є `IF NOT EXISTS` і `DROP INDEX CONCURRENTLY IF EXISTS` у `downgrade()`.

??? tip "Індекс з класом операторів у моделі"
    `Index(name, "search_text", postgresql_using="gin", postgresql_ops={"search_text": "gin_trgm_ops"})`. На SQLite
    параметри `postgresql_*` ігноруються, і `create_all` створить звичайний індекс на `search_text`, як і міграція.

??? tip "`create_all` і розширення"
    `Base.metadata.create_all` не виконує міграцій, тож `CREATE EXTENSION` з `0011` у тестах не буде. Подія
    `before_create` на `Base.metadata` спрацьовує перед створенням таблиць. Саме там місце для
    `CREATE EXTENSION IF NOT EXISTS pg_trgm` (лише якщо `connection.dialect.name == "postgresql"`).

??? tip "`git apply` з підпапки нічого не робить"
    Якщо `lab_final` лежить усередині репозиторію книжки, `cd lab_final && git apply ../docs/labs/…patch` нічого не
    змінює і не повідомляє про помилку. З `-v` видно причину: `Skipped patch 'migrations/versions/0011_search_index.py'`.
    Шляхи в патчі git рахує від кореня репозиторію. Застосовуй з кореня:
    `git apply --directory=lab_final docs/labs/news_hub_search_index.patch`. Поза репозиторієм
    `cd lab_final && git apply /шлях/до/news_hub_search_index.patch` працює як звичайний `patch -p1`.

## Підхід до розв'язку { #solution }

??? success "Підхід до розв'язку"
    Повністю — у патчі [`news_hub_search_index.patch`](news_hub_search_index.patch) (нова міграція + зміни
    `tables.py`). Перевірка, що він лягає на твою копію, і застосування — з кореня репозиторію:

    ```bash
    git apply --check --directory=lab_final docs/labs/news_hub_search_index.patch
    git apply --directory=lab_final docs/labs/news_hub_search_index.patch
    ```

    Міграція:

    ```python title="migrations/versions/0011_search_index.py (фрагмент)"
    revision: str = "0011"
    down_revision: Union[str, Sequence[str], None] = "0010"


    def upgrade() -> None:
        # (chat_id) — початок UNIQUE (chat_id, keyword): пошук за chat_id іде по унікальному індексу
        op.drop_index("ix_subscriptions_chat_id", table_name="subscriptions")
        if op.get_bind().dialect.name != "postgresql":                    # SQLite (тести): звичайний індекс
            op.create_index("ix_news_search_text_trgm", "news", ["search_text"])
            return
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        with op.get_context().autocommit_block():
            op.execute("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_news_search_text_trgm "
                       "ON news USING gin (search_text gin_trgm_ops)")


    def downgrade() -> None:
        if op.get_bind().dialect.name == "postgresql":
            with op.get_context().autocommit_block():
                op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_news_search_text_trgm")
        else:
            op.drop_index("ix_news_search_text_trgm", table_name="news")
        op.create_index("ix_subscriptions_chat_id", "subscriptions", ["chat_id"])
    ```

    Модель:

    ```python title="news_hub/tables.py (фрагмент)"
    class NewsRow(Base):
        ...
        # search() — search_text.contains(q): `search_text LIKE '%…%'` → trigram-індекс (міграція 0011)
        __table_args__ = (Index("ix_news_search_text_trgm", "search_text", postgresql_using="gin",
                                postgresql_ops={"search_text": "gin_trgm_ops"}),)


    class SubscriptionRow(Base):
        ...
        chat_id: Mapped[int] = mapped_column(BigInteger)          # без index=True


    # create_all (тести на PostgreSQL) теж має знати про розширення: без нього gin_trgm_ops не існує
    @event.listens_for(Base.metadata, "before_create")
    def create_pg_trgm(target: object, connection: Connection, **kw: Any) -> None:
        if connection.dialect.name == "postgresql":
            connection.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    ```

    Три деталі, кожну з яких показав прогін, а не читання коду:

    1. **Індекс — і в моделі.** Якщо додати лише міграцію без змін у `tables.py`, на PostgreSQL буде:
       ```text
       FAILED: New upgrade operations detected: [('remove_index', Index('ix_news_search_text_trgm', Column('search_text', TEXT(), …))), ('add_index', Index('ix_subscriptions_chat_id', …))]
       ```
       Це той самий `alembic check`, що в job `postgres` ([крок 12](../tutorials/12_ci_cd/what_to_check.md#alembic-check)).
    2. **Розширення — і для `create_all`.** Без слухача `before_create` тести на чистій базі PostgreSQL падають:
       ```text
       asyncpg.exceptions.UndefinedObjectError: operator class "gin_trgm_ops" does not exist for access method "gin"
       ```
    3. **Вираз — як у запиті.** Варіант з `gin (title gin_trgm_ops)` (і в міграції, і в моделі) проходить
       `alembic check` і всі 609 старих тестів на PostgreSQL. Але `test_search_uses_trigram_index` показує
       `Index Scan using news_pkey … Filter: (search_text ~~ '%кременчук%'::text)`. Зелені тести без перевірки плану цю
       помилку пропустили б.

## Що перевірити самому { #self-check }

- [ ] `EXPLAIN ANALYZE` на своїх даних: рідкісне слово, часте слово, слово з `%` (`autoescape` — `ESCAPE '/'` у плані).
- [ ] Пошук з операторами (`бюджет OR гривня`, `-погода`) іде через `matches(Query)`, а не через `contains`. Чи
      використовує такий запит той самий індекс? Допиши в тест плану другий виклик `search()` з `Query` і перевір.
- [ ] Скільки займає індекс (`SELECT pg_size_pretty(pg_relation_size('ix_news_search_text_trgm'))`) і скільки — таблиця?
- [ ] Наскільки повільніше став збір: заміряй `POST /api/scrape` з індексом і без (кожна вставка оновлює GIN).
- [ ] `alembic downgrade -1` на PostgreSQL — `\d subscriptions` знову показує `ix_subscriptions_chat_id`.
- [ ] Чому `ix_subscriptions_chat_id` зайвий, а `uq_subscription_chat_keyword` — ні? Покажи `EXPLAIN` запиту
      `for_chat()`.
- [ ] У `TopicRow` така сама пара: індекс на `chat_id` і `UNIQUE (chat_id, text)`. Чи зайвий і він? Якщо так, як
      прибрати його в тій самій міграції 0011 — і що тоді має перевірити тест?

## Після лаби: власне розширення { #own-project }

Далі — твоє власне розширення News Hub (або свій проєкт на тому самому стеку). Важить не обсяг коду, а
**твої** рішення: що додав, як перевірив, що виміряв.

| | Почни з цього | Якщо захочеш більше |
|---|---|---|
| код | пакет з модулями за відповідальністю, типи в публічних функціях | `mypy --strict` |
| дані | PostgreSQL або SQLite + міграції Alembic; обмеження в схемі (`UNIQUE`, `CHECK`, FK) | Redis для кешу чи лічильників |
| інтерфейс | REST API **або** бот | два інтерфейси над однією логікою, як API і бот у News Hub |
| тести | логіка + API; тест, що ловить помилку, яку ти справді зробив | тест плану запиту чи кількості запитів |
| запуск | `README.md`: як запустити за 5 хвилин; `.env.example` без секретів | `Dockerfile` + `docker-compose.yml` |
| CI | тести на кожен PR | образ + smoke-тест |
| безпека | секрети лише зі змінних середовища; перевірка доступу до чужих даних | rate limit; SSRF-захист, якщо є завантаження з URL |

Теми, які добре лягають на News Hub: нове RSS-джерело + trigram-пошук + щоденний дайджест LLM у Telegram; монітор цін
(скрапер + кеш + сповіщення ботом); keyset-пагінація стрічки для нескінченного скролу.

### План роботи { #plan }

| Етап | Результат | Перевірка |
|---|---|---|
| 1. ідея | README: проблема, користувач, 3–5 функцій MVP | можна пояснити за 30 секунд |
| 2. скелет | репозиторій, пакет, залежності, перший тест, CI | зелена галочка на першому PR |
| 3. дані | моделі, міграції, обмеження | `alembic check` у CI |
| 4. функції MVP | ендпоінти чи команди бота, кожна — з тестом | тести в CI |
| 5. запуск | `Dockerfile`, `docker-compose.yml`, `.env.example` | `docker compose up --wait` на чистій машині |
| 6. аудит | індекси під справжні запити, `EXPLAIN` | план показує індекс там, де ти його чекаєш |
| 7. показ | 5–7 хвилин, демо | чекліст нижче |

## Як показати свій проєкт { #defense }

Колегам, на співбесіді, на мітапі чи майбутнім користувачам. Досить 5–7 хвилин з демо. Структура:

1. **Проблема** (30–60 с): одна конкретна людина, її ситуація і скільки їй коштує проблема. Не «багато людей
   мають проблему з новинами».
2. **Рішення** (30 с): три кроки користувача, а не список технологій.
3. **Демо** (2–3 хв): **один** сценарій від дії користувача до результату, не екскурсія по ендпоінтах.
4. **Як це працює** (1 хв): одна діаграма — компоненти і де живе стан — і **одне рішення з доказом**: як ти його
   виміряв. «У мене 613 тестів» — факт; «пошук на 200 тисячах новин займав 15 мс, після trigram-індексу — 0.09 мс,
   `EXPLAIN ANALYZE`, PostgreSQL 16» — історія, яку запам'ятають.
5. **Що є і що далі** (30 с): чесно відділи зроблене від планів; наступні кроки — вимірювані.

### Чекліст перед показом { #defense-checklist }

- [ ] Стек піднято **до** показу: `docker compose up --wait`, smoke-скрипт зелений.
- [ ] Дані підготовлені: фікстури, знімок сайту, двійник Telegram — жодного «зараз зареєструюсь».
- [ ] Є запасний план — відео того самого сценарію: мережа падає саме тоді, коли потрібна.
- [ ] Великий шрифт у терміналі й браузері; ≤ 12 слайдів, одна ідея на слайд.
- [ ] CI зелений на останньому коміті; посилання на репозиторій — на слайді.
- [ ] У README і на слайдах — лише те, що справді працює; плани позначені як плани.
- [ ] Числа — з виміру (команда, дані, версія), припущення позначені як припущення.

### Питання, які тобі поставлять { #defense-questions }

1. Хто вже користується? З ким ти говорив про проблему?
2. Чим це краще за те, що люди роблять зараз?
3. Скільки коштує один користувач (сервер, виклики LLM)?
4. Що буде, якщо сайт-джерело змінить верстку чи закриє RSS?
5. Що було найважчим і як ти це розв'язав?
6. Як ти знаєш, що код працює? Що саме перевіряють тести — і чого вони **не** перевіряють?
7. Що зробив би інакше, якби починав з нуля?

Структура відповіді: коротка пряма відповідь → один факт → що зробиш далі. «Не знаю, перевірю так-то» — сильна
відповідь; вигадана цифра — слабка, її перевірять.

**Офіційна документація:** [PostgreSQL: Full Text Search](https://www.postgresql.org/docs/current/textsearch.html) — `tsvector` і `tsquery`; [Query Parameter Models](https://fastapi.tiangolo.com/uk/tutorial/query-param-models/) — група параметрів однією моделлю.

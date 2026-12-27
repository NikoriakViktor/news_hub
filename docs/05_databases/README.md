---
title: "FastAPI і база даних: SQLAlchemy, сесії, Alembic"
description: "Як підключити базу даних до FastAPI: SQL для API, SQLAlchemy 2 async, сесія на запит, транзакції, Repository, пул з'єднань і міграції Alembic."
---

# FastAPI і база даних: SQLAlchemy, сесії, Alembic

**Коротко.** FastAPI не має власної бази чи ORM, тож частини збирають самі: драйвер передає запити, SQLAlchemy будує SQL і зв'язує рядки з об'єктами, сесія тримає транзакцію, а Alembic змінює схему. Ендпоінт отримує сесію через `Depends`.

SQLAlchemy 2 в асинхронному режимі, сесія і транзакція на запит, патерни Repository і Unit of Work, пул з'єднань, міграції Alembic.

## Сходи абстракцій { #ladder }

Почни з питання, яке треба вирішити. Драйвер передає запит базі, Core будує SQL, а ORM пов’язує рядки з об’єктами. Репозиторій дає операціям імена з предметної області. Його можна реалізувати й без ORM. `Depends` визначає, хто передасть залежність у функцію. Сам по собі він не виконує SQL. Нижче — один із варіантів поєднання цих інструментів у News Hub.

```mermaid
flowchart BT
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    L1["1 · sqlite3 / asyncpg<br>SQL рядком, кортежі"] --> L2["2 · SQLAlchemy Core<br>SQL з Python-виразів"]
    L2 --> L3["3 · SQLAlchemy ORM<br>рядок = об'єкт, сесія"]
    L3 --> L4["4 · Репозиторій<br>repo.latest(10)"]
    L4 --> L5["5 · FastAPI Depends<br>repo: RepoDep"]

    class L1 step
    class L2,L3 warning
    class L4 decision
    class L5 success
```

| Сходинка | Що пишеш | Що вона ховає | Де розібрано |
|---|---|---|---|
| 1. драйвер (`sqlite3`, `asyncpg`) | `conn.execute("SELECT … WHERE lang = ?", (lang,))` | лише мережу й протокол бази | [SQL запити для API](sql_for_api.md) |
| 2. SQLAlchemy Core | `select(news).where(news.c.lang == lang)` | текст SQL, різницю діалектів (`?` чи `%(lang_1)s`), передавання значень через параметри | [SQLAlchemy async](sqlalchemy_async.md#core-orm) |
| 3. SQLAlchemy ORM | `session.add(NewsRow(...))`, `row.title` | кортежі → об'єкти, `INSERT`/`UPDATE` зі змін атрибутів, транзакцію | [SQLAlchemy async](sqlalchemy_async.md), [транзакції](transactions_and_uow.md) |
| 4. Репозиторій | `await repo.latest(10)` | який саме запит потрібен; у тестах — що бази немає | [Repository](repository_pattern.md) |
| 5. `Depends` | `repo: RepoDep` | звідки взялись сесія й репозиторій для цього запиту | [Залежності](../03_fastapi_core/dependencies.md) |

Окремо від сходів — **Alembic**: він ховає не запити, а історію змін схеми ([Міграції](migrations.md)).

Кожен розділ частини іде за однією схемою: **спершу простий Python** (`sqlite3` зі стандартної бібліотеки, запуск) → **проблема** (що в ньому болить) → **як це вирішує** SQLAlchemy, патерн чи Alembic. Коли щось незрозуміло на верхній сходинці, спустись на одну нижче: там видно, що саме вона ховає.

## Розділи

| Розділ | Код | Стан |
|---|---|---|
| [SQL запити для API](sql_for_api.md) | — | готово |
| [Від Mapped до rollback](session_lab.md) | `examples/databases/session_lab.py` | готово |
| [SQLAlchemy async](sqlalchemy_async.md) | `steps/03_sqlalchemy_alembic/news_hub/db.py`, `tables.py` | готово |
| [Транзакції SQLAlchemy: commit, rollback і Unit of Work](transactions_and_uow.md) | — | готово |
| [Django ORM і SQLAlchemy — хто відповідає за запис](orm_architecture.md) | `examples/databases/orm_architecture.py` | готово |
| [Патерн Repository на Python: приклад із SQLAlchemy](repository_pattern.md) | — | готово |
| [Пул з'єднань SQLAlchemy: pool_size, max_overflow, помилки](connection_pool.md) | — | готово |
| [Міграції Alembic](migrations.md) | `steps/03_sqlalchemy_alembic/migrations/` | готово |

## На практиці — Zero to Hero

- [Крок 3. База даних: SQLAlchemy і Alembic](../tutorials/03_sqlalchemy_alembic/index.md) — `steps/03_sqlalchemy_alembic`
- Маршрут нотаток — [розділи 8–11](../notes_tutorial/08_raw_sql.md): ті самі сходи — сирий SQL, engine, ORM, міграції, — але синхронно і на SQLite.

Далі: [SQL запити для API](sql_for_api.md) — запити, індекси й обмеження, які ховаються під кожною сходинкою.

**Ще не обрав базу?** У книзі «Архітектура і патерни на Python»: [SQL, документи, граф чи вектори](https://nikoriak.dev/python-architecture-patterns/architecture/choose_database/) і [як спроєктувати таблиці](https://nikoriak.dev/python-architecture-patterns/architecture/schema_design/).

**Офіційна документація:** [SQL (Relational) Databases](https://fastapi.tiangolo.com/uk/tutorial/sql-databases/) — сесія на запит; [SQLAlchemy: ORM Quick Start](https://docs.sqlalchemy.org/en/21/orm/quickstart.html) — клас, сесія, запит; [Alembic: Tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html) — перша міграція.

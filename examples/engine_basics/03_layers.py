"""Шари SQLAlchemy Core під FastAPI: діалект, драйвер (DBAPI), пул — і той самий select() для SQLite і PostgreSQL.

Історія: Тарас шукав «Мол» і хотів знайти «молоко» (розділ 8). Дмитро дивиться, хто перекладає той самий пошук
у SQL для SQLite на своєму ноутбуці і для PostgreSQL на сервері (розділ 9).

Біль: локально застосунок працює на SQLite, на сервері — на PostgreSQL, а SQL у них різний
(ILIKE є лише в PostgreSQL, параметри ? проти %(name)s); писати SQL двічі — помилки. У Django
це ховає settings.DATABASES["default"]["ENGINE"]. SQLAlchemy: ендпоінт будує запит один раз
(select(...).where(...ilike(...))), а engine через свій діалект перекладає його для бази з
DATABASE_URL; драйвер (DBAPI) везе SQL у базу, пул тримає з'єднання між HTTP-запитами.
Межа: діалект не вирівнює поведінку баз — типи, CHECK, часові пояси й автонумерація різняться
(06_column_variants.py, 17_table_args.py), а пул треба підібрати: SQLite в пам'яті з пулом за
замовчуванням у FastAPI «губить» таблиці (блок 4).

Запуск:  python 03_layers.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 03_layers.py
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, insert, select
from sqlalchemy.dialects import postgresql, sqlite

from http_trace import URL, install, memory_sqlite, quiet, send, watch

engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)

# Schema / Types: опис таблиці
metadata_obj = MetaData()
notes = Table("notes", metadata_obj, Column("id", Integer, primary_key=True), Column("title", String(200)))


def search_stmt(q: str):
    """SQL Expression Language: запит як об'єкт Python — однаковий для будь-якої бази."""
    return select(notes.c.title).where(notes.c.title.ilike(f"%{q}%")).limit(5)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with quiet():                                                    # таблиця і три нотатки — SQL не друкуємо
        metadata_obj.drop_all(engine)
        metadata_obj.create_all(engine)
        with engine.begin() as conn:
            conn.execute(insert(notes), [{"title": "Купити молоко"}, {"title": "Молоко для кави"}, {"title": "Звіт"}])
    yield
    with quiet():
        metadata_obj.drop_all(engine)
    engine.dispose()


app = FastAPI(lifespan=lifespan)
install(app)


@app.get("/engine")
def engine_info() -> dict:
    """Що за engine у застосунку: пароль у repr замінено на ***."""
    return {
        "engine": repr(engine),
        "dialect": engine.dialect.name,
        "driver": engine.dialect.driver,
        "dbapi_module": engine.dialect.dbapi.__name__,
        "pool": type(engine.pool).__name__,
    }


@app.get("/notes/search")
def search(q: str) -> list[str]:
    """Django: Note.objects.filter(title__icontains=q)[:5]. SQL у журналі — від діалекту ЦІЄЇ бази."""
    with engine.connect() as conn:
        return list(conn.scalars(search_stmt(q)))


@app.get("/notes/search/sql")
def search_sql(q: str) -> dict:
    """Той самий select(), скомпільований для обох діалектів — без з'єднання з базою."""
    stmt = search_stmt(q)
    return {"sqlite": str(stmt.compile(dialect=sqlite.dialect())),
            "postgresql": str(stmt.compile(dialect=postgresql.psycopg.dialect()))}


with TestClient(app, raise_server_exceptions=False) as client:
    print("\n=== 1. Шари engine застосунку: діалект, драйвер, пул")
    send(client, "GET", "/engine")
    print("\n=== 2. Ендпоінт пошуку: SQL у журналі — для бази з DATABASE_URL")
    print("    нотатки: «Купити молоко», «Молоко для кави», «Звіт». lower() у SQLite знає лише латиницю — порівняй SQLite і PostgreSQL")
    send(client, "GET", "/notes/search?q=молоко")
    print("\n=== 3. Той самий select() для SQLite і PostgreSQL")
    r = send(client, "GET", "/notes/search/sql?q=молоко")
    print("\nSQLite:    ", r.json()["sqlite"])
    print("\nPostgreSQL:", r.json()["postgresql"])

print("\n=== 4. Пул для SQLite: які бувають і чому в FastAPI це важливо")
print("sqlite:///notes.db (файл)       →", type(create_engine("sqlite:///notes.db").pool).__name__)
print("sqlite:// (у пам'яті)           →", type(create_engine("sqlite://").pool).__name__, " — своє з'єднання (і своя база!) на кожен потік")
print("sqlite:// + poolclass=StaticPool →", type(create_engine("sqlite://", **memory_sqlite("sqlite://")).pool).__name__, " — одне з'єднання на всіх")

trap_engine = create_engine("sqlite://", echo=True)                 # пул за замовчуванням
watch(trap_engine)


@asynccontextmanager
async def trap_lifespan(app: FastAPI):
    print("    lifespan: create_all — у потоці event loop")
    with quiet():
        metadata_obj.create_all(trap_engine)
    yield


trap = FastAPI(lifespan=trap_lifespan)
install(trap)


@trap.get("/notes")
def trap_notes() -> list[str]:                                      # def → FastAPI виконує в іншому потоці
    with trap_engine.connect() as conn:
        return list(conn.scalars(select(notes.c.title)))


print("\nSQLite у пам'яті з пулом за замовчуванням: create_all у lifespan, а def-ендпоінт — в іншому потоці")
with TestClient(trap, raise_server_exceptions=False) as client:
    send(client, "GET", "/notes")

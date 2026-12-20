"""MetaData і Table у FastAPI: create_all у lifespan, insert() / select() в ендпоінтах замість рядків SQL.

Історія: Дмитро втомився від SQL рядками в API нотаток і описує таблицю notes один раз, як об'єкт (розділ 9).

Біль: у db_02_engine_text (розділ 9) кожен ендпоінт тримає SQL рядком — назва колонки з помилкою з'ясовується лише
під час запиту, а CREATE TABLE пишеш руками (у Django таблицю описує models.py, а створює migrate).
SQLAlchemy Core: таблиця — об'єкт Table у каталозі MetaData; lifespan викликає
metadata_obj.create_all(engine) (CREATE TABLE лише для таблиць, яких ще немає), ендпоінти будують
insert(notes_table) і select(notes_table.c.title) — SQL складає діалект.
Межа: create_all не змінює вже створену таблицю (нова колонка — це міграція, розділ 11), а insert()
зі списком словників бере набір колонок з ПЕРШОГО словника: ключ, якого там немає, мовчки губиться —
так буває з model_dump(exclude_unset=True) у POST (блок 3).

    metadata_obj   каталог таблиць: знає про кожну Table, яку в ньому описали
    Table(...)     опис таблиці: ім'я, колонки, типи, ключі
    create_all     CREATE TABLE для кожної таблиці каталогу, якої ще немає в базі

Запуск:  python 04_metadata.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 04_metadata.py
"""
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import Boolean, Column, Connection, Integer, MetaData, String, Table, create_engine, insert, select

from http_trace import DB_NAME, URL, install, memory_sqlite, quiet, send, watch

engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)

metadata_obj = MetaData()

notes_table = Table(
    "notes",
    metadata_obj,
    Column("id", Integer, primary_key=True),
    Column("title", String(200), nullable=False),
    Column("done", Boolean, nullable=False, default=False),
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with quiet():
        metadata_obj.drop_all(engine)                       # на випадок, якщо минулий запуск упав
    print("--- старт (lifespan): create_all — SQLAlchemy сам пише CREATE TABLE")
    metadata_obj.create_all(engine)
    yield
    print("\n--- зупинка (lifespan): drop_all")
    metadata_obj.drop_all(engine)
    engine.dispose()


app = FastAPI(lifespan=lifespan)
install(app)


def get_connection() -> Iterator[Connection]:
    with engine.connect() as conn:
        yield conn


ConnDep = Annotated[Connection, Depends(get_connection)]


class NoteIn(BaseModel):
    title: str
    done: bool = False


@app.post("/notes/bulk", status_code=201)
def create_many(notes: list[NoteIn], conn: ConnDep) -> dict:
    """Django: Note.objects.bulk_create([...]). Ключі кожного словника — лише ті поля, що прийшли в JSON."""
    rows = [n.model_dump(exclude_unset=True) for n in notes]
    print("    словники для insert():", rows)
    conn.execute(insert(notes_table), rows)
    conn.commit()
    return {"inserted": len(rows)}


@app.post("/notes/bulk-full", status_code=201)
def create_many_full(notes: list[NoteIn], conn: ConnDep) -> dict:
    """Те саме, але model_dump() без exclude_unset: однакові ключі в кожному словнику."""
    rows = [n.model_dump() for n in notes]
    print("    словники для insert():", rows)
    conn.execute(insert(notes_table), rows)
    conn.commit()
    return {"inserted": len(rows)}


@app.get("/notes")
def list_notes(conn: ConnDep, done: bool | None = None) -> list[dict]:
    """Django: Note.objects.filter(done=False).values("id", "title", "done")."""
    stmt = select(notes_table.c.id, notes_table.c.title, notes_table.c.done).order_by(notes_table.c.id)
    if done is not None:
        stmt = stmt.where(notes_table.c.done.is_(done))
    return [dict(r) for r in conn.execute(stmt).mappings()]


print(f"=== база: {DB_NAME}")
print("--- каталог:", list(metadata_obj.tables), "| колонки:", notes_table.c.keys())
with TestClient(app, raise_server_exceptions=False) as client:
    print("\n=== 1. insert(): однакові ключі в кожному словнику")
    send(client, "POST", "/notes/bulk-full", json=[{"title": "Купити молоко"}, {"title": "Вивчити FastAPI", "done": True}])
    print("\n=== 2. select().where(...) замість рядка SQL")
    send(client, "GET", "/notes?done=false")
    print("\n=== 3. Пастка: exclude_unset → у першому словнику немає done, і done=True другого губиться")
    send(client, "POST", "/notes/bulk", json=[{"title": "Подзвонити мамі"}, {"title": "Здати звіт", "done": True}])
    send(client, "GET", "/notes")

"""echo=True у FastAPI: який SQL пішов у базу на КОЖЕН HTTP-запит.

Історія: Дмитро переносить API нотаток для сім'ї (мама Олена, друг Тарас) з пам'яті в базу (розділ 9) і хоче
бачити, що кожен запит до API робить з базою.

Біль: ендпоінт повернув не те або повільний, а що він зробив з базою — не видно (у Django
SQL видно лише з DEBUG=True і логером django.db.backends, і без BEGIN/COMMIT). SQLAlchemy:
create_engine(url, echo=True) друкує кожен SQL, параметри окремо від тексту, BEGIN і COMMIT/ROLLBACK —
і стає видно, що з'єднання завжди в транзакції: GET без commit() закінчується ROLLBACK, POST з commit() — COMMIT.
Межа: echo — для розробки (у продакшні echo=False: журнал великий, і в ньому дані користувачів);
він показує SQL, але не каже, чи запит добрий: N+1 і зайві SELECT шукаєш сам (див. 09_loading.py).

Запуск:  python 01_sync_echo.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 01_sync_echo.py
"""
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import Connection, create_engine, text

from http_trace import DB_NAME, URL, install, memory_sqlite, send, watch

engine = create_engine(                 # ОДИН engine на весь застосунок: створюється під час імпорту
    URL,
    echo=True,           # друкувати SQL; у продакшні — False
    # pool_size=5,       # скільки з'єднань пул тримає відкритими (до SQLite в пам'яті не застосовується)
    # max_overflow=10,   # скільки ще можна відкрити понад pool_size у пік
    **memory_sqlite(URL),
)
watch(engine)


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("--- старт застосунку (lifespan): перше з'єднання engine, таблиця")
    with engine.begin() as conn:                                  # begin(): COMMIT наприкінці блоку
        conn.execute(text("CREATE TABLE notes (id INTEGER PRIMARY KEY, title VARCHAR(200))"))
        conn.execute(text("INSERT INTO notes (id, title) VALUES (1, 'Вивчити FastAPI')"))
    yield
    print("\n--- зупинка застосунку (lifespan): прибрати таблицю, закрити пул")
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE notes"))
    engine.dispose()


app = FastAPI(lifespan=lifespan)
install(app)


def get_connection() -> Iterator[Connection]:
    """З'єднання з пулу на один запит (як get_connection у db_02_engine_text, розділ 9). Django робить це сам."""
    with engine.connect() as conn:                                # кінець блоку без commit() → ROLLBACK
        yield conn


ConnDep = Annotated[Connection, Depends(get_connection)]


class NoteIn(BaseModel):
    id: int
    title: str


@app.get("/notes")
def list_notes(conn: ConnDep) -> list[dict]:
    """Django: Note.objects.values("id", "title"). Лише читання — commit() не викликаємо."""
    rows = conn.execute(text("SELECT id, title FROM notes ORDER BY id")).mappings().all()
    return [dict(r) for r in rows]


@app.post("/notes", status_code=201)
def create_note(note: NoteIn, conn: ConnDep) -> dict:
    """Django: Note.objects.create(...). Параметри :id, :title — echo покаже їх окремо від SQL."""
    conn.execute(text("INSERT INTO notes (id, title) VALUES (:id, :title)"), note.model_dump())
    conn.commit()                                                  # без нього — ROLLBACK, нотатки не буде
    return note.model_dump()


print(f"=== база: {DB_NAME}")
with TestClient(app, raise_server_exceptions=False) as client:   # with: FastAPI виконує lifespan
    print("\n=== 1. GET: читання → BEGIN (implicit) … ROLLBACK")
    send(client, "GET", "/notes")
    print("\n=== 2. POST: запис з параметрами → BEGIN … INSERT … COMMIT")
    send(client, "POST", "/notes", json={"id": 2, "title": "Купити молоко"})
    print("\n=== 3. Ще раз GET: той самий SQL уже з кешу (cached since …), і знову BEGIN … ROLLBACK")
    send(client, "GET", "/notes")

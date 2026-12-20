"""sessionmaker і async_sessionmaker у FastAPI: залежність get_session з фабрики, налаштованої один раз.

Історія: Дмитро помічає, що пише Session(engine, expire_on_commit=False) у кожному ендпоінті API нотаток,
і збирає налаштування в одну фабрику (розділи 10, 11+).

Біль: кожен ендпоінт пише Session(engine, expire_on_commit=False) сам — хтось забуде налаштування,
і після commit() з'являється зайвий SELECT (блок 2), або сесію відкривають, але не закривають. У Django
з'єднання й транзакцію на запит дає фреймворк. SQLAlchemy: SessionLocal = sessionmaker(engine, ...) —
фабрика з налаштуваннями; get_session робить «with SessionLocal() as session: yield session», і FastAPI
дає кожному запиту нову сесію через Depends(get_session) (для async — async_sessionmaker і AsyncSession).
Межа: фабрика не вирішує, ДЕ буде commit() — це робить ендпоінт; а одне ім'я для фабрики і сесії
(«with session() as session») ламає залежність: TypeError або UnboundLocalError на кожному запиті (блок 4).

    Session(engine)                   одна сесія, налаштування — щоразу вручну
    SessionLocal = sessionmaker(engine, expire_on_commit=False)
    SessionLocal()                    нова сесія з тими самими налаштуваннями
    async_sessionmaker(async_engine)  те саме для async: async with … / await

Запуск:  python 05_sessionmaker.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 05_sessionmaker.py
"""
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict
from sqlalchemy import String, create_engine, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from http_trace import DB_NAME, cleanup, install, quiet, send, shared_urls, watch

sync_url, async_url = shared_urls()     # sync і async engine бачать ОДНУ базу (для SQLite — файл, а не пам'ять)

sync_engine = create_engine(sync_url, echo=True)
async_engine = create_async_engine(async_url, echo=True)
watch(sync_engine)
watch(async_engine)

SessionLocal = sessionmaker(sync_engine, expire_on_commit=False)          # фабрика: створюється один раз
AsyncSessionLocal = async_sessionmaker(async_engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))


class NoteIn(BaseModel):
    title: str


class NoteOut(NoteIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


@asynccontextmanager
async def lifespan(app: FastAPI):
    with quiet():
        Base.metadata.drop_all(sync_engine)
        Base.metadata.create_all(sync_engine)
    yield
    with quiet():
        Base.metadata.drop_all(sync_engine)
    sync_engine.dispose()
    await async_engine.dispose()


app = FastAPI(lifespan=lifespan)
install(app)


def get_session() -> Iterator[Session]:
    """Нова сесія на кожен запит; після відповіді with закриває її (незбережене відкотиться)."""
    with SessionLocal() as session:
        yield session


def get_plain_session() -> Iterator[Session]:
    """Без фабрики: Session(engine) — expire_on_commit=True за замовчуванням."""
    with Session(sync_engine) as session:
        yield session


async def get_async_session() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
PlainSessionDep = Annotated[Session, Depends(get_plain_session)]
AsyncSessionDep = Annotated[AsyncSession, Depends(get_async_session)]


@app.get("/factory")
def factory_info(session: SessionDep, plain: PlainSessionDep) -> dict:
    return {"Session(engine)": type(plain).__name__, "SessionLocal()": type(session).__name__,
            "expire_on_commit": {"Session(engine)": plain.expire_on_commit, "SessionLocal()": session.expire_on_commit}}


@app.post("/notes", status_code=201)
def create_note(data: NoteIn, session: SessionDep) -> NoteOut:
    """Django: Note.objects.create(title=...). Після commit() поля читаються з пам'яті."""
    note = Note(title=data.title)
    session.add(note)
    session.commit()
    return NoteOut.model_validate(note)


@app.post("/notes/plain", status_code=201)
def create_note_plain(data: NoteIn, session: PlainSessionDep) -> NoteOut:
    """Те саме з Session(engine): після commit() об'єкт «протух» — NoteOut читає поля → ще один SELECT."""
    note = Note(title=data.title)
    session.add(note)
    session.commit()
    return NoteOut.model_validate(note)


@app.get("/notes/async")
async def list_notes_async(session: AsyncSessionDep) -> list[NoteOut]:
    notes = (await session.scalars(select(Note).order_by(Note.id))).all()
    return [NoteOut.model_validate(n) for n in notes]


print(f"=== база: {DB_NAME}")
with TestClient(app, raise_server_exceptions=False) as client:
    print("\n=== 1. Session(engine) і SessionLocal() — однакові сесії, різні налаштування")
    send(client, "GET", "/factory")
    print("\n=== 2. POST через get_session (SessionLocal, expire_on_commit=False) і через Session(engine)")
    send(client, "POST", "/notes", json={"title": "Купити молоко"})
    send(client, "POST", "/notes/plain", json={"title": "Вивчити FastAPI"})
    print("\n=== 3. async def + Depends(get_async_session) з async_sessionmaker")
    send(client, "GET", "/notes/async")


print("\n=== 4. Пастка: те саме ім'я для фабрики і сесії")
broken = FastAPI()
install(broken)

session = sessionmaker(sync_engine)
with quiet(), session() as session:     # «перевірити з'єднання під час старту»; після цього рядка session — вже сесія
    pass


def get_session_module_name() -> Iterator[Session]:
    with session() as s:                # session тут — сесія з рядка вище, а не фабрика
        yield s


def get_session_same_name() -> Iterator[Session]:
    with session() as session:          # Python бачить присвоєння → session у функції локальна, ще порожня
        yield session


@broken.get("/a")
def a(s: Annotated[Session, Depends(get_session_module_name)]) -> dict:
    return {"ok": True}


@broken.get("/b")
def b(s: Annotated[Session, Depends(get_session_same_name)]) -> dict:
    return {"ok": True}


with TestClient(broken, raise_server_exceptions=False) as client:
    send(client, "GET", "/a")
    send(client, "GET", "/b")

cleanup()

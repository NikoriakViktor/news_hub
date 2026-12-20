"""Стратегія завантаження в моделі (lazy=...) і contains_eager — що вони роблять зі списковим ендпоінтом, sync і async.

Історія: Через тиждень Дмитро помічає, що пише selectinload у кожному запиті до записників, і переносить
стратегію в модель. А Тарас просить картку записника лише з закріпленими нотатками (розділ 11+).

Біль: options(selectinload(...)) треба не забути в КОЖНОМУ ендпоінті, а забули — тихий N+1 (sync) або
500 з MissingGreenlet (async: AsyncSession не вміє лінивого SELECT під час серіалізації відповіді).
А ендпоінт «записники з лише закріпленими нотатками» з join + where віддає… усі нотатки, бо колекцію
заповнює не твій JOIN. У Django аналогів у моделі немає — лише select_related/prefetch_related у запиті
(і Prefetch(queryset=...) для фільтра). SQLAlchemy: relationship(lazy="selectin" / "joined") — стратегія
за замовчуванням у моделі; lazy="raise" — звернення без явного завантаження одразу дає помилку (зручно
для async: замість MissingGreenlet — зрозуміле повідомлення); options(contains_eager(...)) — колекцію
заповнює ТВІЙ join разом з фільтром. Межа: lazy="joined" на колекції з простим select() ламає .scalars().all()
(потрібен .unique()); contains_eager не перезаписує колекцію, вже завантажену в цій сесії
(потрібен populate_existing=True), а записники без жодної закріпленої нотатки JOIN просто відкидає.

    relationship(lazy="select")    за замовчуванням: SELECT при першому звертанні (N+1)
    relationship(lazy="selectin")  завжди другим запитом з IN (…) — без options() у кожному запиті
    relationship(lazy="joined")    завжди LEFT OUTER JOIN
    relationship(lazy="raise")     звернення без явного завантаження → помилка (зручно для async)
    options(contains_eager(...))   колекцію заповнює ТВІЙ join — разом з його фільтром

Запуск:  python 15_lazy_contains_eager.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 15_lazy_contains_eager.py
"""
import warnings
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict
from sqlalchemy import ForeignKey, String, create_engine, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import (DeclarativeBase, Mapped, Session, contains_eager, mapped_column, relationship,
                            selectinload, sessionmaker)

from http_trace import ASYNC_URL, DB_NAME, URL, install, memory_sqlite, quiet, send, watch

engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def build(lazy: str):
    class Base(DeclarativeBase):
        pass

    class Notebook(Base):
        __tablename__ = "notebooks"
        id: Mapped[int] = mapped_column(primary_key=True)
        title: Mapped[str] = mapped_column(String(50))
        notes: Mapped[list["Note"]] = relationship(back_populates="notebook", lazy=lazy, order_by="Note.id")

    class Note(Base):
        __tablename__ = "notes"
        id: Mapped[int] = mapped_column(primary_key=True)
        title: Mapped[str] = mapped_column(String(50))
        is_pinned: Mapped[bool] = mapped_column(default=False)
        notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id"))
        notebook: Mapped["Notebook | None"] = relationship(back_populates="notes")

    return Base, Notebook, Note


def seed(Notebook, Note) -> list:
    return [
        Notebook(title="Робота", notes=[Note(title="Звіт", is_pinned=True), Note(title="Дзвінок"),
                                       Note(title="План", is_pinned=True)]),
        Notebook(title="Дім", notes=[Note(title="Купити молоко")]),
    ]


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    title: str


class NotebookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    title: str
    notes: list[NoteOut]                   # серіалізація звертається до notebook.notes


def make_app(lazy: str) -> FastAPI:
    Base, Notebook, Note = build(lazy)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with quiet():
            Base.metadata.drop_all(engine)
            Base.metadata.create_all(engine)
            with SessionLocal() as s:
                s.add_all(seed(Notebook, Note))
                s.commit()
        yield
        with quiet():
            Base.metadata.drop_all(engine)

    app = FastAPI(lifespan=lifespan)
    install(app)

    def get_session() -> Iterator[Session]:
        with SessionLocal() as session:
            yield session

    SessionDep = Annotated[Session, Depends(get_session)]
    pinned_query = (select(Notebook).join(Notebook.notes).where(Note.is_pinned)
                    .options(contains_eager(Notebook.notes)))

    @app.get("/notebooks")
    def notebooks(session: SessionDep) -> list[NotebookOut]:
        """Просто select(Notebook) — як завантажити notes, вирішує lazy=... у моделі."""
        return session.scalars(select(Notebook)).all()

    @app.get("/notebooks/pinned")
    def notebooks_pinned(session: SessionDep) -> list[NotebookOut]:
        """Django: Notebook.objects.prefetch_related(Prefetch("notes", Note.objects.filter(is_pinned=True)))."""
        return session.execute(pinned_query).unique().scalars().all()

    @app.get("/notebooks/pinned-no-contains-eager")
    def notebooks_pinned_plain(session: SessionDep) -> list[NotebookOut]:
        return session.execute(select(Notebook).join(Notebook.notes).where(Note.is_pinned)).unique().scalars().all()

    @app.get("/notebooks/{nb_id}/pinned-after-full")
    def pinned_after_full(nb_id: int, session: SessionDep, populate_existing: bool = False) -> dict:
        """У тій самій сесії спершу повні notes, потім contains_eager з фільтром."""
        work = session.get(Notebook, nb_id)
        full = [n.title for n in work.notes]
        q = pinned_query.execution_options(populate_existing=True) if populate_existing else pinned_query
        session.execute(q).unique().scalars().all()
        return {"спершу повні notes": full, "після contains_eager з фільтром": [n.title for n in work.notes]}

    return app


print(f"=== база: {DB_NAME}")
for lazy in ("select", "selectin", "joined", "raise"):
    print(f'\n=== lazy="{lazy}", ендпоінт робить просто select(Notebook)')
    with TestClient(make_app(lazy), raise_server_exceptions=False) as client:
        send(client, "GET", "/notebooks")

print("\n=== contains_eager: колекцію заповнює твій JOIN з фільтром (модель з lazy=\"select\")")
with TestClient(make_app("select"), raise_server_exceptions=False) as client:
    print("\n--- join + where(Note.is_pinned) + contains_eager")
    send(client, "GET", "/notebooks/pinned")
    print("\n--- той самий join БЕЗ contains_eager")
    send(client, "GET", "/notebooks/pinned-no-contains-eager")
    print("\n=== Пастка: колекція вже завантажена в цій сесії")
    send(client, "GET", "/notebooks/1/pinned-after-full")
    send(client, "GET", "/notebooks/1/pinned-after-full?populate_existing=true")
engine.dispose()


# ── async: AsyncSession і лінивий SELECT ─────────────────────────────────────
# Після MissingGreenlet драйвер лишає незапущену корутину, і Python друкує «coroutine … was never awaited»
# щоразу в іншому місці коду бібліотек. Це той самий збій, що й MissingGreenlet нижче, — попередження не друкуємо.
warnings.filterwarnings("ignore", message="coroutine .* was never awaited", category=RuntimeWarning)
async_engine = create_async_engine(ASYNC_URL, echo=True)
watch(async_engine)
AsyncSessionLocal = async_sessionmaker(async_engine, expire_on_commit=False)


def make_async_app(lazy: str) -> FastAPI:
    Base, Notebook, Note = build(lazy)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with quiet():
            async with async_engine.begin() as conn:
                await conn.run_sync(Base.metadata.drop_all)
                await conn.run_sync(Base.metadata.create_all)
            async with AsyncSessionLocal() as s:
                s.add_all(seed(Notebook, Note))
                await s.commit()
        yield
        with quiet():
            async with async_engine.begin() as conn:
                await conn.run_sync(Base.metadata.drop_all)
        await async_engine.dispose()       # з'єднання async-пулу прив'язані до event loop цього застосунку

    app = FastAPI(lifespan=lifespan)
    install(app)

    async def get_session() -> AsyncIterator[AsyncSession]:
        async with AsyncSessionLocal() as session:
            yield session

    SessionDep = Annotated[AsyncSession, Depends(get_session)]

    @app.get("/notebooks")
    async def notebooks(session: SessionDep) -> list[NotebookOut]:
        return (await session.scalars(select(Notebook))).all()

    @app.get("/notebooks/selectin")
    async def notebooks_selectin(session: SessionDep) -> list[NotebookOut]:
        return (await session.scalars(select(Notebook).options(selectinload(Notebook.notes)))).all()

    return app


print("\n=== async: AsyncSession, той самий select(Notebook) без явного завантаження")
for lazy in ("select", "raise"):
    print(f'\n--- lazy="{lazy}"')
    with TestClient(make_async_app(lazy), raise_server_exceptions=False) as client:
        send(client, "GET", "/notebooks")
        if lazy == "raise":
            print("\n--- lazy=\"raise\" + options(selectinload(...)) у запиті")
            send(client, "GET", "/notebooks/selectin")

"""API нотаток: FastAPI + SQLite (SQLAlchemy async). Бот — лише клієнт цього API.

Нотатка належить чату Telegram (chat_id). Чужу нотатку не видно: 404, ніби її немає.
Захист — один спільний ключ у заголовку X-API-Key (змінна NOTES_API_KEY): так API знає, що питає наш бот,
а не будь-хто з мережі. Це найпростіший чесний захист; повна версія — токени й ролі — у кроці безпеки книги.
"""
import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import BigInteger, DateTime, String, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class NoteRow(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)     # id чату в Telegram буває довшим за 32 біти
    text: Mapped[str] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Старт: база з NOTES_DB, таблиці (create_all — без міграцій, для розминки досить), ключ з NOTES_API_KEY."""
    engine = create_async_engine(os.getenv("NOTES_DB", "sqlite+aiosqlite:///notes.db"))
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    app.state.sessions = async_sessionmaker(engine, expire_on_commit=False)
    app.state.api_key = os.getenv("NOTES_API_KEY", "")
    yield
    await engine.dispose()


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as session:
        yield session
        await session.commit()


def check_key(request: Request, x_api_key: Annotated[str | None, Header()] = None) -> None:
    """Немає ключа → 401; не той → 403. compare_digest — порівняння без підказки за часом відповіді."""
    if not x_api_key:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="потрібен заголовок X-API-Key")
    if not request.app.state.api_key or not secrets.compare_digest(x_api_key, request.app.state.api_key):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="ключ не підходить")


app = FastAPI(title="Нотатки", lifespan=lifespan, dependencies=[Depends(check_key)])
# scope="function": COMMIT — до відповіді, а не після неї (наступний запит уже бачить зміни)
SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
ChatId = Annotated[int, Query(description="id чату Telegram — чиї нотатки")]
KEY_ERRORS: dict[int | str, dict[str, str]] = {401: {"description": "Немає X-API-Key"},
                                                403: {"description": "Не той X-API-Key"}}
NOT_FOUND: dict[int | str, dict[str, str]] = {**KEY_ERRORS, 404: {"description": "Нотатки немає (або вона чужа)"}}


class NoteIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)    # «   » — це порожній текст → 422
    chat_id: int = Field(description="id чату Telegram")
    text: str = Field(min_length=1, max_length=1000, description="текст нотатки")


class NotePatch(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1000, description="новий текст")


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)        # будується з NoteRow
    id: int
    chat_id: int
    text: str
    created_at: datetime


async def own_note(session: AsyncSession, note_id: int, chat_id: int) -> NoteRow:
    """Нотатка цього чату або 404 — і коли її немає, і коли вона чужа."""
    row = await session.get(NoteRow, note_id)
    if row is None or row.chat_id != chat_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"нотатки {note_id} немає")
    return row


@app.post("/api/notes", response_model=NoteOut, status_code=201, summary="Нова нотатка", responses=KEY_ERRORS,
          description="Тіло: `{\"chat_id\": 1001, \"text\": \"…\"}`. Успіх — `201` і заголовок `Location`.")
async def create_note(body: NoteIn, session: SessionDep, response: Response) -> NoteRow:
    row = NoteRow(chat_id=body.chat_id, text=body.text)
    session.add(row)
    await session.flush()                                   # INSERT зараз — щоб знати id для Location
    await session.refresh(row)
    response.headers["Location"] = f"/api/notes/{row.id}"
    return row


@app.get("/api/notes", response_model=list[NoteOut], summary="Нотатки чату", responses=KEY_ERRORS,
         description="Нотатки одного чату, спершу найновіші; `limit` — скільки віддати (1–50).")
async def list_notes(chat_id: ChatId, session: SessionDep,
                     limit: Annotated[int, Query(ge=1, le=50)] = 20) -> list[NoteRow]:
    rows = await session.scalars(select(NoteRow).where(NoteRow.chat_id == chat_id)
                                 .order_by(NoteRow.id.desc()).limit(limit))
    return list(rows)


@app.patch("/api/notes/{note_id}", response_model=NoteOut, summary="Змінити текст", responses=NOT_FOUND,
           description="Тіло: `{\"text\": \"…\"}`; `chat_id` — у query. Чужа нотатка → `404`.")
async def update_note(note_id: int, chat_id: ChatId, body: NotePatch, session: SessionDep) -> NoteRow:
    row = await own_note(session, note_id, chat_id)
    row.text = body.text
    return row


@app.delete("/api/notes/{note_id}", status_code=204, summary="Видалити нотатку", responses=NOT_FOUND,
            description="Успіх — `204` без тіла. Чужа нотатка → `404`.")
async def delete_note(note_id: int, chat_id: ChatId, session: SessionDep) -> Response:
    await session.delete(await own_note(session, note_id, chat_id))
    return Response(status_code=204)

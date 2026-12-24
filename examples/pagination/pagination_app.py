"""Нотатки й коментарі до них: фільтр, сортування з білим списком, skip/limit і курсор, вкладений ресурс.

    python pagination_demo.py        # сценарії й виміри
"""
import base64
import json
import os
from collections.abc import Iterator
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import ForeignKey, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

engine = create_engine(os.getenv("DB_URL", "sqlite:///pagination.db"))   # файл, а не :memory: — див. «Методи HTTP»


class Base(DeclarativeBase):
    pass


class NoteRow(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(100))
    done: Mapped[bool] = mapped_column(default=False, index=True)


class CommentRow(Base):
    __tablename__ = "comments"
    id: Mapped[int] = mapped_column(primary_key=True)
    note_id: Mapped[int] = mapped_column(ForeignKey("notes.id"), index=True)
    text: Mapped[str] = mapped_column(String(500))


class Note(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    done: bool


class Comment(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    note_id: int
    text: str


class Page(BaseModel):
    items: list[Note]
    next_cursor: str | None          # None — це остання сторінка


def get_db() -> Iterator[Session]:
    with Session(engine) as session:
        yield session


Db = Annotated[Session, Depends(get_db)]
app = FastAPI(title="Нотатки")
SORT_COLUMNS = {"id": NoteRow.id, "title": NoteRow.title}               # білий список полів для сортування


@app.get("/notes")
def list_notes(
    db: Db,
    done: bool | None = None,
    sort: Literal["id", "-id", "title", "-title"] = "-id",               # «-» — за спаданням
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
) -> list[Note]:
    column = SORT_COLUMNS[sort.lstrip("-")]
    order = column.desc() if sort.startswith("-") else column.asc()
    tiebreak = NoteRow.id.desc() if sort.startswith("-") else NoteRow.id.asc()  # однакові title — порядок за id
    stmt = select(NoteRow).order_by(order, tiebreak).offset(skip).limit(limit)
    if done is not None:
        stmt = stmt.where(NoteRow.done == done)
    return [Note.model_validate(row) for row in db.scalars(stmt)]


def encode_cursor(note: NoteRow) -> str:
    return base64.urlsafe_b64encode(json.dumps({"id": note.id}).encode()).decode()


def decode_cursor(cursor: str) -> int:
    try:
        return int(json.loads(base64.urlsafe_b64decode(cursor))["id"])
    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(400, "недійсний cursor") from error


@app.get("/notes/feed")                        # оголошено ПЕРЕД /notes/{note_id}/…: «feed» — не номер нотатки
def feed(
    db: Db,
    cursor: str | None = None,
    done: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
) -> Page:
    """Новіші першими. Курсор — «після якого запису продовжити», а не «скільки пропустити»."""
    stmt = select(NoteRow).order_by(NoteRow.id.desc()).limit(limit + 1)     # +1: чи є наступна сторінка
    if cursor:
        stmt = stmt.where(NoteRow.id < decode_cursor(cursor))     # «після» = id менший за останній показаний
    if done is not None:
        stmt = stmt.where(NoteRow.done == done)
    rows = list(db.scalars(stmt))
    items, more = rows[:limit], len(rows) > limit
    return Page(items=[Note.model_validate(row) for row in items],
                next_cursor=encode_cursor(items[-1]) if more else None)


@app.get("/notes/{note_id}/comments/{comment_id}")
def get_comment(note_id: int, comment_id: int, db: Db) -> Comment:
    comment = db.scalar(select(CommentRow).where(CommentRow.id == comment_id, CommentRow.note_id == note_id))
    if comment is None:                        # чужий коментар — теж 404, а не дані іншої нотатки
        raise HTTPException(404, f"Коментар {comment_id} не знайдено")
    return Comment.model_validate(comment)

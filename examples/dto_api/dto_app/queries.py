"""Запити, які одразу повертають DTO (як SyncORM.convert_workers_to_dto у поширеному прикладі)."""
from sqlalchemy import Integer, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, contains_eager, joinedload, selectinload

from .models import Note, Notebook
from .schemas import NoteDTO, NoteRelDTO, NotebookRelDTO, NotebookStatsDTO


def notebooks_with_notes(session: Session) -> list[NotebookRelDTO]:
    """1 записник → N нотаток: selectinload, 2 запити на будь-яку кількість записників."""
    rows = session.scalars(select(Notebook).options(selectinload(Notebook.notes)).order_by(Notebook.id)).all()
    return [NotebookRelDTO.model_validate(nb) for nb in rows]


def notebooks_lazy(session: Session) -> list[NotebookRelDTO]:
    """Те саме без selectinload — щоб побачити N+1 у лічильнику SQL."""
    rows = session.scalars(select(Notebook).order_by(Notebook.id)).all()
    return [NotebookRelDTO.model_validate(nb) for nb in rows]


def notes_with_notebook(session: Session) -> list[NoteRelDTO]:
    """N нотаток → 1 записник: joinedload, 1 запит."""
    rows = session.scalars(select(Note).options(joinedload(Note.notebook)).order_by(Note.id)).all()
    return [NoteRelDTO.model_validate(n) for n in rows]


def notebooks_last_notes(session: Session, limit: int) -> list[NotebookRelDTO]:
    """У кожному записнику лише `limit` останніх нотаток: корельований підзапит + contains_eager."""
    last_ids = (
        select(Note.id)
        .where(Note.notebook_id == Notebook.id)
        .order_by(Note.id.desc())
        .limit(limit)
        .scalar_subquery()
        .correlate(Notebook)
    )
    query = (
        select(Notebook)
        .join(Note, Note.id.in_(last_ids))
        .options(contains_eager(Notebook.notes))
        .order_by(Notebook.id, Note.id)
    )
    rows = session.execute(query).unique().scalars().all()
    return [NotebookRelDTO.model_validate(nb) for nb in rows]


def notebook_stats(session: Session) -> list[NotebookStatsDTO]:
    """Агрегат: Row з label → DTO."""
    query = (
        select(
            Notebook.title,
            func.count(Note.id).label("notes_count"),
            func.sum(Note.done.cast(Integer)).label("done_count"),
            func.avg(Note.priority).label("avg_priority"),
        )
        .join(Notebook.notes)
        .group_by(Notebook.id)
        .order_by(Notebook.id)
    )
    return [NotebookStatsDTO.model_validate(row, from_attributes=True) for row in session.execute(query).all()]


def add_note(session: Session, data) -> NoteDTO | None:
    """Нова нотатка або None, якщо записника з таким notebook_id немає (база відхилила зовнішній ключ)."""
    note = Note(**data.model_dump())
    session.add(note)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return None
    return NoteDTO.model_validate(note)

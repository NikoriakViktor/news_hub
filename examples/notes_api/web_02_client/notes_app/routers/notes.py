"""Роутер нотаток: усі ендпоінти /notes в одному місці.

APIRouter — «міні-застосунок» для однієї теми. Спільне для всіх його ендпоінтів
записано ОДИН раз у APIRouter(...):
    prefix="/notes"   — кожен шлях нижче починається з /notes ("" → /notes, "/{note_id}" → /notes/{note_id});
    tags=["notes"]    — група в /docs.
main.py підключає його рядком app.include_router(notes.router).

Тип відповіді — в анотації функції (-> Note, -> list[Note]): FastAPI за ним перевіряє,
фільтрує, документує і серіалізує відповідь. response_model= потрібен лише тоді,
коли функція повертає щось інше, ніж бачить клієнт (як у кроці 7).
"""
from fastapi import APIRouter

from ..dependencies import NoteDep, StorageDep
from ..request_log import log_step
from ..schemas import Note, NoteCreate, NoteStats, NoteUpdate, PageParams

router = APIRouter(prefix="/notes", tags=["notes"])


@router.get("", summary="Список нотаток")
def list_notes(storage: StorageDep, page: PageParams, search: str = "", done: bool | None = None) -> list[Note]:
    """Нотатки з пошуком, фільтром і сторінкою. Залежить від: get_storage. skip/limit — модель Pagination."""
    log_step("ендпоінт list_notes", page=page, search=search, done=done)
    return storage.list(search=search, done=done, skip=page.skip, limit=page.limit)


@router.get("/stats", summary="Статистика нотаток")
def notes_stats(storage: StorageDep) -> NoteStats:
    """Скільки нотаток у поточного користувача: усього, виконаних, невиконаних. Оголошено ПЕРЕД /{note_id}."""
    log_step("ендпоінт notes_stats")
    return storage.stats()


@router.get("/{note_id}", summary="Одна нотатка")
def get_note(note: NoteDep) -> Note:
    """Нотатка за id. Залежить від: get_note_or_404 ← get_storage. Немає — 404."""
    log_step("ендпоінт get_note", note=note)
    return note


@router.post("", status_code=201, summary="Створити нотатку")
def create_note(note: NoteCreate, storage: StorageDep) -> Note:
    """Створює нотатку з новим id. Залежить від: get_storage. Порожній title → 422."""
    log_step("ендпоінт create_note", note=note)
    return storage.create(note)


@router.patch("/{note_id}", summary="Змінити нотатку")
def update_note(changes: NoteUpdate, note: NoteDep, storage: StorageDep) -> Note:
    """Змінює лише поля з тіла. Залежить від: get_note_or_404 ← get_storage."""
    log_step("ендпоінт update_note", changes=changes, note=note)
    return storage.update(note.id, changes.model_dump(exclude_unset=True))


@router.delete("/{note_id}", status_code=204, summary="Видалити нотатку")
def delete_note(note: NoteDep, storage: StorageDep) -> None:
    """Видаляє нотатку. Залежить від: get_note_or_404 ← get_storage."""
    log_step("ендпоінт delete_note", note=note)
    storage.delete(note.id)

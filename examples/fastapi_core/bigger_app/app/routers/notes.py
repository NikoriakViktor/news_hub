"""Усе про нотатки: префікс і тег один раз — на роутері."""
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/notes", tags=["notes"])

NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
}


@router.get("")
def list_notes() -> list[dict]:
    return list(NOTES.values())


@router.get("/{note_id}")
def get_note(note_id: int) -> dict:
    if note_id not in NOTES:
        raise HTTPException(404, f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]

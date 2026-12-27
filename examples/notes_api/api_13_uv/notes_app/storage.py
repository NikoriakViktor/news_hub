"""Сховище нотаток: усе, що стосується зберігання, — в одному класі.

Ендпоінти не знають, що всередині словник. Захочемо базу даних (кроки db_01–db_04) —
перепишемо лише цей файл і get_storage, а роутер не зміниться.
"""
from collections.abc import Iterator

from .request_log import log_step
from .schemas import Note, NoteCreate


class NoteStorage:
    """Нотатки в пам'яті процесу: id → Note. Назовні віддає моделі Note, а не словники."""

    def __init__(self) -> None:
        self._notes: dict[int, Note] = {
            1: Note(id=1, title="Купити молоко", done=False),
            2: Note(id=2, title="Вивчити FastAPI", done=False),
            3: Note(id=3, title="Подзвонити мамі", done=True),
        }

    def list(self, search: str = "", done: bool | None = None, skip: int = 0, limit: int = 10) -> list[Note]:
        """Нотатки з пошуком, фільтром і сторінкою (skip, limit)."""
        result = list(self._notes.values())
        if search:
            result = [n for n in result if search.lower() in n.title.lower()]
        if done is not None:
            result = [n for n in result if n.done == done]
        return result[skip:skip + limit]

    def get(self, note_id: int) -> Note | None:
        """Нотатка за id або None."""
        return self._notes.get(note_id)

    def create(self, data: NoteCreate) -> Note:
        """Додати нотатку з наступним вільним id."""
        new_id = max(self._notes, default=0) + 1
        self._notes[new_id] = Note(id=new_id, **data.model_dump())
        return self._notes[new_id]

    def update(self, note_id: int, changes: dict) -> Note:
        """Змінити поля нотатки (нотатка має існувати). model_copy — нова модель зі зміненими полями."""
        self._notes[note_id] = self._notes[note_id].model_copy(update=changes)
        return self._notes[note_id]

    def delete(self, note_id: int) -> None:
        """Видалити нотатку (нотатка має існувати)."""
        del self._notes[note_id]


def get_storage() -> Iterator[NoteStorage]:
    """Залежність-сховище на ВЕСЬ час роботи сервера.

    У dependencies.py вона підключена як Depends(get_storage, scope="lifespan"):
    FastAPI викликає її ОДИН раз під час старту сервера, а код після yield — коли сервер зупиняється.
    Порівняй з кроком 11: там get_storage відкривалась і закривалась на КОЖЕН запит.

    Кроки db_02–db_04: тут буде пул з'єднань з базою (на весь час роботи), а сесія — окрема залежність на запит.
    У тестах її можна підмінити: app.dependency_overrides[get_storage] = ...
    """
    log_step("залежність get_storage: створили сховище (старт сервера)")
    storage = NoteStorage()
    try:
        yield storage
    finally:
        log_step("залежність get_storage: закрили сховище (зупинка сервера)")

"""Крок 11. Ланцюжок залежностей: що від чого залежить.

Проблема (подивись на крок 10):
    `get_note_or_404` бере нотатки з глобальної змінної NOTES. Захочемо базу даних
    або в тесті підставити інші дані — доведеться правити кожну функцію.

Рішення:
    Сховище теж видає залежність — `get_storage`. А `get_note_or_404` сама
    ЗАЛЕЖИТЬ від `get_storage`. Виходить ланцюжок, і FastAPI розв'язує його сам:

    get_note (ендпоінт)
    └── note    ← get_note_or_404
                  ├── note_id   ← шлях /notes/{note_id}
                  └── storage   ← get_storage   (відкрити → yield → закрити)

    Порядок для GET /notes/1:
        1. get_storage: відкрили          (найглибша залежність — першою)
        2. get_note_or_404                 (отримала storage, знайшла нотатку)
        3. ендпоінт get_note               (отримав готову нотатку)
        4. get_storage: закрили            (код після yield — коли ендпоінт завершився)

Що нового (порівняно з кроком 10):
    - залежність може мати свої залежності — ланцюжок будь-якої глибини;
    - `yield` замість `return`: код до yield — «відкрити», після — «закрити»
      (так у розділі 10 відкриватимемо і закриватимемо сесію бази даних);
    - `try/finally` навколо yield: «закрити» спрацює навіть після 404;
    - кеш: одна й та сама залежність у межах ОДНОГО запиту викликається один раз;
    - підміна в тестах: `app.dependency_overrides[get_storage] = ...` (див. tests/test_main.py).

Запуск:
    fastapi dev

Що спробувати:
    http://127.0.0.1:8000/notes/1      → нотатка; у консолі uvicorn — 4 рядки в порядку вище
    http://127.0.0.1:8000/notes/99     → 404; у консолі — «відкрили», «get_note_or_404», «закрили»
    http://127.0.0.1:8000/events       → ті самі події останнього запиту, але в JSON
"""
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator

from request_log import log_requests, log_step

app = FastAPI(title="Нотатки", version="0.11.0")
log_requests(app)                    # друкує кожен запит у консоль uvicorn (див. request_log.py)

NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
    3: {"id": 3, "title": "Подзвонити мамі", "done": True},
}

# Журнал подій останнього запиту — щоб побачити порядок викликів (лише для навчання)
EVENTS: list[str] = []


def log(event: str) -> None:
    """Записати подію в журнал і в консоль uvicorn."""
    EVENTS.append(event)
    log_step(event)


class NoteUpdate(BaseModel):
    """Вхід для PATCH: надсилаєш лише те, що міняєш."""
    title: str | None = Field(None, min_length=1, max_length=100)
    done: bool | None = None

    @field_validator("title", "done")
    @classmethod
    def not_null(cls, value):
        """None означає «поле не надіслали». Явний null у тілі — помилка 422, а не «стерти поле»."""
        if value is None:
            raise ValueError("не може бути null; щоб не змінювати поле, просто не надсилай його")
        return value


class Note(BaseModel):
    """Вихід: нотатка, як її бачить клієнт."""
    id: int
    title: str
    done: bool


# ---------------------------------------------------------------------------
# Рівень 1 ланцюжка: сховище
# ---------------------------------------------------------------------------

def get_storage() -> Iterator[dict[int, dict]]:
    """Видати сховище на час одного запиту.

    `yield` замість `return`: FastAPI віддає значення ендпоінту, а коли ендпоінт
    завершиться — повертається сюди і виконує код після yield.
    """
    EVENTS.clear()                       # новий запит — новий журнал
    log("get_storage: відкрили")
    try:
        yield NOTES
    finally:                             # без finally «закрили» не спрацює, якщо була помилка (404)
        log("get_storage: закрили")


StorageDep = Annotated[dict[int, dict], Depends(get_storage)]


# ---------------------------------------------------------------------------
# Рівень 2 ланцюжка: нотатка — залежить від сховища
# ---------------------------------------------------------------------------

def get_note_or_404(note_id: int, storage: StorageDep) -> dict:
    """Нотатка за `note_id` зі шляху. Сховище отримує від get_storage — сама його не шукає."""
    log("get_note_or_404")
    if note_id not in storage:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return storage[note_id]


NoteDep = Annotated[dict, Depends(get_note_or_404)]


# ---------------------------------------------------------------------------
# Ендпоінти — верх ланцюжка
# ---------------------------------------------------------------------------

@app.get("/notes", response_model=list[Note], tags=["notes"], summary="Список нотаток")
def list_notes(storage: StorageDep):
    """Ланцюжок з одного кроку: ендпоінт ← get_storage."""
    log("ендпоінт list_notes")
    return list(storage.values())


@app.get("/notes/{note_id}", response_model=Note, tags=["notes"], summary="Одна нотатка")
def get_note(note: NoteDep):
    """Ланцюжок з двох кроків: ендпоінт ← get_note_or_404 ← get_storage."""
    log("ендпоінт get_note")
    return note


@app.delete("/notes/{note_id}", status_code=204, tags=["notes"], summary="Видалити нотатку")
def delete_note(note: NoteDep, storage: StorageDep):
    """Потрібні і нотатка, і сховище. get_storage тут потрібна ДВІЧІ
    (для get_note_or_404 і для самого ендпоінта), але FastAPI викличе її ОДИН раз
    і віддасть обом той самий результат — кеш у межах запиту."""
    log("ендпоінт delete_note")
    del storage[note["id"]]


@app.patch("/notes/{note_id}", response_model=Note, tags=["notes"], summary="Змінити нотатку")
def update_note(changes: NoteUpdate, note: NoteDep):
    """Нотатка — з ланцюжка залежностей, зміни — з тіла запиту."""
    log("ендпоінт update_note")
    note.update(changes.model_dump(exclude_unset=True))
    return note


@app.get("/events", tags=["debug"], summary="Порядок викликів останнього запиту")
def events() -> list[str]:
    """Журнал попереднього запиту. Цей ендпоінт не має залежностей — журнал не очищається."""
    log_step("ендпоінт events")             # лише в консоль, не в EVENTS
    return list(EVENTS)

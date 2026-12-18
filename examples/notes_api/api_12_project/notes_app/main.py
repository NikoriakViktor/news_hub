"""Крок 12. Той самий API — розкладений на файли, як справжній проєкт.

Що нового (порівняно з кроками 9–11):
    - файли замість одного, кожен відповідає за одне:
        main.py           застосунок: app, /health, підключення роутерів
        routers/notes.py  ендпоінти /notes — APIRouter(prefix="/notes", tags=["notes"])
        schemas.py        моделі: що приходить, що повертається, Pagination
        storage.py        зберігання: NoteStorage + get_storage
        dependencies.py   залежності: StorageDep (scope="lifespan"), get_note_or_404, NoteDep
    - сховище створюється ОДИН раз під час старту сервера: Depends(get_storage, scope="lifespan");
    - тип відповіді — в анотації: def get_note(...) -> Note.

Хто кого імпортує:

    main.py ──► routers/notes.py ──► dependencies.py ──► storage.py
                       │                    │               │
                       └──────────────► schemas.py ◄────────┘

Запуск (з папки api_12_project):
    fastapi dev

Ендпоінти ті самі, що в кроці 9 — відкрий http://127.0.0.1:8000/docs.
Така сама будова — у новинному агрегаторі книги (steps/01_fastapi_basics): api.py, store.py; моделі відповіді — з кроку 2 (steps/02_typing_pydantic).
"""
from fastapi import FastAPI

from .request_log import log_requests, log_step
from .routers import notes

app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у пам'яті процесу.",
    version="1.0.0",
)
log_requests(app)                    # друкує кожен запит у консоль uvicorn (див. request_log.py)

app.include_router(notes.router)     # усі ендпоінти /notes з routers/notes.py


@app.get("/health", tags=["system"], summary="Сервер працює")
def health() -> dict[str, str]:
    """Відповідає {"status": "ok"}, якщо сервер запущений. Залежностей немає."""
    log_step("ендпоінт health")
    return {"status": "ok"}

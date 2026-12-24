"""Відповідь: модель відповіді, код статусу, HTTPException, свій обробник помилок.

Запуск: python responses_demo.py
Розбір — «Частина II. Відповідь і помилки» у книзі.
"""
from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

app = FastAPI()


class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    done: bool = False


class Note(BaseModel):
    id: int
    title: str
    done: bool


class NoteInternal(Note):
    secret: str                  # службове поле: клієнту його бачити не треба


NOTES: dict[int, NoteInternal] = {
    1: NoteInternal(id=1, title="Купити молоко", done=False, secret="внутрішнє"),
}


# 1. Без моделі відповіді: віддається все, що повернула функція
@app.get("/raw/notes/{note_id}")
def get_raw(note_id: int) -> dict:
    return NOTES[note_id].model_dump()


# 2. Тип результату = форма відповіді: зайве відфільтровано
@app.get("/notes/{note_id}", response_model=Note)
def get_note(note_id: int) -> NoteInternal:
    if note_id not in NOTES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]


# 3. Створення: 201 і заголовок Location
@app.post("/notes", status_code=status.HTTP_201_CREATED, response_model=Note)
def create_note(note: NoteCreate, response: Response) -> NoteInternal:
    note_id = max(NOTES, default=0) + 1
    NOTES[note_id] = NoteInternal(id=note_id, secret="внутрішнє", **note.model_dump())
    response.headers["Location"] = f"/notes/{note_id}"
    return NOTES[note_id]


# 4. Видалення: 204 без тіла
@app.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: int) -> None:
    if NOTES.pop(note_id, None) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Нотатку {note_id} не знайдено")


# 5. Помилка «як усі»: return замість raise
@app.get("/wrong/notes/{note_id}")
def get_wrong(note_id: int) -> dict:
    if note_id not in NOTES:
        return {"error": "not found"}            # клієнт отримає 200!
    return NOTES[note_id].model_dump()


# 6. Функція повернула не те, що обіцяла
@app.get("/broken/notes/{note_id}", response_model=Note)
def get_broken(note_id: int) -> dict:
    return {"id": note_id, "title": "Купити молоко"}  # done забули


# 7. Своя помилка предметної області + обробник
class NoteLocked(Exception):
    def __init__(self, note_id: int, until: str) -> None:
        self.note_id, self.until = note_id, until


@app.exception_handler(NoteLocked)
async def note_locked_handler(request: Request, exc: NoteLocked) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_409_CONFLICT,
                        content={"detail": f"нотатку {exc.note_id} редагують на іншому пристрої до {exc.until}"},
                        headers={"Retry-After": "300"})


def start_editing(note_id: int) -> None:         # «глибоко в коді»: про HTTP не знає
    raise NoteLocked(note_id, until="18:05")


@app.post("/notes/{note_id}/edit")
def edit_note(note_id: int) -> dict:
    start_editing(note_id)
    return {"ok": True}


def show(label: str, r) -> None:
    extra = f" Location={r.headers['location']}" if "location" in r.headers else ""
    extra += f" Retry-After={r.headers['retry-after']}" if "retry-after" in r.headers else ""
    body = r.text if not r.content or r.headers.get("content-type") != "application/json" else r.json()
    print(f"   {label:34} → {r.status_code} {body!r}{extra}")


if __name__ == "__main__":
    c = TestClient(app, raise_server_exceptions=False)
    print("1–2. модель відповіді")
    show("GET /raw/notes/1", c.get("/raw/notes/1"))
    show("GET /notes/1", c.get("/notes/1"))
    show("GET /notes/7", c.get("/notes/7"))
    print("3–4. коди успіху")
    show("POST /notes", c.post("/notes", json={"title": "Купити хліб"}))
    show("DELETE /notes/2", c.delete("/notes/2"))
    show("DELETE /notes/2 (вдруге)", c.delete("/notes/2"))
    print("5. помилка через return")
    show("GET /wrong/notes/7", c.get("/wrong/notes/7"))
    print("6. функція повернула не ту форму")
    show("GET /broken/notes/1", c.get("/broken/notes/1"))
    print("7. своя помилка + exception_handler")
    show("POST /notes/1/edit", c.post("/notes/1/edit"))
    print("8. що бачить OpenAPI")
    op = app.openapi()["paths"]["/notes"]["post"]["responses"]
    print("   POST /notes responses:", sorted(op))
    print("   схема 201:", op["201"]["content"]["application/json"]["schema"])

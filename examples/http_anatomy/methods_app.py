"""CRUD нотаток над словником у пам'яті: семантика GET, POST, PUT, PATCH, DELETE без бази, щоб видно було лише HTTP."""
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict

app = FastAPI(title="Нотатки")
NOTES: dict[int, dict] = {}
SEEN_KEYS: dict[str, int] = {}      # Idempotency-Key → id нотатки, яку за цим ключем уже створено


class NoteCreate(BaseModel):        # повний стан: POST і PUT
    title: str
    done: bool = False
    content: str = ""


class NoteUpdate(BaseModel):        # часткова зміна: усі поля необов'язкові
    title: str | None = None
    done: bool | None = None
    content: str | None = None


class StrictNoteCreate(NoteCreate):
    model_config = ConfigDict(extra="forbid")      # невідомі поля → 422, а не мовчки ігнорувати


class Note(BaseModel):              # вихід: те, що бачить клієнт
    id: int
    title: str
    done: bool
    content: str


def find_note(note_id: int) -> dict:
    if note_id not in NOTES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]


@app.get("/notes")
def list_notes(skip: int = 0, limit: int = 10) -> list[Note]:
    return [Note(**note) for note in NOTES.values()][skip: skip + limit]


@app.post("/notes", status_code=status.HTTP_201_CREATED)
def create_note(note: NoteCreate, response: Response) -> Note:
    note_id = max(NOTES, default=0) + 1
    NOTES[note_id] = {"id": note_id, **note.model_dump()}
    response.headers["Location"] = f"/notes/{note_id}"        # де тепер живе створений ресурс
    return Note(**NOTES[note_id])


@app.post("/strict-notes", status_code=status.HTTP_201_CREATED)
def create_strict(note: StrictNoteCreate, response: Response) -> Note:
    return create_note(NoteCreate(**note.model_dump()), response)


@app.post("/safe-notes", status_code=status.HTTP_201_CREATED)
def create_once(note: NoteCreate, response: Response, idempotency_key: Annotated[str, Header()]) -> Note:
    if idempotency_key in SEEN_KEYS:                          # цей лист уже був: віддати ту саму нотатку
        return Note(**find_note(SEEN_KEYS[idempotency_key]))
    created = create_note(note, response)
    SEEN_KEYS[idempotency_key] = created.id
    return created


@app.get("/notes/{note_id}")
def get_note(note_id: int) -> Note:
    return Note(**find_note(note_id))


@app.put("/notes/{note_id}")
def replace_note(note_id: int, note: NoteCreate) -> Note:
    find_note(note_id)
    NOTES[note_id] = {"id": note_id, **note.model_dump()}     # увесь стан — з тіла, навіть пропущені поля
    return Note(**NOTES[note_id])


@app.patch("/notes/{note_id}")
def update_note(note_id: int, changes: NoteUpdate) -> Note:
    note = find_note(note_id)
    note.update(changes.model_dump(exclude_unset=True))       # лише ті поля, які клієнт надіслав
    return Note(**note)


@app.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: int) -> None:
    find_note(note_id)
    del NOTES[note_id]

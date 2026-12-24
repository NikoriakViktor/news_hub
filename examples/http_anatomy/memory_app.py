"""Навіщо стан виносити з процесу: нотатки в словнику і в SQLite-файлі, а сервер запущено двома воркерами.

    uvicorn memory_app:app --port 8017 --workers 2
    curl -X POST localhost:8017/notes -H 'content-type: application/json' -d '{"title": "Milk"}'
    curl localhost:8017/notes/count                   # кілька разів: словник у кожного воркера свій

    curl -X POST localhost:8017/db/notes -H 'content-type: application/json' -d '{"title": "Milk"}'
    curl localhost:8017/db/notes/count                # кілька разів: база одна на всіх
"""
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="Нотатки")
NOTES: dict[int, dict] = {}                                    # пам'ять ЦЬОГО процесу
DB = Path(tempfile.gettempdir()) / "notes_memory_app.db"       # файл, спільний для всіх процесів


class NoteCreate(BaseModel):
    title: str


class Count(BaseModel):
    count: int


def connect() -> sqlite3.Connection:
    connection = sqlite3.connect(DB)
    connection.execute("CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, title TEXT NOT NULL)")
    return connection


@app.post("/notes", status_code=201)
def create_note(note: NoteCreate) -> Count:
    NOTES[len(NOTES) + 1] = note.model_dump()
    return Count(count=len(NOTES))


@app.get("/notes/count")
def count_notes() -> Count:
    return Count(count=len(NOTES))


@app.post("/db/notes", status_code=201)
def create_note_in_db(note: NoteCreate) -> Count:
    with closing(connect()) as connection, connection:
        connection.execute("INSERT INTO notes (title) VALUES (?)", (note.title,))
    return count_notes_in_db()


@app.get("/db/notes/count")
def count_notes_in_db() -> Count:
    with closing(connect()) as connection:
        return Count(count=connection.execute("SELECT count(*) FROM notes").fetchone()[0])

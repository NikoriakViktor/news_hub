"""Що FastAPI відповідає сам: битий JSON, чужий Content-Type, необроблений виняток, 204 з тілом, Bearer без токена.

    fastapi dev codes_app.py --port 8016
    curl -i -X POST localhost:8016/notes -H "content-type: application/json" -d '{"title": "Milk"'
    curl -i localhost:8016/boom
    curl -i -X DELETE localhost:8016/notes/1
    curl -i localhost:8016/private
"""
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

app = FastAPI(title="Нотатки")
bearer = HTTPBearer()


class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)


@app.post("/notes", status_code=201)
def create_note(note: NoteCreate) -> NoteCreate:
    return note


@app.get("/boom")
def boom() -> dict:
    return {"x": 1 / 0}


@app.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int):
    return {"deleted": note_id}         # тіло при 204?


@app.get("/private")
def private(cred: Annotated[HTTPAuthorizationCredentials, Depends(bearer)]) -> dict:
    return {"token": cred.credentials}

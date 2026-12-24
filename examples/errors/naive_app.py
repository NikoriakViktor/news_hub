"""Типові помилки при підміні обробників: обробник на fastapi.HTTPException, exc.errors() без кодування, input у відповіді."""
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

app = FastAPI(title="Нотатки")


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def not_reserved(cls, value: str) -> str:
        if value == "admin":
            raise ValueError("ім'я admin зарезервоване")
        return value


class User(BaseModel):              # вихід: без пароля
    username: str


class Note(BaseModel):
    id: int
    title: str


NOTES = {1: Note(id=1, title="Купити молоко")}


@app.exception_handler(HTTPException)                      # fastapi.HTTPException — підклас starlette
async def http_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse({"problem": exc.detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse({"errors": exc.errors()}, status_code=422)   # без jsonable_encoder


@app.post("/users", status_code=201)
def register(data: UserCreate) -> User:
    return User(username=data.username)


@app.get("/notes/{note_id}")
def get_note(note_id: int) -> Note:
    if note_id not in NOTES:
        raise HTTPException(404, f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]

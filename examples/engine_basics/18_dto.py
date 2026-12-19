"""Об'єкт ORM → Pydantic DTO → JSON.

DTO з from_attributes, model_dump / model_dump_json, вкладені DTO для зв'язків
(і чому не по колу), N+1 і DetachedInstanceError при перетворенні, response_model
у FastAPI, DTO для рядка з агрегатом (label, cast).

Запуск:  python 18_dto.py
"""

print("\n=== 1")
from datetime import datetime

from sqlalchemy import ForeignKey, String, create_engine, event, func, select
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, selectinload


class Base(DeclarativeBase):
    pass


class Notebook(Base):
    __tablename__ = "notebooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(50))
    notes: Mapped[list["Note"]] = relationship(back_populates="notebook", order_by="Note.id")


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    done: Mapped[bool] = mapped_column(default=False)
    priority: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    notebook_id: Mapped[int] = mapped_column(ForeignKey("notebooks.id"))
    notebook: Mapped[Notebook] = relationship(back_populates="notes")


# :memory: — окрема база на кожне з'єднання; StaticPool тримає одне з'єднання на всіх,
# бо FastAPI у кроці 7 виконує def-ендпоінт в іншому потоці
engine = create_engine("sqlite:///:memory:", poolclass=StaticPool, connect_args={"check_same_thread": False})
Base.metadata.create_all(engine)
with Session(engine) as s:
    s.add_all([
        Notebook(title="Робота", notes=[Note(title="Звіт", priority=3), Note(title="Дзвінок", done=True, priority=2)]),
        Notebook(title="Дім", notes=[Note(title="Купити молоко", priority=1)]),
    ])
    s.commit()

SQL = []
event.listen(engine, "before_cursor_execute", lambda c, cur, st, p, ctx, em: SQL.append(" ".join(st.split())))
print("готово")

print("\n=== 2")
import json

with Session(engine) as s:
    note = s.scalars(select(Note)).first()
    print(repr(note))
    try:
        print(json.dumps(note))
    except TypeError as e:
        print("TypeError:", e)

print("\n=== 3")
with Session(engine) as s:
    note = s.scalars(select(Note)).first()
    data = {"id": note.id, "title": note.title, "created_at": note.created_at}
    try:
        print(json.dumps(data, ensure_ascii=False))
    except TypeError as e:
        print("TypeError:", e)

print("\n=== 4")
from pydantic import BaseModel, ConfigDict, ValidationError


class NoteAddDTO(BaseModel):
    title: str
    done: bool = False


class NoteDTO(NoteAddDTO):
    id: int
    created_at: datetime
    notebook_id: int


with Session(engine) as s:
    note = s.scalars(select(Note)).first()
    try:
        NoteDTO.model_validate(note)
    except ValidationError as e:
        print(e.errors()[0]["type"], "—", e.errors()[0]["msg"])

print("\n=== 5")
with Session(engine) as s:
    note = s.scalars(select(Note)).first()
    dto = NoteDTO.model_validate(note, from_attributes=True)
print(repr(dto))

print("\n=== 6")
class NoteDTO(NoteAddDTO):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    notebook_id: int


with Session(engine) as s:
    notes = s.scalars(select(Note)).all()
    dtos = [NoteDTO.model_validate(n) for n in notes]
for d in dtos:
    print(d)

print("\n=== 7")
d = dtos[0]
print("model_dump():           ", d.model_dump())
print("model_dump(mode='json'):", d.model_dump(mode="json"))
print("model_dump_json():      ", d.model_dump_json())

print("\n=== 8")
from pydantic import TypeAdapter

print(TypeAdapter(list[NoteDTO]).dump_json(dtos, indent=2).decode())

print("\n=== 9")
print(d.model_dump(include={"id", "title"}))
print(d.model_dump(exclude={"created_at", "notebook_id"}))

print("\n=== 10")
class NotebookAddDTO(BaseModel):
    title: str


class NotebookDTO(NotebookAddDTO):
    model_config = ConfigDict(from_attributes=True)
    id: int


class NotebookRelDTO(NotebookDTO):
    notes: list[NoteDTO]


class NoteRelDTO(NoteDTO):
    notebook: NotebookDTO


with Session(engine) as s:
    notebooks = s.scalars(select(Notebook).options(selectinload(Notebook.notes)).order_by(Notebook.id)).all()
    result = [NotebookRelDTO.model_validate(nb) for nb in notebooks]

print(TypeAdapter(list[NotebookRelDTO]).dump_json(result, indent=2).decode())

print("\n=== 11")
class NotebookLoopDTO(NotebookDTO):
    notes: list["NoteLoopDTO"]


class NoteLoopDTO(NoteDTO):
    notebook: NotebookLoopDTO


with Session(engine) as s:
    nb = s.scalars(select(Notebook)).first()
    try:
        NotebookLoopDTO.model_validate(nb)
    except ValidationError as e:
        print(type(e).__name__ + ":", e.error_count(), "помилок")
        first = e.errors()[0]
        print(first["type"], first["loc"], "—", first["msg"])

print("\n=== 12")
with Session(engine) as s:
    SQL.clear()
    notebooks = s.scalars(select(Notebook).order_by(Notebook.id)).all()
    result = [NotebookRelDTO.model_validate(nb) for nb in notebooks]
    print("без selectinload, запитів:", len(SQL))
    for q in SQL:
        print("   ", q)

with Session(engine) as s:
    SQL.clear()
    notebooks = s.scalars(select(Notebook).options(selectinload(Notebook.notes)).order_by(Notebook.id)).all()
    result = [NotebookRelDTO.model_validate(nb) for nb in notebooks]
    print("з selectinload, запитів:  ", len(SQL))

with Session(engine) as s:
    notebooks = s.scalars(select(Notebook).order_by(Notebook.id)).all()
try:
    [NotebookRelDTO.model_validate(nb) for nb in notebooks]
except ValidationError as e:
    print("після закриття сесії:", type(e).__name__, "→", e.errors()[0]["msg"].split(" (Background")[0])

print("\n=== 13")
from fastapi import FastAPI
from fastapi.testclient import TestClient

app = FastAPI()


@app.get("/notebooks")
def list_notebooks() -> list[NotebookRelDTO]:
    with Session(engine) as s:
        return s.scalars(select(Notebook).options(selectinload(Notebook.notes)).order_by(Notebook.id)).all()


client = TestClient(app)
r = client.get("/notebooks")
print(r.status_code, r.headers["content-type"])
print(json.dumps(r.json(), ensure_ascii=False, indent=2))

print("\n=== 14")
schema = app.openapi()["components"]["schemas"]
print(sorted(schema))
print(json.dumps(schema["NotebookRelDTO"]["properties"], indent=2))

print("\n=== 15")
from sqlalchemy import Integer


class NotebookStatsDTO(BaseModel):
    title: str
    notes_count: int
    avg_priority: int


with Session(engine) as s:
    query = (
        select(
            Notebook.title,
            func.count(Note.id).label("notes_count"),
            func.avg(Note.priority).label("avg_priority"),
        )
        .join(Notebook.notes)
        .group_by(Notebook.id)
        .order_by(Notebook.id)
    )
    result_orm = s.execute(query).all()

print(f"{result_orm=}")
print("тип рядка:", type(result_orm[0]).__name__, "| поля:", result_orm[0]._fields)

print("\n=== 16")
try:
    result_dto = [NotebookStatsDTO.model_validate(row, from_attributes=True) for row in result_orm]
except ValidationError as e:
    err = e.errors()[0]
    print(err["type"], err["loc"], "—", err["msg"], "| значення:", err["input"])

print("\n=== 17")
with Session(engine) as s:
    query = (
        select(
            Notebook.title,
            func.count(Note.id).label("notes_count"),
            func.avg(Note.priority).cast(Integer).label("avg_priority"),
        )
        .join(Notebook.notes)
        .group_by(Notebook.id)
        .order_by(Notebook.id)
    )
    result_orm = s.execute(query).all()

result_dto = [NotebookStatsDTO.model_validate(row, from_attributes=True) for row in result_orm]
print(f"{result_orm=}")
print(f"{result_dto=}")
print(TypeAdapter(list[NotebookStatsDTO]).dump_json(result_dto).decode())

print("\n=== 18")
with Session(engine) as s:
    row = s.execute(
        select(Notebook.title, func.count(Note.id), func.avg(Note.priority).cast(Integer))
        .join(Notebook.notes).group_by(Notebook.id)
    ).first()
print("поля без label:", row._fields)
try:
    NotebookStatsDTO.model_validate(row, from_attributes=True)
except ValidationError as e:
    for err in e.errors():
        print(err["type"], err["loc"], "—", err["msg"])

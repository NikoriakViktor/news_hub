"""Об'єкт ORM → Pydantic DTO → JSON у відповіді FastAPI: response_model, from_attributes, вкладені DTO, N+1 і DetachedInstanceError під час серіалізації.

Історія: Тарас пише: «Мобільному застосунку потрібен JSON: записники, а в кожному — його нотатки». Дмитро
проходить увесь шлях від об'єкта ORM до відповіді API (розділ 11+).

Біль: ендпоінт повертає об'єкт Note — а json.dumps його не вміє, datetime теж; DTO без from_attributes
не читає об'єкт; вкладений DTO «записник → нотатки → записник» іде по колу; відповідь зі списком записників
непомітно робить N+1 SELECT, а якщо сесію закрито раніше — падає з DetachedInstanceError (500). У Django
це робить DRF ModelSerializer (і там той самий N+1 без prefetch_related). SQLAlchemy + Pydantic:
ConfigDict(from_attributes=True) читає атрибути об'єкта ORM, response_model перетворює результат ендпоінта
на JSON і описує його в OpenAPI, вкладені DTO — це зв'язки (а цикл розривають окремими DTO: NotebookRelDTO /
NoteRelDTO), selectinload робить кількість SQL сталою, Row з агрегатом читається через label() і cast().
Межа: DTO не знає, чи зв'язок уже завантажено, — він просто звертається до атрибута, і сесія мусить бути
відкритою; агрегати (avg) приходять не того типу, а колонки без label() — з чужими іменами (блоки 16, 18).

Запуск:  python 18_dto.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 18_dto.py
"""
import json
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated

from fastapi import Depends, FastAPI, Response
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, TypeAdapter
from sqlalchemy import ForeignKey, Integer, String, create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, selectinload, sessionmaker

from http_trace import DB_NAME, URL, install, memory_sqlite, quiet, send, watch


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


# ── DTO ─────────────────────────────────────────────────────────────────────
class NoteAddDTO(BaseModel):
    title: str
    done: bool = False


class NoteNoAttrsDTO(NoteAddDTO):           # без from_attributes: уміє читати лише dict
    id: int
    created_at: datetime
    notebook_id: int


class NoteDTO(NoteAddDTO):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    notebook_id: int


class NotebookAddDTO(BaseModel):
    title: str


class NotebookDTO(NotebookAddDTO):
    model_config = ConfigDict(from_attributes=True)
    id: int


class NotebookRelDTO(NotebookDTO):
    notes: list[NoteDTO]


class NoteRelDTO(NoteDTO):
    notebook: NotebookDTO


class NotebookLoopDTO(NotebookDTO):
    notes: list["NoteLoopDTO"]


class NoteLoopDTO(NoteDTO):
    notebook: NotebookLoopDTO


class NotebookStatsDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    title: str
    notes_count: int
    avg_priority: int


engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with quiet():
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        with SessionLocal() as s:
            s.add_all([
                Notebook(title="Робота", notes=[Note(title="Звіт", priority=3), Note(title="Дзвінок", done=True, priority=2)]),
                Notebook(title="Дім", notes=[Note(title="Купити молоко", priority=1)]),
            ])
            s.commit()
    yield
    with quiet():
        Base.metadata.drop_all(engine)
    engine.dispose()


app = FastAPI(lifespan=lifespan)
install(app)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def first_note(session: Session) -> Note:
    return session.scalars(select(Note).order_by(Note.id)).first()


@app.get("/notes/first/json-dumps")
def note_json_dumps(session: SessionDep) -> Response:
    """Віддати об'єкт ORM «як є» через json.dumps."""
    note = first_note(session)
    print("    у Python:", repr(note).split(" at 0x")[0] + " at 0x…>")
    return Response(json.dumps(note), media_type="application/json")


@app.get("/notes/first/dict")
def note_dict(session: SessionDep) -> JSONResponse:
    """Словник руками — а datetime json.dumps теж не вміє."""
    note = first_note(session)
    return JSONResponse({"id": note.id, "title": note.title, "created_at": note.created_at})


@app.get("/notes/first/no-from-attributes")
def note_no_from_attributes(session: SessionDep) -> NoteNoAttrsDTO:
    return NoteNoAttrsDTO.model_validate(first_note(session))


@app.get("/notes/first/from-attributes-arg")
def note_from_attributes_arg(session: SessionDep) -> NoteNoAttrsDTO:
    dto = NoteNoAttrsDTO.model_validate(first_note(session), from_attributes=True)
    print("    у Python:", repr(dto))
    return dto


@app.get("/notes")
def list_notes(session: SessionDep) -> list[NoteDTO]:
    """ConfigDict(from_attributes=True): FastAPI сам викликає NoteDTO.model_validate(note) для кожного."""
    return session.scalars(select(Note).order_by(Note.id)).all()


@app.get("/notes/first/dumps")
def note_dumps(session: SessionDep) -> dict:
    d = NoteDTO.model_validate(first_note(session))
    print("    model_dump():           ", d.model_dump())
    print("    model_dump(mode='json'):", d.model_dump(mode="json"))
    print("    model_dump_json():      ", d.model_dump_json())
    print("    include={'id', 'title'}:", d.model_dump(include={"id", "title"}))
    print("    exclude={...}:          ", d.model_dump(exclude={"created_at", "notebook_id"}))
    return d.model_dump(mode="json")


@app.get("/notes/type-adapter")
def notes_type_adapter(session: SessionDep) -> Response:
    """Список DTO одним викликом: TypeAdapter(list[NoteDTO]).dump_json — байти JSON, як у response_model."""
    notes = session.scalars(select(Note).order_by(Note.id)).all()
    dtos = [NoteDTO.model_validate(n) for n in notes]
    return Response(TypeAdapter(list[NoteDTO]).dump_json(dtos), media_type="application/json")


@app.get("/notes/first/short", response_model=NoteDTO, response_model_include={"id", "title"})
def note_short(session: SessionDep):
    """include/exclude на рівні FastAPI: response_model_include."""
    return first_note(session)


@app.get("/notebooks")
def list_notebooks(session: SessionDep) -> list[NotebookRelDTO]:
    """1 → N: вкладені DTO. selectinload — два SQL на будь-яку кількість записників."""
    return session.scalars(select(Notebook).options(selectinload(Notebook.notes)).order_by(Notebook.id)).all()


@app.get("/notes/with-notebook")
def list_notes_with_notebook(session: SessionDep) -> list[NoteRelDTO]:
    """N → 1: нотатка з вкладеним записником (без його нотаток — так цикл розірвано)."""
    return session.scalars(select(Note).order_by(Note.id)).all()


@app.get("/notebooks/loop")
def notebooks_loop(session: SessionDep) -> list[NotebookLoopDTO]:
    """DTO по колу: записник → нотатки → записник → нотатки → …"""
    return session.scalars(select(Notebook).order_by(Notebook.id).limit(1)).all()


@app.get("/notebooks/lazy")
def list_notebooks_lazy(session: SessionDep) -> list[NotebookRelDTO]:
    """Без selectinload: DTO звертається до notebook.notes → SELECT на кожен записник (N+1)."""
    return session.scalars(select(Notebook).order_by(Notebook.id)).all()


@app.get("/notebooks/detached")
def list_notebooks_detached() -> list[NotebookRelDTO]:
    """Сесію закрито до того, як FastAPI перетворює результат на JSON."""
    with SessionLocal() as s:
        notebooks = s.scalars(select(Notebook).order_by(Notebook.id)).all()
    return notebooks


def stats_query(avg, labels: bool = True):
    count = func.count(Note.id)
    cols = (Notebook.title, count.label("notes_count"), avg.label("avg_priority")) if labels else (Notebook.title, count, avg)
    return select(*cols).join(Notebook.notes).group_by(Notebook.id).order_by(Notebook.id)


@app.get("/notebooks/stats-no-cast")
def stats_no_cast(session: SessionDep) -> list[NotebookStatsDTO]:
    rows = session.execute(stats_query(func.avg(Note.priority))).all()
    print(f"    у Python: {rows=}")
    print("    тип рядка:", type(rows[0]).__name__, "| поля:", rows[0]._fields)
    return rows


@app.get("/notebooks/stats")
def stats(session: SessionDep) -> list[NotebookStatsDTO]:
    rows = session.execute(stats_query(func.avg(Note.priority).cast(Integer))).all()
    print(f"    у Python: {rows=}")
    return rows


@app.get("/notebooks/stats-no-label")
def stats_no_label(session: SessionDep) -> list[NotebookStatsDTO]:
    rows = session.execute(stats_query(func.avg(Note.priority).cast(Integer), labels=False)).all()
    print("    поля без label:", rows[0]._fields)
    return rows


print(f"=== база: {DB_NAME}")
with TestClient(app, raise_server_exceptions=False) as client:
    print("\n=== 2. json.dumps(об'єкт ORM)")
    send(client, "GET", "/notes/first/json-dumps")
    print("\n=== 3. Словник руками: datetime")
    send(client, "GET", "/notes/first/dict")
    print("\n=== 4. DTO без from_attributes читає лише dict")
    send(client, "GET", "/notes/first/no-from-attributes")
    print("\n=== 5. model_validate(note, from_attributes=True)")
    send(client, "GET", "/notes/first/from-attributes-arg")
    print("\n=== 6. ConfigDict(from_attributes=True) + response_model: FastAPI перетворює кожну нотатку")
    send(client, "GET", "/notes")
    print("\n=== 7, 9. model_dump / model_dump(mode='json') / model_dump_json, include і exclude")
    send(client, "GET", "/notes/first/dumps")
    send(client, "GET", "/notes/first/short")
    print("\n=== 8. TypeAdapter(list[NoteDTO]).dump_json")
    send(client, "GET", "/notes/type-adapter")
    print("\n=== 10. Вкладені DTO: записник з нотатками і нотатка з записником")
    send(client, "GET", "/notebooks")
    send(client, "GET", "/notes/with-notebook")
    print("\n=== 11. DTO по колу")
    send(client, "GET", "/notebooks/loop")
    print("\n=== 12. N+1 при серіалізації і сесія, закрита до серіалізації")
    send(client, "GET", "/notebooks/lazy")
    send(client, "GET", "/notebooks/detached")

    print("\n=== 14. OpenAPI: response_model описує відповідь у /docs")
    print("\n──► GET /openapi.json")
    schema = client.get("/openapi.json").json()["components"]["schemas"]
    print("    схеми:", sorted(schema))
    print("    NotebookRelDTO:", json.dumps(schema["NotebookRelDTO"]["properties"], ensure_ascii=False))

    print("\n=== 15, 16. Row з агрегатом: avg без cast")
    send(client, "GET", "/notebooks/stats-no-cast")
    print("\n=== 17. avg(...).cast(Integer) + label()")
    send(client, "GET", "/notebooks/stats")
    print("\n=== 18. Ті самі колонки без label()")
    send(client, "GET", "/notebooks/stats-no-label")

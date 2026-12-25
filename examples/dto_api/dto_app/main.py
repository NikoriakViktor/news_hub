"""FastAPI: ендпоінти віддають DTO, сторінка / показує їхній JSON."""
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from . import queries
from .database import current_sql, get_session
from .schemas import NoteAddDTO, NoteDTO, NoteRelDTO, NotebookRelDTO, NotebookStatsDTO
from .seed import init_db

INDEX = Path(__file__).parent / "static" / "index.html"
SessionDep = Annotated[Session, Depends(get_session)]


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Notes DTO API", lifespan=lifespan)

# Потрібен лише тоді, коли сторінка відкрита з ІНШОГО origin (файл index.html з диска,
# інший порт). Сторінка / нижче віддається цим самим сервером — їй CORS не потрібен.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
                   expose_headers=["X-SQL-Count"])


@app.middleware("http")
async def log_sql(request: Request, call_next):
    """Рахує SQL-запити кожного HTTP-запиту: заголовок X-SQL-Count і рядок у консолі."""
    sql: list[str] = []
    token = current_sql.set(sql)
    start = time.perf_counter()
    try:
        response = await call_next(request)
    finally:
        current_sql.reset(token)
    if request.url.path.startswith("/api/"):
        response.headers["X-SQL-Count"] = str(len(sql))
        ms = (time.perf_counter() - start) * 1000
        query = f"?{request.url.query}" if request.url.query else ""
        print(f"──► {request.method} {request.url.path}{query}  {response.status_code}  SQL: {len(sql)}  {ms:.0f} мс")
        for q in sql:
            print(f"      {q[:150]}{'…' if len(q) > 150 else ''}")
    return response


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(INDEX)


@app.get("/api/notebooks", summary="Записники з нотатками (selectinload)",
         description="1 → N: `NotebookRelDTO` з `notes: list[NoteDTO]`. Два SQL-запити на будь-яку кількість записників.")
def list_notebooks(session: SessionDep) -> list[NotebookRelDTO]:
    return queries.notebooks_with_notes(session)


@app.get("/api/notebooks/lazy", summary="Те саме без selectinload (N+1)",
         description="DTO звертається до `notebook.notes` — і на кожен записник іде окремий SELECT. Порівняй `X-SQL-Count`.")
def list_notebooks_lazy(session: SessionDep) -> list[NotebookRelDTO]:
    return queries.notebooks_lazy(session)


@app.get("/api/notebooks/last-notes", summary="У кожному записнику — лише останні нотатки",
         description="Корельований підзапит з `limit` + `contains_eager`. Записники без нотаток не потрапляють (це JOIN).")
def list_last_notes(session: SessionDep, limit: Annotated[int, Query(ge=1, le=10)] = 2) -> list[NotebookRelDTO]:
    return queries.notebooks_last_notes(session, limit)


@app.get("/api/notes", summary="Нотатки з записником (joinedload)",
         description="N → 1: `NoteRelDTO` з `notebook: NotebookDTO`. Один SQL-запит з LEFT OUTER JOIN.")
def list_notes(session: SessionDep) -> list[NoteRelDTO]:
    return queries.notes_with_notebook(session)


@app.get("/api/stats", summary="Статистика записників (агрегат → DTO)",
         description="`count`, `sum`, `avg` з `label(...)`: рядки `Row` перетворюються на `NotebookStatsDTO`.")
def stats(session: SessionDep) -> list[NotebookStatsDTO]:
    return queries.notebook_stats(session)


@app.post("/api/notes", status_code=201, summary="Нова нотатка",
          description="Тіло — `NoteAddDTO`, відповідь — `NoteDTO` (з `id` і `created_at` від бази). "
                      "Записника з таким `notebook_id` немає → `404`.",
          responses={404: {"description": "Записника з таким `notebook_id` немає."}})
def create_note(data: NoteAddDTO, session: SessionDep) -> NoteDTO:
    # Без перевірки нотатка «без записника» збереглася б, а GET /api/notes після цього падав би з 500 для всіх:
    # NoteRelDTO вимагає записник. Перевіряє сама база — зовнішній ключ (database.py).
    note = queries.add_note(session, data)
    if note is None:
        raise HTTPException(status_code=404, detail=f"Записника {data.notebook_id} немає")
    return note

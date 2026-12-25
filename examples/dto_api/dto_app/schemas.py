"""DTO: що саме йде назовні. Сходинки AddDTO → DTO → RelDTO."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class NoteAddDTO(BaseModel):            # тіло POST
    title: str = Field(min_length=1, max_length=200)    # як String(200) у таблиці: SQLite довжину сам не перевіряє
    done: bool = False
    priority: int = Field(1, ge=1, le=3)
    notebook_id: int


class NoteDTO(NoteAddDTO):              # + те, що додала база
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


class NotebookDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str


class NotebookRelDTO(NotebookDTO):      # + зв'язок: плоскі NoteDTO, не NoteRelDTO (інакше коло)
    notes: list[NoteDTO]


class NoteRelDTO(NoteDTO):              # + зв'язок: плоский NotebookDTO
    notebook: NotebookDTO


class NotebookStatsDTO(BaseModel):      # рядок з агрегатом: таблиці під нього немає
    title: str
    notes_count: int
    done_count: int
    avg_priority: float

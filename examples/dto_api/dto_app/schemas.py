"""DTO: що саме йде назовні. Сходинки AddDTO → DTO → RelDTO."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NoteAddDTO(BaseModel):            # тіло POST
    title: str
    done: bool = False
    priority: int = 1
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

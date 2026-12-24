"""Як FastAPI читає функцію: декоратор, підпис, звідки параметр, Annotated і Query.

Запуск: python how_fastapi_reads_demo.py  (без сервера: запити йдуть через TestClient)
"""

import inspect
import warnings
from typing import Annotated, get_type_hints

from fastapi import FastAPI, Query

warnings.filterwarnings("ignore", message=".*httpx.*")  # попередження Starlette про httpx, не стосується прикладу
from fastapi.testclient import TestClient

NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
}


def show(title: str) -> None:
    print(f"\n=== {title} ===")


# 1. Декоратор лише записує функцію в таблицю маршрутів
show("1. декоратор = запис у таблицю маршрутів")
app = FastAPI()
print("маршрутів до @app.get:", len(app.routes))


@app.get("/notes/{note_id}")
def get_note(note_id: int, max_chars: int = 20) -> dict:
    note = NOTES[note_id]
    return {**note, "title": note["title"][:max_chars]}     # перші max_chars символів назви


print("маршрутів після:", len(app.routes))
route = app.routes[-1]
print("останній:", route.path, sorted(route.methods), "→", route.endpoint.__name__)

# 2. Що FastAPI бачить у підписі функції (те саме бачить і inspect)
show("2. підпис функції очима Python")
for name, p in inspect.signature(get_note).parameters.items():
    default = "немає (обов'язковий)" if p.default is inspect.Parameter.empty else repr(p.default)
    print(f"{name}: тип={p.annotation.__name__}, за замовчуванням={default}")

# 3. Звідки FastAPI бере кожен параметр
show("3. звідки параметр: path чи query")
for param in app.openapi()["paths"]["/notes/{note_id}"]["get"]["parameters"]:
    print(param["name"], "→ in:", param["in"], "| required:", param["required"], "| schema:", param["schema"])

c = TestClient(app)
for url in ["/notes/2?max_chars=7", "/notes/2", "/notes/2?max_chars=abc", "/notes/2?max_chars=0"]:
    r = c.get(url)
    print(f"GET {url:24} -> {r.status_code} {r.json()}")

# 4. Annotated: тип + примітка. Python бачить int, FastAPI читає примітку
show("4. Annotated[int, Query(ge=1, le=100)]")
MaxChars = Annotated[int, Query(ge=1, le=100, description="скільки символів назви показати")]


def f(max_chars: MaxChars = 20) -> int:
    return max_chars


print("тип без приміток:", get_type_hints(f)["max_chars"])
q = MaxChars.__metadata__[0]
print("примітка:", type(q).__name__, "| правила:", q.metadata, "| опис:", q.description)
print("звичайний виклик f(5):", f(5), "| f(0):", f(0), "← Python нічого не перевіряє")

# 5. Той самий ендпоінт з правилами
show("5. ендпоінт з Query: правила перевіряє FastAPI")
app2 = FastAPI()


@app2.get("/notes/{note_id}")
def get_note2(note_id: int, max_chars: Annotated[int, Query(ge=1, le=100)] = 20) -> dict:
    note = NOTES[note_id]
    return {**note, "title": note["title"][:max_chars]}


c2 = TestClient(app2)
for url in ["/notes/2?max_chars=7", "/notes/2?max_chars=0", "/notes/2?max_chars=500", "/notes/abc?max_chars=0"]:
    r = c2.get(url)
    body = r.json()
    if r.status_code == 422:
        body = [(e["loc"], e["msg"]) for e in body["detail"]]
    print(f"GET {url:24} -> {r.status_code} {body}")

schema = app2.openapi()["paths"]["/notes/{note_id}"]["get"]["parameters"][1]["schema"]
print("опис для /docs:", schema)

# 6. Старий запис: Query як значення за замовчуванням
show("6. старий запис max_chars: int = Query(20, ge=1)")


def old_style(max_chars: int = Query(20, ge=1, le=100)) -> object:
    return max_chars


print("old_style(5):", old_style(5))
print("old_style() без FastAPI:", repr(old_style()), "← не 20, а об'єкт Query")
print("f() з Annotated без FastAPI:", f(), "← звичайне 20")

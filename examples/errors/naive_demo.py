"""Спершу помилки стандартного FastAPI, потім — з саморобними обробниками. Запуск: python naive_demo.py"""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from naive_app import app, get_note, register

default_app = FastAPI(title="Нотатки")                  # ті самі ендпоінти, жодного власного обробника
default_app.get("/notes/{note_id}")(get_note)
default_app.post("/users", status_code=201)(register)

for title, application in [("Стандартний FastAPI", default_app), ("Саморобні обробники", app)]:
    c = TestClient(application, raise_server_exceptions=False)
    print(f"=== {title}")
    for label, r in [
        ("raise HTTPException(404) ", c.get("/notes/7")),
        ("невідомий маршрут        ", c.get("/nope")),
        ("не той метод             ", c.delete("/notes/7")),
        ("короткий пароль          ", c.post("/users", json={"username": "olena", "password": "hunter2"})),
        ("ім'я admin (ValueError)  ", c.post("/users", json={"username": "admin", "password": "x" * 12})),
    ]:
        print(f"{label} → {r.status_code} {r.headers['content-type']:25} {r.text}")

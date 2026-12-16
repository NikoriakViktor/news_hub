"""Перші запити через TestClient: валідація, 201 з X-Request-ID, 409, 404. Сторінка «Тестування FastAPI».

python demos/first_test_client.py
"""
import sys

from fastapi.testclient import TestClient

sys.path.insert(0, ".")
from newsapp.api import app  # noqa: E402

BUDGET = {"title": "Уряд ухвалив бюджет", "source": "rbc.ua"}

with TestClient(app) as client:
    short = client.post("/articles", json={"title": "Коро", "source": "rbc.ua"})
    print(short.status_code, short.json())
    created = client.post("/articles", json=BUDGET)
    print(created.status_code, created.headers["X-Request-ID"], created.json())
    again = client.post("/articles", json=BUDGET)
    print(again.status_code, again.json())
    missing = client.get("/articles/немає-такої")
    print(missing.status_code, missing.json())

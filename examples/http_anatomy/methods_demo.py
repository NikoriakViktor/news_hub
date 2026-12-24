"""Повтори запитів: що змінюється на сервері. Запуск: python methods_demo.py"""
from fastapi.testclient import TestClient

from methods_app import NOTES, app

c = TestClient(app)
milk = {"title": "Купити молоко", "content": "2,5 %"}


def show_state() -> None:
    print("  стан:")
    for note in NOTES.values():
        print("   ", note)


print("POST ×2  →", c.post("/notes", json=milk).status_code, c.post("/notes", json=milk).status_code)
show_state()
print("  Location:", c.post("/notes", json={"title": "Третя"}).headers["location"])
print("PUT ×2 /notes/1 {title} →")
for _ in range(2):
    print("   ", c.put("/notes/1", json={"title": "Купити кефір"}).json())
print("PATCH /notes/2 {title} →", c.patch("/notes/2", json={"title": "Купити хліб"}).json())
print("DELETE ×2 /notes/3 →", c.delete("/notes/3").status_code, c.delete("/notes/3").status_code)
show_state()
print("POST з id і is_admin →", c.post("/notes", json={"title": "x", "id": 999, "is_admin": True}).json())
r = c.post("/strict-notes", json={"title": "x", "id": 999})
print("strict  з id         →", r.status_code, [(e["loc"], e["msg"]) for e in r.json()["detail"]])
for method in ("HEAD", "OPTIONS"):
    r = c.request(method, "/notes")
    print(f"{method:7} /notes →", r.status_code, r.headers.get("allow", ""))
print("Idempotency-Key: 7f3a, POST ×2 →",
      [c.post("/safe-notes", json=milk, headers={"Idempotency-Key": "7f3a"}).json()["id"] for _ in range(2)])
print("  нотаток на сервері:", len(NOTES))

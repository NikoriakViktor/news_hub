"""Сценарії пагінації на SQLite: зсув при вставці, глибокий offset проти курсора, білий список, вкладений ресурс."""
import base64
import json
import os
import time

os.environ.setdefault("DB_URL", "sqlite:///pagination_demo.db")
if os.path.exists("pagination_demo.db"):
    os.remove("pagination_demo.db")

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import insert  # noqa: E402

from pagination_app import Base, CommentRow, NoteRow, app, engine  # noqa: E402

N = 1_000_000
Base.metadata.create_all(engine)
with engine.begin() as conn:
    conn.execute(insert(NoteRow), [{"title": f"Нотатка {i}", "done": i % 2 == 0}
                                   for i in range(1, N + 1)])
    conn.execute(insert(CommentRow), [{"note_id": 1, "text": "до нотатки 1"}, {"note_id": 2, "text": "до нотатки 2"}])
c = TestClient(app)
ids = lambda items: [note["id"] for note in items]  # noqa: E731

print(f"Таблиця: {N:,} нотаток")
print("\n1. Нова нотатка між сторінками (новіші першими)")
p1 = c.get("/notes", params={"limit": 3}).json()
f1 = c.get("/notes/feed", params={"limit": 3}).json()
with engine.begin() as conn:
    conn.execute(insert(NoteRow), [{"title": "Щойно створена", "done": False}])
p2 = c.get("/notes", params={"skip": 3, "limit": 3}).json()
f2 = c.get("/notes/feed", params={"cursor": f1["next_cursor"], "limit": 3}).json()
print("  skip:   сторінка 1", ids(p1), "→ сторінка 2", ids(p2))
print("  cursor: сторінка 1", ids(f1["items"]), "→ сторінка 2", ids(f2["items"]))



def best(url: str, params: dict) -> tuple[float, dict | list]:
    """Найкращий час з п'яти: перший запит прогріває застосунок і кеш, інші програми теж заважають."""
    times = []
    for _ in range(5):
        start = time.perf_counter()
        answer = c.get(url, params=params).json()
        times.append((time.perf_counter() - start) * 1000)
    return min(times), answer


print("\n2. Глибока сторінка: та сама позиція, різні способи (найкращий час з п'яти)")
for label, skip in [("skip=0      ", 0), ("skip=900000 ", 900_000)]:
    ms, r = best("/notes", {"skip": skip, "limit": 10})
    print(f"  {label} {ms:7.1f} мс  перший id {r[0]['id']}")
cur = base64.urlsafe_b64encode(json.dumps({"id": r[0]["id"] + 1}).encode()).decode()
ms, r = best("/notes/feed", {"cursor": cur, "limit": 10})
print(f"  cursor       {ms:7.1f} мс  перший id {r['items'][0]['id']}")

print("\n3. Перевірки параметрів")
for params in [{"sort": "title; DROP TABLE notes"}, {"limit": 1000}]:
    r = c.get("/notes", params=params)
    print(f"  {params} → {r.status_code} {[e['msg'] for e in r.json()['detail']]}")
print("  cursor=сміття →", c.get("/notes/feed", params={"cursor": "сміття"}).status_code)

print("\n4. Вкладений ресурс")
for url in ["/notes/1/comments/1", "/notes/1/comments/2"]:
    r = c.get(url)
    print(f"  GET {url} → {r.status_code} {r.json()}")

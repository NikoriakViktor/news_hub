"""Перший запит, повтор з If-None-Match, повтор після зміни. Запуск: python cache_demo.py"""
from fastapi.testclient import TestClient

from cache_app import SHARED, app

c = TestClient(app)
r1 = c.get("/shared/1")
print("1 →", r1.status_code, r1.headers["etag"], r1.headers["cache-control"], len(r1.content), "байтів")
r2 = c.get("/shared/1", headers={"If-None-Match": r1.headers["etag"]})
print("2 →", r2.status_code, r2.headers["etag"], len(r2.content), "байтів")
SHARED[1]["title"] = "Рецепт борщу (з пампушками)"
r3 = c.get("/shared/1", headers={"If-None-Match": r1.headers["etag"]})
print("3 →", r3.status_code, r3.headers["etag"], r3.json())
print("/users/me →", c.get("/users/me").headers["cache-control"])

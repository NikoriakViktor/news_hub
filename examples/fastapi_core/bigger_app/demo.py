"""Запуск: python demo.py (з папки bigger_app). Сервер: fastapi dev."""
from fastapi.testclient import TestClient

from app.main import app

print("1. маршрути застосунку (з OpenAPI)")
for path, ops in app.openapi()["paths"].items():
    for method, op in ops.items():
        params = [f"{p['in']}:{p['name']}" for p in op.get("parameters", [])]
        print(f"   {method.upper():5} {path:18} tags={op['tags']} params={params}")

c = TestClient(app)
print("2. запити")
for method, url, headers in [("GET", "/books/1", {}), ("GET", "/books/9", {}), ("GET", "/users/me", {"X-Token": "secret"}),
                             ("GET", "/admin/stats", {}), ("GET", "/admin/stats", {"X-Token": "secret"}),
                             ("GET", "/admin/stats", {"X-Token": "admin-secret"}),
                             ("POST", "/admin/reindex", {"X-Token": "admin-secret"})]:
    r = c.request(method, url, headers=headers)
    body = r.json()
    if r.status_code == 422:
        body = [(e["loc"], e["msg"]) for e in body["detail"]]
    print(f"   {method:4} {url:15} {str(headers):28} → {r.status_code} {body}")

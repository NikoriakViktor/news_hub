"""Клієнт API нотаток на `requests`: ті самі запити, що в /docs, але з програми на Python.

Головне питання: де їдуть дані — в адресі (?title=...) чи в тілі запиту.
І чому «створити нотатку GET-запитом з ?title=» не вийде.

Запуск — сервер має працювати (будь-який крок api_12_project або db_01…db_04):

    cd ../api_12_project && fastapi dev          # у першому терміналі
    pip install requests
    python requests_notes.py                     # у другому, з папки client

Адреса сервера — змінна NOTES_API (за замовчуванням http://127.0.0.1:8000).
"""
import json
import os
import sys
from urllib.parse import unquote, unquote_plus

import requests

BASE = os.environ.get("NOTES_API", "http://127.0.0.1:8000")


def body_text(req: requests.PreparedRequest) -> str:
    """Тіло запиту як текст: JSON — з українськими літерами, форма — розкодована."""
    raw = req.body.decode() if isinstance(req.body, bytes) else req.body
    if "json" in (req.headers.get("Content-Type") or ""):
        return json.dumps(json.loads(raw), ensure_ascii=False)
    return unquote_plus(raw)


def show(r: requests.Response) -> None:
    """Що пішло на сервер і що повернулось."""
    req = r.request
    print(f"  ЗАПИТ     {req.method} {unquote(req.url)}")
    if req.body:
        print(f"            Content-Type: {req.headers.get('Content-Type')}")
        print(f"            тіло: {body_text(req)}")
    else:
        print("            тіла немає")
    answer = json.dumps(r.json(), ensure_ascii=False) if r.content else "(порожнє тіло)"
    print(f"  ВІДПОВІДЬ {r.status_code} {r.reason}: {answer}")


def section(title: str) -> None:
    print(f"\n=== {title}")


try:
    requests.get(f"{BASE}/health", timeout=3)
except requests.ConnectionError:
    sys.exit(f"Сервер {BASE} не відповідає. Запусти його: cd ../api_12_project && fastapi dev")

section("1. GET: дані в адресі — params=")
show(requests.get(f"{BASE}/notes", params={"search": "мол", "limit": 5}))

section("2. POST: дані в тілі — json=")
r = requests.post(f"{BASE}/notes", json={"title": "Купити хліб"})
show(r)
note_id = r.json()["id"]

section("3. Спроба: GET /notes?title=... — чи створить нотатку?")
before = len(requests.get(f"{BASE}/notes", params={"limit": 100}).json())
show(requests.get(f"{BASE}/notes", params={"title": "Купити сир"}))
after = len(requests.get(f"{BASE}/notes", params={"limit": 100}).json())
print(f"  нотаток до: {before}, після: {after}")

section("4. Спроба: POST, але дані в адресі — params=")
show(requests.post(f"{BASE}/notes", params={"title": "Купити сир"}))

section("5. Спроба: POST з формою — data=")
show(requests.post(f"{BASE}/notes", data={"title": "Купити сир"}))

section("6. Спроба: не той метод — PUT")
show(requests.put(f"{BASE}/notes/{note_id}", json={"title": "Нове"}))

section("7. PATCH: лише одне поле")
show(requests.patch(f"{BASE}/notes/{note_id}", json={"done": True}))

section("8. DELETE: 204 без тіла, потім 404")
show(requests.delete(f"{BASE}/notes/{note_id}"))
show(requests.get(f"{BASE}/notes/{note_id}"))

section("9. Помилки — без винятків; raise_for_status() — коли треба зупинитись")
r = requests.get(f"{BASE}/notes/{note_id}")
try:
    r.raise_for_status()
except requests.HTTPError as error:
    print("  HTTPError:", error)

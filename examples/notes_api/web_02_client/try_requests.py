"""Помічник через HTTP: шість запитів до запущеного сервера (LLM_PROVIDER=claude). Модель викликається 4 рази.

    LLM_PROVIDER=claude fastapi run                      # у першому терміналі
    python try_requests.py                              # у другому
"""
import os

import requests

BASE = os.environ.get("NOTES_URL", "http://127.0.0.1:8000")
token = requests.post(f"{BASE}/token", data={"username": "olena", "password": "Sup3r-secret!"}).json()["access_token"]
auth = {"Authorization": f"Bearer {token}"}
text = "Вже оплатив інтернет. Хліб купувати не треба, а сир купи. І в суботу подзвонити бабусі"

print("── 1. без токена")
r = requests.post(f"{BASE}/assistant/drafts", json={"text": text})
print(r.status_code, r.json())

print("── 2. v6_structured (за замовчуванням)")
r = requests.post(f"{BASE}/assistant/drafts", json={"text": text}, headers=auth)
print(r.status_code, r.json())

print("── 3. v1_bare: промпт без формату")
r = requests.post(f"{BASE}/assistant/drafts", params={"prompt": "v1_bare"}, json={"text": text}, headers=auth)
print(r.status_code, r.json()["detail"][:160], "…")

print("── 4. невідомий варіант")
r = requests.post(f"{BASE}/assistant/drafts", params={"prompt": "v9"}, json={"text": text}, headers=auth)
print(r.status_code, r.json()["detail"][0]["msg"][:120])

print("── 5. у базі нічого нового")
print([n["title"] for n in requests.get(f"{BASE}/notes", headers=auth).json()])

print("── 6. ліміт: ще запити")
for i in range(4):
    r = requests.post(f"{BASE}/assistant/drafts", params={"prompt": "v7_low_effort"}, json={"text": "хліб"}, headers=auth)
    print(r.status_code, r.headers.get("Retry-After"), r.json() if r.status_code == 200 else r.json()["detail"])

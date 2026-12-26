# Безпека API у FastAPI: приклади

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
pip install -r requirements.txt
python passwords_demo.py     # sha256 проти bcrypt і Argon2, сіль, вартість, 72 байти, перехешування, сталий час
python pwdlib_demo.py        # pwdlib (радить документація FastAPI): recommended() = Argon2id, verify_and_update
python token_plain_demo.py   # токен входу на простому Python (base64 + json + hmac) — і що це і є JWT
python auth_steps_demo.py    # кроки підручника FastAPI: OAuth2PasswordBearer → поточний користувач → вхід формою → JWT
python jwt_vs_rest_demo.py # один REST API, три посвідчення: cookie, JWT, API-ключ; що діє після виходу
python auth_demo.py          # OAuth2PasswordBearer, access + refresh, ротація, відкликання, сесія в cookie, CSRF
python authz_plain.py        # авторизація на чистому Python: правило власника і де його забувають
python authz_demo.py         # scopes, BOLA, масове присвоєння, BFLA, надмірні дані, два входи (API і бот)
python ssrf_plain.py         # SSRF на простому Python: urllib, внутрішній сервіс, denylist рядків
python ssrf_demo.py          # які адреси внутрішні, denylist рядків, два парсери, DNS rebinding, сліпий SSRF
python webhooks_plain.py     # HMAC на чистому Python: хеш ≠ підпис, зміна байта, перезібраний JSON, повтор
python webhooks_demo.py      # підписи в стилі GitHub і Stripe, повтори, ротація секрету, Telegram
python headers_plain_demo.py # простий Python: random проти secrets, HMAC-підпис слабким ключем і перебір офлайн
python headers_demo.py       # слабкий секрет JWT, kid, заголовки, TrustedHost, проксі, журнали, ліміт входу
python owasp_demo.py         # OWASP API4, API8, API9, API10
```

Застосунки (`auth_app.py`, `authz_app.py`) — фабрики `create_app(...)`: секрети й паролі передає скрипт, який
їх створює, і кожен скрипт генерує одноразові (`secrets`). Запити йдуть через `TestClient` або
`httpx.ASGITransport`; «внутрішній сервіс» у `ssrf_demo.py` — локальний сервер на `127.0.0.1`, DNS підмінено.
Жоден скрипт не звертається в інтернет. Кожна вразливість показана на прикладі поруч зі своїм виправленням
(`/v1` — як буває, `/v2` — як треба) і лише проти цих локальних застосунків.

Starlette 1.x з `httpx` друкує в stderr `StarletteDeprecationWarning` про `httpx2`: на результат не впливає.

Розбір — Частина VIII книги «Безпека API».

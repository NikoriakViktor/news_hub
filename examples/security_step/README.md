# Крок 8 «Безпека»: приклади до розділів книги

Код береться з `steps/08_security` (`_step.py` додає його в `sys.path`). Мережі не потрібно: база — SQLite у
пам'яті, Redis — fakeredis, LLM — `FakeLLM`, «зовнішні» й «внутрішні» сервери — локальні на `127.0.0.1`.
Паролі й секрети кожен скрипт генерує сам (`secrets`), `.env` не читається.

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
pip install -r ../../steps/08_security/requirements.txt
python plain_auth_demo.py     # простий Python: без перевірки, «токен = ім'я», підпис HMAC, sha256 проти bcrypt
python step7_open_demo.py     # крок 7: зібрати, проаналізувати й стерти все без пароля
python admin_demo.py          # bcrypt, три стани налаштувань, JWT, require_admin, ліміти входу, заголовки, 413
python ssrf_step_demo.py      # allowlist рядка + urllib, check_url, PolicyResolver, перенаправлення, /api/sources
python webhook_step_demo.py   # секрет у заголовку, HMAC тіла, підпис з часом і id доставки, повтори через API
```

Розбір — у книзі: «Крок 8. Безпека: JWT, SSRF, webhook» (`docs/tutorials/08_security/`).

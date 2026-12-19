# FastAPI, Flask і Django: той самий API

Два ендпоінти нотаток (`GET /api/notes?limit=`, `POST /api/notes`) з однаковими правилами на трьох фреймворках:

- `fastapi_app.py` — перевірку робить Pydantic за анотаціями типів;
- `flask_app.py` — дані з `request` і перевірка вручну;
- `django_app.py` — URLConf + view + `forms.Form`, без DRF (один файл заради порівняння);
- `compare.py` — однакові запити до всіх трьох через їхні тестові клієнти.

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
pip install -r requirements.txt
python compare.py
```

Розбір — [FastAPI, Flask і Django](https://nikoriak.dev/news_hub/03_fastapi_core/fastapi_flask_django/).

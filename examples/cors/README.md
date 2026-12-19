# CORS у FastAPI

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
pip install -r requirements.txt
python cors_demo.py
```

`cors_demo.py` надсилає запити так, як їх надіслав би браузер (`Origin`, preflight `OPTIONS`), і перевіряє відповідь за правилами браузера: preflight, `["*"]` разом з `allow_credentials`, коса риска в джерелі, помилки без заголовків CORS, порядок middleware, список джерел зі змінної `CORS_ORIGINS`.

Розбір — сторінка книги «CORS» (Частина VI).

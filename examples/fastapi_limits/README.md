# Нове у FastAPI 0.163–0.166: lifespan-залежності, ліміти тіла й одночасності

Потрібні Python 3.11+ і FastAPI 0.166+.

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
pip install -r requirements.txt
python lifespan_deps_demo.py       # Depends(scope="lifespan"): пул один на застосунок, сесія на запит; override у тестах; DependencyScopeError
python body_limits_demo.py         # max_body_size: застосунок, роутер, ендпоінт; шматками без Content-Length; form_limits; middleware
python concurrency_limit_demo.py   # Depends(max_concurrency=N): спільний ліміт через один Depends, окремий — через новий
```

Без мережі й серверів: запити йдуть через `TestClient` або `httpx2.ASGITransport`.
Перевірено 2026-12-09 на FastAPI 0.166.0, Starlette 1.10.0, Pydantic 2.14.4, Python 3.13.

Розбір прикладів у книзі:

- [Залежності: lifespan-залежності](../../docs/03_fastapi_core/dependencies_lifecycle.md#lifespan-deps) і [ліміт одночасності](../../docs/03_fastapi_core/dependencies_lifecycle.md#max-concurrency);
- [Middleware: ліміт тіла запиту](../../docs/06_middleware_cache_jobs/middleware.md#body-limit).

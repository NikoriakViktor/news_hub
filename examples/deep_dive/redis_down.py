"""Deep Dive: що відповідає фінальна версія, коли Redis недоступний.

    cd steps/12_ci_cd
    python ../../examples/deep_dive/redis_down.py

REDIS_URL — порт, на якому нічого не слухає; база — тимчасовий SQLite-файл після `alembic upgrade head`.
"""
import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp(prefix="redis_down_"))
os.environ.update({"DATABASE_URL": f"sqlite+aiosqlite:///{tmp / 'down.db'}", "REDIS_URL": "redis://127.0.0.1:6399/0",
                   "LLM_PROVIDER": "fake", "WEB_SEARCH": "off"})
subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, capture_output=True)
sys.path.insert(0, os.getcwd())
logging.getLogger("news_hub").disabled = True          # лише відповіді, без трасування винятків

from fastapi.testclient import TestClient              # noqa: E402

from news_hub.api import app                           # noqa: E402

with TestClient(app, raise_server_exceptions=False) as client:
    for path in ("/health", "/health/ready", "/api/news?limit=1", "/api/news/count", "/api/events/top"):
        response = client.get(path)
        print(f"GET {path:20} → {response.status_code} {response.text[:90]}")

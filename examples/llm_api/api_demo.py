"""Крок 7, розділи «Circuit breaker» і «Нові ендпоінти»: сценарії через HTTP без мережі й без ключа.

    python examples/llm_api/api_demo.py

Справжній застосунок кроку 7 (TestClient), база — тимчасовий файл SQLite, Redis — fakeredis.
Підмінено одну залежність — get_llm_client → FakeLLM зі сценарієм, як у tests/integration.
"""
import os
import tempfile
from pathlib import Path

DB_FILE = Path(tempfile.mkdtemp()) / "demo.db"
os.environ.update(DATABASE_URL=f"sqlite+aiosqlite:///{DB_FILE}", REDIS_URL="fakeredis://", LLM_PROVIDER="fake")

import _step

from fastapi.testclient import TestClient

from news_hub.api import app, get_llm_client
from news_hub.db import Base, engine
from news_hub.llm import FakeLLM, LLMUnavailable


async def create_tables() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def main() -> None:
    _step.show_log()
    with TestClient(app) as client:
        client.portal.call(create_tables)
        client.post("/api/scrape", json={"source": "snapshot"})

        print("--- двічі невалідна відповідь → 502 ---")
        fake = FakeLLM(["не json", '{"summary": "x"}'])
        app.dependency_overrides[get_llm_client] = lambda: fake
        response = client.post("/api/news/3/analyze")
        print(response.status_code, response.json())

        print("\n--- провайдер лежить: шість запитів поспіль ---")
        fake = FakeLLM([LLMUnavailable("моделі Gemini зараз недоступні")] * 5)
        app.dependency_overrides[get_llm_client] = lambda: fake
        for n in range(1, 7):
            response = client.post("/api/news/7/analyze")
            print(n, response.status_code, response.headers.get("Retry-After"), response.json()["detail"])
        print("provider calls:", len(fake.calls))
        print("analyzed_at:", client.get("/api/news/7").json()["analyzed_at"])
        client.portal.call(app.state.redis.delete, "cb:llm:open", "rate:analyze:testclient")

        print("\n--- фонова задача, коли провайдер лежить ---")
        fake = FakeLLM([LLMUnavailable("моделі Gemini зараз недоступні")] * 5)
        app.dependency_overrides[get_llm_client] = lambda: fake
        job = client.post("/api/analyze/jobs", json={"limit": 20}).json()
        status = client.get(f"/api/analyze/jobs/{job['job_id']}").json()
        print({key: status[key] for key in ("status", "news_found", "news_analyzed", "news_failed", "error")})
        print("provider calls:", len(fake.calls))
    app.dependency_overrides.clear()


main()

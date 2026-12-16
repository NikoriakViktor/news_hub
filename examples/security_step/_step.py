"""Спільне для прикладів кроку 8: код кроку з steps/08_security і застосунок у пам'яті.

Нічого не йде в мережу: база — SQLite у пам'яті, Redis — fakeredis, LLM — FakeLLM.
Секрети кожен скрипт генерує сам (secrets), а не читає з .env.
"""
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

STEP = Path(__file__).resolve().parents[2] / "steps" / "08_security"
sys.path.insert(0, str(STEP))
os.environ.setdefault("REDIS_URL", "fakeredis://")      # до імпорту news_hub
os.environ.setdefault("LLM_PROVIDER", "fake")


def title(text: str) -> None:
    print(f"--- {text}")


@contextmanager
def open_api(env: dict[str, str] | None = None, *, clear: tuple[str, ...] = ()) -> Iterator["TestClient"]:  # noqa: F821
    """TestClient застосунку кроку 8 з тимчасовою базою в пам'яті; env — змінні на час старту (lifespan)."""
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import async_sessionmaker
    from sqlalchemy.pool import StaticPool

    from news_hub.api import app, get_session_factory
    from news_hub.db import Base, get_db, make_engine

    saved = {k: os.environ.get(k) for k in (*(env or {}), *clear)}
    for key in clear:
        os.environ.pop(key, None)
    os.environ.update(env or {})
    engine = make_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

    async def get_test_db():  # type: ignore[no-untyped-def]
        async with factory() as session:
            yield session
            await session.commit()

    async def create_tables() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    app.dependency_overrides[get_db] = get_test_db
    app.dependency_overrides[get_session_factory] = lambda: factory
    try:
        with TestClient(app) as client:
            client.portal.call(create_tables)
            client.portal.call(app.state.redis.flushdb)
            yield client
            client.portal.call(engine.dispose)
    finally:
        app.dependency_overrides.clear()
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

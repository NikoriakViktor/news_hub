"""Те, що fakeredis лише імітує: справжній сервер Redis. Без REDIS_URL тести пропускаються (s у звіті).

    docker compose up -d redis
    REDIS_URL=redis://localhost:6390/15 pytest -m integration
"""
import os
import time

import pytest
from redis import Redis

from notes_app.rate_limit import RateLimiter

pytestmark = pytest.mark.skipif(not os.environ.get("REDIS_URL"), reason="потрібен REDIS_URL — справжній Redis")


@pytest.fixture
def real() -> Redis:
    with Redis.from_url(os.environ["REDIS_URL"], decode_responses=True) as client:
        yield client


def test_app_talks_to_real_server(client, olena, real) -> None:
    client.get("/notes", headers=olena)
    assert real.info("server")["redis_version"]                     # справжній сервер, не імітація
    assert any(key.startswith("notes:1:list:") for key in real.keys("notes:*"))


def test_window_really_expires(real) -> None:
    limiter = RateLimiter(real, limit=1, window=1)
    assert limiter.hit("1.2.3.4", "write")[0] is True
    assert limiter.hit("1.2.3.4", "write")[0] is False
    time.sleep(1.1)                                                 # Redis сам видалив ключ після EXPIRE
    assert limiter.hit("1.2.3.4", "write")[0] is True

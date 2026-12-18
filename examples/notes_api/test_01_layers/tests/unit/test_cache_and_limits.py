"""Кеш і rate limit — класи над Redis. Замість сервера Redis — fakeredis: та сама поведінка, у пам'яті."""
import fakeredis
import pytest

from notes_app.cache import CACHE_TTL, NoteCache
from notes_app.rate_limit import RateLimiter


@pytest.fixture
def redis() -> fakeredis.FakeRedis:
    return fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)


def test_cache_key_has_owner_and_ignores_param_order(redis) -> None:
    olena, taras = NoteCache(redis, 1), NoteCache(redis, 2)
    assert olena.key(limit=10, search="") == olena.key(search="", limit=10)
    assert olena.key(limit=10) != taras.key(limit=10)
    assert olena.key(limit=10).startswith("notes:1:list:v0:")


def test_invalidate_only_own_version(redis) -> None:
    olena, taras = NoteCache(redis, 1), NoteCache(redis, 2)
    olena.invalidate()
    assert olena.key(limit=10).startswith("notes:1:list:v1:")
    assert taras.key(limit=10).startswith("notes:2:list:v0:")


def test_cache_set_get_and_ttl(frozen_clock, redis) -> None:
    cache = NoteCache(redis, 1)
    key = cache.key(limit=10)
    assert cache.get(key) is None
    cache.set(key, [{"id": 1}])
    assert cache.get(key) == [{"id": 1}]
    assert 0 < redis.ttl(key) <= CACHE_TTL


def test_rate_limiter_window(frozen_clock, redis) -> None:
    limiter = RateLimiter(redis, limit=2, window=30)
    assert [limiter.hit("1.2.3.4", "write")[0] for _ in range(3)] == [True, True, False]
    assert limiter.hit("5.6.7.8", "write")[0] is True               # інша адреса — свій лічильник
    assert 0 < redis.ttl("rate:write:1.2.3.4") <= 30

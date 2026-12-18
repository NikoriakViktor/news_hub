"""cache.get_redis зі справжньою адресою — без справжнього Redis.

monkeypatch.setattr підміняє атрибут на час одного тесту: Redis.from_url повертає fakeredis.
Так перевіряємо СВІЙ код (читає REDIS_URL, викликає ping, закриває), а не бібліотеку redis.
"""
import fakeredis

from notes_app import cache


def test_get_redis_uses_url(monkeypatch) -> None:
    calls = []
    fake = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)

    def fake_from_url(url: str, **options):
        calls.append((url, options))
        return fake

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setattr(cache.Redis, "from_url", fake_from_url)

    dependency = cache.get_redis()                  # генератор: до yield — старт, після — зупинка
    assert next(dependency) is fake
    assert calls == [("redis://localhost:6379/15", {"decode_responses": True})]
    dependency.close()                              # finally: client.close()


def test_get_redis_without_url_is_fakeredis(monkeypatch) -> None:
    """Крок 4: у CI REDIS_URL задано, і гілку «без адреси» не виконав би жоден тест — покриття впало б до 99 %.
    Покриття залежить від середовища: кожну гілку, що вибирається змінною оточення, перевіряй явно."""
    monkeypatch.delenv("REDIS_URL", raising=False)
    dependency = cache.get_redis()
    assert isinstance(next(dependency), fakeredis.FakeRedis)
    dependency.close()

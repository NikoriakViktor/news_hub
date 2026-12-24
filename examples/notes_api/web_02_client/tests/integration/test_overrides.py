"""dependency_overrides: тест вирішує, хто користувач, який Redis і чи діють ліміти."""
import pytest


@pytest.fixture(autouse=True)
def olena_logged_in(as_user, no_limits) -> None:
    as_user(1, "olena")                      # кожен тест цього файлу — від Олени, без POST /token


def test_no_token_needed(client) -> None:
    assert client.get("/users/me").status_code == 200        # /users/me теж бере get_current_user
    assert [n["id"] for n in client.get("/notes").json()] == [1, 2, 3]


def test_switch_user_mid_test(client, as_user) -> None:
    as_user(2, "taras")
    assert [n["title"] for n in client.get("/notes").json()] == ["Купити корм коту"]
    assert client.get("/notes/1").status_code == 404


def test_twenty_notes_without_429(client, make_note) -> None:
    ids = [make_note(f"№{i}")["id"] for i in range(20)]
    assert len(ids) == 20
    assert len(client.get("/notes?limit=100").json()) == 23


# redis — ПЕРЕД client: get_redis має scope="lifespan", його викликають один раз, коли TestClient стартує.
# Підміна, поставлена після старту, вже нічого не змінить (поміняй місцями — тест упаде).
def test_cache_keys_visible(frozen_clock, redis, client) -> None:
    client.get("/notes?limit=5")
    keys = sorted(redis.keys("notes:*"))
    assert keys == ["notes:1:list:v0:done=None&limit=5&search=&skip=0"]
    assert 0 < redis.ttl(keys[0]) <= 60


def test_write_bumps_only_own_version(redis, client, make_note) -> None:
    make_note("Хліб")
    assert redis.get("notes:1:version") == "1"
    assert redis.get("notes:2:version") is None


def test_real_dependency_back_after_clear(client, app) -> None:
    app.dependency_overrides.clear()
    assert client.get("/notes").status_code == 401

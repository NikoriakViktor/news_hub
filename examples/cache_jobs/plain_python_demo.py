"""Те саме, що робить Частина VI, але простим Python, без FastAPI і без Redis.

    python plain_python_demo.py

Кожен розділ — «спершу простий Python» для однієї сторінки частини: обгортки навколо обробника (middleware),
словник у пам'яті процесу (Redis), lru_cache і словник з часом життя (кеш), лічильник у словнику (rate limit),
потік після відповіді (фонові задачі). Мережі, бази й сторонніх пакетів не потрібно.
"""
import functools
import multiprocessing
import subprocess
import sys
import textwrap
import threading
import time
from collections.abc import Callable

Handler = Callable[[str], tuple[int, str]]


def section(title: str) -> None:
    print(f"--- {title}")


# 1. Middleware: обгортка навколо обробника -----------------------------------------------------------------

def router(path: str) -> tuple[int, str]:
    """«Ендпоінти»: обробник отримує шлях і повертає (статус, тіло)."""
    if path == "/news":
        return 200, "[новини]"
    if path == "/boom":
        raise RuntimeError("база недоступна")
    return 404, "немає"


def with_log(handler: Handler) -> Handler:
    def wrapper(path: str) -> tuple[int, str]:
        print(f"  log→ {path}")
        status, body = handler(path)
        print(f"  ←log {status}")
        return status, body
    return wrapper


def with_timing(handler: Handler) -> Handler:
    def wrapper(path: str) -> tuple[int, str]:
        print("  timing→")
        start = time.perf_counter()
        status, body = handler(path)
        print(f"  ←timing {(time.perf_counter() - start) * 1000:.2f}ms")
        return status, body
    return wrapper


def plain_middleware() -> None:
    section("1. middleware простим Python: функція, що загортає обробник")
    app = with_log(with_timing(router))           # log — зовнішній, timing — усередині
    for path in ("/news", "/nope"):
        print(f"{path}: {app(path)}")
    try:
        app("/boom")
    except RuntimeError as error:
        print(f"/boom: виняток {error!r} — рядків «←timing» і «←log» немає")


# 2. Redis: словник у пам'яті процесу -------------------------------------------------------------------------

COUNTER: dict[str, int] = {}


def count_hits(name: str, hits: int, out: "multiprocessing.Queue[str]") -> None:
    for _ in range(hits):
        COUNTER["hits"] = COUNTER.get("hits", 0) + 1
    out.put(f"{name}: hits = {COUNTER['hits']}")


def plain_shared_state() -> None:
    section("2. словник у пам'яті: у кожного процесу свій")
    out: multiprocessing.Queue[str] = multiprocessing.Queue()
    workers = [multiprocessing.Process(target=count_hits, args=(f"процес {i}", 100, out)) for i in (1, 2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    print(sorted(out.get() for _ in workers))
    print(f"головний процес: hits = {COUNTER.get('hits')} — разом 200 запитів, а «бачить» кожен лише свої")


# 3. Кеш: lru_cache і словник з часом життя ------------------------------------------------------------------

DB = {"news:1": "Стара назва"}
DB_READS = 0


def slow_read(key: str) -> str:
    global DB_READS
    DB_READS += 1
    time.sleep(0.2)                               # «база» думає 200 мс
    return DB[key]


@functools.lru_cache(maxsize=128)
def cached_read(key: str) -> str:
    return slow_read(key)


class TTLCache:
    """Словник, у якому кожне значення має час, до якого воно свіже."""

    def __init__(self, ttl: float) -> None:
        self.ttl = ttl
        self.data: dict[str, tuple[float, str]] = {}

    def get(self, key: str, now: float) -> str | None:
        item = self.data.get(key)
        if item is None or item[0] <= now:       # немає або прострочене
            return None
        return item[1]

    def set(self, key: str, value: str, now: float) -> None:
        self.data[key] = (now + self.ttl, value)


def plain_cache() -> None:
    section("3. кеш простим Python: lru_cache")
    for attempt in (1, 2, 3):
        start = time.perf_counter()
        value = cached_read("news:1")
        print(f"{attempt}: {value} за {(time.perf_counter() - start) * 1000:.0f} ms")
    print(f"звернень до бази: {DB_READS} | {cached_read.cache_info()}")
    DB["news:1"] = "Нова назва"
    print(f"після зміни в базі: з кешу {cached_read('news:1')!r}, у базі {DB['news:1']!r}")

    section("4. словник з часом життя (TTL): застаріле зникає само")
    cache = TTLCache(ttl=60)
    cache.set("news:1", "Стара назва", now=0)
    for now in (10, 59, 60, 61):
        print(f"t={now:>2} с: {cache.get('news:1', now=now)}")


# 5. Rate limit: лічильник у словнику ------------------------------------------------------------------------

class PlainLimiter:
    """Фіксоване вікно: номер вікна + клієнт → кількість запитів."""

    def __init__(self, limit: int, window: int) -> None:
        self.limit, self.window = limit, window
        self.counts: dict[tuple[str, int], int] = {}

    def hit(self, client: str, now: float) -> bool:
        key = (client, int(now // self.window))
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key] <= self.limit


def plain_rate_limit() -> None:
    section("5. rate limit простим Python: 3 запити за 60 с на клієнта")
    limiter = PlainLimiter(limit=3, window=60)
    print("олена:", [limiter.hit("олена", now) for now in (0, 1, 2, 3, 4)])
    print("тарас:", [limiter.hit("тарас", now) for now in (5, 6)])
    print("олена о 61 с:", limiter.hit("олена", 61), "— нове вікно, лічильник з нуля")
    two_processes = [PlainLimiter(limit=3, window=60), PlainLimiter(limit=3, window=60)]
    passed = sum(two_processes[i % 2].hit("олена", i) for i in range(10))
    print(f"два процеси, у кожного свій словник: з 10 запитів Олени пройшло {passed} замість 3")
    print(f"розмір словника після 10 000 різних клієнтів: "
          f"{len(_fill(PlainLimiter(limit=3, window=60), 10_000))} ключів — і він не чиститься")


def _fill(limiter: PlainLimiter, clients: int) -> dict[tuple[str, int], int]:
    for i in range(clients):
        limiter.hit(f"10.0.{i // 256}.{i % 256}", 0)
    return limiter.counts


# 6. Фонові задачі: потік після відповіді ---------------------------------------------------------------------

def plain_background() -> None:
    section("6. фонова задача простим Python: потік після відповіді")
    start = time.perf_counter()
    log: list[str] = []

    def stamp(event: str) -> None:
        log.append(f"{(time.perf_counter() - start) * 1000:5.0f} ms  {event}")

    def send_notifications() -> None:
        stamp("задача: старт")
        time.sleep(0.3)
        stamp("задача: кінець")

    def handle_request() -> tuple[int, str]:
        threading.Thread(target=send_notifications).start()
        stamp("обробник повернув 202")
        return 202, "прийнято"

    handle_request()
    time.sleep(0.4)
    print("\n".join(log))

    section("7. процес завершився раніше за задачу (daemon-потік)")
    code = textwrap.dedent("""
        import threading, time
        def task():
            print("задача: старт", flush=True)
            time.sleep(2)
            print("задача: кінець", flush=True)
        threading.Thread(target=task, daemon=True).start()
        time.sleep(0.2)
        print("сервер зупиняється", flush=True)
    """)
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=10)
    print(result.stdout.strip().splitlines())


if __name__ == "__main__":
    plain_middleware()
    plain_shared_state()
    plain_cache()
    plain_rate_limit()
    plain_background()

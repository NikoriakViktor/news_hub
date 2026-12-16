"""Блокуючий виклик у циклі подій — на чистому asyncio, без FastAPI і без мережі.

    python blocking_plain_demo.py

«Запити» — корутини, що 0.3 с чекають «відповідь мережі». Поруч працює «пульс» — задача, яка кожні 0.05 с
прокидається і записує, наскільки пізно прокинулась. Так видно, чи цикл подій був вільний.
Розбір — сторінка книги «Блокуючий код» (Частина IV). Те саме на справжньому сервері — blocking_demo.py.
"""
import asyncio
import logging
import re
import sys
import time

WAIT = 0.3          # «відповідь мережі»
N = 3               # одночасних «запитів»


async def pulse(stop: asyncio.Event, late: list[float], interval: float = 0.05) -> None:
    """Засинає на interval і записує, наскільки пізніше прокинулась."""
    loop = asyncio.get_running_loop()
    while not stop.is_set():
        start = loop.time()
        await asyncio.sleep(interval)
        late.append(loop.time() - start - interval)


async def handler_blocking() -> str:
    time.sleep(WAIT)                            # блокує: без await, цикл стоїть
    return "ok"


async def handler_await() -> str:
    await asyncio.sleep(WAIT)                   # чекає з await: цикл вільний
    return "ok"


async def handler_thread() -> str:
    await asyncio.to_thread(time.sleep, WAIT)   # той самий блокуючий виклик, але в окремому потоці
    return "ok"


async def run(handler) -> tuple[float, float]:  # type: ignore[no-untyped-def]
    """N одночасних «запитів» і пульс поруч → (загальний час, найбільше запізнення пульсу)."""
    stop, late = asyncio.Event(), [0.0]
    watcher = asyncio.create_task(pulse(stop, late))
    await asyncio.sleep(0.1)                    # пульс устиг запуститись
    start = time.perf_counter()
    await asyncio.gather(*(handler() for _ in range(N)))
    elapsed = time.perf_counter() - start
    stop.set()
    await watcher
    return elapsed, max(late)


class ShortPaths(logging.Formatter):
    """Лише назви файлів замість повних шляхів — щоб рядок журналу вмістився на сторінці."""

    def format(self, record: logging.LogRecord) -> str:
        return re.sub(r"/\S*/", "", super().format(record))


def main() -> None:
    print(f"--- 1. {N} одночасних «запити», кожен чекає {WAIT} с; поруч — пульс кожні 0.05 с")
    for label, handler in [("time.sleep у корутині", handler_blocking),
                            ("await asyncio.sleep", handler_await),
                            ("await asyncio.to_thread(time.sleep)", handler_thread)]:
        elapsed, worst = asyncio.run(run(handler))
        print(f"   {label:<38} усього {elapsed:4.2f} с | пульс запізнився до {worst:4.2f} с")

    print("--- 2. asyncio.run(..., debug=True): asyncio сам повідомляє про повільний крок")
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(ShortPaths("   %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(handlers=[handler])
    asyncio.run(handler_blocking(), debug=True)


if __name__ == "__main__":
    main()

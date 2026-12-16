"""Багато «запитів» одночасно — найпростішими засобами asyncio, без бібліотек і без мережі.

    python patterns_plain_demo.py

«Джерело» — корутина, що чекає delay секунд (asyncio.sleep) і повертає заголовок або кидає виняток.
Лічильник `active` показує, скільки «запитів» було в джерелі одночасно.
Розбір — сторінка книги «Паралельні запити» (Частина IV). Справжні HTTP-запити — patterns_demo.py.
"""
import asyncio
import time

active = {"now": 0, "max": 0}


class SourceDown(Exception):
    pass


async def fetch(n: int, delay: float = 0.1, fail: bool = False) -> str:
    active["now"] += 1
    active["max"] = max(active["max"], active["now"])
    try:
        await asyncio.sleep(delay)
        if fail:
            raise SourceDown(f"сторінка {n}: 503")
        return f"Новина {n}"
    finally:
        active["now"] -= 1


def reset() -> None:
    active.update(now=0, max=0)


async def main() -> None:
    print("--- 1. 7 сторінок по 0.1 с")
    start = time.perf_counter()
    titles = [await fetch(n) for n in range(1, 8)]                      # await у циклі
    print(f"   await у циклі:                       {time.perf_counter() - start:.2f} с")

    start = time.perf_counter()
    tasks = [asyncio.create_task(fetch(n)) for n in range(1, 8)]        # спершу запустити всі
    titles = [await task for task in tasks]                             # потім забрати результати
    print(f"   create_task усім, потім await кожної: {time.perf_counter() - start:.2f} с, {titles[:2]} …")

    print("--- 2. сторінка 3 відповідає помилкою")
    tasks = [asyncio.create_task(fetch(n, fail=(n == 3))) for n in range(1, 8)]
    got: list[str] = []
    try:
        for task in tasks:
            got.append(await task)
    except SourceDown as error:
        print(f"   виняток: {error}; зібрано до нього: {got}")
    await asyncio.sleep(0.05)
    lost = sum(1 for t in tasks if t.done() and not t.exception()) - len(got)
    print(f"   ще {lost} задачі завершились успішно, але їхні результати ніхто не забрав")

    print("--- 3. 1000 джерел разом")
    reset()
    tasks = [asyncio.create_task(fetch(n)) for n in range(1000)]
    for task in tasks:
        await task
    print(f"   найбільше одночасно в джерелі: {active['max']}")

    print("--- 4. одна сторінка «зависла» на 2 с")
    start = time.perf_counter()
    tasks = [asyncio.create_task(fetch(n, delay=2.0 if n == 5 else 0.1)) for n in range(1, 8)]
    titles = [await task for task in tasks]
    print(f"   усі 7 сторінок отримано через {time.perf_counter() - start:.2f} с — чекали найповільнішу")


if __name__ == "__main__":
    asyncio.run(main())

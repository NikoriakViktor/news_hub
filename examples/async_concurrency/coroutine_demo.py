"""Що таке корутина і цикл подій — на трьох маленьких дослідах, без сервера.

    python coroutine_demo.py

1. виклик async-функції без await — що він повертає;
2. дві корутини в одному циклі подій: де саме відбувається перемикання;
3. asyncio.run() усередині вже запущеного циклу — помилка, яку бачать в ендпоінтах.
"""
import asyncio
import time
import warnings

T0 = time.perf_counter()


def log(text: str) -> None:
    print(f"   {time.perf_counter() - T0:4.2f} с  {text}")


async def fetch_async(name: str, wait: float) -> str:
    log(f"{name}: надіслав запит, чекаю {wait} с (await)")
    await asyncio.sleep(wait)          # пауза: цикл подій іде до іншої корутини
    log(f"{name}: прийшла відповідь")
    return f"{name}: ok"


async def two_requests() -> list[str]:
    return await asyncio.gather(fetch_async("A (база)", 0.2), fetch_async("B (Redis)", 0.1))


async def nested_run() -> None:
    coro = asyncio.sleep(0)
    try:
        asyncio.run(coro)              # цикл уже працює — другий не створити
    except RuntimeError as error:
        print(f"   RuntimeError: {error}")
        coro.close()                   # корутина так і не запустилась — закриваємо без попередження


def main() -> None:
    print("--- 1. виклик async-функції без await")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)   # «never awaited» — нижче покажемо без нього
        result = fetch_async("rbc", 0.1)
        print(f"   fetch_async('rbc', 0.1) повернув: {type(result).__name__}")
        print("   тіло функції виконалось? рядків «надіслав запит» вище немає — ні")
        result.close()

    print("\n--- 2. дві корутини в одному циклі подій")
    global T0
    T0 = time.perf_counter()
    results = asyncio.run(two_requests())
    log(f"gather повернув: {results}")

    print("\n--- 3. asyncio.run() усередині запущеного циклу")
    asyncio.run(nested_run())


if __name__ == "__main__":
    main()

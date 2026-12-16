"""Крок 7: чому синхронний виклик моделі в async-коді шкодить — три «запити» по 0.5 с.

    python examples/llm_api/blocking_demo.py

Модель імітує sleep: time.sleep — як синхронний SDK, asyncio.sleep — як client.aio.
"""
import asyncio
import time


async def blocking_call() -> None:
    time.sleep(0.5)                 # синхронний SDK: цикл подій стоїть


async def async_call() -> None:
    await asyncio.sleep(0.5)        # client.aio: поки чекаємо, цикл обслуговує інших


async def thread_call() -> None:
    await asyncio.to_thread(time.sleep, 0.5)   # стартовий код: синхронний SDK у потоці


async def three(call) -> float:
    start = time.perf_counter()
    await asyncio.gather(call(), call(), call())
    return time.perf_counter() - start


async def main() -> None:
    print(f"time.sleep у корутині:  {await three(blocking_call):.2f} с")
    print(f"asyncio.to_thread:      {await three(thread_call):.2f} с")
    print(f"await asyncio.sleep:    {await three(async_call):.2f} с")


asyncio.run(main())

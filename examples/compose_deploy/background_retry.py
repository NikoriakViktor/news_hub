"""Сторонній сервіс недоступний при старті — лише asyncio.

    python examples/compose_deploy/background_retry.py

«Telegram» з'являється через 1 с після старту застосунку. Дві версії старту:
  1) чекати реєстрацію прямо в старті (як lifespan кроків 9–10);
  2) реєструватися у фоновій задачі з повторами (як крок 11).
"""
import asyncio
import time

START = time.perf_counter()
telegram_up_at = 1.0                                     # «Telegram» доступний з t = 1 с


def t() -> str:
    return f"t={time.perf_counter() - START:3.1f} с"


async def register() -> None:
    if time.perf_counter() - START < telegram_up_at:
        raise ConnectionError("Cannot connect to host telegram")
    print(f"{t()}  telegram: setWebhook → ok")


async def startup_blocking() -> None:
    await register()                                     # виняток тут = «Application startup failed»


async def register_with_retries(delays: tuple[float, ...] = (0.2, 0.4, 1.0)) -> bool:
    attempt = 0
    while True:
        try:
            await register()
            print(f"{t()}  бот зареєстрований (спроба {attempt + 1})")
            return True
        except ConnectionError as error:
            delay = delays[min(attempt, len(delays) - 1)]
            print(f"{t()}  Telegram недоступний ({error}): повтор через {delay} с")
            await asyncio.sleep(delay)
            attempt += 1


async def serve_news(until: float) -> None:
    while time.perf_counter() - START < until:
        print(f"{t()}  GET /api/news → 200")
        await asyncio.sleep(0.5)


async def main() -> None:
    global START
    print("--- 1. реєстрація в старті")
    try:
        await startup_blocking()
        await serve_news(until=0.5)
    except ConnectionError as error:
        print(f"{t()}  старт не вдався: {error} → жодного запиту новин")

    START = time.perf_counter()
    print("--- 2. реєстрація у фоні з повторами")
    setup = asyncio.create_task(register_with_retries())   # посилання тримаємо: задачу можна скасувати й дочекатися
    await serve_news(until=1.6)
    print(f"{t()}  реєстрація завершилась: {setup.done()}, результат: {setup.result() if setup.done() else '—'}")


asyncio.run(main())

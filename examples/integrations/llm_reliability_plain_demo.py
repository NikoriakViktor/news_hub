"""Виклик ненадійної моделі «в лоб»: лише стандартна бібліотека, без SDK і без мережі.

    python llm_reliability_plain_demo.py

«Модель» — звичайна функція зі сценарієм: повільна відповідь або помилки з HTTP-кодами.
Час зменшено в 10 разів: 0.3 с тут — це 3 с у житті. Як це виправляє llm_kit.py — llm_reliability_demo.py.
Розбір — сторінка книги «Надійність LLM» (Частина IX).
"""
import asyncio
import time


class ProviderError(Exception):
    def __init__(self, status: int) -> None:
        super().__init__(status)
        self.status = status


def make_model(script: list[int | str], delay: float = 0.0):  # type: ignore[no-untyped-def]
    """Повертає «модель», що відповідає за сценарієм: число — помилка з таким кодом, рядок — відповідь."""
    calls: list[float] = []

    async def model(prompt: str) -> str:
        calls.append(time.perf_counter())
        await asyncio.sleep(delay)
        step = script.pop(0) if script else "ok"
        if isinstance(step, int):
            raise ProviderError(step)
        return step

    model.calls = calls  # type: ignore[attr-defined]
    return model


async def naive_retry(model, prompt: str, attempts: int = 3) -> str:  # type: ignore[no-untyped-def]
    """Наївно: будь-яка помилка → одразу ще раз."""
    for attempt in range(attempts):
        try:
            return await model(prompt)
        except ProviderError as error:
            last = error
    raise last


async def main() -> None:
    print("--- 1. повільна модель, без тайм-ауту: користувач просто чекає")
    slow = make_model(["ok"], delay=1.0)
    start = time.perf_counter()
    await slow("<news>x</news>")
    print(f"   відповідь за {time.perf_counter() - start:.1f} с (у житті — {10 * (time.perf_counter() - start):.0f} с)")

    print("--- 2. наївний повтор: 400 «невірна схема» — повторюємо те саме")
    bad = make_model([400, 400, 400])
    try:
        await naive_retry(bad, "p")
    except ProviderError as error:
        print(f"   результат: {error.status}, викликів моделі: {len(bad.calls)}")

    print("--- 3. наївний повтор: 503 «перевантажено» — повторюємо миттєво")
    busy = make_model([503, 503, "ok"])
    start = time.perf_counter()
    print(f"   результат: {await naive_retry(busy, 'p')!r}")
    print(f"   моменти викликів, мс від старту: {[round(1000 * (t - start)) for t in busy.calls]}")

    print("--- 4. п'ять клієнтів отримали 503 одночасно і чекають ту саму паузу")
    start = time.perf_counter()
    moments: list[int] = []

    async def client() -> None:
        await asyncio.sleep(0.4)                      # «почекати 4 с і повторити» — однаково для всіх
        moments.append(round(1000 * (time.perf_counter() - start), -1))

    await asyncio.gather(*(client() for _ in range(5)))
    print(f"   повтори, мс від старту: {moments}")


if __name__ == "__main__":
    asyncio.run(main())

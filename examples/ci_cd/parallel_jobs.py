"""Jobs по черзі чи хвилями за `needs` — модель на asyncio.

    python examples/ci_cd/parallel_jobs.py            # усе зелене
    python examples/ci_cd/parallel_jobs.py --fail     # тести на 3.11 падають

Тривалості — з локальних запусків команд кожного job для книги (секунди), прискорені в 100 разів:
не час GitHub Actions, а пропорції. Встановлення пакетів не враховано.
"""
import asyncio
import sys
import time

SCALE = 100
JOBS = {  # назва: (секунди локально, needs)
    "pytest 3.11": (81, []),        # pytest -m unit + pytest (виміряно на 3.12, ci_by_hand.py)
    "pytest 3.13": (47, []),        # 6.4 с + 40.3 с
    "min-versions": (52, []),
    "postgres": (101, []),
    "types": (188, []),             # mypy --strict --no-incremental
    "supply-chain": (38, []),       # gitleaks по всій історії
    "docker": (73, ["pytest 3.11", "pytest 3.13"]),   # pytest -m docker 30 с + smoke 43 с
}
FAILING = {"pytest 3.11"} if "--fail" in sys.argv else set()


def sequential() -> float:
    return sum(sec for sec, _ in JOBS.values()) / SCALE


async def graph() -> tuple[float, dict[str, str]]:
    status: dict[str, str] = {}
    done = {name: asyncio.Event() for name in JOBS}

    async def run(name: str) -> None:
        sec, needs = JOBS[name]
        for dep in needs:
            await done[dep].wait()
        if any(status[dep] != "success" for dep in needs):
            status[name] = "skipped"
        else:
            await asyncio.sleep(sec / SCALE)
            status[name] = "failure" if name in FAILING else "success"
        done[name].set()

    start = time.perf_counter()
    await asyncio.gather(*(run(name) for name in JOBS))
    return time.perf_counter() - start, status


print(f"по черзі:        {sequential():.2f} с")
took, status = asyncio.run(graph())
print(f"хвилями (needs): {took:.2f} с")
for name, result in status.items():
    print(f"  {name:<13} {result}")

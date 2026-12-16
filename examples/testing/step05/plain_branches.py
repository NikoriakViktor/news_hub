"""Спершу — простий Python: усі рядки виконано, а гілку — ні. Розділ «Покриття» кроку 5.

Свій «звіт покриття» через sys.settrace: які рядки функції виконались і які переходи між ними були.

    python plain_branches.py
"""
import sys
from types import FrameType
from typing import Any


def only_rbc(hosts: list[str]) -> list[str]:
    for host in hosts:
        if not host.endswith("rbc.ua"):
            raise ValueError(host)
    return hosts


LINES = {1: "for host in hosts:", 2: "if not host.endswith(...):", 3: "raise ValueError(host)", 4: "return hosts"}
FIRST = only_rbc.__code__.co_firstlineno
executed: set[int] = set()
arcs: set[tuple[int, int]] = set()


def tracer(frame: FrameType, event: str, arg: Any) -> Any:
    if frame.f_code is not only_rbc.__code__:
        return tracer
    if event == "line":
        line = frame.f_lineno - FIRST
        executed.add(line)
        if tracer.prev is not None:       # type: ignore[attr-defined]
            arcs.add((tracer.prev, line))  # type: ignore[attr-defined]
        tracer.prev = line                 # type: ignore[attr-defined]
    elif event == "call":
        tracer.prev = None                 # type: ignore[attr-defined]
    return tracer


def report(title: str) -> None:
    print(f"== {title}")
    for n, text in LINES.items():
        print(f"  {'✓' if n in executed else '✗'} рядок {n}: {text}")
    print(f"  рядків: {len(executed & LINES.keys())} з {len(LINES)};  "
          f"перехід 2 → 1 («адреса пройшла, беремо наступну»): {'був' if (2, 1) in arcs else 'НЕ БУВ'}")


sys.settrace(tracer)
try:
    only_rbc(["evil.com"])                    # «тест» 1: лише відмова
except ValueError:
    pass
sys.settrace(None)
report("тест 1: only_rbc(['evil.com'])")

sys.settrace(tracer)
only_rbc([])                                  # «тест» 2: порожній список
sys.settrace(None)
report("тести 1 + 2: ще й only_rbc([])")

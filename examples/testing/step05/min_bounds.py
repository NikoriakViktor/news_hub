"""Спершу — простий Python: що обіцяє requirements.txt і що встановлено насправді. Розділ «Мінімальні версії».

    cd steps/05_api_testing
    python ../../examples/testing/step05/min_bounds.py
"""
import re
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

def same(a: str, b: str) -> bool:
    """5 == 5.0 == 5.0.0: порівнюємо числа, доповнені нулями."""
    if not re.fullmatch(r"[0-9.]+", a):
        return False
    x, y = [int(n) for n in a.split(".")], [int(n) for n in b.split(".")]
    size = max(len(x), len(y))
    return x + [0] * (size - len(x)) == y + [0] * (size - len(y))


for line in Path("requirements.txt").read_text(encoding="utf-8").splitlines():
    match = re.match(r"([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?>=([0-9.]+)", line.strip())
    if not match:
        continue
    name, lower = match.groups()
    try:
        installed = version(name)
    except PackageNotFoundError:
        installed = "—"
    mark = "=" if same(installed, lower) else "↑"
    print(f"{name:18} обіцяно >= {lower:8} встановлено {installed:8} {mark}")

"""CI руками — лише стандартна бібліотека: те, що робить один job, але на твоєму комп'ютері.

    python examples/ci_cd/ci_by_hand.py steps/12_ci_cd
    python examples/ci_cd/ci_by_hand.py steps/12_ci_cd --break     # те саме з «дрібницею» в коді

Запускає перевірки по черзі з папки кроку і зупиняється на першій, що повернула код виходу ≠ 0, — як кроки
одного job. З --break перевірки йдуть на тимчасовій копії кроку, де в парсері змінено один рядок
(відносні посилання більше не стають повними) — як «дрібниця» перед push. Сам крок не змінюється.
Потрібні залежності кроку (requirements-dev.txt).
"""
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

step = Path(sys.argv[1]).resolve()
CHECKS = [
    ("швидкі тести", [sys.executable, "-m", "pytest", "-m", "unit", "-q", "-p", "no:cacheprovider"]),
    ("усі тести", [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]),
    ("типи", [sys.executable, "-m", "mypy", "--strict", "--no-incremental", "news_hub"]),
]

if "--break" in sys.argv:
    copy = Path(tempfile.mkdtemp()) / step.name
    shutil.copytree(step, copy, ignore=shutil.ignore_patterns(".mypy_cache", ".pytest_cache", "__pycache__", ".env"))
    parser = copy / "news_hub" / "parser.py"
    old = 'return href if href.startswith("http") else BASE_URL + href'
    parser.write_text(parser.read_text(encoding="utf-8").replace(old, "return href"), encoding="utf-8")
    print(f"зміна в копії: news_hub/parser.py — `{old}` → `return href`")
    step = copy

for name, cmd in CHECKS:
    start = time.perf_counter()
    done = subprocess.run(cmd, cwd=step, capture_output=True, text=True, check=False)
    last = (done.stdout + done.stderr).strip().splitlines()[-1]
    mark = "✓" if done.returncode == 0 else "✗"
    print(f"{mark} {name:<13} код {done.returncode}  {time.perf_counter() - start:5.1f} с  {last}")
    if done.returncode != 0:
        print("зупинка: наступні перевірки не запускались")
        sys.exit(done.returncode)
print("усе зелене")

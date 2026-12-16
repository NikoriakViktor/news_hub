"""CI руками — лише стандартна бібліотека і Docker.

    python ci/ci_by_hand.py                 # 3.11, 3.13, 3.14
    python ci/ci_by_hand.py 3.10 3.13       # свої версії

Те, що робить workflows/ci.yml, але локально: lint, потім тести застосунку app/
на кількох версіях Python, кожна — у чистому контейнері python:<версія>-slim
(нічого з ноутбука, крім коду). Код монтується лише для читання, тож кешів ruff і pytest не пишемо.
"""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent        # examples/docker_ci: app/ і ruff.toml
PYTHONS = sys.argv[1:] or ["3.11", "3.13", "3.14"]   # як матриця у workflows/ci.yml


def in_clean_container(python: str, script: str) -> tuple[int, str, float]:
    cmd = [
        "docker", "run", "--rm",
        "-v", f"{ROOT}:/w:ro", "-w", "/w/app",
        "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "PIP_ROOT_USER_ACTION=ignore",
        "-e", "PIP_DISABLE_PIP_VERSION_CHECK=1",
        f"python:{python}-slim", "sh", "-c", script,
    ]
    start = time.perf_counter()
    done = subprocess.run(cmd, check=False, capture_output=True, text=True)
    output = (done.stdout + done.stderr).strip().splitlines()
    return done.returncode, output[-1] if output else "", time.perf_counter() - start


def main() -> int:
    failed = []

    # EXE002: на диску Windows (WSL, /mnt/c) усі файли видно як виконувані, а в git і на GitHub — ні
    code, last, took = in_clean_container("3.13", "pip install -q ruff && ruff check --no-cache --extend-ignore EXE002 .")
    print(f"lint (ruff)          exit={code}  {took:5.1f} с   {last}")
    if code != 0:
        return 1                              # як needs: lint — без лінту тести не запускаємо

    for python in PYTHONS:
        code, last, took = in_clean_container(
            python,
            "pip install -q -r requirements.txt -r requirements-dev.txt"
            " && pytest -q -p no:cacheprovider",
        )
        print(f"pytest · Python {python:<5} exit={code}  {took:5.1f} с   {last}")
        if code != 0:
            failed.append(python)

    print("підсумок:", "усе зелене" if not failed else f"впало на {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

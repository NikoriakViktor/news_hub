"""Які workflows запустяться на подію — тригери як дані.

    pip install pyyaml
    python examples/ci_cd/triggers.py .github/workflows

Для кожного випадку (подія, гілка, змінений файл) перевіряє `on` → `branches` → `paths` кожного workflow.
Маски спрощені (`**` — будь-що, `*` — у межах однієї папки); для файлів цього репозиторію цього досить.
Для pull_request «гілка» — base, куди PR зливають.
"""
import re
import sys
from pathlib import Path

import yaml


def glob(pattern: str) -> re.Pattern[str]:
    rx = re.escape(pattern).replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
    return re.compile(rx + "$")


def runs(wf: dict, event: str, branch: str, files: list[str]) -> bool:
    on = wf.get("on", wf.get(True))          # PyYAML читає ключ `on` як True
    if event not in on:
        return False
    rule = on[event] or {}
    if "branches" in rule and branch not in rule["branches"]:
        return False
    if "paths" in rule and not any(glob(p).match(f) for p in rule["paths"] for f in files):
        return False
    return True


workflows = {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(Path(sys.argv[1]).glob("*.yml"))}
cases = [
    ("pull_request", "main", ["steps/12_ci_cd/news_hub/api.py"]),
    ("pull_request", "feature-a", ["steps/12_ci_cd/news_hub/api.py"]),
    ("pull_request", "main", ["steps/11_compose_deploy/README.md"]),
    ("pull_request", "main", ["docs/tutorials/12_ci_cd/index.md"]),
    ("pull_request", "main", [".github/workflows/news_hub.yml"]),
    ("push", "feature-a", ["steps/12_ci_cd/news_hub/api.py"]),
    ("push", "main", ["steps/12_ci_cd/news_hub/api.py"]),
    ("push", "main", ["docs/tutorials/12_ci_cd/index.md"]),
]
print(f"{'подія':<13} {'гілка':<10} {'змінено':<34} " + " ".join(f"{n:<9}" for n in workflows))
for event, branch, files in cases:
    marks = " ".join(f"{'так' if runs(wf, event, branch, files) else 'ні':<9}" for wf in workflows.values())
    print(f"{event:<13} {branch:<10} {files[0]:<34} {marks}")

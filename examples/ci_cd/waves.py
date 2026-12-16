"""Граф jobs workflow: хвилі за `needs`, matrix, умови, права.

    pip install pyyaml
    python examples/ci_cd/waves.py .github/workflows/news_hub.yml

У першій хвилі — jobs без `needs`, у кожній наступній — ті, чиї `needs` уже виконані.
"""
import sys

import yaml

wf = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
jobs = wf["jobs"]
needs = {name: ([job["needs"]] if isinstance(job.get("needs"), str) else job.get("needs", [])) for name, job in jobs.items()}
done: set[str] = set()
wave = 1
while len(done) < len(jobs):
    ready = [n for n in jobs if n not in done and set(needs[n]) <= done]
    print(f"хвиля {wave}:", ", ".join(ready))
    done |= set(ready)
    wave += 1
for name, job in jobs.items():
    matrix = job.get("strategy", {}).get("matrix")
    if matrix:
        print(f"{name}: matrix {matrix} → {len(next(iter(matrix.values())))} запуски(в)")
    if "if" in job:
        print(f"{name}: if {job['if']}")
    if "permissions" in job:
        print(f"{name}: permissions {job['permissions']}")
    print(f"{name}: timeout-minutes {job.get('timeout-minutes', '— (6 годин за замовчуванням)')}")
print("workflow permissions:", wf["permissions"])

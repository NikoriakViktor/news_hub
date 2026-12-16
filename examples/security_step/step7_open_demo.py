"""Крок 7 без захисту: три запити без пароля. Для порівняння з кроком 8.

python step7_open_demo.py — код з steps/07_llm_api, база в пам'яті, LLM — FakeLLM.
"""
import sys

from _step import STEP, open_api, title

sys.path.insert(0, str(STEP.parent / "07_llm_api"))     # раніше за крок 8: тут news_hub — з кроку 7

with open_api() as api:
    title("крок 7: будь-хто, без пароля")
    print(api.post("/api/scrape", json={"source": "snapshot"}).json()["news_saved"])
    print(api.post("/api/analyze/jobs", json={"limit": 200}).status_code)
    print(api.delete("/api/news").json())

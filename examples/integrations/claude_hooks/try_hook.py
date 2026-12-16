"""Hook — звичайна програма. Подаємо йому події так, як це зробив би Claude Code, і дивимось на відповідь.

    python try_hook.py

Claude Code для кожного виклику інструменту запускає hook окремим процесом, пише JSON події в його stdin
і читає код виходу та stderr. Тут робимо те саме через subprocess — без агента.
"""
import json
import subprocess
import sys
from pathlib import Path

HOOK = Path(__file__).with_name("protect_paths.py")
CWD = "/home/you/news_hub"


def call_hook(stdin: str) -> tuple[int, str]:
    result = subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True, text=True, timeout=10)
    return result.returncode, result.stderr.strip()


def edit(file_path: str) -> str:
    return json.dumps({"hook_event_name": "PreToolUse", "cwd": CWD, "tool_name": "Edit",
                       "tool_input": {"file_path": f"{CWD}/{file_path}"}})


for label, stdin in [
    ("Edit news_hub/api.py", edit("news_hub/api.py")),
    ("Edit migrations/versions/0003_subscriptions.py", edit("migrations/versions/0003_subscriptions.py")),
    ("Edit docs/migrations/versions.md", edit("docs/migrations/versions.md")),
    ("Edit .env", edit(".env")),
    ("зіпсований вхід (не JSON)", "{oops"),
]:
    code, stderr = call_hook(stdin)
    print(f"{label:<48} код виходу {code}")
    if stderr:
        print(f"{'':<48} stderr: {stderr.replace(CWD + '/', '')}")

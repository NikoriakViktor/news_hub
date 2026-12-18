"""Налаштування для AI-агента — теж код, і його теж перевіряємо: hook і дозволи."""
import json
import subprocess
import sys
from pathlib import Path

HOOK = Path(".claude/hooks/unit_tests.py")


def run_hook(file_path: str, project: Path = Path(".")) -> subprocess.CompletedProcess:
    """Запустити hook так, як це робить Claude Code: JSON події — на stdin."""
    event = {"hook_event_name": "PostToolUse", "tool_name": "Edit", "tool_input": {"file_path": file_path}}
    return subprocess.run([sys.executable, str(HOOK.resolve())], input=json.dumps(event), capture_output=True,
                          text=True, env={**__import__("os").environ, "CLAUDE_PROJECT_DIR": str(project.resolve())})


def test_hook_green_for_py_and_silent_for_md() -> None:
    assert run_hook("notes_app/storage.py").returncode == 0
    assert run_hook("README.md").returncode == 0


def test_hook_red_when_unit_tests_fail(tmp_path) -> None:
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers =\n    unit: швидкі\n", encoding="utf-8")
    (tmp_path / "test_broken.py").write_text(
        "import pytest\n\n\n@pytest.mark.unit\ndef test_broken():\n    assert 1 == 2\n", encoding="utf-8")
    result = run_hook("notes_app/storage.py", project=tmp_path)
    assert result.returncode == 2                       # код 2: Claude Code покаже stderr агентові
    assert "pytest -m unit впав" in result.stderr
    assert "1 failed" in result.stderr


def test_settings_deny_wins() -> None:
    rules = json.loads(Path(".claude/settings.json").read_text(encoding="utf-8"))["permissions"]
    assert "Bash(git push *)" in rules["deny"]
    assert "Edit(./tests/**)" in rules["ask"]               # правка тестів — лише з дозволу людини
    assert not set(rules["allow"]) & set(rules["deny"])


def test_hook_shows_import_error(tmp_path) -> None:
    """Помилка імпорту в conftest.py: pytest пише її в stderr. Hook мусить переслати і її, інакше агент бачить порожнечу."""
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers =\n    unit: швидкі\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text("from notes_app.schemas import NoSuchModel\n", encoding="utf-8")
    result = run_hook("notes_app/storage.py", project=tmp_path)
    assert result.returncode == 2
    assert "NoSuchModel" in result.stderr

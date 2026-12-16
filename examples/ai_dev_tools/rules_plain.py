"""Спрощена модель дозволів агента на чистому Python (крок 6).

    python rules_plain.py

Це не код Claude Code, а модель його правила: перед кожною дією перевір deny, потім ask, потім allow;
нічого не підійшло — читання файлів дозволено, решту спитай у людини. Шаблони — як у .claude/settings.json кроку 6 (fnmatch замість
справжнього розбору команд).
"""
from fnmatch import fnmatch

RULES = {
    "deny": ["Read(./.env)", "Bash(pip install *)", "Bash(git push *)", "Bash(alembic downgrade *)", "WebFetch"],
    "ask": ["Edit(./tests/*)"],
    "allow": ["Bash(pytest *)", "Bash(mypy *)", "Bash(git diff *)", "Bash(git status *)"],
}


def decide(action: str, rules: dict[str, list[str]]) -> str:
    for verdict in ("deny", "ask", "allow"):                 # порядок важливий: deny перемагає
        if any(fnmatch(action, pattern) for pattern in rules[verdict]):
            return verdict
    if action.startswith("Read("):
        return "allow (читання за замовчуванням)"
    return "ask (немає правила)"


ACTIONS = ["Bash(pytest -m unit -q)", "Bash(git push origin main)", "Edit(./tests/test_api.py)",
           "Edit(./news_hub/rss.py)", "Read(./.env)", "Bash(pip install feedparser)"]

print("== правила кроку 6")
for action in ACTIONS:
    print(f"{action:32} → {decide(action, RULES)}")

wide = {"deny": RULES["deny"], "ask": [], "allow": ["Bash(git *)", "Bash(pip *)", "Edit(*)"]}
print("== широкий allow, але deny кроку 6 лишився")
for action in ["Bash(git push origin main)", "Bash(pip install feedparser)", "Edit(./tests/test_api.py)"]:
    print(f"{action:32} → {decide(action, wide)}")

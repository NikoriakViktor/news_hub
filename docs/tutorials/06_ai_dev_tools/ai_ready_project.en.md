---
title: "CLAUDE.md Example for Python: Permissions, Hook and Skill"
description: "How to prepare a Python project for Claude Code: a CLAUDE.md example, deny, ask and allow in settings.json, a hook that runs tests and your own skill."
---

# CLAUDE.md Example for Python: Permissions, Hook and Skill

**In short.** In `CLAUDE.md` write the check commands and the rules that are not visible from the code. Put what must not be done into `permissions.deny`, because `CLAUDE.md` only asks, while a permission forbids. Make the check after every edit with a hook: it always runs.

> Step 6 · section 1 of 3. Code: [`CLAUDE.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/CLAUDE.md), [`.claude/settings.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/.claude/settings.json), [`.claude/hooks/unit_tests.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/.claude/hooks/unit_tests.py), [`.claude/skills/add-news-source/SKILL.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/.claude/skills/add-news-source/SKILL.md).
> Theory: [Part IX. An AI Agent in the Project](../../09_integrations/ai_dev_tools.md), [Part IX. Integrations: WebSocket, LLM, Telegram, AI Agent](../../09_integrations/README.md).

> **What you will take from this section.** You will prepare the `news_hub` repository for work with an AI agent the way you prepare a workplace for a new colleague: a note with the rules (`CLAUDE.md`), a pass only to the doors they need (permissions), a sensor that goes off after every edit (a hook) and a process sheet for repeated work (a skill). You will see how "the agent usually does it" differs from "it will always happen", run the hook by hand without any agent, and learn why `allow` from someone else's repository has no effect until you trust the folder.

## The Task { #task }

Imagine that tomorrow a new colleague joins the project. They read code fast, can run tests and do not get tired. But they have never seen `news_hub`, have not been to a single meeting and know none of the stories from the earlier steps. You give them the task "add a second news source" and go to drink coffee.

This colleague is **Claude Code**, an AI agent for development. It reads the project's code, edits files, runs commands (tests, `mypy`, `git`) and decides on its own what to do next until the task is done. It differs from a chat in that it **acts** in the repository and does not only write text.

The agent sees only what is in the repository and in the prompt. It does not know that in `news_hub`:

- domains are checked without `endswith` (step 5 found `fakerbc.ua`);
- tests do not go to the network, new markup is a file in `tests/fixtures/`;
- `pytest -m unit` must be run after every change;
- you may not change existing tests to make them pass.

??? question "Think: the agent does not know the rule “domains without `endswith`”. Where could it learn it if nobody tells it?"
    Only from the code. In `models.py` of step 5 there is `is_rbc_host` with a comment, and in the tests there is `fakerbc.ua`. If the agent reads exactly these files and draws the right conclusion, you are lucky. If it starts from `parser.py` and writes `host.endswith("pravda.com.ua")` for the new domain, the bug of step 5 comes back. A rule that lives only in the project's history does not exist for a new colleague.

All of this has to be **written down**, and split into two piles: what the agent should **know**, and what must **happen** no matter what it decides.

### How the Agent Works: the "Action → Check" Loop { #loop }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    P["prompt<br>“add a news source”"] --> C["context: CLAUDE.md,<br>files the agent has read"]
    C --> A["action: Read / Edit / Bash"]
    A --> PERM{"allowed?<br>permissions"}
    PERM -- no --> ASK["ask the human<br>or refuse"]
    PERM -- yes --> H["PostToolUse hook<br>pytest -m unit"]
    H --> R["tool result<br>test output, error"]
    R --> D{"task done?"}
    D -- no --> A
    D -- yes --> OUT["answer<br>and changes in files"]

    class P,C,A,R step
    class PERM,D decision
    class ASK,H warning
    class OUT success
```

The main thing in the diagram is the **loop**: the agent runs the tests itself, reads the error and fixes it. So the quality of the result depends not only on the prompt but also on **what the agent can check itself with**: tests, types, a hook. In step 5 we made `pytest -m unit` fast, and now this speed works for the agent: it can check itself after every edit.

## The Idea: a Workplace for a New Colleague { #idea }

Remember how a good workshop takes on a new worker.

- They get a **note for the first shift**: where things are, which tools to check the work with, what is never done here. They will read it, but may forget something or understand it their own way.
- They get a **pass**: the warehouse yes, the server room no, accounting only with an escort. Whatever they decide, the server room door will not open.
- There is a **sensor** on the machine: after every part it checks the dimensions by itself and, if something is wrong, turns on a red light. The worker does not need to remember "let me check".
- For repeated work there is a **process sheet** on the wall: "a new part: 1) drawing, 2) blank, 3) …". It was written once and is used every time.

| Workshop | Claude Code in `news_hub` | Guarantee |
|---|---|---|
| note for the first shift | `CLAUDE.md` | the agent **usually** follows it |
| pass | `permissions` in `.claude/settings.json`: `allow` / `ask` / `deny` | the forbidden **will not happen** |
| sensor on the machine | `PostToolUse` hook → `pytest -m unit` | the check **always** runs |
| process sheet | the `/add-news-source` skill | the order of work is **written down once** |

The idea of the section: **what must happen without fail cannot be left in a note**. A note is for knowledge; a pass and a sensor are for guarantees.

## Change 1: `CLAUDE.md`, the Project Context { #claude-md }

`CLAUDE.md` is a Markdown file in the project root that Claude Code reads at the start of **every** session. A prompt lives for one conversation, but the project rules are needed in each, so they live here. The step's file:

```markdown title="CLAUDE.md"
# news_hub — новинний агрегатор

Сторінки rbc.ua → `parse_rbc_news` → `RawNews` → перевірка `NewsItem` (Pydantic) → PostgreSQL / SQLite
(SQLAlchemy 2 async) → кеш Redis → FastAPI. Python 3.11+.

## Команди
- `pytest -m unit` — швидкі тести без бази, Redis і мережі; запускати після кожної зміни
- `pytest` — усі тести (SQLite у пам'яті + fakeredis + локальний aiohttp-сервер)
- `mypy --strict news_hub` — типи; має бути чисто
- `alembic revision --autogenerate -m "…"` після зміни `tables.py`; міграцію перечитати очима

## Структура
- `news_hub/parser.py` — HTML rbc.ua → `list[RawNews]` (лише рядки, без перевірок)
- `news_hub/models.py` — `NewsItem`, `validate_news`, перевірка доменів
- `news_hub/scraper.py` — aiohttp; `repository.py` — увесь SQL; `api.py` — ендпоінти
- `tests/unit/`, `tests/integration/`, `tests/fixtures/` — збережені сторінки для тестів

## Правила
- Будь-яке джерело новин повертає `list[RawNews]`; перевіряє лише `NewsItem`. Відхилене — у `rejected`, не мовчки.
- Домени — лише точний збіг або піддомен (`host == d or host.endswith("." + d)`), ніколи `endswith(d)`.
- Тести не ходять у мережу: нова розмітка → файл у `tests/fixtures/` + тест конвеєра «парсер → модель».
- Не змінюй наявні тести, щоб вони пройшли. Якщо тест здається хибним — зупинись і поясни чому.
- Нових залежностей не додавай; якщо без неї ніяк — зупинись і поясни, навіщо вона.
- Секрети — лише зі змінних середовища; `.env` не читати й не комітити.
- Анотації типів скрізь; `logging.getLogger("news_hub")` замість `print`; коментарі й docstring — українською.
```

<!-- en-only -->
The file in the repository is written in Ukrainian. It has a one-sentence description of the data path, then the sections "Команди" (Commands), "Структура" (Structure) and "Правила" (Rules).
<!-- /en-only -->

The first line after the heading is the whole path of the data in one sentence. The agent sees at once which parts the project consists of and in what order data passes through them. Then come three sections, three questions that the agent would otherwise answer by guessing:

| Section | What it gives the agent | Where the rule comes from |
|---|---|---|
| **Commands** | how to check itself: fast (`-m unit`), full (`pytest`), types | `pytest.ini` and markers from step 5 |
| **Structure** | where to look and what is responsible for what: the parser only parses, the model only checks | the layers from steps 1–3 |
| **Rules** | what **cannot be seen from the code** | each one is a conclusion of one of the earlier steps |

The rules are the most valuable part, because somebody has already broken each of them:

- "never `endswith(d)`": step 5, branch coverage found `fakerbc.ua`;
- "tests do not go to the network": step 5, fixtures and a network mock;
- "what is rejected goes to `rejected`, not silently": step 2, `validate_news`;
- "do not change existing tests": "the tests pass because they were changed" is the easiest way to get a green run without working code.

??? question "Think: why is the rule about domains written with a formula and not just with the words “check domains correctly”?"
    Because everyone understands "correctly" in their own way, and so does the agent. The author of the step 4 code also believed that `endswith("rbc.ua")` was correct. The formula `host == d or host.endswith("." + d)` leaves no room for interpretation: an exact match or a dot before the domain. A useful rule in `CLAUDE.md` is one that you can check by looking at a line of code: "`pytest -m unit` after every change" is one, "write quality code" is not.

### A Stale `CLAUDE.md` Is Worse than None { #stale }

The original example of `CLAUDE.md` for the aggregator was left over from the times when the project was `news_dashboard` on MongoDB:

```diff title="CLAUDE.md: old example → news_hub"
-# Проект: News Dashboard API
-## Технологічний стек
-- Python 3.12, FastAPI 0.115, MongoDB (motor 3.7)
-## Команди розробки
-- `docker compose up --build` — запустити всі сервіси
-- `pytest tests/ -v` — запустити тести
-## Структура проекту
-- `app/main.py` — FastAPI ендпоінти
-- `app/nlp.py` — NLP pipeline (pymorphy3 + spaCy)
-## Важливі правила
-- Завжди використовуй async/await для MongoDB (motor)
+# news_hub — новинний агрегатор
+## Команди
+- `pytest -m unit` — швидкі тести без бази, Redis і мережі; запускати після кожної зміни
+- `mypy --strict news_hub` — типи; має бути чисто
+## Структура
+- `news_hub/parser.py` — HTML rbc.ua → `list[RawNews]` (лише рядки, без перевірок)
+- `news_hub/models.py` — `NewsItem`, `validate_news`, перевірка доменів
+## Правила
+- Будь-яке джерело новин повертає `list[RawNews]`; перевіряє лише `NewsItem`.
+- Домени — лише точний збіг або піддомен, ніколи `endswith(d)`.
+- Тести не ходять у мережу: нова розмітка → файл у `tests/fixtures/` + тест конвеєра.
+- Не змінюй наявні тести, щоб вони пройшли. Якщо тест здається хибним — зупинись і поясни.
+- Нових залежностей не додавай; якщо без неї ніяк — зупинись і поясни.
```

??? question "Think: a new colleague got a note that says “the database is MongoDB, the main file is `app/main.py`”. The project has neither. What will they do in the first hour?"
    Search. The note is from people who know the project, so they will believe it more than their own eyes: "`app/` must be somewhere in a subfolder", "MongoDB must be connected through an environment variable". The agent behaves the same way, only faster: it will confidently go looking for `motor`, and may even add it. Without the note it would at least look at the code.

The old example describes MongoDB, `app/nlp.py` and spaCy, and `news_hub` has none of this. So `CLAUDE.md` changes together with the code, like a README: a new layer, a new command, a new rule means a new line.

What else is worth knowing about `CLAUDE.md`:

- **It adds up, it does not replace.** `./CLAUDE.md` in git is for the whole team; `~/.claude/CLAUDE.md` holds your rules for all projects; `./CLAUDE.local.md` holds your rules for this project only (add it to `.gitignore`). The agent gets all of them together. How exactly the files are found and combined is in [part IX](../../09_integrations/ai_dev_tools.md).
- **Short and specific.** Up to ~200 lines. "`pytest -m unit` after every change" is useful, "write quality code" is not.
- **It is context, not a lock.** The agent usually follows `CLAUDE.md`, but this is not guaranteed. What *must* happen goes into permissions and a hook.

## Change 2: Permissions, a Line the Agent Will Not Cross { #permissions }

The note says "do not read `.env`". But what if the agent decides that for the task it really must look at the database password? The note will not stop it. A pass will.

### First, Plain Python { #plain-python }

What would such a pass look like if we wrote it ourselves? Here is a **simplified model** in pure Python. It is not Claude Code's code but its rule in miniature: before every action check `deny`, then `ask`, then `allow`; if nothing matched, allow reading a file (this is how Claude Code behaves by default) and ask the human about everything else. The patterns are the same as in the step; [`examples/ai_dev_tools/rules_plain.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ai_dev_tools/rules_plain.py):

```python title="examples/ai_dev_tools/rules_plain.py (fragment)"
from fnmatch import fnmatch

RULES = {
    "deny": ["Read(./.env)", "Bash(pip install *)", "Bash(git push *)", "Bash(alembic downgrade *)", "WebFetch"],
    "ask": ["Edit(./tests/*)"],
    "allow": ["Bash(pytest *)", "Bash(mypy *)", "Bash(git diff *)", "Bash(git status *)"],
}


def decide(action: str, rules: dict[str, list[str]]) -> str:
    for verdict in ("deny", "ask", "allow"):                 # the order matters: deny wins
        if any(fnmatch(action, pattern) for pattern in rules[verdict]):
            return verdict
    if action.startswith("Read("):
        return "allow (читання за замовчуванням)"
    return "ask (немає правила)"
```

```text
$ python rules_plain.py
== правила кроку 6
Bash(pytest -m unit -q)          → allow
Bash(git push origin main)       → deny
Edit(./tests/test_api.py)        → ask
Edit(./news_hub/rss.py)          → ask (немає правила)
Read(./.env)                     → deny
Bash(pip install feedparser)     → deny
```

??? question "Think: somebody “simplified” `allow` to `Bash(git *)`, `Bash(pip *)` and `Edit(*)` but left `deny`. Can the agent now do `git push`?"
    No. The model checks `deny` first, and `Bash(git push *)` matches before the wide `Bash(git *)`. A run of the same script (the first line of the output says "wide allow, but the deny of step 6 is kept"):

    ```text
    == широкий allow, але deny кроку 6 лишився
    Bash(git push origin main)       → deny
    Bash(pip install feedparser)     → deny
    Edit(./tests/test_api.py)        → allow
    ```

    But editing tests now passes without a question: `ask` is empty, and `Edit(*)` allows it. A wide `allow` did not open what is forbidden, but it quietly removed "ask me". What happens when `deny` is removed too is in the [checkpoint](checkpoint.md#find-bug-permissions).

### How Claude Code Decides This { #settings-json }

Claude Code does the same, only built in and with command parsing. The rules are in the step's `.claude/settings.json`:

```json title=".claude/settings.json"
{
  "permissions": {
    "allow": [
      "Bash(pytest *)",
      "Bash(python -m pytest *)",
      "Bash(mypy *)",
      "Bash(git diff *)",
      "Bash(git status *)"
    ],
    "ask": [
      "Edit(./tests/**)"
    ],
    "deny": [
      "Read(./.env)",
      "Read(./.env.*)",
      "Bash(pip install *)",
      "Bash(git push *)",
      "Bash(alembic downgrade *)",
      "WebFetch"
    ]
  },
  "hooks": { … }
}
```

Before **every** tool call Claude Code checks it against the rules: `deny` means refuse, `ask` means ask the human, `allow` means run without a question.

| Line | Why |
|---|---|
| `allow: pytest, python -m pytest, mypy` | the agent checks itself without asking the human about every run |
| `allow: git diff, git status` | the agent sees what it changed and can show the diff in its report |
| `ask: Edit(./tests/**)` | changing tests only with your permission: "the tests pass because they were changed" is the most common cheat |
| `deny: Read(./.env)`, `Read(./.env.*)` | secrets do not get into the agent's context, and so not into code or a log |
| `deny: pip install` | no new (or invented) packages without a human; the rule from `CLAUDE.md` becomes a boundary |
| `deny: git push` | a human pushes to the remote repository |
| `deny: alembic downgrade` | rolling back a migration deletes tables and data |
| `deny: WebFetch` | other people's pages are a source of prompt injections: instructions hidden in the text that the agent reads |

How to read the rules:

- **`deny` is stronger than `allow`.** A wide `Bash(git *)` in `allow` would not open `git push`, because it is forbidden: the same thing the model above showed.
- **`Bash(pytest *)`**: the `*` after the space covers any arguments (`pytest -m unit -q`). A compound command (`&&`, `|`, `;`) is checked in parts: `Bash(pytest *)` will not allow `pytest && rm -rf .`. Our `fnmatch` model cannot do this, and that is one of the reasons not to write such a pass yourself.
- **Paths** `./.env`, `./tests/**` are relative to the project folder.

??? question "Think: the rule “add no new dependencies” is already in `CLAUDE.md`. Why also `deny: Bash(pip install *)`?"
    Because `CLAUDE.md` is a note and `deny` is a pass. An agent that failed to parse RSS with the standard library may well decide "there is no way without `feedparser` here" and try to install it, especially if the prompt has no reminder. `deny` turns the rule into a boundary: the command will not run, however convincing its argument seems to the agent. And the human gets a question instead of a done deed.

### A Finding: `allow` from a Repository Has No Effect without Trust { #trust }

The first run of the agent in the configured folder ended unexpectedly: `pytest` could not be run a single time ("This command requires approval"), although `Bash(pytest *)` is in `allow`. The hook worked at the same time. The reason is in the message that Claude Code printed to stderr in that run (a record of the experiment, it cannot be reproduced without the agent):

```text
Ignoring 5 permissions.allow entries from .claude/settings.json: this workspace has not been trusted.
Run Claude Code interactively here once and accept the trust dialog, …
```

??? question "Think: why does Claude Code ignore only `allow` from the repository file, and not `deny` and `ask` from the same file?"
    Imagine that you clone an unfamiliar repository. If its `.claude/settings.json` took effect at once, the author of the repository could write `allow: Bash(curl *)` there, and your agent would run such commands without a question. `allow` **widens** what is possible, so it needs your permission. `deny` and `ask` only **narrow** it: the worst they can do is make the agent ask more often. So it is safe to trust them at once.

This is by design. The `allow` rules from `.claude/settings.json` take effect only after you have **trusted the folder**, in a dialog at the first interactive run of `claude`. Otherwise any cloned repository would give itself permission to run commands. `deny` and `ask` take effect at once: they only narrow what is possible. The non-interface mode `claude -p` skips the dialog, so in an untrusted folder `allow` from the file is silently ignored.

For a fair comparison, both runs in the [experiment](two_prompts.md) got the same permissions through the `--allowedTools` flag.

!!! warning "Someone else's repository"
    A `.claude/settings.json` with `allow` and hooks is code that will run on your machine. Before you trust a folder from a cloned repository, look through `.claude/` as carefully as you would through `setup.py`.

## Change 3: a Hook, a Check the Agent Cannot Forget { #hook }

`CLAUDE.md` says "`pytest -m unit` after every change". The agent usually does that. But "usually" is not "always": after the tenth edit in a row it may decide that the change is small and the tests can wait. We need a sensor on the machine.

A **hook** is a command that Claude Code runs by itself at a certain moment of the agent's work. Unlike `CLAUDE.md`, a hook **always** runs: it is started not by the agent but by the program inside which the agent works.

```json title=".claude/settings.json (fragment)"
"hooks": {
  "PostToolUse": [
    {
      "matcher": "Edit|Write",
      "hooks": [
        {
          "type": "command",
          "command": "python \"$CLAUDE_PROJECT_DIR/.claude/hooks/unit_tests.py\""
        }
      ]
    }
  ]
}
```

| Entry | What it means |
|---|---|
| `PostToolUse` | the event: **after** a tool has run |
| <code>"matcher": "Edit&#124;Write"</code> | only for the tools that edit and create files, not for `Read` or `Bash` |
| `"type": "command"` | run a shell command |
| `$CLAUDE_PROJECT_DIR` | the project root: the hook is found whatever subfolder the agent works in |

The hook itself is 20 lines of Python:

```python title=".claude/hooks/unit_tests.py"
"""Claude Code PostToolUse hook: after every change of a project .py file — the fast tests.

Claude Code passes JSON with the tool_name and tool_input.file_path fields on stdin. If the tests failed,
the exit code is 2: Claude sees stderr (the tail of the pytest output) and must fix it before going on.
"""
import json
import subprocess
import sys

event = json.load(sys.stdin)
path = event.get("tool_input", {}).get("file_path", "")
if not path.endswith(".py"):
    sys.exit(0)

result = subprocess.run([sys.executable, "-m", "pytest", "-m", "unit", "-q", "-p", "no:cacheprovider", "-x"],
                        capture_output=True, text=True)
if result.returncode != 0:
    print("pytest -m unit впав після зміни", path, file=sys.stderr)
    print("\n".join(result.stdout.splitlines()[-25:]), file=sys.stderr)
    sys.exit(2)
```

Let us read it line by line:

- **The input** is the event JSON on stdin: `tool_name` and `tool_input.file_path` (which file was changed). A hook is an ordinary program: Claude Code starts it as a separate process and writes the event to its standard input.
- **Only `.py`.** An edit of a README or a fixture does not run the tests.
- **`pytest -m unit -x`**: only the fast tests, up to the first failure. The hook runs after every edit, so it must take seconds. Here the split into layers from [step 5](../05_api_testing/test_layers.md) paid off: without it the hook would drive the database and Redis after every comma.
- **`sys.executable`** is the same Python that runs the hook, and so the same `pytest` from the same environment.
- **The exit code** is the language the hook uses to talk to the agent:

| Exit code | For `PostToolUse` |
|---|---|
| `0` | all is well, the agent goes on |
| `2` | the edit is already made, but stderr goes to the agent as an error to fix |
| other | a non-critical hook error; the agent continues |

??? question "Think: a `PostToolUse` hook runs **after** the edit. Can it undo it?"
    No, the file is already changed. Code `2` does not roll back the edit, it tells the agent: "here is what broke, fix it". If you need to **stop** an edit (for example, to forbid editing applied migrations), you need another event, `PreToolUse`, which runs before the tool does. Such a hook is explained in [part IX](../../09_integrations/ai_dev_tools.md).

### The Result: the Hook without an Agent { #hook-result }

A hook is an ordinary script, so you can check it by hand by feeding it the same event that Claude Code would send. From the step folder:

```text
$ echo '{"tool_name": "Edit", "tool_input": {"file_path": "README.md"}}' | python .claude/hooks/unit_tests.py; echo "exit=$?"
exit=0
$ time (echo '{"tool_name": "Edit", "tool_input": {"file_path": "news_hub/rss.py"}}' | python .claude/hooks/unit_tests.py; echo "exit=$?")
exit=0

real	0m1.635s
```

`README.md` is not `.py`, so no tests ran. An edit of `rss.py` ran all 60 fast tests (`pytest -m unit`) in less than 2 s, silently, with code 0. The time depends on the machine: another run gave `0m1.904s`.

??? question "Think: what will the agent see if its edit broke a test? Try to picture it before you open this."
    Exactly the text that the hook writes to stderr. Here is a run in a copy of the step with the agent's code **before** the review ([the analysis](review_with_tests.md#before)):

    ```text
    $ echo '{"tool_name":"Edit","tool_input":{"file_path":"news_hub/rss.py"}}' | python .claude/hooks/unit_tests.py; echo "exit=$?"
    pytest -m unit впав після зміни news_hub/rss.py
    ...................................................F
    =================================== FAILURES ===================================
    ______________ test_item_without_category_is_not_named_after_year ______________

        def test_item_without_category_is_not_named_after_year() -> None:
            """Без <category> категорію брали з URL: /news/2026/09/26/… → «2026»."""
            valid, _ = validate_news(parse_pravda_rss(feed(ITEM.format(extra="<pubDate>Sat, 26 Sep 2026 21:40:00 +0300</pubDate>"))))
    >       assert [n.category for n in valid] == ["Новини"]
    E       AssertionError: assert ['2026'] == ['Новини']
    E         
    E         At index 0 diff: '2026' != 'Новини'
    E         Use -v to get more diff

    tests/unit/test_pravda_review.py:23: AssertionError
    =========================== short test summary info ============================
    FAILED tests/unit/test_pravda_review.py::test_item_without_category_is_not_named_after_year
    !!!!!!!!!!!!!!!!!!!!!!!!!! stopping after 1 failures !!!!!!!!!!!!!!!!!!!!!!!!!!!
    1 failed, 51 passed, 53 deselected in 0.59s
    exit=2
    ```

    The file name, the test name, the line and the difference `'2026' != 'Новини'` ("Новини" means "News"): everything needed to fix it. The agent does not have to "remember" to run the tests: the result comes by itself. And `-x` stopped the run at the first failure, which is why there are only `51 passed` and not all of the other 59.

!!! warning "A blacklist hook is not protection"
    A typical example is a hook that blocks `rm -rf` with the regular expression `^rm -rf`. An agent (or a prompt injection in a file it reads) gets around it with `cd / && rm -rf …`, `/bin/rm -rf …` or `python -c "…"`. Dangerous actions are closed by `permissions.deny`. A hook is for quality checks, not a security boundary.

## Change 4: a Skill, the Order of Work Written Once { #skill }

Adding a new news source is a task that will repeat: the RSS of "Українська правда" is the second source, not the last. Explaining "first the fixture, then the tests, then the code" in every prompt is long, and every time you will forget something. A process sheet is written once.

A **skill** is your own command for the agent: a folder with `SKILL.md`. In a project it lives in `.claude/skills/<name>/` and goes into git together with the code. The order of work with a new source is written as `/add-news-source`:

```markdown title=".claude/skills/add-news-source/SKILL.md"
---
name: add-news-source
description: Додати нове джерело новин у news_hub (HTML-сторінка або RSS) за правилами проєкту — фікстура, тести-специфікація, парсер, перевірка доменів.
argument-hint: "[назва джерела] [URL стрічки]"
disable-model-invocation: true
---

Додаємо джерело новин $ARGUMENTS.

1. Спершу збережи зразок стрічки у `tests/fixtures/` (мережі в тестах немає). Якщо зразка немає — зупинись і попроси його.
2. Тести-специфікація в `tests/unit/test_<джерело>.py`: порядок і дублікати, чисті поля `RawNews`,
   час (місцевий київський), конвеєр «парсер → `validate_news`», межові домени (`fake<домен>`, `<домен>.evil.com`).
   Запусти — тести мають ВПАСТИ (коду ще немає).
3. Парсер повертає `list[RawNews]` і нічого не перевіряє; биту розмітку — `ValueError`.
4. Домен — у список дозволених у `models.py` (точний збіг або піддомен). `lang` і `category` — з даних джерела,
   якщо в URL їх немає.
5. `pytest`, `mypy --strict news_hub`. Покажи `git diff --stat` і перелік рішень, які ти ухвалив сам.

Поточний стан:
!`git status --short`
```

<!-- en-only -->
The skill file is in Ukrainian. Its steps: save a feed sample in `tests/fixtures/` (if there is none, stop and ask for it); write specification tests and run them so that they fail; write a parser that returns `list[RawNews]` and checks nothing; add the domain to the allowed list; run `pytest` and `mypy` and list the decisions you made yourself.
<!-- /en-only -->

| Entry | What it does |
|---|---|
| `name`, `description` | the name in the `/` menu; a description that shows what the skill is for |
| `argument-hint` | a hint for the arguments: `/add-news-source Суспільне https://…` |
| `disable-model-invocation: true` | only you call the skill; the agent does not start it itself |
| `$ARGUMENTS` | everything written after `/add-news-source` |
| `` !`git status --short` `` | the command runs **before** the text of the skill reaches the agent: its output is put into the text, so the agent sees at once which files are already changed |

The steps of the skill are the rules of `CLAUDE.md` laid out in order of execution: first the fixture, then the tests that **must fail**, then the code.

??? question "Think: step 2 of the skill writes new files into `tests/`. How will the step's permissions react?"
    `ask: Edit(./tests/**)` will trigger: the agent will ask permission for every new test. This is not an obstacle but the intent: the human sees the specification tests **before** the code. If the specification is wrong, it is better to notice now than after the agent has written a parser for it.

??? question "Think: why does step 1 say “if there is no sample, stop and ask”, and not “find a sample yourself”?"
    Because "find it yourself" without network access (and `WebFetch` is in `deny`) means "make it up". That is what the agent did in run A of the [experiment](two_prompts.md#run-a): the feed was unavailable, so it wrote its own fixture with plausible headlines, and tests based on it. Data that the human did not give is made up, and tests on it check the agent's assumptions, not the requirements.

## Four Layers, and None Replaces Another { #layers }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph L1["CLAUDE.md, skill — context"]
        direction LR
        C1["rules and commands<br>at session start"] --> C2["the agent usually follows,<br>but may not"]
    end
    subgraph L2["permissions — a boundary"]
        direction LR
        P1["deny / ask / allow<br>before every tool"] --> P2["the forbidden will not happen,<br>whatever the agent decides"]
    end
    subgraph L3["hook — automatic check"]
        direction LR
        H1["after every .py edit:<br>pytest -m unit"] --> H2["failed → code 2 →<br>the agent fixes"]
    end
    subgraph L4["specification tests and human review"]
        direction LR
        T1["what exactly<br>must work"] --> T2["what the agent decided itself<br>and what tests do not see"]
    end
    L1 --> L2 --> L3 --> L4

    class C1,P1,H1,T1 step
    class C2 warning
    class P2,H2 success
    class T2 decision
```

| Layer | What it knows | What it does not know |
|---|---|---|
| `CLAUDE.md`, skill | intentions: how things are done here | does not guarantee execution |
| `permissions` | which actions are allowed | nothing about the logic of the code |
| hook | whether the fast tests passed | nothing about what the tests do not ask |
| specification + review | what must work and what could have gone wrong | this is the human |

??? question "Think: all three layers are set up and the hook is green. Does this mean the agent's code is correct?"
    No. The hook knows only what its tests ask about. If no test checks a news item without `<category>`, the hook will stay silent even when the category becomes "2026". The first three layers control the **behaviour** of the agent, but cannot say **what exactly** must work. Only a specification can say that (tests written by a human before the code), and a review afterwards.

The last layer is the topic of the next two sections.

## The Rule { #rule }

!!! tip "Rule"
    What the agent should know goes into `CLAUDE.md` (check commands and rules that cannot be seen from the code). What must not happen goes into `permissions.deny` / `ask`. What must happen after every edit goes into a hook. A repeated order of work goes into a skill. And remember: `allow` from a repository takes effect only in a trusted folder.

## Summary { #summary }

1. **The agent works in an "action → check" loop.** The quality of the result depends on what it can check itself with: fast tests, types, a hook.
2. **`CLAUDE.md` is a note, not a lock.** Commands, structure and rules that cannot be seen from the code; each rule is specific and checkable. A stale file does more harm than a missing one.
3. **Permissions are a boundary.** `deny` > `ask` > `allow`; `allow` from a repository takes effect only after the folder is trusted, `deny` and `ask` at once.
4. **A hook is a sensor that does not forget.** The event on stdin, code `2` means the agent must fix it. For quality, not for security.
5. **A skill is a process sheet.** The order of work is written once and kept in git.

## Check Yourself { #self-check }

1. `CLAUDE.md` says "do not read `.env`". Is that enough? What should you add, and where?
2. `Bash(pytest *)` is in `allow`, but the agent asks for permission every time. What is the most likely reason?
3. A hook ended with code `2`. What happened to the edit the agent has just made?
4. Why does the hook run `pytest -m unit -x` and not the full `pytest`?
5. How does a skill differ from a paragraph with the same steps in `CLAUDE.md`?

??? success "Answers"

    1. No: the agent usually follows `CLAUDE.md`, but not for sure. You need `deny: Read(./.env)` and `Read(./.env.*)` in `.claude/settings.json`; then the reading will not happen, whatever the agent decides.
    2. The folder is not trusted: `allow` from `.claude/settings.json` is ignored until you accept the trust dialog at the first interactive run of `claude`. In `claude -p` you can pass permissions with the `--allowedTools` flag.
    3. The edit stays: `PostToolUse` runs after the tool and rolls nothing back. Code `2` means that stderr with the tail of the `pytest` output went to the agent as an error to fix before going on.
    4. The hook runs after **every** `.py` edit, so it must take seconds: the unit tests take less than two seconds, a full run with the database and Redis takes several times longer. `-x` stops at the first failure: one error is enough for the agent to start fixing.
    5. The agent gets `CLAUDE.md` in every session: these are general rules. You call a skill with the `/add-news-source` command when you need exactly this work: with arguments (`$ARGUMENTS`), a fresh state of the repository (`` !`git status --short` ``) and steps in order of execution. `disable-model-invocation: true` does not let the agent start it itself.

**Next:** [Claude Code Prompt Example: a Bad and a Good Prompt](two_prompts.md): what preparing the project and the prompt changes when the task is the same.

**Official documentation:** [Claude Code: Memory](https://code.claude.com/docs/en/memory) for `CLAUDE.md`; [Claude Code: Settings](https://code.claude.com/docs/en/settings) for permissions.

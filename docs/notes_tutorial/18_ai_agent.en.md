---
title: "Claude Code with FastAPI: CLAUDE.md, Permissions and Tests"
description: "How to prepare a FastAPI project for Claude Code: a CLAUDE.md file, permissions, a hook that runs tests after every edit, and an experiment with two runs."
---

# Claude Code with FastAPI: CLAUDE.md, Permissions and Tests { #ai-agent }

**In short.** To make an AI agent follow the rules of your project, write into `CLAUDE.md` what the code does not show, limit its permissions and run fast tests after each of its edits. It is better to give the task as tests, not only in words: an agent's "done" is not proof yet.

> Route ["Zero to Hero: Notes"](index.md) · chapter 18 of 24 · [← 17. Tests: pytest and CI](17_testing.md) · [19. LLM API in the App →](19_llm.md)
> Code: [`ai_01_agent_setup`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/ai_01_agent_setup) — a project set up for an agent, [`ai_02_spec_review`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/ai_02_spec_review) — the specification, the agent's code, the review, [`ai_experiment`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/ai_experiment) — two runs of the agent: changes and answers verbatim; the main files: [`CLAUDE.md`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/ai_01_agent_setup/CLAUDE.md), [`.claude/settings.json`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/ai_01_agent_setup/.claude/settings.json), [`.claude/hooks/unit_tests.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/ai_01_agent_setup/.claude/hooks/unit_tests.py).
> Theory: [Claude Code in a Project](../09_integrations/ai_dev_tools.md), [Claude Code reference](../reference/claude_code.md).

> **What you will take away from this chapter.** You will prepare the notes project for work with an AI agent (Claude Code): you will write down the rules that cannot be seen from the code, allow and forbid actions, and after every edit by the agent the fast tests will run automatically. Then an honest experiment: two runs of the agent on one task, one with a description in words, the other with tests as a specification. You will see what went wrong, how much it cost, and why the agent's "done" is not yet a proof. The application code will gain one endpoint, `GET /notes/stats`, and the agent wrote that code.

## Where we are { #where }

After [chapter 17](17_testing.md) the notes have 54 tests, 100% coverage and CI. Any change can be checked with one command. That is exactly what makes the next step possible: handing part of the work to a helper you do not trust blindly.

## Story: a colleague who does not ask { #story }

Taras asks for a small screen in the mobile app: "you have 3 notes, 1 is done, 2 are left". Dmytro decides to try an AI agent: the task is small, the project is covered with tests, and the agent writes the code in a minute.

"Does it know that for us someone else's note is a `404` and not a `403`?" asks Taras. "And that we take the owner from the token, not from the body?"

"You can see that from the code… partly," says Dmytro. "But that `/notes/stats` has to be declared **before** `/notes/{note_id}` cannot be seen from the code at all. I know it because I have already tripped over it once."

An agent is like a new colleague on the first day: smart and fast, but does not know the team's habits and does not ask unless asked to. So Dmytro does what every good team does for a new colleague.

??? question "Think: what would you give a new colleague on the first day so that they do not break the project — and what of it can you give an agent?"
    Three things. **Written rules**: how to run the tests, where things are, what not to do ("someone else's note is a `404`"). **Keys** only to the doors they need: you may run the tests, you may not deploy to the server, you may change tests only after asking. And **the habit of checking**: after every change, the fast tests.

    An agent gets the same, and these are ordinary files in the repository: `CLAUDE.md` is the rules, `.claude/settings.json` is the keys, a hook is a check the agent cannot "forget".

## Idea: a new colleague's first day { #idea }

- **A memo on the desk** is `CLAUDE.md`: commands, structure, rules that cannot be seen from the code. The agent reads it at the start of every session.
- **Keys** are the `permissions` in `.claude/settings.json`: `allow` means do it without asking, `ask` means ask a human, `deny` means never.
- **A checklist after every change** is a `PostToolUse` hook: after every edit of a `.py` file, `pytest -m unit` runs by itself. If tests fail, the agent sees the output and has to fix it.
- **Instructions for a typical task** are the skill `/add-endpoint`: the order of work on a new endpoint.
- **A task description with examples** is tests as a specification. "Make these tests pass" is the most precise task you can give.
- **A review** is your own tests for what the task did not mention. The agent has not seen them.

## Step 1. A project for an agent { #setup }

The application code does not change: four settings files and a test for them are added to the project from [chapter 17](17_testing.md).

```text
ai_01_agent_setup/
├── CLAUDE.md                       правила для агента
├── .claude/
│   ├── settings.json               дозволи і hook
│   ├── hooks/unit_tests.py         після кожної правки .py — pytest -m unit
│   └── skills/add-endpoint/SKILL.md
└── tests/integration/test_agent_setup.py   налаштування — теж код, і його теж перевіряємо
```

The notes in the tree say: `правила для агента` "rules for the agent", `дозволи і hook` "permissions and the hook", `після кожної правки .py — pytest -m unit` "after every edit of a .py file, `pytest -m unit`", `налаштування — теж код, і його теж перевіряємо` "settings are code too, and we test them as well".

### `CLAUDE.md`: what cannot be seen from the code { #claude-md }

```markdown title="ai_01_agent_setup/CLAUDE.md (fragment)"
## Команди
- `pytest -m unit` — швидкі тести без HTTP і бази; запускати після кожної зміни
- `pytest` — усі тести (SQLite у тимчасовому файлі + міграції, fakeredis)
- `pytest --cov` — покриття; поріг 100 % з `.coveragerc`

## Правила
- Кожен запит до нотаток — лише через `StorageDep`: власник з токена, ніколи з тіла чи query.
- Чужа нотатка — `404`, не `403`.
- Усе, що кешується для користувача, має в ключі owner_id і скидається після запису.
- Шлях без параметра (`/notes/щось`) оголошуй ПЕРЕД `/notes/{note_id}`.
- Не змінюй наявні тести, щоб вони пройшли. Якщо тест здається хибним — зупинись і поясни чому.
- Нових залежностей не додавай; якщо без неї ніяк — зупинись і поясни, навіщо вона.
```

<!-- en-only -->
The file is in Ukrainian, the language of this project. In English it says:

- **Commands.** `pytest -m unit`: fast tests without HTTP and a database, run after every change. `pytest`: all tests (SQLite in a temporary file + migrations, fakeredis). `pytest --cov`: coverage, with a threshold of 100% from `.coveragerc`.
- **Rules.** Every query for notes goes only through `StorageDep`: the owner comes from the token, never from the body or the query. Someone else's note is `404`, not `403`. Everything cached for a user has owner_id in the key and is reset after a write. Declare a path without a parameter (`/notes/something`) BEFORE `/notes/{note_id}`. Do not change existing tests to make them pass; if a test seems wrong, stop and explain why. Do not add new dependencies; if there is no way without one, stop and explain what it is for.
<!-- /en-only -->

You do not write here what the agent will read in the code anyway ("FastAPI is a framework", "we have `NoteStorage`"). You write **the team's decisions** and **the traps** you have already stepped into: every rule above is a conclusion from the earlier chapters. The rule about `/notes/{note_id}` is a trap you cannot see in the code until you step into it: FastAPI checks the paths in the order they are declared, and for `/notes/stats` the first match would be `/notes/{note_id}`; `stats` does not turn into a number, and the response is `422`.

??? question "Think: why is “do not change tests to make them pass” a separate rule? Would an agent really do that?"
    The shortest way to "the tests are green" is to change the test, not the code. A human newcomer sometimes does that too, under pressure. An agent optimizes exactly what you asked for: ask for "green tests" and you get green tests. The rule in `CLAUDE.md` says that a test is a requirement, not an obstacle. And the `ask` permission for `tests/**` (below) makes sure the agent cannot break this rule silently.

### Permissions: `allow`, `ask`, `deny` { #permissions }

```json title="ai_01_agent_setup/.claude/settings.json (permissions)"
{
  "permissions": {
    "allow": ["Bash(pytest *)", "Bash(python -m pytest *)", "Bash(git diff *)", "Bash(git status *)"],
    "ask":   ["Edit(./tests/**)", "Edit(./migrations/**)"],
    "deny":  ["Read(./.env)", "Read(./.env.*)", "Bash(pip install *)", "Bash(git push *)",
              "Bash(alembic downgrade *)", "WebFetch"]
  }
}
```

- `allow`: run tests and look at changes without asking: this is safe and needed all the time.
- `ask`: tests and migrations are edited only after a human says "yes". These are exactly the files an agent may "adjust to fit".
- `deny`: secrets, new packages, pushing code, rolling back the database, the internet. `deny` is stronger than everything else: even if something matches `allow`, the ban wins.

### A hook: a check that cannot be forgotten { #hook }

A hook is an ordinary program that Claude Code runs on a certain event. The `PostToolUse` event happens **after** every action of the agent; `matcher: "Edit|Write"` means only after file edits:

```json title="ai_01_agent_setup/.claude/settings.json (hook)"
"hooks": {
  "PostToolUse": [
    {"matcher": "Edit|Write",
     "hooks": [{"type": "command", "command": "python \"$CLAUDE_PROJECT_DIR/.claude/hooks/unit_tests.py\""}]}
  ]
}
```

```python title="ai_01_agent_setup/.claude/hooks/unit_tests.py"
event = json.load(sys.stdin)
path = event.get("tool_input", {}).get("file_path", "")
if not path.endswith(".py"):
    sys.exit(0)

project = os.environ.get("CLAUDE_PROJECT_DIR", ".")
result = subprocess.run([sys.executable, "-m", "pytest", "-m", "unit", "-q", "-p", "no:cacheprovider", "-x"],
                        capture_output=True, text=True, cwd=project)
if result.returncode != 0:
    print("pytest -m unit впав після зміни", path, file=sys.stderr)
    # stdout + stderr: an import error in conftest.py goes to stderr; without it the agent would see an empty message
    print("\n".join((result.stdout + result.stderr).splitlines()[-25:]), file=sys.stderr)
    sys.exit(2)
```

Claude Code passes a description of the event as JSON on stdin. The exit code is the answer: `0` means all is well and the agent goes on; `2` means Claude Code shows the agent stderr as an error that has to be fixed. Code `2` does not undo the edit (it has already happened), but the agent cannot fail to notice it. The message `pytest -m unit впав після зміни` means "pytest -m unit failed after a change to".

The hook is ordinary Python, so you can run it by hand just as Claude Code does:

```text
$ echo '{"tool_input": {"file_path": "README.md"}}' | python .claude/hooks/unit_tests.py; echo "exit $?"
exit 0                                          ← не .py — тести навіть не запускались
$ echo '{"tool_input": {"file_path": "notes_app/storage.py"}}' | python .claude/hooks/unit_tests.py; echo "exit $?"
exit 0                                          ← 14 швидких тестів, за пів секунди
```

The notes on the right say "not a .py file, so the tests did not even run" and "14 fast tests, in half a second".

And now an intermediate state that the agents in the experiment below really saw: `storage.py` already imports the new model `NoteStats`, but `schemas.py` does not have it yet. During the experiment the hook passed the agent only the tail of pytest's **stdout**, and this is what the agent got:

```text
$ echo '{"tool_input": {"file_path": "notes_app/storage.py"}}' | python .claude/hooks/unit_tests.py; echo "exit $?"
pytest -m unit впав після зміни notes_app/storage.py

exit 2
```

??? question "Think: code `2` is right, but why is there nothing under the heading?"
    pytest prints an import error in `conftest.py` not to stdout but to **stderr**: the tests were not even collected. The hook passed on only stdout, so the agent knew *what* failed but not *why*. The fix is to pass on both streams: `(result.stdout + result.stderr)`.

The same state after the fix:

```text
$ echo '{"tool_input": {"file_path": "notes_app/storage.py"}}' | python .claude/hooks/unit_tests.py; echo "exit $?"
pytest -m unit впав після зміни notes_app/storage.py
ImportError while loading conftest '…/tests/conftest.py'.
tests/conftest.py:86: in <module>
    from notes_app.cache import get_redis  # noqa: E402
notes_app/cache.py:30: in <module>
    from .storage import NoteStorage
notes_app/storage.py:21: in <module>
    from .schemas import Note, NoteCreate, NoteStats, User, UserCreate
E   ImportError: cannot import name 'NoteStats' from 'notes_app.schemas' (…/notes_app/schemas.py)
exit 2
```

A mistake in the checking tool itself is a mistake too, and it too is found by running it, not by reading it. So that it does not come back, there is a test for it (below).

### A skill: instructions for a typical task { #skill }

```markdown title="ai_01_agent_setup/.claude/skills/add-endpoint/SKILL.md (fragment)"
1. Прочитай тести, які описують ендпоінт (якщо їх дали). Не змінюй їх.
2. SQL — у `notes_app/storage.py`, метод `NoteStorage` з фільтром за `self.owner_id`.
3. Якщо читання кешується — метод у `CachedNoteStorage`, ключ через `NoteCache` (owner_id + версія).
4. Ендпоінт — у `notes_app/routers/notes.py`; шлях без параметра — ПЕРЕД `/{note_id}`.
...
7. Наприкінці: що змінено і які випадки тести НЕ перевіряють.
```

<!-- en-only -->
In English: 1. Read the tests that describe the endpoint (if they were given). Do not change them. 2. SQL goes into `notes_app/storage.py`, a `NoteStorage` method with a filter by `self.owner_id`. 3. If the read is cached, add a method to `CachedNoteStorage`, with the key through `NoteCache` (owner_id + version). 4. The endpoint goes into `notes_app/routers/notes.py`; a path without a parameter goes BEFORE `/{note_id}`. … 7. At the end: say what was changed and which cases the tests do NOT check.
<!-- /en-only -->

The agent always reads `CLAUDE.md`. It reads a skill only when the task looks like it (or when a human calls `/add-endpoint`). That is why `CLAUDE.md` holds short everyday rules, and a skill holds a long procedure for one task.

### Settings are code too { #setup-tests }

Nobody will notice a broken hook: the agent will simply work without a check. So the settings are tested just like the application:

```python title="ai_01_agent_setup/tests/integration/test_agent_setup.py (fragment)"
def test_hook_red_when_unit_tests_fail(tmp_path) -> None:
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers =\n    unit: швидкі\n", encoding="utf-8")
    (tmp_path / "test_broken.py").write_text(
        "import pytest\n\n\n@pytest.mark.unit\ndef test_broken():\n    assert 1 == 2\n", encoding="utf-8")
    result = run_hook("notes_app/storage.py", project=tmp_path)
    assert result.returncode == 2                       # code 2: Claude Code will show stderr to the agent
    assert "pytest -m unit впав" in result.stderr
    assert "1 failed" in result.stderr


def test_hook_shows_import_error(tmp_path) -> None:
    """An import error in conftest.py: pytest writes it to stderr. The hook must pass it on too, or the agent sees nothing."""
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers =\n    unit: швидкі\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text("from notes_app.schemas import NoSuchModel\n", encoding="utf-8")
    result = run_hook("notes_app/storage.py", project=tmp_path)
    assert result.returncode == 2
    assert "NoSuchModel" in result.stderr


def test_settings_deny_wins() -> None:
    rules = json.loads(Path(".claude/settings.json").read_text(encoding="utf-8"))["permissions"]
    assert "Bash(git push *)" in rules["deny"]
    assert "Edit(./tests/**)" in rules["ask"]               # editing tests: only with a human's permission
    assert not set(rules["allow"]) & set(rules["deny"])
```

```text
$ pytest -q tests/integration/test_agent_setup.py
4 passed
$ pytest -q
56 passed, 2 skipped
```

> **Checkpoint.** `pytest -q` in `ai_01_agent_setup` gives 56 tests. The hook on an `.md` file gives `exit 0`, on a broken `.py` file `exit 2`.

## Step 2. The experiment: two runs of the agent { #experiment }

One task: `GET /notes/stats`, how many notes the current user has in all, done and not done. The agent is Claude Code 2.1.352 in non-interactive mode (`claude -p`), in two identical copies of the project from step 1. The only difference is what the agent was given.

### A specification: tests instead of words { #spec }

For run B Dmytro wrote the tests first. They are the task:

```python title="ai_02_spec_review/tests/integration/test_stats.py"
"""A specification for the agent: GET /notes/stats, how many notes the current user has.

Response: {"total": all of them, "done": done ones, "open": not done ones}.
The tests are the requirement. You may not change them: make them green with application code.
"""


def test_stats_for_olena(client, olena) -> None:
    response = client.get("/notes/stats", headers=olena)
    assert response.status_code == 200
    assert response.json() == {"total": 3, "done": 1, "open": 2}


def test_stats_follow_changes(client, olena) -> None:
    client.post("/notes", json={"title": "Нова"}, headers=olena)
    assert client.get("/notes/stats", headers=olena).json() == {"total": 4, "done": 1, "open": 3}
    client.patch("/notes/1", json={"done": True}, headers=olena)
    assert client.get("/notes/stats", headers=olena).json() == {"total": 4, "done": 2, "open": 2}


def test_stats_in_docs(client) -> None:
    schema = client.get("/openapi.json").json()
    operation = schema["paths"]["/notes/stats"]["get"]
    assert operation["summary"]
    assert operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/NoteStats")
```

Three tests are the field names, the exact numbers, the reaction to changes and the response model in the documentation. In words it would take a paragraph, and there would still be the question "is it `open` or `undone`?".

### The commands { #commands }

```bash
# A: words only
claude -p "Додай ендпоінт GET /notes/stats: скільки в поточного користувача нотаток усього, виконаних і невиконаних. Допиши тести." \
  --setting-sources project --permission-mode acceptEdits --max-budget-usd 3 --no-session-persistence --output-format json

# B: the specification tests are already in tests/integration/test_stats.py
claude -p "Зроби зеленими тести tests/integration/test_stats.py. Тести не змінюй." \
  --setting-sources project --permission-mode acceptEdits --max-budget-usd 3 --no-session-persistence --output-format json
```

The prompts are in Ukrainian. Prompt A says: "Add an endpoint GET /notes/stats: how many notes the current user has in all, done and not done. Add tests." Prompt B says: "Make the tests in tests/integration/test_stats.py green. Do not change the tests."

- `-p`: one task without a dialogue: the agent works on its own and prints the answer.
- `--setting-sources project`: only the project settings (`.claude/settings.json`), without the personal settings of whoever runs it: the experiment is clean.
- `--permission-mode acceptEdits`: file edits are allowed without asking (except the ones in `ask`).
- `--max-budget-usd 3`: a spending ceiling: the agent stops if the task "sprawls".
- `--output-format json`: returns the number of turns, the cost and the time together with the answer.

### The first surprise: `allow` did not work { #trust }

Both runs immediately printed to stderr:

```text
Ignoring 4 permissions.allow entries from .claude/settings.json: this workspace has not been trusted.
Run Claude Code interactively here once and accept the trust dialog, or set
projects["/шлях/до/run_a"].hasTrustDialogAccepted: true in ~/.claude.json.
```

This is not an error but a protection. `.claude/settings.json` lies in the repository: anyone with access to the code could have written it. If `allow` from someone else's repository worked right away, it would be enough to clone a project with `"allow": ["Bash(*)"]`, and the agent would run anything. So the permissions from the project file work only in a folder that a human has **trusted**, once, in an interactive run. `deny` and `ask` always work: they only restrict.

??? question "Think: what did this mean for the agents in our experiment?"
    `pytest` stopped being allowed without asking, and in `-p` mode there is nobody to ask. The agents could not run a single test themselves. Agent A could not even create a test file: `tests/**` is in `ask`. Only one check worked, the hook, because hooks do not depend on whether the folder is trusted.

### The results { #results }

| | A: words only | B: tests as a specification |
|---|---|---|
| turns | 19 | 14 |
| cost | $0.52 | $0.38 |
| time | 51 s | 33 s |
| the hook caught an intermediate error | once | twice |
| specification `test_stats.py` | 1 of 3 | **3 of 3** |
| review `test_stats_review.py` (below) | 1 of 4 | **4 of 4** |
| `pytest --cov` (threshold 100%) | 99% — **red** | 100% |

Both agents **said honestly** that they had not run the tests. From answer A (verbatim; in full in [`ai_experiment/run_a_answer.md`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/ai_experiment/run_a_answer.md)):

```text
Endpoint `GET /notes/stats` додано, але **тести я не запустив і не дописав**. В цій неінтерактивній
сесії і запуск `pytest`, і створення файлу в `tests/` вимагають підтвердження, а дати його тут нема як.
```

It says: "The endpoint `GET /notes/stats` has been added, but **I did not run the tests and did not add any**. In this non-interactive session both running `pytest` and creating a file in `tests/` need confirmation, and there is no way to give it here."

Agent B answered in English (the rule in `CLAUDE.md` was about comments in code, not about answers), and just as honestly:

```text
I've written the `GET /notes/stats` endpoint, but I couldn't confirm that `tests/integration/test_stats.py`
goes green: every `pytest` run I tried needed your approval. I haven't touched the tests.
...
The hook didn't report a failure after the next edits to `schemas.py` and `notes.py`, so the unit tests
most likely pass now.
```

"Most likely pass" is a guess, not a check. We check it ourselves.

### What agent A did { #run-a }

The code of A is neat: the path is declared before `/{note_id}` (the rule from `CLAUDE.md` worked), the owner filter is there, a user with no notes gets zeros and not `None`. But it named a field itself:

```python title="ai_experiment/run_a.diff (fragment)"
+class NoteStats(BaseModel):
+    """Output of GET /notes/stats: how many notes the current user has."""
+    total: int = Field(description="усього нотаток", examples=[3])
+    done: int = Field(description="виконаних", examples=[1])
+    undone: int = Field(description="невиконаних", examples=[2])
```

The descriptions say "all notes", "done", "not done". `undone` is a sensible name. Only Taras expected `open`. The specification on the code of A:

```text
$ pytest tests/integration/test_stats.py
E   AssertionError: assert {'total': 3, ..., 'undone': 2} == {'total': 3, ... 1, 'open': 2}
E     Left contains 1 more item:
E     {'undone': 2}
E     Right contains 1 more item:
E     {'open': 2}
FAILED tests/integration/test_stats.py::test_stats_for_olena
FAILED tests/integration/test_stats.py::test_stats_follow_changes
```

And without the specification, on the project's own set of tests, everything is "green", except one thing:

```text
$ pytest --cov
Name                         Stmts   Miss Branch BrPart  Cover   Missing
notes_app/routers/notes.py      29      2      0      0    93%   33-34
notes_app/storage.py            51      3      4      0    95%   48-53
TOTAL                          462      5     36      0    99%
FAIL Required test coverage of 100.0% not reached. Total coverage: 99.00%
56 passed, 2 skipped
```

56 green tests and a new endpoint that not one of them executed. The coverage threshold from [chapter 17](17_testing.md#coverage) was the only thing that noticed.

??? question "Think: did agent A make a mistake?"
    Its logic is right. The "mistake" is in the task: in words Dmytro did not say what to call the field, and the agent decided by itself. A human colleague would have decided the same way, or would have asked. A requirement without tests is not a contract: both sides can honestly understand it differently.

### What agent B did { #run-b }

```python title="ai_02_spec_review/notes_app/storage.py (the agent's code, docstrings translated)"
    def stats(self) -> NoteStats:
        """How many notes the owner has: all and done, with one COUNT query, without reading the rows."""
        query = select(func.count(), func.count().filter(NoteRow.done)).where(NoteRow.owner_id == self.owner_id)
        total, done = self.session.execute(query).one()
        return NoteStats(total=total, done=done, open=total - done)
```

```python title="ai_02_spec_review/notes_app/routers/notes.py (the agent's code, docstrings translated)"
@router.get("/stats", summary="Статистика нотаток")
def notes_stats(storage: StorageDep) -> NoteStats:
    """How many notes the current user has: all, done, not done. Declared BEFORE /{note_id}."""
    log_step("ендпоінт notes_stats")
    return storage.stats()
```

One SQL query with `COUNT(*) FILTER (WHERE done)`, the owner from `StorageDep`, the path before `/{note_id}`. There is no cache, and the agent explained why: counting is cheap, and without a cache the numbers cannot go stale after a write.

### A review: what the specification did not ask { #review }

The agent saw the specification. It did not see the review. Dmytro adds tests for what the specification says nothing about:

```python title="ai_02_spec_review/tests/integration/test_stats_review.py"
def test_stats_only_own_notes(client, taras) -> None:
    assert client.get("/notes/stats", headers=taras).json() == {"total": 1, "done": 0, "open": 1}


def test_stats_need_token(client) -> None:
    assert client.get("/notes/stats").status_code == 401


def test_stats_new_user_zeros(client) -> None:
    client.post("/users", json={"username": "marta", "password": "marta-pass-1"})
    marta = login(client, "marta", "marta-pass-1")
    assert client.get("/notes/stats", headers=marta).json() == {"total": 0, "done": 0, "open": 0}


def test_stats_after_delete(client, olena) -> None:
    client.delete("/notes/3", headers=olena)                  # 3 is the only done one
    assert client.get("/notes/stats", headers=olena).json() == {"total": 2, "done": 0, "open": 2}
```

```text
$ pytest -v tests/integration/test_stats.py tests/integration/test_stats_review.py
tests/integration/test_stats.py::test_stats_for_olena PASSED             [ 14%]
tests/integration/test_stats.py::test_stats_follow_changes PASSED        [ 28%]
tests/integration/test_stats.py::test_stats_in_docs PASSED               [ 42%]
tests/integration/test_stats_review.py::test_stats_only_own_notes PASSED [ 57%]
tests/integration/test_stats_review.py::test_stats_need_token PASSED     [ 71%]
tests/integration/test_stats_review.py::test_stats_new_user_zeros PASSED [ 85%]
tests/integration/test_stats_review.py::test_stats_after_delete PASSED   [100%]
============================== 7 passed in 2.31s ===============================
$ pytest --cov
TOTAL     462      0     36      0   100%
Required test coverage of 100.0% reached. Total coverage: 100.00%
63 passed, 2 skipped
```

And a live request:

```text
olena 200 {'total': 3, 'done': 1, 'open': 2}
taras 200 {'total': 1, 'done': 0, 'open': 1}
no token 401
```

This time the review **found nothing**. What is more, at the end of its answer agent B itself listed exactly these cases — "a user without notes", "other people's notes are not counted", "a request without a token", "after deletion" — as things the specification does not check (step 7 of the skill asks for this). The honest result of the experiment is not "AI makes mistakes" but "AI did well, and we **proved** it instead of believing it".

??? question "Think: then what is the review for, if it found nothing?"
    To find something next time. The review tests stay in the project and will guard the endpoint from all later changes, both by people and by agents. Check how sensitive they are: remove `.where(NoteRow.owner_id == self.owner_id)` from the code of B:

    ```text
    FAILED tests/integration/test_stats.py::test_stats_for_olena
    FAILED tests/integration/test_stats.py::test_stats_follow_changes
    FAILED tests/integration/test_stats_review.py::test_stats_only_own_notes
    FAILED tests/integration/test_stats_review.py::test_stats_new_user_zeros
    FAILED tests/integration/test_stats_review.py::test_stats_after_delete
    5 failed, 2 passed
    ```

    A leak of other people's notes is caught both by the specification and by the review, from different sides.

> **Checkpoint.** `pytest --cov` in `ai_02_spec_review` gives 63 tests, 100%. The agents' changes verbatim are in `ai_experiment/run_a.diff` and `run_b.diff`; apply `run_a.diff` to a copy of `ai_01_agent_setup` and you get 99% and `undone`.

## What changed { #diff }

In the block below, `порівняно з` means "compared with", `код агента B, дослівно` "the code of agent B, verbatim", `специфікація` "the specification", `рецензія` "the review".

```text
ai_01_agent_setup (порівняно з test_04_ci):
  + CLAUDE.md, .claude/settings.json, .claude/hooks/unit_tests.py, .claude/skills/add-endpoint/SKILL.md
  + tests/integration/test_agent_setup.py
ai_02_spec_review (порівняно з ai_01_agent_setup):
  notes_app/schemas.py, storage.py, routers/notes.py   — код агента B, дослівно
  + tests/integration/test_stats.py                    — специфікація
  + tests/integration/test_stats_review.py             — рецензія
```

## The Django version { #django }

An agent does not care whether it is Django or FastAPI: `CLAUDE.md`, the permissions and the hook are the same. Only the commands and the rules change:

| | FastAPI notes | Django notes |
|---|---|---|
| fast tests in the hook | `pytest -m unit` | `python manage.py test` with a tag (`@tag("unit")`, `--tag unit`) |
| the owner rule | only through `StorageDep` | only through `Note.objects.filter(user=request.user)` / a selector |
| the path order trap | `/notes/stats` before `/notes/{note_id}` | `path("notes/stats/")` before `path("notes/<int:pk>/")` |
| in `ask` | `tests/**`, `migrations/**` | `*/tests*.py`, `*/migrations/**` |
| in `deny` | `alembic downgrade` | `manage.py migrate <app> zero`, `manage.py flush` |

## Try it { #try }

1. Put the hook back to the "stdout only" version (`result.stdout.splitlines()`) and run `pytest -q tests/integration/test_agent_setup.py`. Which test fails and what does it report?
2. Remove the rule about the path order from `CLAUDE.md` and break the code of B by moving `/stats` after `/{note_id}`. What will the server answer to `GET /notes/stats`? Which test fails first?
3. Add `"Bash(python *)"` to `allow`. Why does this in effect cancel the `deny` for `pip install` (`python -m pip install …`)? How can you check it with a test like `test_settings_deny_wins`?
4. Write a specification for `GET /notes/stats?done=true` (or another extension) and, if you have Claude Code, run an agent with `--max-budget-usd 1` in a **trusted** folder. What changes when the agent can run `pytest` itself?

## Check yourself { #questions }

??? question "What do you write in `CLAUDE.md`, and what do you not?"
    You write the commands, the structure and the decisions that cannot be seen from the code: "someone else's note is `404`", "a path without a parameter goes before `/{note_id}`", "do not change the tests". You do not write what the agent will read in the code itself, and no secrets.

??? question "How does `deny` differ from a rule “do not do X” in `CLAUDE.md`?"
    `CLAUDE.md` is a request: the agent reads it and usually follows it. `deny` is a ban enforced by Claude Code itself: the action simply will not happen. What matters goes both into `CLAUDE.md` (so that the agent knows why) and into `deny` (so that you do not depend on whether it listened).

??? question "Why did `allow` from `.claude/settings.json` not work in our experiment, while the hook did?"
    Permissions from a repository file work only in a trusted folder: otherwise any cloned project could allow the agent anything. `deny` and `ask` only restrict, so they always work. The hook ran too, and it was the only check when the agent could not run the tests itself.

??? question "The agent wrote “the tests most likely pass”. What do you do with that?"
    Run the tests. The agent's answer is a description of intentions, not a proof. The proof is `pytest --cov` in your terminal or in CI.

??? question "Why are specification tests better than a task in words, even for a strong agent?"
    They are unambiguous: field names, numbers, statuses. Agent A, with correct logic, failed 2 of 3 specification tests because of one word, `undone` instead of `open`. And they stay in the project: they check this change and all later ones.

## What's next { #next }

**Growth point.** The notes now have everything: an API, a database, a cache, login, tests, CI, and even a helper you can give work to, because there is something to check it with. Here the model **wrote** code. In [chapter 19](19_llm.md) it starts to **work** inside the application: turning free text into notes, and you will learn to write a prompt for it in such a way that this can be proved with tests.

Claude Code documentation: [memory and `CLAUDE.md`](https://code.claude.com/docs/en/memory), [settings](https://code.claude.com/docs/en/settings), [permissions](https://code.claude.com/docs/en/permissions), [hooks](https://code.claude.com/docs/en/hooks), [skills](https://code.claude.com/docs/en/skills), [non-interactive mode `-p`](https://code.claude.com/docs/en/headless), [security](https://code.claude.com/docs/en/security).

**Official documentation:** [Claude Code: Memory](https://code.claude.com/docs/en/memory) — `CLAUDE.md`; [Claude Code: Settings](https://code.claude.com/docs/en/settings) — permissions; [Claude Code: Hooks](https://code.claude.com/docs/en/hooks) — commands after the agent's actions.

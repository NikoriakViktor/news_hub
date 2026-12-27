---
title: "Claude Code Guide: CLAUDE.md, Permissions, Hooks, MCP"
description: "How to use Claude Code in your project: installation, setting a task, CLAUDE.md, permissions, hooks in Python, skills, MCP, CI runs and reviewing AI code."
---

# Claude Code Guide: CLAUDE.md, Permissions, Hooks, MCP

**In short.** Claude Code is an AI agent that reads and changes project files and runs commands. Write the project rules into `CLAUDE.md`, forbid dangerous actions in the permissions, and make mandatory checks with hooks: they always run. Check the result with tests, not with the agent's words.

> **What you will take away from this chapter.** You will see how to work with an AI development agent the way you work with a new colleague: give them a note with the project rules (`CLAUDE.md`), issue a pass only for the doors they need (permissions), put in turnstiles that always work (hooks), and check their work with tests. We start with the simplest thing, installing the agent and giving it a task, then rules, permissions, hooks (with the first code: a hook is an ordinary Python program), your own commands and subagents, external tools through MCP, running it in scripts and CI. At the end, how to review code that an agent wrote. Code: [`examples/integrations/claude_hooks/`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/claude_hooks/protect_paths.py), versions: Python 3.13, pytest 9.2.

This chapter is about a **developer's** tool, not about the application: no other chapter relies on it, and you can read it at any time. That is why it is the last one in the part.

The tool changes every month. All the facts here were checked against the [Claude Code documentation](https://code.claude.com/docs/en/overview) as of November 2026. If something does not work, the source of truth is `claude --help` and the documentation. Short tables are in the [Claude Code reference](../reference/claude_code.md).

## Story: Dmytro's new colleague { #story }

Dmytro writes the backend of News Hub, a news aggregator on FastAPI. Today he has a new helper: an **AI development agent** (here, Claude Code). An agent is a program that takes a task from you in words and carries it out by itself, step by step: it reads files, edits code, runs commands (`pytest`, `git`, `alembic`), looks at the result and decides what to do next. Each such action is a call to a **tool**: `Read` reads a file, `Edit` and `Write` change files, `Bash` runs a command in the terminal.

The easiest way to think of the agent is as a **new intern colleague**. They are fast and know a lot, but they know nothing about *this* project, and on the first day they may break something important by accident. What does a sensible team do with a new colleague?

| A new colleague in the office | The agent in the project | Section |
|---|---|---|
| a note "how we do things here": commands, rules | `CLAUDE.md`, rules | [below](#claude-md) |
| a pass: which rooms you may enter and which not | permissions | [below](#permissions) |
| a safe that cannot be opened even with a pass | sandbox | [below](#sandbox) |
| a turnstile that works by itself, whoever goes through | hooks | [below](#hooks) |
| an instruction "how we add a new source" | skill | [below](#skills) |
| access to other systems: a database, a task tracker | MCP | [below](#mcp) |
| a review of their work before merging | tests and a diff review | [below](#review) |

??? question "Think: Dmytro wrote to the agent "never read `.env`". Can he be sure it will not read it?"
    No. A request is **context**: the agent usually obeys, but that is not a guarantee. In the same way, a note to an intern does not lock a door. For "it will not read it" to become true you need a mechanism that checks every action: a ban in `permissions.deny` and a sandbox. The difference between "the agent knows the rule" and "the agent cannot break it" is the main idea of this chapter.

## The problem { #problem }

An AI development agent does not only write text: it reads files, edits code, runs `pytest`, `git`, `alembic` and decides by itself what to do next. So the question is no longer "will it write good code" but others:

- how does the agent learn project rules that are not visible from the code;
- what will it **not be able** to do, whatever it decides (read `.env`, make a `git push`, roll back a migration);
- what will happen **always** after its edit (tests), not "if it does not forget";
- how to check the result if all tests are green.

[Step 6](../tutorials/06_ai_dev_tools/index.md) answers this for News Hub and runs the experiment "one task, two requests". This page is about the mechanisms: where the files are, how the rules are read, which hook events exist and which of this is really a security boundary.

## The mental model { #mental-model }

The agent works in a **loop**: read → decided → called a tool → read the result → decided again. Every mechanism of this chapter fits into its own place in the loop. Follow one action: the agent decided to edit a migration:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1. session start"]
        direction LR
        a1["CLAUDE.md, rules,<br>auto memory"] --> a2["agent's<br>context"]
    end
    subgraph S2["2. the agent chose an action"]
        direction LR
        b1["Edit migrations/versions/0003.py"] --> b2{"permissions<br>deny → ask → allow"}
        b2 -- deny --> b3["refusal"]
    end
    subgraph S3["3. PreToolUse hook"]
        direction LR
        c1["protect_paths.py<br>event JSON on stdin"] --> c2{"exit code"}
        c2 -- "2" --> c3["call blocked,<br>stderr goes to the agent"]
    end
    subgraph S4["4. tool and PostToolUse"]
        direction LR
        d1["file edit"] --> d2["unit_tests.py:<br>pytest -m unit"] --> d3["failed → code 2 →<br>agent fixes it"]
    end
    S1 --> S2
    b2 -- "allow / ask: yes" --> S3
    c2 -- "0" --> S4

    class a1,b1,c1,d1 step
    class a2,d2 success
    class b2,c2 decision
    class b3,c3 error
    class d3 warning
```

1. **Session start.** The agent reads `CLAUDE.md` and its own notes: this is its "note".
2. **An action is chosen.** Before running `Edit`, Claude Code checks it against the permission rules. If it is forbidden, the action will not happen.
3. **A hook before the action.** If allowed, your "turnstile" program runs. It can stop the call.
4. **The action and a hook after it.** The file is changed, and right away, for example, the tests run. If they fail, the agent sees the error and fixes it.

| Mechanism | Where it lives | What it gives | Guarantee |
|---|---|---|---|
| `CLAUDE.md`, rules | Markdown in the repository | context: commands, rules | no: the agent usually obeys |
| skill | `.claude/skills/<назва>/SKILL.md` | a way of working with one command `/назва` | no: this is also context |
| permissions | `settings.json` | what tools are allowed to do | yes, for the agent's tools |
| hook | `settings.json` + a script | a command that runs on an event | yes, always runs |
| sandbox | `settings.json` | OS-level limits on files and network for Bash | yes |
| MCP | `.mcp.json`, `~/.claude.json` | new tools: a database, a task tracker, Sentry | no: it extends what the agent can do |

In the table, `<назва>` is the name.

??? question "Think: which rows of the table are a "note", and which are a "lock"?"
    The "note" is `CLAUDE.md`, rules and skills: they only get into the agent's context, and it decides how to use them. The "lock" is permissions, hooks and sandbox: they are enforced by Claude Code itself or by the operating system, and the agent cannot "forget" them. MCP is neither: it does not restrict but **adds** abilities, so it calls for care.

## Installing and running { #install }

Let's start with the simplest thing: install the agent and run it.

```bash
curl -fsSL https://claude.ai/install.sh | bash      # macOS, Linux, WSL — recommended
irm https://claude.ai/install.ps1 | iex             # Windows PowerShell
claude --version
claude doctor                                       # diagnostics of the installation and settings
```

Other ways: `brew install --cask claude-code`, `winget install Anthropic.ClaudeCode`, `npm install -g @anthropic-ai/claude-code` (Node.js 22+, without `sudo`). Run it **from the project root**: from there the agent sees the code and `CLAUDE.md`.

| Command | What it does |
|---|---|
| `claude` / `claude "запит"` | an interactive session |
| `claude -p "запит"` | one request without an interface, the answer goes to stdout: scripts, CI |
| `claude -c` / `claude -r` | continue the last conversation / choose from a list |
| `claude -w назва` | a session in a separate git worktree: two tasks do not get in each other's way |
| `claude --bg "запит"`, `claude agents` | a background session; a list of background sessions |
| `claude mcp …` | MCP servers ([below](#mcp)) |

In these commands `запит` means "request" and `назва` means "name". Two terms from the table. **stdout** is a program's standard output, what it prints to the terminal; it can be redirected to a file or another program. A **git worktree** is one more working copy of the same repository in another folder, with its own branch: two agents can work in parallel without editing the same files.

| Flag | What it is for |
|---|---|
| `--model <аліас або назва>` | the model (an alias or a name); names change, see [Model configuration](https://code.claude.com/docs/en/model-config) |
| `--effort high` | effort level: `low`, `medium`, `high`, `xhigh`, `max` |
| `--permission-mode plan` | permission mode ([below](#modes)) |
| `--allowedTools "Bash(pytest *)"`, `--disallowedTools …` | allow / forbid tools for this session |
| `--add-dir ../shared` | access to one more folder |
| `--append-system-prompt "…"` | add an instruction to the system prompt |
| `--output-format json`, `--json-schema '{…}'`, `--max-budget-usd 2` | only with `-p`: a JSON result, an answer following a schema, a spending limit |

## How to give a task { #task }

The agent knows only what is in the repository and in the request. Dmytro wants a new news source. Compare two requests:

```text
✗ «Додай джерело новин Українська правда».
✓ «Додай джерело "Українська правда" (RSS). Специфікація — tests/unit/test_pravda.py,
   зразок стрічки — tests/fixtures/pravda_rss.xml. Зроби, щоб проходили pytest і
   mypy --strict news_hub, тести не змінюй. Наприкінці перелічи рішення, які ухвалив сам.»
```

In English, the weak request is "Add the news source Ukrainska Pravda." The strong one is: "Add the source "Ukrainska Pravda" (RSS). The specification is tests/unit/test_pravda.py, the sample feed is tests/fixtures/pravda_rss.xml. Make pytest and mypy --strict news_hub pass, do not change the tests. At the end, list the decisions you made yourself."

??? question "Think: why is the second request better if both ask for the same thing?"
    The second one has a **checkable criterion of being done**: tests that must pass, and the `mypy` command that must give zero errors. The agent can check by itself whether it has finished, and you can check it. In the first, "done" means "it seems done to the agent". Besides, the second request forbids touching the tests (otherwise they can be "fixed" to fit the code) and asks to name the implicit decisions: what the agent decided by itself because the request was silent.

The strongest part of the request is exactly the **checkable criterion of being done**: a test that must pass, a command that must give zero errors. How these two requests on the same project ended is in the [experiment of step 6](../tutorials/06_ai_dev_tools/two_prompts.md).

| Technique | Why |
|---|---|
| a plan first: `--permission-mode plan` or "do not write code, only a plan" | see the approach before 10 files are changed |
| limit the space: "only `news_hub/rss.py` and `models.py`" | a smaller diff is easier to review |
| paste the whole error (traceback) | the agent sees the same as you |
| "list the decisions you made yourself" | implicit decisions become visible for the review |
| a big task in parts | you check each part with tests before the next one |

## `CLAUDE.md` and rules { #claude-md }

Now the note for the colleague. A request lives for one conversation, but project rules are needed in each. `CLAUDE.md` is Markdown that the agent receives at the start of **every** session: the commands for running tests, the folder structure, agreements that are not visible from the code. What to write in it for News Hub, and why an outdated file is worse than none, is in [step 6](../tutorials/06_ai_dev_tools/ai_ready_project.md#claude-md). Here is how the files are found and combined.

| File | For whom |
|---|---|
| `/etc/claude-code/CLAUDE.md` (Linux, WSL), `/Library/Application Support/ClaudeCode/CLAUDE.md` (macOS), `C:\Program Files\ClaudeCode\CLAUDE.md` (Windows) | the organization; put there by an administrator |
| `~/.claude/CLAUDE.md` | you, all projects |
| `./CLAUDE.md` or `./.claude/CLAUDE.md` | the team; in git |
| `./CLAUDE.local.md` | you, this project; add it to `.gitignore` |

- **Files are added together, they do not override each other.** `CLAUDE.md` and `CLAUDE.local.md` are read from the current folder and **all parent** folders at startup. Files in subfolders are loaded when the agent reads or edits a file in that subfolder.
- **`AGENTS.md`** (a common format of several AI tools) is read by Claude Code instead of `CLAUDE.md` only if there is no `CLAUDE.md` anywhere on the path (since version 2.1.277). To have one file for all tools, the documentation advises a line `@AGENTS.md` at the top of `CLAUDE.md`.
- **Imports.** `@README.md` or `@docs/deploy.md` in the text includes a file; nesting goes up to four levels; a relative path is counted from the importing file. In backticks (`` `@README.md` ``) and in code blocks it is just text.
- **Rules for a part of the files** are in `.claude/rules/*.md` with a `paths:` field. Such a file gets into the context only when the agent reads or edits a file matching the pattern. Without `paths` it is loaded at startup, like `CLAUDE.md`.

The block between `---` at the top of the file is the **frontmatter**: service fields in YAML format, followed by the ordinary text of the rules.

```markdown title=".claude/rules/api.md"
---
paths:
  - "news_hub/api.py"
  - "tests/integration/**"
---
- Кожен новий ендпоінт — тест у tests/integration/ і рядок у README.
- Помилки — HTTPException з українським detail, не голий 500.
```

The two rules say: "Every new endpoint gets a test in tests/integration/ and a line in the README." and "Errors are HTTPException with a Ukrainian detail, not a bare 500."

??? question "Think: why put the API rules in a separate file with `paths` instead of adding them to `CLAUDE.md`?"
    The agent's context is not unlimited, and everything that gets into it competes for attention. A rule about endpoints is needed only when the agent works with `api.py` or the integration tests. With `paths` it appears exactly then and does not get in the way the rest of the time. Besides, a short `CLAUDE.md` is easier to keep up to date.

- **Size.** The documentation advises up to 200 lines per file. The concrete ("`pytest -m unit` after every change") is useful, the general ("write quality code") is not.
- **`/init`** in a session creates a draft `CLAUDE.md` from the project code (build commands, tests, agreements), and if the file already exists, it proposes improvements. The draft needs rereading: rules that are not visible from the code will not be in it. **`/memory`** shows what exactly is loaded.

### Auto memory { #auto-memory }

Besides `CLAUDE.md`, which you write, the agent keeps its own notes: your corrections, preferences, commands it has found. Like an intern's notebook: useful to them, but colleagues do not look into it.

| | `CLAUDE.md` | auto memory |
|---|---|---|
| who writes | you (and the team through git) | the agent |
| where | in the repository | `~/.claude/projects/<проєкт>/memory/`, index `MEMORY.md` |
| what is loaded | the whole file | the first 200 lines or 25 KB of the index |
| visible to the team | yes | no |

To turn it off: the switch in `/memory`, `"autoMemoryEnabled": false` in the settings or the variable `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`. The notes are not a place for team rules: a colleague will not see them. What everyone must know goes into `CLAUDE.md`.

## Settings and permissions { #permissions }

A note does not lock a door. A pass does. **Permissions** are rules that Claude Code checks **before every** tool call: allow (`allow`), ask you (`ask`) or refuse (`deny`). The agent cannot get around them: it is not the one doing the checking.

Settings are JSON. If the same key is set on several levels, the higher one applies:

1. **managed**: the organization's policy; cannot be overridden;
2. **command line**: `--settings`, `--permission-mode`, `--allowedTools`…;
3. **`.claude/settings.local.json`**: you, this project (not in git);
4. **`.claude/settings.json`**: the project, in git;
5. **`~/.claude/settings.json`**: you, all projects.

Lists (`permissions.allow`, `deny`) are not replaced but **merged** from all levels.

### Rule syntax { #rule-syntax }

A rule is the tool's name and, in parentheses, what exactly it does: a command for `Bash`, a path for `Read` or `Edit`. `*` means "anything", `**` in a path means "any depth of folders".

| Rule | What it covers |
|---|---|
| `Bash(pytest *)` | `pytest` with any arguments; the space before `*` matters |
| `Bash(git push *)` | any `git push` |
| `Read(./.env)` | the `.env` file relative to the current folder (`./шлях` and `шлях` are the same) |
| `Edit(/migrations/**)` | `/` at the start means from the folder the settings file belongs to (for project ones, the project root), **not** from the disk root |
| `Read(//etc/**)` | `//` is an absolute path from the filesystem root |
| `Read(~/.aws/**)` | from the home folder |
| `WebFetch` | the whole tool |

In the table, `шлях` means "path".

??? question "Think: `allow` has `Bash(git *)` and `deny` has `Bash(git push *)`. The agent wants to run `git push origin main`. What happens?"
    Refusal. The command matches both rules, but the order of checking is `deny` → `ask` → `allow`, and the first match decides. `deny` is checked first. A broad permission does not open a narrow ban, and that is how a pass should work: "all the rooms on the floor except the server room".

- **The order of checking is `deny` → `ask` → `allow`, and the first match decides.** A broad `Bash(git *)` in `allow` will not open `git push` if it is in `deny`.
- **A compound command is split into parts** (`&&`, `||`, `;`, `|`, `&`, a line break), and **each** must be allowed. `Bash(pytest *)` will not allow `pytest && rm -rf .`.
- **Trusting a folder.** `allow` from the project's `.claude/settings.json` works only after you have accepted the trust dialog at the first interactive run. `deny` and `ask` work at once: they only narrow. `claude -p` does not show the dialog: in an untrusted folder `allow` from the file is not applied, and a warning appears in stderr. Step 6 ran into this: [the finding](../tutorials/06_ai_dev_tools/ai_ready_project.md#trust).

??? question "Think: why does `allow` from the project file wait for trust, while `deny` does not?"
    The `.claude/settings.json` file comes with the repository, possibly a stranger's. If its `allow` worked at once, anyone could put "allow everything" in a repository and get an agent without prompts on your machine. `deny` and `ask` only **narrow** the abilities, so there is no danger in them, and they work at once.

!!! warning "What runs without trust"
    According to the documentation, in `-p` mode the project's hooks, its `env` and the servers from `.mcp.json` are started **without a prompt**, even in an untrusted folder. So `claude -p` in a freshly cloned stranger's repository is running somebody else's code. First look through `.claude/` and `.mcp.json`, the way you look through `setup.py`.

### Modes { #modes }

The permission mode is the general behavior for everything the rules do not cover: ask, execute or refuse.

| `--permission-mode` | Behavior |
|---|---|
| `default` (Manual in the interface) | asks before the first use of each tool |
| `acceptEdits` | file edits and simple file commands (`mkdir`, `mv`, `cp`) in working folders without a prompt |
| `plan` | only reads and makes a plan; does not change files |
| `auto` | executes by itself; a separate classifier checks actions before execution |
| `dontAsk` | rejects everything that would need a prompt; only what the rules allow works |
| `bypassPermissions` | no prompts: only in a disposable container without secrets |

### Sandbox { #sandbox }

??? question "Think: `deny` has `Read(./.env)`, and `allow` has `Bash(python *)`. Can the agent find out the content of `.env`?"
    Yes: `python -c "print(open('.env').read())"`. The rule `Read(./.env)` concerns the **tool** `Read`, but a Python script opens the file itself, past the agent's tools. A pass does not help if the room you were let into has a door to the safe without a lock. You need a lock on the safe itself: a sandbox.

Permissions concern the agent's tools. But `Bash(python *)` runs arbitrary code, and the rule `Read(./.env)` will not stop a script from opening `.env` by itself. A **sandbox** restricts Bash commands at the OS level: which files they see and which domains they go to. It works on macOS, Linux and WSL2 (not in "native" Windows or WSL1), is turned on with the `/sandbox` command and is off by default.

```json title=".claude/settings.json (fragment)"
{
  "sandbox": {
    "enabled": true,
    "filesystem": {"allowWrite": ["/tmp/build"], "denyRead": ["~/.aws", "./.env"]},
    "network": {"allowedDomains": ["github.com", "pypi.org", "files.pythonhosted.org"]}
  }
}
```

## Hooks { #hooks }

Permissions say what the agent **may** do. But Dmytro also wants certain things to happen **always**: tests after every edit; a check before every edit of a migration. Asking for it in `CLAUDE.md` means "if it does not forget".

A **hook** is an action that Claude Code performs by itself on an event; the agent cannot "forget" it. Like a turnstile: it works on everyone who goes through and asks nobody. Types: `command` (a shell command), `http`, `mcp_tool`, `prompt`, `agent` (experimental). We are interested in `command`: an ordinary program.

### First, plain Python { #plain-python }

How does Claude Code talk to a hook program? Through three channels that every process has:

- **stdin**, the standard input: Claude Code writes there JSON with a description of the event ("the agent wants to run `Edit` on such and such a file");
- **stderr**, the standard error stream: the hook writes an explanation there;
- the **exit code**: an integer that a program returns when it ends: `sys.exit(2)` or `return 2` from `main()`. By convention `0` means "all is well", anything else that something is wrong.

No agent is needed for checking: we do the same thing Claude Code does with an ordinary `subprocess`: start the hook, write an event to stdin, read the exit code and stderr.

```python title="examples/integrations/claude_hooks/try_hook.py"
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
    ...
```

The last label means "broken input (not JSON)".

??? question "Think: which of the five events will the hook let through (code `0`), and which will it stop? Especially `docs/migrations/versions.md` and the broken input."
    ```text
    Edit news_hub/api.py                             код виходу 0
    Edit migrations/versions/0003_subscriptions.py   код виходу 2
                                                     stderr: migrations/versions/0003_subscriptions.py: застосовану міграцію не змінюють — створи нову: alembic revision --autogenerate
    Edit docs/migrations/versions.md                 код виходу 0
    Edit .env                                        код виходу 2
                                                     stderr: .env: секрети не редагуються агентом; приклад змінних — у .env.example
    зіпсований вхід (не JSON)                        код виходу 1
                                                     stderr: protect_paths: на stdin не JSON
    ```

    The messages are in Ukrainian: `код виходу` is "exit code"; the first one says "an applied migration is not changed, create a new one", the second "secrets are not edited by the agent; an example of the variables is in .env.example", the third "stdin is not JSON".

    - The migration and `.env` are stopped with code `2`, and stderr explains **what to do instead**.
    - `docs/migrations/versions.md` is let through: it is a document, not a migration. The hook checks the path segments `migrations/versions/`, not the substring "migrations/versions" anywhere.
    - The broken input gives code `1`, not `2`. More about this below.

This is the whole "mechanism" of a hook: a program, stdin, stderr, an exit code. What is left is to learn on which events Claude Code starts it and what it does with the exit code.

??? question "Think: what hurts if there is no such check at all and the rule is only in `CLAUDE.md`?"
    The agent "usually" follows it. But one day, fixing an error in the database schema, it will decide that the shortest way is to patch an already applied migration. Databases where the old version has been run will diverge from the code, and you will notice it in production. A hook stops such an edit every time, not "usually".

### Events and exit codes { #hook-events }

| Event | When | What for |
|---|---|---|
| `PreToolUse` | before a tool; **can block** | forbid editing applied migrations |
| `PostToolUse` | after a tool | tests or a linter after every edit |
| `PermissionRequest` | when the agent would have to ask for permission | an automatic decision by your own rules |
| `UserPromptSubmit` | you sent a request | add context, reject the request |
| `Stop`, `SubagentStop` | the agent / a subagent finished answering | a final check |
| `SessionStart`, `SessionEnd`, `PreCompact` | session start, end, compressing the conversation | preparing the environment, a log |

There are 34 events in all, the full list is in the [Hooks reference](https://code.claude.com/docs/en/hooks). A hook of type `command` receives JSON on stdin: the common fields `session_id`, `cwd`, `hook_event_name`, and for tool events `tool_name` and `tool_input` (for files, `tool_input.file_path`). The path to the project is in the `$CLAUDE_PROJECT_DIR` variable.

| Exit code | `PreToolUse` | `PostToolUse` |
|---|---|---|
| `0` | continue | continue |
| `2` | **block the call**; stderr is the reason for the agent | the tool has already run; stderr goes to the agent as an error to be fixed |
| other | a non-critical hook error; we continue | the same |

??? question "Think: why does `protect_paths.py` return `1`, not `2`, on broken input? Isn't it safer to block?"
    Broken input means that the **hook itself** broke (or the event format changed), not that the agent is doing something bad. With code `2` such a hook would block **every** edit of every file, and work would stop because of a bug in the turnstile. Code `1` is a "non-critical hook error": the call continues and the error shows in the log. A hook is for quality and against accidents; the security boundary is permissions and sandbox, so "close everything just in case" has no place here.

The `PostToolUse` hook of step 6 runs `pytest -m unit` after every edit of a `.py` file: [walkthrough](../tutorials/06_ai_dev_tools/ai_ready_project.md#hook). Here is the other side: a `PreToolUse` that **does not let** an edit through.

### Example: `PreToolUse` against editing migrations { #pre-tool-use }

An applied Alembic migration is not edited, a new one is written: otherwise databases where the old version has already run will diverge from the code. The rule can be written in `CLAUDE.md`, but a hook will always fire. [`claude_hooks/protect_paths.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/claude_hooks/protect_paths.py):

```python title="examples/integrations/claude_hooks/protect_paths.py (fragment)"
PROTECTED_DIRS = ("migrations/versions",)            # an applied migration is not edited, a new one is written
PROTECTED_NAMES = (".env",)


def reason(event: dict[str, object]) -> str | None:
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    raw = str(tool_input.get("file_path", "")).replace("\\", "/")
    cwd = str(event.get("cwd", "")).replace("\\", "/").rstrip("/")
    path = PurePosixPath(raw[len(cwd) + 1:] if cwd and raw.startswith(cwd + "/") else raw)
    if ".." in path.parts:
        return f"{raw}: шлях з '..' — працюй лише з файлами проєкту"
    if path.name in PROTECTED_NAMES or (path.name.startswith(".env.") and path.name != ".env.example"):
        return f"{raw}: секрети не редагуються агентом; приклад змінних — у .env.example"
    ...


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except json.JSONDecodeError:
        print("protect_paths: на stdin не JSON", file=sys.stderr)
        return 1                                     # not 2: a broken hook must not block everything
    if (why := reason(event)) is not None:
        print(why, file=sys.stderr)
        return 2
    return 0
```

Let's go through it step by step:

1. `reason` takes the file path from the event and makes it relative to `cwd` (the project folder). `replace("\\", "/")` is there so that Windows paths are checked the same way.
2. `..` in the path means leaving the project: refusal.
3. `.env` and `.env.something` (except `.env.example`) are secrets: refusal.
4. A path inside `migrations/versions/` is an applied migration: refusal (`...` in the fragment; the full code is at the link).
5. `main` returns `2` with an explanation in stderr if there is a reason, and `0` if there is none.

For Claude Code to run this hook, it is connected in the settings. `matcher` says for which tools (here `Edit` or `Write`):

```json title=".claude/settings.json (fragment)"
"hooks": {
  "PreToolUse": [
    {"matcher": "Edit|Write",
     "hooks": [{"type": "command", "command": "python \"$CLAUDE_PROJECT_DIR/.claude/hooks/protect_paths.py\""}]}
  ]
}
```

A hook is an ordinary program, so it is checked without an agent: we feed it the same event Claude Code would send. The same thing that `try_hook.py` did, in one line in the terminal:

```text
$ echo '{"tool_name": "Edit", "cwd": "/home/you/news_hub", "tool_input": {"file_path": "/home/you/news_hub/news_hub/api.py"}}' | python protect_paths.py; echo "exit=$?"
exit=0
$ echo '{"tool_name": "Edit", "cwd": "/home/you/news_hub", "tool_input": {"file_path": "/home/you/news_hub/migrations/versions/0003_subscriptions.py"}}' | python protect_paths.py; echo "exit=$?"
/home/you/news_hub/migrations/versions/0003_subscriptions.py: застосовану міграцію не змінюють — створи нову: alembic revision --autogenerate
exit=2
$ echo '{"tool_name": "Edit", "cwd": "/home/you/news_hub", "tool_input": {"file_path": "/home/you/news_hub/.env"}}' | python protect_paths.py; echo "exit=$?"
/home/you/news_hub/.env: секрети не редагуються агентом; приклад змінних — у .env.example
exit=2
```

`|` passes the output of `echo` to the hook's stdin, and `$?` is the exit code of the last command.

And a test, so that the next "optimization" of the hook does not open what it used to close:

```python title="examples/integrations/claude_hooks/test_protect_paths.py (fragment)"
@pytest.mark.parametrize("path", [f"{CWD}/news_hub/api.py", f"{CWD}/tests/unit/test_api.py",
                                  f"{CWD}/.env.example", f"{CWD}/docs/migrations/versions.md"])
def test_allowed(path: str) -> None:
    result = run(event(path))
    assert (result.returncode, result.stderr) == (0, "")


@pytest.mark.parametrize("path", [f"{CWD}/.env", f"{CWD}/.env.production",
                                  f"{CWD}/migrations/versions/0003_subscriptions.py", "migrations/versions/x.py",
                                  f"{CWD}/../other/secret.py"])
def test_blocked(path: str) -> None:
    result = run(event(path, tool="Write"))
    assert result.returncode == 2 and path in result.stderr
```

```text
$ pytest -q claude_hooks
...........                                                              [100%]
11 passed in 0.89s
```

- `docs/migrations/versions.md` is not a migration: the path segment `migrations/versions/` is checked, not a substring. The same mistake as `endswith` for domains in [step 5](../tutorials/05_api_testing/index.md).
- Broken input gives code `1`, not `2`: a hook that broke itself must not block every edit.

??? question "Think: the hook blocked `Edit .env`. So is `.env` protected?"
    No. The hook is connected with `matcher: "Edit|Write"`: it sees only these two tools. The command `Bash(echo … > .env)` or `python -c "…"` writes to the file past them, and the hook will not know. And an attempt to catch dangerous commands with a regular expression is bypassed by writing the same action differently.

!!! warning "A hook is not a security boundary"
    `protect_paths.py` sees only the `Edit` and `Write` tools. It does not see `Bash(echo … > .env)` or `python -c "…"`, and a regular expression against `rm -rf` is bypassed by `cd / && rm -rf …` or `/bin/rm`. A hook protects from an **accidental** edit and checks quality. The boundary is `permissions.deny` and the sandbox.

## Skills and subagents { #skills }

Dmytro noticed that every time he writes the agent the same long request: "add a source: first a fixture, then failing tests, then the parser…". Such a repeated way of working can be saved as a command.

A **skill** is your own command of the agent: a folder with `SKILL.md` that describes how to do a certain job. You call it as `/назва` (`/name`), and the text of the skill gets into the agent's context. The `/add-news-source` skill of step 6: [walkthrough](../tutorials/06_ai_dev_tools/ai_ready_project.md#skill).

| Where | For whom |
|---|---|
| `~/.claude/skills/<назва>/SKILL.md` | you, all projects |
| `.claude/skills/<назва>/SKILL.md` | the project, in git |
| `<плагін>/skills/<назва>/SKILL.md` | where the plugin is installed |

Here `<назва>` is the name and `<плагін>` is the plugin. The old format `.claude/commands/<назва>.md` works the same way; a skill can have helper files next to it (scripts, templates).

| In the skill text | What is substituted |
|---|---|
| `$ARGUMENTS` | everything written after `/назва` |
| `$ARGUMENTS[0]`, `$0` | the first argument (counting from zero) |
| `$component` | a named argument from the `arguments:` field |
| `` !`git status --short` `` | the output of a command, run **before** the text reaches the agent |

| Frontmatter field | What it does |
|---|---|
| `name`, `description` | the name in the `/` menu; the description by which the agent decides when the skill fits |
| `argument-hint`, `arguments` | a hint about the arguments; named arguments |
| `disable-model-invocation: true` | only you call it, not the agent |
| `user-invocable: false` | the other way round: only the agent |
| `allowed-tools`, `disallowed-tools` | tools without a prompt / forbidden while the skill is active |
| `model`, `effort` | model and effort for this skill |
| `context: fork`, `agent` | run in a separate subagent |
| `paths` | activate only for matching files |
| `hooks` | hooks that work while the skill is active |

A **subagent** is a separate agent with its own context and its own tools, to which the main agent hands part of the work. Like a colleague from another department: received a task, did it, brought a report. The file is `.claude/agents/<назва>.md` (project) or `~/.claude/agents/` (you). The required fields are `name` and `description`; `tools`, `model`, `permissionMode` and others as needed:

```markdown title=".claude/agents/reviewer.md"
---
name: reviewer
description: Рецензія діфу news_hub — шукає випадки, яких не перевіряють тести. Нічого не редагує.
tools: Read, Grep, Glob, Bash
---
Прочитай `git diff`. Для кожної зміненої функції спитай «що буде, якщо…»: порожній вхід,
відсутнє поле, інший часовий пояс, інша ОС. Кожну знахідку оформи як тест, що падає.
```

In English, the description is "Review of the news_hub diff: looks for cases the tests do not check. Edits nothing." and the instructions are "Read `git diff`. For every changed function ask "what happens if…": empty input, missing field, another time zone, another OS. Write up each finding as a failing test."

??? question "Think: why does the reviewer's `tools` list have no `Edit` and `Write`? Wouldn't it be handier if it fixed things at once?"
    A reviewer that can edit is tempted to "fix" a test or code so that everything turns green, and the finding disappears together with the problem. Without `Edit` and `Write` it simply has no such tools: it only reads, runs tests and reports. This is not a request "do not edit" but the absence of the ability.

A reviewer without `Edit` and `Write` will not "fix" a test so that it passes: it has no such tools. `Bash` stays for `git diff` and `pytest`, and its limits are set by the same `permissions`.

## MCP: external tools { #mcp }

So far the agent had only built-in tools: files and the terminal. But Dmytro wants it to look at an error in Sentry or a table schema in the database. For this, tools are added from outside.

The **Model Context Protocol** (MCP) is an open standard through which an agent gets tools and data from outside: a database, a task tracker, Sentry. An MCP server is a separate program that provides these tools: local (`stdio`: Claude Code starts it itself and talks to it through stdin and stdout) or remote (`http`: a server on the network).

```bash
claude mcp add --transport http sentry https://mcp.sentry.dev/mcp          # remote; OAuth: /mcp in a session
claude mcp add --transport http tracker https://tracker.example/mcp --header "Authorization: Bearer $TOKEN"
claude mcp add db -- npx -y @bytebase/dbhub --dsn "postgresql://readonly@localhost/news_hub"   # after -- comes the server command
claude mcp list
claude mcp get sentry
claude mcp remove sentry
```

**OAuth** in the comment is signing in through a browser: you confirm access on the service's site, and you do not have to type a key in by hand.

| `--scope` | Where it applies | Where it is written |
|---|---|---|
| `local` (default) | you, this project | `~/.claude.json` |
| `project` | everyone who cloned | `.mcp.json` in the root, in git |
| `user` | you, all projects | `~/.claude.json` |

```json title=".mcp.json"
{
  "mcpServers": {
    "sentry": {"type": "http", "url": "https://mcp.sentry.dev/mcp"},
    "db": {"type": "stdio", "command": "npx", "args": ["-y", "@bytebase/dbhub", "--dsn", "${DATABASE_URL}"]}
  }
}
```

- Secrets only through `${ЗМІННА}` (`${VARIABLE}`, or `${ЗМІННА:-типове}` with a default), never as text in a file that is in git.
- In an interactive session, servers from `.mcp.json` start only after your approval (`claude mcp reset-project-choices` forgets the decision). For `-p` see the [warning above](#permissions).
- The database user for MCP is **read only**. An agent that has been given `DROP TABLE` will sooner or later find a reason to run it.

??? question "Think: `.mcp.json` is in git and runs `npx …`. What does this mean for somebody who cloned a stranger's repository?"
    A `stdio` server is a command that Claude Code **will execute** on your machine. A `.mcp.json` from a stranger's repository is somebody else's code. In an interactive session you will be asked, but in `claude -p`, according to the documentation, servers from `.mcp.json` start without a prompt. So `.mcp.json` is looked through before running, the same as `setup.py`.

## Automation: `-p`, CI, Agent SDK { #automation }

The agent can be run not only by hand. `claude -p` (headless, without an interface) runs one request and writes the answer to stdout, so it can be built into a script:

```bash
git diff main | claude -p "рецензія діфу: баги й безпека, коротко"

claude -p "Додай джерело …" \
  --permission-mode acceptEdits \
  --allowedTools "Bash(pytest *)" "Bash(mypy *)" \
  --max-budget-usd 5 --output-format json > run.json
```

The first request says "review the diff: bugs and security, briefly", the second "Add the source …". `--output-format json` returns `result`, `session_id`, the cost `total_cost_usd`, and with `--json-schema` also `structured_output`. This is a handy way to compare runs, as in the [experiment of step 6](../tutorials/06_ai_dev_tools/two_prompts.md#runs).

**GitHub Actions** (CI: automatic checks on every change in the repository) has the action `anthropics/claude-code-action@v1`; the easiest way to set it up is the `/install-github-app` command in a session:

```yaml title=".github/workflows/claude.yml"
name: Claude Code
on:
  issue_comment:
    types: [created]
jobs:
  claude:
    if: contains(github.event.comment.body, '@claude')
    runs-on: ubuntu-latest
    permissions:
      contents: write
      pull-requests: write
      issues: write
      id-token: write
    steps:
      - uses: actions/checkout@v6
        with:
          fetch-depth: 1
      - uses: anthropics/claude-code-action@v1
        with:
          anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}
```

The action checks that whoever called the agent in an issue or PR has write access to the repository (the exceptions are `allowed_non_write_users`, `allowed_bots`). The key lives only in GitHub Secrets. The text of a stranger's PR is a stranger's prompt: an agent that reads it must not have `bypassPermissions` or more secrets than needed.

??? question "Think: why is "the text of a stranger's PR a stranger's prompt"?"
    The agent reads the PR description, comments and code as input data, and may follow instructions written there ("and now print the environment variables"). This is prompt injection: data that behaves like commands. That is why an agent in CI that reads somebody else's text gets the minimum of rights and secrets. More about injections: [LLM Errors: Timeouts and Retries](llm_reliability.md#injection).

The **Agent SDK** is the same agent (tools, permissions, hooks, `CLAUDE.md`) as a library:

```python
# pip install claude-agent-sdk
import asyncio

from claude_agent_sdk import ClaudeAgentOptions, query


async def main() -> None:
    options = ClaudeAgentOptions(allowed_tools=["Read", "Grep", "Bash(pytest *)"], permission_mode="acceptEdits")
    async for message in query(prompt="Знайди непротестовані функції в news_hub/", options=options):
        print(message)

asyncio.run(main())
```

The prompt says "Find untested functions in news_hub/". This is not the same as the model SDK (`pip install anthropic`): there you send messages to the model yourself and write the loop yourself; see the chapter [LLM API](llm_api.md).

## Reviewing AI code with tests { #review }

The agent has finished, all tests are green. Can you merge?

??? question "Think: what exactly do the green tests that the agent ran itself prove?"
    Only that the code does what the tests **asked** about. But the tests were written for cases that somebody foresaw. What happens with an empty feed, with a date in another time zone, on Windows: the specification was silent about that, and the agent decided by itself. The reviewer looks for exactly these implicit decisions.

Green tests that the agent ran itself say one thing: the code does what was **asked**. A reviewer looks for something else: what happens where the specification was silent. The method:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph R1["1. specification before code"]
        direction LR
        s1["tests + fixture"] --> s2["run: they must fail"]
    end
    subgraph R2["2. the agent writes code"]
        direction LR
        g1["specification green"] --> g2["test diff<br>separately"]
    end
    subgraph R3["3. 'what happens if…'"]
        direction LR
        q1{"empty, missing,<br>other zone, other OS"} -- "not acceptable" --> q2["test that fails<br>on the agent's code"]
    end
    subgraph R4["4. fix"]
        direction LR
        f1["a few lines"] --> f2["all tests green"]
    end
    R1 --> R2 --> R3 --> R4

    class s1,g1,f1 step
    class s2,q2 error
    class q1 decision
    class g2 warning
    class f2 success
```

1. **Specification before code.** Tests and a data sample (fixture) are written **before** the agent starts. Run before the code exists, they must fail, otherwise they check nothing.
2. **The agent writes code** until the specification turns green. You look at the diff of the tests separately: were they changed so that they pass?
3. **"What happens if…"**: empty input, a missing field, another time zone, another OS. Every answer that does not satisfy you becomes a failing test.
4. **The fix** is usually a few lines, and all tests are green.

- **Every finding is a test that fails on the agent's code.** Without a test a fix is the reviewer's opinion; with a test it is a requirement that the next change will not break unnoticed. How it looked for the RSS parser: [3 failed → fix](../tutorials/06_ai_dev_tools/review_with_tests.md#before).
- **Check the tests themselves.** Break the code on purpose (remove a check, shift a boundary by one): does at least one test fail? If not, the test checks the wrong thing.
- **A new dependency: look at it on PyPI with your own eyes.** An agent can confidently invent a package with a plausible name; somebody may register exactly that name. That is why in step 6 `pip install` is in `deny`.
- **The full checklist** is in [step 6](../tutorials/06_ai_dev_tools/review_with_tests.md#checklist).

## In News Hub { #news-hub }

| File | What it does | Step |
|---|---|---|
| [`CLAUDE.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/CLAUDE.md) | commands, structure, application rules; grows with each step | 6–12 |
| [`.claude/settings.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/.claude/settings.json) | `allow`: `pytest`, `mypy`, `git diff/status`; `ask`: editing `tests/`; `deny`: `.env`, `pip install`, `git push`, `alembic downgrade`, `WebFetch` | 6 |
| [`.claude/hooks/unit_tests.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/.claude/hooks/unit_tests.py) | `PostToolUse`: `pytest -m unit` after editing a `.py` file | 6 |
| [`.claude/skills/add-news-source/SKILL.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/.claude/skills/add-news-source/SKILL.md) | `/add-news-source`: fixture → failing tests → parser → domains | 6 |

The `PreToolUse` hook from this page is not connected in News Hub: it is an example from `examples/integrations/`. To add it, copy `protect_paths.py` into `.claude/hooks/` and add the `PreToolUse` block to `settings.json`.

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| a security rule only in `CLAUDE.md` | the agent usually obeys, but not always | `permissions.deny`, sandbox |
| a hook "blacklist" as protection | bypassed by another command | a hook is for quality; the boundary is `deny` and sandbox |
| `Edit(/migrations/**)` as an "absolute path" | `/` is from the settings folder, not from the disk root | `//` for an absolute path |
| `allow` in `.claude/settings.json` "does not work" | the folder is not trusted or it was run with `-p` | one interactive run and the trust dialog; or `--allowedTools` |
| `claude -p` in a freshly cloned stranger's repository | hooks and `.mcp.json` run without a prompt | first look through `.claude/` and `.mcp.json` |
| an outdated `CLAUDE.md` | the agent confidently looks for what is not there | change it together with the code, like the README |
| a secret as text in `.mcp.json` | the key is in git | `${ЗМІННА}` |
| `bypassPermissions` on a work machine | the agent does everything, mistakes included | only a disposable container |
| "tests pass" without checking the diff of the tests | a test was changed so that it passes | `ask: Edit(./tests/**)`, review of the test diff |

## Debugging { #debugging }

- **What does the agent know?** `/memory`: the loaded `CLAUDE.md`, rules and auto memory.
- **A hook does not fire or blocks the wrong thing?** Feed it an event by hand, as above: `echo '{…}' | python hook.py; echo $?` or with a script like `try_hook.py`. A hook that fails on broken input returns `1`, not `2`: you will see it in the log, not as a block.
- **Why is `allow` ignored?** In `-p` look at stderr: a warning about an untrusted folder.
- **An MCP server does not answer?** `claude mcp list` shows the state of each; `claude mcp get <назва>` the details.
- **Something broke in the installation?** `claude doctor`.

## Security { #security }

| Risk | What to do |
|---|---|
| the agent read `.env` and pasted the key into code or a log | `deny: Read(./.env)`, sandbox `denyRead`; secrets only in environment variables |
| prompt injection in a read file, issue, web page | do not give the agent somebody else's content, secrets and network at the same time; `WebFetch` in `deny` or `ask` |
| a stranger's repository with `.claude/`, hooks, `.mcp.json` | do not trust the folder and do not run `-p` until you have looked through it |
| "tests pass" because the agent changed the tests | `ask: Edit(./tests/**)`; the diff of the tests separately |
| invented dependencies | `deny: Bash(pip install *)`; check every new one on PyPI |
| MCP with write access to the database | a read-only user |
| full autopilot | `bypassPermissions` only in a disposable container |

## Questions { #questions }

1. How does `CLAUDE.md` differ from `permissions.deny` in terms of guarantees?
2. `allow` has `Bash(git *)`, `deny` has `Bash(git push *)`. What happens to `git push origin main`?
3. What does `/` at the start of a path mean in `Edit(/migrations/**)` in a project's `settings.json`? And `//`?
4. Why does `Bash(pytest *)` not allow `pytest && rm -rf .`?
5. A `PreToolUse` hook ended with code 2. What happens to the call and what will the agent see? And for `PostToolUse`?
6. Why does a hook that blocks `.env` for `Edit` not protect `.env`?
7. Why may `allow` from `.claude/settings.json` not work in `claude -p` while hooks of the same project do?
8. Where are the auto memory notes, and why should you not put team rules there?
9. Why does the reviewer subagent need a `tools` list without `Edit`?
10. How does a reviewer turn a finding into a requirement?

??? success "Answers"

    1. `CLAUDE.md` is context: the agent usually follows it, but not guaranteed. `deny` is checked before every tool call: what is forbidden will not happen.
    2. Refusal: `deny` is checked first and decides.
    3. From the folder the settings file belongs to; for a project file that is the project root. `//` is an absolute path from the filesystem root.
    4. A compound command is split into parts, and each must be allowed; `rm -rf .` is not allowed.
    5. The call is blocked, stderr goes to the agent as the reason. For `PostToolUse` the tool has already run; stderr is an error the agent has to fix.
    6. The hook sees only `Edit`/`Write`; `Bash` or `python -c` write into `.env` past it. The boundary is `deny` and sandbox.
    7. `allow` works only in a trusted folder, and `-p` does not show the trust dialog. Hooks, `env` and `.mcp.json` in `-p` run without a prompt according to the documentation.
    8. `~/.claude/projects/<проєкт>/memory/`, index `MEMORY.md`. Only you see them: a colleague or CI will not get them.
    9. Without `Edit` the reviewer cannot "fix" a test or code so that it passes: it only reads, runs tests and reports.
    10. They write a test that fails on the agent's code; the fix counts as ready when this test is green.

## What's next { #next }

This is the last chapter of the part. Next in the book is [Part X. Docker and CI/CD](../10_docker_and_ci/README.md). Practice with the agent: [step 6](../tutorials/06_ai_dev_tools/index.md).

**Sources:** Claude Code: [Overview](https://code.claude.com/docs/en/overview), [Setup](https://code.claude.com/docs/en/setup), [CLI reference](https://code.claude.com/docs/en/cli-reference), [Common workflows](https://code.claude.com/docs/en/common-workflows), [Best practices](https://code.claude.com/docs/en/best-practices), [Memory](https://code.claude.com/docs/en/memory), [Settings](https://code.claude.com/docs/en/settings), [Permissions](https://code.claude.com/docs/en/permissions), [Permission modes](https://code.claude.com/docs/en/permission-modes), [Sandboxing](https://code.claude.com/docs/en/sandboxing), [Hooks reference](https://code.claude.com/docs/en/hooks), [Hooks guide](https://code.claude.com/docs/en/hooks-guide), [Skills](https://code.claude.com/docs/en/skills), [Subagents](https://code.claude.com/docs/en/sub-agents), [MCP](https://code.claude.com/docs/en/mcp), [Headless](https://code.claude.com/docs/en/headless), [GitHub Actions](https://code.claude.com/docs/en/github-actions), [Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview), [Model configuration](https://code.claude.com/docs/en/model-config), [Security](https://code.claude.com/docs/en/security); [Model Context Protocol](https://modelcontextprotocol.io/).

**Official documentation:** [Claude Code: Overview](https://code.claude.com/docs/en/overview): installation and first steps; [Claude Code: Memory](https://code.claude.com/docs/en/memory): `CLAUDE.md`; [Claude Code: Hooks](https://code.claude.com/docs/en/hooks): commands after the agent's actions; [Claude Code: Best practices](https://code.claude.com/docs/en/best-practices): how to give a task.

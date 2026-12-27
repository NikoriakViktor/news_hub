---
title: "Claude Code Cheat Sheet: Commands, Keys, Settings, Hooks"
description: "A Claude Code cheat sheet: session commands, keys, the settings.json and CLAUDE.md files, permissions, modes, hooks, skills, subagents and MCP."
---

# Claude Code Cheat Sheet: Commands, Keys, Settings, Hooks

**In short.** Write project rules in `CLAUDE.md`, prohibitions in `permissions.deny` of `.claude/settings.json`, and what must always run in hooks. The agent only takes `CLAUDE.md` into account, while permissions and hooks apply every time. Below are the commands, keys and syntax, checked against the documentation.

A cheat sheet for daily work with an AI agent: commands, keys, where the files are, the syntax of permissions, hook events,
skill fields, MCP. Why the mechanisms work exactly like this and which of them are really a security boundary is in the section
[Claude Code in a Project](../09_integrations/ai_dev_tools.md). How this is applied to News Hub: [step 6](../tutorials/06_ai_dev_tools/index.md).

Checked against the [Claude Code documentation](https://code.claude.com/docs/en/overview) in December 2026. The tool
is updated often: if a command behaves differently, the source of truth is `claude --help`, `/help` and the documentation.

## What is for what { #which }

| I want… | Mechanism | File | Guarantee | Covered in |
|---|---|---|---|---|
| the agent to know the project's commands and rules | `CLAUDE.md` | `./CLAUDE.md` | no: it is context, the agent usually follows it | [section](../09_integrations/ai_dev_tools.md#claude-md), [step 6](../tutorials/06_ai_dev_tools/ai_ready_project.md#claude-md) |
| rules for some files only | a rule with `paths:` | `.claude/rules/*.md` | no | [section](../09_integrations/ai_dev_tools.md#claude-md) |
| to forbid reading `.env`, `git push`, `pip install` | `permissions.deny` | `.claude/settings.json` | yes, for the agent's tools | [section](../09_integrations/ai_dev_tools.md#permissions), [step 6](../tutorials/06_ai_dev_tools/ai_ready_project.md#permissions) |
| scripts run from `Bash` not to see secrets or the network either | sandbox | `.claude/settings.json` | yes, at the OS level | [section](../09_integrations/ai_dev_tools.md#sandbox) |
| tests after every edit, always | a `PostToolUse` hook | `.claude/settings.json` + a script | yes, it always runs | [step 6](../tutorials/06_ai_dev_tools/ai_ready_project.md#hook) |
| to block edits of applied migrations | a `PreToolUse` hook | `.claude/settings.json` + a script | yes, but only for `Edit`/`Write` | [section](../09_integrations/ai_dev_tools.md#pre-tool-use) |
| a working procedure in one command `/name` | a skill | `.claude/skills/<name>/SKILL.md` | no: this is context too | [step 6](../tutorials/06_ai_dev_tools/ai_ready_project.md#skill) |
| a reviewer that cannot edit | a subagent with `tools` without `Edit` | `.claude/agents/<name>.md` | yes: it has no such tools | [section](../09_integrations/ai_dev_tools.md#skills) |
| the agent to access a database, a tracker, Sentry | an MCP server | `.mcp.json` | — it extends capabilities | [section](../09_integrations/ai_dev_tools.md#mcp) |
| an agent in a script or CI | `claude -p` | — | — | [section](../09_integrations/ai_dev_tools.md#automation) |

## Installation and start { #install }

```bash
curl -fsSL https://claude.ai/install.sh | bash      # macOS, Linux, WSL: recommended, updates itself
irm https://claude.ai/install.ps1 | iex             # Windows PowerShell
claude --version
claude doctor                                       # diagnostics: only reports, changes nothing
claude update
```

Other ways: `brew install --cask claude-code`, `winget install Anthropic.ClaudeCode` (neither of them updates
itself), `npm install -g @anthropic-ai/claude-code@latest` (Node.js 22+, without `sudo`). Run it **from the project
root**.

| Command | What it does |
|---|---|
| `claude` / `claude "запит"` | an interactive session (`запит` means "your prompt") |
| `claude -p "запит"` | one prompt without the interface, the answer goes to stdout |
| `claude -c` | continue the last conversation in this folder |
| `claude -r` / `claude -r <id or name>` | pick a conversation from a list / open a specific one |
| `claude -w <name>` | a session in a separate git worktree |
| `claude --bg "запит"`, `claude agents` | a background session; the list of background sessions |
| `claude mcp …` | MCP servers ([below](#mcp)) |

| Flag | What for |
|---|---|
| `--model <alias or name>` | the model |
| `--effort <level>` | effort: `low`, `medium`, `high`, `xhigh`, `max` |
| `--permission-mode <mode>` | the permission mode ([below](#modes)) |
| `--allowedTools "Bash(pytest *)"`, `--disallowedTools …` | allow / forbid for this session |
| `--add-dir ../shared` | one more working folder |
| `--append-system-prompt "…"` | add an instruction to the system prompt |
| `--output-format text\|json\|stream-json` | the answer format for `-p` |
| `--json-schema '{…}'` | the `-p` answer by a JSON schema (`structured_output`) |
| `--max-turns 10`, `--max-budget-usd 2` | only with `-p`: a limit on steps and spending |

## Commands in a session { #slash }

`/` at the start of a line opens the menu of commands and skills.

| Command | What it does |
|---|---|
| `/help` | all commands |
| `/init` | a draft `CLAUDE.md` from the project code; if the file exists, suggests improvements |
| `/memory` | open `CLAUDE.md`, turn auto memory on or off, view its notes |
| `/permissions` | the `allow` / `ask` / `deny` rules, working folders |
| `/hooks` | which hooks are configured |
| `/sandbox` | turn on the sandbox (macOS, Linux, WSL2) |
| `/mcp` | the state of MCP servers, OAuth sign-in, reconnecting |
| `/config` | settings; `/config key=value` changes one |
| `/status` | version, model, account and **where the settings were loaded from** |
| `/model`, `/effort` | change the model / effort level |
| `/plan` | plan mode: the agent reads and plans, does not change files |
| `/context` | how much of the context is used and by what |
| `/compact [what to focus on]` | compress the conversation to free up context |
| `/clear` | a new conversation with an empty context |
| `/rewind` (or `/undo`) | return the conversation and files to an earlier step ([below](#rewind)) |
| `/resume` | open a previous conversation |
| `/usage` (or `/cost`) | session spending and plan limits |
| `/btw <question>` | a passing question that does not go into the conversation history |
| `/tasks` | background commands and agents |
| `/code-review` (or `/review`) | a review of a diff, PR, branch or file |
| `/security-review` | a security check of the changes on the current branch |
| `/add-dir <folder>` | one more working folder |
| `/agents` | subagents: ask the agent in the conversation to create or change one |
| `/plugin` | plugins: install, enable, disable |
| `/install-github-app` | connect the Claude GitHub app to a repository |
| `/doctor` | checks the installation inside a session: suggests fixes, applies them after your "yes" |
| `/statusline` | set up the status line |
| `/export` | save the conversation as text |

## Keys { #keys }

| Key | What it does |
|---|---|
| `Shift+Tab` | the next permission mode: Manual (`default`) → `acceptEdits` → `plan` → … → Manual |
| `Esc` | stop the answer or tool; close a dialog; decline a permission request |
| `Esc Esc` | with an empty field, `/rewind`; if there is text in the field, clear it |
| `Ctrl+C` | interrupt an operation; when idle, clear the field, a second time, exit |
| `Ctrl+D` | exit (twice in a row) |
| `!command` | run a shell command, its output goes into the conversation |
| `@path` | mention a file (with autocomplete) |
| `Ctrl+R` | search previous prompts |
| `Ctrl+O` | show the full log of the agent's actions |
| `Ctrl+B` | send a running command or agent to the background |
| `\` + `Enter`, `Ctrl+J` | a new line in the prompt (works in any terminal) |

"Remember that…" is an ordinary request in a conversation: the agent will write a note to auto memory. Write a rule for the team
into `CLAUDE.md` yourself.

## Rollback: `/rewind` { #rewind }

| What is rolled back | What is not |
|---|---|
| edits made through the agent's tools (`Edit`, `Write`) | a file changed **only** by `Bash` (`sed -i`, `alembic upgrade`, `rm`) |
| the conversation up to the chosen prompt | subagents' edits |
| | external actions: a commit, `git push`, a database write, an API request |

So `/rewind` is not a replacement for `git`: before a big task, make a commit or a separate branch (`claude -w`).

## Files { #files }

The tree is annotated in Ukrainian. From the top, the notes mean: context for everyone, in git; yours only, in `.gitignore`; the project's MCP, in git, without secrets; permissions, hooks, sandbox, in git; yours only, not in git; rules (with `paths:` for some files); hook scripts; `/<name>` commands; subagents; then `~/.claude/`: you, all projects; your skills and subagents; auto memory with the `MEMORY.md` index; MCP with `--scope local` and `user`.

```text
<проєкт>/
├── CLAUDE.md                    # контекст для всіх; у git
├── CLAUDE.local.md              # лише твоє; у .gitignore
├── .mcp.json                    # MCP проєкту; у git, без секретів
└── .claude/
    ├── settings.json            # дозволи, hooks, sandbox; у git
    ├── settings.local.json      # лише твоє; не в git
    ├── rules/*.md               # правила; з paths: — для частини файлів
    ├── hooks/*.py               # скрипти hooks
    ├── skills/<назва>/SKILL.md  # команди /<назва>
    └── agents/<назва>.md        # субагенти

~/.claude/
├── CLAUDE.md                    # ти, усі проєкти
├── settings.json                # ти, усі проєкти
├── skills/, agents/             # твої skills і субагенти
└── projects/<проєкт>/memory/    # auto memory, індекс MEMORY.md
~/.claude.json                   # MCP з --scope local і user
```

- `AGENTS.md` is read only if there is no `CLAUDE.md` anywhere on the path. For one file for several tools, put the
  line `@AGENTS.md` at the start of `CLAUDE.md`.
- `@path` in the text of `CLAUDE.md` pulls in a file (up to four levels of nesting).
- Answering "yes, and don't ask again" to a permission request writes a rule into `.claude/settings.local.json`.
- Auto memory: at startup the first 200 lines or 25 KB of `MEMORY.md` are loaded.

### What comes from where { #precedence }

For the same key at several levels, the higher one wins:

1. managed: the organization's policy;
2. the command line (`--settings`, `--permission-mode`, `--allowedTools`);
3. `.claude/settings.local.json`;
4. `.claude/settings.json`;
5. `~/.claude/settings.json`.

Lists (`permissions.allow`, `ask`, `deny`) are **merged** from all levels. Changes in the files take effect without a restart;
`/status` shows which files are loaded, `claude doctor` shows which entries were rejected.

| `settings.json` key | What it sets |
|---|---|
| `permissions.allow`, `ask`, `deny` | rules for tools ([below](#permissions)) |
| `permissions.defaultMode` | the mode at startup (`auto` and `bypassPermissions` from project files have no effect) |
| `permissions.additionalDirectories` | more working folders |
| `hooks` | hooks ([below](#hooks)) |
| `sandbox` | file and network boundaries for `Bash` |
| `env` | environment variables for the session |
| `model` | the default model |
| `autoMemoryEnabled` | auto memory: `false` turns it off |
| `attribution` | the agent's signature in commits and PRs (the old key `includeCoAuthoredBy` is deprecated) |
| `cleanupPeriodDays` | how many days to keep conversation logs |
| `statusLine`, `enabledPlugins` | the status line; plugins |

## Permissions { #permissions }

The order of checking: **`deny` → `ask` → `allow`**, the first match decides. A compound command (`&&`, `;`, `|`…)
is checked part by part: every part must be allowed.

| Rule | What it covers |
|---|---|
| `Bash(pytest *)` | `pytest` with any arguments (the space before `*` matters) |
| `Read(./.env)` | `.env` in the current folder |
| `Edit(/migrations/**)` | `/` is relative to the folder of the settings file: for project settings, the project root |
| `Read(//etc/**)` | `//` is an absolute path from the filesystem root |
| `Read(~/.aws/**)` | from the home folder |
| `WebFetch`, `WebFetch(domain:docs.python.org)` | the whole tool / only this domain |
| `mcp__sentry__*` | all tools of the `sentry` MCP server |
| `Agent(reviewer)` | starting the `reviewer` subagent (the old tool name is `Task`) |

`allow` from the project's `.claude/settings.json` works only after the folder trust dialog; `deny` and `ask` work at once.
In `claude -p` there is no dialog: [a finding of step 6](../tutorials/06_ai_dev_tools/ai_ready_project.md#trust).

### Modes { #modes }

| Mode | Behavior |
|---|---|
| `default` (Manual) | asks before a tool is used for the first time |
| `acceptEdits` | file edits and simple file commands without asking |
| `plan` | only reads and plans |
| `auto` | acts by itself, a classifier checks the actions (not on all plans and models) |
| `dontAsk` | declines everything that would need a prompt; only via `--permission-mode` or settings |
| `bypassPermissions` | no prompts; turned on at launch; only in a disposable container without secrets |

## Hooks { #hooks }

```json title=".claude/settings.json (fragment)"
"hooks": {
  "PostToolUse": [
    {"matcher": "Edit|Write",
     "hooks": [{"type": "command", "command": "python \"$CLAUDE_PROJECT_DIR/.claude/hooks/unit_tests.py\""}]}
  ]
}
```

| Event | When | Exit code `2` |
|---|---|---|
| `PreToolUse` | before a tool | **blocks the call**, stderr goes to the agent |
| `PostToolUse` | after a tool | does not block (it has already run); stderr goes to the agent as an error |
| `PostToolUseFailure` | a tool finished with an error | — |
| `PermissionRequest` | the agent would have to ask for permission | decides instead of you |
| `UserPromptSubmit` | you sent a prompt | rejects the prompt |
| `Stop`, `SubagentStop` | the agent / subagent finished | does not let it finish: the agent continues |
| `SessionStart`, `SessionEnd`, `PreCompact`, `Notification` | start, end, compaction, notifications | — |

- There are 34 events; the full list is in the [Hooks reference](https://code.claude.com/docs/en/hooks).
- Types: `command`, `http`, `mcp_tool`, `prompt`, `agent` (experimental).
- A `command` hook receives JSON on stdin: `session_id`, `cwd`, `hook_event_name`, and for tools `tool_name`, `tool_input`.
- Code `0` means continue; another code that is not `2` is an error of the hook itself, and the call continues.
- Checking a hook without the agent: `echo '{"tool_name": "Edit", "tool_input": {"file_path": "x.py"}}' | python hook.py; echo $?`.

## Skills and subagents { #skills }

The example skill is written in Ukrainian; its description says "add a new news source to news_hub (an HTML page or RSS) by the project's rules":

```markdown title=".claude/skills/add-news-source/SKILL.md (beginning)"
---
name: add-news-source
description: Додати нове джерело новин у news_hub (HTML-сторінка або RSS) за правилами проєкту…
argument-hint: "[назва джерела] [URL стрічки]"
disable-model-invocation: true
---

Додаємо джерело новин $ARGUMENTS.
…
Поточний стан:
!`git status --short`
```

| In a skill | What it does |
|---|---|
| `name`, `description` | the name in the `/` menu; the description by which the agent decides when the skill fits |
| `argument-hint` | a hint about arguments in the menu |
| `disable-model-invocation: true` | only you call it |
| `user-invocable: false` | only the agent calls it |
| `allowed-tools` | tools without prompts while the skill is active |
| `context: fork` | run in a separate subagent |
| `$ARGUMENTS`, `$0`, `$ARGUMENTS[1]` | everything after `/name`; the first; the second argument |
| `` !`команда` `` | the output of a command (`команда`), inserted **before** the agent sees the text |

A subagent is `.claude/agents/<name>.md`: `name` and `description` are required; `tools`, `disallowedTools`,
`model`, `permissionMode`, `maxTurns` as needed. An example of a reviewer is [in the section](../09_integrations/ai_dev_tools.md#skills).

## MCP { #mcp }

```bash
claude mcp add --transport http sentry https://mcp.sentry.dev/mcp              # remote; sign in with /mcp
claude mcp add --scope project db -- npx -y @bytebase/dbhub --dsn "${DATABASE_URL}"   # options before the name, the command after --
claude mcp list
claude mcp get sentry
claude mcp remove sentry
claude mcp reset-project-choices                                               # forget the allow / deny choices for .mcp.json
```

| `--scope` | For whom | Where it is written |
|---|---|---|
| `local` (default) | you, this project | `~/.claude.json` |
| `project` | everyone who cloned it | `.mcp.json`, in git |
| `user` | you, all projects | `~/.claude.json` |

Secrets in `.mcp.json` only as `${VARIABLE}`. The database user for MCP is read-only.

## A starter set for a new project { #starter }

1. `/init` → reread the draft `CLAUDE.md`: run and test commands, structure, rules that cannot be seen from the code.
2. `.claude/settings.json`, as in News Hub:

    ```json title="steps/12_ci_cd/.claude/settings.json (permissions)"
    "permissions": {
      "allow": ["Bash(pytest *)", "Bash(python -m pytest *)", "Bash(mypy *)", "Bash(git diff *)", "Bash(git status *)"],
      "ask":   ["Edit(./tests/**)"],
      "deny":  ["Read(./.env)", "Read(./.env.*)", "Bash(pip install *)", "Bash(git push *)",
                "Bash(alembic downgrade *)", "WebFetch"]
    }
    ```

3. A `PostToolUse` hook with fast tests: [`unit_tests.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/.claude/hooks/unit_tests.py).
4. A repeated task goes into a skill.
5. `CLAUDE.local.md` and `.claude/settings.local.json` go into `.gitignore`.
6. One interactive launch, to accept the folder trust dialog.

## Security { #security }

- The boundary is `permissions.deny` and the sandbox. `CLAUDE.md` and hooks are for quality, not for protection.
- Someone else's repository: look through `.claude/` and `.mcp.json` first; in `claude -p` the project's hooks and MCP servers
  start without asking.
- Do not give the agent someone else's content (a PR, an issue, a web page), secrets and the network at the same time.
- A new dependency: check it on PyPI with your own eyes; the agent can invent a package name.
- "The tests pass": look at the diff of the tests separately.
- `bypassPermissions` only in a disposable container.

Common errors with agent settings are [in the section](../09_integrations/ai_dev_tools.md#mistakes).

**Sources:** Claude Code: [Interactive mode](https://code.claude.com/docs/en/interactive-mode), [Commands](https://code.claude.com/docs/en/commands), [CLI reference](https://code.claude.com/docs/en/cli-reference), [Setup](https://code.claude.com/docs/en/setup), [Settings](https://code.claude.com/docs/en/settings), [Permissions](https://code.claude.com/docs/en/permissions), [Permission modes](https://code.claude.com/docs/en/permission-modes), [Checkpointing](https://code.claude.com/docs/en/checkpointing), [Memory](https://code.claude.com/docs/en/memory), [Hooks reference](https://code.claude.com/docs/en/hooks), [Skills](https://code.claude.com/docs/en/skills), [Subagents](https://code.claude.com/docs/en/sub-agents), [MCP](https://code.claude.com/docs/en/mcp), [Sandboxing](https://code.claude.com/docs/en/sandboxing).

**Official documentation:** [Claude Code: Overview](https://code.claude.com/docs/en/overview): installation and first steps; [Claude Code: Settings](https://code.claude.com/docs/en/settings): permissions; [Claude Code: Hooks](https://code.claude.com/docs/en/hooks): commands after the agent's actions.

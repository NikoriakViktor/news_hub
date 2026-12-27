---
title: "Claude Code команди: шпаргалка з клавішами й hooks"
description: "Шпаргалка Claude Code українською: команди в сесії, клавіші, файли settings.json і CLAUDE.md, дозволи, режими, hooks, skills, субагенти й MCP."
---

# Claude Code команди: шпаргалка з клавішами й hooks

**Коротко.** Правила проєкту пиши в `CLAUDE.md`, заборони в `permissions.deny` файлу `.claude/settings.json`, а те, що має виконуватися завжди, у hooks. `CLAUDE.md` агент лише враховує, а дозволи й hooks діють щоразу. Нижче команди, клавіші й синтаксис, звірені з документацією.

Шпаргалка для щоденної роботи з AI-агентом: команди, клавіші, де лежать файли, синтаксис дозволів, події hooks,
поля skills, MCP. Чому механізми працюють саме так і що з них справді межа безпеки — у розділі
[Claude Code у проєкті](../09_integrations/ai_dev_tools.md). Як це застосовано до News Hub — [крок 6](../tutorials/06_ai_dev_tools/index.md).

Звірено з [документацією Claude Code](https://code.claude.com/docs/en/overview) у грудні 2026. Інструмент
оновлюється часто: якщо команда поводиться інакше, джерело правди — `claude --help`, `/help` і документація.

## Що для чого { #which }

| Хочу… | Механізм | Файл | Гарантія | Розібрано |
|---|---|---|---|---|
| щоб агент знав команди й правила проєкту | `CLAUDE.md` | `./CLAUDE.md` | ні — контекст, агент зазвичай слухається | [розділ](../09_integrations/ai_dev_tools.md#claude-md), [крок 6](../tutorials/06_ai_dev_tools/ai_ready_project.md#claude-md) |
| правила лише для частини файлів | rule з `paths:` | `.claude/rules/*.md` | ні | [розділ](../09_integrations/ai_dev_tools.md#claude-md) |
| заборонити читати `.env`, `git push`, `pip install` | `permissions.deny` | `.claude/settings.json` | так, для інструментів агента | [розділ](../09_integrations/ai_dev_tools.md#permissions), [крок 6](../tutorials/06_ai_dev_tools/ai_ready_project.md#permissions) |
| щоб і скрипти з `Bash` не бачили секретів і мережі | sandbox | `.claude/settings.json` | так, на рівні ОС | [розділ](../09_integrations/ai_dev_tools.md#sandbox) |
| тести після кожної правки — завжди | hook `PostToolUse` | `.claude/settings.json` + скрипт | так, виконується завжди | [крок 6](../tutorials/06_ai_dev_tools/ai_ready_project.md#hook) |
| не пускати правку застосованих міграцій | hook `PreToolUse` | `.claude/settings.json` + скрипт | так, але лише для `Edit`/`Write` | [розділ](../09_integrations/ai_dev_tools.md#pre-tool-use) |
| порядок роботи однією командою `/назва` | skill | `.claude/skills/<назва>/SKILL.md` | ні — це теж контекст | [крок 6](../tutorials/06_ai_dev_tools/ai_ready_project.md#skill) |
| рецензент, що не може редагувати | субагент з `tools` без `Edit` | `.claude/agents/<назва>.md` | так — інструментів немає | [розділ](../09_integrations/ai_dev_tools.md#skills) |
| доступ агента до бази, трекера, Sentry | MCP-сервер | `.mcp.json` | — розширення можливостей | [розділ](../09_integrations/ai_dev_tools.md#mcp) |
| агент у скрипті чи CI | `claude -p` | — | — | [розділ](../09_integrations/ai_dev_tools.md#automation) |

## Встановлення і запуск { #install }

```bash
curl -fsSL https://claude.ai/install.sh | bash      # macOS, Linux, WSL — рекомендовано, оновлюється сам
irm https://claude.ai/install.ps1 | iex             # Windows PowerShell
claude --version
claude doctor                                       # діагностика: лише показує, нічого не змінює
claude update
```

Інші способи: `brew install --cask claude-code`, `winget install Anthropic.ClaudeCode` (обидва самі не
оновлюються), `npm install -g @anthropic-ai/claude-code@latest` (Node.js 22+, без `sudo`). Запускай **з кореня
проєкту**.

| Команда | Що робить |
|---|---|
| `claude` / `claude "запит"` | інтерактивна сесія |
| `claude -p "запит"` | один запит без інтерфейсу, відповідь у stdout |
| `claude -c` | продовжити останню розмову в цій папці |
| `claude -r` / `claude -r <id або назва>` | обрати розмову зі списку / відкрити конкретну |
| `claude -w <назва>` | сесія в окремому git worktree |
| `claude --bg "запит"`, `claude agents` | фонова сесія; список фонових сесій |
| `claude mcp …` | MCP-сервери ([нижче](#mcp)) |

| Прапорець | Для чого |
|---|---|
| `--model <аліас або назва>` | модель |
| `--effort <рівень>` | зусилля: `low`, `medium`, `high`, `xhigh`, `max` |
| `--permission-mode <режим>` | режим дозволів ([нижче](#modes)) |
| `--allowedTools "Bash(pytest *)"`, `--disallowedTools …` | дозволити / заборонити на цю сесію |
| `--add-dir ../shared` | ще одна робоча папка |
| `--append-system-prompt "…"` | додати інструкцію до системного промпту |
| `--output-format text\|json\|stream-json` | формат відповіді для `-p` |
| `--json-schema '{…}'` | відповідь `-p` за JSON-схемою (`structured_output`) |
| `--max-turns 10`, `--max-budget-usd 2` | лише з `-p`: ліміт кроків і витрат |

## Команди в сесії { #slash }

`/` на початку рядка відкриває меню команд і skills.

| Команда | Що робить |
|---|---|
| `/help` | усі команди |
| `/init` | чернетка `CLAUDE.md` за кодом проєкту; якщо файл є — пропонує покращення |
| `/memory` | відкрити `CLAUDE.md`, увімкнути чи вимкнути auto memory, переглянути її нотатки |
| `/permissions` | правила `allow` / `ask` / `deny`, робочі папки |
| `/hooks` | які hooks налаштовано |
| `/sandbox` | увімкнути sandbox (macOS, Linux, WSL2) |
| `/mcp` | стан MCP-серверів, вхід через OAuth, перепідключення |
| `/config` | налаштування; `/config ключ=значення` — змінити одне |
| `/status` | версія, модель, акаунт і **звідки завантажено налаштування** |
| `/model`, `/effort` | змінити модель / рівень зусиль |
| `/plan` | режим плану: агент читає й планує, файлів не змінює |
| `/context` | скільки контексту зайнято і чим |
| `/compact [на чому зосередитись]` | стиснути розмову, щоб звільнити контекст |
| `/clear` | нова розмова з порожнім контекстом |
| `/rewind` (або `/undo`) | повернути розмову й файли до попереднього кроку ([нижче](#rewind)) |
| `/resume` | відкрити попередню розмову |
| `/usage` (або `/cost`) | витрати сесії й ліміти плану |
| `/btw <питання>` | побіжне питання, яке не потрапляє в історію розмови |
| `/tasks` | фонові команди й агенти |
| `/code-review` (або `/review`) | рецензія діфу, PR, гілки чи файлу |
| `/security-review` | перевірка безпеки змін поточної гілки |
| `/add-dir <папка>` | ще одна робоча папка |
| `/agents` | субагенти: створити чи змінити — попроси агента в розмові |
| `/plugin` | плагіни: встановити, увімкнути, вимкнути |
| `/install-github-app` | підключити GitHub-застосунок Claude до репозиторію |
| `/doctor` | перевірка встановлення в сесії: пропонує виправлення, застосовує після твого «так» |
| `/statusline` | налаштувати рядок стану |
| `/export` | зберегти розмову як текст |

## Клавіші { #keys }

| Клавіша | Що робить |
|---|---|
| `Shift+Tab` | наступний режим дозволів: Manual (`default`) → `acceptEdits` → `plan` → … → Manual |
| `Esc` | зупинити відповідь чи інструмент; закрити діалог; відхилити запит дозволу |
| `Esc Esc` | при порожньому полі — `/rewind`; якщо в полі текст — очистити його |
| `Ctrl+C` | перервати операцію; у спокої — очистити поле, другий раз — вийти |
| `Ctrl+D` | вийти (двічі поспіль) |
| `!команда` | виконати команду оболонки, її вивід потрапляє в розмову |
| `@шлях` | згадати файл (з автодоповненням) |
| `Ctrl+R` | пошук у попередніх запитах |
| `Ctrl+O` | показати повний журнал дій агента |
| `Ctrl+B` | відправити запущену команду чи агента у фон |
| `\` + `Enter`, `Ctrl+J` | новий рядок у запиті (працює в будь-якому терміналі) |

«Запам'ятай, що…» — це звичайне прохання в розмові: агент запише нотатку в auto memory. Правило для команди
пиши в `CLAUDE.md` сам.

## Відкат: `/rewind` { #rewind }

| Що відкочується | Що — ні |
|---|---|
| правки через інструменти агента (`Edit`, `Write`) | файл, який змінив **лише** `Bash` (`sed -i`, `alembic upgrade`, `rm`) |
| розмова до обраного запиту | правки субагентів |
| | зовнішні дії: коміт, `git push`, запис у базу, запит до API |

Тому `/rewind` — не заміна `git`: перед великою задачею — коміт або окрема гілка (`claude -w`).

## Файли { #files }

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

- `AGENTS.md` читається, лише якщо `CLAUDE.md` немає ніде на шляху. Один файл для кількох інструментів —
  рядок `@AGENTS.md` на початку `CLAUDE.md`.
- `@шлях` у тексті `CLAUDE.md` підключає файл (до чотирьох рівнів вкладеності).
- Відповідь «так, і не питай більше» на запит дозволу записує правило в `.claude/settings.local.json`.
- Auto memory: на старті завантажуються перші 200 рядків або 25 КБ `MEMORY.md`.

### Що звідки береться { #precedence }

Однаковий ключ на кількох рівнях — діє вищий:

1. managed — політика організації;
2. командний рядок (`--settings`, `--permission-mode`, `--allowedTools`);
3. `.claude/settings.local.json`;
4. `.claude/settings.json`;
5. `~/.claude/settings.json`.

Списки (`permissions.allow`, `ask`, `deny`) **зливаються** з усіх рівнів. Зміни у файлах діють без перезапуску;
`/status` показує, які файли завантажено, `claude doctor` — які записи відхилено.

| Ключ `settings.json` | Що задає |
|---|---|
| `permissions.allow`, `ask`, `deny` | правила для інструментів ([нижче](#permissions)) |
| `permissions.defaultMode` | режим на старті (`auto` і `bypassPermissions` з файлів проєкту не діють) |
| `permissions.additionalDirectories` | ще робочі папки |
| `hooks` | hooks ([нижче](#hooks)) |
| `sandbox` | межі файлів і мережі для `Bash` |
| `env` | змінні середовища для сесії |
| `model` | модель за замовчуванням |
| `autoMemoryEnabled` | auto memory: `false` — вимкнути |
| `attribution` | підпис агента в комітах і PR (старий ключ `includeCoAuthoredBy` застарів) |
| `cleanupPeriodDays` | скільки днів зберігати журнали розмов |
| `statusLine`, `enabledPlugins` | рядок стану; плагіни |

## Дозволи { #permissions }

Порядок перевірки: **`deny` → `ask` → `allow`**, вирішує перше збігання. Складена команда (`&&`, `;`, `|`…)
перевіряється частинами — дозволеною має бути кожна.

| Правило | Що покриває |
|---|---|
| `Bash(pytest *)` | `pytest` з будь-якими аргументами (пробіл перед `*` важливий) |
| `Read(./.env)` | `.env` у поточній папці |
| `Edit(/migrations/**)` | `/` — від папки файлу налаштувань: для проєктних — корінь проєкту |
| `Read(//etc/**)` | `//` — абсолютний шлях від кореня диска |
| `Read(~/.aws/**)` | від домашньої папки |
| `WebFetch`, `WebFetch(domain:docs.python.org)` | інструмент цілком / лише цей домен |
| `mcp__sentry__*` | усі інструменти MCP-сервера `sentry` |
| `Agent(reviewer)` | запуск субагента `reviewer` (стара назва інструмента — `Task`) |

`allow` з `.claude/settings.json` проєкту діє лише після діалогу довіри до папки; `deny` і `ask` — одразу.
У `claude -p` діалогу немає — [знахідка кроку 6](../tutorials/06_ai_dev_tools/ai_ready_project.md#trust).

### Режими { #modes }

| Режим | Поведінка |
|---|---|
| `default` (Manual) | питає перед першим використанням інструменту |
| `acceptEdits` | правки файлів і прості файлові команди — без запиту |
| `plan` | лише читає й планує |
| `auto` | виконує сам, класифікатор перевіряє дії (не на всіх планах і моделях) |
| `dontAsk` | усе, що потребувало б запиту, відхиляє; лише через `--permission-mode` чи налаштування |
| `bypassPermissions` | без запитів; вмикається при запуску; лише в одноразовому контейнері без секретів |

## Hooks { #hooks }

```json title=".claude/settings.json (фрагмент)"
"hooks": {
  "PostToolUse": [
    {"matcher": "Edit|Write",
     "hooks": [{"type": "command", "command": "python \"$CLAUDE_PROJECT_DIR/.claude/hooks/unit_tests.py\""}]}
  ]
}
```

| Подія | Коли | Код `2` |
|---|---|---|
| `PreToolUse` | перед інструментом | **блокує виклик**, stderr — агентові |
| `PostToolUse` | після інструменту | не блокує (вже виконано); stderr — агентові як помилка |
| `PostToolUseFailure` | інструмент завершився помилкою | — |
| `PermissionRequest` | агент мав би спитати дозволу | рішення замість тебе |
| `UserPromptSubmit` | ти надіслав запит | відхиляє запит |
| `Stop`, `SubagentStop` | агент / субагент закінчив | не дає закінчити: агент продовжує |
| `SessionStart`, `SessionEnd`, `PreCompact`, `Notification` | старт, кінець, стиснення, сповіщення | — |

- Подій 34 — повний список у [Hooks reference](https://code.claude.com/docs/en/hooks).
- Типи: `command`, `http`, `mcp_tool`, `prompt`, `agent` (експериментальний).
- `command` отримує на stdin JSON: `session_id`, `cwd`, `hook_event_name`, для інструментів — `tool_name`, `tool_input`.
- Код `0` — продовжити; інший, не `2`, — помилка самого hook, виклик продовжується.
- Перевірка hook без агента: `echo '{"tool_name": "Edit", "tool_input": {"file_path": "x.py"}}' | python hook.py; echo $?`.

## Skills і субагенти { #skills }

```markdown title=".claude/skills/add-news-source/SKILL.md (початок)"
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

| У skill | Що робить |
|---|---|
| `name`, `description` | назва в меню `/`; опис, за яким агент вирішує, коли skill доречний |
| `argument-hint` | підказка аргументів у меню |
| `disable-model-invocation: true` | викликаєш лише ти |
| `user-invocable: false` | викликає лише агент |
| `allowed-tools` | інструменти без запиту, поки skill активний |
| `context: fork` | виконати в окремому субагенті |
| `$ARGUMENTS`, `$0`, `$ARGUMENTS[1]` | усе після `/назва`; перший; другий аргумент |
| `` !`команда` `` | вивід команди — підставляється **до** того, як текст побачить агент |

Субагент — `.claude/agents/<назва>.md`: обов'язкові `name` і `description`; за потреби `tools`, `disallowedTools`,
`model`, `permissionMode`, `maxTurns`. Приклад рецензента — [у розділі](../09_integrations/ai_dev_tools.md#skills).

## MCP { #mcp }

```bash
claude mcp add --transport http sentry https://mcp.sentry.dev/mcp              # віддалений; вхід — /mcp
claude mcp add --scope project db -- npx -y @bytebase/dbhub --dsn "${DATABASE_URL}"   # опції — до назви, команда — після --
claude mcp list
claude mcp get sentry
claude mcp remove sentry
claude mcp reset-project-choices                                               # забути «дозволити / ні» для .mcp.json
```

| `--scope` | Для кого | Де записано |
|---|---|---|
| `local` (за замовчуванням) | ти, цей проєкт | `~/.claude.json` |
| `project` | усі, хто клонував | `.mcp.json`, у git |
| `user` | ти, усі проєкти | `~/.claude.json` |

Секрети в `.mcp.json` — лише `${ЗМІННА}`. Користувач бази для MCP — лише читання.

## Стартовий набір для нового проєкту { #starter }

1. `/init` → перечитай чернетку `CLAUDE.md`: команди запуску й тестів, структура, правила, яких не видно з коду.
2. `.claude/settings.json` — як у News Hub:

    ```json title="steps/12_ci_cd/.claude/settings.json (permissions)"
    "permissions": {
      "allow": ["Bash(pytest *)", "Bash(python -m pytest *)", "Bash(mypy *)", "Bash(git diff *)", "Bash(git status *)"],
      "ask":   ["Edit(./tests/**)"],
      "deny":  ["Read(./.env)", "Read(./.env.*)", "Bash(pip install *)", "Bash(git push *)",
                "Bash(alembic downgrade *)", "WebFetch"]
    }
    ```

3. Hook `PostToolUse` зі швидкими тестами — [`unit_tests.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/.claude/hooks/unit_tests.py).
4. Повторювану задачу — у skill.
5. `CLAUDE.local.md` і `.claude/settings.local.json` — у `.gitignore`.
6. Один інтерактивний запуск — прийняти діалог довіри до папки.

## Безпека { #security }

- Межа — `permissions.deny` і sandbox. `CLAUDE.md` і hooks — для якості, не для захисту.
- Чужий репозиторій: спершу переглянь `.claude/` і `.mcp.json` — у `claude -p` hooks і MCP-сервери проєкту
  запускаються без запиту.
- Агентові не дають одночасно чужий вміст (PR, issue, вебсторінку), секрети й мережу.
- Нова залежність — перевір на PyPI очима: назву пакета агент може вигадати.
- «Тести проходять» — подивись діф тестів окремо.
- `bypassPermissions` — лише в одноразовому контейнері.

Типові помилки з налаштуваннями агента — [у розділі](../09_integrations/ai_dev_tools.md#mistakes).

**Джерела:** Claude Code — [Interactive mode](https://code.claude.com/docs/en/interactive-mode), [Commands](https://code.claude.com/docs/en/commands), [CLI reference](https://code.claude.com/docs/en/cli-reference), [Setup](https://code.claude.com/docs/en/setup), [Settings](https://code.claude.com/docs/en/settings), [Permissions](https://code.claude.com/docs/en/permissions), [Permission modes](https://code.claude.com/docs/en/permission-modes), [Checkpointing](https://code.claude.com/docs/en/checkpointing), [Memory](https://code.claude.com/docs/en/memory), [Hooks reference](https://code.claude.com/docs/en/hooks), [Skills](https://code.claude.com/docs/en/skills), [Subagents](https://code.claude.com/docs/en/sub-agents), [MCP](https://code.claude.com/docs/en/mcp), [Sandboxing](https://code.claude.com/docs/en/sandboxing).

**Офіційна документація:** [Claude Code: Overview](https://code.claude.com/docs/en/overview) — встановлення й перші кроки; [Claude Code: Settings](https://code.claude.com/docs/en/settings) — дозволи; [Claude Code: Hooks](https://code.claude.com/docs/en/hooks) — команди після дій агента.

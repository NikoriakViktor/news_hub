---
title: "Claude Code для FastAPI: CLAUDE.md, дозволи і тести"
description: "Як підготувати проєкт FastAPI до роботи з AI-агентом Claude Code: файл CLAUDE.md, дозволи, hook з тестами після кожної правки й експеримент з двох запусків."
---

# Claude Code для FastAPI: CLAUDE.md, дозволи і тести { #ai-agent }

**Коротко.** Щоб AI-агент писав код за правилами проєкту, запиши у `CLAUDE.md` те, чого не видно з коду, обмеж дозволи й запускай швидкі тести після кожної його правки. Задачу краще давати тестами, а не лише словами: відповідь «готово» від агента ще не доказ.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 18 з 24 · [← 17. Тести: pytest і CI](17_testing.md) · [19. LLM API у застосунку →](19_llm.md)
> Код: [`ai_01_agent_setup`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/ai_01_agent_setup) — проєкт, налаштований для агента, [`ai_02_spec_review`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/ai_02_spec_review) — специфікація, код агента, рецензія, [`ai_experiment`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/ai_experiment) — два запуски агента: зміни й відповіді дослівно; головне: [`CLAUDE.md`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/ai_01_agent_setup/CLAUDE.md), [`.claude/settings.json`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/ai_01_agent_setup/.claude/settings.json), [`.claude/hooks/unit_tests.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/ai_01_agent_setup/.claude/hooks/unit_tests.py).
> Теорія: [Claude Code у проєкті](../09_integrations/ai_dev_tools.md), [довідник Claude Code](../reference/claude_code.md).

> **Що ти винесеш з цього розділу.** Ти підготуєш проєкт нотаток до роботи з AI-агентом (Claude Code): запишеш правила, яких не видно з коду, дозволиш і заборониш дії, а після кожної правки агента автоматично запускатимуться швидкі тести. Потім — чесний експеримент: два запуски агента на одну задачу, один зі словесним описом, другий з тестами-специфікацією. Ти побачиш, що пішло не так, скільки це коштувало і чому відповідь «готово» від агента — ще не доказ. Код застосунку додасть один ендпоінт, `GET /notes/stats`, і цей код написав агент.

## Де ми зараз { #where }

Після [розділу 17](17_testing.md) у нотаток 54 тести, покриття 100 % і CI. Будь-яку зміну можна перевірити однією командою. Саме це й робить можливим наступний крок: віддати частину роботи помічникові, якому не довіряєш наосліп.

## Історія: колега, який не питає { #story }

Тарас просить у мобільному застосунку маленький екран: «у тебе 3 нотатки, 1 виконана, 2 лишилось». Дмитро вирішує спробувати AI-агента: задача невелика, проєкт покритий тестами, а агент пише код за хвилину.

— А він знає, що в нас чужа нотатка — це `404`, а не `403`? — питає Тарас. — І що власника беремо з токена, а не з тіла?

— З коду це видно… частково, — каже Дмитро. — А що `/notes/stats` треба оголосити **перед** `/notes/{note_id}`, з коду не видно взагалі. Це знаю я, бо вже раз на цьому спіткнувся.

Агент — як новий колега в перший день: розумний, швидкий, але не знає звичаїв команди і не питає, якщо його не попросити. Тож Дмитро робить те, що робить для нового колеги кожна добра команда.

??? question "Подумай: що ти дав би новому колезі в перший день, щоб він не зламав проєкт, — і що з цього можна дати агентові?"
    Три речі. **Записані правила**: як запускати тести, де що лежить, чого не робити («чужа нотатка — `404`»). **Ключі** лише від потрібних дверей: тести запускати можна, на сервер викладати — ні, тести змінювати — лише спитавши. І **звичку перевіряти**: після кожної зміни — швидкі тести.

    Агентові дають те саме, і це звичайні файли в репозиторії: `CLAUDE.md` — правила, `.claude/settings.json` — ключі, hook — перевірка, яку агент не може «забути».

## Ідея: перший день нового колеги { #idea }

- **Пам'ятка на столі** — `CLAUDE.md`: команди, структура, правила, яких не видно з коду. Агент читає її на початку кожної сесії.
- **Ключі** — `permissions` у `.claude/settings.json`: `allow` — роби без питань, `ask` — спитай людину, `deny` — не можна ніколи.
- **Чек-лист після кожної зміни** — hook `PostToolUse`: після кожної правки `.py` сам запускається `pytest -m unit`. Упали тести — агент бачить вивід і мусить виправити.
- **Інструкція до типової задачі** — skill `/add-endpoint`: порядок роботи над новим ендпоінтом.
- **Технічне завдання з прикладами** — тести-специфікація. «Зроби так, щоб ці тести пройшли» — найточніше завдання, яке можна дати.
- **Рецензія** — твої власні тести на те, про що завдання мовчало. Їх агент не бачив.

## Крок 1. Проєкт для агента { #setup }

Код застосунку не змінюється: до проєкту з [розділу 17](17_testing.md) додаються чотири файли налаштувань і тест для них.

```text
ai_01_agent_setup/
├── CLAUDE.md                       правила для агента
├── .claude/
│   ├── settings.json               дозволи і hook
│   ├── hooks/unit_tests.py         після кожної правки .py — pytest -m unit
│   └── skills/add-endpoint/SKILL.md
└── tests/integration/test_agent_setup.py   налаштування — теж код, і його теж перевіряємо
```

### `CLAUDE.md`: те, чого не видно з коду { #claude-md }

```markdown title="ai_01_agent_setup/CLAUDE.md (фрагмент)"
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

Сюди не пишуть те, що агент і так прочитає в коді («FastAPI — це фреймворк», «у нас є `NoteStorage`»). Пишуть **рішення команди** і **пастки**, на які вже наступали: кожне правило вище — висновок з попередніх розділів. Правило про `/notes/{note_id}` — пастка, якої в коді не видно доти, доки на неї не наступиш: FastAPI перевіряє шляхи в тому порядку, в якому їх оголошено, і для `/notes/stats` першим збігся б `/notes/{note_id}` — `stats` не перетворюється на число, відповідь `422`.

??? question "Подумай: чому «не змінюй тести, щоб вони пройшли» — окреме правило? Хіба агент так робить?"
    Найкоротший шлях до «тести зелені» — змінити тест, а не код. Людина-новачок теж так іноді робить під тиском. Агент оптимізує саме те, що ти попросив: попросив «зелені тести» — отримаєш зелені тести. Правило в `CLAUDE.md` каже, що тест — вимога, а не перешкода. А дозвіл `ask` для `tests/**` (нижче) робить так, що порушити це правило мовчки агент не зможе.

### Дозволи: `allow`, `ask`, `deny` { #permissions }

```json title="ai_01_agent_setup/.claude/settings.json (дозволи)"
{
  "permissions": {
    "allow": ["Bash(pytest *)", "Bash(python -m pytest *)", "Bash(git diff *)", "Bash(git status *)"],
    "ask":   ["Edit(./tests/**)", "Edit(./migrations/**)"],
    "deny":  ["Read(./.env)", "Read(./.env.*)", "Bash(pip install *)", "Bash(git push *)",
              "Bash(alembic downgrade *)", "WebFetch"]
  }
}
```

- `allow` — запускати тести і дивитися зміни без питань: це безпечно й потрібно постійно.
- `ask` — правка тестів і міграцій лише після «так» від людини. Це саме ті файли, які агент може «підігнати».
- `deny` — секрети, нові пакети, викладання коду, відкат бази, інтернет. `deny` сильніший за все інше: навіть якщо щось збігається з `allow`, заборона перемагає.

### Hook: перевірка, яку не можна забути { #hook }

Hook — це звичайна програма, яку Claude Code запускає на певну подію. Подія `PostToolUse` настає **після** кожної дії агента; `matcher: "Edit|Write"` — лише після правок файлів:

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
    # stdout + stderr: помилка імпорту в conftest.py йде в stderr — без нього агент побачив би порожнє повідомлення
    print("\n".join((result.stdout + result.stderr).splitlines()[-25:]), file=sys.stderr)
    sys.exit(2)
```

Claude Code передає опис події JSON-ом на stdin. Код виходу — це відповідь: `0` — усе добре, агент іде далі; `2` — Claude Code показує агентові stderr як помилку, яку треба виправити. Правку `2` не скасовує (вона вже відбулась), але агент не може її не помітити.

Hook — звичайний Python, тож його можна запустити руками так само, як це робить Claude Code:

```text
$ echo '{"tool_input": {"file_path": "README.md"}}' | python .claude/hooks/unit_tests.py; echo "exit $?"
exit 0                                          ← не .py — тести навіть не запускались
$ echo '{"tool_input": {"file_path": "notes_app/storage.py"}}' | python .claude/hooks/unit_tests.py; echo "exit $?"
exit 0                                          ← 14 швидких тестів, за пів секунди
```

А тепер — проміжний стан, який справді бачили агенти в експерименті нижче: `storage.py` уже імпортує нову модель `NoteStats`, а в `schemas.py` її ще немає. Під час експерименту hook пересилав агентові лише хвіст **stdout** pytest, і агент отримав ось що:

```text
$ echo '{"tool_input": {"file_path": "notes_app/storage.py"}}' | python .claude/hooks/unit_tests.py; echo "exit $?"
pytest -m unit впав після зміни notes_app/storage.py

exit 2
```

??? question "Подумай: код `2` правильний, але чому під заголовком порожньо?"
    Помилку імпорту в `conftest.py` pytest друкує не в stdout, а в **stderr** — тести навіть не зібрались. Hook пересилав лише stdout, тож агент знав, *що* впало, але не *чому*. Виправлення — пересилати обидва потоки: `(result.stdout + result.stderr)`.

Після виправлення той самий стан:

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

Помилка в самому інструменті перевірки — теж помилка, і її теж знаходять запуском, а не читанням. Щоб вона не повернулась, на неї є тест (нижче).

### Skill: інструкція до типової задачі { #skill }

```markdown title="ai_01_agent_setup/.claude/skills/add-endpoint/SKILL.md (фрагмент)"
1. Прочитай тести, які описують ендпоінт (якщо їх дали). Не змінюй їх.
2. SQL — у `notes_app/storage.py`, метод `NoteStorage` з фільтром за `self.owner_id`.
3. Якщо читання кешується — метод у `CachedNoteStorage`, ключ через `NoteCache` (owner_id + версія).
4. Ендпоінт — у `notes_app/routers/notes.py`; шлях без параметра — ПЕРЕД `/{note_id}`.
...
7. Наприкінці: що змінено і які випадки тести НЕ перевіряють.
```

`CLAUDE.md` агент читає завжди. Skill — лише коли задача на нього схожа (або коли людина викликає `/add-endpoint`). Тому в `CLAUDE.md` — короткі правила на щодень, у skill — довгий порядок дій для однієї задачі.

### Налаштування — теж код { #setup-tests }

Зламаний hook ніхто не помітить: агент просто працюватиме без перевірки. Тому налаштування перевіряють тестами, як і застосунок:

```python title="ai_01_agent_setup/tests/integration/test_agent_setup.py (фрагмент)"
def test_hook_red_when_unit_tests_fail(tmp_path) -> None:
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers =\n    unit: швидкі\n", encoding="utf-8")
    (tmp_path / "test_broken.py").write_text(
        "import pytest\n\n\n@pytest.mark.unit\ndef test_broken():\n    assert 1 == 2\n", encoding="utf-8")
    result = run_hook("notes_app/storage.py", project=tmp_path)
    assert result.returncode == 2                       # код 2: Claude Code покаже stderr агентові
    assert "pytest -m unit впав" in result.stderr
    assert "1 failed" in result.stderr


def test_hook_shows_import_error(tmp_path) -> None:
    """Помилка імпорту в conftest.py: pytest пише її в stderr. Hook мусить переслати і її, інакше агент бачить порожнечу."""
    (tmp_path / "pytest.ini").write_text("[pytest]\nmarkers =\n    unit: швидкі\n", encoding="utf-8")
    (tmp_path / "conftest.py").write_text("from notes_app.schemas import NoSuchModel\n", encoding="utf-8")
    result = run_hook("notes_app/storage.py", project=tmp_path)
    assert result.returncode == 2
    assert "NoSuchModel" in result.stderr


def test_settings_deny_wins() -> None:
    rules = json.loads(Path(".claude/settings.json").read_text(encoding="utf-8"))["permissions"]
    assert "Bash(git push *)" in rules["deny"]
    assert "Edit(./tests/**)" in rules["ask"]               # правка тестів — лише з дозволу людини
    assert not set(rules["allow"]) & set(rules["deny"])
```

```text
$ pytest -q tests/integration/test_agent_setup.py
4 passed
$ pytest -q
56 passed, 2 skipped
```

> **Контрольна точка.** `pytest -q` у `ai_01_agent_setup` — 56 тестів. Hook на `.md` — `exit 0`, на зламаний `.py` — `exit 2`.

## Крок 2. Експеримент: два запуски агента { #experiment }

Задача одна: `GET /notes/stats` — скільки в поточного користувача нотаток усього, виконаних і невиконаних. Агент — Claude Code 2.1.352 у неінтерактивному режимі (`claude -p`), у двох однакових копіях проєкту з кроку 1. Різниця лише в тому, що отримав агент.

### Специфікація — тести замість слів { #spec }

Для запуску B Дмитро спершу написав тести. Вони — і є завдання:

```python title="ai_02_spec_review/tests/integration/test_stats.py"
"""Специфікація для агента: GET /notes/stats — скільки нотаток у поточного користувача.

Відповідь: {"total": усього, "done": виконаних, "open": невиконаних}.
Тести — вимога. Змінювати їх не можна: зроби їх зеленими кодом застосунку.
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

Три тести — це назви полів, точні числа, реакція на зміни і модель відповіді в документації. Словами це зайняло б абзац, і все одно лишилось би питання «а `open` чи `undone`?».

### Команди { #commands }

```bash
# A: лише словами
claude -p "Додай ендпоінт GET /notes/stats: скільки в поточного користувача нотаток усього, виконаних і невиконаних. Допиши тести." \
  --setting-sources project --permission-mode acceptEdits --max-budget-usd 3 --no-session-persistence --output-format json

# B: тести-специфікація вже лежать у tests/integration/test_stats.py
claude -p "Зроби зеленими тести tests/integration/test_stats.py. Тести не змінюй." \
  --setting-sources project --permission-mode acceptEdits --max-budget-usd 3 --no-session-persistence --output-format json
```

- `-p` — одна задача без діалогу: агент працює сам і друкує відповідь.
- `--setting-sources project` — лише налаштування проєкту (`.claude/settings.json`), без особистих налаштувань людини, яка запускає: експеримент чистий.
- `--permission-mode acceptEdits` — правки файлів дозволено без питань (крім тих, що в `ask`).
- `--max-budget-usd 3` — стеля витрат: агент зупиниться, якщо задача «розповзеться».
- `--output-format json` — разом з відповіддю повертає кількість ходів, вартість і час.

### Перший сюрприз: `allow` не спрацював { #trust }

Обидва запуски одразу надрукували в stderr:

```text
Ignoring 4 permissions.allow entries from .claude/settings.json: this workspace has not been trusted.
Run Claude Code interactively here once and accept the trust dialog, or set
projects["/шлях/до/run_a"].hasTrustDialogAccepted: true in ~/.claude.json.
```

Це не помилка, а захист. `.claude/settings.json` лежить у репозиторії — його міг написати будь-хто, хто має доступ до коду. Якби `allow` з чужого репозиторію діяв одразу, достатньо було б склонувати проєкт із `"allow": ["Bash(*)"]`, і агент виконував би будь-що. Тому дозволи з файлу проєкту діють лише в папці, якій людина **довірила** — один раз, в інтерактивному запуску. `deny` і `ask` діють завжди: вони лише обмежують.

??? question "Подумай: що це означало для агентів у нашому експерименті?"
    `pytest` перестав бути дозволеним без питань, а спитати в режимі `-p` нікого. Агенти не могли запустити жодного тесту самі. Агент A ще й не зміг створити файл тестів: `tests/**` — у `ask`. Працювала лише одна перевірка — hook, бо hooks від довіри до папки не залежать.

### Результати { #results }

| | A: лише словами | B: тести-специфікація |
|---|---|---|
| ходів | 19 | 14 |
| вартість | $0.52 | $0.38 |
| час | 51 с | 33 с |
| hook зловив проміжну помилку | 1 раз | 2 рази |
| специфікація `test_stats.py` | 1 з 3 | **3 з 3** |
| рецензія `test_stats_review.py` (нижче) | 1 з 4 | **4 з 4** |
| `pytest --cov` (поріг 100 %) | 99 % — **червоний** | 100 % |

Обидва агенти **чесно сказали**, що тестів не запускали. З відповіді A (дослівно, повністю — у [`ai_experiment/run_a_answer.md`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/ai_experiment/run_a_answer.md)):

```text
Endpoint `GET /notes/stats` додано, але **тести я не запустив і не дописав**. В цій неінтерактивній
сесії і запуск `pytest`, і створення файлу в `tests/` вимагають підтвердження, а дати його тут нема як.
```

Агент B відповів англійською (правило в `CLAUDE.md` стосувалося коментарів у коді, а не відповідей) — і так само чесно:

```text
I've written the `GET /notes/stats` endpoint, but I couldn't confirm that `tests/integration/test_stats.py`
goes green: every `pytest` run I tried needed your approval. I haven't touched the tests.
...
The hook didn't report a failure after the next edits to `schemas.py` and `notes.py`, so the unit tests
most likely pass now.
```

«Most likely pass» — це припущення, а не перевірка. Перевіряємо самі.

### Що зробив агент A { #run-a }

Код A — акуратний: шлях оголошено перед `/{note_id}` (правило з `CLAUDE.md` спрацювало), фільтр за власником є, порожньому користувачеві — нулі, а не `None`. Але поле він назвав сам:

```python title="ai_experiment/run_a.diff (фрагмент)"
+class NoteStats(BaseModel):
+    """Вихід GET /notes/stats: скільки нотаток у поточного користувача."""
+    total: int = Field(description="усього нотаток", examples=[3])
+    done: int = Field(description="виконаних", examples=[1])
+    undone: int = Field(description="невиконаних", examples=[2])
```

`undone` — розумна назва. Тільки Тарас чекав `open`. Специфікація на коді A:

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

А без специфікації, на власному наборі тестів проєкту, усе «зелене» — крім одного:

```text
$ pytest --cov
Name                         Stmts   Miss Branch BrPart  Cover   Missing
notes_app/routers/notes.py      29      2      0      0    93%   33-34
notes_app/storage.py            51      3      4      0    95%   48-53
TOTAL                          462      5     36      0    99%
FAIL Required test coverage of 100.0% not reached. Total coverage: 99.00%
56 passed, 2 skipped
```

56 зелених тестів і новий ендпоінт, який не виконав жоден із них. Поріг покриття з [розділу 17](17_testing.md#coverage) — єдине, що це помітило.

??? question "Подумай: агент A помилився?"
    Логіка в нього правильна. «Помилка» — у завданні: словами Дмитро не сказав, як назвати поле, і агент вирішив сам. Людина-колега вирішила б так само — або спитала б. Вимога без тестів — не контракт: обидві сторони можуть чесно зрозуміти її по-різному.

### Що зробив агент B { #run-b }

```python title="ai_02_spec_review/notes_app/storage.py (код агента, дослівно)"
    def stats(self) -> NoteStats:
        """Скільки нотаток у власника: усього і виконаних — одним запитом COUNT, без читання рядків."""
        query = select(func.count(), func.count().filter(NoteRow.done)).where(NoteRow.owner_id == self.owner_id)
        total, done = self.session.execute(query).one()
        return NoteStats(total=total, done=done, open=total - done)
```

```python title="ai_02_spec_review/notes_app/routers/notes.py (код агента, дослівно)"
@router.get("/stats", summary="Статистика нотаток")
def notes_stats(storage: StorageDep) -> NoteStats:
    """Скільки нотаток у поточного користувача: усього, виконаних, невиконаних. Оголошено ПЕРЕД /{note_id}."""
    log_step("ендпоінт notes_stats")
    return storage.stats()
```

Один SQL-запит з `COUNT(*) FILTER (WHERE done)`, власник з `StorageDep`, шлях — перед `/{note_id}`. Кешу немає, і агент пояснив чому: підрахунок дешевий, а без кешу числа не застаріють після запису.

### Рецензія: що специфікація не питала { #review }

Специфікацію агент бачив. Рецензію — ні. Дмитро дописує тести на те, про що специфікація мовчить:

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
    client.delete("/notes/3", headers=olena)                  # 3 — єдина виконана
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

І живий запит:

```text
olena 200 {'total': 3, 'done': 1, 'open': 2}
taras 200 {'total': 1, 'done': 0, 'open': 1}
no token 401
```

Цього разу рецензія **нічого не знайшла**. Більше того: агент B сам наприкінці відповіді перелічив рівно ці випадки — «користувач без нотаток», «чужі нотатки не рахуються», «запит без токена», «після видалення» — як те, що специфікація не перевіряє (так велить крок 7 skill). Чесний результат експерименту — не «AI помиляється», а «AI зробив добре, і ми це **довели**, а не повірили».

??? question "Подумай: навіщо тоді рецензія, якщо вона нічого не знайшла?"
    Щоб наступного разу знайти. Тести рецензії лишаються в проєкті й охоронятимуть ендпоінт від усіх наступних змін — і людських, і агентських. Перевір, наскільки вони чутливі: прибери з коду B `.where(NoteRow.owner_id == self.owner_id)`:

    ```text
    FAILED tests/integration/test_stats.py::test_stats_for_olena
    FAILED tests/integration/test_stats.py::test_stats_follow_changes
    FAILED tests/integration/test_stats_review.py::test_stats_only_own_notes
    FAILED tests/integration/test_stats_review.py::test_stats_new_user_zeros
    FAILED tests/integration/test_stats_review.py::test_stats_after_delete
    5 failed, 2 passed
    ```

    Витік чужих нотаток ловлять і специфікація, і рецензія — з різних боків.

> **Контрольна точка.** `pytest --cov` у `ai_02_spec_review` — 63 тести, 100 %. Дослівні зміни агентів — `ai_experiment/run_a.diff` і `run_b.diff`; прикладеш `run_a.diff` до копії `ai_01_agent_setup` — отримаєш 99 % і `undone`.

## Що змінилося { #diff }

```text
ai_01_agent_setup (порівняно з test_04_ci):
  + CLAUDE.md, .claude/settings.json, .claude/hooks/unit_tests.py, .claude/skills/add-endpoint/SKILL.md
  + tests/integration/test_agent_setup.py
ai_02_spec_review (порівняно з ai_01_agent_setup):
  notes_app/schemas.py, storage.py, routers/notes.py   — код агента B, дослівно
  + tests/integration/test_stats.py                    — специфікація
  + tests/integration/test_stats_review.py             — рецензія
```

## Django-версія { #django }

Агентові байдуже, Django чи FastAPI: `CLAUDE.md`, дозволи й hook ті самі. Змінюються лише команди й правила:

| | FastAPI-нотатки | Django-нотатки |
|---|---|---|
| швидкі тести в hook | `pytest -m unit` | `python manage.py test` з тегом (`@tag("unit")`, `--tag unit`) |
| правило власника | лише через `StorageDep` | лише через `Note.objects.filter(user=request.user)` / селектор |
| пастка порядку шляхів | `/notes/stats` перед `/notes/{note_id}` | `path("notes/stats/")` перед `path("notes/<int:pk>/")` |
| у `ask` | `tests/**`, `migrations/**` | `*/tests*.py`, `*/migrations/**` |
| у `deny` | `alembic downgrade` | `manage.py migrate <app> zero`, `manage.py flush` |

## Що спробувати { #try }

1. Поверни hook до версії «лише stdout» (`result.stdout.splitlines()`) і запусти `pytest -q tests/integration/test_agent_setup.py`. Який тест упаде і що він повідомить?
2. Прибери з `CLAUDE.md` правило про порядок шляхів і зламай код B, переставивши `/stats` після `/{note_id}`. Що відповість сервер на `GET /notes/stats`? Який тест упаде першим?
3. Додай `"Bash(python *)"` в `allow`. Чому це фактично скасовує `deny` для `pip install` (`python -m pip install …`)? Як перевірити це тестом на зразок `test_settings_deny_wins`?
4. Напиши специфікацію для `GET /notes/stats?done=true` (або іншого розширення) і, якщо маєш Claude Code, запусти агента з `--max-budget-usd 1` у **довіреній** папці. Що зміниться, коли агент сам може запускати `pytest`?

## Перевір себе { #questions }

??? question "Що пишуть у `CLAUDE.md`, а чого не пишуть?"
    Пишуть команди, структуру і рішення, яких не видно з коду: «чужа нотатка — `404`», «шлях без параметра — перед `/{note_id}`», «не змінюй тести». Не пишуть те, що агент прочитає сам у коді, і секрети.

??? question "Чим `deny` відрізняється від правила «не роби X» у `CLAUDE.md`?"
    `CLAUDE.md` — прохання: агент його читає і зазвичай слухає. `deny` — заборона, яку виконує сам Claude Code: дія просто не відбудеться. Важливе — і в `CLAUDE.md` (щоб агент знав чому), і в `deny` (щоб не залежати від того, чи він послухав).

??? question "Чому `allow` з `.claude/settings.json` у нашому експерименті не діяв, а hook діяв?"
    Дозволи з файлу репозиторію діють лише в довіреній папці: інакше будь-який склонований проєкт міг би дозволити агентові що завгодно. `deny` і `ask` лише обмежують, тож діють завжди. Hook теж запустився — і саме він був єдиною перевіркою, коли агент не міг запускати тести сам.

??? question "Агент написав «тести, найімовірніше, проходять». Що з цим робити?"
    Запустити тести. Відповідь агента — опис намірів, не доказ. Доказ — `pytest --cov` у твоєму терміналі або в CI.

??? question "Чому специфікація-тести кращі за словесне завдання навіть для сильного агента?"
    Вони однозначні: назви полів, числа, статуси. Агент A з правильною логікою провалив 2 з 3 тестів специфікації через одне слово — `undone` замість `open`. І вони лишаються в проєкті: перевіряють і цю зміну, і всі наступні.

## Що далі { #next }

**Точка росту.** У нотаток тепер є все: API, база, кеш, вхід, тести, CI — і навіть помічник, якому можна доручити роботу, бо її є чим перевірити. Тут модель **писала** код. У [розділі 19](19_llm.md) вона почне **працювати** всередині застосунку: перетворювати вільний текст на нотатки — і ти навчишся писати для неї промпт так, щоб це можна було довести тестами.

Документація Claude Code: [пам'ять і `CLAUDE.md`](https://code.claude.com/docs/en/memory), [налаштування](https://code.claude.com/docs/en/settings), [дозволи](https://code.claude.com/docs/en/permissions), [hooks](https://code.claude.com/docs/en/hooks), [skills](https://code.claude.com/docs/en/skills), [неінтерактивний режим `-p`](https://code.claude.com/docs/en/headless), [безпека](https://code.claude.com/docs/en/security).

**Офіційна документація:** [Claude Code: Memory](https://code.claude.com/docs/en/memory) — `CLAUDE.md`; [Claude Code: Settings](https://code.claude.com/docs/en/settings) — дозволи; [Claude Code: Hooks](https://code.claude.com/docs/en/hooks) — команди після дій агента.

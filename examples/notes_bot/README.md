# Бот нотаток: розминка перед великим ботом

Хочеться записати думку просто в Telegram: написав «Купити хліб» — і воно збережене. Потім відкрив список,
щось виправив, щось видалив. Це і будуємо: найменший бот, який усе одно влаштований «по-дорослому».

## Чому три частини, а не одна

Найпростіше було б зберігати нотатки прямо в боті: словник у пам'яті або файл. Але тоді нотатки живуть лише
там, де живе бот. Захочеш сайт чи застосунок для телефону — доведеться дублювати всю логіку.

Тому бот тут **нічого не зберігає**. Він — лише клієнт API, такий самий, як браузер чи `curl`:

```mermaid
flowchart LR
    U["Людина в Telegram"] -->|повідомлення, кнопки| T["Telegram"]
    T -->|update| B["bot.py<br/>aiogram, polling"]
    B -->|"HTTP + X-API-Key<br/>httpx"| A["api.py<br/>FastAPI"]
    A -->|SQLAlchemy async| D[("notes.db<br/>SQLite")]
```

- `api.py` (~100 рядків) — FastAPI: чотири ендпоінти, нотатка належить чату (`chat_id`), чужу не видно (`404`).
- `bot.py` (~150 рядків) — aiogram 3: кнопки, список, правка, видалення. У базу не ходить — лише в API.

<details>
<summary><b>Подумай: навіщо API ключ `X-API-Key`, якщо бот і так «свій»?</b></summary>

API слухає мережу. Без ключа будь-хто, хто вгадає адресу, прочитає чужі нотатки, просто підставивши
інший `chat_id`. Спільний ключ — найпростіший чесний захист: API відповідає лише тому, хто знає секрет
(тобто нашому боту). Він не розрізняє людей — це робить бот, який бере `chat_id` від Telegram, а не з тексту.
Повна версія — токени й ролі — у кроці безпеки книги.

</details>

## 1. Токен у @BotFather

1. У Telegram відкрий [@BotFather](https://t.me/BotFather) і надішли `/newbot`.
2. Дай боту ім'я (будь-яке) і username (має закінчуватися на `bot`, наприклад `my_notes_123_bot`).
3. BotFather відповість токеном вигляду `123456789:AA...`. Це секрет: лише в `.env`, ніколи в коді чи git.

## 2. Встановлення

**Linux / macOS** (bash, zsh):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

**Windows** (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Python 3.11+, WSL, типові помилки («running scripts is disabled», зайнятий порт, Windows блокує бібліотеку): [Запуск прикладів](../RUNNING.md).

Заповни в `.env` `BOT_TOKEN` і `NOTES_API_KEY` (будь-який довгий випадковий рядок, наприклад
`python -c "import secrets; print(secrets.token_urlsafe(32))"`).

## 3. Запуск у двох терміналах

Кожен термінал спершу завантажує `.env` у свої змінні середовища.

**bash** (Linux, macOS, Git Bash):

```bash
# термінал 1 — API
set -a; source .env; set +a
uvicorn api:app --port 8010

# термінал 2 — бот
set -a; source .env; set +a
python bot.py
```

**PowerShell 5** (Windows):

```powershell
# у кожному терміналі — завантажити .env (рядки з # пропускаємо)
Get-Content .env | Where-Object { $_ -match '^\s*[^#\s][^=]*=' } | ForEach-Object {
    $name, $value = $_ -split '=', 2
    [Environment]::SetEnvironmentVariable($name.Trim(), $value.Trim(), 'Process')
}

# термінал 1 — API
uvicorn api:app --port 8010

# термінал 2 — бот
python bot.py
```

## 4. Що натиснути

1. Знайди свого бота в Telegram і надішли `/start` — з'явиться меню: **➕ Нова нотатка · 📝 Мої нотатки · ❓ Допомога**.
2. Напиши будь-який текст — бот відповість «✅ Збережено». Ніяких команд: кожне звичайне повідомлення — нотатка.
3. **📝 Мої нотатки** — нумерований список (спершу найновіші, до 10) і під ним кнопки «✏️ 1», «🗑 1», …
4. «✏️ N» — бот чекає наступне повідомлення і замінить ним текст. Передумав — «✖️ Скасувати».
5. «🗑 N» — нотатка зникає, список оновлюється на місці.

Вимкни API (Ctrl+C у терміналі 1) і напиши боту щось — він відповість
«😕 Сервер нотаток зараз недоступний — спробуй трохи пізніше.», а не впаде.

<details>
<summary><b>Подумай: чому для додавання нотатки не потрібен стан FSM, а для правки — потрібен?</b></summary>

Додавання — це будь-який текст, тож боту не треба нічого пам'ятати. Для правки бот мусить пам'ятати
між двома повідомленнями, *яку* нотатку змінюємо. Це і є стан (`EditNote.text` + `note_id` у даних FSM).
Він у пам'яті процесу: перезапустив бота — незавершена правка забулася, а нотатки лишилися в API.

</details>

## 5. Відкрий `/docs`

Поки працює API, відкрий <http://127.0.0.1:8010/docs> — там чотири ендпоінти з описами. Сама сторінка `/docs`
ключа не просить, а от запити — так: у «Try it out» впиши ключ у поле `x-api-key`.

Справжній запуск (`NOTES_API_KEY=demo-key`, порт 8010) і `curl`:

```console
$ curl -i -s -X POST http://127.0.0.1:8010/api/notes -H 'X-API-Key: demo-key' -H 'Content-Type: application/json' -d '{"chat_id": 1001, "text": "Купити хліб"}'
HTTP/1.1 201 Created
date: Thu, 10 Dec 2026 10:13:23 GMT
server: uvicorn
content-length: 89
content-type: application/json
location: /api/notes/1

{"id":1,"chat_id":1001,"text":"Купити хліб","created_at":"2026-12-10T10:13:24"}

$ curl -s -X POST http://127.0.0.1:8010/api/notes -H 'X-API-Key: demo-key' -H 'Content-Type: application/json' -d '{"chat_id": 1001, "text": "Подзвонити мамі"}'
{"id":2,"chat_id":1001,"text":"Подзвонити мамі","created_at":"2026-12-10T10:13:24"}

$ curl -s 'http://127.0.0.1:8010/api/notes?chat_id=1001' -H 'X-API-Key: demo-key'
[{"id":2,"chat_id":1001,"text":"Подзвонити мамі","created_at":"2026-12-10T10:13:24"},{"id":1,"chat_id":1001,"text":"Купити хліб","created_at":"2026-12-10T10:13:24"}]

$ curl -s -X PATCH 'http://127.0.0.1:8010/api/notes/1?chat_id=1001' -H 'X-API-Key: demo-key' -H 'Content-Type: application/json' -d '{"text": "Купити хліб і молоко"}'
{"id":1,"chat_id":1001,"text":"Купити хліб і молоко","created_at":"2026-12-10T10:13:24"}

$ curl -s -X PATCH 'http://127.0.0.1:8010/api/notes/1?chat_id=2002' -H 'X-API-Key: demo-key' -H 'Content-Type: application/json' -d '{"text": "чужа"}'
{"detail":"нотатки 1 немає"}

$ curl -i -s -X DELETE 'http://127.0.0.1:8010/api/notes/2?chat_id=1001' -H 'X-API-Key: demo-key'
HTTP/1.1 204 No Content
date: Thu, 10 Dec 2026 10:13:23 GMT
server: uvicorn

$ curl -s 'http://127.0.0.1:8010/api/notes?chat_id=1001'
{"detail":"потрібен заголовок X-API-Key"}

$ curl -s 'http://127.0.0.1:8010/api/notes?chat_id=1001' -H 'X-API-Key: wrong'
{"detail":"ключ не підходить"}
```

Зверни увагу:

- `201` і заголовок `location` — де тепер живе нова нотатка;
- список — спершу найновіші;
- чат 2002 намагався змінити нотатку чату 1001 — `404`, ніби її немає (а не `403`: не підказуємо, що вона існує);
- `DELETE` — `204` без тіла;
- без ключа — `401`, з чужим ключем — `403`;
- `created_at` — час UTC; SQLite не зберігає часовий пояс, тому в рядку його немає.

<details>
<summary><b>Подумай: чому `chat_id` в адресі (`?chat_id=`), а не береться з ключа?</b></summary>

Ключ один на весь бот — він каже «це наш бот», а не «це Олена». Чий чат — знає лише бот (від Telegram),
тож він передає `chat_id` у кожному запиті. Тому API й не можна відкривати без ключа: інакше `chat_id`
міг би підставити хто завгодно.

</details>

## 6. Тести без мережі

```bash
pytest -q
```

- `test_api.py` — API через `httpx.ASGITransport` (без сервера): CRUD, `Location`, чужий чат → `404`,
  без ключа → `401`, чужий ключ → `403`, `422` на порожній чи задовгий текст.
- `test_bot.py` — бот проти `telegram_twin.py` (локальний двійник Telegram Bot API на 127.0.0.1) і справжнього
  API через `ASGITransport`: збереження тексту, список, правка, скасування, видалення, «API недоступний».

## Що далі

Тут свідомо немає майже нічого: ні міграцій (лише `create_all`), ні Redis, ні мовної моделі, ні JWT, ні Docker.
Великий бот книги — бот новин із кроку 9 — тримає ту саму ідею «бот — клієнт API», але додає те, без чого
справжній сервіс не живе: міграції Alembic, ролі й токени, ліміти запитів, сповіщення підписникам, webhook
замість polling. Почни з розділу «Telegram-бот» кроку 9 — тепер ти вже знаєш, на чому він стоїть.

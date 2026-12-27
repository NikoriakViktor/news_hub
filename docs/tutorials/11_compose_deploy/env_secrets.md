---
title: "Docker Compose .env: секрети, знак $ і лапки"
description: "Як зберігати секрети для Docker Compose у файлі .env: обов'язкові змінні, значення за замовчуванням, чому знак долара псує пароль і права на файл."
---

# Docker Compose .env: секрети, знак $ і лапки

**Коротко.** Секрети тримай у `.env` поруч із `docker-compose.yml`, а в git клади лише `.env.example` без значень. Обов'язкову змінну запиши як `${VAR:?текст}`: без неї Compose не стартує. Значення зі знаком `$`, як-от хеш bcrypt, бери в одинарні лапки, інакше Compose його обріже.

> Крок 11 · розділ 3 з 6. Код: [`.env.example`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/.env.example), [`news_hub/security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/news_hub/security.py), [`tests/unit/test_security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/tests/unit/test_security.py).
> Теорія: [`$` у `.env`](../../02_typing_and_pydantic/settings.md#dollar). Приклад для запуску: [`examples/compose_deploy/dollar.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/dollar.sh).

> **Що ти винесеш з цього розділу.** Ти навчишся тримати паролі й ключі поза git і поза образом, а обов'язкові змінні — робити справді обов'язковими. Ти побачиш, як один символ `$` у хеші пароля тихо псує значення по дорозі до контейнера, і як перевірка при старті перетворює цю тиху поломку на зрозуміле повідомлення.

## Задача { #task }

Стек з [розділу 1](startup_order.md) потребує секретів: пароль бази, хеш пароля адміна, секрет JWT, токен бота. Вони мають потрапити в контейнери, але **не в git** і не в образ. І те, що потрапило, має бути саме тим, що записали, до останнього символу.

??? question "Подумай: ти записав у файл хеш пароля адміна, і застосунок стартував без жодної помилки. Чи означає це, що в контейнер потрапив саме той хеш?"
    Ні. Між файлом і процесом є посередник — Compose, і він **змінює** значення, якщо бачить у них `$`. Застосунок отримує рядок, який виглядає як хеш, і стартує. А вхід адміна ламається лише тоді, коли Дмитро спробує увійти. Нижче — як саме це стається і як зробити, щоб застосунок не стартував з зіпсованим значенням.

## Ідея: шаблон листа з полями для підстановки { #idea }

Уяви шаблон листа для розсилки: «Шановний $імʼя, ваше замовлення $номер…». Програма розсилки бачить `$` і підставляє на це місце значення. Якщо значення немає — підставляє порожнечу.

Тепер уяви, що в листі треба надрукувати ціну «$20». Програма розсилки побачить `$20` і спробує щось підставити. Щоб надрукувати `$` як є, текст треба взяти в «лапки, що кажуть: не підставляй».

`.env` для Compose — саме такий шаблон. Compose читає кожне значення і підставляє `$змінні`. Хеш bcrypt — `$2b$12$…` — для Compose виглядає як текст з полями для підстановки. **Одинарні лапки** — це «друкуй як є».

## Зміна 1: `.env` поза git, обов'язкові змінні { #env-file }

Усі змінні стеку перелічено в `.env.example` — він у git, значень у ньому немає. Справжній `.env` створюють з нього і тримають лише локально й на сервері:

```bash title=".env.example (початок)"
# Скопіюй у .env і заповни: cp .env.example .env    (.env — у .gitignore і .dockerignore)
# Compose читає .env сам: і для ${ЗМІННИХ} у docker-compose.yml, і як env_file для api/bot.
# Значення з `$` (bcrypt-хеш) — ЛИШЕ в одинарних лапках: без лапок Compose підставить $змінні й зіпсує хеш.

# PostgreSQL. Пароль — без символів @ : / ? # (він стає частиною URL); згенерувати:
#   python -c "import secrets; print(secrets.token_urlsafe(24))"
POSTGRES_DB=news_hub
POSTGRES_USER=news
POSTGRES_PASSWORD=

# Адмін news_hub (крок 8): рядки дає python -m news_hub.security — уже з одинарними лапками
ADMIN_USERNAME=admin
ADMIN_PASSWORD_HASH=
JWT_SECRET=
```

Далі в ньому — ліміт невдалих входів на одне ім'я, `WEBHOOK_SECRET`, налаштування LLM, змінні Telegram і бота, `HTTP_PORT=80`, закоментовані `EDGE_SUBNET` і `NGINX_IP` і `DOCS_ENABLED`:

```bash title=".env.example (фрагменти)"
# Невдалих входів під одним іменем (з усіх адрес разом), після яких вхід закрито на вікно (секунд)
LOGIN_FAIL_LIMIT=20
LOGIN_FAIL_WINDOW=900

# Telegram (крок 9), необов'язково: без BOT_TOKEN бота немає
BOT_TOKEN=
# id адмінів у Telegram через кому (🛠 Адмін, /scrape). Працює лише разом з адміном вище (JWT_SECRET і хеш пароля):
# бот сам підписує короткі токени цим JWT_SECRET — пароль адміна боту не потрібен
BOT_ADMIN_IDS=
TELEGRAM_WEBHOOK_URL=
TELEGRAM_WEBHOOK_SECRET=
TELEGRAM_API_URL=

# Порт nginx на сервері
HTTP_PORT=80

# Мережа edge (nginx ↔ api). Типово 172.28.0.0/24 і nginx на 172.28.0.10. Docker пише «Pool overlaps with
# other one on this address space» — ця підмережа на машині зайнята: взяти іншу, NGINX_IP — адреса з неї
#EDGE_SUBNET=10.231.9.0/24
#NGINX_IP=10.231.9.10

# /docs, /redoc і /openapi.json на сервері (Compose за замовчуванням — false)
DOCS_ENABLED=false
```

Майже всі вони необов'язкові: без ключа LLM аналіз відповідає `503`, без `BOT_TOKEN` бота немає. `LOGIN_FAIL_*` — лічильник невдач на ім'я з [кроку 8](../08_security/admin_jwt.md#login-lockout). Коментар над `BOT_ADMIN_IDS` — не формальність: `BOT_ADMIN_IDS` без `JWT_SECRET` і `ADMIN_PASSWORD_HASH` зупиняє старт `api` і `bot` ([крок 9](../09_telegram_bot/polling_webhook.md#bot-admins)).

**Compose читає `.env` поруч із `docker-compose.yml` двічі:**

1. для `${ЗМІННИХ}` у самому `docker-compose.yml` (`${POSTGRES_PASSWORD}`, `${HTTP_PORT:-80}`);
2. як `env_file: .env` — змінні середовища процесу в контейнерах `migrate`, `api`, `bot`.

І в обох випадках діють ті самі правила підстановки `$`. Це важливо нижче.

### Обов'язкова змінна: `${VAR:?…}` { #required }

Пароль бази тепер не у файлі, а обов'язковий:

```yaml
POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?задай POSTGRES_PASSWORD у .env}
```

??? question "Подумай: ти скопіював `.env.example` у `.env` і забув вписати пароль. Що краще: щоб стек запустився з порожнім паролем, чи щоб не запустився?"
    Щоб не запустився — і сказав чому. Порожній пароль бази — або база, до якої може підключитися будь-хто в мережі, або незрозуміла помилка автентифікації десь у журналі `migrate`. Повідомлення «задай POSTGRES_PASSWORD у .env» до запуску першого контейнера економить пів години пошуків.

Перевірка: `.env` — щойно скопійований `.env.example`, пароль порожній:

```text
$ cp .env.example .env && docker compose config > /dev/null; echo "exit=$?"
Error while interpolating x-app.environment.DATABASE_URL: required variable POSTGRES_PASSWORD is missing a value: задай POSTGRES_PASSWORD у .env
exit=1
```

Запис `${…}` у Compose буває трьох видів, і різниця між ними — у тому, що стається, коли змінної немає або вона порожня:

- `${VAR}` — порожній рядок і попередження. Запуск продовжується з порожнім значенням.
- `${VAR:-news}` — значення за замовчуванням `news`. Так задано `POSTGRES_USER` і `HTTP_PORT`.
- `${VAR:?текст}` — помилка з цим текстом, нічого не запускається. Так задано пароль бази.

Пароль бази стає частиною `DATABASE_URL` (`postgresql+asyncpg://news:<пароль>@postgres:5432/…`), тому в ньому не має бути `@ : / ? #` — вони мають у URL свій зміст. Звідси `secrets.token_urlsafe`, що дає лише літери, цифри, `-` і `_`.

### Безпечне значення за замовчуванням: `DOCS_ENABLED` { #docs-enabled }

**`DOCS_ENABLED` — у `docker-compose.yml`, не лише в `.env`.** Локально (`fastapi dev` без змінної) `/docs` працює, як і в усіх попередніх кроках. Сервер — інша справа: Swagger і `/openapi.json` — повна карта ендпоінтів для будь-кого в інтернеті. Тому Compose вимикає їх для `api` сам, навіть якщо рядка в `.env` немає:

```yaml title="docker-compose.yml (фрагмент)"
  api:
    environment:
      <<: *app-env
      FORWARDED_ALLOW_IPS: ${NGINX_IP:-172.28.0.10}
      # /docs і /openapi.json на сервері — карта всіх ендпоінтів для будь-кого; увімкнути: DOCS_ENABLED=true у .env
      DOCS_ENABLED: ${DOCS_ENABLED:-false}
```

`${DOCS_ENABLED:-false}` — значення з `.env`, а якщо його немає — `false`. Безпечне значення — за замовчуванням; щоб увімкнути документацію на сервері, треба написати `DOCS_ENABLED=true` свідомо. Перевірка — у smoke-тесті [кроку 12](../12_ci_cd/what_to_check.md): `/docs` через nginx → `404`.

## Спершу — простий bash { #plain-shell }

Перш ніж дивитись на Compose, подивимось, як `$` поводиться там, де ти його вже бачив, — у bash. Скрипт [`dollar.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/dollar.sh) присвоює змінній хеш bcrypt трьома способами:

```bash title="examples/compose_deploy/dollar.sh"
hash_unquoted() { X=$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq; echo "$X"; }
echo "без лапок:       [$(hash_unquoted)]"
X="$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq"
echo "подвійні лапки:  [$X]"
X='$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq'
echo "одинарні лапки:  [$X]  (${#X} символів)"
```

```text
$ bash examples/compose_deploy/dollar.sh
без лапок:       [b2]
подвійні лапки:  [b2]
одинарні лапки:  [$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq]  (60 символів)
```

??? question "Подумай: від 60 символів лишилось `b2`. Куди поділось решта?"
    bash прочитав `$2` як другий аргумент скрипта (його немає — порожньо), далі `b`, потім `$1` (перший аргумент — теж порожньо) і `2`, а `$ZxGuur…` — як змінну з таким іменем, якої теж немає. Лишилося `b` і `2`. Подвійні лапки не допомогли: в них bash теж підставляє `$`. Лише **одинарні** лапки кажуть «друкуй як є».

    Compose діє подібно, але не так само: позиційних аргументів у нього немає, тому `$2b` він не чіпає. Наслідки побачимо зараз.

## Проблема: `$` у хеші bcrypt { #dollar }

Рядки для адміна дає `python -m news_hub.security` (крок 8). Для перевірки цієї сторінки він видав:

```text
ADMIN_PASSWORD_HASH='$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq'
JWT_SECRET='…'                            ← 64 випадкові символи; тут не показуємо
```

(Це рядки одноразового перевірочного стеку; свої згенеруй самостійно. Чужий секрет JWT дає змогу випустити токен адміна, тому його не друкують навіть у книзі.)

Хеш bcrypt складається з трьох частин через `$`: `$2b` — алгоритм, `$12` — вартість (2¹² ітерацій), далі 53 символи солі й хешу. Що буде, якщо записати хеш у `.env` **без лапок**? `docker compose config` показує, що отримає контейнер:

```text
$ grep HASH .env
ADMIN_PASSWORD_HASH=$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq
$ docker compose config | grep -E "warn|ADMIN_PASSWORD_HASH"
level=warning msg="The \"ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq\" variable is not set. Defaulting to a blank string."
      ADMIN_PASSWORD_HASH: $$2b$$12
```

(Попередження Compose друкує по разу на кожен сервіс, що читає `.env`, — тут залишено одне.)

Compose прочитав `$ZxGuur…` як змінну: ім'я триває до першого символу, що не літера, цифра чи `_`, а в цій солі таких символів немає — тож змінною стало все до кінця рядка. Такої змінної немає — Compose підставив порожнечу. `$2b` і `$12` вціліли: ім'я змінної не може починатися з цифри. У виводі `config` `$$` — це запис одного `$`. Отже, контейнер отримав `$2b$12` — 6 символів замість 60.

??? question "Подумай: а якщо в солі трапиться `.` або `/` (вони там бувають)? Що тоді лишиться від хешу?"
    Більше, але все одно не все. Ім'я змінної закінчиться на першій `.` чи `/`, і зникне лише шматок від `$` до цього символу. Наприклад, у хеші `$2b$12$pVoAkKpIgbdK5I.noUozvud…` зникає `$pVoAkKpIgbdK5I`, і лишається `$2b$12.noUozvud…` — 45 символів замість 60. Скільки саме зникне, залежить від випадкової солі. Тому помилку легко пропустити: інколи хеш «майже цілий».

З одинарними лапками — нічого не підставлено:

```text
$ docker compose config | grep ADMIN_PASSWORD_HASH      # ADMIN_PASSWORD_HASH='$2b$12$…' у .env
      ADMIN_PASSWORD_HASH: $$2b$$12$$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq
```

Підсумуймо, як різні інструменти поводяться з лапками й `$`:

- **`export X='…'` у bash** — лапки знімає; в одинарних `$` не підставляє, у подвійних і без лапок — підставляє.
- **`.env` для Compose** — так само: лапки знімає; в одинарних не підставляє, у подвійних і без лапок — підставляє.
- **`docker run --env-file` (крок 10)** — інакше: лапки **лишає** як частину значення, а `$` не підставляє зовсім.

Тому `python -m news_hub.security` друкує рядки в одинарних лапках (для shell і Compose), а з `--env-file` — без лапок (для `docker run --env-file`, де лапки стали б частиною значення).

## Зміна 2: обрізаний хеш зупиняє старт { #startup-check }

У кроці 8 `load_admin_settings` перевіряв лише, що хеш «починається з `$2`». Обрізаний хеш `$2b$12` цю перевірку проходив, застосунок стартував, а вхід адміна падав з `500` — **під час роботи**, на першому ж запиті Дмитра, а не при запуску.

??? question "Подумай: що краще перевіряти — «рядок починається з `$2`» чи «рядок має точний формат хешу bcrypt»? Чому перша перевірка взагалі здавалася достатньою?"
    Перша захищає від однієї помилки: у змінну вписали сам пароль, а не хеш. Від неї вона справді захищає. Але обрізаний хеш теж «починається з `$2`». Точний формат (`$2b$`, дві цифри вартості, `$`, рівно 53 символи з алфавіту bcrypt) не пропускає ні пароль, ні обрізок, ні хеш з хвостом.

Тепер — повний формат:

```python title="news_hub/security.py (фрагмент)"
BCRYPT_HASH = re.compile(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}")     # $2b$12$ + сіль і хеш (22 + 31)
...
    if not BCRYPT_HASH.fullmatch(password_hash):
        # Крок 11: не лише «починається з $2» — Compose підставляє $змінні в .env без лапок, і обрізаний
        # хеш «$2b$12» проходив цю перевірку, а вхід відповідав 500. Тепер — помилка при старті.
        raise RuntimeError("ADMIN_PASSWORD_HASH — bcrypt-хеш ($2b$12$ + 53 символи), а не пароль і не обрізаний "
                           "рядок; у .env для Compose — в одинарних лапках; згенеруй: python -m news_hub.security")
```

`fullmatch`, а не `match`: увесь рядок має бути хешем, без хвостів і без нестачі. Повідомлення одразу каже, що виправити: одинарні лапки й команда, що згенерує правильні рядки. І тест на саме цей випадок:

```python title="tests/unit/test_security.py (фрагмент)"
def test_truncated_hash_fails_at_startup() -> None:
    """Крок 11: Compose підставляє `$змінні` у .env без лапок — від хешу лишається «$2b$12».

    Раніше це проходило перевірку «починається з $2», застосунок стартував, а вхід адміна відповідав 500.
    """
    full = bcrypt_hash("s3cret")
    truncated = full[:6]                                              # "$2b$04" — як після підстановки
    with pytest.raises(RuntimeError, match="одинарних лапках"):
        load_admin_settings({"JWT_SECRET": SECRET, "ADMIN_PASSWORD_HASH": truncated})
    assert load_admin_settings({"JWT_SECRET": SECRET, "ADMIN_PASSWORD_HASH": full}) is not None
```

Як хеш проходить шлях від `.env` до перевірки:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. рядок у .env"]
        direction LR
        A1{"в одинарних<br>лапках?"} -- "так" --> B1["60 символів<br>як записано"]
        A1 -- "ні" --> C1["$ZxGuur…<br>→ порожньо"]
    end
    subgraph S2 ["2. змінна в контейнері api"]
        direction LR
        A2["$2b$12$ZxGu…yebq<br>або $2b$12"]
    end
    subgraph S3 ["3. load_admin_settings при старті"]
        direction LR
        A3{"BCRYPT_HASH<br>.fullmatch?"} -- "так" --> B3["AdminSettings<br>API стартує"]
        A3 -- "ні" --> C3["RuntimeError<br>startup failed"]
    end
    S1 --> S2 --> S3

    class A1,A3 decision
    class B1,B3 success
    class C1 warning
    class C3 error
    class A2 step
```

## Результат { #result }

```text
$ pytest -q tests/unit/test_security.py tests/integration/test_telegram_webhook.py
35 passed in 2.21s
```

І наживо: той самий `.env` без лапок, `docker compose up -d --wait`:

```text
 Container nh11book-postgres-1  Healthy
 Container nh11book-redis-1  Healthy
 Container nh11book-migrate-1  Exited
 Container nh11book-api-1  Error
dependency failed to start: container nh11book-api-1 is unhealthy
$ echo $?
1

$ docker compose logs --no-log-prefix api | grep -E "RuntimeError|startup failed" | tail -2
RuntimeError: ADMIN_PASSWORD_HASH — bcrypt-хеш ($2b$12$ + 53 символи), а не пароль і не обрізаний рядок; у .env для Compose — в одинарних лапках; згенеруй: python -m news_hub.security
ERROR:    Application startup failed. Exiting.

$ docker compose ps api --format '{{.Service}} {{.Status}}'
api Up Less than a second (health: starting)      ← restart: unless-stopped, перезапуск по колу
```

Помилка — при запуску, з поясненням, що виправити, і до першого користувача. Повернули лапки — `up -d --wait` знову зелений, `/health/ready` → `{"status":"ok","checks":{"database":"ok","redis":"ok"}}`.

??? question "Подумай: `api` перезапускається по колу, а `nginx` так і не стартував. Це погано чи добре?"
    Добре. nginx чекає `api` з `service_healthy`, і без здорового API йому нічого показувати. Користувачі отримують «з'єднання відхилено», а не сайт, у якому не працює вхід. А `up --wait` повертає код 1 — той, хто оновлював сервер, одразу бачить, що оновлення не вдалося, і йде в `logs api`.

## Права на `.env` і де він живе { #where }

- `.env` — у `.gitignore` (новий файл кроку, разом з `backups/`) і в `.dockerignore`: в образ він не потрапляє ніколи, змінні приходять лише під час запуску.
- На сервері — `chmod 600 .env`: читати може лише власник ([Деплой](deploy.md#server)).
- Що в контейнері, видно будь-кому з доступом до Docker: `docker compose exec api env`, `docker inspect`. Доступ до Docker на сервері — фактично root, тому його мають лише довірені.

## Правило { #rule }

!!! tip "Правило"
    Секрети — у `.env` поза git, обов'язкові — через `${VAR:?пояснення}`. Значення з `$` — в одинарних лапках. І **перевіряй при старті**, що прийшло саме те, що очікуєш (повний формат, довжина), — тоді зіпсоване значення зупиняє запуск, а не ламає роботу.

**Документація:** [Compose interpolation](https://docs.docker.com/reference/compose-file/interpolation/), [змінні середовища в Compose](https://docs.docker.com/compose/how-tos/environment-variables/).

## Підсумок { #summary }

- `.env.example` — у git, без значень; `.env` — лише локально й на сервері, у `.gitignore` і `.dockerignore`, на сервері з правами 600.
- Compose читає `.env` двічі: для `${…}` у `docker-compose.yml` і як змінні контейнерів — і обидва рази підставляє `$змінні`.
- `${VAR:?текст}` робить змінну обов'язковою, `${VAR:-значення}` дає безпечне значення за замовчуванням (`DOCS_ENABLED=false`).
- Хеш bcrypt без лапок Compose ріже до `$2b$12` або до «майже цілого» рядка; одинарні лапки зберігають його.
- Перевірка повного формату при старті (`BCRYPT_HASH.fullmatch`) перетворює тиху поломку входу на `RuntimeError` з поясненням ще до першого користувача.

## Перевір себе { #self-check }

1. Чим `${VAR}`, `${VAR:-x}` і `${VAR:?x}` відрізняються, коли змінної немає?
2. Чому пароль бази генерують `secrets.token_urlsafe`, а не будь-якими символами?
3. У `.env` без лапок `ADMIN_PASSWORD_HASH=$2b$12$abc…`. Що отримає застосунок і що він зробить?
4. Чому `python -m news_hub.security --env-file` друкує рядки без лапок?

??? success "Відповіді"
    1. `${VAR}` — порожній рядок і попередження; `${VAR:-x}` — значення `x`; `${VAR:?x}` — помилка з текстом `x`, нічого не запускається.
    2. Пароль стає частиною `DATABASE_URL`, а `@ : / ? #` мають у URL свій зміст. `token_urlsafe` дає лише літери, цифри, `-` і `_`.
    3. Compose підставить порожнечу замість `$abc…` (до першого `.` чи `/` або до кінця рядка) з попередженням `variable is not set`. Застосунок отримає обрізаний хеш, `BCRYPT_HASH.fullmatch` не пройде — `RuntimeError` при старті, `api` unhealthy. У кроці 10 (перевірка «починається з `$2`») застосунок стартував, а вхід відповідав `500`.
    4. `docker run --env-file` (крок 10) лапок не знімає: вони стали б частиною значення, і хеш почався б з `'`.

**Далі:** [FastAPI не стартує через зовнішній сервіс: як виправити](external_services.md) — що, коли недоступний не наш сервіс, а Telegram.

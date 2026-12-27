---
title: "Бекап PostgreSQL у Docker: pg_dump і відновлення"
description: "Як зробити бекап PostgreSQL у Docker Compose: скрипт з pg_dump і gzip, чому без pipefail архів порожній, відновлення через psql і перевірка бекапу."
---

# Бекап PostgreSQL у Docker: pg_dump і відновлення

**Коротко.** Для бекапу запусти `pg_dump` усередині контейнера бази через `docker compose exec` і стисни результат. У скрипті обов'язково напиши `set -euo pipefail`, інакше після збою лишиться порожній архів, схожий на справжній. Бекап вважай готовим лише після пробного відновлення.

> Крок 11 · розділ 6 з 6. Код: [`scripts/backup.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/scripts/backup.sh), [`scripts/restore.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/scripts/restore.sh). Приклад для запуску: [`examples/compose_deploy/pipefail.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/pipefail.sh).

> **Що ти винесеш з цього розділу.** Ти напишеш скрипт бекапу, який за будь-якої помилки повертає ненульовий код і не лишає «успішного» порожнього архіву. Ти зрозумієш, навіщо `set -euo pipefail`, тимчасовий файл і `trap`. І ти пройдеш повний цикл «бекап → аварія → відновлення» на справжньому стеку, бо бекап, з якого не відновлювались, — ще не бекап.

## Задача { #task }

Дані News Hub живуть у томі `pgdata`. Том переживає перезапуск і оновлення контейнерів, але не переживе `docker compose down -v`, помилковий `DELETE /api/news`, зламаний диск чи невдалу міграцію.

Потрібна копія бази, яку можна зробити однією командою (і щоночі з cron), — і, головне, **з якої реально відновлюються**.

??? question "Подумай: щоночі cron запускає скрипт бекапу, у папці з'являється новий файл. Через три місяці база зникла. Що може піти не так при відновленні, хоча бекапи «робились»?"
    Багато чого. Файли можуть бути порожніми: `pg_dump` падав (база була недоступна, змінився пароль), а архіватор однаково створював файл. Дамп може не відновлюватися поверх наявної бази через конфлікти таблиць. Скрипт відновлення ніхто ніколи не запускав. А диск з бекапами міг померти разом з базою. Нижче — як закрити кожну з цих дір.

## Ідея: фото документів і перевірка, що вони читаються { #idea }

Уяви, що ти фотографуєш паспорт на випадок втрати. Якщо камера заблокована, телефон однаково зберігає чорний кадр з правильною назвою файлу і датою. Ти бачиш у галереї «фото паспорта, 15 березня» — і спокійний. Доки не знадобиться.

Надійний бекап — це три звички:

- **перевіряти, що знімок справді вдався**, а не лише що з'явився файл. У нас: `set -euo pipefail` — збій `pg_dump` дає помилку всього скрипта;
- **не лишати чорних кадрів з правильною назвою**. У нас: тимчасовий файл і `mv` лише після успіху, `trap` прибирає недописане;
- **час від часу відкривати фото й читати**. У нас: відновлення на копії стеку і перевірка даних.

## Спершу — простий bash { #plain-shell }

Конвеєр `pg_dump | gzip > файл` має пастку, яку легко пропустити. Скрипт [`pipefail.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/pipefail.sh) замінює `pg_dump` функцією, що падає так само, як `pg_dump` з недоступною базою:

```bash title="examples/compose_deploy/pipefail.sh"
cd "$(mktemp -d)"
fake_pg_dump() { echo "pg_dump: connection refused" >&2; return 1; }

fake_pg_dump | gzip > without.sql.gz
echo "без pipefail:  код конвеєра $?, файл $(stat -c %s without.sql.gz) байт — «успішний» порожній бекап"

set -o pipefail
fake_pg_dump | gzip > with.sql.gz
echo "з pipefail:    код конвеєра $?"
```

```text
$ bash examples/compose_deploy/pipefail.sh
pg_dump: connection refused
без pipefail:  код конвеєра 0, файл 20 байт — «успішний» порожній бекап
pg_dump: connection refused
з pipefail:    код конвеєра 1
```

??? question "Подумай: `pg_dump` упав. Чому без `pipefail` код усього конвеєра — `0`?"
    Без `pipefail` код конвеєра — це код **останньої** команди. Остання — `gzip`, а вона чесно стиснула порожній вхід у 20-байтовий архів і завершилась успішно. Cron бачить `0`, у папці з'являється файл з правильною датою. З `pipefail` код конвеєра — код першої команди, що впала, тобто `1`.

    Але навіть з `pipefail` файл `with.sql.gz` **лишився на диску** — порожній. Від цього захищає тимчасовий файл і `trap` у скрипті кроку.

## Зміна: `backup.sh` { #backup }

```bash title="scripts/backup.sh"
#!/usr/bin/env bash
# Бекап бази news_hub з контейнера PostgreSQL. Крок 11.
#   ./scripts/backup.sh [папка]          → backups/news_hub-20260928-101500.sql.gz
# На сервері — щоночі з cron:  15 3 * * *  cd /srv/news_hub && ./scripts/backup.sh >> backups/backup.log 2>&1
set -euo pipefail        # pipefail: без нього впалий pg_dump дав би «успішний» порожній архів

cd "$(dirname "$0")/.."
dir="${1:-backups}"
mkdir -p "$dir"
file="$dir/news_hub-$(date +%Y%m%d-%H%M%S).sql.gz"
trap 'rm -f "$file.tmp"' EXIT                   # впало посередині — недописаного файлу не лишаємо

# --clean --if-exists: у дампі є DROP перед CREATE — відновлення працює і поверх наявної бази
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' \
    | gzip > "$file.tmp"
mv "$file.tmp" "$file"
echo "бекап: $file ($(du -h "$file" | cut -f1))"
```

Пройдімо рядок за рядком.

**`set -euo pipefail`.** Три запобіжники разом. `-e` — зупинитись на першій команді з ненульовим кодом. `-u` — неоголошена змінна є помилкою (одруківка в імені не стане порожнім рядком). `pipefail` — код конвеєра <code>pg_dump &#124; gzip</code> — це код першої команди, що впала, як у прикладі вище.

**`cd "$(dirname "$0")/.."`.** Скрипт працює з будь-якої поточної папки: cron запускає його з домашньої, а `docker compose` має бачити `docker-compose.yml` і `.env`.

**`file.tmp`, потім `mv`.** Файл з правильним іменем з'являється лише тоді, коли дамп дописано повністю. `mv` у межах однієї папки — миттєва операція: файл або є цілий, або його немає.

**`trap 'rm -f "$file.tmp"' EXIT`.** Що б не сталося — успіх, помилка, `set -e` — при виході з скрипта тимчасовий файл видаляється. Порожніх «бекапів» не лишається.

**`exec -T`.** Без псевдотерміналу: вивід `pg_dump` іде в конвеєр байт у байт, без перетворення кінців рядків.

**`sh -c '… "$POSTGRES_USER" …'` в одинарних лапках.** Змінні розкриває shell **усередині** контейнера, де вони задані, — пароль і ім'я користувача не потрапляють у скрипт.

**`--clean --if-exists --no-owner`.** У дампі `DROP … IF EXISTS` перед кожним `CREATE` — відновлювати можна поверх наявної бази; без прив'язки до власника.

## Зміна: `restore.sh` { #restore }

```bash title="scripts/restore.sh"
#!/usr/bin/env bash
# Відновити базу news_hub з бекапу. Крок 11.   ./scripts/restore.sh backups/news_hub-….sql.gz
# Поточні дані в базі буде ЗАМІНЕНО даними з бекапу.
set -euo pipefail

cd "$(dirname "$0")/.."
if [[ $# -ne 1 || ! -f "$1" ]]; then
    echo "usage: scripts/restore.sh BACKUP.sql.gz" >&2
    exit 2
fi

gunzip -c "$1" | docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -q -o /dev/null'
docker compose exec -T redis redis-cli FLUSHDB > /dev/null     # кеш стрічки й статистики — від старих даних
echo "відновлено з $1"
```

- **Перевірка аргументу** — без файлу скрипт не робить нічого, а пояснює, як його викликати, і повертає `2` (звична для «неправильно викликали»).
- **`-v ON_ERROR_STOP=1`** — перша помилка SQL зупиняє `psql` з кодом ≠ 0, а не йде далі, ніби нічого не сталося. Уже виконані команди лишаються в базі; щоб відновлення було «все або нічого», додай до `psql` ще `--single-transaction`.

??? question "Подумай: навіщо після відновлення бази очищати Redis? Там же немає новин."
    Там є кеш стрічки й статистики з кроку 4: відповіді `GET /api/news` і `GET /api/news/stats`, збережені на 60 секунд. Вони пораховані від даних **до** відновлення. Без `FLUSHDB` API ще якийсь час віддавав би стару картину — наприклад, стрічку без новин після «аварії», хоча база вже повна.

Покроково — що відбувається з `backup.sh`, коли база недоступна:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. конвеєр"]
        direction LR
        A1["docker compose exec<br>pg_dump"] --> B1["gzip<br>→ file.tmp"]
    end
    subgraph S2 ["2. код конвеєра"]
        direction LR
        A2{"pipefail:<br>pg_dump = 0?"}
    end
    subgraph S3 ["3. результат"]
        direction LR
        C3["mv file.tmp file<br>echo бекап"]
        D3["set -e: вихід, код 1<br>trap: rm file.tmp"]
    end
    S1 --> S2
    A2 -- "так" --> C3
    A2 -- "ні" --> D3

    class A1,B1 step
    class A2 decision
    class C3 success
    class D3 error
```

## Результат: бекап → «аварія» → відновлення { #result }

Новини зібрано зі знімка (`POST /api/scrape` з `{"source": "snapshot"}` — 168 штук), потім:

```text
$ curl localhost:8091/api/news/count
{"count":168}
$ ./scripts/backup.sh
бекап: backups/news_hub-20261216-111837.sql.gz (24K)

$ curl -X DELETE localhost:8091/api/news -H "Authorization: Bearer $TOKEN"      # «аварія»
$ curl localhost:8091/api/news/count
{"count":0}

$ ./scripts/restore.sh backups/news_hub-20261216-111837.sql.gz
відновлено з backups/news_hub-20261216-111837.sql.gz
$ curl localhost:8091/api/news/count
{"count":168}
```

Без аргументу:

```text
$ ./scripts/restore.sh; echo "код: $?"
usage: scripts/restore.sh BACKUP.sql.gz
код: 2
```

Бекап, коли база не працює:

```text
$ docker compose stop postgres && ./scripts/backup.sh; echo "код: $?"
 Container nh11book-postgres-1  Stopped
service "postgres" is not running
код: 1
$ ls backups/
news_hub-20261216-111837.sql.gz          ← лише попередній, жодного порожнього файлу
```

Порівняй з [простим bash](#plain-shell): там без `pipefail` впалий дамп дав код 0 і 20-байтовий архів. Тут — код 1 для cron і жодного файлу, якому можна помилково довіритися.

!!! note "Ім'я проєкту Compose"
    Скрипти викликають `docker compose exec` без `-p`, тож працюють зі стеком з ім'ям `news_hub` (ключ `name:` у
    `docker-compose.yml`). Якщо стек запущено з іншим ім'ям (`docker compose -p …`), задай його й для скриптів:
    `COMPOSE_PROJECT_NAME=<ім'я> ./scripts/backup.sh` — так їх і запускали для цієї сторінки.

## На сервері { #server }

```bash
crontab -e
# щоночі о 03:15 — рядок з коментаря backup.sh; шлях — папка стеку на сервері (за розділом про деплой — ~/news_hub/steps/11_compose_deploy)
15 3 * * *  cd /srv/news_hub && ./scripts/backup.sh >> backups/backup.log 2>&1
```

- `backups/` — у `.gitignore`: дампи бази в git не потрапляють. І в `.dockerignore` — в образ теж.
- Файл бекапу — **ще й на інший сервер** чи в об'єктне сховище: диск може вмерти разом з базою.
- Старі бекапи прибирати: скрипт кроку їх не видаляє.
- Періодично — відновлення на копії стеку (інше ім'я проєкту, інший `HTTP_PORT`) і перевірка даних, як вище.

??? question "Подумай: `>> backups/backup.log 2>&1` у рядку cron. Що туди потрапить у ніч, коли база впала, і хто це прочитає?"
    Туди потрапить `service "postgres" is not running` (це `stderr`, тому й `2>&1`). Але сам журнал ніхто не читає, поки не трапиться біда. Код 1 від скрипта — сигнал, на який можна повісити сповіщення (лист, повідомлення в Telegram) — наприклад, `./scripts/backup.sh || curl …`. Скрипт кроку цього не робить, але чесний код виходу — те, без чого таке сповіщення неможливе.

## Правило { #rule }

!!! tip "Правило"
    Бекап, з якого жодного разу не відновлювались, — не бекап. Скрипт бекапу — з `set -euo pipefail` і тимчасовим файлом, щоб збій давав код ≠ 0 і **жодного** «успішного» порожнього архіву. Після відновлення — очистити кеш, що зберігся від старих даних.

**Документація:** [`pg_dump`](https://www.postgresql.org/docs/16/app-pgdump.html), [`psql`](https://www.postgresql.org/docs/16/app-psql.html).

## Підсумок { #summary }

- Том `pgdata` переживає перезапуск, але не `down -v`, помилковий `DELETE` чи зламаний диск.
- Без `pipefail` код конвеєра — код `gzip`; впалий `pg_dump` дає «успішний» 20-байтовий архів.
- Тимчасовий файл, `mv` після успіху й `trap … EXIT` — файл з іменем бекапу з'являється лише цілим.
- `--clean --if-exists` у дампі й `ON_ERROR_STOP=1` у `psql` — відновлення поверх наявної бази із зупинкою на першій помилці; після нього — `FLUSHDB` для кешу.
- Перевірка бекапу — відновлення: у перевірці 168 → `DELETE` → 0 → `restore.sh` → 168.

## Перевір себе { #self-check }

1. Чому без `pipefail` скрипт бекапу «успішний», коли база недоступна?
2. Навіщо `$file.tmp` і `mv`, якщо є `pipefail`?
3. Що зробить `restore.sh` без аргументу і з яким кодом?
4. Що перевірити після кожного бекапу?

??? success "Відповіді"
    1. Код конвеєра без `pipefail` — код останньої команди, `gzip`, а вона успішно стискає порожній вхід.
    2. `pipefail` дає правильний код, але файл, у який писав `gzip`, однаково з'являється. Тимчасовий файл і `trap` гарантують, що файл з іменем бекапу є лише тоді, коли дамп дописано повністю.
    3. Надрукує `usage: scripts/restore.sh BACKUP.sql.gz` і завершиться з кодом 2, нічого не змінивши.
    4. Що з нього відновлюється: `restore.sh` на копії стеку й перевірка даних (`count`). Плюс копія файлу на інший сервер.

**Далі:** [Контрольна точка](checkpoint.md) — тести, практика, самоперевірка.

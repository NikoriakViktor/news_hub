---
title: "Деплой Docker Compose на VPS: сервер, firewall, HTTPS"
description: "Як розгорнути проєкт з Docker Compose на VPS: користувач і SSH-ключ, firewall, чому Docker обходить ufw, HTTPS, оновлення та простій, дві копії API."
---

# Деплой Docker Compose на VPS: сервер, firewall, HTTPS

**Коротко.** На сервері створи окремого користувача, увійди за SSH-ключем, відкрий порти 22, 80 і 443, завантаж проєкт через git і запусти `docker compose up -d --build --wait`. Не публікуй порти бази: Docker відкриває їх в обхід `ufw`. Для HTTPS візьми certbot або Caddy.

> Крок 11 · розділ 5 з 6. Код: [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/docker-compose.yml), [`docker-compose.dev.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/docker-compose.dev.yml), [`nginx/nginx.conf`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/nginx/nginx.conf).

> **Що ти винесеш з цього розділу.** Ти пройдеш шлях від порожнього сервера до відповіді `/health/ready`, відкривши назовні лише проксі. Ти побачиш, чому Docker обходить firewall і як цього уникнути. Ти поміряєш, скільки секунд сайт недоступний під час оновлення, і запустиш API у двох копіях так, щоб ліміт входу лишився один на обидві.

## Задача { #task }

Досі стек жив на твоєму комп'ютері. Тепер його треба перенести на сервер в інтернеті, де до нього стукає будь-хто: Олена з браузера, Telegram з webhook і боти, що перебирають паролі. Потрібно:

- відкрити назовні лише те, що потрібно;
- оновлювати стек після кожного `git pull` однією командою;
- коли треба, запускати API в кількох копіях.

!!! warning "Що тут перевірено, а що ні"
    Сервер — звичайний Linux з Docker (VPS за кілька доларів на місяць). Кроки самого сервера нижче (користувач,
    SSH, firewall, DNS, сертифікат) — стандартні, але **на справжньому сервері для цієї сторінки не виконувались**.
    Усе, що стосується самого стеку (`up --wait`, оновлення і простій, репліки, порти dev-файлу), перевірено
    локально тими самими командами — виводи нижче з цих запусків.

??? question "Подумай: на твоєму комп'ютері порт бази `5432` відкритий — і нічого страшного. Чому на сервері це небезпечно?"
    Комп'ютер удома зазвичай за роутером, і з інтернету до нього напряму не дістатися. Сервер має публічну адресу: його порти сканують боти цілодобово, і відкрита PostgreSQL отримає спроби підібрати пароль за лічені хвилини. На сервері кожен відкритий порт — це двері, які хтось обов'язково смикне.

## Ідея: ресторан переїжджає на справжню вулицю { #idea }

Доки ресторан працював «удома», двері можна було не замикати. На вулиці правила інші:

- **Вхід для гостей — один, парадний.** Решта дверей (комора, кухня) — зсередини, з вулиці їх не видно. У нас: назовні лише nginx на 80/443, база й Redis без `ports`.
- **Ключі — у сейфі, і ключ від сейфа лише в господаря.** У нас: `.env` з правами 600.
- **Ремонт без зачинення.** Поки міняють плитку на кухні, зал зачинено на кілька хвилин; щоб не зачиняти зовсім, потрібні дві кухні й черговість. У нас: оновлення дає кілька секунд простою, без простою — дві копії й перезапуск по черзі.
- **Другий кухар веде ту саму книгу замовлень.** Якщо кожен кухар записує замовлення у свій блокнот, гість отримає дві страви або жодної. У нас: дві копії API можливі, лише коли спільний стан (ліміти, кеш, задачі) — у Redis, а не в пам'яті процесу.

## Сервер: від порожньої машини до `/health/ready` { #server }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    S1["сервер: користувач deploy,<br>вхід лише за SSH-ключем"]
    S2["Docker Engine + Compose<br>firewall: 22, 80, 443"]
    S3["git clone"]
    S4[".env з .env.example<br>chmod 600 .env"]
    S5["docker compose up -d --build --wait"]
    S6{"curl /health/ready<br>→ 200?"}
    S7["DNS → IP сервера,<br>TLS: certbot чи Caddy"]
    S8["cron: scripts/backup.sh<br>щоночі"]
    S9["docker compose logs api"]
    S1 --> S2 --> S3 --> S4 --> S5 --> S6
    S6 -- "так" --> S7 --> S8
    S6 -- "ні" --> S9 --> S5

    class S1,S2,S3,S5 step
    class S4 warning
    class S6 decision
    class S7,S8 success
    class S9 error
```

```bash
# 1. на сервері (Ubuntu 24.04), від root один раз
adduser deploy && usermod -aG docker deploy      # група docker — фактично root: лише довіреним
# вхід за ключем; у /etc/ssh/sshd_config: PasswordAuthentication no
ufw allow OpenSSH && ufw allow 80,443/tcp && ufw enable

# 2. від deploy
git clone https://github.com/NikoriakViktor/news_hub.git ~/news_hub
cd ~/news_hub/steps/11_compose_deploy
cp .env.example .env && chmod 600 .env && nano .env
docker compose up -d --build --wait
curl localhost/health/ready
```

Пройдімо цей список.

**Користувач `deploy` у групі `docker`.** Від root щодня не працюють: помилка в команді від root ламає весь сервер. Але група `docker` — теж фактично root: хто може запускати контейнери, той може змонтувати в контейнер будь-яку папку сервера. Тому в цій групі — лише довірені.

**Вхід лише за ключем.** `PasswordAuthentication no` — пароль SSH не підібрати, бо паролем не входять зовсім.

**`ufw`: лише 22, 80, 443.** SSH для тебе, HTTP і HTTPS для всіх.

**`chmod 600 .env`.** Читати й писати може лише власник: у файлі пароль бази, хеш адміна, секрет JWT, токен бота.

**`up -d --build --wait`** повертає код ≠ 0, якщо щось не стало healthy, — тому «зелена» команда вже означає «система працює» ([розділ 1](startup_order.md#result)).

**`HTTP_PORT` у `.env`** — якщо порт 80 на сервері вже зайнятий іншим nginx (тоді він і проксує на `HTTP_PORT`).

!!! warning "Docker і firewall"
    `ports: ["5432:5432"]` відкриває порт **в обхід ufw**: Docker сам пише правила iptables. Тому в `docker-compose.yml` портів у бази й Redis немає зовсім, а для розробки — окремий `docker-compose.dev.yml` з адресою `127.0.0.1`. На сервері цей файл не використовують.

??? question "Подумай: ти ввімкнув ufw і дозволив лише 22, 80, 443. Чому ж порт бази, записаний як `5432:5432`, однаково доступний з інтернету?"
    ufw — це правила iptables. Docker, публікуючи порт, теж пише свої правила iptables — і ставить їх **раніше** за правила ufw. Пакет до опублікованого порту контейнера потрапляє в ланцюжок Docker і до ufw не доходить. Тому захист тут — не firewall, а відсутність `ports` у бази зовсім, або адреса `127.0.0.1` у `ports`, якщо порт потрібен лише на самій машині.

Що дає `docker-compose.dev.yml` (з `docker compose config`):

```text
$ docker compose -f docker-compose.yml -f docker-compose.dev.yml config --format json   # ports кожного сервісу
postgres [{'host_ip': '127.0.0.1', 'target': 5432, 'published': '5432'}]
redis    [{'host_ip': '127.0.0.1', 'target': 6379, 'published': '6379'}]
api      None
nginx    [{'target': 80, 'published': '8091'}]
```

Без `host_ip` порт слухає на `0.0.0.0` — на всіх адресах машини, як `nginx`. З `127.0.0.1` — лише на самій машині.

## HTTPS { #https }

У `nginx.conf` кроку TLS немає — він слухає лише `listen 80`. На сервері HTTPS потрібен обов'язково: Telegram надсилає webhook лише на `https://`, а пароль адміна й токен у заголовку `Authorization` по http ідуть відкритим текстом через кожен роутер між Дмитром і сервером.

Два типові шляхи.

**certbot на сервері.** Він отримує сертифікат Let's Encrypt; у `nginx.conf` додається блок `listen 443 ssl` з `ssl_certificate` / `ssl_certificate_key` (файли — томом у контейнер nginx) і перенаправлення з 80 на 443. Сертифікат діє 90 днів, тож certbot має оновлювати його за розкладом, а nginx — перечитувати.

**Caddy перед стеком.** Окремий проксі, що отримує й оновлює сертифікати сам. Стек слухає на `HTTP_PORT`, Caddy — на 80/443 і проксує на нього.

Після цього `X-Forwarded-Proto $scheme` у nginx передає застосунку `https`, а `TELEGRAM_WEBHOOK_URL=https://<домен>/api/telegram/webhook`. Якщо TLS знімає Caddy, то для nginx запит приходить по http, і `X-Forwarded-Proto` має виставити вже Caddy.

## Оновлення і простій { #update }

```bash
git pull && docker compose up -d --build --wait
```

??? question "Подумай: ти змінив один рядок у `news_hub/api.py` і запустив цю команду. Які контейнери Compose перезапустить, а які не чіпатиме?"
    Лише ті, чия конфігурація або образ змінились. Зміна коду дає новий образ `news_hub:11`, а з нього запущено `migrate` і `api`: їх Compose перестворить. `postgres`, `redis`, `nginx` — з інших образів і з тією самою конфігурацією, вони працюють далі. Перевіримо.

Перевірка: у копії кроку змінено один рядок у `news_hub/api.py` (номер версії), і та сама команда, поки кожні 0,5 с ішов запит `GET /api/news/count` через nginx (тайм-аут запиту — 2 с):

```text
$ docker compose up -d --build --wait
 news_hub:11  Built
 Container nh11book-postgres-1  Running
 Container nh11book-redis-1  Running
 Container nh11book-migrate-1  Recreated     ← нова версія: міграції знову, один раз
 Container nh11book-api-1  Recreated
 Container nh11book-nginx-1  Running
 …
 Container nh11book-api-1  Healthy
 Container nh11book-nginx-1  Healthy

$ sort poll.txt | uniq -c                 # коди відповідей за час оновлення
      2 000
     17 200
     10 502
перший не-200 → останній не-200: 9,4 с
```

Що тут видно.

- **Перезапускається лише змінене**: `postgres`, `redis`, `nginx` — `Running`, `migrate` і `api` — `Recreated`, бо змінився образ.
- **Міграції знову, але без змін.** `alembic upgrade head` на базі, де всі міграції вже є, нічого не робить і завершується з кодом 0. Нова міграція в коді — і вона виконається саме тут, один раз, до нового `api`.
- **Простій ~9 с**: поки старий `api` зупиняється, а новий ще не готовий, nginx відповідає `502`; два запити, що потрапили на саму зупинку, не дочекались відповіді за 2 с (`000`).

Без простою — дві копії й перезапуск по черзі або новий стек поруч і перемикання nginx (blue-green). Для навчального проєкту кілька секунд — прийнятна ціна простоти.

## Кілька копій API { #replicas }

Rate limit, кеш і статуси фонових задач News Hub зберігає в Redis (крок 4), а не в пам'яті процесу. Тож API можна запустити в кількох копіях:

```bash
docker compose up -d --scale api=2 --wait
```

```text
 Container nh11book-api-1  Healthy
 Container nh11book-api-2  Healthy
```

??? question "Подумай: друга копія healthy. Чи почне nginx одразу ділити запити між двома копіями?"
    Ні. В `upstream news_hub_api { server api:8000; }` ім'я `api` nginx перетворив на адресу **один раз, при старті** — тоді копія була одна. Про другу він не знає, поки не перечитає конфігурацію.

Перевірка — чотири спроби входу, рахуємо, яка копія їх отримала (за журналом кожної):

```text
401 401 401 401
api-1: 4  api-2: 0
```

Усі на першу копію. Перечитати конфігурацію:

```bash
docker compose exec nginx nginx -s reload        # nginx знову питає DNS Compose: api → 2 адреси
```

Після цього 40 запитів по черзі розійшлися `api-1: 21, api-2: 19`, а 40 одночасних — `20 / 20`. А ліміт входу — **один на обидві копії**:

```text
$ for i in $(seq 1 12); do curl … -X POST localhost:8091/api/admin/token …; done
401 401 401 401 401 429 429 429 429 429 429 429
api-1: 6, api-2: 6
$ docker compose exec redis redis-cli --scan --pattern 'rate:*'
rate:login:10.28.0.1
```

Запити розійшлися порівну, а шоста спроба — `429`: лічильник один, у Redis.

??? question "Подумай: що було б, якби rate limit жив у словнику Python усередині процесу?"
    Кожна копія рахувала б свої п'ять спроб. З двома копіями зловмисник мав би десять спроб замість п'яти, з N копіями — 5·N. Захист слабшав би саме тоді, коли ти масштабуєш застосунок. Спільний стан між копіями — лише в Redis чи базі.

!!! note "Чому короткий ряд може піти на одну копію"
    У nginx кілька робочих процесів (`worker_processes auto` — за кількістю ядер, у цьому запуску 16), і в кожного свій лічильник
    round-robin. Перші 12 спроб входу одразу після `reload` у цьому запуску всі потрапили на `api-1`; наступні
    сорок запитів розійшлися 21 / 19, а ще 12 спроб входу — 6 / 6. На довшому ряду розподіл вирівнюється.

Чому `migrate` окремо, видно саме тут: `--scale api=2` створює дві копії `api`, а міграції виконуються один раз, до них ([розділ 1](startup_order.md#release)).

## Де запускати { #where-to-run }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q0["застосунок готовий<br>до публікації"]
    Q1{"хочеш сам керувати<br>сервером?"}
    Q2{"десятки серверів,<br>автомасштаб, без простою?"}
    P["PaaS: Render, Fly.io, Railway<br>образ + керована база"]
    C["VPS + Docker Compose<br>цей крок"]
    K["Kubernetes"]
    Q0 --> Q1
    Q1 -- "ні" --> P
    Q1 -- "так" --> Q2
    Q2 -- "ні" --> C
    Q2 -- "так" --> K

    class Q0 step
    class Q1,Q2 decision
    class C success
    class P,K step
```

Той самий образ підходить для всіх трьох: PaaS і Kubernetes запускають контейнер з тими самими змінними середовища й перевірками здоров'я (`/health` — живий, `/health/ready` — готовий). Compose на одному сервері — найпростіший варіант, де видно кожну частину системи. Що змінюється, коли сервером керує хтось інший, розбирає [крок 15](../15_cloud/index.md).

## Правило { #rule }

!!! tip "Правило"
    Назовні — лише проксі (80/443); база й Redis — без `ports`, бо Docker відкриває порти в обхід firewall. Секрети — у `.env` з правами 600. Оновлення — `git pull && docker compose up -d --build --wait`, і «зелена» команда означає «працює». Копії API можливі лише тоді, коли весь спільний стан (ліміти, кеш, задачі) — у Redis чи базі, а не в пам'яті процесу.

**Документація:** [Docker: packet filtering and firewalls](https://docs.docker.com/engine/network/packet-filtering-firewalls/), [certbot](https://certbot.eff.org/).

## Підсумок { #summary }

- Сервер: окремий користувач, вхід за ключем, firewall на 22/80/443, `.env` з правами 600.
- Docker публікує порти в обхід ufw — захист бази й Redis у тому, що `ports` у них немає; dev-порти — лише `127.0.0.1` в окремому файлі.
- HTTPS обов'язковий (webhook Telegram, паролі й токени): certbot з `listen 443 ssl` або Caddy перед стеком.
- `git pull && docker compose up -d --build --wait` перезапускає лише змінене; простій — секунди (у перевірці ~9 с).
- `--scale api=2` працює, бо стан у Redis; після масштабування — `nginx -s reload`.

## Перевір себе { #self-check }

1. Чому `ufw deny 5432` не захищає базу з `ports: ["5432:5432"]`?
2. Що перестворить `docker compose up -d --build --wait` після зміни одного `.py`-файлу?
3. Після `--scale api=2` усі запити йдуть на `api-1`. Чому і що зробити?
4. Чому ліміт входу лишився «5 спроб», хоча копій API дві?

??? success "Відповіді"
    1. Docker пише власні правила iptables для опублікованих портів, і вони спрацьовують раніше за ufw. Захист — не публікувати порт зовсім або публікувати на `127.0.0.1`.
    2. `migrate` і `api` (вони з образу `news_hub:11`, який змінився). `postgres`, `redis`, `nginx` — `Running`, їх не чіпають.
    3. nginx визначив адресу імені `api` при старті, коли копія була одна. `docker compose exec nginx nginx -s reload` — і він знову питає DNS Compose.
    4. Лічильник — у Redis (`rate:login:10.28.0.1`), спільний для обох копій. У перевірці 12 спроб розійшлися 6 / 6, а `429` настав з шостої.

**Далі:** [Бекап PostgreSQL у Docker: pg_dump і відновлення](backup_restore.md) — що робити, коли дані зникли.

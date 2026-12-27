---
title: "docker compose depends_on: чекати базу й міграції"
description: "Чому depends_on не чекає готовності бази: condition service_healthy, healthcheck, окремий сервіс міграцій Alembic і service_completed_successfully."
---

# docker compose depends_on: чекати базу й міграції

**Коротко.** Звичайний `depends_on` чекає лише запуску контейнера, а не готовності бази. Додай базі `healthcheck`, а в `depends_on` напиши `condition: service_healthy`. Міграції винеси в окремий сервіс, який виконується один раз, і нехай API чекає на нього з `service_completed_successfully`.

> Крок 11 · розділ 1 з 6. Код: [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/docker-compose.yml).
> Теорія: [Частина X. Docker, Compose і CI/CD](../../10_docker_and_ci/README.md). Приклад для запуску: [`examples/compose_deploy/startup_race.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/startup_race.py).

!!! tip "Інтерактивна схема"
    [Запит у production: nginx → api → PostgreSQL / Redis, healthcheck і порядок запуску](../../interactive/compose_request_flow.html){ target=_blank }

> **Що ти винесеш з цього розділу.** Ти опишеш усю систему News Hub одним файлом і запустиш її однією командою. Ти побачиш на запуску, чим «контейнер запущено» відрізняється від «сервіс готовий». І ти зрозумієш, чому міграції бази — окремий одноразовий сервіс, а не перший рядок команди API.

## Задача { #task }

Після кроку 10 у тебе є образ `news_hub`. Щоб він запрацював, ти руками створюєш мережу, запускаєш Redis, окремим контейнером проганяєш міграції, передаєш змінні і стежиш за порядком. Це чотири команди, і кожна чекає, поки ти помилишся.

Тепер усе це треба описати **одним файлом** і запускати **однією командою**. При цьому:

- API не має приймати запитів, поки немає таблиць (міграції ще не пройшли);
- nginx не має віддавати `502`, поки API стартує;
- команда запуску має **чекати**, поки вся система готова, і падати з причиною, якщо щось не піднялось.

??? question "Подумай: ти пишеш у файлі «спершу база, потім API». Docker запустив контейнер бази, а за секунду — API. Чи може API впасти з помилкою «не можу підключитися до бази»?"
    Може. Docker запускає **процес** у контейнері. Але PostgreSQL після старту процесу ще кілька секунд готується: створює файли, відновлює журнал, читає конфігурацію. Лише потім він починає приймати з'єднання. «Процес запущено» і «сервіс готовий» — різні моменти часу.

    Отже, «спершу база» — це замало. Потрібно «спершу **готова** база». Нижче ти побачиш обидва варіанти на запуску.

## Ідея: ресторан відкривається вранці { #idea }

Уяви ресторан перед відкриттям. Кухар прийшов на роботу — це ще не означає, що піч розігріта. Адміністратор не пускає гостей у зал, поки кухня не скаже: «готові». А прибиральник один раз до відкриття готує зал і йде додому. Між столиками він весь день не ходить.

У Compose ті самі ролі:

- **порядок приходу** — `depends_on`: хто кого чекає;
- **«готові»** — `healthcheck`: команда, яка перевіряє, що сервіс справді може працювати, а не лише що процес живий;
- **«чекати, поки скажуть "готові"»** — `condition: service_healthy`;
- **прибиральник** — сервіс `migrate`: один раз до відкриття виконує `alembic upgrade head` і завершується. Його умова — `service_completed_successfully`;
- **адміністратор біля дверей** — nginx: пускає гостей (запити) лише тоді, коли за ним уже стоїть готовий API.

## Спершу — простий Python { #plain-python }

Спершу перевіримо саму ідею без Docker. Скрипт [`startup_race.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/startup_race.py) запускає «базу» в потоці: процес стартує одразу, а з'єднання приймає лише через 2 секунди. «API» підключається двічі: одразу (так поводиться `depends_on` без умови) і після перевірки готовності (так поводиться `condition: service_healthy`).

```python title="examples/compose_deploy/startup_race.py (головне)"
def database(delay: float) -> None:
    print(f"{t()}  база: процес запущено, готуюсь…")
    time.sleep(delay)                                     # ініціалізація: файли, журнал, конфіг
    server = socket.create_server(("127.0.0.1", PORT))
    print(f"{t()}  база: приймаю з'єднання")
    ...

def healthy(retries: int = 10, interval: float = 0.5) -> bool:
    """Як healthcheck: пробувати з'єднатися кожні interval секунд, не більше retries разів."""
    for attempt in range(1, retries + 1):
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=1).close()
            ...
            return True
        except ConnectionRefusedError:
            ...
            time.sleep(interval)
    return False
```

```text
$ python examples/compose_deploy/startup_race.py
t= 0.0 с  база: процес запущено, готуюсь…
--- 1. service_started: API стартує, щойно процес бази існує
t= 0.1 с  api: ConnectionRefusedError: [Errno 111] Connection refused
--- 2. service_healthy: спершу дочекатися перевірки готовності
t= 0.1 с  healthcheck: спроба 1 — ще ні
t= 0.6 с  healthcheck: спроба 2 — ще ні
t= 1.1 с  healthcheck: спроба 3 — ще ні
t= 1.6 с  healthcheck: спроба 4 — ще ні
t= 2.0 с  база: приймаю з'єднання
t= 2.1 с  healthcheck: спроба 5 — healthy
t= 2.1 с  api: база відповіла 'ok'
```

??? question "Подумай: друга версія працює. Що в ній болить, якщо сервісів не два, а п'ять (база, Redis, міграції, API, nginx)?"
    Цикл очікування доведеться писати для кожної пари «хто кого чекає», і в кожному — своя перевірка: для бази — з'єднання, для Redis — `PING`, для API — HTTP-запит. Порядок треба тримати в голові: міграції після бази, API після міграцій і Redis, nginx після API. А ще кожен сервіс треба перезапускати, якщо він упав, і показувати, хто зараз у якому стані.

    Це і є робота Docker Compose. Ти описуєш, **що** від чого залежить і **як** перевірити готовність, а очікування, порядок і перезапуски Compose бере на себе.

## Compose за хвилину { #compose-basics }

**Docker Compose** читає `docker-compose.yml` і створює все, що там описано: контейнери, мережі, томи. Ось ключі, які трапляються в News Hub:

```yaml
services:
  api:                                  # ім'я сервісу = ім'я в мережі (redis://redis:6379)
    build: .                            # або image: nginx:1.27-alpine
    env_file: .env                      # змінні для процесу в контейнері
    environment:
      REDIS_URL: redis://redis:6379/0
    depends_on:
      redis:
        condition: service_healthy      # чекати не «запущено», а «здоровий»
    healthcheck: {test: [...], interval: 10s}
    volumes: [pgdata:/var/lib/postgresql/data]
    ports: ["80:80"]                    # відкрити назовні (лише те, що треба)
    profiles: [polling]                 # запускати лише з --profile polling
volumes:
  pgdata:
```

Прочитаймо по черзі. Кожен ключ у `services` — це **сервіс**: один або кілька однакових контейнерів. Ім'я сервісу стає ще й іменем у мережі Compose: API звертається до Redis за адресою `redis://redis:6379`, а не за IP. `build: .` каже «зібрати образ з `Dockerfile` у цій папці», а `image:` — «взяти готовий». `env_file` і `environment` — змінні середовища процесу в контейнері. `volumes` — дані, що переживають контейнер. `ports` — що відкрити назовні. `profiles` — сервіси, які запускаються лише на прохання.

З командами те саме: їх небагато, і кожна відповідає на одне питання.

- **«Запусти все і скажи, чи вийшло»** — `docker compose up -d --build --wait`. `--build` збирає образи, `-d` запускає у фоні, `--wait` чекає, поки всі сервіси стануть healthy, а якщо хтось не став — повертає код помилки з причиною.
- **«Що зараз працює?»** — `docker compose ps`; з `-a` — ще й ті, що вже завершились.
- **«Що він пише?»** — `docker compose logs -f api`: журнал одного сервісу.
- **«Дай зазирнути всередину»** — `docker compose exec api sh`: команда в запущеному контейнері.
- **«Зупини»** — `docker compose down`. З `-v` — ще й видали томи, **тобто дані**.
- **«Що саме ти прочитав?»** — `docker compose config`: файл після підстановки всіх змінних. Це перша перевірка за будь-якої помилки.

## Проблема: «запущено» ще не означає «готово» { #problem }

Найкоротший запис залежності — список: `depends_on: [api]`. Він означає лише «створи контейнер `api` раніше». Щоб побачити різницю наживо, nginx запущено з такою залежністю (доповнення `depends_on: !override [api]` поверх файлу кроку), а `/health/ready` через nginx питали кожні 2 секунди:

```text
$ docker compose -f docker-compose.yml -f started.override.yml config --format json   # що вийшло з depends_on: [api]
{'api': {'condition': 'service_started', 'required': True}}

$ docker compose -f docker-compose.yml -f started.override.yml up -d      # і одразу опитування localhost/health/ready
      5 t=2s: 000                        ← t = 2…10 с: nginx ще не створено (чекає, поки api хоча б запуститься)
      3 t=14s: 502                       ← t = 14, 16, 18 с: nginx уже працює, uvicorn ще ні
     12 t=20s: 200
```

(Ліва колонка — скільки опитувань поспіль дали той самий код; `000` — з'єднання відхилено, відповіді немає зовсім.)

??? question "Подумай: звідки взялися три `502`, якщо nginx чекав на `api`?"
    nginx чекав, поки контейнер `api` **запуститься**: список у `depends_on` — це `condition: service_started`. Процес uvicorn у контейнері вже існує, але ще імпортує модулі й виконує `lifespan`. nginx приймає з'єднання від клієнта, пересилає запит на `api:8000` — а там ще ніхто не слухає. nginx відповідає `502 Bad Gateway`: «той, кому я передаю запит, не відповів».

    Користувач бачить помилку сервера саме в ті секунди, коли ти «щойно оновив сайт».

Те саме з базою: контейнер `postgres` «запущено» за секунду, а приймати з'єднання він починає через кілька секунд, і API без умови падає з `ConnectionRefusedError` — точно як у [простому Python](#plain-python).

Основа файлу кроку — `docker-compose.yml` стартового шаблону бекенду (сервіси `bot`, `nginx`, `postgres`, `redis`, `migrate`). У ньому були саме ці три проблеми.

**Перша: `depends_on: [bot]` у nginx.** Це той самий `service_started`, що вище: `502`, поки API стартує.

**Друга: healthcheck через `curl`.** Здається, перевірка `curl -f http://localhost:8000/health` — найочевидніша. Але в образі на `python:3.12-slim` `curl` немає:

```text
$ docker run --rm --entrypoint sh news_hub:11 -c 'command -v curl; echo "curl: код $?"; command -v python'
curl: код 127
/usr/local/bin/python
```

Код `127` — «команду не знайдено». Healthcheck, що не може запуститися, ніколи не буває успішним: сервіс назавжди «unhealthy», і все, що чекає на нього з `service_healthy`, не стартує ніколи. Python в образі є завжди — ним і перевіряємо.

**Третя: `POSTGRES_PASSWORD: password` прямо у файлі.** Пароль бази — у git, у кожного, хто склонує репозиторій. Про це — [розділ 3](env_secrets.md).

## Зміна: умови в `depends_on` і `migrate` { #change }

Ось файл кроку, скорочено до того, що стосується порядку запуску:

```yaml title="docker-compose.yml (скорочено)"
name: news_hub

x-app: &app                                  # спільне для migrate, api, bot — YAML-якір
  build: .
  image: news_hub:11
  env_file: .env
  environment: &app-env
    # Адреси сервісів — за іменами в мережі Compose, не localhost (крок 10)
    DATABASE_URL: postgresql+asyncpg://${POSTGRES_USER:-news}:${POSTGRES_PASSWORD:?задай POSTGRES_PASSWORD у .env}@postgres:5432/${POSTGRES_DB:-news_hub}
    REDIS_URL: redis://redis:6379/0
  networks: [backend]

services:
  postgres:
    image: postgres:16-alpine
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
      interval: 5s
      timeout: 5s
      retries: 10

  redis:
    image: redis:7-alpine
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]

  migrate:
    <<: *app
    command: ["alembic", "upgrade", "head"]
    healthcheck:
      disable: true                # HEALTHCHECK образу питає :8000/health — у міграцій сервера немає
    depends_on:
      postgres:
        condition: service_healthy
    restart: "no"

  api:
    <<: *app
    depends_on:
      migrate:
        condition: service_completed_successfully
      redis:
        condition: service_healthy
    healthcheck:
      # готовність (база й Redis), а не лише «процес живий» — nginx стартує, коли API справді може відповідати
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=4)"]
      interval: 10s
      timeout: 5s
      retries: 5
      start_period: 60s
      start_interval: 2s

  nginx:
    image: nginx:1.27-alpine
    depends_on:
      api:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1/nginx-health"]   # curl в nginx:alpine є

  bot:
    <<: *app
    profiles: [polling]
    depends_on:
      api:
        condition: service_healthy # без API боту нічого показати (і міграції api вже дочекався)
      redis:
        condition: service_healthy
```

Розберемо його від простого до складного.

### Хто кого чекає { #conditions }

У `depends_on` тепер не список, а словник з **умовою** для кожної залежності. Умов дві.

`condition: service_healthy` — «чекати, доки healthcheck сервісу поверне успіх». Так `migrate` чекає `postgres`, `api` — `redis`, а `nginx` і `bot` — `api`.

`condition: service_completed_successfully` — «чекати, доки контейнер **завершиться з кодом 0**». Це умова для одноразових задач. Так `api` чекає `migrate`: міграції мають не просто запуститися, а успішно закінчитись.

Разом виходить ланцюжок: `postgres` healthy → `migrate` відпрацював → `api` healthy → `nginx`. Redis стартує паралельно з базою, і `api` чекає його теж.

### Як перевіряти готовність { #healthchecks }

У кожного сервісу — перевірка, яка **може спрацювати** в його образі.

- `postgres` — `pg_isready`: утиліта з самого образу PostgreSQL, вона питає сервер «ти приймаєш з'єднання?».
- `redis` — `redis-cli ping`: відповідь `PONG` означає «готовий».
- `api` — `python -c "urllib.request.urlopen(…)"`: у slim-образі є лише Python, тож перевірку пишемо на ньому.
- `nginx` — `curl`: в образі `nginx:alpine` він є (`docker run --rm nginx:1.27-alpine sh -c 'command -v curl'` → `/usr/bin/curl`).

Чому `api` питає `/health/ready`, а не `/health`? Образ з кроку 10 має свій `HEALTHCHECK` на `/health` — «процес живий». Для `docker run` цього досить. Але в Compose від `api` залежить nginx, і йому потрібна **готовність**: база й Redis відповідають. `/health/ready` перевіряє саме це.

Параметри healthcheck `api` теж мають сенс. `start_period: 60s` — перші 60 секунд невдалі перевірки не рахуються: API має час на старт. `start_interval: 2s` — у цей період перевіряти кожні 2 секунди, а не кожні 10. Тому API стає healthy за секунди після того, як справді готовий, а не чекає наступної десятисекундної перевірки.

??? question "Подумай: образ кроку 10 має `HEALTHCHECK`, що питає `:8000/health`. Сервіси `migrate` і `bot` запускають той самий образ. Що станеться, якщо не написати їм `healthcheck: disable: true`?"
    Вони успадкують `HEALTHCHECK` образу. А `migrate` (`alembic upgrade head`) і `bot` (polling Telegram) порт 8000 не слухають. Перевірка ніколи не пройде, і Compose вважатиме їх «unhealthy». Для `bot` це означає, що `docker compose up --wait` упаде з помилкою, хоча бот працює. `disable: true` каже: «у цієї ролі перевірки здоров'я немає».

### Один опис — кілька ролей: `x-app` { #anchors }

`migrate`, `api`, `bot` і `twin` запускають **той самий** образ `news_hub:11`, лише з різною командою. Щоб не повторювати `build`, `image`, `env_file`, змінні й мережу чотири рази, спільну частину описано один раз:

- `x-app: &app` — YAML-**якір** з іменем `app`. Ключі, що починаються з `x-`, Compose пропускає: це місце для таких шаблонів.
- `<<: *app` — «встав сюди все з якоря `app`». Далі сервіс додає своє: `command`, `depends_on`, `healthcheck`.
- `environment: &app-env` — окремий якір для змінних. `api` пише `<<: *app-env` і додає свої (`FORWARDED_ALLOW_IPS`, [розділ 2](nginx_real_ip.md)), не повторюючи `DATABASE_URL`.

### Два долари: `$${POSTGRES_USER}` { #double-dollar }

Compose підставляє `${…}` сам, ще до запуску, зі своїх змінних (з `.env` і з оточення). А `$$` означає «залиш один `$` як є». У healthcheck `postgres` змінну `$${POSTGRES_USER}` Compose не чіпає: її розкриє вже shell **усередині** контейнера `postgres`, де `POSTGRES_USER` задана.

??? question "Подумай: а що, якби в healthcheck було написано `${POSTGRES_USER}` з одним `$`?"
    Compose підставив би значення сам, ще під час читання файлу. Якщо змінна є в `.env` — результат той самий. Але якщо її там немає (у `postgres` значення за замовчуванням `news` задане лише в блоці `environment`), Compose підставить порожній рядок з попередженням, і перевірка стане `pg_isready -U  -d `. Два долари кажуть: «це не для тебе, Compose, це для shell у контейнері».

`${POSTGRES_PASSWORD:?…}` — обов'язкова змінна: без неї `docker compose` відмовляється працювати з поясненням. Детально — у [розділі 3](env_secrets.md).

### Випуск окремо від роботи { #release }

Міграції можна було б запускати першим рядком команди `api`: `alembic upgrade head && uvicorn …`. Так часто й роблять (`entrypoint.sh`). Але міграції — це крок **випуску** нової версії. Він має виконатись **один раз**, до того як нова версія почне працювати.

Уяви, що `api` запущено в кількох копіях ([розділ 5](deploy.md#replicas)). Кожна копія почне ті самі `CREATE TABLE` одночасно — і друга впаде на дублікаті таблиці. Тому:

- `migrate` — окремий сервіс з тим самим образом: `alembic upgrade head`, `restart: "no"`, завершується;
- `api` чекає `service_completed_successfully`: впали міграції — API не стартує зовсім, а не працює зі старою схемою;
- `api` — «робота»: скільки завгодно копій, жодна не змінює схему.

??? question "Подумай: у кроці 10 міграції запускав окремий `docker run --rm … alembic upgrade head`. Чим сервіс `migrate` кращий за цю команду?"
    Команду треба не забути і запустити **в правильний момент**: після бази, але до API. Сервіс `migrate` — частина опису системи: Compose сам запускає його після того, як база стала healthy, і сам не пускає `api`, поки міграції не завершились з кодом 0. Порядок записано у файлі, а не в пам'яті людини, яка оновлює сервер.

Той самий поділ у Django-проєкті (`migrate` і `collectstatic` — окремий сервіс `release`, а `web` — у кількох копіях) розібрано в [Django-книзі](https://nikoriak.dev/notes_chat_app/).

## Результат: хронологія старту { #result }

Запуск з файлом кроку (ім'я проєкту, порт і підмережа — як у [примітці на сторінці кроку](index.md#run)):

```text
$ time docker compose up -d --wait
 Container nh11book-postgres-1  Healthy
 Container nh11book-redis-1  Healthy
 Container nh11book-migrate-1  Exited
 Container nh11book-api-1  Healthy
 Container nh11book-nginx-1  Healthy

real    0m34.967s

$ docker compose ps
SERVICE    STATUS                    PORTS
api        Up 23 seconds (healthy)   8000/tcp
nginx      Up 13 seconds (healthy)   0.0.0.0:8091->80/tcp, [::]:8091->80/tcp
postgres   Up 33 seconds (healthy)   5432/tcp
redis      Up 33 seconds (healthy)   6379/tcp

$ docker compose ps -a | grep migrate
migrate Exited (0) 24 seconds ago

$ curl localhost:8091/health/ready
{"status":"ok","checks":{"database":"ok","redis":"ok"}}
```

`8000/tcp`, `5432/tcp`, `6379/tcp` без стрілки — порт є лише всередині мережі Compose; назовні відкритий тільки `nginx`. `migrate` у звичайному `ps` немає: він завершився з кодом 0, і це правильний стан.

??? question "Подумай: чому `api` працює 23 секунди, а `postgres` — 33? Хіба їх не запущено однією командою?"
    Однією командою, але не одночасно. `api` чекав, поки `postgres` стане healthy, потім поки `migrate` завершиться. Ці десять секунд різниці — і є очікування за умовами `depends_on`. А `nginx` ще на 10 секунд молодший: він чекав, поки `api` стане healthy.

Коли що стартувало (з `docker inspect`: `State.StartedAt`, `State.FinishedAt`, журнал healthcheck), від старту `postgres`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph T1 ["t = 0 с: сервіси без залежностей"]
        direction LR
        P1["postgres: starting"] --> R1["redis: starting"]
    end
    subgraph T2 ["t ≈ 5,8 с: pg_isready і redis-cli ping"]
        direction LR
        P2["postgres: healthy"] --> M2["migrate стартує"]
    end
    subgraph T3 ["t ≈ 9,9 с: alembic upgrade head"]
        direction LR
        M3["migrate: exit 0<br>0001 → 0010"] --> A3["api стартує<br>t ≈ 10,2 с"]
    end
    subgraph T4 ["t ≈ 19,6 с: /health/ready → 200"]
        direction LR
        A4["api: healthy"] --> N4["nginx стартує<br>t ≈ 20,1 с"]
    end
    subgraph T5 ["до 35 с від команди: curl /nginx-health"]
        direction LR
        N5["nginx: healthy"] --> W5["up --wait<br>повертає 0"]
    end
    T1 --> T2 --> T3 --> T4 --> T5

    class P1,R1,M2,A3,N4 step
    class P2,M3,A4,N5,W5 success
```

Журнал healthcheck `api` показує, як працює `start_interval: 2s`: три перевірки з інтервалом близько 2 с повернули код 1 (ще не готовий), четверта — 0. nginx перевіряє себе раз на 10 с і без `start_interval`, тому між «nginx стартує» і «healthy» — найдовший відрізок. Уся команда — 35 с.

Журнал `migrate` — десять версій схеми з кроків 3, 7, 8 і 9:

```text
$ docker compose logs --no-log-prefix migrate | grep "Running upgrade"
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, sources — RSS-джерела, які додає адмін (крок 8)
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, subscriptions — підписки чатів Telegram на ключові слова (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005, chat_settings — ранковий дайджест чатів Telegram (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0005 -> 0006, topics — підписка на тему своїми словами (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0006 -> 0007, news.event_id — одна подія з різних джерел (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0007 -> 0008, news.search_text і news.original_title — пошук без регістру кирилиці, світові стрічки (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0008 -> 0009, news.lead і news.brief — короткий опис новини в стрічці (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
```

Те саме опитування `/health/ready` кожні 2 с, що на початку сторінки, але з файлом кроку:

```text
      9 t=2s: 000                        ← nginx ще не створено: з'єднання відхилено
     13 t=23s: 200
```

Жодного `502`: nginx з'являється лише тоді, коли за ним уже є готовий API. Поки його немає, клієнт отримує «з'єднання відхилено» (`000`), а не помилку з сервера.

## Впали міграції — API не стартує { #migrate-fails }

??? question "Подумай: міграція впала (помилка в SQL, немає такої версії). Що краще: щоб API все одно запустився, чи щоб не запустився зовсім?"
    Щоб не запустився. API з новим кодом над старою схемою — це помилки на кожному запиті, що торкається нових колонок, і, можливо, зіпсовані дані. Краще нічого не запустити й чесно сказати чому, ніж запустити систему, яка тихо працює неправильно.

Перевірка: команду `migrate` підмінено на `alembic upgrade 9999` (доповнення `command: ["alembic", "upgrade", "9999"]`) — такої версії немає.

```text
$ docker compose -f docker-compose.yml -f badmigrate.override.yml up -d --wait
 Container nh11book-postgres-1  Healthy
 Container nh11book-redis-1  Healthy
 Container nh11book-migrate-1  service "migrate" didn't complete successfully: exit 255
service "migrate" didn't complete successfully: exit 255
$ echo $?
1

$ docker compose ps -a --format '{{.Service}} {{.Status}}'
api Created                              ← створено, але не запущено
migrate Exited (255) Less than a second ago
nginx Created
postgres Up 9 seconds (healthy)
redis Up 9 seconds (healthy)

$ docker compose logs --no-log-prefix migrate | tail -2
ERROR [alembic.util.messaging] Can't locate revision identified by '9999'
FAILED: Can't locate revision identified by '9999'
```

Саме так і має бути: `up --wait` повертає `1` і називає сервіс, `api` і `nginx` лише створені, а причина — в журналі `migrate`.

## Правило { #rule }

!!! tip "Правило"
    `depends_on` — лише з `condition`: `service_healthy` для серверів, `service_completed_successfully` для одноразових задач. Healthcheck пиши інструментом, який є в образі, і перевіряй ним **готовність**, а не те, що процес живий. Міграції — окремий одноразовий сервіс, а не перший рядок команди сервера.

**Документація:** [Compose file reference](https://docs.docker.com/reference/compose-file/), [services: `depends_on`, `healthcheck`, `profiles`](https://docs.docker.com/reference/compose-file/services/), [startup order](https://docs.docker.com/compose/how-tos/startup-order/).

## Підсумок { #summary }

- «Контейнер запущено» і «сервіс готовий» — різні моменти. Між ними — секунди, коли клієнти отримують `502` або `ConnectionRefusedError`.
- `depends_on` зі списком чекає лише запуску (`service_started`). Готовність дає `condition: service_healthy` разом з healthcheck, а успішне завершення одноразової задачі — `service_completed_successfully`.
- Healthcheck має бути виконуваним в образі (у slim-образі немає `curl`) і перевіряти те, що потрібно залежному сервісу: для nginx — готовність API (`/health/ready`).
- Міграції — сервіс `migrate`: один раз, до API, з кодом виходу, який зупиняє запуск, якщо щось не так.
- `docker compose up -d --wait` або повертає 0 (усе healthy), або код помилки з назвою сервісу.

## Перевір себе { #self-check }

1. Чим `depends_on: [api]` відрізняється від `depends_on: {api: {condition: service_healthy}}`?
2. Чому healthcheck `api` написано на Python, а не через `curl`?
3. Навіщо `$$` у `pg_isready -U $${POSTGRES_USER}`?
4. Що покаже `docker compose ps -a`, якщо міграція впала?

??? success "Відповіді"
    1. Перший запис чекає лише, поки контейнер `api` **створено й запущено** (`service_started`). nginx у цей час уже приймає запити й віддає `502` — у перевірці три опитування поспіль. Другий чекає, поки healthcheck `api` поверне успіх.
    2. В образі на `python:3.12-slim` `curl` немає (`command -v curl` — код 127). Healthcheck, що не може запуститися, ніколи не пройде, і все, що чекає `service_healthy`, не стартує. Python в образі є завжди.
    3. `$$` — «залиш `$` як є». Compose не підставляє змінну сам, її розкриває shell усередині контейнера `postgres`, де `POSTGRES_USER` задана.
    4. `migrate` — `Exited (255)`, `api` і `nginx` — `Created` (створені, але не запущені), `postgres` і `redis` — healthy. Сама команда `up --wait` повертає код 1 з повідомленням `service "migrate" didn't complete successfully`.

## Довідка { #reference }

| Запис | Що означає |
|---|---|
| `x-app: &app` і `<<: *app` | YAML-якір: спільна частина сервісів одного образу описана один раз |
| `environment: &app-env` і `<<: *app-env` | спільні змінні; сервіс додає свої, не повторюючи решту |
| `condition: service_healthy` | чекати, доки healthcheck сервісу поверне успіх |
| `condition: service_completed_successfully` | чекати, доки контейнер завершиться з кодом 0 |
| `healthcheck: disable: true` | вимкнути HEALTHCHECK, успадкований з образу |
| `start_period: 60s`, `start_interval: 2s` | перші 60 с невдачі не рахуються, перевірка — кожні 2 с |
| `$${VAR}` | змінну розкриває shell у контейнері, а не Compose |
| `${VAR:?текст}` | обов'язкова змінна: без неї — помилка з цим текстом |

| Команда | Що робить |
|---|---|
| `docker compose up -d --build --wait` | зібрати, запустити у фоні, чекати healthy (або впасти з причиною) |
| `docker compose ps`, `ps -a` | стан сервісів; з `-a` — і завершені |
| `docker compose logs -f api` | журнал одного сервісу |
| `docker compose exec api sh` | команда в запущеному контейнері |
| `docker compose down` / `down -v` | зупинити й видалити контейнери / і томи (дані!) |
| `docker compose config` | файл після підстановки змінних |

**Далі:** [nginx X-Forwarded-For: справжній IP клієнта у FastAPI](nginx_real_ip.md) — що змінюється для API, коли перед ним стоїть проксі.

---
title: "nginx X-Forwarded-For: справжній IP клієнта у FastAPI"
description: "Чому за nginx застосунок бачить одну адресу для всіх і як отримати справжній IP: X-Forwarded-For з remote_addr, FORWARDED_ALLOW_IPS в uvicorn, підробка."
---

# nginx X-Forwarded-For: справжній IP клієнта у FastAPI

**Коротко.** За nginx застосунок бачить адресу nginx, а не клієнта. Запиши в nginx `proxy_set_header X-Forwarded-For $remote_addr;` і дозволь uvicorn вірити лише адресі nginx через `FORWARDED_ALLOW_IPS`. Значення `*` не став: тоді будь-хто підробить свою адресу й обійде ліміт входу.

> Крок 11 · розділ 2 з 6. Код: [`nginx/nginx.conf`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/nginx/nginx.conf), [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/docker-compose.yml) (сервіси `api`, `nginx`, мережі).
> Попередні кроки: rate limit — [крок 4](../04_middleware_redis/index.md), вхід адміна — [крок 8](../08_security/index.md). Приклад для запуску: [`examples/compose_deploy/forwarded_for.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/forwarded_for.py).

!!! tip "Інтерактивна схема"
    [Запит у production: nginx → api → PostgreSQL / Redis, healthcheck і порядок запуску](../../interactive/compose_request_flow.html){ target=_blank }

> **Що ти винесеш з цього розділу.** Ти поставиш nginx перед API і зрозумієш, чому після цього застосунок «бачить» лише одного клієнта — сам nginx. Ти побачиш, як одним заголовком обходять захист від перебору пароля, і закриєш цю дірку двома шарами: перезаписом у nginx і довірою лише nginx в uvicorn.

## Задача { #task }

Дмитро — адмін News Hub. Він входить у `POST /api/admin/token` своїм паролем. Хтось інший перебирає паролі до того самого входу. З кроку 8 від перебору захищає rate limit: п'ять невдалих спроб з **однієї адреси** за п'ять хвилин — далі `429`.

Тепер перед API стає nginx: він приймає з'єднання ззовні, а сам API назовні не відкритий. Rate limit має й далі рахувати спроби **кожного клієнта окремо**: зловмисник має впертися в `429`, а Дмитро — входити спокійно.

Ось як rate limit визначає «клієнта»:

```python title="news_hub/middleware.py (фрагмент)"
LOGIN_RATE_LIMIT = int(os.getenv("LOGIN_RATE_LIMIT", "5"))         # крок 8: спроб входу за вікно
LOGIN_RATE_WINDOW = int(os.getenv("LOGIN_RATE_WINDOW", "300"))     # секунд
...
def rate_client(request: Request) -> str:
    """Чий це запит для ліміту: адреса клієнта — або людина, якщо так каже перевірений токен (крок 9)."""
    address = request.client.host if request.client else "unknown"
    ...
        key = f"rate:{action}:{client}"
```

Ключ у Redis — `rate:login:<адреса клієнта>`, а адреса — `request.client.host`: той, хто відкрив TCP-з'єднання з uvicorn.

??? question "Подумай: nginx і API — два різні контейнери. Хто відкриває TCP-з'єднання з uvicorn, коли Дмитро входить через nginx?"
    nginx. Дмитро відкриває з'єднання з nginx, а nginx — **своє**, окреме з'єднання з `api:8000`. Для uvicorn клієнт — це nginx. А отже, `request.client.host` — адреса nginx, однакова для Дмитра, для зловмисника і для всіх інших.

## Ідея: охорона на вході й перепустка { #idea }

Уяви офісну будівлю. На вході — охоронець (nginx). Він бачить кожного відвідувача в обличчя і пише на перепустці його ім'я. Усередині працівники (API) самі відвідувачів не бачать — лише перепустки.

- Якщо працівники **не читають** перепусток, для них кожен відвідувач — «від охоронця». Це проблема 1 нижче.
- Якщо працівники вірять **будь-якій** перепустці, відвідувач приносить свою, написану вдома: «я — директор». А охоронець ще й **дописує** своє ім'я нижче, не перекреслюючи принесене. Це проблема 2.
- Правильно так: охоронець **перекреслює** все, що приніс відвідувач, і пише своє (`$remote_addr` — те, що він бачить сам). А працівники вірять перепустці **лише з рук свого охоронця**. Хто пройшов повз охорону (через чорний хід), тому перепусток не видають — його бачать таким, яким він є.

Перепустка — це заголовок `X-Forwarded-For`. Список «чиїм перепусткам вірити» — `FORWARDED_ALLOW_IPS` в uvicorn.

## Спершу — простий Python { #plain-python }

Спершу — без nginx і без uvicorn. Скрипт [`forwarded_for.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/forwarded_for.py) пробує три способи визначити клієнта: лише за з'єднанням (peer), «вірити всім» (крайня ліва адреса заголовка) і «вірити лише nginx» (заголовок лише від nginx, і з нього — крайня права адреса, якій не довіряємо):

```python title="examples/compose_deploy/forwarded_for.py (частина 1)"
NGINX = "10.28.0.10"

def peer_only(peer: str, xff: str) -> str:
    return peer                                                  # заголовок ігноруємо

def trust_all(peer: str, xff: str) -> str:
    return xff.split(",")[0].strip()                             # крайній лівий — «як написано»

def trust_proxy(peer: str, xff: str, trusted: set[str]) -> str:
    if peer not in trusted:
        return peer                                              # не проксі — заголовку не віримо
    for address in reversed([a.strip() for a in xff.split(",")]):
        if address not in trusted:
            return address                                       # крайній правий, якому не довіряємо
    return peer
```

```text
$ python examples/compose_deploy/forwarded_for.py
--- 1. простий Python
Олена через nginx: peer=10.28.0.10, X-Forwarded-For: 93.184.216.34
    лише peer → 10.28.0.10     вірити всім → 93.184.216.34  вірити лише nginx → 93.184.216.34
зловмисник через nginx, nginx ДОПИСУЄ: peer=10.28.0.10, X-Forwarded-For: 6.6.6.6, 203.0.113.66
    лише peer → 10.28.0.10     вірити всім → 6.6.6.6        вірити лише nginx → 203.0.113.66
зловмисник через nginx, nginx ПЕРЕЗАПИСУЄ: peer=10.28.0.10, X-Forwarded-For: 203.0.113.66
    лише peer → 10.28.0.10     вірити всім → 203.0.113.66   вірити лише nginx → 203.0.113.66
зловмисник напряму на api:8000: peer=10.28.0.3, X-Forwarded-For: 6.6.6.6
    лише peer → 10.28.0.3      вірити всім → 6.6.6.6        вірити лише nginx → 10.28.0.3
```

Зловмисник — `203.0.113.66`, а `6.6.6.6` він написав у заголовок сам. Чесного клієнта скрипт підписує «Олена»: так само через nginx заходить і мама Дмитра, і сам Дмитро, — для nginx це той самий випадок.

??? question "Подумай: яка колонка правильна в усіх чотирьох рядках? І що не так з двома іншими?"
    Лише «вірити лише nginx». «Лише peer» усіх, хто йде через nginx, бачить як `10.28.0.10` — чесний клієнт і зловмисник стають однією людиною. «Вірити всім» у двох рядках з чотирьох повертає вигадане `6.6.6.6`: зловмисник сам обирає, ким бути для rate limit.

    Але і «вірити лише nginx» у рядку «nginx ДОПИСУЄ» дає правильну відповідь лише тому, що функція бере **крайню праву** адресу. Інший читач заголовка (журнал, інший сервер) може взяти крайню ліву. Тому nginx краще не дописувати, а **перезаписувати** — тоді в заголовку одна адреса, і помилитися нема в чому.

Те саме вміє uvicorn: його `ProxyHeadersMiddleware` читає `X-Forwarded-For` від адрес зі списку `FORWARDED_ALLOW_IPS`. Друга частина скрипта проганяє ті самі чотири випадки через справжній middleware uvicorn 0.58:

```text
--- 2. uvicorn ProxyHeadersMiddleware: request.client.host
FORWARDED_ALLOW_IPS=127.0.0.1
    Олена через nginx                          → 10.28.0.10
    зловмисник через nginx, nginx ДОПИСУЄ      → 10.28.0.10
    зловмисник через nginx, nginx ПЕРЕЗАПИСУЄ  → 10.28.0.10
    зловмисник напряму на api:8000             → 10.28.0.3
FORWARDED_ALLOW_IPS=*
    Олена через nginx                          → 93.184.216.34
    зловмисник через nginx, nginx ДОПИСУЄ      → 6.6.6.6
    зловмисник через nginx, nginx ПЕРЕЗАПИСУЄ  → 203.0.113.66
    зловмисник напряму на api:8000             → 6.6.6.6
FORWARDED_ALLOW_IPS=10.28.0.10
    Олена через nginx                          → 93.184.216.34
    зловмисник через nginx, nginx ДОПИСУЄ      → 203.0.113.66
    зловмисник через nginx, nginx ПЕРЕЗАПИСУЄ  → 203.0.113.66
    зловмисник напряму на api:8000             → 10.28.0.3
```

Три блоки — три колонки з простого Python. Значення за замовчуванням (`127.0.0.1`) — це «лише peer», `*` — «вірити всім», адреса nginx — «вірити лише nginx». Тепер перевіримо те саме на справжньому стеку.

## Проблема 1: усі клієнти — це nginx { #all-are-nginx }

За nginx з'єднання з API відкриває **nginx**. Справжню адресу він передає в заголовку `X-Forwarded-For`, а uvicorn уміє її звідти взяти, але лише від адрес зі списку `FORWARDED_ALLOW_IPS`. За замовчуванням там `127.0.0.1`, а nginx у Compose — інший контейнер з іншою адресою.

Перевірка: `FORWARDED_ALLOW_IPS=127.0.0.1` (як за замовчуванням), три невдалі спроби входу через nginx:

```text
401 401 401
$ docker compose exec redis redis-cli --scan --pattern 'rate:*'
rate:login:10.28.0.10                    ← адреса контейнера nginx
```

Для застосунку всі клієнти — одна адреса. Один зловмисник, п'ять неправильних паролів — і **ніхто**, зокрема Дмитро, не може увійти п'ять хвилин.

## Проблема 2: «довіряти всім» — ліміту немає зовсім { #trust-all }

Перше, що спадає на думку, — `FORWARDED_ALLOW_IPS=*`. А в nginx за звичкою пишуть `$proxy_add_x_forwarded_for` — **дописати** адресу до того, що надіслав клієнт. Перевірка: вісім спроб, у кожній клієнт сам надсилає `X-Forwarded-For: 10.66.0.<номер>`:

```bash
for i in $(seq 1 8); do
  curl -s -o /dev/null -w "%{http_code} " -X POST localhost:8091/api/admin/token \
       -H 'Content-Type: application/json' -H "X-Forwarded-For: 10.66.0.$i" \
       -d '{"username":"admin","password":"guess'$i'"}'
done
```

```text
401 401 401 401 401 401 401 401          ← 429 так і не настав
$ docker compose exec redis redis-cli --scan --pattern 'rate:*'
rate:login:10.66.0.1
rate:login:10.66.0.2
rate:login:10.66.0.3
rate:login:10.66.0.4
rate:login:10.66.0.5
rate:login:10.66.0.6
rate:login:10.66.0.7
rate:login:10.66.0.8
```

Клієнт сам пише собі будь-яку «адресу», і кожна спроба — з «нового IP». Захист від перебору пароля обійдено одним заголовком.

??? question "Подумай: ліміт у кроці 8 — п'ять спроб на адресу. Скільки спроб за п'ять хвилин отримає зловмисник з цією конфігурацією?"
    Скільки завгодно: кожна спроба — з нової «адреси», і в кожної свій лічильник з одиницею. У кроці 8 є ще другий лічильник — невдачі на **ім'я** (`LOGIN_FAIL_LIMIT`, `login:fail:…`), і він від адреси не залежить. Він рано чи пізно закриє вхід під `admin` — але вже для всіх, разом з Дмитром. Ліміт на адресу якраз і потрібен, щоб зловмисник упирався першим, а не всі разом.

## Зміна: nginx перезаписує, uvicorn вірить лише nginx { #change }

Дві речі разом. У nginx — **перезаписати** заголовок адресою того, хто підключився до nginx:

```nginx title="nginx/nginx.conf (основне)"
upstream news_hub_api {
    server api:8000;
}

server {
    listen 80;
    server_name _;

    client_max_body_size 1m;          # API приймає JSON, не файли
    server_tokens off;                # без версії nginx у заголовку Server і на сторінках помилок

    # Заголовки безпеки ставить сам застосунок (middleware.SecurityHeadersMiddleware) — тут їх не дублюємо.
    # HSTS (Strict-Transport-Security) — лише в блоці `listen 443 ssl`, коли буде TLS: по http він не діє.

    # Перевірка самого nginx (healthcheck Compose): не залежить від API
    location = /nginx-health {
        access_log off;
        return 200 "ok\n";
    }

    # WebSocket живої стрічки (крок 9): /ws/news — ті самі заголовки адреси плюс Upgrade/Connection
    location /ws/ {
        proxy_pass http://news_hub_api;
        proxy_http_version 1.1;
        proxy_set_header Upgrade           $http_upgrade;
        proxy_set_header Connection        "upgrade";
        ...
        proxy_set_header X-Forwarded-For   $remote_addr;
        proxy_read_timeout 3600s;         # з'єднання живе довго; тиша довша за годину — закрити
    }

    location / {
        proxy_pass http://news_hub_api;
        proxy_http_version 1.1;
        proxy_set_header Host              $http_host;
        # Реальний IP клієнта — ПЕРЕЗАПИСУЄМО, а не дописуємо ($proxy_add_x_forwarded_for):
        # інакше клієнт сам надішле «X-Forwarded-For: будь-що» і обійде rate limit входу (крок 8).
        proxy_set_header X-Forwarded-For   $remote_addr;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 65s;           # webhook Telegram чекає відповідь до 60 с
    }
}
```

`$remote_addr` — адреса того, хто відкрив з'єднання з **nginx**, тобто справжній клієнт. `proxy_set_header X-Forwarded-For $remote_addr` замінює будь-який заголовок, що прийшов від клієнта, цією однією адресою.

У Compose — фіксована адреса nginx і довіра лише їй:

```yaml title="docker-compose.yml (фрагмент)"
  api:
    environment:
      <<: *app-env
      # Кому вірити в X-Forwarded-For: лише nginx (фіксована адреса нижче). Інакше IP клієнта підробляється.
      FORWARDED_ALLOW_IPS: ${NGINX_IP:-172.28.0.10}
    networks: [backend, edge]

  nginx:
    ports:
      - "${HTTP_PORT:-80}:80"
    networks:
      edge:
        ipv4_address: ${NGINX_IP:-172.28.0.10}    # та сама змінна, що й FORWARDED_ALLOW_IPS в api

networks:
  backend: {}                      # api, база, Redis, міграції, бот
  edge:                            # nginx ↔ api
    ipam:
      config:
        # Зайнята на машині (Pool overlaps…) — EDGE_SUBNET і NGINX_IP у .env, файли не правити
        - subnet: ${EDGE_SUBNET:-172.28.0.0/24}
```

??? question "Подумай: навіщо nginx фіксована адреса? Хіба не можна написати `FORWARDED_ALLOW_IPS: nginx`?"
    uvicorn порівнює адресу з'єднання з адресами зі списку, а не з іменами. Адресу контейнера Docker видає сам, і після перезапуску вона може змінитися. Тому мережі `edge` задано підмережу, а nginx у ній — постійну адресу `ipv4_address`. Ту саму адресу отримує `FORWARDED_ALLOW_IPS`.

Адреса nginx записана один раз — у змінній `NGINX_IP`, і `FORWARDED_ALLOW_IPS`, і `ipv4_address` беруть її звідти, тож розійтися вони не можуть. Типово мережа `edge` — `172.28.0.0/24`, а nginx — `172.28.0.10`.

Якщо на машині цю підмережу вже займає інша мережа Docker, запуск упаде ще до першого контейнера. Так сталося і на машині, де перевірялась ця сторінка (там уже була мережа `172.28.0.0/16`):

```text
$ docker compose up -d --wait
 Network nh11book_edge  Creating
 Network nh11book_edge  Error
failed to create network nh11book_edge: Error response from daemon: invalid pool request: Pool overlaps with other one on this address space
```

Тоді в `.env` задають обидві змінні разом — `NGINX_IP` має лежати в `EDGE_SUBNET`:

```bash title=".env (фрагмент)"
EDGE_SUBNET=10.28.0.0/24
NGINX_IP=10.28.0.10
```

`docker-compose.yml` при цьому не змінюється. Без змінних `docker compose config` показує ті самі `172.28.0.10` і `172.28.0.0/24`. Як знайти, хто зайняв підмережу, — [Типові помилки](checkpoint.md#mistakes).

`FORWARDED_ALLOW_IPS` uvicorn читає сам (це змінна середовища для параметра `--forwarded-allow-ips`), а читання заголовків проксі в нього ввімкнене за замовчуванням. Коду застосунку змінювати не довелось: `request.client.host` просто стає справжньою адресою.

```mermaid
sequenceDiagram
    participant C as клієнт
    participant N as nginx 172.28.0.10
    participant U as uvicorn (api)
    participant R as Redis
    Note over C,R: було: $proxy_add_x_forwarded_for + FORWARDED_ALLOW_IPS=*
    C->>N: X-Forwarded-For: 10.66.0.1 (вигадано)
    N->>U: X-Forwarded-For: 10.66.0.1, адреса клієнта
    Note over U: довіряє всім → клієнт = крайній лівий, тобто вигаданий
    U->>R: INCR rate:login:10.66.0.1
    Note over C,R: стало: nginx перезаписує, uvicorn вірить лише nginx
    C->>N: X-Forwarded-For: 10.66.0.1 (вигадано)
    N->>U: X-Forwarded-For: адреса клієнта ($remote_addr)
    U->>U: з'єднання від 172.28.0.10 — є у FORWARDED_ALLOW_IPS
    U->>R: INCR rate:login:адреса клієнта
```

Як uvicorn вибирає адресу клієнта (покроково, для запиту з кодом кроку):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. клієнт → nginx"]
        direction LR
        A1["TCP від клієнта"] --> B1["заголовок клієнта<br>X-Forwarded-For: 10.66.0.1"]
    end
    subgraph S2 ["2. nginx → api"]
        direction LR
        A2["proxy_set_header<br>X-Forwarded-For $remote_addr"] --> B2["заголовок замінено<br>на адресу клієнта"]
    end
    subgraph S3 ["3. uvicorn: від кого з'єднання?"]
        direction LR
        A3{"адреса з'єднання<br>у FORWARDED_ALLOW_IPS?"} -- "так" --> B3["взяти адресу<br>з X-Forwarded-For"]
        A3 -- "ні" --> C3["заголовок ігнорується<br>client = адреса з'єднання"]
    end
    subgraph S4 ["4. middleware"]
        direction LR
        A4["request.client.host"] --> B4["INCR rate:login:адреса"]
    end
    S1 --> S2 --> S3 --> S4

    class A1,A2,A4 step
    class B1 warning
    class B2,B3,B4 success
    class A3 decision
    class C3 step
```

## Результат { #result }

Ті самі спроби з вигаданим `X-Forwarded-For`, через nginx, з кодом кроку — сім разів:

```text
401 401 401 401 401 429 429
$ docker compose exec redis redis-cli --scan --pattern 'rate:*'
rate:login:10.28.0.1                     ← справжня адреса клієнта
$ curl -X POST localhost:8091/api/admin/token … (правильний пароль, з того самого комп'ютера)
{"detail":"забагато запитів: 5 за 300 с; спробуй через 299 с"}
```

??? question "Подумай: запити йшли з того самого комп'ютера, де працює Docker. Чому «справжня адреса» — `10.28.0.1`, а не `127.0.0.1`?"
    Запит на `localhost:8091` потрапляє в nginx через перенаправлення порту Docker, і для nginx він приходить зі **шлюзу** мережі `edge` — першої адреси підмережі `10.28.0.0/24`. З типовою підмережею це було б `172.28.0.1`. На сервері тут буде публічний IP клієнта.

Вигадані `10.66.0.x` до Redis не дійшли зовсім, і правильний пароль з **цієї** адреси теж чекає п'ять хвилин — так і має бути: з цієї адреси перебирали пароль.

Інший клієнт — окремий контейнер у мережі `edge`, наприклад Дмитро з іншого комп'ютера, — у цей самий час входить через nginx без перешкод, хоч і теж надсилає вигаданий заголовок:

```text
$ docker run --rm --network nh11book_edge curlimages/curl:8.11.1 sh -c '…'
    inet 10.28.0.3/24 brd 10.28.0.255 scope global eth0
{"access_token":"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdW…
```

А якщо той самий контейнер піде **повз nginx**, напряму на `api:8000`, і підставить заголовок сам?

```text
$ curl -X POST http://api:8000/api/admin/token -H "X-Forwarded-For: 10.77.0.$i" …   # ×3
401 401 401
$ docker compose exec redis redis-cli --scan --pattern 'rate:*'
rate:login:10.28.0.1
rate:login:10.28.0.3                     ← заголовок проігноровано: 10.28.0.3 — не nginx
```

У журналі uvicorn адреса клієнта — вже після підстановки, з портом `0` (порт клієнта nginx не передає):

```text
INFO:     10.28.0.1:0 - "GET /api/news/count HTTP/1.1" 200 OK
```

## Два шари, кожен закриває свою дірку { #two-layers }

??? question "Подумай: якщо uvicorn вірить лише nginx, навіщо ще й перезапис у nginx? І навпаки: якщо nginx перезаписує, навіщо обмежувати довіру uvicorn?"
    Кожен шар закриває свою дірку. **Довіра лише nginx** закриває обхід напряму: хто дістався до `api:8000` повз nginx (інший контейнер у мережі, помилково відкритий порт), не може назвати себе ким завгодно. **Перезапис у nginx** гарантує, що до API доходить одна адреса — та, яку бачив nginx, — і жоден читач заголовка не візьме вигадану. Перевірка нижче — усі поєднання.

Усі поєднання перевірено на uvicorn 0.58 (версія з образу; у `requirements.txt` — `uvicorn[standard]>=0.30`). Для кожного рядка — сім спроб через nginx з вигаданим заголовком і три спроби напряму на `api:8000`:

| nginx | `FORWARDED_ALLOW_IPS` | Через nginx, вигаданий заголовок | Напряму на `api:8000`, вигаданий заголовок |
|---|---|---|---|
| `$remote_addr` (код кроку) | лише nginx | `401 ×5, 429 ×2`, ключ — справжня адреса | ігнорується, ключ — справжня адреса |
| `$proxy_add_x_forwarded_for` | лише nginx | `401 ×5, 429 ×2`, ключ — справжня адреса | ігнорується |
| `$remote_addr` | `*` | `401 ×5, 429 ×2`, ключ — справжня адреса | **`rate:login:10.77.0.1`, `.2`, `.3` — обхід** |
| `$proxy_add_x_forwarded_for` | `*` | **8 × `401`, 8 різних ключів — обхід** | **обхід** |
| будь-який | `127.0.0.1` (за замовчуванням) | ключ — адреса nginx: усі клієнти одні | — |

- **Довіра лише nginx** закриває обхід напряму (третій рядок показує, що буває без неї).
- **Перезапис у nginx** гарантує одну адресу в заголовку. Uvicorn і з дописаним списком бере крайню праву адресу, якій не довіряє, — тому другий рядок теж працює. Але на це покладається вже не конфігурація, а поведінка конкретної версії; інші читачі заголовка (журнали, `X-Real-IP`, інший сервер замість uvicorn) можуть узяти крайню ліву — вигадану.

Тому в коді кроку — обидва шари.

## Решта `nginx.conf` { #nginx-rest }

Кожен рядок `nginx.conf` має свою причину. Пройдімо їх.

**`upstream news_hub_api { server api:8000; }`.** `api` — ім'я сервісу в мережі `edge`. Адресу за цим іменем nginx визначає **один раз, при старті**: нову копію `api` він не побачить до `nginx -s reload` ([розділ 5](deploy.md#replicas)).

**`proxy_set_header Host $http_host`.** Передати `Host` разом з портом, як його надіслав клієнт. `$host` порт відкидає: застосунок, що порівнює `Origin` з `Host` (CSRF у Django), за nginx на порту 8080 відхилятиме кожну форму.

**`X-Forwarded-Proto $scheme`.** `http` чи `https` — щоб застосунок за проксі знав, як до нього прийшли ([HTTPS](deploy.md#https)).

**`client_max_body_size 1m`.** Тіло більше за 1 МБ відхиляє nginx (`413`), ще до Python. Застосунок має такий самий ліміт з кроку 8 (`max_body_size`), але nginx не пропускає такий запит навіть до uvicorn. `max_length` у Pydantic перевіряється ще пізніше — вже після того, як тіло прочитано.

**`server_tokens off`.** Без нього nginx пише свою версію в заголовок `Server: nginx/1.x.y` і на сторінки помилок (`502`, `413`) — підказка, які відомі вразливості саме цієї версії пробувати. З ним — просто `Server: nginx`:

```text
$ curl -sI localhost:8091/nginx-health | grep -i server
Server: nginx
```

Це ж перевіряє smoke-тест [кроку 12](../12_ci_cd/what_to_check.md).

**Заголовків безпеки в nginx немає.** `X-Content-Type-Options`, `X-Frame-Options`, CSP ставить застосунок ([крок 8](../08_security/admin_jwt.md#security-headers)) — і вони однакові з nginx і без нього, в тестах і на сервері. Дублювати їх `add_header` у nginx означало б мати два місця, які з часом розійдуться.

**HSTS — ні.** `Strict-Transport-Security` браузер враховує лише на `https`; його місце — блок `listen 443 ssl` у тому, хто знімає TLS ([HTTPS](deploy.md#https)).

**`proxy_read_timeout 65s`.** Webhook Telegram чекає відповідь до 60 с — nginx не має обірвати раніше.

**`location /ws/`.** WebSocket живої стрічки з кроку 9. Без `proxy_http_version 1.1` і заголовків `Upgrade`/`Connection` nginx перетворив би рукостискання на звичайний запит, і браузер отримав би `400` замість `101 Switching Protocols`. `proxy_read_timeout 3600s` — з'єднання живе довго; сервер шле ping кожні 25 с, тож тиша довша за годину означає, що клієнта вже немає.

**`location = /nginx-health`.** Healthcheck самого nginx, що не залежить від API: інакше nginx ставав би «unhealthy» щоразу, коли перезапускається API.

**Дві мережі — теж захист.** База й Redis — лише в `backend`, nginx — лише в `edge`. Навіть якщо nginx зламають, до `postgres:5432` з нього немає маршруту, а портів назовні в бази й Redis немає зовсім.

## Правило { #rule }

!!! tip "Правило"
    За проксі адреса клієнта — це заголовок, а заголовок може написати будь-хто. Проксі **перезаписує** `X-Forwarded-For` адресою, яку бачить сам (`$remote_addr`), а застосунок вірить цьому заголовку **лише від адреси свого проксі** (`FORWARDED_ALLOW_IPS`), ніколи `*`.

**Документація:** [nginx `ngx_http_proxy_module`](https://nginx.org/en/docs/http/ngx_http_proxy_module.html), [змінні nginx](https://nginx.org/en/docs/varindex.html), [uvicorn settings — `--proxy-headers`, `--forwarded-allow-ips`](https://www.uvicorn.org/settings/), [Compose networks](https://docs.docker.com/reference/compose-file/networks/).

## Підсумок { #summary }

- За проксі `request.client.host` — адреса проксі. Без налаштувань усі клієнти для rate limit — одна людина.
- Справжню адресу проксі передає в `X-Forwarded-For`, але цей заголовок може написати й клієнт.
- `FORWARDED_ALLOW_IPS=*` і дописаний заголовок (`$proxy_add_x_forwarded_for`) дають зловмиснику обрати собі будь-яку адресу — ліміт входу перестає працювати.
- Правильно — два шари: nginx перезаписує заголовок (`$remote_addr`), uvicorn вірить лише адресі nginx (`FORWARDED_ALLOW_IPS=${NGINX_IP}`), а адреса nginx фіксована й записана в одному місці.
- Решта `nginx.conf`: `Host $http_host`, `client_max_body_size`, `server_tokens off`, WebSocket-локація, власний `/nginx-health`; дві мережі відрізають nginx від бази.

## Перевір себе { #self-check }

1. Що буде в ключі rate limit, якщо забути задати `FORWARDED_ALLOW_IPS`?
2. Чим `$remote_addr` відрізняється від `$proxy_add_x_forwarded_for`?
3. Навіщо `NGINX_IP` — одна змінна для двох місць?
4. Хтось зайшов у мережу Docker і звертається до `api:8000` напряму з вигаданим заголовком. Що захищає ліміт входу?

??? success "Відповіді"
    1. Адреса nginx (`rate:login:10.28.0.10` у перевірці): uvicorn за замовчуванням вірить лише `127.0.0.1`, заголовок від nginx ігнорує. Усі клієнти ділять один лічильник.
    2. `$remote_addr` — лише адреса того, хто підключився до nginx. `$proxy_add_x_forwarded_for` — те, що надіслав клієнт, плюс ця адреса через кому: вигадане значення клієнта лишається в заголовку.
    3. `FORWARDED_ALLOW_IPS` в `api` і `ipv4_address` в `nginx` мусять збігатися. Одна змінна — розійтися вони не можуть, навіть коли через зайняту підмережу адресу доводиться міняти.
    4. Довіра лише nginx: з'єднання не від `NGINX_IP`, тож uvicorn заголовок ігнорує і бачить справжню адресу з'єднання (`rate:login:10.28.0.3` у перевірці).

**Далі:** [Секрети в `.env`](env_secrets.md) — звідки беруться пароль бази й хеш пароля адміна.

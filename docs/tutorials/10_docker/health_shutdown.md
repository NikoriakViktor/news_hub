---
title: "Docker healthcheck без curl і коректна зупинка"
description: "Як зробити healthcheck у Docker для Python без curl, чим health відрізняється від ready, чому docker stop чекає 10 секунд і як виправити CMD."
---

# Docker healthcheck без curl і коректна зупинка

**Коротко.** У slim-образі немає `curl`, тому перевіряй застосунок через Python: `python -c` з `urllib.request.urlopen`. Якщо `docker stop` чекає 10 секунд і вбиває процес з кодом `137`, запиши `CMD` списком у квадратних дужках: тоді uvicorn отримає сигнал і закриє з'єднання сам.

> Крок 10 · розділ 4 з 4. Код: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/news_hub/api.py), [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/Dockerfile), [`tests/integration/test_health.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/tests/integration/test_health.py).
> Теорія: [Частина X. Docker, Compose і CI/CD](../../10_docker_and_ci/README.md).

> **Що ти винесеш з цього розділу.** Як Docker дізнається, що застосунок не просто «запущений», а справді працює; чим «живий» відрізняється від «готовий»; і чому одна дужка в `CMD` вирішує, чи закриє застосунок з'єднання при зупинці, чи його вб'ють через 10 секунд.

## Задача { #task }

Контейнер запущено. Docker бачить лише одне: процес PID 1 працює чи ні. Але процес може працювати й не відповідати, а може відповідати, коли база недоступна. І зупиняти його треба так, щоб він встиг закрити з'єднання з базою, Redis і сесію бота: це код після `yield` у `lifespan` ([крок 1](../01_fastapi_basics/index.md)).

Два питання й одна вимога:

- **живий?** — процес відповідає на HTTP;
- **готовий?** — база й Redis доступні, можна слати запити;
- `docker stop` має завершувати застосунок за секунди, з кодом 0 і виконаним `lifespan`.

## Спершу — без Docker { #plain-python }

Коли ти запускав `fastapi dev` у терміналі, на всі три питання відповідав **ти сам**:

- «живий?» — дивився в термінал: є рядки журналу, `curl localhost:8000/health` відповідає;
- «готовий?» — пам'ятав, що запустив `docker compose up redis`, і бачив помилки в журналі, якщо забув;
- «зупинити» — натискав `Ctrl+C`, uvicorn отримував `SIGINT`, друкував `Shutting down` і виконував код після `yield` у `lifespan`.

У контейнері тебе поруч немає. Docker — лише програма: він бачить, що процес PID 1 існує, і більше нічого. Отже, ці три відповіді треба **дати йому у формі, яку він розуміє**: HTTP-ендпоінт, команда перевірки і сигнал, який дійде до uvicorn.

## Ідея: черговий лікар { #idea }

У лікарні черговий обходить палати двічі:

- **«Пацієнт дихає?»** — швидко, без обладнання. Ні — кличе реанімацію (перезапуск).
- **«Пацієнта можна відправити на процедуру?»** — чи готові аналізи, чи працює рентген. Ні — процедуру відкладають, а пацієнта **не** реанімують: він живий, просто рентген зламався.

А коли зміна закінчується, лікар не тікає посеред операції: його попереджають заздалегідь (`SIGTERM`), він закінчує розпочате, передає записи (`lifespan`) і йде. Якщо не встиг за відведений час — його виводять силоміць (`SIGKILL`).

| Лікарня | News Hub у контейнері |
|---|---|
| «дихає?» | `GET /health` — `HEALTHCHECK` |
| «можна на процедуру?» | `GET /health/ready` — база й Redis |
| реанімація | перезапуск контейнера |
| «кінець зміни, закінчуй» | `SIGTERM` від `docker stop` |
| виводять силоміць | `SIGKILL`, `exit 137` |

## Зміна 1: `/health` і `/health/ready` { #ready }

| Ендпоінт | Питання | Хто питає | Не так — що робити |
|---|---|---|---|
| `GET /health` | процес відповідає? | `HEALTHCHECK` образу | перезапустити контейнер |
| `GET /health/ready` | база й Redis доступні? | балансувальник, Compose (крок 11) | не слати запитів, почекати |

Чому не одна перевірка: якщо впала база, перезапуск API не допоможе — лише створить хвилю перезапусків. Тому `/health` бази не торкається, а `/health/ready` каже, чого саме бракує, — без адреси бази й тексту помилки (вони лише в журналі):

```python title="news_hub/api.py (фрагмент)"
@app.get("/health", tags=["system"], summary="Процес живий (liveness)", description=HEALTH_DOC)
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["system"], summary="База й Redis доступні (readiness)", description=READY_DOC,
         responses={200: {"description": "База й Redis відповідають.",
                         "content": {"application/json": {"example": {
                             "status": "ok", "checks": {"database": "ok", "redis": "ok"}}}}},
                    503: {"description": "База чи Redis недоступні: сервер живий, але запити з даними не обробить.",
                         "content": {"application/json": {"example": {
                             "status": "unavailable", "checks": {"database": "ok", "redis": "ConnectionError"}}}}}})
async def ready(db: SessionDep, redis: RedisDep) -> JSONResponse:
    """Назовні — лише «ok»/назва винятку: адреса бази й текст помилки лишаються в журналі."""
    checks: dict[str, str] = {}
    try:
        await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as error:
        logger.warning("readiness: база недоступна: %s", error)
        checks["database"] = type(error).__name__
    try:
        await redis.ping()
        checks["redis"] = "ok"
    except Exception as error:
        logger.warning("readiness: Redis недоступний: %s", error)
        checks["redis"] = type(error).__name__
    ok = all(value == "ok" for value in checks.values())
    return JSONResponse({"status": "ok" if ok else "unavailable", "checks": checks},
                        status_code=200 if ok else 503)
```

- `SessionDep`, `RedisDep` — ті самі залежності, що в інших ендпоінтах (кроки 3 і 4): перевіряємо саме ті з'єднання, якими користується застосунок.
- `except Exception` тут доречний: будь-яка помилка означає «не готовий», а її тип — підказка для людини (`OperationalError`, `ConnectionError`).
- Обидва ендпоінти — у `PUBLIC` у `tests/integration/test_admin_api.py`: Docker і балансувальник питають без токена.

### Чому Redis — в `app.state`, а не новий на кожен запит { #app-state }

`RedisDep` не створює клієнта: `get_redis` бере готовий об'єкт з `request.app.state.redis`. Його створює `lifespan` один раз при старті, а закриває — після `yield`:

```python title="news_hub/api.py (фрагмент lifespan)"
    app.state.redis = make_redis()       # таблиці створює міграція: alembic upgrade head
    app.state.llm = make_llm()           # None — немає ключа: аналіз відповідатиме 503
    …
    yield
    …
    if app.state.llm is not None:
        await app.state.llm.aclose()     # HTTP-сесія клієнта LLM
    await app.state.redis.aclose()       # після зупинки — закрити з'єднання з Redis
    await engine.dispose()               # і пул з'єднань з базою
```

Так тримаються **усі** довгоживучі ресурси з кроків 4–9: клієнт Redis, кеш новин поверх нього, HTTP-клієнти (LLM, бот, пошук у мережі). Причини три, і всі три видно саме в контейнері:

1. **Пул з'єднань.** Клієнт Redis чи HTTP-клієнт тримає відкриті TCP-з'єднання й перевикористовує їх. Новий клієнт на кожен запит — нове з'єднання щоразу: повільно, а під навантаженням закінчуються порти й ліміти з'єднань Redis.
2. **Одна точка закриття.** Те, що відкрив `lifespan`, він же й закриває після `yield`. Це й є «коректна зупинка»: щойно `SIGTERM` дійде до uvicorn ([нижче](#stop)), він виконає ці `aclose()`. Ресурс, створений «десь у handler», закрити при зупинці нема кому.
3. **Readiness перевіряє справжнє.** `/health/ready` пінгує той самий об'єкт з `app.state`, через який працюють `/api/news` і бот. Перевірка окремого, щойно створеного клієнта могла б сказати «ok», а робочий пул — бути зламаним (наприклад, `REDIS_URL` прочитано інакше).

Сесія бази — навпаки, **на запит** (`get_db`, крок 3): вона несе транзакцію одного запиту. А пул з'єднань під нею (`engine`) — теж один на процес, і його закриває `engine.dispose()` у тому самому `lifespan`.

??? question "Подумай: `WEB_CONCURRENCY=2` — скільки клієнтів Redis буде в контейнері?"
    Два: кожен worker — окремий процес Python зі своїм `lifespan` і своїм `app.state`. Об'єкти в пам'яті між процесами не діляться. Тому все спільне між процесами (кеш, rate limit, слот збирача `collector:slot`) живе **в самому Redis**, а не в `app.state`: в `app.state` лише клієнт, тобто «телефон», а не «дані».

Шлях запиту `GET /health/ready`, коли Redis недоступний (як у [розділі 3](user_data_env.md#localhost)):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph R1 ["1. залежності"]
        direction LR
        D1["SessionDep<br>сесія бази"] ~~~ D2["RedisDep<br>redis://localhost:6379"]
    end
    subgraph R2 ["2. база"]
        direction LR
        B1["SELECT 1"] --> B2["checks.database<br>= ok"]
    end
    subgraph R3 ["3. Redis"]
        direction LR
        P1["PING"] --> P2["Connection refused"] --> P3["журнал: WARNING<br>checks.redis = ConnectionError"]
    end
    subgraph R4 ["4. відповідь"]
        direction LR
        O1{"усі ok?"} -- "ні" --> O2["503<br>status: unavailable"]
    end
    R1 --> R2 --> R3 --> R4

    class D1,D2,B1,P1 step
    class B2 success
    class P2 error
    class P3 warning
    class O1 decision
    class O2 error
```

## Результат: три випадки в тестах { #ready-tests }

```python title="tests/integration/test_health.py (фрагмент)"
MISSING_DB = "sqlite+aiosqlite:////nonexistent-dir/secret-name.db"


def test_database_down_is_503_but_process_is_alive(anon: TestClient) -> None:
    break_database()
    response = anon.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"] == {"database": "OperationalError", "redis": "ok"}
    assert "secret-name" not in response.text             # шлях/адреса бази — лише в журнал, не назовні
    assert anon.get("/health").status_code == 200         # liveness не залежить від бази: не перезапускати
```

```text
$ pytest -q tests/integration/test_health.py
...                                                                      [100%]
3 passed in 0.81s
```

??? question "Подумай: навіщо в тесті перевірка, що `secret-name` немає у відповіді?"
    `/health/ready` публічний: його питають без токена (Docker, балансувальник). Якби відповідь містила текст помилки, то разом з `OperationalError` назовні пішли б шлях до файлу бази чи адреса PostgreSQL з іменем користувача. Тест гарантує, що детальна помилка лишається в журналі, а назовні — лише назва винятку.

Недоступну базу тест імітує SQLite-файлом у каталозі, якого немає; Redis — портом 1, де ніхто не слухає. Третій тест — усе доступне → `200` і `{"status": "ok", "checks": {"database": "ok", "redis": "ok"}}`.

## Зміна 2: `HEALTHCHECK` без curl { #healthcheck }

```dockerfile title="Dockerfile (фрагмент)"
# «Процес живий?» — python з образу, бо curl у slim немає. /health не торкається бази (див. api.py).
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
```

```text
$ docker run --rm news_hub:10 which curl          # нічого, exit 1
```

| Параметр | Значення | Що означає |
|---|---|---|
| `--interval` | `30s` | перевіряти раз на 30 с |
| `--timeout` | `5s` | перевірка довша за 5 с — невдала; тому в `urlopen` `timeout=4` — менше за 5 |
| `--start-period` | `30s` | перші 30 с невдачі не рахуються: імпорт aiogram, google-genai і anthropic займає кілька секунд |
| `--retries` | `3` | `unhealthy` — після трьох невдач поспіль |

??? question "Подумай: чому б не поставити в `HEALTHCHECK` перевірку `/health/ready` — вона ж точніша?"
    Бо `HEALTHCHECK` відповідає на питання «перезапускати?». Якщо впаде Redis, `/health/ready` скаже `503`, Docker позначить контейнер `unhealthy`, і оркестратор почне його перезапускати. Перезапуск Redis не полагодить, зате кожен новий контейнер знову не пройде перевірку — хвиля перезапусків замість одного «зачекайте». Готовність питає той, хто вирішує, **куди слати запити** (Compose, балансувальник), а не той, хто вирішує, кого вбивати.

`urlopen` кидає виняток на помилку з'єднання і на код ≥ 400 → `python -c` завершується з кодом 1 → перевірка невдала. Адреса — `127.0.0.1`: перевірка виконується **всередині** контейнера.

```text
$ docker ps
NAMES     STATUS
api       Up 3 seconds (health: starting)
…
api       Up 18 seconds (healthy)
```

`healthy` з'явився раніше за 30 с: у стартовий період Docker перевіряє частіше (`--start-interval`, за замовчуванням 5 с). Тест `test_healthcheck_reports_healthy` запускає контейнер з `--health-interval=1s`, щоб не чекати.

## Зміна 3: `CMD` в exec-формі { #stop }

`docker stop` надсилає процесу з **PID 1** сигнал `SIGTERM` і чекає (за замовчуванням 10 секунд, `-t` змінює). Не завершився — `SIGKILL`, без жодного шансу прибрати за собою. Хто ж PID 1, залежить від форми `CMD`:

```dockerfile
CMD ["uvicorn", "news_hub.api:app", "--host", "0.0.0.0", "--port", "8000"]   # exec-форма: PID 1 — uvicorn
CMD uvicorn news_hub.api:app --host 0.0.0.0 --port 8000                      # shell-форма: PID 1 — /bin/sh -c
```

```text
$ docker top api
COMMAND
/usr/local/bin/python3.12 /usr/local/bin/uvicorn news_hub.api:app --host 0.0.0.0 --port 8000

$ docker top api-shell-form
COMMAND
/bin/sh -c uvicorn news_hub.api:app --host 0.0.0.0 --port 8000
/usr/local/bin/python3.12 /usr/local/bin/uvicorn news_hub.api:app --host 0.0.0.0 --port 8000
```

(Стовпчик PID тут прибрано: `docker top` показує номери процесів з боку машини, і вони щоразу інші.) Усередині контейнера перший процес — PID 1 (`Finished server process [1]` у журналі нижче).

```mermaid
sequenceDiagram
    participant D as docker stop
    participant S as PID 1: /bin/sh -c
    participant U as uvicorn
    participant E as PID 1: uvicorn
    Note over D,U: shell-форма
    D->>S: SIGTERM
    Note over S: sh не передає сигнал дочірньому процесу
    D-->>D: чекає 10 с
    D->>S: SIGKILL (усе в контейнері)
    Note over U: lifespan не виконано, exit 137
    Note over D,E: exec-форма
    D->>E: SIGTERM
    E->>E: дочекатися запитів, lifespan:<br>закрити Redis, базу, бота
    E-->>D: exit 0 за 1–2 с
```

```text
--- exec-форма
$ time docker stop -t 10 api
real    0m1.762s
$ docker inspect -f '{{.State.ExitCode}}' api
0
$ docker logs api
INFO:     Shutting down
INFO:     Waiting for application shutdown.
INFO:     Application shutdown complete.
INFO:     Finished server process [1]

--- shell-форма
$ time docker stop -t 10 api-shell-form
real    0m10.335s
$ docker inspect -f '{{.State.ExitCode}}' api-shell-form
137
```

??? question "Подумай: у shell-формі uvicorn теж працює і теж уміє обробляти `SIGTERM`. Чому ж він не завершився сам?"
    Бо сигнал до нього **не дійшов**. `docker stop` надсилає `SIGTERM` лише PID 1, а PID 1 тут — `/bin/sh -c`. Цей `sh` запустив uvicorn дочірнім процесом і чекає на нього; пересилати сигнали дітям він не вміє. Для ядра Linux PID 1 ще й особливий: сигнали без явного обробника він ігнорує. Тож `sh` мовчки пропускає `SIGTERM`, uvicorn про нього не знає, а через 10 с ядро вбиває все `SIGKILL`.

137 = 128 + 9 (`SIGKILL`). У журналі shell-форми немає ні `Shutting down`, ні `Application shutdown complete`: `lifespan` не виконався, з'єднання не закрито.

`-t 10` тут — те саме значення, що й за замовчуванням, записане явно (так робить і тест `test_docker_stop_is_graceful`). Якщо в налаштуваннях Docker на твоїй машині стоїть менший час очікування, застосунок можуть убити посеред коректного завершення: `exit 137` навіть з exec-формою. Перевір: `docker inspect -f '{{.Config.StopTimeout}}' api`.

## Зміна 4: один процес на контейнер { #workers }

Стартовий `Dockerfile` запускав `--workers 4`. Пам'ять трьох контейнерів через 25 с після старту:

```text
$ docker stats --no-stream
NAME      MEM USAGE / LIMIT
old1      1.065GiB / …      ← старий образ, --workers 4
api1      271.8MiB / …      ← крок 10, один процес
api2      561.8MiB / …      ← крок 10, -e WEB_CONCURRENCY=2
```

Кожен worker — окремий процес з усіма бібліотеками:

```text
$ docker top api2
COMMAND
/usr/local/bin/python3.12 /usr/local/bin/uvicorn news_hub.api:app --host 0.0.0.0 --port 8000
/usr/local/bin/python3.12 -B -c from multiprocessing.resource_tracker import main;main(…)
/usr/local/bin/python3.12 -B -c from multiprocessing.spawn import spawn_main; spawn_main(…) --multiprocessing-fork
/usr/local/bin/python3.12 -B -c from multiprocessing.spawn import spawn_main; spawn_main(…) --multiprocessing-fork
```

У контейнері краще **один процес на контейнер**, а масштаб — кількістю контейнерів ([крок 11](../11_compose_deploy/index.md)): тоді ліміт пам'яті, перезапуск і журнал стосуються одного процесу. Якщо все ж треба кілька — `-e WEB_CONCURRENCY=2` (uvicorn читає цю змінну сам, за замовчуванням 1), без перезбирання образу.

??? question "Подумай: зі збирачем за розкладом ([крок 9](../09_telegram_bot/scheduled_collector.md)) і `WEB_CONCURRENCY=2` — скільки разів на інтервал збиратимуться новини?"
    Один. Кожен worker запускає свій цикл `run_schedule`, але перед збором обидва роблять `SET collector:slot NX EX …` у **спільному** Redis — слот отримує лише один. Те саме буде з двома контейнерами в кроці 11. Саме тому координація — в Redis, а не в пам'яті процесу.

## Правило { #rule }

!!! tip "Правило"
    Дві перевірки: `/health` — «процес живий» (`HEALTHCHECK`, не торкається бази), `/health/ready` — «залежності доступні» (`503`, назовні лише назва помилки). `CMD` — лише в exec-формі (JSON-масив), щоб PID 1 був застосунком і `SIGTERM` запускав `lifespan`. Один процес на контейнер; більше — кількістю контейнерів.

## Підсумок { #summary }

1. **Дві перевірки.** `/health` — «процес відповідає» (для `HEALTHCHECK`, без бази); `/health/ready` — «база й Redis доступні» (`503` інакше, назовні — лише назва винятку).
2. **Довгоживучі клієнти — в `app.state`**, створені й закриті в `lifespan`; readiness перевіряє саме їх.
3. **`HEALTHCHECK` без curl**: `python -c "urllib.request.urlopen(…)"`, `timeout` менший за `--timeout`.
4. **Exec-форма `CMD`**: PID 1 — uvicorn, `SIGTERM` → `lifespan` → exit 0 за 1.8 с. Shell-форма — 10 с і `exit 137`.
5. **Один процес на контейнер**: 272 МіБ проти 562 МіБ з двома worker і 1.07 ГіБ зі старими чотирма; масштаб — кількістю контейнерів.

## Довідка { #reference }

| Що | Команда / значення |
|---|---|
| статус здоров'я | `docker ps` → `(health: starting)`, `(healthy)`, `(unhealthy)` |
| деталі перевірок | `docker inspect -f '{{json .State.Health}}' api` |
| процеси в контейнері | `docker top api` |
| зупинити з часом очікування | `docker stop -t 10 api` |
| код виходу | `docker inspect -f '{{.State.ExitCode}}' api`; 0 — сам, 137 — `SIGKILL` |
| пам'ять | `docker stats --no-stream` |
| кількість worker | `-e WEB_CONCURRENCY=2` |

## Перевір себе { #check }

1. База впала. Що відповість `/health`, що — `/health/ready`, і що зробить Docker?
2. Ти написав `CMD ["sh", "-c", "alembic upgrade head && uvicorn news_hub.api:app --host 0.0.0.0"]`. Це exec-форма. Чи буде зупинка коректною?
3. Навіщо закривати клієнт Redis у `lifespan`, якщо процес однаково завершується?

??? success "Відповіді"

    1. `/health` → `200`, `/health/ready` → `503` з `"database": "OperationalError"`. Docker нічого не зробить: `HEALTHCHECK` питає `/health`, контейнер лишається `healthy`. Балансувальник (крок 11) перестане слати запити, доки база не повернеться.
    2. Ні. Форма — exec, але PID 1 тепер `sh`, а uvicorn — його дитина: та сама проблема, що в shell-формі. Виправлення — `exec uvicorn …` всередині рядка (тоді `sh` замінює себе на uvicorn) або, краще, міграції окремим контейнером, як у [розділі 3](user_data_env.md#volume).
    3. Щоб коректно завершити розпочате: дочекатися відповідей на вже надіслані команди й закрити з'єднання, а не обірвати їх. Для HTTP-клієнтів (LLM, бот) — ще й щоб не лишити незакриті сесії з попередженнями в журналі. А головне — це дешево, бо все відкрите лежить в одному місці, `app.state`.

**Далі:** [Контрольна точка](checkpoint.md) — тести образу, практика, самоперевірка.

**Офіційна документація:** [Dockerfile reference](https://docs.docker.com/reference/dockerfile/) — `USER`, `CMD`, `HEALTHCHECK`; [Uvicorn: Settings](https://uvicorn.dev/settings/) — зупинка, проксі, воркери.

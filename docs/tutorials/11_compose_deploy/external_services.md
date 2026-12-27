---
title: "FastAPI не стартує через зовнішній сервіс: як виправити"
description: "Чому виняток у lifespan зупиняє весь API, коли Telegram недоступний, і як винести підключення у фонову задачу asyncio з повторами й коректною зупинкою."
---

# FastAPI не стартує через зовнішній сервіс: як виправити

**Коротко.** Виняток у `lifespan` зупиняє весь застосунок, тож недоступний Telegram може вимкнути сайт. Обов'язкові для старту лише база й Redis. Решту підключай у фоновій задачі `asyncio.create_task` з повторами й паузами, а помилку ключа `401` не повторюй, а запиши в журнал.

> Крок 11 · розділ 4 з 6. Код: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/news_hub/api.py) (`start_bot`, `register_bot`), [`tests/integration/test_telegram_webhook.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/tests/integration/test_telegram_webhook.py).
> Бот і webhook — [крок 9](../09_telegram_bot/index.md). Приклади для запуску: [`examples/compose_deploy/background_retry.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/background_retry.py), [`examples/compose_deploy/telegram_lifespan.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/telegram_lifespan.py).

> **Що ти винесеш з цього розділу.** Ти відрізнятимеш залежності, без яких застосунок не може працювати, від тих, без яких він лише робить менше. Ти побачиш, як недоступний Telegram у кроці 10 валить старт усього API, і перенесеш реєстрацію бота у фонову задачу з повторами. Ти перевіриш це в простому asyncio, на справжньому `lifespan` і в Compose з двійником Telegram, який з'являється пізніше за API.

## Задача { #task }

У `.env` задано бота: `BOT_TOKEN`, `TELEGRAM_WEBHOOK_URL`, `TELEGRAM_WEBHOOK_SECRET`. При старті API реєструє webhook у Telegram (`setWebhook`) і профіль бота (команди, опис, кнопка меню). А Telegram у цю мить недоступний: збій мережі, DNS, блокування на сервері — або, як у Compose з двійником, контейнер `twin` ще не запущений.

Олена відкриває стрічку новин у браузері. Чи має вона отримати помилку через те, що бот не може достукатися до Telegram?

??? question "Подумай: у `lifespan` News Hub створює підключення до бази, до Redis і до Telegram. Без якого з них API новин справді не може відповісти?"
    Без бази й Redis: новини лежать у базі, кеш і ліміти — у Redis. Саме їх перевіряє `/health/ready`. А Telegram потрібен лише боту. Стрічка новин, пошук, аналіз від Telegram не залежать. Якщо через Telegram не стартує весь API, то недоступність **чужого** сервісу забирає в користувачів **наш**.

## Ідея: ресторан відчиняється, навіть коли постачальник не бере трубку { #idea }

Ресторан відчиняється о дев'ятій. Адміністратор зранку дзвонить постачальнику риби — підтвердити доставку. Постачальник не бере трубку.

- **Погано:** адміністратор каже «поки не додзвонюся — не відчиняємо». Гості стоять під дверима, хоча кава, салати й десерти від риби не залежать.
- **Добре:** ресторан відчиняється вчасно. Помічник у підсобці передзвонює постачальнику: через хвилину, через дві, через п'ять — усе рідше, щоб не набридати. Поки риби немає, біля рибних страв у меню написано «сьогодні немає». Додзвонився — записав у журнал. А якщо постачальник відповів «ми з вами не працюємо» — передзвонювати безглуздо, помічник записує це й більше не дзвонить.

У коді: «відчинитися» — `yield` у `lifespan`, після якого uvicorn приймає запити. «Помічник у підсобці» — фонова задача `asyncio.create_task(register_bot(…))`. «Усе рідше» — паузи `1, 2, 5, 10, 30` секунд. «Ми з вами не працюємо» — `401` від Telegram, неправильний токен.

## Спершу — простий asyncio { #plain-python }

Скрипт [`background_retry.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/background_retry.py) моделює це без FastAPI й aiogram: «Telegram» з'являється через 1 с після старту, а «API» відповідає на `GET /api/news` кожні 0,5 с. Дві версії старту — чекати реєстрацію прямо в старті і реєструватися у фоні:

```python title="examples/compose_deploy/background_retry.py (головне)"
async def startup_blocking() -> None:
    await register()                                     # виняток тут = «Application startup failed»


async def register_with_retries(delays: tuple[float, ...] = (0.2, 0.4, 1.0)) -> bool:
    attempt = 0
    while True:
        try:
            await register()
            print(f"{t()}  бот зареєстрований (спроба {attempt + 1})")
            return True
        except ConnectionError as error:
            delay = delays[min(attempt, len(delays) - 1)]
            print(f"{t()}  Telegram недоступний ({error}): повтор через {delay} с")
            await asyncio.sleep(delay)
            attempt += 1
...
    setup = asyncio.create_task(register_with_retries())   # посилання тримаємо: задачу можна скасувати й дочекатися
    await serve_news(until=1.6)
```

```text
$ python examples/compose_deploy/background_retry.py
--- 1. реєстрація в старті
t=0.0 с  старт не вдався: Cannot connect to host telegram → жодного запиту новин
--- 2. реєстрація у фоні з повторами
t=0.0 с  GET /api/news → 200
t=0.0 с  Telegram недоступний (Cannot connect to host telegram): повтор через 0.2 с
t=0.2 с  Telegram недоступний (Cannot connect to host telegram): повтор через 0.4 с
t=0.5 с  GET /api/news → 200
t=0.6 с  Telegram недоступний (Cannot connect to host telegram): повтор через 1.0 с
t=1.0 с  GET /api/news → 200
t=1.5 с  GET /api/news → 200
t=1.6 с  telegram: setWebhook → ok
t=1.6 с  бот зареєстрований (спроба 4)
t=2.0 с  реєстрація завершилась: True, результат: True
```

??? question "Подумай: у другій версії новини віддаються з першої ж мілісекунди. Що в цьому простому коді ще не продумано для справжнього застосунку?"
    Кілька речей. Що робити при зупинці застосунку, якщо реєстрація ще триває (задачу треба скасувати)? Які помилки повторювати, а які ні: неправильний токен повтор не виправить, а `except Exception` сховав би в нескінченному циклі й помилку в нашому коді. Як не засипати журнал і Telegram, якщо збій триває годину (паузи мають рости до розумної межі). І як перевірити все це тестом за частки секунди, а не за хвилини. Код кроку відповідає на кожне з цих питань.

## Проблема: виняток у `lifespan` — старт не вдався { #problem }

У кроках 9–10 реєстрація була прямо в `lifespan` (у функції `start_bot`, яку він викликає):

```python title="steps/10_docker/news_hub/api.py (фрагмент start_bot)"
    if settings.webhook_url:
        await bot.set_webhook(settings.webhook_url, secret_token=settings.webhook_secret,
                              allowed_updates=allowed_updates(dp))
    await setup_bot_profile(bot, settings.webapp_url)
```

Перевірка на справжньому застосунку: скрипт [`telegram_lifespan.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/telegram_lifespan.py) запускає `lifespan` кроку з `BOT_TOKEN` і `TELEGRAM_API_URL=http://127.0.0.1:59999` (там ніхто не слухає), базою SQLite у пам'яті й `fakeredis`:

```text
$ python examples/compose_deploy/telegram_lifespan.py steps/10_docker
старт не вдався: TelegramNetworkError: HTTP Client says - ClientConnectorError: Cannot connect to host 127.0.0.1:59999 ssl:default [Connect call failed ('127.0.0.1', 59999)]
```

Виняток з `lifespan` означає для uvicorn «Application startup failed. Exiting.» У Compose це ланцюжок:

1. процес `api` завершився;
2. `restart: unless-stopped` перезапускає його;
3. знову виняток — і так по колу;
4. `api` ніколи не стає healthy;
5. nginx, що чекає `service_healthy`, не стартує;
6. **`GET /api/news` недоступний через те, що недоступний Telegram.**

Новини з ботом пов'язані лише тим, що бот їх показує.

## Зміна: реєстрація — фонова задача з повторами { #change }

```python title="news_hub/api.py (фрагмент)"
async def start_bot(app: FastAPI) -> None:
    app.state.telegram = settings = load_bot_settings()
    app.state.bot = app.state.dispatcher = app.state.bot_client = app.state.bot_setup = None
    if settings is None:
        return
    app.state.bot = bot = create_bot(settings.token, settings.api_url)
    signer = TokenSigner(app.state.admin) if app.state.admin is not None else None
    app.state.bot_client = client = NewsHubClient("http://news_hub", signer, transport=httpx.ASGITransport(app=app))
    app.state.dispatcher = dp = create_dispatcher(client, app.state.redis, telegram_admin_ids(app.state.admin),
                                                  settings.webapp_url)
    # Крок 11: реєстрація в Telegram — у фоні. Раніше збій мережі до Telegram у lifespan зупиняв старт
    # усього API («Application startup failed»): контейнер перезапускався по колу, новини були недоступні.
    app.state.bot_setup = asyncio.create_task(register_bot(bot, settings, allowed_updates(dp)))


TELEGRAM_RETRY_DELAYS = (1, 2, 5, 10, 30)       # секунд між спробами; далі — кожні 30 с


async def register_bot(bot: Bot, settings: BotSettings, updates: list[str]) -> bool:
    """setWebhook (якщо задано URL) і профіль бота (команди, опис, кнопка меню) — з повторами, доки Telegram
    не відповість. updates — типи update, які бот обробляє: без callback_query кнопки мовчали б.

    Неправильний токен (401) повтор не виправить — лише запис у журнал. True — зареєстровано.
    """
    for attempt in itertools.count():
        try:
            if settings.webhook_url:
                await bot.set_webhook(settings.webhook_url, secret_token=settings.webhook_secret,
                                      allowed_updates=updates)
            await setup_bot_profile(bot, settings.webapp_url)
            logger.info("Telegram: бот зареєстрований (спроба %s)", attempt + 1)
            return True
        except TelegramUnauthorizedError:
            logger.error("Telegram: BOT_TOKEN не прийнято (401) — бот не працюватиме, API працює")
            return False
        except (TelegramAPIError, OSError) as error:
            delay = TELEGRAM_RETRY_DELAYS[min(attempt, len(TELEGRAM_RETRY_DELAYS) - 1)]
            logger.warning("Telegram недоступний (%s): повтор через %s с", error, delay)
            await asyncio.sleep(delay)
    return False                                  # недосяжно: count() нескінченний; для mypy
```

І в кінці `lifespan` — зупинити задачу разом із застосунком:

```python title="news_hub/api.py (фрагмент lifespan)"
    yield
    ...
    if app.state.bot_setup is not None:
        app.state.bot_setup.cancel()          # ще повторює реєстрацію — зупинити разом із застосунком
```

Пройдімо рішення по одному.

**`asyncio.create_task(...)`.** `lifespan` не чекає Telegram: задача стартує, а `yield` настає одразу, і uvicorn починає приймати запити.

**Задача зберігається в `app.state.bot_setup`.** На неї є посилання: asyncio тримає лише слабке посилання на задачі, і задачу без жодного іншого посилання може прибрати збирач сміття посеред роботи. Крім того, її можна скасувати при зупинці й дочекатися в тесті.

??? question "Подумай: бот, диспетчер, клієнт API і задача реєстрації лежать в `app.state`. У кроці 1 сховище ми віддавали ендпоінтам через `Depends(get_store, scope='lifespan')`. Чому тут — `app.state`?"
    Ці об'єкти потрібні не лише ендпоінтам. Бота й Redis використовують фонові задачі (збирач за розкладом, ранковий дайджест, слухач Redis для WebSocket), webhook-ендпоінт і сповіщення. Їх створює сам `lifespan` у певному порядку (спершу Redis, потім диспетчер, який його використовує) і закриває у зворотному. Lifespan-залежність добре підходить для ресурсу, який потрібен **лише** ендпоінтам. Для спільних ресурсів, якими користуються фонові задачі й middleware, News Hub свідомо тримає одне місце — `lifespan` і `app.state`.

**Паузи `1, 2, 5, 10, 30`, далі — 30 с.** Швидко, якщо збій короткий; рідко, якщо довгий — не засипаємо журнал і Telegram. `min(attempt, len(...) - 1)` — після п'ятої спроби індекс більше не росте, і пауза лишається 30 с.

**`TelegramUnauthorizedError` → `return False`.** Неправильний токен повтор не виправить: один запис `ERROR`, далі тиша. Як «ми з вами не працюємо» від постачальника.

**`except (TelegramAPIError, OSError)`, а не `except Exception`.** Повторюємо лише мережеві й серверні збої. Помилка в нашому коді (`TypeError`, `KeyError`) не сховається в нескінченному циклі: задача завершиться з винятком, і його буде видно.

Покроково — що відбувається при старті з недоступним Telegram:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. lifespan"]
        direction LR
        A1["start_bot:<br>create_task(register_bot)"] --> B1["yield<br>API приймає запити"]
    end
    subgraph S2 ["2. спроба attempt"]
        direction LR
        A2["set_webhook<br>setup_bot_profile"] --> B2{"відповідь<br>Telegram?"}
    end
    subgraph S3 ["3. результат"]
        direction LR
        C3["200: INFO<br>return True"]
        D3["401: ERROR<br>return False"]
        E3["мережа: WARNING<br>sleep 1, 2, 5, 10, 30"]
    end
    S1 --> S2
    B2 -- "так" --> C3
    B2 -- "401" --> D3
    B2 -- "ні" --> E3
    E3 -- "attempt + 1" --> S2

    class A1,A2 step
    class B1,C3 success
    class B2 decision
    class D3 error
    class E3 warning
```

## Результат { #result }

Той самий скрипт, але з кодом кроку 11, з тією самою мертвою адресою:

```text
$ python examples/compose_deploy/telegram_lifespan.py steps/11_compose_deploy
11:18:22 WARNING news_hub: Telegram недоступний (HTTP Client says - ClientConnectorError: Cannot connect to host 127.0.0.1:59999 ssl:default [Connect call failed ('127.0.0.1', 59999)]): повтор через 1 с
11:18:23 WARNING news_hub: Telegram недоступний (…): повтор через 2 с
11:18:25 WARNING news_hub: Telegram недоступний (…): повтор через 5 с
застосунок стартував; реєстрація завершилась: False
```

Застосунок стартував і пропрацював 3,5 с, а реєстрація весь цей час тривала у фоні: паузи 1 і 2 с між спробами — точно за `TELEGRAM_RETRY_DELAYS`.

Тести — ті самі два випадки:

```python title="tests/integration/test_telegram_webhook.py (фрагмент)"
async def test_api_starts_while_telegram_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    port = free_port()                                                   # тут поки ніхто не слухає
    monkeypatch.setattr("news_hub.api.TELEGRAM_RETRY_DELAYS", (0.05,), raising=False)
    ...
    async with app.router.lifespan_context(app):
        await asyncio.sleep(0.2)                                         # кілька невдалих спроб
        assert not app.state.bot_setup.done()                            # API працює, реєстрація ще триває
        await twin.start(port=port)                                      # «Telegram» з'явився
        try:
            assert await asyncio.wait_for(app.state.bot_setup, 5) is True
            assert twin.webhook_url == "https://news.example/api/telegram/webhook"
        finally:
            await twin.stop()


async def test_wrong_token_does_not_stop_api(twin: TelegramTwin, monkeypatch: pytest.MonkeyPatch) -> None:
    """401 повтором не виправити: бот вимкнено записом у журнал, API працює далі."""
    monkeypatch.setenv("BOT_TOKEN", "999:WRONG")
    monkeypatch.setenv("TELEGRAM_API_URL", twin.url)
    async with app.router.lifespan_context(app):
        assert await asyncio.wait_for(app.state.bot_setup, 5) is False
    assert twin.webhook_url == ""
```

```text
$ pytest -q -k "truncated_hash or telegram_is_down or wrong_token_does_not_stop"
3 passed, 614 deselected in 2.86s
```

(Запуск на Python 3.12. На Python 3.11.17 з найновішими пакетами `test_wrong_token_does_not_stop_api` при перевірці цієї сторінки зависав — див. [крок 12, matrix](../12_ci_cd/what_to_check.md#matrix).)

??? question "Подумай: справжні паузи — 1, 2, 5 секунд. Як перший тест перевіряє «кілька невдалих спроб, потім успіх» за частки секунди?"
    `monkeypatch.setattr` підмінює `TELEGRAM_RETRY_DELAYS` на `(0.05,)` — паузи по 50 мс. Тому паузи — це константа модуля, а не числа, вписані в цикл: тест може їх замінити. «Telegram» — двійник з кроку 9, який стартує посеред тесту на тому самому порту, куди стукає бот.

## У Compose: двійник Telegram з'являється пізніше { #twin }

Двійник Telegram Bot API з кроку 9 (`tests/telegram_twin.py`) у Compose — сервіс `twin` з профілем `twin`:

```yaml title="docker-compose.yml (фрагмент)"
  twin:
    image: news_hub:11
    profiles: [twin]
    command: ["python", "-m", "tests.telegram_twin", "--host", "0.0.0.0", "--port", "8081"]
    healthcheck:
      disable: true
    volumes:
      - ./tests:/app/tests:ro      # тестів в образі немає (.dockerignore) — підключаємо, щоб запускати pytest у контейнері
    ports:
      - "127.0.0.1:8081:8081"      # керування двійником з твого комп'ютера (лише localhost)
    networks: [backend, edge]      # backend — бот ходить до «Telegram»; edge — «Telegram» надсилає webhook на nginx
```

У `.env` для нього:

```bash
BOT_TOKEN=123456:TEST-TOKEN
TELEGRAM_API_URL=http://twin:8081
TELEGRAM_WEBHOOK_URL=http://nginx/api/telegram/webhook
TELEGRAM_WEBHOOK_SECRET=<python -c 'import secrets; print(secrets.token_urlsafe(48))'>
```

Справжній Telegram надсилає webhook лише на `https://`, і `load_bot_settings` не прийме `http://`-адресу — крім випадку, коли задано `TELEGRAM_API_URL` (інший сервер Bot API, як двійник).

Перевірка: стек з цим `.env`, але **без** `--profile twin` — «Telegram» не існує:

```text
$ time docker compose up -d --wait
 Container nh11book-api-1  Healthy
 Container nh11book-nginx-1  Healthy
real    0m14.400s
$ curl localhost:8091/health/ready
{"status":"ok","checks":{"database":"ok","redis":"ok"}}

$ docker compose logs --no-log-prefix api | grep Telegram
11:19:01 WARNING news_hub: Telegram недоступний (HTTP Client says - ClientConnectorDNSError: Cannot connect to host twin:8081 ssl:default [Name or service not known]): повтор через 1 с
11:19:05 WARNING news_hub: Telegram недоступний (…): повтор через 2 с
11:19:11 WARNING news_hub: Telegram недоступний (…): повтор через 5 с
```

(Стек перед цим уже працював, тому `up` зайняв 14 с: перестворено лише `api` з новими змінними.) `Name or service not known`: у мережі Compose імені `twin` ще немає. Між спробами більше часу, ніж пауза: сам пошук імені в DNS Docker теж займає кілька секунд, перш ніж повернути «не знайдено». Тепер «Telegram» з'являється:

```text
$ docker compose --profile twin up -d twin
 Container nh11book-twin-1  Started
$ docker compose logs --no-log-prefix api | grep Telegram | tail -1
11:19:32 INFO news_hub: Telegram: бот зареєстрований (спроба 5)
```

Повний шлях webhook — через nginx, як від справжнього Telegram: «користувач» пише боту, двійник надсилає update на `http://nginx/api/telegram/webhook`:

```text
$ curl -X POST localhost:8081/_twin/say -d '{"text": "/subscribe бюджет", "chat_id": 2002}'
{"mode": "webhook", "status": 200}
$ curl 'localhost:8081/_twin/sent?chat_id=2002'
["✅ Підписка на «бюджет»"]
$ docker compose logs --no-log-prefix nginx | grep telegram
10.28.0.3 - - [16/Dec/2026:11:19:55 +0000] "POST /api/telegram/webhook HTTP/1.1" 200 11 "-" "Python/3.12 aiohttp/3.14.5" "-"
```

(Відповідь `_twin/sent` двійник повертає з `\u`-екрануванням; тут — розкодовано.)

Той самий принцип уже діє для LLM ([крок 7](../07_llm_api/index.md)): без ключа чи з лежачим провайдером API стартує, а `POST /api/news/{id}/analyze` відповідає `503`.

## Правило { #rule }

!!! tip "Правило"
    При старті застосунок чекає лише те, без чого він **не може працювати** (база, Redis — і саме їх перевіряє `/health/ready`). Сторонні сервіси (Telegram, LLM, платіжки) підключаються у фоні з повторами й паузами, що зростають, а їхня недоступність — це запис у журналі й `503` на відповідних ендпоінтах, а не «Application startup failed».

## Підсумок { #summary }

- Виняток у `lifespan` зупиняє весь застосунок; у Compose це перезапуск по колу і недоступний сайт.
- Обов'язкові залежності (база, Redis) перевіряє `/health/ready`; сторонні (Telegram, LLM) не мають права зупинити старт.
- `asyncio.create_task` + посилання в `app.state.bot_setup` + `cancel()` при зупинці — фонова реєстрація, яку видно, можна скасувати й дочекатися в тесті.
- Повторюються лише мережеві й серверні збої, з паузами `1, 2, 5, 10, 30`; `401` — один `ERROR` і тиша.
- Паузи — константа модуля, тож тест підмінює їх і проходить за частки секунди.

## Перевір себе { #self-check }

1. Telegram недоступний при старті. Що буде з API у кроці 10 і в кроці 11?
2. Чому задачу реєстрації зберігають в `app.state.bot_setup`, а не просто викликають `asyncio.create_task(...)`?
3. Чому `register_bot` ловить `(TelegramAPIError, OSError)`, а не `Exception`?
4. Чому в Compose між спробами реєстрації інколи більше часу, ніж пауза з `TELEGRAM_RETRY_DELAYS`?

??? success "Відповіді"
    1. Крок 10: `TelegramNetworkError` у `lifespan` → «Application startup failed» → перезапуск по колу, новини недоступні. Крок 11: `api` healthy, реєстрація — фонова задача з паузами 1, 2, 5, 10, 30 с; з'явився Telegram — `бот зареєстрований (спроба N)`. Неправильний токен — один `ERROR`, API працює.
    2. Щоб на задачу було сильне посилання (інакше її може прибрати збирач сміття), щоб скасувати її при зупинці застосунку і щоб тест міг її дочекатися (`asyncio.wait_for(app.state.bot_setup, 5)`).
    3. Повторювати має сенс лише збої мережі й Telegram. Помилку в нашому коді повтор не виправить, а `except Exception` сховав би її в нескінченному циклі.
    4. Пауза рахується після невдалої спроби, а сама спроба теж триває: пошук імені `twin` у DNS Docker займає кілька секунд, перш ніж повернути «Name or service not known».

**Далі:** [Деплой Docker Compose на VPS: сервер, firewall, HTTPS](deploy.md) — як цей стек переноситься на справжню машину.

**Офіційна документація:** [Compose file reference](https://docs.docker.com/reference/compose-file/services/) — `depends_on`, `healthcheck`; [Behind a Proxy](https://fastapi.tiangolo.com/uk/advanced/behind-a-proxy/) — `root_path` і заголовки проксі.

---
title: "FastAPI: запуск задачі за розкладом без Celery"
description: "Як запускати функцію кожні кілька хвилин у FastAPI: цикл asyncio в lifespan, помилка не зупиняє розклад, SET NX EX у Redis, щоб працював один воркер."
---

# FastAPI: запуск задачі за розкладом без Celery

**Коротко.** Для простого розкладу досить циклу `asyncio` у `lifespan`: почекати, виконати, повторити. Кожен запуск постав у `try`, інакше перша помилка зупинить розклад назавжди. Якщо воркерів кілька, перед запуском займи місце в Redis командою `SET … NX EX`: тоді задачу виконає лише один.

> Крок 9 · розділ 4 з 5. Код: [`news_hub/collector.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/collector.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/api.py) (`lifespan`, `scheduled_tasks`), [`tests/integration/test_bot_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/tests/integration/test_bot_api.py).
> Приклад: [`examples/telegram_bot/collector_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/collector_demo.py).
> Теорія: [Фонові задачі: у News Hub](../../06_middleware_cache_jobs/background_jobs.md#news-hub) (рядок «розклад»), [Залежності: `Depends` і `lifespan`](../../03_fastapi_core/dependencies.md).

> **Що ти винесеш з цього розділу.** Підписки з [розділу 3](subscriptions_notify.md) мовчать, доки хтось не натисне «зібрати». Ти навчиш API збирати новини **сам**, раз на кілька хвилин. Ти побачиш, як запустити нескінченний цикл усередині `lifespan`, чому одна впала задача не повинна зупиняти цикл, і як одним рядком Redis домовитися, щоб із чотирьох процесів API збирав лише один.

## Задача { #task }

Олена підписалась на «бюджет» о 9:00. О 14:19 rbc.ua публікує «Уряд ухвалив бюджет на рік». Коли Олена дізнається?

До цього розділу відповідь така: **коли хтось запустить збір.** Новини з'являються в базі лише трьома шляхами: адмін натиснув «зібрати» (`POST /api/scrape` чи `/scrape` у боті), адмін запустив фоновий збір, або зовнішній планувальник надіслав підписаний webhook ([крок 8](../08_security/webhooks.md)). Якщо адмін пішов на обід, а планувальника немає, Олена дізнається ввечері.

Потрібно, щоб збір ішов **сам**:

- раз на `SCRAPE_INTERVAL_MINUTES` хвилин, без людини і без зовнішнього cron;
- не частіше, ніж раз на 5 хвилин: ми ходимо на чужі сайти;
- рівно **один** збір на інтервал, навіть якщо API запущено в кількох процесах (`--workers 4`) чи на кількох серверах;
- з тим самим результатом, що й ручний збір: перевірка `NewsItem`, `insert_new`, скидання кешу, сповіщення;
- збій одного збору (сайт не відповідає, Redis моргнув) не зупиняє наступні.

??? question "Подумай: на сервері є системний `cron`. Чому б не додати рядок `*/15 * * * * curl -X POST …/api/scrape` і не писати жодного коду?"
    Можна, і це навіть описано в [кроці 8](../08_security/webhooks.md) — підписаний webhook. Але є ціна:

    - **ще одна річ, яку треба налаштувати й не забути.** `cron` живе поза репозиторієм: переїхав сервер — розклад загубився, а API про це не знає;
    - **секрет для cron.** `POST /api/scrape` лише для адміна, тож cron має зберігати токен чи секрет webhook;
    - **локально й у тестах розкладу немає.** Розробник запускає `fastapi dev` і не бачить, як підписки отримують нові новини.

    Власний цикл у процесі API вмикається однією змінною середовища і живе там, де вже є база, Redis, модель і бот. Зовнішній планувальник лишається можливим: обидва шляхи ведуть у той самий `insert_new` і той самий `NewsFanout`.

## Ідея: черговий з будильником і табличка на дверях { #idea }

Уяви редакцію, де працює кілька чергових (процеси API). Кожен має будильник, який дзвонить щохвилини. Коли дзвонить, черговий іде до спільних дверей архіву і дивиться на табличку:

- **табличка висить** — хтось уже збирав новини в цьому інтервалі. Черговий повертається до своєї роботи;
- **таблички немає** — черговий вішає свою («зайнято на 15 хвилин») і йде збирати.

Табличка зроблена з льоду: через 15 хвилин вона розтане сама. Тоді наступний черговий, у якого задзвонить будильник, повісить нову.

Дві деталі роблять цю систему надійною:

- **повісити табличку можна лише на порожні двері.** Якщо двоє чергових підійдуть одночасно, лише один із них зможе її повісити: двері це гарантують;
- **табличку ніхто не знімає руками.** Якщо черговий упав посеред збору, табличка все одно розтане вчасно — і система не застрягне.

| Редакція | News Hub |
|---|---|
| черговий | процес API (uvicorn-воркер) |
| будильник щохвилини | цикл `run_schedule` у `lifespan`, крок `TICK = 60` секунд |
| двері архіву | Redis, спільний для всіх процесів |
| «повісити, лише якщо порожньо» | `SET collector:slot 1 NX` |
| табличка з льоду | `EX <інтервал у секундах>` — ключ згорає сам |
| збір новин | `Collector.__call__` |

## Спершу — простий Python { #plain-python }

Найпростіший розклад на чистому `asyncio` виглядає так:

```python
async def every(minutes: int, job) -> None:
    while True:
        await job()
        await asyncio.sleep(minutes * 60)
```

І запуск у `lifespan`: `asyncio.create_task(every(15, collect))`. Десять рядків. Що з ним не так?

??? question "Подумай: назви три проблеми цього циклу, які ти побачиш на справжньому сервері."
    1. **Один виняток — і розкладу більше немає.** rbc.ua не відповів → `job()` кинув виняток → `while True` перервався → задача мовчки померла. Збір не відбудеться більше ніколи, до перезапуску API. У журналі, може, з'явиться одне «Task exception was never retrieved».
    2. **Чотири воркери — чотири збори.** `uvicorn --workers 4` запускає чотири процеси, і в кожного свій `lifespan` і свій цикл. Кожні 15 хвилин rbc.ua отримує чотири однакові збори, а ліміт `LIMITS["scrape"]` вичерпується вчетверо швидше.
    3. **Збір одразу на старті.** `job()` стоїть перед `sleep`. Кожен перезапуск API (деплой, тест з `lifespan`, перевірка контейнера) запускає збір, навіть якщо попередній був хвилину тому. А тест, який просто відкриває застосунок, раптом лізе в мережу.

    Є й четверта, тонша: збір триває, скажімо, 40 секунд, і цикл «15 хвилин + час збору» поступово з'їжджає. Але це дрібниця порівняно з першими трьома.

## Зміна 1: цикл, який не вмирає { #schedule }

```python title="news_hub/collector.py"
async def run_schedule(tasks: Sequence[Task], tick: float = TICK) -> None:
    """Цикл розкладу в lifespan API: кожні `tick` секунд — кожна задача (збирач, ранковий дайджест).

    Задача сама вирішує, чи пора (слот у Redis, година в базі). Помилка однієї задачі не зупиняє цикл.
    Зупиняється скасуванням (`task.cancel()` при зупинці API).

    Перший запуск — через `tick` після старту, а не одразу: спершу API стартує повністю, а короткий запуск
    (тест із lifespan, перевірка контейнера) не встигає торкнутися бази з фонової задачі.
    """
    while True:
        await asyncio.sleep(tick)
        for task in tasks:
            try:
                await task()
            except Exception:
                logger.exception("розклад: задача %s впала", type(task).__name__)
```

Прочитаймо по рядках:

- `await asyncio.sleep(tick)` — **спершу** сон, потім робота. Перший збір — через хвилину після старту, а не в мить старту.
- `for task in tasks` — задач кілька: збирач і ранковий дайджест. Цикл один.
- `try / except Exception` — **навколо кожної задачі окремо**. Впав збирач — дайджест однаково виконається, і наступний тік однаково настане. `logger.exception` пише повний traceback у журнал.
- `except Exception`, а не голий `except:` — `asyncio.CancelledError` не є нащадком `Exception`, тож `task.cancel()` при зупинці API проходить крізь цикл і зупиняє його.

??? question "Подумай: цикл прокидається щохвилини, а збирати треба раз на 15 хвилин. Хто вирішує, що «вже пора»?"
    **Сама задача.** `run_schedule` нічого не знає про інтервали: він лише регулярно питає кожну задачу «чи є тобі що робити?». Збирач відповідає через слот у Redis (зміна 2), ранковий дайджест — через базу (`claim_due`: кому з чатів саме зараз 9:00).

    Так цикл лишається простим, а правило «коли» живе поруч із задачею, яка його знає. Ціна — щохвилини один запит до Redis на задачу. Це дешево.

Вивід ([`collector_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/collector_demo.py)): дві задачі, `bad` завжди кидає `RuntimeError`, `tick=0.01`:

```text
--- run_schedule: одна задача падає, цикл живе
    перші 6 викликів: ['bad', 'good', 'bad', 'good', 'bad', 'good']
```

`bad` падає на кожному тіку, а `good` однаково викликається, і цикл іде далі. Тест `test_schedule_survives_a_failing_task` перевіряє те саме.

Як цикл потрапляє в застосунок:

```python title="news_hub/api.py (фрагмент lifespan)"
    background = [asyncio.create_task(live.listen(app.state.redis, app.state.live))]
    await start_bot(app)                 # крок 9: без BOT_TOKEN — бота немає, API працює як раніше
    if (schedule := scheduled_tasks(app)):
        background.append(asyncio.create_task(run_schedule(schedule)))
    yield
    for task in background:                                 # розклад і слухач Redis — разом із застосунком
        task.cancel()
    await asyncio.gather(*background, return_exceptions=True)
```

```python title="news_hub/api.py"
def scheduled_tasks(app: FastAPI) -> list[Callable[[], Awaitable[object]]]:
    """Що робить цикл розкладу: збирач (якщо SCRAPE_INTERVAL_MINUTES) і ранковий дайджест (якщо є бот)."""
    tasks: list[Callable[[], Awaitable[object]]] = []
    if (interval := load_collect_interval()) is not None:
        tasks.append(Collector(SessionFactory, app.state.redis, interval,
                               notify=fanout_for(app, app.state.redis, SessionFactory), llm=app.state.llm,
                               foreign=load_foreign_feeds(), fetch_article=article_fetcher()))
    if app.state.bot is not None:
        tasks.append(MorningDigest(app.state.bot, SessionFactory, app.state.llm))
    return tasks
```

- без `SCRAPE_INTERVAL_MINUTES` і без бота задач немає — і циклу немає взагалі;
- при зупинці API `task.cancel()` перериває цикл посеред `sleep`, а `gather(..., return_exceptions=True)` чекає, поки він справді завершиться.

### Чому Redis тут з `app.state`, а не з `Depends` { #app-state }

У [кроці 1](../01_fastapi_basics/depends_and_lifespan.md) сховище переїхало з `app.state` у lifespan-залежність `Depends(get_store, scope="lifespan")`. Чому ж тут `Collector(SessionFactory, app.state.redis, …)` — пряме звернення до `app.state`?

??? question "Подумай: хто викликає `Collector.__call__`? Чи є там запит, у якому FastAPI міг би розв'язати `Depends`?"
    Ні. `Depends` розв'язує FastAPI, коли **обробляє запит**: бере параметри функції-ендпоінта і для кожного викликає залежність. Цикл розкладу запускає сам `lifespan` через `asyncio.create_task`, поза будь-яким запитом. Ніхто не викликає збирач як ендпоінт, тож `Depends` там просто нікому розв'язувати.

    Тому все, що потрібно збирачу, передається йому **параметрами при створенні**: фабрика сесій, Redis, інтервал, роздавач `NewsFanout`, модель. А Redis, який ділять запити (через `RedisDep`), middleware лімітів, фонові задачі й цей цикл, живе в `app.state`, створений один раз у `lifespan`. Детальніше — у розділі [Фонові задачі: у News Hub](../../06_middleware_cache_jobs/background_jobs.md#news-hub).

## Зміна 2: один збір на інтервал — слот у Redis { #slot }

Проблема 2 з простого циклу: чотири воркери — чотири збори. Розв'язок — табличка на дверях:

```python title="news_hub/collector.py (фрагмент Collector.__call__)"
    async def __call__(self) -> CollectReport | None:
        """Один збір, якщо слот вільний; None — цей інтервал уже зібрав хтось інший (або вичерпано ліміт)."""
        if not await self.redis.set(SLOT_KEY, "1", nx=True, ex=self.interval_minutes * 60):
            return None
        limit, window = LIMITS["scrape"]
        allowed, _, ttl = await RateLimiter(self.redis, limit=limit, window=window).hit("collector", "scrape")
        if not allowed:
            logger.warning("збирач: ліміт збору вичерпано, наступна спроба через %s с", ttl)
            return None
        ...
```

`SET collector:slot 1 NX EX 900` — одна атомарна команда Redis:

- **`NX`** («not exists») — записати, лише якщо ключа ще немає. Redis виконує команди по одній, тож якщо чотири процеси надіслали `SET … NX` в одну мить, успіх (`True`) отримає рівно один, а решта — `None`;
- **`EX 900`** — ключ сам зникне через 900 секунд (15 хвилин × 60);
- **слот не звільняють після збору.** Якби збирач робив `DELETE` наприкінці, інший процес на наступному тіку (за хвилину) побачив би вільний слот і зібрав знову. Слот означає «цей **інтервал** уже зайнятий», а не «зараз хтось збирає».

Цей самий прийом ти вже бачив: `SET … NX EX` у кроці 8 відкидає повторну доставку webhook. А в самому збирачі ним же позначено «раз на день» для знімків аналітики (`analytics:snapshot:<дата>`).

??? question "Подумай: а що, якщо процес, який узяв слот, упав посеред збору? Збір цього інтервалу пропаде?"
    Так, цей інтервал залишиться без збору. Але лише цей: через 15 хвилин ключ згорить сам, і наступний процес візьме слот. Система не застрягне, бо нікому не треба «звільняти» слот руками.

    Це свідомий вибір: краще пропустити один збір, ніж ризикувати двома одночасними. Новини не зникнуть, їх збере наступний інтервал: стрічки сайтів показують десятки останніх новин, і `insert_new` додасть ті, яких ще немає.

Друга перевірка — **той самий ліміт**, що й у `POST /api/scrape`: `LIMITS["scrape"]`, ключ `collector`. Якщо адмін і так натискав «зібрати» п'ять разів за хвилину, збирач поступиться. Тест `test_collector_respects_scrape_limit` ставить ліміт `(0, 60)` і перевіряє, що збирач повертає `None`, навіть не торкнувшись мережі.

Вивід `collector_demo.py`: два «процеси API» — два об'єкти `Collector` над тим самим Redis, інтервал 15 хвилин. Сторінки rbc.ua — `fake_scraper` з тестів, RSS — збережений файл `tests/fixtures/pravda_rss.xml`, підписник 1001 — на «бюджет»:

```text
--- процес 1, перший тік
    RSS: https://www.pravda.com.ua/rss/view_news/
    CollectReport(found=6, saved=4, rejected=2, analyzed=0, notified=1, described=0, leads=0, insights=0, snapshots=0, errors=[])
--- процес 2, той самий інтервал
    None
--- слот у Redis: 1 | живе ще 900 с
--- інтервал минув (ключ згорів) → процес 2
    RSS: https://www.pravda.com.ua/rss/view_news/
    знайдено 6 | нових 0
--- що отримав підписник 1001:
    🔔 Нові новини за підписками (бюджет): (повідомлень: 1)
```

І журнал того самого запуску:

```text
INFO news_hub: сповіщення: чатів 1, повідомлень 1, заблокували 0, помилок 0
INFO news_hub: збирач: знайдено 6, нових 4, відхилено 2, проаналізовано 0, помилок 0
INFO news_hub: збирач: знайдено 6, нових 0, відхилено 2, проаналізовано 0, помилок 0
```

Що тут видно:

- **Процес 2 у тому самому інтервалі отримав `None`** і нічого не збирав: навіть RSS не відкривав.
- **Слот живе 900 секунд** — рівно інтервал.
- **Після «згорання» процес 2 зібрав ті самі 6 новин, але нових — 0.** `insert_new` не вставив дублікатів, тож підписник досі має **одне** повідомлення.
- **RSS — «Українська правда»**, бо адмін не додав жодного джерела (`DEFAULT_RSS`). Щойно в таблиці `sources` з'явиться своє джерело, збирач братиме лише джерела адміна. Це перевіряє друга половина `test_collector_runs_once_per_interval`.

## Зміна 3: що робить один збір { #collect }

Сам збір повторює `POST /api/scrape`, лише з кількома джерелами одразу:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph T ["тік run_schedule (щохвилини)"]
        direction LR
        t1{"SET collector:slot<br>NX EX 900?"} -- ні --> t2["None<br>інтервал зайнятий"]
        t1 -- так --> t3{"LIMITS scrape<br>дозволяє?"} -- ні --> t4["None<br>warning у журнал"]
    end
    subgraph C ["збір"]
        direction LR
        c1["rbc.ua<br>COLLECT_PAGES"] --> c2["RSS: sources<br>або DEFAULT_RSS"] --> c3["validate_news"]
    end
    subgraph S ["збереження й розсилка"]
        direction LR
        s1["insert_new<br>COMMIT"] --> s2["NewsCache<br>invalidate"] --> s3["NewsFanout<br>події, live, підписники"]
    end
    t3 -- так --> C
    C --> S

    class t1,t3 decision
    class t2 step
    class t4 warning
    class c1,c2,c3,s1,s2 step
    class s3 success
```

- **сторінки rbc.ua** — `COLLECT_PAGES`: ті самі `PAGES`, що й у `POST /api/scrape`, без адрес `/ukr/` (там, за живим збором, тексти російською);
- **RSS** — джерела з таблиці `sources` або `DEFAULT_RSS`. Кожне джерело — у своєму `try`: одне впало, решта збирається, а помилка потрапляє в `report.errors`;
- **світові стрічки** — якщо `FOREIGN_FEEDS=on` (типово), по `FOREIGN_PER_FEED = 5` найновіших з кожної;
- **`insert_new` і COMMIT**, потім **скидання кешу** — після COMMIT, як у `run_scrape_job` кроку 4;
- **`NewsFanout`** — той самий роздавач, що після `POST /api/scrape` ([розділ 3](subscriptions_notify.md#fanout)). Тому підписник отримав сповіщення від збирача так само, як від ручного збору;
- зі справжньою моделлю ще й аналіз до `COLLECT_ANALYZE = 5` нових новин, описи й аналіз головних подій (`INSIGHT_TOP = 5`). Без моделі (`FakeLLM` чи без ключа) ці кроки пропускаються: `analyzed=0` у звіті вище.

??? question "Подумай: чому збирач не викликає `POST /api/scrape` через HTTP, як це робить бот?"
    Бо збирач — **частина API**, а не зовнішній клієнт. Він живе в тому самому процесі, має доступ до бази й Redis напряму, і йому не потрібні ні токен адміна, ні middleware. Бот — окремий вхід, тому він іде через «парадні двері» з усіма перевірками.

    Але правила збирач поважає ті самі: `validate_news`, `insert_new`, той самий ліміт `LIMITS["scrape"]`, той самий `NewsFanout`. Спільне — у функціях, а не скопійоване.

## Зміна 4: змінна середовища з перевіркою на старті { #settings }

```python title="news_hub/collector.py"
MIN_INTERVAL = 5                                             # хвилин: частіше не смикаємо чужі сайти


def load_collect_interval(env: Mapping[str, str] = os.environ) -> int | None:
    """SCRAPE_INTERVAL_MINUTES → хвилини або None (вимкнено). Не число чи менше 5 — помилка при старті."""
    raw = env.get("SCRAPE_INTERVAL_MINUTES", "").strip()
    if raw in ("", "0"):
        return None
    if not (raw.isascii() and raw.isdecimal()):
        raise RuntimeError("SCRAPE_INTERVAL_MINUTES — ціле число хвилин (0 або порожньо — вимкнено)")
    if int(raw) < MIN_INTERVAL:
        raise RuntimeError(f"SCRAPE_INTERVAL_MINUTES: не частіше, ніж раз на {MIN_INTERVAL} хв")
    return int(raw)
```

```text
--- SCRAPE_INTERVAL_MINUTES
''        → None
'0'       → None
'15'      → 15
'2'       → RuntimeError: SCRAPE_INTERVAL_MINUTES: не частіше, ніж раз на 5 хв
"п'ять"   → RuntimeError: SCRAPE_INTERVAL_MINUTES — ціле число хвилин (0 або порожньо — вимкнено)
```

??? question "Подумай: чому неправильне значення — помилка **при старті**, а не попередження в журналі й «вимкнено»?"
    Бо тиха поломка гірша за гучну. Адмін написав `SCRAPE_INTERVAL_MINUTES=15хв`, API запустився, у журналі серед сотні рядків — одне попередження. Тиждень потому з'ясовується, що збирач жодного разу не працював, а підписники нічого не отримали.

    `RuntimeError` у `lifespan` не дає API стартувати взагалі (`Application startup failed`), і помилку видно одразу при деплої. Це той самий принцип, що й `ADMIN_PASSWORD_HASH` у кроці 8 і `BOT_ADMIN_IDS` у [розділі 5](polling_webhook.md#bot-admins): **конфігурацію перевіряють на старті**.

Вмикається збирач лише в процесі API. Бот у режимі polling — окремий процес-клієнт без бази, тож збирача там немає: новини для нього збирає API.

```bash
SCRAPE_INTERVAL_MINUTES=15 fastapi dev      # збір раз на 15 хв, перший — через хвилину після старту
```

## Тести { #tests }

Три тести в `tests/integration/test_bot_api.py`:

- `test_collector_runs_once_per_interval` — збір з `DEFAULT_RSS`, сповіщення підписнику, `None` у тому самому інтервалі, а після видалення слота — джерело адміна замість «Української правди» і `saved == 0`;
- `test_collector_respects_scrape_limit` — ліміт `(0, 60)` → `None`, мережа не викликається;
- `test_schedule_survives_a_failing_task` — `bad` падає, `good` викликається щонайменше двічі.

```text
$ pytest -q tests/integration/test_bot_api.py -k "collector or schedule"
3 passed, 9 deselected in 0.65s
```

Зверни увагу: у тестах **немає** `asyncio.sleep(60)`. Збирач — звичайний об'єкт з `__call__`, тож тест викликає його напряму. Час `run_schedule` — параметр `tick`, і тест ставить `0.01`. Тест, що чекає справжню хвилину, ніхто не запускав би.

## Правило { #rule }

!!! tip "Правило"
    Періодичну роботу в процесі API запускай одним циклом у `lifespan`: спершу сон, потім задачі, кожна — у своєму `try`. «Чи пора» вирішує сама задача, а «чи не зробив це вже інший процес» — атомарний слот `SET … NX EX <інтервал>` у Redis, який ніхто не звільняє руками. Залежності циклу передавай параметрами при створенні: `Depends` поза запитом не працює.

## Підсумок { #summary }

1. **Простий `while True` + `sleep`** помирає від першого винятку, множиться на кількість воркерів і збирає на кожному старті.
2. **`run_schedule`**: спершу `sleep(tick)`, кожна задача у своєму `try`, зупинка — `task.cancel()`.
3. **Слот `SET collector:slot 1 NX EX <інтервал>`** пускає один збір на інтервал, скільки б процесів не було; ключ згорає сам.
4. **Той самий ліміт і той самий `NewsFanout`**, що й у ручного збору.
5. **`SCRAPE_INTERVAL_MINUTES`**: порожньо чи 0 — вимкнено, менше 5 чи не число — помилка при старті.
6. **Redis — з `app.state`**: цикл запускає `lifespan` поза запитом, там `Depends` немає.

## Довідка { #reference }

| Назва | Значення | Що означає |
|---|---|---|
| `SCRAPE_INTERVAL_MINUTES` | порожньо / `0` / ≥ 5 | вимкнено / вимкнено / інтервал у хвилинах |
| `MIN_INTERVAL` | 5 | найменший інтервал |
| `TICK` | 60 | секунд між тіками `run_schedule` |
| `SLOT_KEY` | `collector:slot` | ключ слота в Redis, `EX` = інтервал × 60 |
| `DEFAULT_RSS` | pravda.com.ua/rss/view_news/ | RSS, коли в `sources` порожньо |
| `FOREIGN_FEEDS` | `on` / `off` | світові й крипто-стрічки з `sites.py` |
| `FOREIGN_PER_FEED` | 5 | новин зі світової стрічки за збір |
| `COLLECT_ANALYZE` | 5 | аналізів моделлю за збір |
| `INSIGHT_TOP` | 5 | аналізів головних подій за збір |

## Перевір себе { #check }

1. API запущено з `--workers 4` і `SCRAPE_INTERVAL_MINUTES=15`. Скільки зборів буде за годину?
2. Що станеться, якщо в кінці `Collector.__call__` додати `await self.redis.delete(SLOT_KEY)`?
3. Чому `run_schedule` ловить `Exception`, а не все підряд (`BaseException`)?
4. Адмін задав `SCRAPE_INTERVAL_MINUTES=3`. Що побачить той, хто запускає API?

??? success "Відповіді"

    1. Чотири: по одному на інтервал. Кожен воркер щохвилини пробує взяти слот, але `SET … NX` вдається лише одному, доки ключ не згорить.
    2. Слот звільниться одразу після збору, і на наступному тіку (через хвилину) його візьме інший процес. Збори підуть щохвилини замість раз на 15 хвилин: ліміт `LIMITS["scrape"]` (5 за 60 с) такого не зупинить.
    3. `asyncio.CancelledError` — нащадок `BaseException`, а не `Exception`. Якби цикл ловив і його, `task.cancel()` при зупинці API не зміг би зупинити цикл.
    4. API не стартує: `RuntimeError: SCRAPE_INTERVAL_MINUTES: не частіше, ніж раз на 5 хв` і `Application startup failed`.

**Далі:** [Telegram webhook чи polling: aiogram у FastAPI](polling_webhook.md) — як update від користувача потрапляє в диспетчер.

**Офіційна документація:** [Lifespan Events](https://fastapi.tiangolo.com/advanced/events/) — старт і зупинка застосунку; [asyncio](https://docs.python.org/3/library/asyncio-task.html) — корутини й задачі.

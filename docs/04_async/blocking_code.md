---
title: "Чому FastAPI зависає: блокуючий код в async def"
description: "Чому один ендпоінт зупиняє весь сервер FastAPI: requests, time.sleep і bcrypt в async def, чим їх замінити і як знайти блокуючий виклик у коді."
---

# Чому FastAPI зависає: блокуючий код в async def

**Коротко.** FastAPI зависає, коли в `async def` є виклик без `await`, який довго чекає або рахує: `requests.get`, `time.sleep`, синхронний драйвер бази. Він тримає цикл подій, і стоять усі запити. Заміни його асинхронним, перенеси в потік через `run_in_threadpool` або оголоси ендпоінт як `def`.

> **Що ти винесеш з цього розділу.** Ти побачиш, як один виклик без `await` у `async def` зупиняє **весь** сервер, а не лише свій ендпоінт, і чому під навантаженням це розкручується в падіння. Спершу — на чистому `asyncio`, без FastAPI: три «запити» і «пульс», який показує, чи вільний цикл подій. Потім — на справжньому uvicorn: мережевий виклик через `requests`, обчислення на процесорі і перевірка пароля `bcrypt`, кожен з правильною заміною. Наостанок — як знайти блокування, що лишилось: debug-режим asyncio, датчик лагу циклу і навантаження з пробою `/health`. Код: [`blocking_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/blocking_plain_demo.py) (чистий asyncio), [`blocking_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/blocking_app.py) і [`blocking_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/blocking_demo.py) (FastAPI під uvicorn). Версії: Python 3.12, FastAPI 0.168.1, uvicorn 0.58, httpx 0.29, bcrypt 5.1; запуск 2026-12-16.

## Історія: «сервер завис, а ендпоінт ні до чого» { #story }

Дмитро додає до демо-сервера News Hub ендпоінт, який забирає сторінку з джерела новин. Код він бере зі свого старого скрипта — там був `requests`, і він працював. Ендпоінт оголошує як `async def`, «бо FastAPI асинхронний»:

```python
@app.get("/requests")
async def with_requests(delay: float = 0.5) -> dict:
    return requests.get(f"{UPSTREAM}/page/1", params={"delay": delay}, timeout=10).json()
```

Один запит у Swagger — пів секунди, все гаразд. А ввечері Тарас пише з мобільного клієнта: «Поки хтось оновлює сторінки, у мене не відкривається навіть стрічка. І `/health` іноді не відповідає — Docker уже двічі перезапускав контейнер».

Дмитро дивується: «Стрічка й `/health` — інші ендпоінти. Вони взагалі не ходять у мережу».

??? question "Подумай: з розділу [async def чи def](endpoint_types.md#where) ти знаєш, де FastAPI виконує `async def`. Що відбувається з усіма іншими запитами, поки `requests.get` чекає відповідь джерела?"
    `async def` FastAPI виконує прямо в **циклі подій** — в одному-єдиному потоці процесу. `requests.get` — звичайна функція: вона не віддає керування через `await`, а просто сидить і чекає мережу. Поки вона чекає, потік циклу зайнятий, і цикл не може переключитись ні на `/health`, ні на стрічку. Отже, чекає **весь процес**.

    Різниця з `await` — у тому, **хто** чекає. З `await` чекає корутина, а цикл тим часом обслуговує інших. Без `await` чекає сам цикл.

## Ідея: офіціант, який пішов смажити котлету { #idea }

У розділі [async def чи def](endpoint_types.md#problem) ресторан мав одного офіціанта — **цикл подій** — і кухню на 40 кухарів — **пул потоків**. Офіціант швидкий, бо ніколи не стоїть на місці: прийняв замовлення, передав на кухню, пішов до наступного столика, повернувся, коли страва готова. Його «повернусь, коли буде готово» — це `await`.

А тепер офіціант сам пішов на кухню смажити котлету. П'ять хвилин у залі ніхто не приймає замовлень, не приносить рахунків, не наливає води. Котлета вийде так само смачною — але весь зал простоїть. Блокуючий виклик в `async def` — це і є офіціант біля плити.

Три правила, які випливають з аналогії:

1. **Чекати можна, стояти не можна.** Довге очікування з `await` нікому не шкодить. Коротке очікування без `await` зупиняє всіх.
2. **Блокування додаються.** Якщо п'ятеро клієнтів замовили котлету, офіціант смажитиме п'ять котлет по черзі — і зал простоїть уп'ятеро довше.
3. **Ліки — віддати роботу комусь іншому**: асинхронній бібліотеці (вона чекає через `await`), кухарю з пулу потоків або окремій кухні — іншому процесу.

## Спершу — простий Python { #plain-python }

Спершу перевіримо це без FastAPI і без мережі — лише `asyncio` зі стандартної бібліотеки. Три «запити» — три корутини, кожна 0.3 с «чекає мережу». Перша чекає неправильно (`time.sleep`), друга — правильно (`await asyncio.sleep`), третя відправляє той самий блокуючий `time.sleep` в окремий потік (`asyncio.to_thread`):

```python title="blocking_plain_demo.py (фрагмент)"
async def handler_blocking() -> str:
    time.sleep(WAIT)                            # блокує: без await, цикл стоїть
    return "ok"


async def handler_await() -> str:
    await asyncio.sleep(WAIT)                   # чекає з await: цикл вільний
    return "ok"


async def handler_thread() -> str:
    await asyncio.to_thread(time.sleep, WAIT)   # той самий блокуючий виклик, але в окремому потоці
    return "ok"
```

Як дізнатися, чи цикл був вільний? Поставимо поруч **пульс** — задачу, яка кожні 0.05 с засинає і записує, наскільки пізніше прокинулась. Якщо цикл вільний, вона прокидається вчасно. Якщо хтось його тримає — запізнюється рівно на стільки, скільки його тримали:

```python title="blocking_plain_demo.py (фрагмент)"
async def pulse(stop: asyncio.Event, late: list[float], interval: float = 0.05) -> None:
    """Засинає на interval і записує, наскільки пізніше прокинулась."""
    loop = asyncio.get_running_loop()
    while not stop.is_set():
        start = loop.time()
        await asyncio.sleep(interval)
        late.append(loop.time() - start - interval)
```

Пульс — це той самий `/health` з історії Тараса, тільки всередині процесу: дрібна задача, якій потрібен вільний цикл на мить.

??? question "Подумай: три «запити» одночасно через `asyncio.gather`, кожен по 0.3 с. Скільки триватиме кожен варіант і наскільки запізниться пульс?"
    ```text
    --- 1. 3 одночасних «запити», кожен чекає 0.3 с; поруч — пульс кожні 0.05 с
       time.sleep у корутині                  усього 0.90 с | пульс запізнився до 0.85 с
       await asyncio.sleep                    усього 0.30 с | пульс запізнився до 0.00 с
       await asyncio.to_thread(time.sleep)    усього 0.30 с | пульс запізнився до 0.00 с
    ```

    - `time.sleep` у корутині: `gather` нічого не прискорив — три запити йшли **по черзі** (0.9 с), а пульс майже весь цей час стояв (0.85 с).
    - `await asyncio.sleep`: 0.3 с на всіх трьох, пульс вчасно.
    - `asyncio.to_thread`: той самий блокуючий `time.sleep`, але в потоці. Цикл вільний, і три потоки чекають разом — 0.3 с.

І ще одне: `asyncio` вміє сам помітити, що його тримали. Якщо запустити цикл у **debug-режимі** (`asyncio.run(..., debug=True)`), він повідомляє про кожен крок, що тримав цикл довше за 0.1 с:

```text
--- 2. asyncio.run(..., debug=True): asyncio сам повідомляє про повільний крок
   WARNING asyncio: Executing <Task finished name='Task-22' coro=<handler_blocking() done, defined at blocking_plain_demo.py:28> result='ok' created at runners.py:100> took 0.302 seconds
```

??? question "Подумай: що болить у першому варіанті? І чому це гірше, ніж просто «повільний запит»?"
    Повільний запит — проблема лише того, хто його надіслав. Тут повільними стали **всі**: і два інших «запити», які мусили чекати своєї черги, і пульс, який узагалі нічого не робив. Блокування одного виклику перетворилось на зупинку всього циклу.

    І друге: код виглядає нормально. `async def`, `gather` — усе «асинхронне». Помилку не видно ні оком, ні одним запитом у Swagger. Її видно лише тоді, коли запитів кілька одночасно.

## Проблема { #problem }

У процесі uvicorn **один потік циклу подій** обслуговує всі `async def`-ендпоінти. Поки корутина чекає на `await`, цикл працює на інших. Але виклик **без** `await` — `requests.get`, `time.sleep`, синхронний драйвер бази, цикл обчислень, `bcrypt` — займає цей потік цілком. На цей час зупиняються **всі** запити процесу: ті, що вже виконуються, нові, `/health`. Повільним стає не один ендпоінт, а весь сервер.

Що з цим робити, залежить від того, **чим** зайнятий виклик:

- він **чекає** (мережа, диск, база) — замінити на асинхронну бібліотеку з `await` або винести в потік;
- він **рахує** на чистому Python — винести в інший процес (потік не допоможе через [GIL](concurrency_basics.md#gil));
- він **рахує в C-коді, що відпускає GIL** (`bcrypt`, `hashlib`, `zlib`) — винести в потік: це дешевше за процес.

Далі — кожен з трьох випадків на справжньому FastAPI під uvicorn, з виміром «до» і «після». А потім — як знайти блокування, про яке ти не знаєш.

## Ментальна модель { #mental-model }

Та сама історія Тараса в часі: клієнт A викликає `/requests`, клієнт B — `/health`.

```mermaid
sequenceDiagram
    participant A as клієнт A: /requests
    participant H as клієнт B: /health
    participant L as цикл подій
    participant U as джерело (0.5 с)
    A->>L: запит
    L->>U: requests.get — без await, потік зайнятий
    H->>L: /health
    Note over L,H: /health лежить у черзі: циклу ніколи
    U-->>L: відповідь через 0.5 с
    L-->>A: відповідь
    L-->>H: /health — лише тепер
    Note over L: з httpx: await client.get — цикл одразу відповідає /health
```

На [кроці 1](../tutorials/01_fastapi_basics/async_measurements.md) той самий ефект виміряно на `time.sleep`. Тут — на справжньому мережевому виклику, на процесорі і на `bcrypt`, з датчиком затримки циклу подій.

## Дослід: мережа { #network }

[`blocking_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/blocking_app.py) звертається до локального «джерела» [`upstream_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/upstream_app.py), яке відповідає через 0.5 с. Ендпоінт з історії Дмитра і дві заміни:

```python title="blocking_app.py (фрагмент)"
@app.get("/requests")
async def with_requests(delay: float = 0.5) -> dict:
    return requests.get(f"{UPSTREAM}/page/1", params={"delay": delay}, timeout=10).json()   # блокує цикл


@app.get("/requests-def")
def with_requests_in_def(delay: float = 0.5) -> dict:
    return requests.get(f"{UPSTREAM}/page/1", params={"delay": delay}, timeout=10).json()   # потік з пулу


@app.get("/httpx")
async def with_httpx(request: Request, delay: float = 0.5) -> dict:
    response = await request.app.state.http.get("/page/1", params={"delay": delay})        # await
    return response.json()
```

- `/requests` — як в історії: `async def` + блокуючий `requests`.
- `/requests-def` — **той самий** код, лише `def` замість `async def`. FastAPI виконає його в пулі потоків ([async def чи def](endpoint_types.md#where)).
- `/httpx` — асинхронний клієнт `httpx.AsyncClient` з `await`.

Клієнт `httpx` створюється **один раз** при старті в `lifespan` і закривається при зупинці — так само, як пул процесів і датчик лагу нижче:

```python title="blocking_app.py (фрагмент)"
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.http = httpx.AsyncClient(base_url=UPSTREAM, timeout=10)     # один клієнт на процес
    app.state.processes = ProcessPoolExecutor(max_workers=4)
    watcher = asyncio.create_task(watch_lag())
    yield
    watcher.cancel()
    app.state.processes.shutdown()
    await app.state.http.aclose()
```

??? note "Чому тут `lifespan` і `app.state`, а не lifespan-залежність, як сховище на кроці 1"
    На [кроці 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md#depends) сховище потрібне лише ендпоінтам, тож його створює lifespan-залежність. Тут у `lifespan` живе ще й **фонова задача** `watch_lag` — її не просить жоден ендпоінт, вона має стартувати разом із процесом і зупинитись разом із ним. Ресурси, спільні з фоновими задачами й middleware, у News Hub з кроку 4 теж живуть у `lifespan` і `app.state` ([крок 4](../tutorials/04_middleware_redis/index.md)). Для механізму блокування різниці немає: важливо лише, що клієнт **один на процес**, а не новий на кожен запит.

[`blocking_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/blocking_demo.py) надсилає п'ять одночасних запитів до кожного ендпоінта і поруч кожні 50 мс питає `/health` — як Тарас. «Лаг циклу» — найбільше запізнення фонової задачі-пульсу всередині сервера (про неї — [нижче](#lag)).

??? question "Подумай: п'ять одночасних запитів, джерело відповідає за 0.5 с. Скільки триватиме кожен варіант і скільки чекатиме `/health`?"
    ```text
    --- 1. мережа: 5 одночасних запитів до джерела, що відповідає за 0.5 с
       /requests     async def + requests.get            2.52 с | /health до 2.46 с | лаг циклу 2.47 с
       /requests-def def + requests.get (пул потоків)    0.52 с | /health до 0.00 с | лаг циклу 0.00 с
       /httpx        async def + await httpx             0.51 с | /health до 0.00 с | лаг циклу 0.00 с
    ```

    - `requests` у `async def`: п'ять запитів **по черзі**, 2.5 с, і цикл подій стояв до 2.47 с поспіль. `/health` чекав за всіма п'ятьма — саме це бачив Тарас.
    - Той самий `requests` у `def` — 0.52 с: кожен виклик блокує свій потік пулу, а не цикл.
    - `httpx.AsyncClient` з `await` — 0.51 с і нуль затримки циклу: правильна заміна.

Скільки саме чекав `/health`, залежить від того, в якому порядку цикл розбирає чергу між блокуваннями. У цьому запуску `/health` став у чергу за всіма п'ятьма — 2.46 с. У попередньому запуску того самого демо (2026-11-12) він проскочив між блокуваннями і чекав «лише» 0.45 с. Найгірший випадок — сума всіх блокувань, і саме на нього треба розраховувати.

## Каскадний ефект { #cascade }

Блокування **додається**, а не усереднюється. Якщо ендпоінт тримає цикл `t` секунд і приходить `n` таких запитів одночасно, останній з них і **кожен інший запит** процесу чекає до `n × t`. У досліді вище: 5 × 0.5 = 2.5 с.

??? question "Подумай: що зроблять клієнти, які не дочекались відповіді? І що зробить Docker, коли `/health` не відповідає?"
    Клієнти повторюють запит — і черга до заблокованого циклу росте. Docker (чи балансувальник) після кількох невдалих перевірок `/health` вважає процес мертвим і перезапускає його — разом з усіма запитами, що вже виконувались. Саме це двічі бачив Тарас.

Під навантаженням це розкручується спіраллю:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. блокування"]
        direction LR
        a1["5 запитів × 0.5 с<br>без await"] --> a2["запити йдуть<br>по одному: 2.5 с"]
    end
    subgraph S2 ["2. повтори"]
        direction LR
        b1["клієнти не дочекались"] --> b2["повторюють запит:<br>черга росте"]
    end
    subgraph S3 ["3. /health мовчить"]
        direction LR
        c1{"health-check<br>відповів вчасно?"} -- ні --> c2["процес «мертвий»"]
    end
    subgraph S4 ["4. перезапуск"]
        direction LR
        d1["Docker перезапускає<br>контейнер"] --> d2["усі запити в роботі<br>обірвано"]
    end
    S1 --> S2 --> S3 --> S4

    class a1,b1 step
    class a2,b2 warning
    class c1 decision
    class c2,d1,d2 error
```

Тому одна «невинна» `time.sleep(1)` у рідкісному ендпоінті — це не повільний ендпоінт, а періодична зупинка всього сервера.

## Дослід: процесор { #cpu }

З мережею просто: є асинхронні бібліотеки. А що, як виклик не чекає, а **рахує**? `crunch` — 0.3 с чистого процесора на Python:

```python title="blocking_app.py (фрагмент)"
def crunch(n: int = 8_000_000) -> int:
    return sum(i * i for i in range(n))       # ≈ 0.3 с чистого процесора


@app.get("/cpu")
async def cpu_in_loop() -> dict:
    return {"result": crunch()}                                                          # блокує цикл


@app.get("/cpu-def")
def cpu_in_thread() -> dict:
    return {"result": crunch()}                                                          # потік, але GIL


@app.get("/cpu-process")
async def cpu_in_process(request: Request) -> dict:
    loop = asyncio.get_running_loop()
    return {"result": await loop.run_in_executor(request.app.state.processes, crunch)}   # інший процес
```

Новий інструмент тут — **`loop.run_in_executor(pool, f)`**: «виконай `f` у цьому пулі виконавців і дай мені `await`-нути результат». Пул — `ProcessPoolExecutor` з чотирьох **процесів**, створений у `lifespan`. Кожен процес має свій інтерпретатор Python і свій GIL.

??? question "Подумай: `/cpu-def` виконується в потоці пулу, а не в циклі. Чи буде `/health` відповідати миттєво, як з `/requests-def`?"
    ```text
    --- 2. процесор: 5 одночасних обчислень
       /cpu          async def + цикл обчислень          1.80 с | /health до 1.75 с | лаг циклу 1.75 с
       /cpu-def      def + цикл обчислень (GIL)          1.89 с | /health до 0.20 с | лаг циклу 0.17 с
       /cpu-process  run_in_executor(ProcessPool)        0.90 с | /health до 0.00 с | лаг циклу 0.00 с
    ```

    Ні. З мережею потік **чекав** і відпускав GIL — циклу нічого не заважало. З обчисленнями потік **рахує** і тримає GIL, а цикл подій — теж потік Python, і йому GIL потрібен, щоб відповісти на `/health`.

- `async def` з обчисленням — цикл стоїть 1.75 с, як з `time.sleep`.
- `def` — цикл живий, але **не вільний**: потоки з обчисленнями забирають GIL у потоку циклу, і `/health` чекав до 0.2 с. Самі обчислення не стали швидшими (1.89 с): GIL пускає їх по одному ([GIL](concurrency_basics.md#gil)).
- `ProcessPoolExecutor` — цикл вільний, а обчислення йдуть паралельно на чотирьох процесах пулу (0.9 с — дві хвилі: 4 + 1).

Ціна процесу — у тому, як туди потрапляють дані. Аргументи й результат передаються між процесами через `pickle`: функція має бути на рівні модуля (не `lambda`), а великі дані копіюються. Тому пул створюють **один раз** у `lifespan`: старт процесу — це запуск нового інтерпретатора, десятки чи сотні мілісекунд.

## Дослід: `bcrypt` { #bcrypt }

Третій випадок — найпідступніший, бо трапляється в кожному API з паролями. Перевірка пароля — навмисно повільна робота процесора: 12 раундів `bcrypt` — ≈ 0.2–0.3 с, щоб підбір пароля був дорогим. Але `bcrypt` написаний не на Python і **відпускає GIL**, поки рахує:

```python title="blocking_app.py (фрагмент)"
@app.get("/login")
async def login_in_loop() -> dict:
    return {"ok": bcrypt.checkpw(b"wrong", PASSWORD_HASH)}                              # ≈ 0.25 с у циклі


@app.get("/login-thread")
async def login_in_thread() -> dict:
    return {"ok": await run_in_threadpool(bcrypt.checkpw, b"wrong", PASSWORD_HASH)}     # bcrypt відпускає GIL
```

`run_in_threadpool` (з `fastapi.concurrency`) — той самий пул потоків, що й для `def`-ендпоінтів ([async def чи def](endpoint_types.md#where)).

??? question "Подумай: `bcrypt` — теж обчислення. Чи допоможе тут потік, якщо з `crunch` він не допоміг?"
    ```text
    --- 3. bcrypt.checkpw (12 раундів): 5 одночасних входів
       /login        async def + bcrypt.checkpw          1.12 с | /health до 1.06 с | лаг циклу 1.07 с
       /login-thread await run_in_threadpool(checkpw)    0.25 с | /health до 0.00 с | лаг циклу 0.00 с
    ```

    Допоможе, і ще як: 0.25 с на всі п'ять входів замість 1.12 с і нуль затримки циклу. `bcrypt` рахує в C-коді й на цей час відпускає GIL — тож п'ять потоків рахують **справді паралельно** на п'яти ядрах, а цикл подій вільний.

Те саме стосується `hashlib`, `zlib` і багатьох операцій Pillow та NumPy: обчислення в C-коді, що відпускає GIL, переносять у **потік** — дешевше й без `pickle`. Обчислення на чистому Python — у **процес**.

## Таблиця замін { #replacements }

Три досліди складаються в одне правило: **у `async def` — лише `await` асинхронних бібліотек**. Усе інше — у `def`, у потік або в процес. Що на що міняти:

| Блокуючий виклик в `async def` | Заміна | Перевірено тут |
|---|---|---|
| `time.sleep(n)` | `await asyncio.sleep(n)` | [простий Python](#plain-python), [крок 1](../tutorials/01_fastapi_basics/async_measurements.md#results) |
| `requests.get(url)`, `urllib.request` | `await client.get(url)` — `httpx.AsyncClient` або `aiohttp.ClientSession`, **один на застосунок**, створений при старті | [мережа](#network) |
| синхронний драйвер бази (`psycopg2`, `sqlite3`, синхронна сесія SQLAlchemy) | async-драйвер: `asyncpg`, psycopg 3 в async-режимі, `aiosqlite`; SQLAlchemy `AsyncSession` ([Частина V](../05_databases/README.md)) | [крок 1: `/db-sync-broken`](../tutorials/01_fastapi_basics/async_measurements.md#results) |
| синхронний клієнт Redis (`redis.Redis`) | `redis.asyncio.Redis` | — |
| SDK без async-клієнта | `def`-ендпоінт або `await run_in_threadpool(...)` | [мережа](#network) (`/requests-def`) |
| обчислення на чистому Python (сотні мс і більше) | `await loop.run_in_executor(process_pool, f, ...)` | [процесор](#cpu) |
| `bcrypt`, `hashlib`, `zlib`, Pillow — C-код, що відпускає GIL | `await run_in_threadpool(f, ...)` | [bcrypt](#bcrypt) |
| `subprocess.run(cmd)` | `await asyncio.create_subprocess_exec(...)` | — |
| читання великого файлу `open(...).read()` | `await run_in_threadpool(...)` (бібліотека `aiofiles` робить те саме — потоками) | — |
| `socket.gethostbyname` | `await loop.getaddrinfo(...)` (asyncio сам виконує його в потоці) | — |

`run_in_threadpool` чи `asyncio.to_thread`? У [простому Python](#plain-python) був `asyncio.to_thread` — він зі стандартної бібліотеки. У застосунку FastAPI краще `run_in_threadpool`: він іде в той самий пул з лімітом 40, що й `def`-ендпоінти, і вся синхронна робота лишається під одним лімітером ([async def чи def: розмір пулу](endpoint_types.md#thread-limit)).

## Як знайти блокування { #find }

Таблиця замін допомагає, коли ти **знаєш**, де блокуючий виклик. Але найнебезпечніші — ті, про які не знаєш: синхронний виклик усередині «асинхронної» бібліотеки, забута `time.sleep` у рідкісній гілці, розбір великого JSON. Їх шукають трьома інструментами — від розробки до production.

??? question "Подумай: блокуючий виклик в одному з сотні ендпоінтів. Один запит у Swagger відповідає за 0.3 с — нормально. Як дізнатися, що він блокує цикл, а не просто повільний?"
    Подивитись не на сам запит, а на **інших**: чи затримується щось, що мало б відповідати миттєво. Так працюють усі три інструменти нижче — debug-режим asyncio міряє, скільки кожен крок тримав цикл; датчик лагу міряє, наскільки запізнилась задача-пульс; навантажувальний тест міряє, скільки чекав `/health`.

### Debug-режим asyncio { #debug-mode }

`PYTHONASYNCIODEBUG=1` (або `asyncio.run(main(), debug=True)`, як у [простому Python](#plain-python)) вмикає перевірки циклу подій. Одна з них — попередження про кожен крок, що тримав цикл довше за `loop.slow_callback_duration` (0.1 с за замовчуванням). Під uvicorn змінну задають у середовищі:

```bash
PYTHONASYNCIODEBUG=1 uvicorn blocking_app:app --port 8793
```

```text
--- 4. PYTHONASYNCIODEBUG=1: asyncio сам називає повільний крок
   Executing <Task finished name='Task-4' coro=<RequestResponseCycle.run_asgi() done, defined at httptools_impl.py:435> result=None took 0.506 seconds
   WARNING:  цикл подій запізнився на 0.46 с
```

Перший рядок — від asyncio, другий — від датчика лагу нижче. Попередження спрацювало і зі стандартним циклом, і з `uvloop`. Межі:

- Воно називає **задачу**, а не рядок. У простому Python це була наша корутина `handler_blocking()`; під uvicorn — `RequestResponseCycle.run_asgi`, задача запиту, однакова для всіх ендпоінтів. Який саме ендпоінт — шукай за часом у журналі доступу або за [лагом циклу](#lag).
- Debug-режим сповільнює цикл і додає перевірки на кожен виклик — для розробки й тестів, не для production.
- Корутину, яку забули `await`, Python позначає завжди (`RuntimeWarning: coroutine '...' was never awaited`); debug-режим додає до попередження місце, де її створено.

### Лаг циклу подій { #lag }

У production debug-режим вимкнено. Найпростіший датчик там — той самий пульс, що в [простому Python](#plain-python): фонова задача засинає на короткий інтервал і міряє, наскільки пізніше прокинулась. Запізнення = цикл у цей час був зайнятий чимось без `await`:

```python title="blocking_app.py (фрагмент)"
async def watch_lag(interval: float = 0.05) -> None:
    """Засинає на interval і міряє, наскільки пізніше прокинулась. Запізнення = цикл був зайнятий."""
    loop = asyncio.get_running_loop()
    while True:
        start = loop.time()
        await asyncio.sleep(interval)
        late = loop.time() - start - interval
        lag["max"] = max(lag["max"], late)
        if late > 0.2:
            logger.warning("цикл подій запізнився на %.2f с", late)
```

Задача запускається в `lifespan` (`asyncio.create_task(watch_lag())`) і скасовується при зупинці. Стовпець «лаг циклу» в усіх таблицях вище — з неї: ендпоінт `/lag` віддає найбільше запізнення з минулого виклику. Метрика «максимальний лаг за хвилину» в моніторингу показує блокування раніше, ніж скарги користувачів.

### Навантаження з пробою `/health` { #probe }

Один запит у Swagger блокування не покаже. Покажуть 5–10 одночасних запитів і паралельний `/health`, як у `blocking_demo.py`: якщо `/health` чекає — щось тримає цикл. Це перевірка «ззовні», без жодних змін у коді сервера, — нею зручно перевіряти підозрілий ендпоінт перед релізом.

## У News Hub { #news-hub }

Майже весь код News Hub — `await` асинхронних бібліотек (SQLAlchemy з `asyncpg`/`aiosqlite`, `redis.asyncio`, `aiohttp`, async-клієнти LLM), а синхронне живе в `def`-залежностях і в потоках бібліотек (DNS у `aiohttp` — `ThreadedResolver`, на ньому побудований `PolicyResolver` у [`safe_fetch.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/safe_fetch.py)). Два місця заслуговують окремої розмови.

**Вхід адміна — `bcrypt`, і він уже в пулі потоків.** Ендпоінт `POST /api/admin/token` — `async def`, а `authenticate` викликає `bcrypt.checkpw` з 12 раундами (`hash_password` у `security.py`). Це той самий виклик, що `/login` у досліді. Викликаний прямо, він тримав би цикл ≈ 0.2–0.3 с на кожну спробу входу — для **всіх** запитів процесу. Від масового підбору захищають ліміти входу ([крок 8](../tutorials/08_security/admin_jwt.md#login-limit)), але не від одночасних спроб з багатьох адрес: ліміт рахує спроби, а цикл зупиняє кожна. Тому з кроку 8 виклик іде в пул, як `/login-thread`:

```python title="steps/12_ci_cd/news_hub/api.py (фрагмент)"
    if not await run_in_threadpool(authenticate, settings, body.username, body.password):
        await guard.failed(body.username)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="неправильне ім'я або пароль")
```

Вимір «до і після» на справжньому News Hub — [крок 8: bcrypt у пулі потоків](../tutorials/08_security/admin_jwt.md#threadpool): п'ять одночасних входів, `/health` чекав від 0.16 до 1.09 с до зміни і 2–4 мс після. Тести цього не бачать (`pytest` зелений в обох варіантах) — це питання часу, а не результату, тому правило записане в `CLAUDE.md` кроку.

**Розбір HTML — у циклі.** У [`scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/scraper.py) `fetch_one` після `await resp.text(...)` викликає `parse_rbc_news(html)` — BeautifulSoup, чистий процесор. Для сімох сторінок rbc.ua це короткі відрізки, але це обчислення в циклі подій. Виміри — у розділі [Парсинг HTML → розбір — це процесор](../01_http_and_rest/html_parsing.md#cpu): справжня сторінка стрічки розбирається ≈ 10 мс, а важка синтетична (9602 теги) тримала цикл 173 мс; в `asyncio.to_thread` затримка циклу впала до 15 мс. Якщо [лаг циклу](#lag) під час збору росте — розбір переносять у `run_in_threadpool` або в процес.

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `requests` у `async def` | запити по одному, `/health` чекає | `httpx.AsyncClient` / `aiohttp` |
| новий `httpx.AsyncClient()` на кожен запит | нове з'єднання (TCP + TLS) щоразу | один клієнт на процес, створений при старті й закритий при зупинці |
| синхронна сесія SQLAlchemy в `async def` | кожен SQL-запит блокує цикл | `AsyncSession` і async-драйвер |
| обчислення в `def` «щоб не блокувати» | цикл живий, але GIL гальмує і його, і самі обчислення | `ProcessPoolExecutor`; для C-бібліотек — потік |
| `ProcessPoolExecutor()` в ендпоінті | новий пул процесів на кожен запит: секунди на старт | один пул у `lifespan` |
| `bcrypt.checkpw` в `async def` | ≈ 0.2–0.3 с зупинки всього процесу на кожну спробу входу | `await run_in_threadpool(...)` |
| «async-бібліотека» з синхронним викликом усередині | блокування, якого не видно в коді ендпоінта | перевірити лагом циклу під навантаженням |
| debug-режим asyncio в production | зайві витрати на кожен виклик | у production — датчик лагу і метрики |

## Налагодження { #debugging }

1. **Відтвори навантаженням:** 5–10 одночасних запитів до підозрілого ендпоінта і паралельний `/health`.
2. **Подивись лаг:** зростає — блокує щось у циклі; не зростає, а відповіді повільні — чекання поза циклом (пул потоків, пул з'єднань бази, саме джерело).
3. **Увімкни `PYTHONASYNCIODEBUG=1` локально** — побачиш, скільки триває кожен повільний крок.
4. **Знайди рядок:** обгорни підозрілі виклики `time.perf_counter()` або тимчасово винеси їх у `run_in_threadpool` — якщо лаг зник, блокував саме він.

## Безпека { #security }

- **Блокуючий ендпоінт — готова DoS-атака.** Достатньо кількох одночасних запитів до нього, щоб процес перестав відповідати всім. Найнебезпечніші — ті, що доступні без автентифікації і повільні навмисно: вхід з `bcrypt`, генерація звітів.
- **Обмеження частоти не замінює неблокуючий код**: воно рахує спроби з однієї адреси, а зупинку циклу спричиняє кожна.
- **Тайм-аут на кожен зовнішній виклик**, навіть блокуючий: `requests.get(..., timeout=10)`. Без нього один завислий сайт тримає потік (або весь цикл) безкінечно.

## Перевір себе { #questions }

1. Чому `requests.get` в `async def` гальмує не лише цей ендпоінт?
2. Чому в одному запуску `/health` чекав 2.46 с, а в іншому 0.45 с при тих самих п'яти запитах?
3. Чому `/cpu-def` не зупинив цикл, але все одно сповільнив `/health`?
4. Чому `bcrypt` переносять у потік, а `crunch()` — у процес?
5. Що саме повідомляє debug-режим asyncio і чого він не повідомляє?
6. Як помітити блокування на сервері, де debug-режим вимкнено?

??? success "Відповіді"

    1. Він займає єдиний потік циклу подій процесу; поки виклик триває, жоден інший `async def`-запит не обробляється.
    2. Залежить від порядку, у якому цикл розбирає чергу між блокуваннями: `/health` міг пройти між ними або чекати за всіма п'ятьма. Найгірший випадок — сума блокувань.
    3. Потік з обчисленнями тримає GIL, і потік циклу отримує його лише між перемиканнями: цикл працює, але з затримками.
    4. `bcrypt` рахує в C-коді й відпускає GIL — потоки працюють паралельно і дешево. `crunch()` — чистий Python, у потоках він ішов би по одному.
    5. Що задача тримала цикл довше за `slow_callback_duration` і скільки саме; не повідомляє рядок коду, а під uvicorn — і ендпоінт.
    6. Датчиком лагу циклу: фонова задача, що міряє запізнення свого `asyncio.sleep`. Або ззовні — навантаженням з паралельним `/health`.

## Що далі { #next }

[asyncio gather, TaskGroup і Semaphore: приклади](concurrency_patterns.md). Ми навчились не блокувати цикл. Але Дмитрові треба більше: забрати сім сторінок джерела **одночасно**, і щоб одна впала чи зависла сторінка не зіпсувала решту.

**Джерела:** Python — [Developing with asyncio](https://docs.python.org/3/library/asyncio-dev.html) (розділи «Debug Mode», «Running Blocking Code»), [`loop.run_in_executor`](https://docs.python.org/3/library/asyncio-eventloop.html#asyncio.loop.run_in_executor), [`loop.slow_callback_duration`](https://docs.python.org/3/library/asyncio-eventloop.html#asyncio.loop.slow_callback_duration), [`asyncio.to_thread`](https://docs.python.org/3/library/asyncio-task.html#asyncio.to_thread); FastAPI — [Concurrency and async / await](https://fastapi.tiangolo.com/async/); HTTPX — [Async Support](https://www.python-httpx.org/async/); [bcrypt на PyPI](https://pypi.org/project/bcrypt/).

---
title: "FastAPI async def чи def: різниця і що обрати"
description: "Коли писати async def, а коли def у FastAPI: де виконується кожен ендпоінт, пул на 40 потоків, run_in_threadpool і виміри під навантаженням."
---

# FastAPI async def чи def: різниця і що обрати

**Коротко.** Пиши `async def`, якщо всередині лише асинхронні бібліотеки з `await`. Пиши звичайний `def`, якщо бібліотека синхронна, наприклад `requests` чи `sqlite3`: FastAPI сам виконає таку функцію в окремому потоці. Не впевнений – бери `def`, він не зупинить увесь сервер.

> **Що ти винесеш з цього розділу.** У FastAPI ендпоінт можна оголосити і як `async def`, і як звичайний `def` — і обидва «працюють». Ти побачиш, **де** саме FastAPI виконує кожну функцію: у циклі подій чи в пулі потоків. Потім виміряєш, скільки одночасних запитів витримує кожен варіант, чому миттєвий ендпоінт іноді чекає секунди і як переносити блокуючий виклик з циклу подій двома різними способами. Код: [`examples/async_concurrency/endpoint_types_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/endpoint_types_app.py) і [`endpoint_types_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/endpoint_types_demo.py); версії: FastAPI 0.168.1, Starlette 1.10, AnyIO 4.16, uvicorn 0.57; запуск 2026-12-16.

## Історія: `def` чи `async def`? { #story }

Дмитро читає офіційний туторіал FastAPI. В одних прикладах ендпоінти — `async def`, в інших — звичайний `def`. Він пробує обидва:

```python
@app.get("/a")
async def a() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/b")
def b() -> dict[str, str]:
    return {"status": "ok"}
```

Обидва відповідають `200`. Тарас перевіряє з телефона — різниці не бачить.

??? question "Подумай: з [попереднього розділу](asgi_vs_wsgi.md#interface) ми знаємо, що ASGI-застосунок — корутина, яку uvicorn виконує в циклі подій. Корутину FastAPI може просто `await`-нути. А що він робить зі звичайною функцією `def`?"
    Якби FastAPI просто викликав `def`-функцію в циклі подій, будь-який повільний `def`-ендпоінт зупиняв би весь сервер — як `time.sleep` у [ASGI-демо](asgi_vs_wsgi.md#concurrency).

    Тому FastAPI робить інакше: `def`-функцію він виконує в **окремому потоці з пулу**, а цикл подій тим часом чекає її результату через `await` і обслуговує інших. Різниця між `def` і `async def` — у тому, **де** виконується код. Помітна вона лише під навантаженням.

## Проблема { #problem }

FastAPI приймає ендпоінт і як `async def`, і як звичайний `def`, і обидва «працюють». Різниця видна лише під навантаженням: один варіант обслуговує сотні запитів разом, другий — сорок, третій — по одному, і разом з ним стоїть увесь сервер. Щоб обирати свідомо, треба знати, **де** FastAPI виконує кожну функцію, які там межі і як перенести блокуючий виклик з циклу подій.

На [кроці 1](../tutorials/01_fastapi_basics/async_measurements.md) це виміряно на демо-застосунку з `time.sleep`. Тут — механізм: потоки, пул, його розмір, залежності й два різні способи «виконати в потоці».

Аналогія з ресторану. У залі один офіціант — це **цикл подій**: він швидко бігає між столиками, але якщо сам почне смажити котлету, зал залишиться без нього. На кухні — **пул потоків**: 40 кухарів. Замовлення `def` офіціант передає на кухню й іде далі. Але кухарів рівно 40: сорок перше замовлення чекатиме, поки хтось звільниться.

## Де виконується кожен ендпоінт { #where }

[`endpoint_types_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/endpoint_types_app.py) — той самий «повільний виклик» у шести варіантах. Кожен ендпоінт чекає `d` секунд і повертає назву та номер потоку, у якому виконувався:

```python title="endpoint_types_app.py (фрагмент)"
def here() -> str:
    """Назва потоку і його номер: усі потоки пулу anyio звуться однаково."""
    return f"{threading.current_thread().name} #{threading.get_ident() % 10_000}"


@app.get("/async-await")
async def async_await(d: float = 1.0) -> dict[str, str]:
    await asyncio.sleep(d)                      # 1. async def + await: цикл подій вільний
    return {"thread": here()}


@app.get("/async-blocking")
async def async_blocking(d: float = 1.0) -> dict[str, str]:
    time.sleep(d)                               # 2. async def + блокуючий виклик: цикл подій стоїть
    return {"thread": here()}


@app.get("/sync-def")
def sync_def(d: float = 1.0) -> dict[str, str]:
    time.sleep(d)                               # 3. def: FastAPI виконує в пулі потоків
    return {"thread": here()}


@app.get("/async-threadpool")
async def async_threadpool(d: float = 1.0) -> dict[str, str]:
    thread = await run_in_threadpool(lambda: (time.sleep(d), here())[1])   # той самий пул, що й для def
    return {"thread": thread}


@app.get("/async-to-thread")
async def async_to_thread(d: float = 1.0) -> dict[str, str]:
    thread = await asyncio.to_thread(lambda: (time.sleep(d), here())[1])   # ІНШИЙ пул: executor циклу подій
    return {"thread": thread}


def sync_dependency() -> str:
    return here()


@app.get("/dependency")
async def dependency(dep_thread: Annotated[str, Depends(sync_dependency)]) -> dict[str, str]:
    return {"thread": here(), "dependency_thread": dep_thread}
```

Два нові інструменти в цьому коді:

- **`run_in_threadpool(f)`** (з `fastapi.concurrency`) — «виконай синхронну функцію `f` у пулі потоків і дай мені `await`-нути результат». Так усередині `async def` можна викликати блокуючий шматок, не зупиняючи цикл.
- **`asyncio.to_thread(f)`** — те саме зі стандартної бібліотеки Python.

[`endpoint_types_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/endpoint_types_demo.py) запускає застосунок справжнім uvicorn і викликає кожен ендпоінт з `d=0`.

??? question "Подумай: у якому потоці виконається кожен з шести ендпоінтів? Зокрема — `def`-залежність `async def`-ендпоінта `/dependency`."
    ```text
    --- 1. де виконується кожен ендпоінт (d=0)
       ліміти: {'anyio_thread_limit': 40, 'to_thread_workers': 20}
       /async-await       {'thread': 'MainThread #3632'}
       /async-blocking    {'thread': 'MainThread #3632'}
       /sync-def          {'thread': 'AnyIO worker thread #2992'}
       /async-threadpool  {'thread': 'AnyIO worker thread #2992'}
       /async-to-thread   {'thread': 'uvloop_0 #288'}
       /dependency        {'thread': 'MainThread #3632', 'dependency_thread': 'AnyIO worker thread #2992'}
    ```

    Номери потоків від запуску до запуску різні; однакові номери в одному запуску — це той самий потік.

- `async def` — у `MainThread`: це потік циклу подій uvicorn. Блокуючий виклик там зупиняє все.
- `def` і `run_in_threadpool` — в одному пулі: `AnyIO worker thread` (AnyIO — бібліотека, на якій Starlette і FastAPI будують роботу з потоками). `run_in_threadpool` зі Starlette — це `anyio.to_thread.run_sync`, яким FastAPI сам викликає `def`-функції.
- `asyncio.to_thread` — у потоці executor-а циклу подій (`uvloop_0`; зі стандартним циклом — `asyncio_0`). Executor — це пул потоків, який має сам цикл подій. Це окремий пул зі своїм розміром.
- **Залежність `def` — теж у пулі потоків**, навіть якщо ендпоінт `async def`. Правило «корутина — у цикл, функція — у потік» FastAPI застосовує до **кожної** функції окремо: ендпоінта, кожної залежності, `BackgroundTasks` (`def`-задача теж іде в пул).

## Ментальна модель { #mental-model }

Що робить FastAPI з кожною функцією — ендпоінтом і кожною залежністю — покроково:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. маршрут знайдено"]
        direction LR
        R["GET /sync-def"] --> K{"функція —<br>корутина?"}
    end
    subgraph S2 ["2а. async def: у циклі подій"]
        direction LR
        A1["await func()"] --> A2{"усередині<br>лише await?"}
        A2 -- так --> A3["цикл вільний<br>на кожному await"]
        A2 -- ні --> A4["блокуючий виклик:<br>стоїть увесь процес"]
    end
    subgraph S3 ["2б. def: у пулі потоків"]
        direction LR
        D1["run_in_threadpool(func)"] --> D2{"вільний токен<br>лімітера (40)?"}
        D2 -- так --> D3["потік AnyIO worker:<br>func() блокує лише його"]
        D2 -- ні --> D4["чекає в черзі,<br>цикл вільний"]
    end
    S1 -- так --> S2
    S1 -- ні --> S3

    class R step
    class K,A2,D2 decision
    class A1,D1 step
    class A3,D3 success
    class A4 error
    class D4 warning
```

«Токен лімітера» — це «місце на кухні». Лімітер AnyIO видає 40 токенів; кожен виклик у пулі бере один і повертає по завершенні. Нема вільного токена — виклик чекає в черзі.

| Ендпоінт | Де виконується | Скільки одночасно (на процес) | Що можна всередині |
|---|---|---|---|
| `async def` + `await` | цикл подій | тисячі | лише `await` асинхронних бібліотек |
| `async def` + блокуючий виклик | цикл подій | **один** — і весь сервер чекає | — це помилка |
| `def` | пул потоків AnyIO | 40 (розмір лімітера) | блокуючий код: `requests`, синхронний драйвер, файл |
| `async def` + `await run_in_threadpool(f)` | той самий пул потоків | 40 разом з усіма `def` | блокуючий шматок всередині async-ендпоінта |
| `async def` + `await asyncio.to_thread(f)` | **інший** пул: executor циклу подій | `min(32, ядра + 4)` | те саме, але поза лімітером FastAPI |

## Скільки одночасно { #throughput }

Тепер кожен ендпоінт чекає 1 с, а демо надсилає багато одночасних запитів: 100 до `/async-await`, 5 до `/async-blocking` (більше немає сенсу — побачиш чому), по 60 до решти.

??? question "Подумай: пул — 40 потоків, а запитів до `/sync-def` — 60, кожен по 1 с. Скільки триватиме все? А 60 запитів до `/async-to-thread`, де пул — 20 потоків?"
    ```text
    --- 2. одночасні запити, кожен чекає 1 с
       /async-await       × 100:  1.10 с, різних потоків: 1
       /async-blocking    ×   5:  5.01 с, різних потоків: 1
       /sync-def          ×  60:  2.03 с, різних потоків: 40
       /async-threadpool  ×  60:  2.12 с, різних потоків: 40
       /async-to-thread   ×  60:  3.12 с, різних потоків: 20
    ```

    Попередній запуск (2026-11-12, FastAPI 0.162) дав 1.12 / 5.01 / 2.03 / 2.10 / 3.10 с — та сама картина.

Час — це «скільки хвиль» × тривалість одного виклику:

- `async-await`: 100 очікувань в одному потоці — одна хвиля, ≈ 1 с.
- `async-blocking`: по одному — 5 хвиль, 5 с. Сотня таких запитів чекала б 100 с.
- `sync-def` і `run_in_threadpool`: 40 потоків → 60 запитів = 2 хвилі (40 + 20), ≈ 2 с.
- `asyncio.to_thread`: 20 потоків (`min(32, 16 ядер + 4)`) → 3 хвилі (20 + 20 + 20), ≈ 3 с.

## Пул спільний: хто ще чекає { #starvation }

Пул потоків один на процес, і його ділять **усі** `def`-ендпоінти, `def`-залежності, `run_in_threadpool`, `def`-фонові задачі й читання `UploadFile`.

Демо займає всі 40 потоків сорока повільними запитами до `/sync-def` і в цей момент питає два миттєві ендпоінти: `/health` (`async def`) і `/health-sync` (`def`).

??? question "Подумай: обидва `/health` нічого не роблять, лише повертають `{"status": "ok"}`. Чи однаково швидко вони відповідять?"
    ```text
    --- 3. пул зайнятий: хто чекає
       /health      (async def) під час 40 × /sync-def:  0.00 с
       /health-sync (def)       під час 40 × /sync-def:  1.71 с
    ```

    Ні. Миттєвий `def`-ендпоінт чекав 1.7 с вільного потоку, а `async def` відповів одразу: йому потік з пулу не потрібен.

Так один повільний `def`-ендпоінт під навантаженням гальмує інші `def`-ендпоінти й усі ендпоінти з `def`-залежностями, хоча цикл подій вільний. На кухні всі 40 кухарів смажать довгу страву — і навіть склянку води ніхто не наллє.

## Розмір пулу { #thread-limit }

Розмір задає лімітер AnyIO (`total_tokens`, за замовчуванням 40). Змінюють його при старті процесу — у `lifespan`:

```python title="endpoint_types_app.py (фрагмент)"
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    limiter = anyio.to_thread.current_default_thread_limiter()
    if limit := os.getenv("THREAD_LIMIT"):
        limiter.total_tokens = int(limit)       # пул для def-ендпоінтів, def-залежностей і run_in_threadpool
    app.state.thread_limit = limiter.total_tokens
    yield
```

Демо перезапускає застосунок з `THREAD_LIMIT=100` і повторює 60 запитів.

??? question "Подумай: пул тепер 100. Що станеться з `/sync-def`, `/async-threadpool` і `/async-to-thread`?"
    ```text
    --- 4. THREAD_LIMIT=100 (total_tokens лімітера anyio)
       /sync-def          ×  60:  1.07 с, різних потоків: 60
       /async-threadpool  ×  60:  1.17 с, різних потоків: 60
       /async-to-thread   ×  60:  3.09 с, різних потоків: 20
    ```

    У попередньому запуску (2026-11-12) було 1.12 / 1.23 / 3.15 с і **59** різних потоків: один потік встиг узяти два запити.

- `def` і `run_in_threadpool` — одна хвиля, ≈ 1 с: потоків вистачило на всіх.
- `asyncio.to_thread` — не змінився: лімітер AnyIO на нього не діє. Два пули — дві ручки налаштування й два різні місця, де шукати чергу.
- **Більший пул — не безкоштовний.** Кожен потік — пам'ять ([ціна виконавця](concurrency_basics.md#cost)). Для обчислень на чистому Python більше потоків не дасть нічого (GIL). Для синхронного драйвера бази більше потоків, ніж з'єднань у пулі бази, лише переносить чергу туди.

## Що обрати { #choose }

| Що всередині | Ендпоінт |
|---|---|
| лише async-бібліотеки (`httpx.AsyncClient`, `asyncpg`, `redis.asyncio`, `aiohttp`) | `async def` |
| лише синхронні бібліотеки (`requests`, `psycopg2`, `sqlite3`, SDK без async) | `def` — FastAPI сам перенесе в потік |
| переважно async, але є один блокуючий виклик | `async def` + `await run_in_threadpool(f, ...)` |
| обчислення на сотні мілісекунд і більше | `ProcessPoolExecutor` через `loop.run_in_executor` ([Чому сервер зависає](blocking_code.md#cpu)) |
| нічого не чекає і не рахує (віддати значення з `app.state`) | `async def`: без переходу в потік |
| сумніваєшся | `def`: у гіршому разі обмежиш себе 40 потоками, а не зупиниш сервер |

`run_in_threadpool` чи `asyncio.to_thread`? Обидва переносять виклик у потік. У застосунку FastAPI `run_in_threadpool` (або `anyio.to_thread.run_sync`) тримає всю синхронну роботу під одним лімітером, який видно й можна налаштувати. `asyncio.to_thread` — стандартна бібліотека, зручна поза FastAPI, але це другий, незалежний пул.

## У News Hub { #news-hub }

- **Усі ендпоінти — `async def`**, і всередині — `await` асинхронних бібліотек: SQLAlchemy з `asyncpg`/`aiosqlite`, `redis.asyncio`, `aiohttp`, async-клієнти LLM.
- **Залежності-«фабрики» — `def`**: `get_repo`, `get_cache`, `get_llm`, `get_sources` у [`api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/api.py). Вони миттєві й нічого не блокують, але за правилом вище кожна з них виконується в потоці пулу — як `sync_dependency` у демо. Під звичайним навантаженням це непомітно; якби пул зайняли повільні `def`, вони б теж чекали.
- **`asyncio.to_thread` був і зник.** Стартовий код LLM викликав синхронний SDK Gemini через `asyncio.to_thread` і новий клієнт на кожен виклик; на кроці 7 це замінено на асинхронний `client.aio` ([крок 7: було — синхронний SDK у потоці](../tutorials/07_llm_api/gemini_pool.md#aio)). Async-бібліотека краща за потік: ні пулу, ні його ліміту.
- **`run_in_threadpool` — для `bcrypt`.** Вхід адміна `POST /api/admin/token` — `async def`, а перевірка пароля `bcrypt.checkpw` — синхронна й повільна. З [кроку 8](../tutorials/08_security/admin_jwt.md#threadpool) вона йде в пул: `await run_in_threadpool(authenticate, ...)` — рядок «переважно async, але є один блокуючий виклик» з таблиці вище. Вимір «до і після» — [Чому сервер зависає: у News Hub](blocking_code.md#news-hub).

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `async def` «бо так швидше», а всередині `requests`/`time.sleep`/синхронна база | сервер обслуговує по одному запиту | `def` або async-бібліотека |
| `def` для коду, що вже async | `await` у `def` неможливий; `asyncio.run` у потоці створює новий цикл на кожен запит | `async def` |
| вважати, що `def`-ендпоінтів «необмежено» | 41-й одночасний запит чекає вільного потоку | виміряти; `total_tokens` або `async def` |
| повільний `def` поруч із `def`-залежностями | залежності інших ендпоінтів чекають у тій самій черзі | повільне — в окремий пул або async |
| `asyncio.to_thread` і `run_in_threadpool` упереміш | два пули з різними розмірами; збільшення одного не допомагає другому | в FastAPI — `run_in_threadpool` |
| змінити `total_tokens` на рівні модуля | `current_default_thread_limiter()` потребує запущеного циклу: поза ним — помилка | у `lifespan` |
| спільні змінні в `def`-ендпоінтах без замка | гонитва між потоками пулу ([стан гонитви](concurrency_basics.md#race)) | без спільного стану або `threading.Lock` |

## Налагодження { #debugging }

- **Назва потоку в журналі**: `%(threadName)s` у форматі `logging`. `MainThread` у `def`-коді — неможливо; `AnyIO worker thread` у `async def` — теж. Невідповідність показує, де насправді виконується код.
- **Черга до пулу**: `anyio.to_thread.current_default_thread_limiter().statistics()` повертає зайняті токени (`borrowed_tokens`) і кількість тих, хто чекає (`tasks_waiting`). Постійні `tasks_waiting > 0` — пул замалий або в ньому повільні виклики.
- **Тест на 10 одночасних запитів** (як у [кроці 1](../tutorials/01_fastapi_basics/async_measurements.md#demo)) одразу показує, чи ендпоінт іде хвилями.

## Перевір себе { #questions }

1. Де виконується `def`-ендпоінт і де — `def`-залежність `async def`-ендпоінта?
2. Скільки часу займуть 100 одночасних запитів до `def`-ендпоінта, що чекає 1 с, з налаштуваннями за замовчуванням?
3. Чому миттєвий `def`-ендпоінт відповідав 1.7 с, поки 40 інших `def` чекали?
4. Чим `run_in_threadpool` відрізняється від `asyncio.to_thread` у застосунку FastAPI?
5. Чому `THREAD_LIMIT=100` прискорив `/sync-def`, але не `/async-to-thread`?
6. Коли `def` безпечніший вибір, ніж `async def`?

??? success "Відповіді"

    1. Обидва — у пулі потоків AnyIO: FastAPI переносить у потік кожну функцію, що не є корутиною, незалежно від типу ендпоінта.
    2. ≈ 3 с: 40 потоків → три хвилі (40 + 40 + 20).
    3. Пул один на процес; усі 40 токенів лімітера були зайняті, і миттєвий виклик чекав вільного потоку.
    4. `run_in_threadpool` іде в пул AnyIO з лімітером на 40, той самий, що для `def`; `asyncio.to_thread` — в executor циклу подій розміром `min(32, ядра + 4)`.
    5. `total_tokens` змінює лише лімітер AnyIO; executor циклу подій має свій розмір.
    6. Коли всередині є блокуючі виклики, а async-аналога немає: `def` обмежить конкурентність 40 потоками, а `async def` з блокуванням зупинить весь процес.

## Що далі { #next }

[Чому сервер зависає: каскадний ефект](blocking_code.md) — рядок «`async def` + блокуючий виклик» з таблиці вище зблизька: як один такий виклик гальмує всіх, чим його замінити і як знайти той, що лишився.

**Джерела:** FastAPI — [Concurrency and async / await](https://fastapi.tiangolo.com/async/) (розділи «Path operation functions», «Dependencies», «Very Technical Details»); Starlette — [Thread Pool](https://starlette.dev/threadpool/); AnyIO — [Working with threads](https://anyio.readthedocs.io/en/stable/threads.html) (розділ «Adjusting the default maximum worker thread count»); Python — [`asyncio.to_thread`](https://docs.python.org/3/library/asyncio-task.html#asyncio.to_thread), [`ThreadPoolExecutor`](https://docs.python.org/3/library/concurrent.futures.html#threadpoolexecutor) (розмір за замовчуванням).
